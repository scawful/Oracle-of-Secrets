; =========================================================
; Minecart Sprite
;
; Used in Goron Mines along with the SwitchTrack and
; Mineswitch sprite. Makes use of custom collision with
; somaria track corner tiles.
;
; The cart begins in an inactive state, horizontal or vertical
; and is activated by the player when they stand on the hitbox
; and press the B button. Based on the SprMiscB of the cart,
; it will move in that direction until it encounters one of the
; following scenarions:
;
; Somaria Stop Tile    - Halt the cart and set its next direction
; Somaria Corner Track - Switch directions based on cart direction
;                        and corner tiletype.
; Somaria Any Track    - Switch direction based on player input
; Dungeon Transition   - Switch to Minecart follower and transition
;                        to the next room in a dungeon, spawning
;                        a new minecart sprite in the room at Link's
;                        location and configuring the direction to move
;                        in automatically (no B button to activate)

!SPRID              = Sprite_Minecart
!NbrTiles           = 08    ; Number of tiles used in a frame
!Harmless           = 01    ; 00 = Sprite is Harmful,  01 = Sprite is Harmless
!HVelocity          = 00    ; Is your sprite going super fast? put 01 if it is
!Health             = 00    ; Number of Health the sprite have
!Damage             = 00    ; Bump damage class 0-9 ($06F427; harmless sprite)
!DeathAnimation     = 00    ; 00 = normal death, 01 = no death animation
!ImperviousAll      = 01    ; 00 = Can be attack, 01 = attack will clink on it
!SmallShadow        = 00    ; 01 = small shadow, 00 = no shadow
!Shadow             = 00    ; 00 = don't draw shadow, 01 = draw a shadow
!Palette            = 00    ; Unused in this template (can be 0 to 7)
!Hitbox             = 14    ; 00 to 31, can be viewed in sprite draw tool
!Persist            = 01    ; 01 = your sprite continue to live offscreen
!Statis             = 00    ; 00 = is sprite is alive?, (kill all enemies room)
!CollisionLayer     = 00    ; 01 = will check both layer for collision
!CanFall            = 00    ; 01 sprite can fall in hole, 01 = can't fall
!DeflectArrow       = 00    ; 01 = deflect arrows
!WaterSprite        = 00    ; 01 = can only walk shallow water
!Blockable          = 00    ; 01 = can be blocked by link's shield?
!Prize              = 00    ; 00-15 = the prize pack the sprite will drop from
!Sound              = 00    ; 01 = Play different sound when taking damage
!Interaction        = 00    ; ?? No documentation
!Statue             = 00    ; 01 = Sprite is statue
!DeflectProjectiles = 00    ; 01 = Sprite will deflect ALL projectiles
!ImperviousArrow    = 00    ; 01 = Impervious to arrows
!ImpervSwordHammer  = 00    ; 01 = Impervious to sword and hammer attacks
!Boss               = 00    ; 00 = normal sprite, 01 = sprite is a boss

%Set_Sprite_Properties(Sprite_Minecart_Prep, Sprite_Minecart_Long)

; =========================================================

; Link is in cart
!LinkInCart         = $35
; Sprite_Move* consumes this as 4.4 fixed point (high nibble = pixels).
; 48 ($30) is 3.0 px/frame (2x Link's $18 1.5 px/frame walk, matching
; !D6CartApproachSpeed) so rides stay readable without Minish Cap wind-lean
; sprites and never skip an 8px track/stop cell.
; Minecart_SeatPlayer is the 16-bit seat: cart Y - 11, then the same
; ApplyLinksMovementToCamera call a moving cart makes each frame.
!MinecartSpeed      = 48
!DoubleSpeed        = 30

; SprMiscB and Minecart movement direction
; nesw
; 0 - north
; 1 - east
; 2 - south
; 3 - west
North = $00
East  = $01
South = $02
West  = $03
!MinecartDirection  = $0DE0 ; = SprMiscC

; Sprite Facing Direction
; udlr
; 0 - up
; 1 - down
; 2 - left
; 3 - right
Up = $00
Down = $01
Left = $02
Right = $03
!SpriteDirection    = $0DE0

; A "track" is one minecart that can exist in multiple different places.
; Allowing the player to leave a minecart in one room and then still find
; it in the same place upon returning to that room.

; There is a total possibility of 0x20 different subtypes that can be set.
; Therefore there can be a total of 0x20 different tracks.

; This value is used to keep track of which room the minecart was left
; in. Currently #$00 is reserved to keep track of new tracks that have
; not been used yet so tracks will not work when stopped in room 00. Up
; to $0768 used which is all free ram.
!MinecartTrackRoom = $0728

; Track X position. This is used to keep track of the possibility of
; there being more than one stop per track in the same room. Up to $07A8
; used which is all free ram.
!MinecartTrackX =  $0768

; Track X position. This is used to keep track of the possibility of
; there being more than one stop per track in the same room. Up to $07E8
; used which is all free ram.
!MinecartTrackY = $07A8

; Forward-resolvable aliases for the earlier dungeon-tag include.
MinecartTrackRoom = !MinecartTrackRoom
MinecartTrackX = !MinecartTrackX
MinecartTrackY = !MinecartTrackY

; This is used to keep track of which track we are on while riding
; the cart. We can only use one cart at a time so this is only 1 byte.
!MinecartTrackCache = $07E8

; This is used to keep track of which direction we are going during room
; transitions. We can only use one cart at a time so this is only 1 byte.
!MinecartDirectionCache = $07E9

; This is used to keep track of which cart in a room we are riding. This
; is based of the X value used to index sprite arrays.
!MinecartCurrent = $07EA

; Core/symbols.asm's WRAM block (menu, Kydreeok necks, rod, song tint) shared
; $0730-$0747 with !MinecartTrackRoom until 2026-10-19. Keep them apart.
assert MenuScrollLevelV >= $7E0000+!MinecartCurrent+$02 || SongTintColor < $7E0000+!MinecartTrackRoom, "Core/symbols.asm WRAM block overlaps the minecart track tables"

; One chosen turn per B6 crossing; cleared when leaving its collision cell.
!MinecartJunctionLatch = SprMiscF

; Set by Prep for a placed cart; Main reads the stop tile again once.
!MinecartStopTilePending = SprMiscA

; Transient state on the active cart. 0 = follow the lever, 1 = east arm,
; 2 = west arm. A trailing wheel holds the points until it clears them.
!MinecartTrailingPoints = SprMiscE
; Set only when boarding south from the two-way yard platform.
!MinecartLeavingYardStop = SprMiscD
; SprMiscG mode values: 0 = idle/riding, 1 = lifted/tossed, 2 = empty coasting.
!OreWagonTrack = $13
!OreWagonLoose = $03 ; stationary, wheel chock broken (SprMiscG)
!MinecartCoastFlag = $02
; Mirrors Masks/all_masks.asm (!CurrentMask is defined after Sprites/).
!Minecart_CurrentMask = $02B2
!MINECART_WAVE2_BANK6C = 1

; =========================================================
; Collision setup:

; 0xB0 - Horizontal straight
; 0xB1 - Vertical straight
; 0xB2 - Top left corner
; 0xB3 - Bottom left corner
; 0xB4 - Top right corner
; 0xB5 - Bottom right corner
; 0xB6 - 4 way intersection
; 0xB7 - Stop north
; 0xB8 - Stop south
; 0xB9 - Stop west
; 0xBA - Stop east
; 0xBB - North T intersection
; 0xBC - South T intersection
; 0xBD - East T intersection
; 0xBE - West T intersection
; 0xD0 - Top left switch
; 0xD1 - Bottom left switch
; 0xD2 - Top right switch
; 0xD3 - Bottom right switch

; TL switch turns into TR when on
; BL switch turns into TL when on
; TR switch turns into BR when on
; BR switch turns into BL when on

; =========================================================

Sprite_Minecart_Long:
{
  JML .fast|$800000
.fast
  PHB : PHK : PLB
  JSL Goron88_SharedStopOccupancy
  LDA.w SprAction,X : CMP.b #$07 : BEQ .SpriteIsNotActive
if defined("MINECART_4BPP_NMI_UPLOAD")
  JSL Minecart_EnsureVramLoaded|$800000
endif
  JSR Sprite_Minecart_DrawTop : BCS .after_draw ; Draw behind Link (sets $00-$03)
  JSR Sprite_Minecart_DrawBottom                ; Draw in front of Link (reuses $00-$03)
.after_draw
if !DISABLE_MASKS == 0
  LDA.w SprSubtype,X : CMP.b #!OreWagonTrack : BNE +
if defined("FORTRESS_D9_MECHANICS_DEFINED")
    JSL FortressD9_IsRoom : BCS +
endif
    JSL Goron_DrawOreWagon
  +
endif
  JSL Sprite_CheckActive|$800000 : BCC .SpriteIsNotActive
    JSR Sprite_Minecart_Main
  .SpriteIsNotActive
  PLB
  RTL
}

; =========================================================
; The SprMiscB of the minecart determines the direction it
; will move in, so if the SprMiscB is 0 the cart will move
; north and start in WaitVert mode.

Sprite_Minecart_Prep:
{
  PHB : PHK : PLB

  JSR UpdateCachedCoords

  LDA.w SprSubtype, X : ASL : TAY

  ; If Link is on the same track as this cart's track AND this cart is
  ; not the active cart, kill the cart.
  LDA.w SprSubtype, X : CMP.w !MinecartTrackCache : BNE .notSameTrack
    LDA.b !LinkInCart : BEQ .notInCart
      ; If the SprMiscB is > 4, then it's an active cart. This should only
      ; be the case when transitioning from a follower.
      LDA.w SprMiscB, X : CMP.b #$04 : BCS .active1
        BRA .killMinecart
    .notInCart
  .notSameTrack

  ; Fortress D9 GBC Minecart rooms ($00C-$06D excl. $04C, $08B-$09D in Abyss):
  ; decouple from D6 track tables, D6CartCircuit_PrepRoomCompare, and
  ; D6Yard_RestoreParkedCart so Fortress carts spawn cleanly at placed coords
  ; without reading or mutating D6 !MinecartTrackRoom/X/Y.
if defined("FORTRESS_D9_MECHANICS_DEFINED")
  JSL FortressD9_IsLoadedRoom : BCS .active1
endif

  REP #$20
  ; Check if the track has already been initialized. If not we need to
  ; tell the game where the cart on the track starts
  LDA.w !MinecartTrackRoom, Y : BNE .trackAlreadySetUp
    LDA.w .TrackStartingX, Y : STA.w !MinecartTrackX, Y
    LDA.w .TrackStartingY, Y : STA.w !MinecartTrackY, Y
    LDA.w .TrackStartingRooms, Y : STA.w !MinecartTrackRoom, Y
  .trackAlreadySetUp

  ; Check if we are currently in the room where the track was left.
  JSL D6CartCircuit_PrepRoomCompare : BEQ .inRoom
    .killMinecart
    SEP #$20
    JSL D6CartCircuit_ParkDormant : BCS .keepDormant
    STZ.w SprState, X
    .keepDormant
    PLB
    RTL
  .inRoom

  ; Check if the coordinates match, if not kill the sprite.
  ; If cart isn't appearing in room, check here for values to match
  ; against the MinecartTrack table values.
  ; print "MinecartPrep_CheckCoords ", pc
  ; The ore wagon returns to the placed Yaze sprite when the berth reloads.
  CPY.b #(!OreWagonTrack*2) : BEQ .placed
  JSL Minecart_RestoreRubblePosition
  JSR D6Yard_RestoreParkedCart
  LDA.w !MinecartTrackX, Y : CMP.w SprCachedX : BNE .killMinecart
    LDA.w !MinecartTrackY, Y : CMP.w SprCachedY : BNE .killMinecart
  .placed
      SEP #$20
  .active1
if defined("MINECART_4BPP_NMI_UPLOAD")
  JSL Minecart_EnsureVramLoaded|$800000
endif

  STZ.w !MinecartTrailingPoints, X
  STZ.w !MinecartLeavingYardStop, X
  STZ.w SprMiscG, X ; Clear the active tossing flag
  STZ.w !MinecartJunctionLatch, X
  STZ.w !MinecartStopTilePending, X

  LDA.b #$04 : STA.w SprNbrOAM, X   ; Nbr Oam Entries
  LDA.b #$40 : STA.w SprGfxProps, X ; Impervious props
  LDA.b #$E0 : STA.w SprHitbox, X   ; Persist outside camera
  STZ.w SprDefl, X                  ; Sprite persist in dungeon
  STZ.w SprBump, X                  ; No bump damage
  STZ.w SprTileDie, X               ; Set interactive hitbox

  ; If the SprMiscB is > 4, then it's an active cart. This should only
  ; be the case when transitioning from a follower.
  LDA.w SprMiscB, X : CMP.b #$04 : BCC .notActive
    SEC : SBC.b #$04 : STA.w SprMiscB, X

    ; Go directly to the direction action we are facing. We add 2 to
    ; skip the Minecart_WaitHoriz and Minecart_WaitVert actions.
    CLC : ADC.b #$02 : STA.w SprAction, X

    ; A follower transition may allocate a different sprite slot. Claim
    ; the ride here so a release before the next turn still owns Link.
    REP #$20
    TXA : AND.w #$00FF : STA.w !MinecartCurrent
    SEP #$20

    BRA .active2
  .notActive
    JSR Minecart_HasOtherCartAtCoords : BCC .noDupSpawn
      STZ.w SprState, X
      PLB
      RTL
    .noDupSpawn
    JSR Minecart_SetStartFromStopTile

    ; A staircase entry (module 07/0E) runs Prep before the room's
    ; collision table ($7F2000) is built, so the read above can see the
    ; previous room's tiles. Main reads the stop tile again on the
    ; cart's first active frame, after the room has finished loading.
    INC.w !MinecartStopTilePending, X
  .active2

  JSR Minecart_SetFacingFromMiscB

  PLB
  RTL

  incsrc "data/minecart_tracks.asm"
}

; =========================================================
; Set SprMiscB and the matching Wait action from the stop tile
; under the cart. Any other tile leaves the cart facing North.

Minecart_SetStartFromStopTile:
{
  LDA.w SprSubtype,X : CMP.b #!OreWagonTrack : BEQ .goWest

  ; Between docks the ordinary rail does not encode a departure direction.
  JSL Minecart_RubbleHeading : BPL .read_stop
    AND.b #$03 : STA.w SprMiscB,X
    AND.b #$01 : EOR.b #$01 : STA.w SprAction,X
    RTS
  .read_stop
  LDA.w SprY, X : AND #$F8 : STA.b $00
  LDA.w SprYH, X           : STA.b $01
  LDA.w SprX, X : AND #$F8 : STA.b $02
  LDA.w SprXH, X           : STA.b $03
  LDA.w SprFloor, X : JSL Sprite_GetTileAttr

  ; Set our starting direction based on the stop tile we are on.
  ; This means minecarts should always be placed on top of a stop tile.
  LDA.w SPRTILE
  CMP.b #$B7 : BEQ .goSouth
  CMP.b #$B8 : BEQ .goNorth
  CMP.b #$B9 : BEQ .goEast
  CMP.b #$BA : BEQ .goWest
  .goNorth
    LDA.b #North : STA.w SprMiscB, X
    %GotoAction(1) ; Minecart_WaitVert
    RTS
  .goEast
    LDA.b #East : STA.w SprMiscB, X
    %GotoAction(0) ; Minecart_WaitHoriz
    RTS
  .goSouth
    LDA.b #South : STA.w SprMiscB, X
    %GotoAction(1) ; Minecart_WaitVert
    RTS
  .goWest
    LDA.b #West : STA.w SprMiscB, X
    %GotoAction(0) ; Minecart_WaitHoriz
    RTS
}

; =========================================================
; Face the cart along SprMiscB and start its animation.

Minecart_SetFacingFromMiscB:
{
  STZ.w !MinecartDirection, X
  STZ.w !SpriteDirection, X

  STZ.w SprTimerB, X
  LDA.w SprMiscB, X : CMP.b #$00 : BEQ .north
                      CMP.b #$01 : BEQ .east
                      CMP.b #$02 : BEQ .south
                      CMP.b #$03 : BEQ .west
  .north
    ; Both !MinecartDirection and !SpriteDirection set to 0 above.
    BRA .vert

  .south
    LDA.b #South : STA !MinecartDirection, X
    LDA.b #Down  : STA !SpriteDirection, X

    .vert
    %PlayAnimation(2,3,8)
    LDA.b #$02 : STA.w $0D90, X

    BRA .done
  .east
    LDA.b #East  : STA !MinecartDirection, X
    LDA.b #Right : STA !SpriteDirection, X

    BRA .horz

  .west
    LDA.b #West : STA !MinecartDirection, X
    LDA.b #Left : STA !SpriteDirection, X

    .horz
    %PlayAnimation(0,1,8)
    LDA.b #$00 : STA.w $0D90, X

  .done
  RTS
}

; =========================================================

Sprite_Minecart_Main:
{
  ; First active frame of a placed cart: the room's collision is loaded
  ; now, so read the stop tile again (see Prep). Only a changed start
  ; direction is applied, so carts Prep already read correctly keep
  ; their state.
  LDA.w !MinecartStopTilePending, X : BEQ .startKnown
    STZ.w !MinecartStopTilePending, X
    LDA.w SprMiscB, X : PHA
    JSR Minecart_SetStartFromStopTile
    PLA : CMP.w SprMiscB, X : BEQ .startKnown
      JSR Minecart_SetFacingFromMiscB
  .startKnown

  JSL LooseRubble_CartAhead : BCC .dispatch
  ; Park on this side of the rock. The ordinary release clears riding,
  ; resets the camera drag and returns the cart to its facing wait state.
  LDA.b #$0A : STA.w $012E
  STZ.w SprTimerD,X
  JSR Minecart_Release
  JSL Minecart_RememberRubbleStop
  RTS
.dispatch
  LDA.w SprAction, X
  JSL UseImplicitRegIndexedLocalJumpTable

  dw Minecart_WaitHoriz ; 0x00
  dw Minecart_WaitVert  ; 0x01
  dw Minecart_MoveNorth ; 0x02
  dw Minecart_MoveEast  ; 0x03
  dw Minecart_MoveSouth ; 0x04
  dw Minecart_MoveWest  ; 0x05
  dw Minecart_Release   ; 0x06

  ; -------------------------------------------------------
  ; 0x00
  Minecart_WaitHoriz:
  {
    %PlayAnimation(0,1,8)
    LDA.w SprSubtype,X : CMP.b #!OreWagonTrack : BNE .standard_board
      ; Only the rolling hit may board this track. The scanner sets TimerE
      ; for the cart to consume with its own sprite slot and cached coords.
      LDA.w SprTimerE,X : BEQ .parked
      STZ.w SprTimerE,X
      REP #$20
      LDA.w SprCachedX : STA.b $22
      SEP #$20
      BRA .board_cart
    .parked
      RTS
    .standard_board
    LDA.w LinkCarryOrToss : AND #$03 : BNE .lifting
      LDA.w SprTimerA, X : BNE .not_ready
        JSR CheckIfPlayerCanBoard : BCC .not_ready
          ; Check for B button
          LDA $F4 : AND.b #$80 : BEQ .not_ready

        .board_cart
          ; Save what track we are currently riding.
          LDA.w SprSubtype, X : STA.w !MinecartTrackCache

          JSL Link_CancelDash
          LDA.b #$02 : STA.w LinkSomaria
          LDA.b #$01 : STA.w !LinkInCart
          ; Adjust player pos
          JSR Minecart_SeatPlayer

          ; Check if the cart is facing east or west
          LDA.w SprMiscB, X : CMP.b #$03 : BNE +
            JSR Minecart_SetDirectionWest
            %GotoAction(5) ; Minecart_MoveWest
            RTS
          +
          JSR Minecart_SetDirectionEast
          %GotoAction(3) ; Minecart_MoveEast
          RTS
      .not_ready
    .lifting

    if !ENABLE_MINECART_LIFT_TOSS
      JSR Minecart_HandleLiftAndToss
    endif
    RTS
  }

  ; -------------------------------------------------------
  ; 0x01
  Minecart_WaitVert:
  {
    %PlayAnimation(2,3,8)

    LDA.w LinkCarryOrToss : AND #$03 : BNE .lifting
      LDA.w SprTimerA, X : BNE .not_ready
        JSR CheckIfPlayerCanBoard : BCC .not_ready
          ; Check for B button
          LDA $F4 : AND.b #$80 : BEQ .not_ready

          ; Save what track we are currently riding.
          LDA.w SprSubtype, X : STA.w !MinecartTrackCache

          JSL Link_CancelDash
          LDA.b #$02 : STA.w LinkSomaria
          LDA.b #$01 : STA.w !LinkInCart
          ; Adjust player pos
          JSR Minecart_SeatPlayer

          ; At the yard platform, Down+B boards toward the room entrance.
          JSR D6Yard_SelectDeparture
          LDA.w SprMiscB, X : BEQ +
            JSR Minecart_SetDirectionSouth
            %GotoAction(4) ; Minecart_MoveSouth
            RTS
          +
          JSR Minecart_SetDirectionNorth
          %GotoAction(2) ; Minecart_MoveNorth
          RTS
      .not_ready
    .lifting

    if !ENABLE_MINECART_LIFT_TOSS
      JSR Minecart_HandleLiftAndToss
    endif
    RTS
  }

  ; -------------------------------------------------------
  ; 0x02
  Minecart_MoveNorth:
  {
    %PlayAnimation(2,3,8)
    LDA.b #-!MinecartSpeed : STA.w SprYSpeed, X
    LDA.w SprMiscG, X : CMP.b #!MinecartCoastFlag : BEQ Minecart_MoveNorth_Coast
    JSL Minecart_TryMidRideFeatherJump : BCS Minecart_MoveNorth_Coast

    JSR InitMovement
    JSL D6Cart_ApproachSpeed
    JSL D6Cart_ExpressSpeed

    JSL Sprite_MoveVert

    ; Get direction of the cart (0 to 3)
    LDY.w !SpriteDirection, X
    if !ENABLE_MINECART_CART_SHUTTERS
      CartShutter97_DragNorthCall:
      JSL CartShutter97_DragPlayer
      CartShutter97_DragNorthCall_End:
    else
      JSL Minecart_DragPlayerVert
    endif
    JSR HandlePlayerCameraAndMoveCart

    JSR HandleTileDirections

    RTS

    Minecart_MoveNorth_Coast:
    JSL D6Cart_ApproachSpeed
    JSL Sprite_MoveVert
    JSR HandleTileDirections
    RTS
  }

  ; -------------------------------------------------------
  ; 0x03
  Minecart_MoveEast:
  {
    %PlayAnimation(0,1,8)
    LDA.b #!MinecartSpeed : STA.w SprXSpeed, X
    LDA.w SprMiscG, X : CMP.b #!MinecartCoastFlag : BEQ .coast
    JSL Minecart_TryMidRideFeatherJump : BCS .coast

    JSR InitMovement
    JSL D6Cart_HaulSpeed
    JSL D6Cart_ExpressSpeed

    JSL Sprite_MoveHoriz

    ; Get direction of the cart (0 to 3)
    LDY.w !SpriteDirection, X
    JSL DragPlayer
    JSR HandlePlayerCameraAndMoveCart

    JSR HandleTileDirections

    RTS

    .coast
    JSL D6Cart_HaulSpeed
    JSL Sprite_MoveHoriz
    JSR HandleTileDirections
    RTS
  }

  ; -------------------------------------------------------
  ; 0x04
  Minecart_MoveSouth:
  {
    %PlayAnimation(2,3,8)
    LDA.b #!MinecartSpeed : STA.w SprYSpeed, X
    LDA.w SprMiscG, X : CMP.b #!MinecartCoastFlag : BEQ Minecart_MoveSouth_Coast
    JSL Minecart_TryMidRideFeatherJump : BCS Minecart_MoveSouth_Coast

    JSR InitMovement
    JSL D6Cart_ExpressSpeed

    JSL Sprite_MoveVert

    ; Get direction of the cart (0 to 3)
    LDY.w !SpriteDirection, X
    if !ENABLE_MINECART_CART_SHUTTERS
      CartShutter97_DragSouthCall:
      JSL CartShutter97_DragPlayer
      CartShutter97_DragSouthCall_End:
    else
      JSL Minecart_DragPlayerVert
    endif
    JSR HandlePlayerCameraAndMoveCart

    JSR HandleTileDirections

    RTS

    Minecart_MoveSouth_Coast:
    JSL Sprite_MoveVert
    JSR HandleTileDirections
    RTS
  }

  ; -------------------------------------------------------
  ; 0x05
  Minecart_MoveWest:
  {
    %PlayAnimation(0,1,8)
    LDA.b #-!MinecartSpeed : STA.w SprXSpeed, X
    LDA.w SprMiscG, X : CMP.b #!MinecartCoastFlag : BEQ .coast
    JSL Minecart_TryMidRideFeatherJump : BCS .coast

    JSR InitMovement
    JSL D6Cart_HaulSpeed
    JSL D6Cart_ExpressSpeed

    JSL Sprite_MoveHoriz

    ; Get direction of the cart (0 to 3)
    LDY.w !SpriteDirection, X
    JSL DragPlayer
    JSR HandlePlayerCameraAndMoveCart

    JSR HandleTileDirections

    RTS

    .coast
    JSL D6Cart_HaulSpeed
    JSL Sprite_MoveHoriz
    JSR HandleTileDirections
    RTS
  }

  ; -------------------------------------------------------
  ; 0x06
  Minecart_Release:
  {
    LDA.w SprMiscG, X : CMP.b #!MinecartCoastFlag : BNE .normal_release
      STZ.w SprTimerD, X
    .normal_release
    JSR StopCart
    LDA.w SprTimerD, X : BNE .not_ready
      LDA #$40 : STA.w SprTimerA, X
      LDA.w !SpriteDirection, X : CMP.b #Up : BEQ .vert
        CMP.b #Down : BEQ .vert
        JMP .horiz
      .vert
      %GotoAction(1) ; Minecart_WaitVert
      RTS
      .horiz
      %GotoAction(0) ; Minecart_WaitHoriz
    .not_ready
    RTS
  }
}

; =========================================================

HandlePlayerCameraAndMoveCart:
{
  ; DragPlayer applies +-1 px plus +-1 px target catch-up (2.0 px/frame max).
  ; Add the remaining integer cart displacement (delta -+ 1) so Link tracks
  ; any cart speed while keeping a full 1.0 px/frame catch-up reserve.
  PHX
  CPY.b #$02 : BCS .horiz_drag
    LDA.w SprY, X : SEC : SBC.w SprCachedY
    LDX.b #$02
    DEY : BEQ .pos_step
    BRA .neg_step
  .horiz_drag
    LDA.w SprX, X : SEC : SBC.w SprCachedX
    LDX.b #$00
    CPY.b #$02 : BEQ .neg_step
  .pos_step
    DEC A
    BRA .apply_drag
  .neg_step
    INC A
  .apply_drag
  LDY.b #$00 : CMP.b #$80 : BCC +
    DEY
  +
  CLC : ADC.w DragYL, X : STA.w DragYL, X
  TYA : ADC.w DragYH, X : STA.w DragYH, X
  LDA $22 : SEC : SBC $3F : STA $31
  LDA $20 : SEC : SBC $3E : STA $30
  JSL Link_HandleMovingAnimation_FullLongEntry
  JSL HandleIndoorCameraAndDoors
  JSL Link_CancelDash
  PLX

  LDA #$35 : STA $012E ; Cart SFX
  RTS
}

StopCart:
{
  ; Empty coasting carts already dismounted Link; never touch player state.
  LDA.w SprMiscG, X : CMP.b #!MinecartCoastFlag : BNE .check_owner
    STZ.w SprMiscG, X
    LDA.w SprDefl, X : AND.b #$7F : STA.w SprDefl, X
    BRA .stop_sprite
  .check_owner
  ; A releasing cart can overlap another parked cart. Only clear the
  ; shared riding state if Link is unmounted or this slot owns the ride.
  LDA.b !LinkInCart : BEQ .release_player
    TXA : CMP.w !MinecartCurrent : BNE .stop_sprite
  .release_player
  STZ.w LinkSomaria
  STZ.b !LinkInCart

  ; Transition hooks can read this slot index with X=16; clear both bytes.
  REP #$20
  STZ.w !MinecartCurrent
  SEP #$20

  .stop_sprite
  STZ.w !MinecartLeavingYardStop, X
  STZ.w !MinecartJunctionLatch, X
  STZ.w SprYSpeed, X
  STZ.w SprXSpeed, X

  ; RoundCoords expects world Y/X in $00/$02. A generic release arrives
  ; after drawing, which leaves camera-relative X/Y in that shared scratch.
  ; Use this cart's tile coordinates before rounding and caching its stop.
  LDA.w SprY, X : AND.b #$F8 : STA.b $00
  LDA.w SprX, X : AND.b #$F8 : STA.b $02
  JSR RoundCoords

  ; Fortress D9 GBC Minecart rooms never overwrite D6 Goron circuit track tables.
if defined("FORTRESS_D9_MECHANICS_DEFINED")
  JSL FortressD9_IsRoom : BCS .fortress_release_done
endif

  LDA.w SprSubtype, X : ASL : TAY

  REP #$20
  LDA.w SprCachedX : STA.w !MinecartTrackX, Y
  LDA.w SprCachedY : STA.w !MinecartTrackY, Y
  ; Return the empty wagon to its placed berth on the next room load.
  LDA.w $A0 : CPY.b #(!OreWagonTrack*2) : BNE +
    LDA.w #$0000
  + STA.w !MinecartTrackRoom,Y
  PHX : TYX : LDA.w #$0000 : STA.l Minecart_RubbleParking,X : PLX
  SEP #$20

  .fortress_release_done
  RTS
}

; Seat Link on the cart: Link Y = cart Y - 11, written as 16 bits.
; A stop beside a room midline (tile rows 32-35) has Link and the cart in
; different Y pages; the old 8-bit write then moved Link 256 px. The page
; change also runs the vanilla quadrant update so $A9/$AA follow Link,
; the same call a moving cart makes every frame.
Minecart_SeatPlayer:
{
  LDA.b $21 : STA.b $40
  LDA.b $23 : STA.b $41
  REP #$20
  LDA.w SprCachedY : SEC : SBC.w #$000B : STA.b $20
  SEP #$20
  LDA.b $1B : BEQ .outdoors
    PHX
    JSL ApplyLinksMovementToCamera
    PLX
  .outdoors
  RTS
}

InitMovement:
{
  LDA.b $22 : STA.b $3F
  LDA.b $23 : STA.b $41
  LDA.b $20 : STA.b $3E
  LDA.b $21 : STA.b $40
  RTS
}

Minecart_SetDirectionNorth:
{
  ; Reset the animation timer and set the animation early to make it
  ; more snappy.
  STZ.w SprTimerB, X
  %PlayAnimation(2,3,8)

  LDA.b #North : STA.w SprMiscB, X
  STA.w !MinecartDirection, X : STA.w !MinecartDirectionCache
  LDA.b #Up    : STA !SpriteDirection, X
  LDA.b !LinkInCart : BEQ + : STZ.b $2F : +

  PHP
  REP #$20
  TXA : AND.w #$00FF : STA.w !MinecartCurrent
  PLP
  RTS
}

Minecart_SetDirectionEast:
{
  ; Reset the animation timer and set the animation early to make it
  ; more snappy.
  STZ.w SprTimerB, X
  %PlayAnimation(0,1,8)

  LDA.b #East  : STA.w SprMiscB, X
  STA.w !MinecartDirection, X : STA.w !MinecartDirectionCache
  LDA.b #Right : STA !SpriteDirection, X
  LDA.b !LinkInCart : BEQ + : LDA.b #$06 : STA.b $2F : +

  PHP
  REP #$20
  TXA : AND.w #$00FF : STA.w !MinecartCurrent
  PLP
  RTS
}

Minecart_SetDirectionSouth:
{
  ; Reset the animation timer and set the animation early to make it
  ; more snappy.
  STZ.w SprTimerB, X
  %PlayAnimation(2,3,8)

  LDA.b #South : STA.w SprMiscB, X
  STA.w !MinecartDirection, X : STA.w !MinecartDirectionCache
  LDA.b #Down  : STA.w !SpriteDirection, X
  LDA.b !LinkInCart : BEQ + : LDA.b #$02 : STA.b $2F : +

  PHP
  REP #$20
  TXA : AND.w #$00FF : STA.w !MinecartCurrent
  PLP
  RTS
}

Minecart_SetDirectionWest:
{
  ; Reset the animation timer and set the animation early to make it
  ; more snappy.
  STZ.w SprTimerB, X
  %PlayAnimation(0,1,8)

  LDA.b #West : STA.w SprMiscB, X
  STA.w !MinecartDirection, X : STA.w !MinecartDirectionCache
  LDA.b #Left : STA.w !SpriteDirection, X
  LDA.b !LinkInCart : BEQ + : LDA.b #$04 : STA.b $2F : +

  PHP
  REP #$20
  TXA : AND.w #$00FF : STA.w !MinecartCurrent
  PLP
  RTS
}

; =========================================================

HandleTileDirections:
{
  LDA.w SprMiscG, X : CMP.b #!MinecartCoastFlag : BNE .check_player_on
    JMP .coasting_tile_directions
  .check_player_on
  ; If the cart got disconnected from the player, release them.
  JSR CheckIfPlayerIsOn : BCS .player_on_cart
    %GotoAction(6) ; Minecart_Release
    RTS
  .player_on_cart
  JSR D6Yard_UpdateTrailingPoints

  JSR Minecart_CheckOtherCartCollision : BCC .no_cart_hit
    RTS
  .no_cart_hit

  ; Setup Minecart position to look for tile IDs
  ; We use AND #$F8 to clamp to a 8x8 grid.
  LDA.w SprY, X : AND #$F8 : STA.b $00
  LDA.w SprYH, X           : STA.b $01

  LDA.w SprX, X : AND #$F8 : STA.b $02
  LDA.w SprXH, X           : STA.b $03

  ; Fetch tile attributes based on current coordinates and active floor plane
  LDA.w SprFloor, X : JSL Sprite_GetTileAttr

  ; Keep a chosen B6 turn until the cart leaves the crossing.
  LDA.w SPRTILE : CMP.b #$B6 : BEQ .same_intersection
    STZ.w !MinecartJunctionLatch, X
  .same_intersection

  JSR CheckForOutOfBounds : BCC .notOutOfBounds
    JSR RoundCoords

    BRA .done
  .notOutOfBounds

  JSR CheckForStopTiles : BCC .noStop
    JSR RoundCoords

    BRA .done
  .noStop

  JSR CheckForPlayerInput : BCC .noInput
    ; A neighboring T-junction must not preselect this crossing's turn.
    LDA.w SPRTILE : CMP.b #$B6 : BNE .round_input
      LDA.b #$01 : STA.w !MinecartJunctionLatch, X
    .round_input
    JSR RoundCoords

    BRA .done
  .noInput

  JSR CheckForCornerTiles : BCC .noCorner
    JSR RoundCoords

    BRA .done
  .noCorner

  JSR HandleDynamicSwitchTileDirections : BCC .noSwitch
    JSR RoundCoords

  .noSwitch

  .done
  RTS

  .coasting_tile_directions
  JSL Minecart_CheckCoastingBounds : BCC .coast_in_bounds
    JSR StopCart
    %SetTimerA($40)
    LDA.w SprMiscB, X : AND.b #$01 : BNE .coast_park_horiz
      %GotoAction(1) ; Minecart_WaitVert
      RTS
    .coast_park_horiz
    %GotoAction(0) ; Minecart_WaitHoriz
    RTS
  .coast_in_bounds
  ; Protect any cart Link may currently be riding while coasting corners/docking run.
  LDA.b $2F : PHA
  LDA.w !MinecartDirectionCache : PHA
  REP #$20
  LDA.w !MinecartCurrent : PHA
  SEP #$20

  JSR D6Yard_UpdateTrailingPoints
  JSR Minecart_CheckOtherCartCollision : BCS .coast_restore

  LDA.w SprY, X : AND #$F8 : STA.b $00
  LDA.w SprYH, X           : STA.b $01
  LDA.w SprX, X : AND #$F8 : STA.b $02
  LDA.w SprXH, X           : STA.b $03
  LDA.w SprFloor, X : JSL Sprite_GetTileAttr

  LDA.w SPRTILE : CMP.b #$B6 : BEQ .coast_same_intersection
    STZ.w !MinecartJunctionLatch, X
  .coast_same_intersection

  JSR CheckForOutOfBounds : BCS .coast_round
  JSR CheckForStopTiles : BCS .coast_round
  JSR CheckForCornerTiles : BCS .coast_round
  JSR HandleDynamicSwitchTileDirections : BCC .coast_restore
  .coast_round
  JSR RoundCoords

  .coast_restore
  REP #$20
  PLA : STA.w !MinecartCurrent
  SEP #$20
  PLA : STA.w !MinecartDirectionCache
  PLA : STA.b $2F
  RTS
}

; =========================================================

CheckForOutOfBounds:
{
  LDA.w SPRTILE : CMP.b #$02 : BNE .not_out_of_bounds
    ; If the tile is out of bounds, release the cart
    LDA #$40 : STA.w SprTimerD, X
    %GotoAction(6) ; Minecart_Release

    SEC
    RTS
  .not_out_of_bounds

  CLC
  RTS
}

; CLC if no stop occured, SEC if stop occured.
CheckForStopTiles:
{
  ; A southbound departure shares its first 8px cell with an arriving
  ; southbound cart. Ignore only that departure until the wheels leave.
  LDA.w !MinecartLeavingYardStop, X : BEQ .read_tile
    LDA.w SPRTILE : CMP.b #$B8 : BNE .left_platform
    CLC
    RTS
    .left_platform
    STZ.w !MinecartLeavingYardStop, X
  .read_tile
  LDA.w SPRTILE
  CMP.b #$B7 : BEQ .check_direction
  CMP.b #$B8 : BEQ .check_direction
  CMP.b #$B9 : BEQ .check_direction
  CMP.b #$BA : BEQ .check_direction
    CLC
    RTS
  .check_direction

  LDA.w SprMiscB, X
  ASL #2  ; Multiply by 4 to offset rows in the lookup table
  STA $07 ; Store the action index in $07

  ; Subtract $B7 to normalize the tile type to 0 to 3
  LDA.w SPRTILE : SEC : SBC.b #$B7

  CLC : ADC.w $07 : TAY
  LDA.w .DirectionTileLookup, Y

  ; Check if the tile is a stop tile
  CMP.b #$01 : BEQ .stop_north
  CMP.b #$02 : BEQ .stop_east
  CMP.b #$03 : BEQ .stop_south
  CMP.b #$04 : BEQ .stop_west
    CLC
    RTS

  .stop_north
  ; If the direction is already south, that means we have already stopped
  ; or are heading south and don't need to stop.
  JSR Minecart_SetDirectionSouth
  JMP .go_vert

  .stop_south
  ; If the direction is already north, that means we have already stopped
  ; or are heading north and don't need to stop.
  JSR Minecart_SetDirectionNorth

  .go_vert
    LDA.w SprMiscG, X : PHA
    %SetTimerA($40)
    JSR StopCart
    %GotoAction(1) ; Minecart_WaitVert
    PLA : CMP.b #!MinecartCoastFlag : BEQ .skip_reset_v
      JSL Link_ResetProperties_A
    .skip_reset_v

    SEC
    RTS

  .stop_east
  ; If the direction is already west, that means we have already stopped
  ; or are heading west and don't need to stop.
  JSR Minecart_SetDirectionWest
  JMP .go_horiz

  .stop_west
  ; If the direction is already east, that means we have already stopped
  ; or are heading east and don't need to stop.
  JSR Minecart_SetDirectionEast

  .go_horiz
    LDA.w SprMiscG, X : PHA
    %SetTimerA($40)
    JSR StopCart
    %GotoAction(0) ; Minecart_WaitHoriz
    PLA : CMP.b #!MinecartCoastFlag : BEQ .skip_reset_h
      JSL Link_ResetProperties_A
    .skip_reset_h

    SEC
    RTS

  ; Direction to move on tile collision
  ; 00 - stop or nothing
  ; 01 - north
  ; 02 - east
  ; 03 - south
  ; 04 - west
  .DirectionTileLookup
  {
    ; north east south west
    db $01, $00, $00, $00 ; North
    db $00, $00, $00, $02 ; East
    db $00, $03, $00, $00 ; South
    db $00, $00, $04, $00 ; West
  }
}

; Check for input from the user (u,d,l,r) on tile B6, BD
; CLC if not on an input tile or there was no input recieved.
CheckForPlayerInput:
{
  ; Load the tile index
  LDA.w SPRTILE : CMP.b #$B6 : BNE .other_input_tiles
    ; A diagonal hold must not choose another turn before leaving B6.
    LDA.w !MinecartJunctionLatch, X : BEQ .first_intersection_input
      CLC
      RTS
    .first_intersection_input
    LDA.b #$B6
    BRA .can_input
  .other_input_tiles
  CMP.b #$BB : BEQ .can_input ; North T
                  CMP.b #$BC : BEQ .can_input ; South T
                  CMP.b #$BD : BEQ .can_input ; East T
                  CMP.b #$BE : BEQ .can_input ; West T
    CLC
    RTS
  .can_input
  ; Normalize the tile.
  SEC : SBC.b #$B6 : TAY

  ; Get an offset based on the tile the get the allowed directions.
  LDA.w .intersectionMap, Y

  ; Add the direction the cart is going to prevent the cart from
  ; returning from where it came from.
  CLC : ADC.w !SpriteDirection, X : STA.b $06 : TAY

  ; Filter the input.
  LDA $F0 : AND.w .d_pad_press, Y : STA $05 : AND.b #$08 : BEQ .not_pressing_up
    .north
    JSR Minecart_SetDirectionNorth
    %GotoAction(2) ; Minecart_MoveNorth

    SEC
    RTS

  .not_pressing_up
  LDA.b $05 : AND.b #$04 : BEQ .not_pressing_down
    .south
    JSR Minecart_SetDirectionSouth
    %GotoAction(4) ; Minecart_MoveSouth

    SEC
    RTS

  .not_pressing_down
  LDA.b $05 : AND.b #$02 : BEQ .not_pressing_left
    .west
    JSR Minecart_SetDirectionWest
    %GotoAction(5) ; Minecart_MoveWest

    SEC
    RTS

  .not_pressing_left
  LDA.b $05 : AND.b #$01 : BEQ .return
    .east
    JSR Minecart_SetDirectionEast
    %GotoAction(3) ; Minecart_MoveEast

    SEC
    RTS
  .return

  ; If no input was detected, we will assign a direction based on our
  ; current direction and what junction we are encountering, this is to
  ; prevent us from going off the top of a north junction or down off a
  ; south one for example.
  LDY.b $06
  LDA.w .defaultDirection, Y : CMP.b #North : BEQ .north
                               CMP.b #South : BEQ .south
                               CMP.b #East  : BEQ .east
                               CMP.b #West  : BEQ .west

  ; If we made it here, no input was found and no default directions were
  ; chosen.
  CLC
  RTS

  ; When setting the values for the "allowed" directions the cart can go
  ; on the junctions for both tables we do not allow the direction we are
  ; already going. If do allow the current direction the cart will get
  ; locked on the junction because it will constantly be coordinate
  ; clamped to within the junction tile, preventing it from escaping that
  ; tile.
  .d_pad_press
    ; udlr
    ; up, down, left, right
    db $0F, $0F, $0F, $0F ; Nothing
    db $03, $03, $0C, $0C ; $B6: perpendicular turns only
    db $03, $03, $04, $04 ; $BB North T
    db $03, $03, $08, $08 ; $BC South T
    db $02, $02, $0C, $0C ; $BD East T
    db $01, $01, $0C, $0C ; $BE West T

  ; #$04 is don't change direction.
  .defaultDirection
    ; udlr
    ;  up,   down, left,  right
    db $04,  $04,  $04,   $04   ; Nothing
    db $04,  $04,  $04,   $04   ; $B6 Intersection
    db East, $04,  $04,   $04   ; $BB North T
    db $04,  East, $04,   $04   ; $BC South T
    db $04,  $04,  $04,   North ; $BD East T
    db $04,  $04,  North, $04   ; $BE West T

  .intersectionMap
    ;   B6,  B7,  B8,  B9,  BA,  BB,  BC,  BD,  BE
    db $04, $00, $00, $00, $00, $08, $0C, $10, $14
}

CheckForCornerTiles:
{
  LDA.w SPRTILE
  CMP.b #$B2 : BEQ .check_direction ; TL
  CMP.b #$B3 : BEQ .check_direction ; BL
  CMP.b #$B4 : BEQ .check_direction ; TR
  CMP.b #$B5 : BEQ .check_direction ; BR
    CLC
    RTS
  .check_direction
  LDA.w SprMiscB, X
  ASL #2  ; Multiply by 4 to offset rows in the lookup table
  STA $07 ; Store the action index in $07

  ; Subtract $B2 to normalize the tile type to 0 to 3
  LDA.w SPRTILE : SEC : SBC.b #$B2
  ; Add action index to tile type offset for the composite index
  ; Transfer to Y to use as an offset for the rows
  CLC : ADC.b $07 : TAY
  LDA.w .DirectionTileLookup, Y
  CMP.b #$01 : BEQ .move_north
  CMP.b #$02 : BEQ .move_east
  CMP.b #$03 : BEQ .move_south
  CMP.b #$04 : BEQ .move_west
    CLC
    RTS

  .move_north
  JSR Minecart_SetDirectionNorth
  %GotoAction(2) ; Minecart_MoveNorth
  BRA .done

  .move_east
  JSR Minecart_SetDirectionEast
  %GotoAction(3) ; Minecart_MoveEast
  BRA .done

  .move_south
  JSR Minecart_SetDirectionSouth
  %GotoAction(4) ; Minecart_MoveSouth
  BRA .done

  .move_west
  JSR Minecart_SetDirectionWest
  %GotoAction(5) ; Minecart_MoveWest

  .done
  SEC
  RTS

  ; Direction to move on tile collision
  ; 00 - stop or nothing
  ; 01 - north
  ; 02 - east
  ; 03 - south
  ; 04 - west
  .DirectionTileLookup
  {
    ;   TL,  BL,  TR,  BR   Coming from the:
    db $02, $00, $04, $00 ; North
    db $00, $00, $03, $01 ; East
    db $00, $02, $00, $04 ; South
    db $03, $01, $00, $00 ; West
  }
}

; $77 has one placed cart per route, both at the west landing. Restore
; that owner's position when its parked coordinates name either other
; platform. Ordinary placements and active followers retain their paths.
; Entry/exit M16, Y = two-byte route index. Preserve slot X and index Y.
D6Yard_RestoreParkedCart:
{
  LDA.b RoomIndex : CMP.w #$0077 : BNE .done
  CPY.b #$04 : BEQ .route
  CPY.b #$06 : BNE .done
  .route
  LDA.w SprCachedX : CMP.w #$0E80 : BNE .done
  LDA.w SprCachedY : CMP.w #$0EB0 : BNE .done
  LDA.w !MinecartTrackX, Y : CMP.w #$0F60 : BEQ .yard
    CMP.w #$0F98 : BNE .done
    LDA.w !MinecartTrackY, Y : CMP.w #$0E98 : BNE .done
    BRA .restore
  .yard
  LDA.w !MinecartTrackY, Y : CMP.w #$0F70 : BNE .done
  .restore
  SEP #$20
  LDA.w !MinecartTrackX, Y : STA.w SprX, X
  LDA.w !MinecartTrackX+1, Y : STA.w SprXH, X
  LDA.w !MinecartTrackY, Y : STA.w SprY, X
  LDA.w !MinecartTrackY+1, Y : STA.w SprYH, X
  JSR UpdateCachedCoords
  REP #$20
  .done
  RTS
}

D6Yard_SelectDeparture:
{
  LDA.b RawJoypad1L : AND.b #$04 : BEQ .done
  LDA.b $1B : BEQ .done
  LDA.b $A1 : BNE .done
  LDA.b RoomIndex : CMP.b #$77 : BNE .done
  LDA.w SprXH, X : CMP.b #$0F : BNE .done
  LDA.w SprYH, X : CMP.b #$0F : BNE .done
  LDA.w SprX, X : AND.b #$F8 : CMP.b #$60 : BNE .done
  LDA.w SprY, X : AND.b #$F8 : CMP.b #$70 : BNE .done
  LDA.b #South : STA.w SprMiscB, X
  LDA.b #$01 : STA.w !MinecartLeavingYardStop, X
  .done
  RTS
}

; The receiving yard turnout is on the $0F60/$0F30 cell. Sample the
; approaching wheels before they enter it. Retaining the same alignment
; across the cell prevents a second turn on the following movement tick.
D6Yard_UpdateTrailingPoints:
{
  LDA.b $1B : BEQ .clear
  LDA.b $A1 : BNE .clear
  LDA.b RoomIndex : CMP.b #$77 : BNE .clear
  LDA.w SprXH, X : CMP.b #$0F : BNE .clear
  LDA.w SprYH, X : CMP.b #$0F : BNE .clear
  LDA.w SprY, X : CMP.b #$30 : BCC .clear
                 CMP.b #$48 : BCS .clear
  LDA.w SprX, X : CMP.b #$60 : BCC .western_arm
                 CMP.b #$68 : BCS .eastern_arm

  ; Northbound chooses using the lever. Southbound holds through the exit.
  LDA.w SprMiscB, X : CMP.b #North : BEQ .clear
  RTS

  .western_arm
  CMP.b #$48 : BCC .clear
  LDA.w SprMiscB, X : CMP.b #East : BNE .clear
  LDA.b #$02 : BRA .approach

  .eastern_arm
  CMP.b #$80 : BCS .clear
  LDA.w SprMiscB, X : CMP.b #West : BNE .clear
  LDA.b #$01
  .approach
  LDY.w SprY, X : CPY.b #$38 : BCS .clear
  STA.w !MinecartTrailingPoints, X
  RTS
  .clear
  STZ.w !MinecartTrailingPoints, X
  RTS
}

; X = points sprite, Y = its lever channel. Both graphics and dispatch
; use the same alignment. Only the turnout in the receiving yard can yield.
D6Yard_ReadPoints:
{
  LDA.b $1B : BEQ .manual
  LDA.b $A1 : BNE .manual
  LDA.b RoomIndex : CMP.b #$77 : BNE .manual
  CPY.b #$00 : BNE .manual
  LDA.w SprAction, X : BNE .manual
  LDA.w SprXH, X : CMP.b #$0F : BNE .manual
  LDA.w SprYH, X : CMP.b #$0F : BNE .manual
  LDA.w SprX, X : CMP.b #$60 : BNE .manual
  LDA.w SprY, X : CMP.b #$30 : BNE .manual
  LDA.b !LinkInCart : BEQ .manual
  LDA.w !MinecartCurrent : CMP.b #$10 : BCS .manual
  TAY
  LDA.w SprType, Y : CMP.b #$A3 : BNE .manual_zero
  LDA.w SprState, Y : CMP.b #$09 : BNE .manual_zero
  LDA.w !MinecartTrailingPoints, Y : BEQ .manual_zero
  DEC
  RTS
  .manual_zero
  LDY.b #$00
  .manual
  LDA.w SwitchRam, Y
  RTS
}

; Check for the switch_track sprite and move based on the
; state of that sprite.
HandleDynamicSwitchTileDirections:
{
  ; Check for the switch tile.
  LDA.w SPRTILE : CMP.b #$D0 : BEQ .onSwitchTile
                  CMP.b #$D1 : BEQ .onSwitchTile
                  CMP.b #$D2 : BEQ .onSwitchTile
                  CMP.b #$D3 : BEQ .onSwitchTile
    CLC
    RTS
  .onSwitchTile

  ; Find out if the sprite $B0 is in the room and if we are
  ; currently touching it.
  JSR CheckTrackSpritePresence : BCS .B0Present
    CLC
    RTS
  .B0Present

  LDA.w SprMiscB, X
  ASL #3 ; Multiply by 8 to offset rows in the lookup table
  STA.b $07 ; Store the action index in $07

  ; Get the subtype of the track so that we can get its on/off state.
  PHX
  TYX
  LDY.w SprSubtype, X
  JSR D6Yard_ReadPoints
  PLX
  CLC : ADC.b $07 : STA.b $07

  ; Normalize the tile data and get the type of track (TL, BL, TR, BR) and
  ; x2 so that we can read the correct column in the table.
  LDA.w SPRTILE : SEC : SBC.b #$D0 : ASL

  ; Add the current direction and the state of the switch to determine
  ; which direction we should go next.
  CLC : ADC.b $07 : TAY
  LDA.w .DirectionTileLookup, Y
  CMP.b #$01 : BEQ .move_north
  CMP.b #$02 : BEQ .move_east
  CMP.b #$03 : BEQ .move_south
  CMP.b #$04 : BEQ .move_west
    CLC
    RTS

  .move_north
  JSR Minecart_SetDirectionNorth
  %GotoAction(2) ; Minecart_MoveNorth
  BRA .done

  .move_east
  JSR Minecart_SetDirectionEast
  %GotoAction(3) ; Minecart_MoveEast
  BRA .done

  .move_south
  JSR Minecart_SetDirectionSouth
  %GotoAction(4) ; Minecart_MoveSouth
  BRA .done

  .move_west
  JSR Minecart_SetDirectionWest
  %GotoAction(5) ; Minecart_MoveWest

  .done
  SEC
  RTS

  ; Direction to move on tile collision
  ; 00 - stop or nothing
  ; 01 - north
  ; 02 - east
  ; 03 - south
  ; 04 - west
  .DirectionTileLookup
  {
    ;  Off,  On, Off,  On, Off,  On, Off,  On
    ;   TL,  TL,  BL,  BL,  TR,  TR,  BR,  BR   Coming from the:
    db $02, $04, $00, $02, $04, $00, $00, $00 ; North
    db $00, $03, $00, $00, $03, $01, $01, $00 ; East
    db $00, $00, $02, $00, $00, $04, $04, $02 ; South
    db $03, $00, $01, $03, $00, $00, $00, $01 ; West
  }

  ; $D0 TL turns into TR when on.
  ; $D1 BL turns into TL when on.
  ; $D2 TR turns into BR when on.
  ; $D3 BR turns into BL when on.
}

; =========================================================

; $04 = sprite index of sprite ID $B0
; SEC if sprite is present.
CheckTrackSpritePresence:
{
  LDY.b #$10
  .loop
    DEY
    ; Check if the sprite is $B0
    LDA.w $0E20, Y : CMP.b #$B0 : BNE .not_b0
      ; Check if the high bytes of the coordinates match.
      LDA.w SprYH, X : CMP.w SprYH, Y : BNE .not_b0
      LDA.w SprXH, X : CMP.w SprXH, Y : BNE .not_b0
        ; Check if the low bytes match but round the cart's coordinates.
        ; The $B0 sprite sits on the same 8-px row as its switch tile
        ; (switch_track.asm Prep and HandleTileDirections both clamp with
        ; AND #$F8; adding #$04 shrank single-cell switches to 4 px).
        LDA.w SprY, X : AND.b #$F8
        CMP.w SprY, Y : BNE .not_b0
        LDA.w SprX, X : AND.b #$F8
        CMP.w SprX, Y : BNE .not_b0
          STY.b $04
          SEC ; Set flag indicating sprite ID $B0 is present.
          BRA .done
    .not_b0
  CPY.b #$00 : BNE .loop
  CLC ; Assume sprite ID $B0 is not present

  .done
  RTS
}

; A single B press must not board multiple overlapping carts.
; SEC if Link is unmounted, not on a different floor plane, cart is idle, and overlapping.
CheckIfPlayerCanBoard:
{
  LDA.b !LinkInCart : BNE .cant_board
  LDA.w SprMiscG, X : BNE .cant_board
  LDA.w SprFloor, X : CMP.b $EE : BNE .cant_board
    JMP CheckIfPlayerIsOn
  .cant_board
  CLC
  RTS
}

; SEC if player is overlapping the sprite
; CLC if player is outside the bounds
CheckIfPlayerIsOn:
{
  REP #$20
  LDA $22 : CLC : ADC #$0009 : CMP.w SprCachedX : BCC .left
  LDA $22 : SEC : SBC #$0009 : CMP.w SprCachedX : BCS .right
  LDA $20 : CLC : ADC #$0012 : CMP.w SprCachedY : BCC .up
  LDA $20 : SEC : SBC #$0012 : CMP.w SprCachedY : BCS .down
    SEP #$21
    RTS ; Return with carry set
  .left
  .right
  .up
  .down
  SEP #$20
  CLC
  RTS ; Return with carry cleared
}

; =========================================================
; Prevent two active minecarts from occupying the same 16px footprint.
; Entry/exit: M8/X8, preserve X, return SEC if another active cart sits
; within +-15 px on the same floor.
Minecart_HasOtherCartAtCoords:
{
  TXA : STA.b $04
  LDA.w SprX, X  : STA.b $00
  LDA.w SprXH, X : STA.b $01
  LDA.w SprY, X  : STA.b $02
  LDA.w SprYH, X : STA.b $03
  LDA.w SprFloor, X : STA.b $05

  LDY.b #$0F
.scan
  TYA : CMP.b $04 : BEQ .next
  LDA.w SprState, Y : CMP.b #$09 : BNE .next
  LDA.w SprType, Y : CMP.b #Sprite_Minecart : BNE .next
  LDA.w SprAction, Y : CMP.b #$07 : BEQ .next
  LDA.w SprFloor, Y : CMP.b $05 : BNE .next
  LDA.w SprMiscG, Y : CMP.b #$01 : BEQ .next
  LDA.w SprHeight, Y : BNE .next

  LDA.w SprYH, Y : XBA : LDA.w SprY, Y
  REP #$20
  SEC : SBC.b $02 : CLC : ADC.w #$000F
  CMP.w #$001F : BCS .next_m16
  SEP #$20
  LDA.w SprXH, Y : XBA : LDA.w SprX, Y
  REP #$20
  SEC : SBC.b $00 : CLC : ADC.w #$000F
  CMP.w #$001F : BCS .next_m16
  SEP #$20
  SEC
  RTS

.next_m16
  SEP #$20
.next
  DEY : BPL .scan
  CLC
  RTS
}

; =========================================================
; Bump and reverse a moving cart if another active cart blocks the rail
; within 16px ahead (|cross-axis| <= 12px) on the same floor.
; Entry/exit: M8/X8, preserve X, SEC if bounced (direction & action updated).
Minecart_CheckOtherCartCollision:
{
  TXA : STA.b $04
  LDA.w SprX, X  : STA.b $00
  LDA.w SprXH, X : STA.b $01
  LDA.w SprY, X  : STA.b $02
  LDA.w SprYH, X : STA.b $03
  LDA.w SprFloor, X : STA.b $05

  LDY.b #$0F
.scan
  TYA : CMP.b $04 : BEQ .next_near
  LDA.w SprState, Y : CMP.b #$09 : BNE .next_near
  LDA.w SprType, Y : CMP.b #Sprite_Minecart : BNE .next_near
  LDA.w SprAction, Y : CMP.b #$07 : BEQ .next_near
  LDA.w SprFloor, Y : CMP.b $05 : BNE .next_near
  LDA.w SprMiscG, Y : CMP.b #$01 : BEQ .next_near
  LDA.w SprHeight, Y : BNE .next_near

  LDA.w SprYH, Y : XBA : LDA.w SprY, Y
  REP #$20
  SEC : SBC.b $02 : STA.b $06
  CLC : ADC.w #$0010 : CMP.w #$0021 : BCC .y_in_range
.next_m16
  SEP #$20
.next_near
  DEY : BMI .none
  JMP .scan
.none
  CLC
  RTS

.y_in_range
  SEP #$20
  LDA.w SprXH, Y : XBA : LDA.w SprX, Y
  REP #$20
  SEC : SBC.b $00 : STA.b $08
  CLC : ADC.w #$0010 : CMP.w #$0021 : BCS .next_m16

  SEP #$20
  LDA.w SprMiscB, X
  BNE .not_north
    REP #$20
    LDA.b $08 : CLC : ADC.w #$000C : CMP.w #$0019 : BCS .next_m16
    LDA.b $06 : CLC : ADC.w #$0010 : CMP.w #$0011 : BCS .next_m16
    SEP #$20
    JSR Minecart_SetDirectionSouth
    %GotoAction(4)
    JMP .bounced

.not_north
  CMP.b #$01 : BNE .not_east
    REP #$20
    LDA.b $06 : CLC : ADC.w #$000C : CMP.w #$0019 : BCC +
      JMP .next_m16
+   LDA.b $08 : CMP.w #$0011 : BCC +
      JMP .next_m16
+   SEP #$20
    JSR Minecart_SetDirectionWest
    %GotoAction(5)
    BRA .bounced

.not_east
  CMP.b #$02 : BNE .west
    REP #$20
    LDA.b $08 : CLC : ADC.w #$000C : CMP.w #$0019 : BCC +
      JMP .next_m16
+   LDA.b $06 : CMP.w #$0011 : BCC +
      JMP .next_m16
+   SEP #$20
    JSR Minecart_SetDirectionNorth
    %GotoAction(2)
    BRA .bounced

.west
  REP #$20
  LDA.b $06 : CLC : ADC.w #$000C : CMP.w #$0019 : BCC +
    JMP .next_m16
+ LDA.b $08 : CLC : ADC.w #$0010 : CMP.w #$0011 : BCC +
    JMP .next_m16
+ SEP #$20
  JSR Minecart_SetDirectionEast
  %GotoAction(3)

.bounced
  LDA.b #$0A : STA.w $012E
  SEC
  RTS
}

; =========================================================

pushpc

org $0DFA68 ; @hook module=Sprites
  RebuildHUD_Keys:

org $028260 ; @hook module=Sprites
  JSL ResetTrackVars

pullpc

ResetTrackVars:
{
  ; Replaced code.
  JSL.l RebuildHUD_Keys

  LDA.b #$00 : STA.w !MinecartTrackCache
  LDX.b #$40
  .loop
  DEX
    STA.l Minecart_RubbleParking, X
    STA.w !MinecartTrackRoom, X
    STA.w !MinecartTrackX, X
    STA.w !MinecartTrackY, X
  CPX.b #$00 : BNE .loop

  RTL
}

; =========================================================
; Handle the tossing of the cart
; Changes the SprMiscB of the cart to indicate the direction
; the cart is facing and sets the velocity of the cart
; based on the direction it is facing.

Minecart_HandleToss:
{
  LDA.b #$30 : STA.w SprTimerA, X
  ; Check links facing direction $2F and apply velocity
  LDA $2F : CMP.b #$00 : BEQ .toss_north
            CMP.b #$02 : BEQ .toss_south
            CMP.b #$04 : BEQ .toss_east
            CMP.b #$06 : BEQ .toss_west
  .toss_north
    LDA.b #-!DoubleSpeed : STA.w SprYSpeed, X
    LDA #$00 : STA.w SprMiscB, X : STA !SpriteDirection, X
    %GotoAction(1) ; Minecart_WaitVert
    JMP .continue
  .toss_south
    LDA.b #!DoubleSpeed : STA.w SprYSpeed, X
    LDA #$02 : STA.w SprMiscB,       X
    LDA #$01 : STA !SpriteDirection, X
    %GotoAction(1) ; Minecart_WaitVert
    JMP .continue
  .toss_east
    LDA.b #-!DoubleSpeed : STA.w SprXSpeed, X
    LDA #$01 : STA.w SprMiscB,       X
    LDA #$03 : STA !SpriteDirection, X
    %GotoAction(0) ; Minecart_WaitHoriz
    JMP .continue
  .toss_west
    LDA.b #!DoubleSpeed : STA.w SprXSpeed, X
    LDA #$03 : STA.w SprMiscB,       X
    LDA #$02 : STA !SpriteDirection, X
    %GotoAction(0) ; Minecart_WaitHoriz
  .continue
  LDA #$01 : STA.w SprMiscG, X
  LDA #$12 : STA.w SprTimerC, X
  STA.w SprYRound, X : STA.w SprXRound, X
  RTS
}

Minecart_HandleTossedCart:
{
  LDA.w SprMiscG, X : CMP.b #$01 : BNE .not_tossed
    LDA.w SprHeight, X : BEQ .low_enough
      DEC.w SprHeight, X
      RTS
  .low_enough

  LDA.w SprTimerC, X : BNE .not_tossed
    ; Grid-align to 8x8 tile boundary
    LDA.w SprX, X : AND.b #$F8 : STA.w SprX, X
    LDA.w SprY, X : AND.b #$F8 : STA.w SprY, X
    STZ.w SprMiscG, X
    STZ.w SprYSpeed, X
    STZ.w SprXSpeed, X
    STZ.w SprHeight, X

if !ENABLE_MINECART_LIFT_TOSS
    ; After toss landing, read the stop tile to set departure direction.
    ; Same pattern as Init: setup coords in $00-$03, call GetTileAttr.
    LDA.w SprY, X : AND.b #$F8 : STA.b $00
    LDA.w SprYH, X             : STA.b $01
    LDA.w SprX, X : AND.b #$F8 : STA.b $02
    LDA.w SprXH, X             : STA.b $03
    LDA.w SprFloor, X : JSL Sprite_GetTileAttr

    LDA.w SPRTILE
    CMP.b #$B7 : BEQ .toss_goSouth
    CMP.b #$B8 : BEQ .toss_goNorth
    CMP.b #$B9 : BEQ .toss_goEast
    CMP.b #$BA : BEQ .toss_goWest
    ; Not on a stop tile — default to vert wait
    %GotoAction(1)
    RTS
  .toss_goSouth
    LDA.b #South : STA.w SprMiscB, X
    %GotoAction(1) : RTS
  .toss_goNorth
    LDA.b #North : STA.w SprMiscB, X
    %GotoAction(1) : RTS
  .toss_goEast
    LDA.b #East : STA.w SprMiscB, X
    %GotoAction(0) : RTS
  .toss_goWest
    LDA.b #West : STA.w SprMiscB, X
    %GotoAction(0) : RTS
endif

  .not_tossed
  RTS
}

Minecart_HandleLiftAndToss:
{
  ; Parked grounded cart with Link >40px away cannot be lifted/tossed/colliding:
  ; skip heavy Bank $06 ThrownSprite_TileAndSpriteInteraction_long (~9.8k mc/f).
  LDA.w SprMiscG, X : ORA.w SprXSpeed, X : ORA.w SprYSpeed, X
  ORA.w SprHeight, X : ORA.w $0F80, X : BNE .active_toss
  LDA.w SprCollision, X : AND.b #$0F : BNE .active_toss
  REP #$20
  LDA.b $22 : SEC : SBC.w SprCachedX : CLC : ADC.w #$0028 : CMP.w #$0050 : BCS .far_idle
  LDA.b $20 : SEC : SBC.w SprCachedY : CLC : ADC.w #$0028 : CMP.w #$0050 : BCS .far_idle
  SEP #$20
.active_toss
  JSR CheckIfPlayerIsOn : BCC .not_tossing
    LDA.w LinkCarryOrToss : CMP.b #$02 : BNE .not_tossing
      JSR Minecart_HandleToss
  .not_tossing
  JSL Sprite_CheckIfLifted
  JSL Sprite_Move|$800000
  JSR Minecart_HandleTossedCart
  JSL ThrownSprite_TileAndSpriteInteraction_long
  RTS
.far_idle
  SEP #$20
  RTS
}

; =========================================================
; Draw the portion of the cart which is behind the player

Sprite_Minecart_DrawTop:
{
    JSL Sprite_PrepOamCoord|$800000 : BCC .on_screen
      SEC
      RTS
  .on_screen
    LDA #$08
    JSL OAM_AllocateFromRegionB|$800000

    LDA $0DC0, X : CLC : ADC $0D90, X : TAY ; Animation Frame
    LDA .start_index, Y : STA $06

    PHX
    LDX .nbr_of_tiles, Y ; amount of tiles -1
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
    LDA .chr, X : STA ($90), Y
    INY
    LDA .properties, X
if defined("FORTRESS_D9_MECHANICS_DEFINED")
    JSL FortressD9_MinecartOamProps
endif
    STA ($90), Y

    PHY
    TYA : LSR #2 : TAY
    LDA .sizes, X : ORA $0F : STA ($92), Y ; store size in oam buffer
    PLY : INY
  PLX : DEX : BPL .nextTile

  PLX
  CLC
  RTS

  .start_index
    db $00, $02, $04, $06
  .nbr_of_tiles
    db 1, 1, 1, 1
  .x_offsets
    dw -8, 8
    dw -8, 8
    dw -8, 8
    dw -8, 8
  .y_offsets
    dw -12, -12
    dw -11, -11
    dw -8, -8
    dw -7, -7
  .chr
    db $40, $40
    db $40, $40
    db $42, $42
    db $42, $42
  .properties
    db $3D, $7D
    db $3D, $7D
    db $3D, $7D
    db $3D, $7D
  .sizes
    db $02, $02
    db $02, $02
    db $02, $02
    db $02, $02
}

; =========================================================
; Draw the portion of the cart which is in front of the player

Sprite_Minecart_DrawBottom:
{
    ; Reuses $00-$03 already computed by Sprite_Minecart_DrawTop.
    LDA #$08
    JSL OAM_AllocateFromRegionC|$800000

    LDA $0DC0, X : CLC : ADC $0D90, X : TAY;Animation Frame
    LDA .start_index, Y : STA $06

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
    LDA .chr, X : STA ($90), Y
    INY
    LDA .properties, X
if defined("FORTRESS_D9_MECHANICS_DEFINED")
    JSL FortressD9_MinecartOamProps
endif
    STA ($90), Y

    PHY
    TYA : LSR #2 : TAY
    LDA .sizes, X : ORA $0F : STA ($92), Y ; store size in oam buffer
    PLY : INY
  PLX : DEX : BPL .nextTile

  PLX
  CLC
  RTS

  .start_index
    db $00, $02, $04, $06
  .nbr_of_tiles
    db 1, 1, 1, 1
  .x_offsets
    dw -8, 8
    dw -8, 8
    dw -8, 8
    dw -8, 8
  .y_offsets
    dw 4, 4
    dw 5, 5
    dw 8, 8
    dw 9, 9
  .chr
    db $60, $60
    db $60, $60
    db $62, $62
    db $62, $62
  .properties
    db $3D, $7D
    db $3D, $7D
    db $3D, $7D
    db $3D, $7D
  .sizes
    db $02, $02
    db $02, $02
    db $02, $02
    db $02, $02
}

; =========================================================
; Experimental cart shutters (default off). The legacy room-wide opener's
; four synthetic native cases are qualified; the localized $97 gate needs
; its own physical boarding/animation/traversal/reload qualification.
;
; Hook: Tag 0x37 at $01CC14 (vanilla Holes6 routine).
; The old hook at $01CC08 (Holes3/tag 0x34) conflicts with
; Dungeons/crumblefloor_tag.asm — do NOT use that address.
; Note: Tag 0x36 (Holes5) is already repurposed for Minish shutter doors
; (see Dungeons/custom_tag.asm: RoomTag_MinishShutterDoor).
;
; To enable: set !ENABLE_MINECART_CART_SHUTTERS = 1 in
; Config/feature_flags.asm, then assign tag 0x37 to the
; target room(s) in the yaze room header editor.

if !ENABLE_MINECART_CART_SHUTTERS
pushpc
org $01CC14 ; @hook module=Sprites name=RoomTag_CartShutterDispatch kind=jml target=RoomTag_CartShutterDispatch expected_m=8 expected_x=8
  JML RoomTag_CartShutterDispatch
assert pc() <= $01CC18

; Intraroom transition completion runs while room tags are suspended.
; Its unconditional close must honor the same complete-actor hold region.
assert read4($0289F3) == $D00468AD && read1($0289F7) == $0D, "Intraroom shutter close entry moved"
org $0289F3 ; @hook module=Sprites name=CartShutter97_TransitionHold kind=jml target=CartShutter97_TransitionHold expected_m=8 expected_x=8 expected_exit_m=8 expected_exit_x=8
  JML CartShutter97_TransitionHold
  NOP
assert pc() == $0289F8
pullpc

; Reserve one bank-$2C page before the fixed gate. The dynamic sprite
; stream ended at $2CE114 in R8 and is bounded below $2CFA00 in
; all_sprites.asm. The gate retains its $2CFB00 entry and $2CFD00 limit.
pushpc
org $2CFA00
; @abi long_entry expected_m=8 expected_x=8 expected_exit_m=8 expected_exit_x=8
; Called only by the two vertical cart actions with X=slot, Y=direction,
; D=0 and DBR=$31. Retain DBR: DragPlayer's absolute ROM tables are in
; bank $31. X/Y/D/DBR and the full SprCachedX word are preserved; A/P
; are clobbered, as in DragPlayer. Both PHA/PLA execute with A16.
CartShutter97_DragPlayer:
{
  LDA.b $1B : BEQ .plain
  LDA.b $EE : BNE .plain
  LDA.b !LinkInCart : BEQ .plain
  LDA.w SprFloor, X : BNE .plain
  REP #$20
  TXA : AND.w #$00FF : CMP.w !MinecartCurrent : BNE .plain_wide
  LDA.b $A0 : CMP.w #$0097 : BNE .plain_wide
  SEP #$20
  LDA.w SprXH, X : XBA : LDA.w SprX, X
  REP #$20
  CMP.w #$0F78 : BNE .plain_wide
  SEP #$20
  LDA.w SprYH, X : XBA : LDA.w SprY, X
  REP #$20
  CMP.w #$12B0 : BCC .plain_wide
  CMP.w #$1359 : BCS .plain_wide

  ; The paired aperture spans X[$0F78,$0F88). Link's vertical probes
  ; are X+0,+8,+15, so its drag target must be exactly $0F78 here.
  ; Only adjust the temporary target; restore the real cached cart X
  ; before camera handling, overlap checks and stop-position caching.
  LDA.w SprCachedX : PHA
  LDA.w #$0F7A : STA.w SprCachedX
  SEP #$20
  JSL DragPlayer
  REP #$20
  PLA : STA.w SprCachedX
  SEP #$30
  RTL

  .plain_wide
  SEP #$20
  .plain
  JML DragPlayer
}
CartShutter97_DragPlayer_End:
assert pc() <= $2CFB00, "Localized cart drag overlaps fixed cart gate"
pullpc

; Keep this optional gate out of the nearly full bank-$31 sprite stream.
; Bank-$2C dynamic code ends at $2CE113 in the qualified control. Its
; guarded stream bound is in all_sprites.asm; the next fixed region is
; SomariaSocketDoor at $2CFD00, then collision at FE00 and guard at FF00.
pushpc
org $2CFB00
RoomTag_CartShutterDispatch:
{
  REP #$20
  LDA.b $A0 : CMP.w #$0097
  SEP #$20
  BEQ .local_gate
  JML RoomTag_ShutterDoorRequiresCart
  .local_gate
  JML RoomTag_CartShutter97
}
RoomTag_CartShutterDispatch_End:

; Dedicated room contract: one type-$18 shutter, North position8, door
; index0, tile8 x46..49/y36..38, BG1, with its paired upper face
; at x47..48/y27..28. The ordinary key door is index1,
; North position6, so its durable open bit is $0400 & $4000. No other
; room tag may drive shutters here. Vanilla OperateShutterDoors animates
; ALL type-$18/$44 doors; locality depends on this one-shutter layout.
;
; Entry/exit: natural tag JSR, M8/X8, D=0, mirrored low-WRAM DBR.
; A/X/P clobbered; Y, DBR, D, natural return stack, tags/$0E preserved.
; The shared hold predicate uses a balanced JSR/RTS below that stack.
; Room load sets $0468=1; no gate state is persisted or separately cached.
; Changing $0468 and entering submodule05 uses vanilla opening/closing
; graphics, $068C flags and collision at animation step8, ending at16.
;
; Closed: actual mounted A3 slot, layer0, vertical action toward gate.
; Open approach: cart X[$0F78,$0F89), Y[$12B8,$1351), plane $1328.
; Hold: Link OR any live layer0 cart in X[$0F50,$0FB1), Y[$12B0,$1359).
; The wider hold contains the approach and BOTH door faces, with
; >8px clearance for cart OAM x[-8,+23], y[-12,+24], Link and feet/lag.
; This also holds when dismounted, or when a cart is parked in the gate.
; No actor moves while vanilla submodule05 animates. J(48,44) and the
; north terminal(48,20) are outside the cart hold region.
RoomTag_CartShutter97:
{
  SEP #$30

  ; A previously retained selector must not skip the still-locked key
  ; task. Group1 is private to this layout; room77 retains group0.
  REP #$20
  LDA.w $0400 : BIT.w #$4000
  SEP #$20
  BNE .key_open
    LDA.w SwitchRam+1 : BEQ .key_open
    STZ.w SwitchRam+1
  .key_open

  LDA.w $0468 : BNE .closed
  JMP.w .hold

  .idle
  JML $01CC5A

  .closed
  LDA.b $1B : BEQ .idle
  LDA.b $EE : BNE .idle
  LDA.b !LinkInCart : BEQ .idle
  LDX.w !MinecartCurrent : CPX.b #$10 : BCS .idle
  LDA.w SprState, X : CMP.b #$09 : BNE .idle
  LDA.w SprType, X : CMP.b #Sprite_Minecart : BNE .idle
  LDA.w SprFloor, X : BNE .idle
  LDA.w SprAction, X : CMP.b #$02 : BEQ .north
  CMP.b #$04 : BNE .idle

  ; Southbound approaches from north of the shutter plane.
  LDA.w SprYH, X : XBA : LDA.w SprY, X
  REP #$20
  CMP.w #$1328 : BCS .idle_wide
  BRA .approach_y
  .north
  LDA.w SprYH, X : XBA : LDA.w SprY, X
  REP #$20
  CMP.w #$1328 : BCC .idle_wide
  .approach_y
  CMP.w #$12B8 : BCC .idle_wide
  CMP.w #$1351 : BCS .idle_wide
  SEP #$20
  LDA.w SprXH, X : XBA : LDA.w SprX, X
  REP #$20
  CMP.w #$0F78 : BCC .idle_wide
  CMP.w #$0F89 : BCS .idle_wide
  ; A stale mounted flag/slot cannot open while Link is elsewhere.
  LDA.b $22 : CMP.w #$0F68 : BCC .idle_wide
  CMP.w #$0F99 : BCS .idle_wide
  LDA.b $20 : CMP.w #$12B0 : BCC .idle_wide
  CMP.w #$1359 : BCS .idle_wide
  REP #$10
  LDX.w #$0000
  JMP.w .update

  .idle_wide
  SEP #$30
  JMP.w .idle

  .hold
  JSR.w CartShutter97_Hold
  REP #$30
  LDX.w #$0000
  BCS .update
  INX

  .update
  CPX.w $0468 : BEQ .exit
    STX.w $0468
    STZ.w $068E : STZ.w $0690
    SEP #$30
    CPX.b #$00 : BNE .no_sfx
      LDA.b #$1B : STA.w $012F
    .no_sfx
    LDA.b #$05 : STA.b $11
  .exit
  SEP #$30
  JML $01CC5A
}

; No WRAM writes. M8/X8 entry/exit; carry set iff Link or any live cart
; occupies the complete paired-door corridor. A/X/P clobbered; Y/D/DBR
; unchanged. Shared by the ordinary tag and transition-close interception.
CartShutter97_Hold:
{
  SEP #$30
  LDA.b $1B : BEQ .scan_carts
  LDA.b $EE : BNE .scan_carts
  REP #$20
  LDA.b $22 : CMP.w #$0F50 : BCC .scan_carts_wide
  CMP.w #$0FB1 : BCS .scan_carts_wide
  LDA.b $20 : CMP.w #$12B0 : BCC .scan_carts_wide
  CMP.w #$1359 : BCS .scan_carts_wide
  BRA .held

  .scan_carts_wide
  SEP #$20
  .scan_carts
  LDX.b #$0F
  .next_cart
  LDA.w SprState, X : CMP.b #$09 : BNE .skip_cart
  LDA.w SprType, X : CMP.b #Sprite_Minecart : BNE .skip_cart
  LDA.w SprFloor, X : BNE .skip_cart
  LDA.w SprXH, X : XBA : LDA.w SprX, X
  REP #$20
  CMP.w #$0F50 : BCC .skip_cart_wide
  CMP.w #$0FB1 : BCS .skip_cart_wide
  SEP #$20
  LDA.w SprYH, X : XBA : LDA.w SprY, X
  REP #$20
  CMP.w #$12B0 : BCC .skip_cart_wide
  CMP.w #$1359 : BCS .skip_cart_wide
  BRA .held

  .skip_cart_wide
  SEP #$20
  .skip_cart
  DEX : BPL .next_cart
  SEP #$30
  CLC
  RTS
  .held
  SEP #$30
  SEC
  RTS
}

CartShutter97_TransitionHold:
{
  ; Save the original P and full A (including hidden B), then the M8/X8
  ; caller's X. Outside the private held gate, reproduce LDA0468/BNE
  ; with the original C/V/D/I flags and hidden B, not our room comparison.
  PHP
  REP #$20
  PHA
  SEP #$20
  PHX
  REP #$20
  LDA.b $A0 : CMP.w #$0097
  SEP #$20
  BNE .original
  LDA.w $0468 : BNE .original
  JSR.w CartShutter97_Hold
  BCC .original
    PLX
    REP #$20
    PLA
    PLP
    LDA.w $0468
    JML $028A05
  .original
  PLX
  REP #$20
  PLA
  PLP
  LDA.w $0468 : BEQ .vanilla_close
  JML $028A05
  .vanilla_close
  JML $0289F8
}
RoomTag_CartShutter97_End:
assert pc() <= $2CFD00, "Localized cart gate overlaps SomariaSocketDoor"
pullpc
endif

RoomTag_ShutterDoorRequiresCart:
{
  LDA.w !LinkInCart : BEQ .no_cart
    REP #$30
    LDX.w #$0000 : CPX.w $0468 : BEQ .exit
      STZ.w $0468
      STZ.w $068E
      STZ.w $0690
      SEP #$30

      ; SFX3.1B
      LDA.b #$1B : STA.w $012F
      LDA.b #$05 : STA.b $11
    .exit
    SEP #$30
  .no_cart
  JML $01CC5A
}

; =========================================================
; Wave 2A Mechanics (Bank $6C slice $6CCA00..$6CCFFF)
; =========================================================

pushpc
org $6CCA00 ; @manifest-org-bank=$6C
Minecart_Wave2A_Bank6CStart:

; Active mid-ride Roc's Feather jump/flip out of a moving minecart.
; Entry: M=8, X=8, X = active minecart sprite slot.
; Exit:  M=8, X=8, X & DBR preserved; SEC if Link jumped out (cart coasts), CLC otherwise.
Minecart_TryMidRideFeatherJump:
{
  PHB
  LDA.b #$00 : PHA : PLB ; mirror LowRAM for .w sprite reads and LinkItem_JumpFeather ($02C7/$0340)

  LDA.b !LinkInCart : BEQ .no
  TXA : CMP.w !MinecartCurrent : BNE .no
  LDA.b $46 : ORA.b $6C : BNE .no ; already jumping/recoiling or in doorway
  LDA.l RocsFeather : BEQ .no

  ; Check Y press ($F4 & $40) when Y holds Roc's Feather ($11) in eligible form.
  LDA.b $F4 : AND.b #$40 : BEQ .check_x
    LDA.w !Minecart_CurrentMask
    CMP.b #$0D : BEQ .check_x ; FD Y belongs to Astral Helix Tempest
    CMP.b #$0B : BEQ .check_x ; Goron Y belongs to Curl/Roll
    LDA.w $0202 : CMP.b #$11 : BEQ .fire

  .check_x
  ; Check X press ($F6 & $40) when dual bindings have Roc's Feather ($11) on X.
  LDA.b $F6 : AND.b #$40 : BEQ .no
  LDA.w !Minecart_CurrentMask : CMP.b #$0D : BNE .x_mask_ok
    LDA.w $02E4 : BNE .no ; FD Phase 1 cyclone lock
  .x_mask_ok
  LDA.l ItemBindingSavedVersion : CMP.b #$01 : BNE .no
  LDA.l ItemBindingSavedX : CMP.b #$11 : BEQ .fire

  .no
  PLB
  CLC
  RTL

  .fire
  ; Release shared rider state while switching this cart into empty coasting mode.
  STZ.b !LinkInCart
  STZ.w LinkSomaria
  REP #$20
  STZ.w !MinecartCurrent
  SEP #$20
  STZ.b $30 : STZ.b $31
  STZ.w DragYL : STZ.w DragYH
  STZ.w DragXL : STZ.w DragXH

  ; Sync Link's floor plane to the cart before takeoff (0 = BG1, 1 = BG2).
  LDA.w SprFloor, X : STA.b $EE

  LDA.b #!MinecartCoastFlag : STA.w SprMiscG, X
  LDA.w SprDefl, X : ORA.b #$80 : STA.w SprDefl, X ; keep running offscreen until docking
  LDA.b #$24 : STA.w SprTimerA, X

  ; Link_ResetSwimmingState / FeatherFlip_Start must not clobber cart slot X.
  PHX : PHY
  JSL LinkItem_JumpFeather
  PLY : PLX

  ; If no D-pad direction was held, impart forward cart momentum (+-$14) along SprMiscB.
  LDA.b $F0 : AND.b #$0F : BNE .done_vel
    LDA.w SprMiscB, X
    BEQ .vel_north
    CMP.b #$01 : BEQ .vel_east
    CMP.b #$02 : BEQ .vel_south
      LDA.b #$EC : STA.b $28 ; West (-$14)
      BRA .done_vel
    .vel_north
      LDA.b #$EC : STA.b $27 ; North (-$14)
      BRA .done_vel
    .vel_east
      LDA.b #$14 : STA.b $28 ; East (+$14)
      BRA .done_vel
    .vel_south
      LDA.b #$14 : STA.b $27 ; South (+$14)

  .done_vel
  PLB
  SEC
  RTL
}

; Return SEC if an empty coasting cart is within 20 px of the current 512x512 room border
; so it docks cleanly instead of coasting off-screen without transitioning Link.
; Entry: M=8, X=8, X = minecart sprite slot.
; Exit:  M=8, X=8, X & DBR preserved.
Minecart_CheckCoastingBounds:
{
  PHB
  LDA.b #$00 : PHA : PLB

  LDA.w SprXH, X : XBA : LDA.w SprX, X
  REP #$20
  AND.w #$01FF
  CMP.w #$0014 : BCC .out
  CMP.w #$01EC : BCS .out

  SEP #$20
  LDA.w SprYH, X : XBA : LDA.w SprY, X
  REP #$20
  AND.w #$01FF
  CMP.w #$0014 : BCC .out
  CMP.w #$01EC : BCS .out

  SEP #$20
  PLB
  CLC
  RTL

  .out
  SEP #$20
  PLB
  SEC
  RTL
}

; Called from LinkItem_JumpFeather whenever Link fires Roc's Feather (Y or X)
; during Player_Main while !LinkInCart != 0. Cleanly dismounts Link before
; Sprite_Minecart_Long runs so the cart coasts unmounted on that very frame.
; Entry/Exit: M=8, X=8, preserves X, Y, DBR.
Minecart_OnPlayerFeatherJump:
{
  PHB : PHX : PHY
  LDA.b #$00 : PHA : PLB ; mirror LowRAM for .w sprite reads and Drag* clears

  LDA.b !LinkInCart : BEQ .done
  LDX.w !MinecartCurrent

  ; Always clear rider attachment and stale drag accumulators.
  STZ.b !LinkInCart
  STZ.w LinkSomaria
  REP #$20
  STZ.w !MinecartCurrent
  SEP #$20
  STZ.b $30 : STZ.b $31
  STZ.w DragYL : STZ.w DragYH
  STZ.w DragXL : STZ.w DragXH

  CPX.b #$10 : BCS .done
  LDA.w SprFloor, X : STA.b $EE

  ; Only transition into empty coasting if cart slot X is currently moving (Act 2..5).
  LDA.w SprAction, X : CMP.b #$02 : BCC .done
  CMP.b #$06 : BCS .done
  LDA.b #!MinecartCoastFlag : STA.w SprMiscG, X
  LDA.w SprDefl, X : ORA.b #$80 : STA.w SprDefl, X ; keep running offscreen until docking
  LDA.b #$24 : STA.w SprTimerA, X

  ; If no D-pad direction was held, impart forward cart momentum (+-$14) along SprMiscB.
  LDA.b $F0 : AND.b #$0F : BNE .done
    LDA.w SprMiscB, X
    BEQ .vel_north
    CMP.b #$01 : BEQ .vel_east
    CMP.b #$02 : BEQ .vel_south
      LDA.b #$EC : STA.b $28 ; West (-$14)
      BRA .done
    .vel_north
      LDA.b #$EC : STA.b $27 ; North (-$14)
      BRA .done
    .vel_east
      LDA.b #$14 : STA.b $28 ; East (+$14)
      BRA .done
    .vel_south
      LDA.b #$14 : STA.b $27 ; South (+$14)

  .done
  PLY : PLX : PLB
  RTL
}

incsrc "Sprites/Objects/minecart_gate.asm"
; Pilot lane speeds in signed 4.4 px/frame. Outside the marked straight or
; approach the calling movement action has already loaded the ordinary speed.
!D6CartHaulSpeed = 56            ; 3.5 px/frame
!D6CartApproachSpeed = 48        ; 3 px/frame

; Horizontal rail in $87, row 26, columns 20 through 37. Either direction
; gets an uninterrupted straight. The station and the junction have 6
; ordinary-speed tiles at their ends. Coordinates are world pixels.
D6Cart_HaulSpeed:
{
  LDA.b $1B : BEQ .done
  REP #$20
  LDA.b $A0 : CMP.w #$0087 : BNE .restore
  LDA.w SprCachedY : AND.w #$FFF8 : CMP.w #$10D0 : BNE .restore
  LDA.w SprCachedX : CMP.w #$0EA0 : BCC .restore
  CMP.w #$0F30 : BCS .restore
  SEP #$20
  LDA.w SprXSpeed, X : BMI .west
  LDA.b #!D6CartHaulSpeed : BRA .set
  .west
  LDA.b #-!D6CartHaulSpeed
  .set
  STA.w SprXSpeed, X
  RTL

  .restore
  SEP #$20
  .done
  RTL
}

; Northbound approach in $77, column 44, rows 38 through 48. The slow
; approach includes the whole decision cell. The exit arm returns to 4.
D6Cart_ApproachSpeed:
{
  LDA.b $1B : BEQ .done
  REP #$20
  LDA.b $A0 : CMP.w #$0077 : BNE .restore
  LDA.w SprCachedX : AND.w #$FFF8 : CMP.w #$0F60 : BNE .restore
  LDA.w SprCachedY : CMP.w #$0F30 : BCC .restore
  CMP.w #$0F88 : BCS .restore
  SEP #$20
  LDA.b #-!D6CartApproachSpeed : STA.w SprYSpeed, X
  RTL

  .restore
  SEP #$20
  .done
  RTL
}

; D6 Brakeman express (Dungeons/d6_crew_systems.asm, D6.md item 1). With the
; Brakeman rescued and the $87 express lever engaged, a ridden Track 3 cart
; runs at twice the ordinary speed in $88 and $87, in every direction, so the
; long ride past the island visibly takes half the time. 6 px/frame stays
; under the 8 px track cell, so no stop, corner or junction is skipped.
; Called after the move action has loaded its speed. Coasting carts and
; every other track keep their speed. Entry/exit M=8 X=8, X = cart slot.
!D6CartExpressSpeed = 96          ; 6 px/frame
D6Cart_ExpressSpeed:
{
  LDA.b $1B : BEQ .done
  LDA.b $A1 : BNE .done
  LDA.b $A0 : CMP.b #$87 : BEQ .room
  CMP.b #$88 : BNE .done
  .room
  LDA.w SprSubtype, X : CMP.b #$03 : BNE .done
  LDA.w SprMiscG, X : CMP.b #!MinecartCoastFlag : BEQ .done
  JSL D6CrewSystems_ExpressActive : BCC .done
  LDA.w SprMiscB, X : BEQ .north
  CMP.b #$01 : BEQ .east
  CMP.b #$02 : BEQ .south
    LDA.b #-!D6CartExpressSpeed : STA.w SprXSpeed, X : RTL
  .north
    LDA.b #-!D6CartExpressSpeed : STA.w SprYSpeed, X : RTL
  .east
    LDA.b #!D6CartExpressSpeed : STA.w SprXSpeed, X : RTL
  .south
    LDA.b #!D6CartExpressSpeed : STA.w SprYSpeed, X
  .done
  RTL
}

; Vertical rails span 16 px [SprCachedX, SprCachedX+15], matching Link's
; vertical collision probes (X+0, X+8, X+15). DragPlayer targets SprCachedX-2,
; which snags Link's left probe on tight 16px vertical passages ($89 N seam
; col 14-15, $79 S corridor col 14-15). Offset the temporary drag target by
; +2 during DragPlayer so Link tracks SprCachedX cleanly, then restore.
; @abi long_entry expected_m=8 expected_x=8 expected_exit_m=8 expected_exit_x=8
Minecart_DragPlayerVert:
{
  REP #$20
  LDA.w SprCachedX : PHA
  CLC : ADC.w #$0002 : STA.w SprCachedX
  SEP #$20
  JSL DragPlayer
  REP #$20
  PLA : STA.w SprCachedX
  SEP #$30
  RTL
}

Minecart_Wave2A_Bank6CEnd:
assert pc() <= $6CD000, "Minecart Wave 2A Bank $6C routines exceeded $6CCFFF"
pullpc

; =========================================================

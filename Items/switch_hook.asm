; =========================================================
; Switch Hook prototype: exchange with a stationary ice block or statue.
; Ordinary Hookshot/Goldstar retain their existing collision path.
;
; Target contract: live $D5 ice block or native $1C movable statue,
; grounded, stopped, same dungeon room/layer or same overworld area,
; within 128px, and safe floor under both footprints. The Elegy of Stone
; echo ($1C with SprFrame=!Stone_Marker) is not pushable and is never a target.
; Ruling 2026-10-19: "Ice blocks + statues" (no pots, no enemies).
; Step 4 (2026-11-12, scawful "Go step 4"): ordinary small enemies from
; SwitchHook_Enemies swap too. An enemy is frozen (vanilla stun state $0B,
; timers held) from the latch until the beat ends, then stunned ~1 s with
; the vanilla stun convention ($0DD0=$0B, $0DF0=$40, $0B58 timer).
; Step 5 (2026-11-15, "Like ages please"): pots and bushes are tile
; targets. The tip lifts the tile into a vanilla throwable sprite ($EC),
; the beat swaps with it, then the sprite breaks on landing (debris + SFX).
; Signs and glove rocks are refused. Overworld / Special Overworld
; (modules $09 / $0B, $1B=0):
; the place key is area $8A instead of room $A0, there is no layer check,
; every submodule cancels, and the overworld floor list allows plain walkable
; ground (plus deep water $08 while in Zora $02 or Mermaid $0E form).
; Link's landing must sit 16px inside the area's transition thresholds,
; so the camera never needs to cross an area edge; Overworld_OperateCameraScroll
; stops at the area bounds.
; Link's feet occupy sprite Y+8..15, so Link Y = block Y-8.
; Both actors recompute $0642 from their own position every active frame,
; after Ancilla_Main, so a moved statue presses or releases a plate itself.
;
; Swap beat (Oracle of Ages, oracles-disasm object/switchHook): the hook
; clings 17 frames, then Link and the target rise 16 frames, exchange in
; one frame, fall 16 frames. From the swap on, the camera steps (vanilla
; Underworld_HandleCamera, called from a Module07 hook because the hook
; state zeroes $30/$31) until Link is in the follow box or the room limit
; stops it; only then does the chain end and control return.
; Link never moves through space, so no $037E drag is involved.
;
; $0268       : beat counter (0 = no beat; read only while shot tag is active)
; $0269       : target sprite slot
; $026A/$026B : $E2/$E8 low bytes seen on the previous beat frame
; $026C       : 1 when the latched target is an enemy (step 4)
; $026D       : slot+1 of last swapped enemy (0 = none)
; $026E       : swapped enemy type
; $026F-$0270 : 16-bit dungeon room word of last swapped enemy
; SwitchHook_TileFlag ($7ECF30) : 1 when the latched target is a pot/bush tile ($EC)
; $07F8       : active-shot tag ($A5, zero otherwise)
; $07F9-$07FA : launch place key (dungeon room $A0, or overworld area $8A)
; $07FB       : launch layer
; $07FC       : launch module
; $07FD       : Bombchu wall-following state (owned by Items/bombchu.asm)
; $07FE       : Bombchu allocator latch (owned by Items/bombchu.asm)
; $07FF       : Garo lunge timer (owned by Masks/garo_mask.asm)
; The latch is shot-owned, never inferred from the current menu icon.
; =========================================================

; goldstar.asm leaves its expanded cursor on the pushpc stack.
pullpc

!SwitchHookActive = $07F8
!SwitchHookRoom   = $07F9
!SwitchHookLayer  = $07FB
!SwitchHookMode   = $07FC
!SwitchHookTag    = $A5
!SwitchHookStatue = $1C               ; usdasm Sprite_1C_Statue ($06C0E8)
!SwitchHookBeat   = $0268             ; vanilla free RAM $0224-$027F
!SwitchHookTarget = $0269
!SwitchHookCamX   = $026A
!SwitchHookCamY   = $026B
!SwitchHookEnemy  = $026C             ; 1 = latched target is an enemy
!SwitchHookHeld   = $026D             ; slot+1 of the last swapped enemy (0 = none)
!SwitchHookHeldType = $026E           ; its sprite type at the swap
!SwitchHookHeldRoom = $026F           ; full dungeon room word at the swap ($026F-$0270)
if not(defined("SWITCH_HOOK_WRAM_DEFINED"))
  SwitchHook_TileFlag = $7ECF30
endif
!SwitchHookTile   = SwitchHook_TileFlag ; 1 = latched pot/bush throwable ($EC)
!SwitchHookStun   = $20               ; $0B58 after landing: ~64 frames
!SwitchHookCling  = 17                ; Ages: 1+4+4+4+4 cling frames
!SwitchHookRise   = 16                ; Ages: z -1/frame for 16 frames
!SwitchHookSwap   = !SwitchHookCling+!SwitchHookRise+1
!SwitchHookLand   = !SwitchHookSwap+16

; Vanilla lift/spawn entry points (same contracts as Sprites/Players/player2.asm).
!SH_LiftOffY_UW   = $01D9BA           ; Underworld_LiftAndReplaceLiftable.offset_y
!SH_LiftOffX_UW   = $01D9C2
!SH_LiftOffY_OW   = $07D365           ; LiftableCheckOffset_Y
!SH_LiftOffX_OW   = $07D36D
!SH_IdentifyUW    = $01D748           ; Underworld_CheckForAndIDLiftableTile
!SH_LiftUW        = $01D9EC           ; Underworld_LiftAndReplaceLiftable
!SH_LiftOW        = $1BBF9D           ; Overworld_HandleLiftableTiles
!SH_TossKinds     = $07B1AD           ; LinkToss_liftable_tiles
!SH_SpawnSilent   = $068156           ; Sprite_SpawnThrowableTerrain_silently
!SH_BreakSFX      = $1E               ; SFX2.1E: pot/bush shatter (ThrownItemSFX kind 2)

assert !SwitchHookHeldRoom+1 < $0280, "Switch Hook exceeds its low-WRAM reservation"
assert !SwitchHookTile < $7ED000, "Switch Hook tile flag exceeds its WRAM reservation"

pushpc
; @hook SwitchHook_ResetSprite kind=jsl target=SwitchHook_ResetSprite
; @source usdasm/bank_0D.asm:SpritePrep_ResetProperties ($0DB871)
; @assumption M/X=8, DBR=$0D, X=slot. Normal and dynamic initialization
; share this reset, including same-type reuse before the next gameplay tick.
assert read3($0DB871) == $0F009E, "Sprite reset entry moved"
assert read3($0DB874) == $0E909E, "Sprite reset continuation moved"
org $0DB871
  JSL SwitchHook_ResetSprite
  NOP #2
assert pc() == $0DB877, "Switch Hook sprite reset gateway exceeds six bytes"

; @hook SwitchHook_AncillaEntry kind=jml target=SwitchHook_AncillaEntry
; @source usdasm/bank_08.asm:Ancilla1F_Hookshot ($08BD74)
; @assumption M=8, X=8, DBR=$08, X=ancilla slot.
; Link state $13 skips Link_HandleYItem, so the flight owns its own cleanup.
; Replaces LDA $11 / BNE .just_draw.
assert read2($08BD74) == $11A5, "Vanilla hookshot entry moved"
org $08BD74
  JML SwitchHook_AncillaEntry
assert pc() == $08BD78, "Switch Hook entry gateway exceeds four bytes"

; @hook SwitchHook_SpriteContact kind=jml target=SwitchHook_SpriteContact
; @source usdasm/bank_08.asm:Hookshot_Extending.do_bother ($08BDD7)
; @assumption M=8, X=8, DBR=$08, X=ancilla slot; entered by JSR caller.
; Replaces JSR Ancilla_CheckSpriteCollision / BCC .ignore_collision.
assert read3($08BDD7) == $8D6820, "Vanilla hookshot sprite collision call moved"
org $08BDD7
  JML SwitchHook_SpriteContact
  NOP
assert pc() == $08BDDC, "Switch Hook collision gateway exceeds five bytes"

; @hook SwitchHook_TileAnchor kind=jml target=SwitchHook_TileAnchor
; @source usdasm/bank_08.asm:Hookshot_ExtraCollisionLogic ($08BECA)
; @assumption M=8, X=8, DBR=$08, X=ancilla slot.
; Replaces LDA $0C5E,X / CMP #$04. Switch Hook never pulls Link to walls.
assert read3($08BECA) == $0C5EBD, "Vanilla hookshot anchor check moved"
org $08BECA
  JML SwitchHook_TileAnchor
  NOP
assert pc() == $08BECF, "Switch Hook anchor gateway exceeds five bytes"

; @hook SwitchHook_DungeonCamera kind=jsl target=SwitchHook_DungeonCamera
; @source usdasm/bank_02.asm:Module07_Dungeon ($0287E5)
; @assumption Runs every Module07 frame after Link and Underworld_HandleCamera,
; before LDA $E2 : PHA saves the camera around Sprite_Main.
; Replaces REP #$21 : LDA $E2; the target ends with the same two instructions.
assert read2($0287E5) == $21C2, "Vanilla Module07 camera save moved"
assert read2($0287E7) == $E2A5, "Vanilla Module07 camera save moved"
assert read1($028053) == $6B, "Switch Hook camera RTL trampoline moved"
org $0287E5
  JSL SwitchHook_DungeonCamera
assert pc() == $0287E9, "Switch Hook camera gateway exceeds four bytes"

; @hook SwitchHook_OverworldCamera kind=jsl target=SwitchHook_OverworldCamera
; @source usdasm/bank_02.asm:Module09_00_PlayerControl ($02A5CC)
; @assumption M=8, X=8; runs every Module09 player-control frame after
; Link_Main, before JSR Overworld_OperateCameraScroll and the ZS hook at
; $02A5D3 (entrances, OverworldHandleTransitions).
; Replays JSL Graphics_LoadChrHalfSlot; skips the following JSR only on
; frames where the target already ran Overworld_OperateCameraScroll.
assert read1($02A5CC) == $22, "Vanilla Module09 chr half-slot call moved"
assert read3($02A5CD) == $00E3FA, "Vanilla Module09 chr half-slot call moved"
assert read3($02A5D0) == $BB9020, "Vanilla Module09 camera scroll call moved"
org $02A5CC
  JSL SwitchHook_OverworldCamera
assert pc() == $02A5D0, "Switch Hook overworld camera gateway exceeds four bytes"
pullpc

; M=8 on entry. Returns M=16, A = place key: dungeon room $A0, or
; overworld area $8A. X/Y untouched.
SwitchHook_PlaceKey:
{
  LDA.b $1B : BEQ .overworld
  %a16()
  LDA.b $A0
  RTS
  .overworld
  %a16()
  LDA.b $8A : AND.w #$00FF
  RTS
}

; Shared Switch Hook ownership/selection check (M/X=8, DBR mirrors low WRAM).
; Accepts col 21 Switch Hook ($20, SwitchHookCol21Owned == 1) exclusively so
; Hookshot slot $03 never hijacks into Switch Hook.
; Out: C=1 allowed, C=0 refused. Preserves X, Y.
SwitchHook_ItemAllowed:
{
  LDA.w $0304 : CMP.b #$0E : BNE .no
  %SelectedItem()
if defined("COL21_ITEMS_SRAM_DEFINED")
  CMP.b #$20 : BNE .no
    LDA.l SwitchHookCol21Owned : CMP.b #$01 : BNE .no
    SEC : RTS
endif
  .no
  CLC : RTS
}

; Called once from BeginGoldstarOrHookshot, before ancilla creation.
; Entry/exit: preserve full A/X/Y, P and DBR; no caller scratch used.
SwitchHook_Init:
{
  PHP : REP #$30 : PHA : PHX : PHY : PHB
  PHK : PLB : SEP #$30
  STZ.w !SwitchHookActive
  JSR SwitchHook_ItemAllowed : BCC .done
  STZ.w !SwitchHookBeat
  STZ.w !SwitchHookTarget
  LDA.b #$00 : STA.l !SwitchHookTile
  LDA.b $10 : STA.w !SwitchHookMode
  LDA.b $EE : STA.w !SwitchHookLayer
  JSR SwitchHook_PlaceKey
  STA.w !SwitchHookRoom
  %a8()
  LDA.b #!SwitchHookTag : STA.w !SwitchHookActive
  .done
  PLB : REP #$30 : PLY : PLX : PLA : PLP
  RTL
}

; The vanilla hookshot completion path calls this even after a missed shot.
; Entry/exit: A/X/Y/DBR/P preserved, works with either accumulator width.
SwitchHook_Clear:
{
  PHP : REP #$30 : PHA : PHX : PHY : SEP #$30
  LDA.w !SwitchHookActive : CMP.b #!SwitchHookTag : BNE .idle
  LDA.w !SwitchHookBeat : BEQ .idle
  ; Abort or finish: put both actors back on the ground.
  LDY.w !SwitchHookTarget
  LDA.b #$00 : STA.w SprHeight,Y
  LDA.l !SwitchHookTile : BEQ .not_tile
  ; Ages break-on-land (also cleans up an aborted lift): shatter $EC.
  JSR SwitchHook_SmashTileTarget
  BRA .grounded
  .not_tile
  LDA.w !SwitchHookEnemy : BEQ .grounded
  ; Enemy: leave the freeze as a short vanilla stun (only if still frozen).
  LDA.w SprState,Y : CMP.b #$0B : BNE .grounded
  LDA.b #!SwitchHookStun : STA.w SprStunTimer,Y
  LDA.b #$40 : STA.w SprTimerA,Y
  LDA.b #$00 : STA.w SprTimerF,Y
  .grounded
  STZ.b $24 : STZ.b $25
  STZ.b $30 : STZ.b $31
  STZ.w !SwitchHookBeat
  .idle
  STZ.w !SwitchHookActive
  STZ.w !SwitchHookEnemy
  LDA.b #$00 : STA.l !SwitchHookTile
  STZ.w !SwitchHookRoom : STZ.w !SwitchHookRoom+1
  STZ.w !SwitchHookLayer : STZ.w !SwitchHookMode
  REP #$30 : PLY : PLX : PLA
  PLP
  RTL
}

; Root gameplay tick calls this before item/sprite processing.
; Cancels the owned chain on transition, equipment/mask action change or
; room/layer change. A missing chain only clears the latch; the vanilla
; completion path retains ownership of its normal recovery animation.
; Entry/exit: full A/X/Y, P, DBR preserved; no caller scratch used.
SwitchHook_Tick:
{
  PHP : REP #$30 : PHA : PHX : PHY : PHB
  PHK : PLB : SEP #$30
  LDA.w !SwitchHookActive : CMP.b #!SwitchHookTag : BEQ .active
  JMP .done
  .active
  LDA.b $10 : CMP.w !SwitchHookMode : BNE .cancel
  LDA.b $11 : BEQ .submodule_ok
  ; A swapped statue or Link can trip a plate room tag mid-beat. Those
  ; in-room submodules pause the beat (AncillaEntry) instead of cancelling;
  ; every transition submodule still cancels.
  LDA.w !SwitchHookBeat : BEQ .cancel
  LDA.b $10 : CMP.b #$07 : BNE .cancel    ; overworld: every submodule cancels
  LDA.b $11
  CMP.b #$05 : BEQ .submodule_ok          ; Module07_05_ControlShutters
  CMP.b #$16 : BEQ .submodule_ok          ; Module07_16_UpdatePegs
  CMP.b #$17 : BNE .cancel                ; Module07_17_PressurePlate
  .submodule_ok
  JSR SwitchHook_ItemAllowed : BCC .cancel
  LDA.b $1B : BEQ .place                  ; layer is a dungeon key only
  LDA.b $EE : CMP.w !SwitchHookLayer : BNE .cancel
  .place
  JSR SwitchHook_PlaceKey
  CMP.w !SwitchHookRoom
  %a8()
  BNE .cancel
  LDX.b #$04
  .chain
  LDA.w $0C4A,X : CMP.b #$1F : BEQ .done
  DEX : BPL .chain
  JSL SwitchHook_Clear
  BRA .done
  .cancel
  LDX.b #$04
  .delete
  LDA.w $0C4A,X : CMP.b #$1F : BNE .next
  STZ.w $0C4A,X
  .next
  DEX : BPL .delete
  STZ.w $037E : STZ.w $037B : STZ.w $0300 : STZ.w $0112
  LDA.w $037A : AND.b #$FB : STA.w $037A
  LDA.b $3A : AND.b #$BF : STA.b $3A
  LDA.b $50 : AND.b #$FE : STA.b $50
  LDA.b $5D : CMP.b #$13 : BNE .clear
  STZ.b $5D
  .clear
  JSL SwitchHook_Clear
  .done
  PLB : REP #$30 : PLY : PLX : PLA : PLP
  RTL
}

; Called by Goldstar_SetChainProperties after ordinary OAM flags are formed.
; M=8; preserves X/Y/DBR and all flags. Active Switch Hook uses OAM Pal 2 ($04:
; sapphire/sky-blue/warm gold/white, LW=DW invariant) for the Ages Pincer Claw & chain!
SwitchHook_ChainProperties:
{
  PHP : PHA
  LDA.w !SwitchHookActive : CMP.b #!SwitchHookTag : BNE .ordinary
  PLA : AND.b #$F1 : ORA.b #$04
  PLP : RTL
  .ordinary
  PLA : PLP : RTL
}

SwitchHook_AncillaEntry:
{
  JSL SwitchHook_Tick
  LDA.w $0C4A,X : CMP.b #$1F : BNE .deleted
  LDA.w !SwitchHookActive : CMP.b #!SwitchHookTag : BNE .flight
  LDA.w !SwitchHookBeat : BEQ .flight
  LDA.b $11 : BEQ .beat       ; plate/shutter/peg submodule: hold the beat
  LDA.w !SwitchHookBeat : CMP.b #!SwitchHookCling+1 : BCS .deleted
  BRA .paused                 ; draw as the beat would: hook only while clinging
  .beat
  JSL SwitchHook_Beat
  BCC .deleted                ; hidden frame, or the beat ended
  .paused
  JML $08BD9C                 ; draw the clinging hook only
  .flight
  LDA.b $11 : BNE .paused
  JML $08BD78
  .deleted
  JML $08BDA2
}

SwitchHook_SpriteContact:
{
  LDA.w !SwitchHookActive : CMP.b #!SwitchHookTag : BEQ .switch
  JSL Ancilla_CheckSpriteCollision_long
  BCC .continue
  JML $08BDDC                 ; preserve original collision result branch
  .continue
  JML $08BDFD
  .switch
  JSL SwitchHook_TryExchange
  BCS .beat
  LDA.w $0C54,X : BNE .continue       ; retracting after blocked landing on a swappable target
  JSL SwitchHook_TryTileExchange
  BCS .beat
  ; Non-swap hit (pickups $D8..$E5, Crystal/Minecart switches, Helmet Chuchus, bosses,
  ; flying/reeling enemies): fall through to vanilla Hookshot sprite collision!
  JSL Ancilla_CheckSpriteCollision_long
  BCC .continue
  JML $08BDDC
  .beat
  JML $08BD9C                 ; beat started: draw the clinging hook only
}

SwitchHook_TileAnchor:
{
  ; Switch Hook retains vanilla Hookshot $02F6 & $03 anchor grapple-pull parity
  ; (posts, chests, blocks, switches) when no swap target was latched!
  LDA.w $0C5E,X : CMP.b #$04  ; replay original five bytes
  JML $08BECF
}

; M/X=8, DBR can be $08 or our code bank; X=hookshot ancilla.
; Calling this twice must not reverse an already retracting chain.
SwitchHook_Retract:
{
  LDA.w $0C54,X : BNE .done
  LDA.b #$01 : STA.w $0C54,X
  LDA.w $0C22,X : EOR.b #$FF : INC : STA.w $0C22,X
  LDA.w $0C2C,X : EOR.b #$FF : INC : STA.w $0C2C,X
  .done
  RTS
}

; Entry: M/X=8, X=ancilla; exit same widths, X/Y/DBR preserved, carry=swap.
; Scratch $00-$0F belongs to the ancilla collision caller at this boundary.
; $0A/$0C hold target Y/X, $0E target slot, $0F ancilla slot.
SwitchHook_TryExchange:
{
  PHB : PHK : PLB : PHX : PHY
  STX.b $0F
  JSR SwitchHook_ContextValid : BCC .no_swap
  LDY.b #$0F
  .next
  JSR SwitchHook_TargetValid : BCS .exchange
  LDA.w $0C54,X : BNE .no_swap
  DEY : BPL .next
  .no_swap
  PLY : PLX : PLB : CLC : RTL
  .exchange
  ; Start the swap beat. Positions change only on the hidden swap frame.
  LDA.b #$00 : STA.l !SwitchHookTile
  TYA : STA.w !SwitchHookTarget
  LDA.b #$01 : STA.w !SwitchHookBeat
  LDA.b $E2 : STA.w !SwitchHookCamX
  LDA.b $E8 : STA.w !SwitchHookCamY
  STZ.b $30 : STZ.b $31
  STZ.w $037E
  LDA.b #$01 : STA.w $037B    ; Link stays unhittable for the whole beat
  LDA.w !SwitchHookEnemy : BEQ .committed
  JSR SwitchHook_FreezeEnemy  ; no AI or contact damage from this frame on
  .committed
  PLY : PLX : PLB : SEC : RTL
}

; One beat frame. Entry M/X=8, X=ancilla; exit M/X=8, X preserved.
; Carry set: draw the clinging hook. Carry clear: draw nothing (the chain
; may have been deleted). Scratch $00-$0F is free at the ancilla boundary.
SwitchHook_Beat:
{
  PHB : PHK : PLB : PHY
  LDA.b $5D : CMP.b #$13 : BNE .abort
  LDY.w !SwitchHookTarget
  LDA.l !SwitchHookTile : BNE .tile
  LDA.w !SwitchHookEnemy : BNE .enemy
  LDA.w SprState,Y : CMP.b #$09 : BNE .abort
  BRA .alive
  .tile
  ; Pot/bush $EC must stay in carried-like state $0A. State $09 runs
  ; ThrowableScenery land → TransmuteToDebris on the first Sprite_Main tick.
  LDA.w SprState,Y : CMP.b #$0A : BNE .abort
  LDA.w SprType,Y : CMP.b #$EC : BNE .abort
  BRA .alive
  .enemy
  ; A killed or otherwise released enemy (state left $0B) cancels the beat.
  LDA.w SprState,Y : CMP.b #$0B : BNE .abort
  LDA.w SprHealth,Y : BEQ .abort
  JSR SwitchHook_FreezeEnemy
  .alive
  LDA.w !SwitchHookBeat : CMP.b #$FF : BEQ .finish  ; settle safety cap
  INC : STA.w !SwitchHookBeat
  CMP.b #!SwitchHookCling : BCC .cling
  BEQ .cling
  CMP.b #!SwitchHookSwap : BCC .rise
  BEQ .swap
  CMP.b #!SwitchHookLand+1 : BCC .fall
  ; Landed: wait until the camera stopped moving on the previous frame.
  LDA.b $E2 : CMP.w !SwitchHookCamX : BNE .camera
  LDA.b $E8 : CMP.w !SwitchHookCamY : BNE .camera
  .finish
  STZ.w $0C4A,X
  STZ.w $037B
  JSL SwitchHook_Clear
  PLY : PLB : CLC : RTL
  .abort
  STZ.w $0C4A,X
  STZ.w $037B                 ; Link left $13; its exit path will not clear it
  JSL SwitchHook_Clear
  PLY : PLB : CLC : RTL
  .cling
  PLY : PLB : SEC : RTL
  .rise
  SEC : SBC.b #!SwitchHookCling
  JSR SwitchHook_SetHeight
  PLY : PLB : CLC : RTL
  .swap
  JSR SwitchHook_Exchange
  BRA .camera
  .fall
  EOR.b #$FF : SEC : ADC.b #!SwitchHookLand   ; A = Land - counter
  JSR SwitchHook_SetHeight
  .camera
  ; SwitchHook_DungeonCamera steps the camera before Sprite_Main; record
  ; this frame's result so the next landed frame can see it stopped.
  LDA.b $E2 : STA.w !SwitchHookCamX
  LDA.b $E8 : STA.w !SwitchHookCamY
  PLY : PLB : CLC : RTL
}

; Module07 at $0287E5, after Link and the vanilla camera, before the
; $E2 save/restore around Sprite_Main (an ancilla-side $E2 write is lost).
; LinkState_Hookshotting zeroes $30/$31, so the vanilla camera never moves
; during the beat; from the swap frame on, feed it Link's box offset here.
; Underworld_HandleCamera is JSR-only and ends in RTS: the pushed vanilla
; RTL at $028053 returns to us. Bank $2B DB maps $06xx.
; Exit: replaced REP #$21 : LDA $E2 (M=16, carry clear, A=$E2).
SwitchHook_DungeonCamera:
{
  PHP
  REP #$30
  PHX : PHY
  PHB : PHK : PLB
  SEP #$30
  ; Module07 reaches this after every submodule, including transitions and
  ; non-default Link states. Unlike the item tick, this is not mask-gated.
  JSR SwitchHook_HeldEnemyValid
  LDA.w !SwitchHookActive : CMP.b #!SwitchHookTag : BNE .chk_beetle_uw
  LDA.w !SwitchHookBeat : CMP.b #!SwitchHookSwap : BCC .done
  LDA.b $5D : CMP.b #$13 : BNE .done
  LDA.b $11 : BNE .done
.do_uw_step
  JSR SwitchHook_CameraStep
.uw_scroll
  LDA.b $30 : ORA.b $31 : BEQ .done
  PHK : PEA.w .return-1
  PEA.w $8052                 ; $02:8053 RTL - 1
  JML $02BA31                 ; Underworld_HandleCamera
  .return
  SEP #$30
  STZ.b $30 : STZ.b $31
  .done
  PLB
  REP #$30
  PLY : PLX
  PLP
  REP #$21 : LDA.b $E2
  RTL
.chk_beetle_uw
if defined("COL21_ITEMS_WRAM_DEFINED")
  LDA.l Beetle_Active : BEQ .done
  LDA.b $11 : BNE .done
  LDA.l Beetle_Active : CMP.b #$02 : BNE .beetle_fly_uw
    LDA.b $E2 : STA.l Beetle_CamPrevX
    LDA.b $E8 : STA.l Beetle_CamPrevY
    JSR Beetle_DungeonCameraStep
    BRA .uw_scroll
.beetle_fly_uw
  ; Pan dungeon camera smoothly across quadrants following Clockwork Beetle!
  REP #$20
  LDA.b $20 : PHA : LDA.b $22 : PHA : LDA.b $24 : PHA
  LDA.l Beetle_YLo : STA.b $20
  LDA.l Beetle_XLo : STA.b $22
  STZ.b $24
  SEP #$20
  LDA.b $78 : PHA : STZ.b $78
  JSR Beetle_DungeonCameraStep
  LDA.b $30 : ORA.b $31 : BEQ .b_uw_restore
    PHK : PEA.w .b_uw_ret-1
    PEA.w $8052
    JML $02BA31
  .b_uw_ret
  SEP #$30
  STZ.b $30 : STZ.b $31
.b_uw_restore
  PLA : STA.b $78
  REP #$20
  PLA : STA.b $24 : PLA : STA.b $22 : PLA : STA.b $20
  SEP #$20
endif
  BRA .done
}

; Module09 at $02A5CC (see hook above). From the swap frame on, this frame's
; one Overworld_OperateCameraScroll call runs here with Link's follow-box
; offset in $30/$31, then $30/$31 are zeroed so OverworldHandleTransitions
; sees no movement and never starts an edge transition. The camera stops at
; the area bounds ($0600-$0606) on its own; $0416 map streaming is left for
; OverworldHandleTransitions, as in the vanilla frame (portal_rod.asm uses
; the same scroll call). Any other frame returns to the vanilla JSR.
; Exit: M=8, X=8 as the vanilla JSR leaves them; A/X/Y clobbered like it.
SwitchHook_OverworldCamera:
{
  JSL $00E3FA                 ; Graphics_LoadChrHalfSlot (replayed)
  PHP
  PHB : PHK : PLB
  SEP #$30
  STZ.w !SwitchHookHeld       ; dungeon weight cannot follow Link outdoors
  LDA.w !SwitchHookActive : CMP.b #!SwitchHookTag : BNE .chk_beetle_ow
  LDA.w !SwitchHookBeat : CMP.b #!SwitchHookSwap : BCS + : BRL .vanilla : +
  LDA.b $5D : CMP.b #$13 : BEQ + : BRL .vanilla : +
  LDA.b $11 : BEQ + : BRL .vanilla : +
.do_ow_step
  JSR SwitchHook_OverworldCameraStep
.ow_scroll
  JSL Overworld_OperateCameraScroll_Long
  SEP #$30
  STZ.b $30 : STZ.b $31
.skip_vanilla_ow
  PLB : PLP
  ; Return past JSR Overworld_OperateCameraScroll ($02A5D0, 3 bytes).
  PHP
  REP #$20
  LDA.b $02,S : CLC : ADC.w #$0003 : STA.b $02,S
  PLP
  RTL
.chk_beetle_ow
if defined("COL21_ITEMS_WRAM_DEFINED")
  LDA.l Beetle_Active : BEQ .vanilla
  LDA.b $11 : BNE .vanilla
  LDA.l Beetle_Active : CMP.b #$02 : BNE .beetle_fly_ow
    LDA.b $E2 : STA.l Beetle_CamPrevX
    LDA.b $E8 : STA.l Beetle_CamPrevY
    JSR Beetle_OverworldCameraStep
    BRA .ow_scroll
.beetle_fly_ow
  ; Pan overworld camera smoothly across large areas following Clockwork Beetle!
  REP #$20
  LDA.b $20 : PHA : LDA.b $22 : PHA : LDA.b $24 : PHA
  LDA.l Beetle_YLo : STA.b $20
  LDA.l Beetle_XLo : STA.b $22
  STZ.b $24
  SEP #$20
  LDA.b $78 : PHA : STZ.b $78
  JSR Beetle_OverworldCameraStep
  JSL Overworld_OperateCameraScroll_Long
  SEP #$30
  STZ.b $30 : STZ.b $31
  PLA : STA.b $78
  REP #$20
  PLA : STA.b $24 : PLA : STA.b $22 : PLA : STA.b $20
  SEP #$20
  BRA .skip_vanilla_ow
endif
  .vanilla
  PLB : PLP
  RTL
}

; A = height above the floor; Y = target. Lifts both actors the same amount.
SwitchHook_SetHeight:
{
  STA.w SprHeight,Y
  STA.b $24 : STZ.b $25
  RTS
}

; Hidden swap frame. Y = target, X = ancilla; preserves X/Y.
; The source block footprint is Link X, Link Y+8. Swap both bytes.
SwitchHook_Exchange:
{
  LDA.b $21 : STA.b $40       ; old high bytes: quadrant delta for camera
  LDA.b $23 : STA.b $41
  LDA.w SprY,Y : STA.b $0A
  LDA.w SprYH,Y : STA.b $0B
  LDA.w SprX,Y : STA.b $0C
  LDA.w SprXH,Y : STA.b $0D
  LDA.b $22 : STA.w SprX,Y
  LDA.b $23 : STA.w SprXH,Y
  %a16()
  LDA.b $20 : CLC : ADC.w #$0008 : STA.b $00
  LDA.b $0C : STA.b $22 : STA.w $0FC2
  LDA.b $0A : SEC : SBC.w #$0008 : STA.b $20 : STA.w $0FC4
  %a8()
  LDA.b $00 : STA.w SprY,Y
  LDA.b $01 : STA.w SprYH,Y
  LDA.b #$00
  STA.w SprXSpeed,Y : STA.w SprYSpeed,Y
  STA.w SprXRound,Y : STA.w SprYRound,Y
  LDA.w !SwitchHookEnemy : BNE .enemy_state  ; enemy AI state stays intact
  LDA.b #$00
  STA.w SprTimerA,Y : STA.w SprMiscA,Y : STA.w SprMiscC,Y
  BRA .state_done
  .enemy_state
  ; Only dungeon hold plates use the marker; an overworld swap drops it.
  STZ.w !SwitchHookHeld
  LDA.b $1B : BEQ .state_done
  TYA : INC : STA.w !SwitchHookHeld
  LDA.w SprType,Y : STA.w !SwitchHookHeldType
  REP #$20
  LDA.b $A0 : STA.w !SwitchHookHeldRoom
  SEP #$20
  .state_done
  ; Cached reset coordinates deliberately stay at the original puzzle origin.
  STZ.w $0642                 ; block recomputes its switch contact next tick
  LDA.b $2F : EOR.b #$02 : STA.b $2F   ; Ages: Link turns around on swap
  LDA.b $1B : BEQ .no_quadrant      ; dungeon-only: quadrant + room flags
  PHX : PHY
  JSL ApplyLinksMovementToCamera      ; quadrant + camera bounds ($A9/$AA)
  PLY : PLX
  .no_quadrant
  LDA.b $21 : STA.b $40
  LDA.b $23 : STA.b $41
  RTS
}

; Mirrors Underworld_HandleCamera's thresholds: request an 8px step toward
; Link on each axis where he is outside the follow box. The vanilla loop runs
; later this frame, scrolls one pixel per step and stops at room limits.
SwitchHook_CameraStep:
{
  STZ.b $30 : STZ.b $31
  %a16()
  LDA.b $78 : AND.w #$00FF : BEQ .flat
  LDA.b $24 : CMP.w #$FFFF : BNE .height
  .flat
  LDA.w #$0000
  .height
  STA.b $00
  LDA.b $20 : SEC : SBC.b $00 : AND.w #$01FF : CLC : ADC.w #$000C
  STA.b $00
  CMP.w $061A : BCC .not_down
  %a8()
  LDA.b #$08 : STA.b $30
  %a16()
  BRA .horizontal
  .not_down
  LDA.w $0618 : CMP.b $00 : BCC .horizontal
  %a8()
  LDA.b #$F8 : STA.b $30
  %a16()
  .horizontal
  LDA.b $22 : AND.w #$01FF : CLC : ADC.w #$0008
  STA.b $00
  CMP.w $061E : BCC .not_right
  %a8()
  LDA.b #$08 : STA.b $31
  RTS
  .not_right
  LDA.w $061C : CMP.b $00
  %a8()
  BCC .done
  LDA.b #$F8 : STA.b $31
  .done
  RTS
}

; Overworld_OperateCameraScroll ($02BB90) keeps a point, not a box: its
; boundary check sets the up/left limit 2px past the down/right limit
; ($0618 = $061A+2, $061C = $061E+2), and only Link's velocity sign picks
; one side. Walking leaves the reference ($20+12 or $22+8) at limit-1 after
; a down/right scroll and at limit+3 after an up/left scroll. A step that
; tested both sides would bounce between them, so request a step only
; outside that [-1,+3] rest band. Full 16-bit positions; no room mask.
; Entry/exit M=8. Clobbers $00.
SwitchHook_OverworldCameraStep:
{
  STZ.b $30 : STZ.b $31
  %a16()
  LDA.b $78 : AND.w #$00FF : BEQ .flat
  LDA.b $24 : CMP.w #$FFFF : BNE .height
  .flat
  LDA.w #$0000
  .height
  STA.b $00
  LDA.b $20 : SEC : SBC.b $00 : CLC : ADC.w #$000C
  STA.b $00
  SEC : SBC.w #$0004 : CMP.w $061A : BCC .not_down   ; ref >= limit+4
  %a8()
  LDA.b #$08 : STA.b $30
  %a16()
  BRA .horizontal
  .not_down
  LDA.b $00 : CLC : ADC.w #$0002 : CMP.w $061A       ; ref <= limit-2
  BEQ .up : BCS .horizontal
  .up
  %a8()
  LDA.b #$F8 : STA.b $30
  %a16()
  .horizontal
  LDA.b $22 : CLC : ADC.w #$0008
  STA.b $00
  SEC : SBC.w #$0004 : CMP.w $061E : BCC .not_right
  %a8()
  LDA.b #$08 : STA.b $31
  RTS
  .not_right
  LDA.b $00 : CLC : ADC.w #$0002 : CMP.w $061E
  %a8()
  BEQ .left : BCS .done
  .left
  LDA.b #$F8 : STA.b $31
  .done
  RTS
}

; Load max per-frame camera step into $04..$05 (6 px/f on State 2 return, 3 px/f on flight)
; and compute height-adjusted vertical target ref in $00 (leaving M=16, $30=$31=0).
Beetle_PrepCamStep:
{
  STZ.b $30 : STZ.b $31
if defined("COL21_ITEMS_WRAM_DEFINED")
  LDA.l Beetle_Active : CMP.b #$02 : BEQ .ret_spd
    LDA.b #$03 : BRA .spd_ok
.ret_spd
  LDA.b #$06
.spd_ok
else
  LDA.b #$03
endif
  %a16()
  AND.w #$00FF : STA.b $04
  LDA.b $78 : AND.w #$00FF : BEQ .flat
  LDA.b $24 : CMP.w #$FFFF : BNE .height
.flat
  LDA.w #$0000
.height
  STA.b $00
  LDA.b $20 : SEC : SBC.b $00 : CLC : ADC.w #$000C
  RTS
}

; Clamp 16-bit positive excess in A to [1..$04]. M=16.
Beetle_ClampExcess:
{
  CMP.b $04 : BCC +
    LDA.b $04
  +
  RTS
}

; Smooth Clockwork Beetle dungeon camera step for Underworld_HandleCamera ($02BA31):
; Holds steady 0 px inside a 7-px hysteresis deadband [$0618-2 .. $061A+2] and
; [$061C-2 .. $061E+2], and tracks outside at excess distance clamped to
; [-3..+3] px/f during flight ([-6..+6] px/f during State 2 return).
; Entry/exit M=8, X=8. Clobbers $00, $02, $04.
Beetle_DungeonCameraStep:
{
  JSR Beetle_PrepCamStep
  AND.w #$01FF
  STA.b $00                     ; $00 = vertical target ref (9-bit dungeon wrap)
  LDA.w $061A : CLC : ADC.w #$0002 : STA.b $02 ; $02 = $061A + 2
  LDA.b $00 : CMP.b $02 : BCC .not_down
  BEQ .not_down
    SEC : SBC.b $02             ; excess >= 1 (down)
    JSR Beetle_ClampExcess
    %a8()
    STA.b $30
    %a16()
    BRA .horizontal
.not_down
  LDA.b $00 : CLC : ADC.w #$0002 ; test ref + 2 < $0618 (i.e. ref <= $0618 - 3)
  CMP.w $0618 : BCS .horizontal
    LDA.w $0618 : SEC : SBC.b $00 : SEC : SBC.w #$0002 ; excess >= 1 (up)
    JSR Beetle_ClampExcess
    EOR.w #$FFFF : INC A
    %a8()
    STA.b $30
    %a16()
.horizontal
  LDA.b $22 : AND.w #$01FF : CLC : ADC.w #$0008
  STA.b $00                     ; $00 = horizontal target ref
  LDA.w $061E : CLC : ADC.w #$0002 : STA.b $02 ; $02 = $061E + 2
  LDA.b $00 : CMP.b $02 : BCC .not_right
  BEQ .not_right
    SEC : SBC.b $02
    JSR Beetle_ClampExcess
    %a8()
    STA.b $31
    RTS
.not_right
  LDA.b $00 : CLC : ADC.w #$0002
  CMP.w $061C : BCS .done_a16
    LDA.w $061C : SEC : SBC.b $00 : SEC : SBC.w #$0002
    JSR Beetle_ClampExcess
    EOR.w #$FFFF : INC A
    %a8()
    STA.b $31
    RTS
.done_a16
  %a8()
  RTS
}

; Smooth Clockwork Beetle overworld camera step for Overworld_OperateCameraScroll ($02BB90):
; Holds steady 0 px across the vanilla 5-px rest band [limit-1 .. limit+3] and
; emits excess beyond the band clamped to [-3..+3] px/f ([-6..+6] on State 2 return).
; Entry/exit M=8, X=8. Clobbers $00, $02, $04.
Beetle_OverworldCameraStep:
{
  JSR Beetle_PrepCamStep
  STA.b $00                     ; $00 = vertical target ref
  LDA.w $061A : CLC : ADC.w #$0003 : STA.b $02 ; $02 = $061A + 3
  LDA.b $00 : CMP.b $02 : BCC .not_down
  BEQ .not_down
    SEC : SBC.b $02             ; excess = ref - ($061A + 3) >= 1
    JSR Beetle_ClampExcess
    %a8()
    STA.b $30
    %a16()
    BRA .horizontal
.not_down
  LDA.b $00 : INC A             ; test ref + 1 < $061A (i.e. ref <= $061A - 2)
  CMP.w $061A : BCS .horizontal
    LDA.w $061A : SEC : SBC.b $00 : DEC A ; excess = $061A - 1 - ref >= 1
    JSR Beetle_ClampExcess
    EOR.w #$FFFF : INC A
    %a8()
    STA.b $30
    %a16()
.horizontal
  LDA.b $22 : CLC : ADC.w #$0008
  STA.b $00                     ; $00 = horizontal target ref
  LDA.w $061E : CLC : ADC.w #$0003 : STA.b $02 ; $02 = $061E + 3
  LDA.b $00 : CMP.b $02 : BCC .not_right
  BEQ .not_right
    SEC : SBC.b $02
    JSR Beetle_ClampExcess
    %a8()
    STA.b $31
    RTS
.not_right
  LDA.b $00 : INC A
  CMP.w $061E : BCS .done_a16
    LDA.w $061E : SEC : SBC.b $00 : DEC A
    JSR Beetle_ClampExcess
    EOR.w #$FFFF : INC A
    %a8()
    STA.b $31
    RTS
.done_a16
  %a8()
  RTS
}

; Dungeon: module $07, $1B=1, layer and room keys. Overworld/Special OW: module $09/$0B,
; $1B=0, area key only. X/Y preserved.
SwitchHook_ContextValid:
{
  LDA.b $10 : CMP.w !SwitchHookMode : BNE .no
  LDA.b $11 : ORA.w $037E : BNE .no
  LDA.b $5D : CMP.b #$13 : BNE .no
  JSR SwitchHook_ItemAllowed : BCC .no
  LDA.b $10 : CMP.b #$09 : BEQ .overworld
  CMP.b #$0B : BEQ .overworld
  CMP.b #$07 : BNE .no
  LDA.b $1B : CMP.b #$01 : BNE .no
  LDA.b $EE : CMP.b #$02 : BCS .no
  CMP.w !SwitchHookLayer : BNE .no
  BRA .place
  .overworld
  LDA.b $1B : BNE .no
  .place
  JSR SwitchHook_PlaceKey
  CMP.w !SwitchHookRoom
  %a8()
  BNE .no
  SEC : RTS
  .no
  CLC : RTS
}

; Swappable sprite types: type, hit height above the 16x16 base ($08).
SwitchHook_Targets:
  db Sprite_IceBlock, $00
  db !SwitchHookStatue, $08                ; statue head
  db Sprite_SwapDiamond, $00               ; Ages Swap Diamond
.end

; Sprites < $D5 that must never swap (bosses, multi-part enemies, switches,
; hazards, projectiles, NPCs, rideables). Rejected non-swappable hits return CLC
; without retracting so Hookshot collision handles pickups/switches/stuns cleanly.
SwitchHook_NoSwapEnemies:
  db $03                                   ; Portal Rod bolt
  db $05                                   ; Helmet Chuchu (Hookshot strips helmet)
  db $07, $0A                              ; Bean Vendor/Village Elder, Eon Owl/Kaepora
  db $09, $0B, $0C                         ; Moldorm, Cucco, Octorok stone
  db $15, $16, $1A, $1B, $1E, $1F          ; Antifairy, Elder, Smithy, Arrow, Crystal Switch, Sick Kid
  db $21, $22, $25                         ; Water Switch, Tingle, Village Dog
  db $28, $29, $2A, $2B, $2D, $2E, $2F     ; NPCs / Loomi / Epona
  db $30, $31, $32, $33, $34, $35, $36, $37, $38, $39, $3A, $3B, $3C, $3D, $3E, $3F, $40
  db $46                                   ; Ganondorf energy ball
  db $50, $51, $52, $53, $54, $57, $59, $5A ; Cannonball, Armos, Collectible, Bosses, Garo NPC, Birds
  db $61, $62, $65, $66, $67, $68, $69, $6C, $70
  db $72, $73, $74, $75, $76, $77, $78, $79, $7A, $7B, $7D, $7E, $7F
  db $82, $88, $89, $8A, $8C, $8D, $92, $93, $94, $95, $96, $97, $98
  db $9E, $9F, $A0, $A2, $A3, $AD, $AF, $B0 ; Maku Tree, Scrub NPC, Octoboss, Minecart, LilyPad, Mineswitch, Track
  db $B2, $B3, $B5, $B6, $B7, $B8, $B9, $BA, $BB, $BC
  db $BD, $BE, $BF, $C0, $C1, $C2, $C3, $C4, $C5, $C6, $C8
  db $CB, $CE, $CF, $D0, $D1, $D2, $D3, $D4
.end

; Y = enemy slot; M/X=8. Hold the vanilla stun state with no movement:
; $0B58 >= $38 skips the wake-up shake, $0DF0 >= $20 skips
; Sprite_CheckDamageFromLink, zero $0F80 keeps the beat's height.
SwitchHook_FreezeEnemy:
{
  LDA.b #$0B : STA.w SprState,Y
  LDA.b #$40 : STA.w SprStunTimer,Y : STA.w SprTimerA,Y
  LDA.b #$00
  STA.w SprXSpeed,Y : STA.w SprYSpeed,Y
  STA.w SprTimerF,Y : STA.w SprRecoil,Y
  RTS
}

; Replays the two native resets with A/P/X/Y/DBR unchanged. Initializing a
; tracked slot invalidates its identity before any new sprite can hold it.
SwitchHook_ResetSprite:
{
  PHP : REP #$20 : PHA : SEP #$20
  TXA : INC : CMP.w !SwitchHookHeld : BNE .done
  STZ.w !SwitchHookHeld
  .done
  REP #$20 : PLA : PLP
  STZ.w $0F00,X
  STZ.w $0E90,X
  RTL
}

; M/X=8; out C=valid, X=slot. No scratch. Module07's camera-save hook calls
; this after every submodule even after the chain is gone; the plate reader
; validates again before use. Pausing in the interface preserves the actor.
SwitchHook_HeldEnemyValid:
{
  LDA.w !SwitchHookHeld : BEQ .no
  CMP.b #$11 : BCS .drop
  LDA.b $1B : BEQ .drop
  LDA.b $10 : CMP.b #$07 : BEQ .dungeon
  CMP.b #$0E : BNE .drop
  LDA.w $010C : CMP.b #$07 : BNE .drop
  BRA .room                 ; interface submodules are not dungeon submodules
  .dungeon
  LDA.b $11 : BEQ .room
  CMP.b #$05 : BEQ .room
  CMP.b #$16 : BEQ .room
  CMP.b #$17 : BNE .drop
  .room
  REP #$20
  LDA.b $A0 : CMP.w !SwitchHookHeldRoom
  SEP #$20
  BNE .drop
  LDX.w !SwitchHookHeld : DEX
  LDA.w SprType,X : CMP.w !SwitchHookHeldType : BNE .drop
  LDA.w SprHealth,X : BEQ .drop
  LDA.w SprState,X : CMP.b #$09 : BEQ .valid
  CMP.b #$0B : BNE .drop
  .valid
  SEC : RTS
  .drop
  STZ.w !SwitchHookHeld
  .no
  CLC : RTS
}

; A swapped enemy holds a plate only while grounded on the current plane.
; Match Stone's four-corner footprint; neither a flying enemy nor a partial
; overlap counts. M/X=8; caller saves A/X/Y/DBR and scratch $00-$07.
SwitchHook_EnemyHoldsPlate:
{
  JSR SwitchHook_HeldEnemyValid : BCC .no
  LDA.w SprHeight,X : BNE .no
  LDA.w SprFloor,X : CMP.b $EE : BNE .no
  LDY.b #$03
  .corner
  PHY : PHX
  REP #$20
  TYA : AND.w #$00FF : ASL : TAY
  LDA.w SprX,X : AND.w #$00FF : STA.b $02
  LDA.w SprXH,X : XBA : AND.w #$FF00 : ORA.b $02
  CLC : ADC.w Stone_SwitchX,Y : STA.b $02
  LDA.w SprY,X : AND.w #$00FF : STA.b $00
  LDA.w SprYH,X : XBA : AND.w #$FF00 : ORA.b $00
  CLC : ADC.w Stone_SwitchY,Y : STA.b $00
  SEP #$20
  LDA.w SprFloor,X : JSL Sprite_GetTileAttr
  SEP #$30
  PLX : PLY
  LDA.w $0FA5
  CMP.b #$23 : BEQ .next
  CMP.b #$24 : BEQ .next
  CMP.b #$25 : BEQ .next
  CMP.b #$3B : BNE .off_plate
  .next
  DEY : BPL .corner
  SEC : RTL
  .off_plate
  ; Keep identity through the airborne beat and stun shake. Once the awake
  ; enemy walks off, it no longer has a plate interaction to retain.
  LDA.w !SwitchHookBeat : BNE .no
  LDA.w SprState,X : CMP.b #$09 : BNE .no
  STZ.w !SwitchHookHeld
  .no
  CLC : RTL
}

; Y=sprite, X=ancilla. Read-only validation until TryExchange commits.
; $08 = hit height from SwitchHook_Targets.
; Statue SprFrame is its 0/1 grab flag; its own reset path clears it.
SwitchHook_TargetValid:
{
  LDA.w SprState,Y : CMP.b #$09 : BEQ + : BRL .no : +
  STZ.b $09
  STZ.w !SwitchHookEnemy      ; read only once a beat starts
  PHX
  LDX.b #SwitchHook_Targets_end-SwitchHook_Targets-2
  LDA.w SprType,Y
  .scan
  CMP.l SwitchHook_Targets,X : BNE + : BRL .found : +
  DEX : DEX : BPL .scan
  PLX
  ; General safe enemy gate: alive, <$D5 (excludes pickups $D8..$E5 & $EC),
  ; not harmless ($0E40&$80), not impervious ($0E60&$40), not ignore/stasis
  ; ($0F60&$C0), not boss-death ($0B6B&$02), and not in NoSwapEnemies/subtypes.
  LDA.w SprType,Y : CMP.b #$D5 : BCC + : BRL .no : +
  LDA.w SprHealth,Y : BNE + : BRL .no : +
  LDA.w SprNbrOAM,Y : BPL + : BRL .no : +
  LDA.w SprGfxProps,Y : BIT.b #$40 : BEQ + : BRL .no : +
  LDA.w SprHitbox,Y : BIT.b #$C0 : BEQ + : BRL .no : +
  LDA.w $0B6B,Y : BIT.b #$02 : BEQ + : BRL .no : +
  LDA.w SprType,Y
  CMP.b #$11 : BNE .chk14
    LDA.w SprSubtype,Y : CMP.b #$02 : BCC .sub_ok
    BRL .no
  .chk14
  CMP.b #$14 : BNE .chk2c
    LDA.w SprSubtype,Y : CMP.b #$01 : BNE .sub_ok
    BRL .no
  .chk2c
  CMP.b #$2C : BNE .chk47
    LDA.w SprSubtype,Y : CMP.b #$01 : BNE .sub_ok
    BRL .no
  .chk47
  CMP.b #$47 : BNE .chk86
    LDA.w SprSubtype,Y : CMP.b #$02 : BCC .sub_ok
    BRL .no
  .chk86
  CMP.b #$86 : BNE .sub_ok
    LDA.w SprSubtype,Y : CMP.b #$01 : BNE .sub_ok
    BRL .no
  .sub_ok
  LDA.w SprType,Y
  PHX
  LDX.b #SwitchHook_NoSwapEnemies_end-SwitchHook_NoSwapEnemies-1
  .enemy_scan
  CMP.l SwitchHook_NoSwapEnemies,X : BEQ .denied
  DEX : BPL .enemy_scan
  PLX
  INC.w !SwitchHookEnemy      ; enemy: hit box is the 16x16 base
  STZ.b $08
  BRA .kind
  .denied
  PLX
  BRL .no
  .found
  LDA.l SwitchHook_Targets+1,X : STA.b $08
  PLX
  LDA.w SprType,Y : CMP.b #!SwitchHookStatue : BNE .kind
  LDA.w SprFrame,Y : CMP.b #!Stone_Marker : BNE .kind
  BRL .no
  .kind
  LDA.w SprFloor,Y : CMP.b $EE : BEQ + : BRL .no : +
  LDA.w SprY,Y : STA.b $0A
  LDA.w SprYH,Y : STA.b $0B
  LDA.w SprX,Y : STA.b $0C
  LDA.w SprXH,Y : STA.b $0D
  JSR SwitchHook_HeadOverlaps : BCC .no
  BRA .contact
  .no
  STZ.w !SwitchHookEnemy      ; a refused target leaves no enemy flag
  CLC : RTS
  .contact
  LDA.w !SwitchHookEnemy : BEQ .object
  ; Enemy: grounded, not recoiling, dying or bulletproof; non-grounded/reeling
  ; foes return CLC (.no) without retracting so Hookshot stuns them cleanly.
  LDA.w SprHeight,Y : ORA.w SprRecoil,Y : ORA.w SprDeath,Y
  ORA.w SprBulletproof,Y : BEQ .landing
  BRA .no
  .object
  LDA.w SprHeight,Y : ORA.w SprXSpeed,Y : ORA.w SprYSpeed,Y
  ORA.w SprTimerA,Y : ORA.w SprMiscC,Y : BNE .blocked
  .landing
  JSR SwitchHook_LandingVisible : BCC .blocked
  PHY : PHX
  JSR SwitchHook_FootprintSafe
  PLX : PLY
  BCC .blocked
  ; Temporarily replace the probe origin with Link's old standing footprint.
  %a16()
  LDA.b $0A : PHA
  LDA.b $0C : PHA
  LDA.b $20 : CLC : ADC.w #$0008 : STA.b $0A
  LDA.b $22 : STA.b $0C
  %a8()
  PHY : PHX
  JSR SwitchHook_FootprintSafe
  PLX : PLY
  %a16()
  PLA : STA.b $0C
  PLA : STA.b $0A
  %a8()
  BCC .blocked
  SEC : RTS
  .blocked
  STZ.w !SwitchHookEnemy
  JSR SwitchHook_Retract
  CLC : RTS
}

; Head is a 16x16 pincer box; target is 16 wide and 16+$08 tall (top = Y-$08).
; Unsigned wrapped differences reject all non-overlap, including false
; low-byte matches across pages, while latching before vanilla
; Ancilla_CheckSpriteCollision_long ($08:8D68) can clink impervious targets.
SwitchHook_HeadOverlaps:
{
  LDA.w $0C04,X : STA.b $06
  LDA.w $0C18,X : STA.b $07
  %a16()
  LDA.b $06 : SEC : SBC.b $0C : CLC : ADC.w #$0010
  CMP.w #$0020
  %a8()
  BCS .no
  LDA.w $0BFA,X : STA.b $06
  LDA.w $0C0E,X : STA.b $07
  %a16()
  LDA.b $06 : SEC : SBC.b $0A : CLC : ADC.b $08
  CLC : ADC.w #$0010 : STA.b $06
  LDA.w #$0020 : CLC : ADC.b $08
  CMP.b $06                   ; carry set: limit >= distance
  %a8()
  BEQ .no
  BCC .no
  SEC : RTS
  .no
  CLC : RTS
}

; Full-word 128px range only: the swap beat moves the camera to Link, so an
; off-screen landing is allowed (Ages also swaps with off-screen targets).
; Overworld: Link's landing (X=$0C, Y=$0A-8) must also sit 16px inside the
; ZS transition thresholds (OverworldHandleTransitions: Y-$0708 in
; [4,$0716), X-$070C*8 in [6,$0718+4)), so the camera never needs to cross
; an area edge and tile lookups never wrap. Clobbers $06 (free after
; HeadOverlaps).
SwitchHook_LandingVisible:
{
  %a16()
  LDA.b $0C : SEC : SBC.b $22 : CLC : ADC.w #$0080
  CMP.w #$0101 : BCS .no
  LDA.b $0A : SEC : SBC.b $20 : CLC : ADC.w #$0078
  CMP.w #$0101 : BCS .no
  LDA.b $1B : AND.w #$00FF : BNE .yes
  LDA.b $0A : SEC : SBC.w #$0008 : SEC : SBC.w $0708
  CMP.w #$0004+16 : BCC .no           ; also rejects a landing above the area
  CLC : ADC.w #$0010 : CMP.w $0716 : BCS .no
  LDA.w $070C : ASL A : ASL A : ASL A : STA.b $06
  LDA.b $0C : SEC : SBC.b $06
  CMP.w #$0006+16 : BCC .no           ; also rejects a landing left of the area
  CLC : ADC.w #$0010 : STA.b $06
  LDA.w $0718 : CLC : ADC.w #$0004
  CMP.b $06 : BEQ .no : BCC .no
  .yes
  %a8()
  SEC : RTS
  .no
  %a8()
  CLC : RTS
}

; $0A/$0C = Y/X footprint origin. Sampling 0,7,15 covers all nine
; potential 8px cells of a misaligned 16x16 box, including the middle.
; Clobbers X and $00-$06; caller saves X/Y. Return M/X=8, carry=safe.
SwitchHook_FootprintSafe:
{
  LDX.b #$08
  .point
  LDA.l .x_offsets,X : STA.b $02 : STZ.b $03
  LDA.l .y_offsets,X : STA.b $00 : STZ.b $01
  %a16()
  LDA.b $02 : CLC : ADC.b $0C : STA.b $02
  LDA.b $00 : CLC : ADC.b $0A : STA.b $00
  %a8()
  LDA.b $EE
  JSL Sprite_GetTileAttr      ; overworld: Overworld_GetTileTypeAtLocation
  LDA.b $1B : BEQ .overworld
  LDA.w $0FA5 : BEQ .safe
  CMP.b #$09 : BEQ .safe      ; shallow water
  CMP.b #$08 : BNE +          ; deep water allowed in Zora ($02) or Mermaid ($0E) form
    LDA.l $7E02B2 : CMP.b #$02 : BEQ .safe
    CMP.b #$0E : BEQ .safe
    BRA .no
  +
  CMP.b #$0E : BEQ .safe      ; ice
  CMP.b #$0F : BEQ .safe      ; ice variant $0F
  CMP.b #$23 : BEQ .safe      ; floor switch variants
  CMP.b #$24 : BEQ .safe
  CMP.b #$25 : BEQ .safe
  CMP.b #$3B : BNE .no
  .safe
  DEX : BPL .point
  SEC : RTS
  .no
  CLC : RTS
  .overworld
  ; usdasm bank_07 overworld tile behaviors: plainly walkable ground, plus deep
  ; water $08 when Zora ($02) or Mermaid ($0E) form is active.
  LDA.w $0FA5 : BEQ .safe     ; ground, sand, bridge
  CMP.b #$09 : BEQ .safe      ; shallow water
  CMP.b #$08 : BNE +
    LDA.l $7E02B2 : CMP.b #$02 : BEQ .safe
    CMP.b #$0E : BEQ .safe
    BRA .no
  +
  CMP.b #$40 : BEQ .safe      ; thick grass
  CMP.b #$48 : BEQ .safe      ; diggable ground
  CMP.b #$4A : BEQ .safe      ; diggable ground
  BRA .no
  .x_offsets
  db 0,7,15,0,7,15,0,7,15
  .y_offsets
  db 0,0,0,7,7,7,15,15,15
}

; Entry: M/X=8, X=ancilla; exit same widths, X/Y/DBR preserved, carry=latched.
; Ages step 5: tip on a pot/bush tile lifts it to $EC and starts the beat.
; Scratch $00-$0F free at the SpriteContact boundary (same as TryExchange).
SwitchHook_TryTileExchange:
{
  PHB : PHK : PLB : PHX : PHY
  STX.b $0F
  JSR SwitchHook_ContextValid : BCS .ctx_ok
  JMP .no
  .ctx_ok
  LDA.w $0C54,X : BEQ .extend_ok
  JMP .no
  .extend_ok
  ; Tip → aligned 16x16 origin. LandingVisible wants $0A=Y, $0C=X.
  LDA.w $0BFA,X : STA.b $00
  LDA.w $0C0E,X : STA.b $01
  LDA.w $0C04,X : STA.b $02
  LDA.w $0C18,X : STA.b $03
  %a16()
  LDA.b $00 : AND.w #$FFF0 : STA.b $0A
  LDA.b $02 : AND.w #$FFF0 : STA.b $0C
  %a8()
  JSR SwitchHook_LandingVisible : BCS .vis_ok
  JMP .no
  .vis_ok
  ; Do not FootprintSafe the pot/bush cell itself: collision $27 (and the
  ; liftable) is still present until Lift removes it. Ages clears the tile
  ; at latch; Link then stands on the revealed floor. Only Link's current
  ; standing footprint must be safe (where the lifted tile breaks on land).
  %a16()
  LDA.b $0A : PHA
  LDA.b $0C : PHA
  LDA.b $20 : CLC : ADC.w #$0008 : STA.b $0A
  LDA.b $22 : STA.b $0C
  %a8()
  PHY : PHX
  JSR SwitchHook_FootprintSafe                ; Link's old cell safe for break
  PLX : PLY
  %a16()
  PLA : STA.b $0C
  PLA : STA.b $0A
  %a8()
  BCS .link_floor_ok
  JMP .no
  .link_floor_ok
  JSR SwitchHook_LiftPotOrBush : BCS .lift_ok
  JMP .no
  .lift_ok
  ; Y = new $EC slot.
  STY.w !SwitchHookTarget
  STZ.w !SwitchHookEnemy
  LDA.b #$01 : STA.l !SwitchHookTile
  LDA.b #$01 : STA.w !SwitchHookBeat
  LDA.b $E2 : STA.w !SwitchHookCamX
  LDA.b $E8 : STA.w !SwitchHookCamY
  STZ.b $30 : STZ.b $31
  STZ.w $037E
  LDA.b #$01 : STA.w $037B
  PLY : PLX : PLB : SEC : RTL
  .no
  LDA.b #$00 : STA.l !SwitchHookTile
  PLY : PLX : PLB : CLC : RTL
}

; Aim Link at tip ($0A=Y, $0C=X aligned), identify pot/bush, lift, spawn $EC.
; Out: C=ok, Y=sprite slot. Clobbers $00-$03/$08, A/X. Ancilla slot in $0F.
; Link Y/X/facing saved on the stack — lift routines smash $00-$07.
SwitchHook_LiftPotOrBush:
{
  %a16()
  LDA.b $20 : PHA
  LDA.b $22 : PHA
  %a8()
  LDA.b $2F : PHA
  LDX.b $0F
  LDA.w $0C72,X : ASL : STA.b $2F             ; face the shot direction
  %a16()
  LDA.b $2F : AND.w #$00FF : TAX
  LDA.b $1B : AND.w #$00FF : BEQ .ow_aim
  LDA.b $0A : SEC : SBC.l !SH_LiftOffY_UW,X : STA.b $20
  LDA.b $0C : SEC : SBC.l !SH_LiftOffX_UW,X : STA.b $22
  %a8()
  JSL !SH_IdentifyUW : BCS .id_ok
  JMP .restore_fail
  .id_ok
  JSR SwitchHook_IsPotOrBushType : BCS .type_ok
  JMP .restore_fail
  .type_ok
  JSL !SH_LiftUW : BRA .lifted
  .ow_aim
  LDA.b $0A : SEC : SBC.l !SH_LiftOffY_OW,X : STA.b $20
  LDA.b $0C : SEC : SBC.l !SH_LiftOffX_OW,X : STA.b $22
  %a8()
  %a16()
  LDA.b $0A : STA.b $00
  LDA.b $0C : STA.b $02
  %a8()
  LDA.b $EE
  JSL Sprite_GetTileAttr
  LDA.w $0FA5
  JSR SwitchHook_IsPotOrBushType : BCS .ow_type_ok
  JMP .restore_fail
  .ow_type_ok
  JSL !SH_LiftOW
  .lifted
  ; A = tile type, $00-$03 = X/Y. Map to thrown-object kind.
  STA.b $08
  LDX.b #$08
  .kind
  LDA.b $08 : CMP.l !SH_TossKinds,X : BEQ .got_kind
  DEX : BPL .kind
  JMP .restore_fail
  .got_kind
  ; Kinds: 1=$52 bush, 2=$50 pot, 4=$51 dark-bush family. Refuse sign/rocks.
  CPX.b #$01 : BEQ .spawn
  CPX.b #$02 : BEQ .spawn
  CPX.b #$04 : BEQ .spawn
  JMP .restore_fail
  .spawn
  LDA.w $0314 : PHA
  LDA.w $0FB2 : PHA
  TXA
  JSL !SH_SpawnSilent                         ; X = slot; N set if none
  PLA : STA.w $0FB2
  PLA : STA.w $0314
  TXA : BPL .spawned
  JMP .restore_fail
  .spawned
  TXY                                         ; Y = slot
  ; Keep SpawnSilent's state $0A (carried-like). Forcing $09 makes $EC
  ; shatter immediately via ThrownSprite land → TransmuteToDebris.
  LDA.b #$0A : STA.w SprState,Y
  LDA.b #$00
  STA.w SprXSpeed,Y : STA.w SprYSpeed,Y
  STA.w SprHeight,Y : STA.w SprTimerA,Y
  STA.w SprTimerF,Y
  PLA : STA.b $2F
  %a16()
  PLA : STA.b $22
  PLA : STA.b $20
  %a8()
  SEC : RTS
  .restore_fail
  PLA : STA.b $2F
  %a16()
  PLA : STA.b $22
  PLA : STA.b $20
  %a8()
  CLC : RTS
}

; A = tile type. Pot/bush only ($50-$52). C=accept.
SwitchHook_IsPotOrBushType:
{
  CMP.b #$50 : BCC .no
  CMP.b #$53 : BCS .no
  SEC : RTS
  .no
  CLC : RTS
}

; Y = $EC slot. Shatter in place (ThrowableScenery_TransmuteToDebris body).
; Secrets already spawned at lift; this is debris + SFX + breakage module.
SwitchHook_SmashTileTarget:
{
  LDA.w SprType,Y : CMP.b #$EC : BNE .done
  LDA.w SprState,Y : BEQ .done
  PHY : PHX
  TYX
  LDA.b #!SH_BreakSFX
  JSL SpriteSFX_QueueSFX2WithPan
  LDA.b #$1F : STA.w $0DF0,X
  LDA.b #$06 : STA.w $0DD0,X                  ; SpriteModule breakage
  LDA.w $0E40,X : CLC : ADC.b #$04 : STA.w $0E40,X
  PLX : PLY
  .done
  RTS
}

; Match the other item modules: the next file starts with vanilla org hooks.
pushpc

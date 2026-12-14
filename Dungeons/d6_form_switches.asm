; ==============================================================================
; D6 Goron Mines form switches: Hammer stake and Goron roll bumper.
; Included from Sprites/all_sprites.asm, Bank $79 sprite overflow (after
; d6_crew_systems). Ported from e85089320 (agy/d6-mirror-and-bombchu-20261128,
; "D6 B2 Option 1"); switch code only. That commit's $DA junction collision
; patch and Bank $73 lever-draw relocation are not part of this file.
;
; Intent: goron_mines_max_quality_2026-12-09/PLAN.md locks "B2 = Magma
; Counterweight + 4-room Lava Express + form-switch stakes/bumpers";
; dungeon_intent_review_2026-12-10/D6.md improvement 2: "strike the stake to
; set a rail branch ... then use the intended Goron roll bumper for the second
; branch"; "Hammer stake and Goron bumper must be visibly different".
;
; Sprite_Mineswitch ($AF) subtypes:
;   $00..$07, $18..$1F  ordinary lever / express lever / Bombchu target (mineswitch.asm)
;   $08..$0E            Hammer stake:  human Link's Hammer flips SwitchRam[sub & 7]
;   $10..$16            Goron bumper:  Goron Link's roll / spiked roll flips SwitchRam[sub & 7]
; Subtypes with low bits 7 ($0F, $17) cannot be placed (room sprite data reads
; them as overlords), so stakes and bumpers drive channels 0..6.
;
; Wrong tries clink (SFX2 $05) and leave the channel alone: a sword, a dash, a
; masked hit or a Goron punch on a stake; a sword, the Hammer or a Goron punch
; on a bumper. A Goron roll into a stake is solid and silent (wall bonk).
;
; Graphics: the ordinary Mineswitch lever tiles (OAM $64 on, $66 off, second
; name table, 16x16) with a different palette row per kind: lever SP-3 ($37),
; stake SP-6 ($3D), bumper SP-5 ($3B). No new art.
;
; ABI: every routine is entered by JSL with M=8, X=8, D=$0000. DBR must mirror
; low WRAM ($00-$3F or $7E): Sprite_LeverSwitch_Long runs with its own sprite
; bank, Goron_HitMineswitch_Near with $7E. Bank $79 itself does not mirror low
; WRAM, so local tables are read long and DBR is never changed here.
; ==============================================================================

if not(defined("CurrentMask"))
  !CurrentMask = $02B2
endif

!D6FS_StakeFirst  = $08
!D6FS_BumperFirst = $10
!D6FS_End         = $18
!D6FS_GoronForm   = $0B ; !GORON_FORM_ID in Masks/goron_mask.asm

; ------------------------------------------------------------------------------
; Sprite_LeverSwitch_Long hook. In: X = slot.
; Out: C=0 not a form switch (nothing done, A clobbered).
;      C=1 drawn and, when active, run. X preserved. M=8, X=8.
; ------------------------------------------------------------------------------
D6FormSwitch_Long:
{
  LDA.w SprSubtype, X : CMP.b #!D6FS_StakeFirst : BCC .ordinary
  CMP.b #!D6FS_End : BCC .form_switch
.ordinary
  CLC : RTL

.form_switch
  ; Rooms $D7/$D9 make every $AF a stationary Bombchu target on prep
  ; (D9Actor_PrepDispatch). A stake or bumper keeps the ordinary lever state.
  LDA.w SprGfxProps, X : AND.b #$BF : STA.w SprGfxProps, X
  STZ.w SprDefl, X
  STZ.w SprTileDie, X
  STZ.w SprBulletproof, X
  JSR D6FormSwitch_SyncState
  JSR D6FormSwitch_Draw
  JSL Sprite_CheckActive : BCC .done
    JSR D6FormSwitch_Main
.done
  SEC : RTL
}

; SprAction/SprFrame = SwitchRam[sub & 7] & 1, so paired controls on one
; channel always show the same state. Y = channel on exit.
D6FormSwitch_SyncState:
{
  LDA.w SprSubtype, X : AND.b #$07 : TAY
  LDA.w SwitchRam, Y : AND.b #$01
  STA.w SprAction, X : STA.w SprFrame, X
  RTS
}

; Flip SwitchRam[sub & 7] and show the new state.
D6FormSwitch_Toggle:
{
  LDA.w SprSubtype, X : AND.b #$07 : TAY
  LDA.w SwitchRam, Y : AND.b #$01 : EOR.b #$01 : STA.w SwitchRam, Y
  STA.w SprAction, X : STA.w SprFrame, X
  RTS
}

; ------------------------------------------------------------------------------
; One 16x16 OAM entry: frame = kind (stake 2/3, bumper 4/5) + SprFrame.
; ------------------------------------------------------------------------------
D6FormSwitch_Draw:
{
  JSL Sprite_PrepOamCoord
  LDA.b #$04 : JSL Sprite_OAM_AllocateDeferToPlayer

  LDA.w SprSubtype, X : CMP.b #!D6FS_BumperFirst
  LDA.b #$02 : BCC + : LDA.b #$04 : +
  CLC : ADC.w SprFrame, X
  PHX : TAX
  LDY.b #$00

  REP #$20
  LDA.b $00 : STA ($90), Y
  AND.w #$0100 : STA.b $0E
  INY
  LDA.b $02 : STA ($90), Y
  CLC : ADC.w #$0010 : CMP.w #$0100
  SEP #$20
  BCC .on_screen_y
    LDA.b #$F0 : STA ($90), Y ; park it below the screen
    STA.b $0E
  .on_screen_y
  INY
  LDA.l .chr, X : STA ($90), Y
  INY
  LDA.l .properties, X : STA ($90), Y

  LDY.b #$00
  LDA.b #$02 : ORA.b $0F : STA ($92), Y ; 16x16
  PLX
  RTS

  ;     lever      stake      bumper    (off, on)
.chr
  db $66, $64,  $66, $64,  $66, $64
.properties
  db $37, $37,  $3D, $3D,  $3B, $3B
}

; ------------------------------------------------------------------------------
; Stake: Hammer (human Link) flips. Bumper: Goron roll / spiked roll flips and
; bounces Link off it. Everything else that connects clinks.
; ------------------------------------------------------------------------------
D6FormSwitch_Main:
{
  JSL Sprite_PlayerCantPassThrough
  LDA.w SprTimerA, X : BNE .done

  LDA.w SprSubtype, X : CMP.b #!D6FS_BumperFirst : BCS D6FormSwitch_Bumper

  ; --- Hammer stake ---
  JSR D6FormSwitch_Struck : BCC .done
  LDA.w !CurrentMask : BNE .clink
  LDA.w $0301 : AND.b #$02 : BEQ .clink ; USEY1 bit1 = Hammer swing
  JSR D6FormSwitch_Toggle
  LDA.b #$10 : STA.w SprTimerA, X
  LDA.b #$25 : STA.w $012F ; the ordinary lever's switch sound
.done
  RTS
.clink
  JMP D6FormSwitch_Clink
}

; --- Goron roll bumper (tail of D6FormSwitch_Main; cooldown already 0) ---
D6FormSwitch_Bumper:
{
  LDA.w !CurrentMask : CMP.b #!D6FS_GoronForm : BNE .bumper_hit
  LDA.l Goron_RollState : CMP.b #$02 : BEQ .rolling
  CMP.b #$03 : BNE .bumper_hit
.rolling
  LDA.w SprFloor, X : CMP.b $EE : BNE .bumper_hit
  JSR D6FormSwitch_RollContact : BCC .bumper_hit
  JSR D6FormSwitch_Toggle
  LDA.b #$18 : STA.w SprTimerA, X
  ; Bounce off: the same recoil Masks/goron_mask.asm uses for a wall impact.
  LDA.b #$04 : STA.l Goron_RollState
  LDA.b #10  : STA.l Goron_RollTimer
  LDA.b #$00 : STA.l Goron_StallCount : STA.l Goron_SpikeMpTimer
  LDA.b $22  : STA.l Goron_PrevX
  LDA.b $20  : STA.l Goron_PrevY
  LDA.b #$02 : STA.w $011C : STZ.w $011D ; brief camera shake
  LDA.b #$25 : STA.w $012F
  RTS

.bumper_hit
  JSR D6FormSwitch_Struck : BCS D6FormSwitch_Clink
  RTS
}

; Wrong tool: clink, short cooldown, channel unchanged.
D6FormSwitch_Clink:
{
  LDA.b #$05 : STA.w $012E
  LDA.b #$08 : STA.w SprTimerA, X
  RTS
}

; C=1 when Link's sword/Hammer/dash hitbox connects. The control never takes
; damage: a Hammer hit (damage class 3) must not break the stake, so the hit's
; queued damage and flash timer are dropped.
D6FormSwitch_Struck:
{
  JSL Sprite_CheckDamageFromPlayer : BCC .miss
  STZ.w $0CE2, X ; queued damage
  STZ.w $0EF0, X ; damage flash / timer
.miss
  RTS
}

; C=1 when |LinkX - SprX| < 20 and |(LinkY + 8) - SprY| < 20 (16-bit).
; Uses $00..$01 as scratch (the draw is finished). M=8 on exit.
D6FormSwitch_RollContact:
{
  LDA.w SprX, X  : STA.b $00
  LDA.w SprXH, X : STA.b $01
  REP #$20
  LDA.b $22 : SEC : SBC.b $00
  BPL + : EOR.w #$FFFF : INC A : +
  CMP.w #$0014 : BCS .miss
  SEP #$20
  LDA.w SprY, X  : STA.b $00
  LDA.w SprYH, X : STA.b $01
  REP #$20
  LDA.b $20 : CLC : ADC.w #$0008 : SEC : SBC.b $00
  BPL + : EOR.w #$FFFF : INC A : +
  CMP.w #$0014 : BCS .miss
  SEP #$21
  RTS
.miss
  SEP #$20
  CLC
  RTS
}

; ------------------------------------------------------------------------------
; Goron_HitMineswitch_Near guard (Masks/goron_mask.asm). In: Y = slot.
; Out: C=1 a stake or bumper: the punch/roll scan must leave it alone (a punch
;      clinks; the roll is the bumper's own contact check above).
;      C=0 any other $AF: the caller continues. A clobbered; X/Y preserved.
; ------------------------------------------------------------------------------
D6FormSwitch_PunchGuard:
{
  LDA.w SprSubtype, Y : CMP.b #!D6FS_StakeFirst : BCC .ordinary
  CMP.b #!D6FS_End : BCS .ordinary
  LDA.l Goron_RollState : BNE .handled
  LDA.w SprTimerA, Y : BNE .handled
    LDA.b #$08 : STA.w SprTimerA, Y
    LDA.b #$05 : STA.w $012E
.handled
  SEC : RTL
.ordinary
  CLC : RTL
}

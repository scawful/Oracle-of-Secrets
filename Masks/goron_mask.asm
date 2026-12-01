; ==============================================================================
; Masks/goron_mask.asm — Goron Link Transformation Form (ID $0B, Bank $7B)
; ==============================================================================
; Owns Bank $7B tail slice $7B:F020..$7B:FFFF (4,064 B) right after the
; 28 KiB 54-frame 4BPP sheet ($7B:8000..$7B:EFFF) and SP-7 palette ($7B:F000..F01F).
;
; Moveset & Gameplay:
;   - 32x32 4BPP full-body renderer (4x 16x16 OAM @ $0352+$10..+$1C, CHR $00/$02/$04/$06)
;   - 2x 256 B NMI DMA prefix (VRAM $4000..$407F / $4100..$417F; skips $4050 Sword/Shield
;     clobber and restores $4090..$40DF/$4190..$41DF before JML $008ADB)
;   - Walking (N/S/E/W 6f animation, speed $16), Lift & Pegasus Boots suppressed ($80),
;     Flippers suppressed so Goron sinks in deep water (frame 53), Pit Fall (frames 50..52)
;   - B button: Alternating L->R Goron Punch combo (4 dmg / 6 dmg combo, bush cut, switch flip)
;   - Y hold: Curl (8f) -> Goron Roll ($28, 3 dmg) -> 36f momentum + 1 MP erupts Spiked
;     Roll ($36, 8 dmg, contact armor, 1 MP / 16f) -> 2f wall stall bonk recoil -> Uncurl (6f)
; ==============================================================================

if not(defined("CurrentMask"))
  !CurrentMask = $02B2
endif

!GORON_MASK_DEFINED = 1
if defined("DISABLE_ITEMS")
  if !DISABLE_ITEMS == 0
    !GORON_EXPLOSIVES = 1
  endif
endif
!GORON_FORM_ID      = $0B
!GORON_FRAME_COUNT  = 54

!GORON_WALK_VEL     = $16
!GORON_WALK_DIAG    = $10
!GORON_ROLL_VEL     = $28
!GORON_ROLL_DIAG    = $1E
!GORON_SPIKE_VEL    = $36
!GORON_SPIKE_DIAG   = $28
!GORON_BONK_VEL     = $10

!GORON_ADD_DASH_DUST       = $098FBA ; AncillaAdd_DashDust
!GORON_SPIKE_CHARGE_FRAMES = 36
!GORON_SPIKE_MP_INTERVAL   = 16
!GORON_SWITCH_RAM          = $0240 ; SwitchRam in Sprites/Objects/mineswitch.asm & switch_track.asm
!GORON_SPR_FRAME           = $0D90 ; SprFrame in Core/symbols.asm
!GORON_SPR_MISCB           = $0DB0 ; SprMiscB in Core/symbols.asm
!GORON_SPR_TIMERC          = $0E10 ; SprTimerC in Core/symbols.asm
!GORON_SPR_SUBTYPE         = $0E30 ; SprSubtype in Core/symbols.asm
!GORON_SPR_TIMERE          = $0F10 ; SprTimerE in Core/symbols.asm

pushpc
org $7BF020 ; @manifest-org-bank=$7B
Goron_Bank7BStart:

; ------------------------------------------------------------------------------
; Static Lookup Tables (Bank $7B, always accessed with 24-bit .l)
; ------------------------------------------------------------------------------
Goron_WalkIdleFrame:   db $01, $00, $02, $02 ; indexed by dir>>1: 0=U(1), 2=D(0), 4=L(2), 6=R(2)
Goron_WalkBaseFrame:   db $09, $03, $0F, $0F ; U=9..14, D=3..8, L/R=15..20
Goron_PunchBaseFrame:  db $19, $15, $1D, $1D ; U=25..28, D=21..24, L/R=29..32
Goron_DamageFrame:     db $2C, $2B, $2D, $2D ; U=44, D=43, L/R=45
Goron_ShockFrame:      db $2F, $2E, $30, $30 ; U=47, D=46, L/R=48

; 1 iff pose f (0..53) is Left-facing and should OAM H-flip when $2F == $06 (Right).
Goron_FrameIsSide:
  db 0,0,1                                    ;  0..2  Idle (D, U, L)
  db 0,0,0,0,0,0                              ;  3..8  Walk Down
  db 0,0,0,0,0,0                              ;  9..14 Walk Up
  db 1,1,1,1,1,1                              ; 15..20 Walk Left
  db 0,0,0,0                                  ; 21..24 Punch Down
  db 0,0,0,0                                  ; 25..28 Punch Up
  db 1,1,1,1                                  ; 29..32 Punch Left
  db 0,0,0,0,1,1,0,0,1,1                      ; 33..42 Curl, RollV(35-36), RollH(37-38), SpikeV(39-40), SpikeH(41-42)
  db 0,0,1                                    ; 43..45 Damage (D, U, L)
  db 0,0,1                                    ; 46..48 Shock (D, U, L)
  db 0,0,0,0,0                                ; 49..53 ItemGet, Pit0..2, WaterSink

; 16-bit directional projection offsets (+15 px center-to-front) indexed by dir>>1 (U,D,L,R)
Goron_HitOffX16:       dw $0008, $0008, $FFF8, $0018
Goron_HitOffY16:       dw $FFF6, $0018, $0008, $0008

; Synthetic D-pad hold & opposite recoil vectors indexed by dir>>1 (U=0, D=1, L=2, R=3)
Goron_FacingBit:       db $08, $04, $02, $01
Goron_OppositeBit:     db $04, $08, $01, $02

; Map cardinal D-pad bits ($01..$08) to facing ($00=U,$02=D,$04=L,$06=R), $FF=diagonal/none
Goron_DpadToDir:
  db $FF, $06, $04, $FF, $02, $FF, $FF, $FF
  db $00, $FF, $FF, $FF, $FF, $FF, $FF, $FF

; Map LinkFaceDir ($00=U,$02=D,$04=L,$06=R) -> recoil dir index ($00=U,$02=D,$04=L,$06=R)
Goron_DirToRecoil:     db $00, $02, $04, $06

; 4x 16x16 OAM sub-tile displacements from BaseSX/BaseSY (+16 px step):
; Indices 0..3 = Normal (TL, TR, BL, BR); Indices 4..7 = H-flipped Right (TL/BL <-> TR/BR)
Goron_TileXOff:        db 0, 16,  0, 16,  16, 0, 16, 0
Goron_TileYOff:        db 0,  0, 16, 16,   0, 0, 16, 16
Goron_TileChr:         db $00, $02, $04, $06

; ------------------------------------------------------------------------------
; Goron_ClearState (called by ExtraMasks_ClearAll on init/unmask/quit)
; Preserves A/X/Y/DBR/P.
; ------------------------------------------------------------------------------
Goron_ClearState:
{
  PHP : REP #$30 : PHA : PHX
  SEP #$20

  LDA.l Goron_RollState : BEQ .clr_wram
    LDA.b #$00
    STA.l $7E02E4
    STA.l $7E011A : STA.l $7E011B : STA.l $7E011C : STA.l $7E011D
    LDA.l $7E0050 : AND.b #$FE : STA.l $7E0050

.clr_wram
  LDX.w #$0008
  LDA.b #$00
.clr_low
  STA.l ExtraMask_WramStart, X
  DEX : BPL .clr_low

  LDX.w #$0004
.clr_hi
  STA.l Goron_Frame, X
  DEX : BPL .clr_hi

  LDA.b #$FF : STA.l Goron_UploadedFrame
  REP #$30 : PLX : PLA : PLP
  RTL
}

; Release active roll/shake locks safely without touching punch cooldowns.
Goron_CancelRoll_Near:
{
  LDA.b #$00
  STA.l Goron_RollState
  STA.l Goron_RollTimer
  STA.l Goron_SpikeMpTimer
  STA.l Goron_StallCount
  STA.l $7E02E4
  STA.l $7E011A : STA.l $7E011B : STA.l $7E011C : STA.l $7E011D
  LDA.l $7E0050 : AND.b #$FE : STA.l $7E0050
  RTS
}

; ------------------------------------------------------------------------------
; Goron_HandleBButton (called from LinkItem_CheckForSwordSwing_Masks for Mask $0B)
; Handles alternating L->R heavy Goron Punch combo on B-press; suppresses Sword.
; ------------------------------------------------------------------------------
Goron_HandleBButton:
{
  PHP : PHB : PHK : PLB
  SEP #$30

  ; Require fresh B press ($F4 bit 7) and grounded controllable Link state
  LDA.b $F4 : BIT.b #$80 : BEQ .exit
  LDA.b $11 : ORA.b $6C : ORA.b $5D : BNE .exit
  LDA.l $7E0FFC : ORA.l $7E02E4 : ORA.b $46 : BNE .exit
  LDA.l $7E0301 : ORA.l $7E037A : BNE .exit

  ; Never punch mid-roll or interrupt active punch before recovery tail
  LDA.l Goron_RollState : BNE .exit
  LDA.l Goron_PunchTimer : CMP.b #$04 : BCS .exit

  LDA.l Goron_PunchCombo : BEQ .first_punch
    LDA.l Goron_PunchHand : EOR.b #$01 : BRA .store_hand
.first_punch
  LDA.l Goron_PunchHand : AND.b #$F0        ; preserve walk-step high nibble
.store_hand
  STA.l Goron_PunchHand

  LDA.b #14 : STA.l Goron_PunchTimer
  LDA.b #28 : STA.l Goron_PunchCombo
  LDA.b $2F : AND.b #$06 : STA.l Goron_PunchDir
  LDA.b #$02 : STA.l $7E012E                ; heavy Goron punch whoosh SFX2

.exit
  PLB : PLP
  RTL
}

; ------------------------------------------------------------------------------
; Shared Front Hitbox Scanner ($00/$01=X16, $02/$03=Y16, $06=recoil, A=damage)
; Caller guarantees DBR=$7E, M/X=8. Preserves DP $00..$07 via stack when needed.
; ------------------------------------------------------------------------------
Goron_HitAtPoint_Near:
{
  PHA                                       ; save damage amount on stack
  LDA.b $06 : PHA                           ; save recoil direction

  ; 1. Cut Overworld tall grass / bushes in strike zone
if defined("FORM_ABILITIES_DEFINED")
  REP #$20
  ; Keep the world point on the stack. The bush probe uses Y,X and
  ; converts its input coordinates to a map index in direct page.
  LDA.b $00 : PHA
  LDA.b $02 : PHA : STA.b $00
  LDA 3,S : STA.b $02
  SEP #$20
  JSL FormAbilities_CutBushAt_Long|$800000
  REP #$20
  PLA : STA.b $02
  PLA : STA.b $00
  SEP #$20
endif

  ; 2. Check all active sprites in room/area
  LDY.b #$0F
.scan
  LDA.w SprState,Y : CMP.b #$09 : BEQ + : BRL .next : +
  LDA.w SprType, Y
  CMP.b #$54 : BEQ .use_boss_box
  CMP.b #$92 : BNE .use_std_box
.use_boss_box
  JSR Goron_HitBossPoint_Near
  BRA .hit_check_done
.use_std_box
  JSL ExtraMasks_HitSpritePoint_Long|$800000
.hit_check_done
  BCS + : BRL .next : +
    LDA.w SprType, Y
    CMP.b #$1E : BNE .not_csw
      JSL ExtraMasks_FlipCrystalSwitch_Long|$800000
      BRL .next
.not_csw
    CMP.b #$AF : BNE .not_msw
      JSR Goron_HitMineswitch_Near
      BRL .next
.not_msw
if !DISABLE_SPRITES == 0
    CMP.b #$B7 : BNE +
    JSL KD_StrikeRubble : BCC + : BRL .next : +
    LDA.w SprType,Y
endif
if defined("OreWagonTrack")
if defined("GoronRubbleEnabled")
    CMP.b #Sprite_DungeonWeb : BNE +
      JSR Goron_StrikeRubble
      BRL .next
    +
endif
    CMP.b #$A3 : BNE +
      JSR Goron_StrikeOreWagon
      BRL .next
    +
endif
    CMP.b #$D8 : BCC + : BRL .next : +
    LDA.w SprNbrOAM, Y : BPL + : BRL .next : +
if !DISABLE_SPRITES == 0
    LDA.w SprType, Y : CMP.b #$92 : BNE .ordinary_armor
    LDA.b $1B : BEQ .ordinary_armor
    LDA.b $A1 : BNE .ordinary_armor
    LDA.b $A0 : CMP.b #$C8 : BNE .ordinary_armor
      ; Dodongo owns his armor response, including the impervious rolling form.
      LDA.w !GORON_SPR_MISCB, Y : CMP.b #$03 : BCS .exposed
      LDA.w SprAction, Y : CMP.b #$08 : BEQ .rolling : CMP.b #$05 : BEQ .rolling
        JSR Goron_ArmoredTink_Near : BRA .next
.rolling
      JSR Goron_HitDodongo_Near : BRA .next
.exposed
      LDA.w SprRecoil, Y : BNE .next
      LDA.b 2,S : CMP.w SprHealth, Y : BCC .normal_enemy
        PHY : TYX
        JSL KingDodongo_GoronDefeat|$800000
        PLY : BRA .next
.ordinary_armor
endif
    LDA.w SprGfxProps, Y : BIT.b #$40 : BNE .next
    LDA.w SprType, Y
    CMP.b #$54 : BNE .not_lanmola
      JSR Goron_HitLanmola_Near
      BCS .next
      BRA .normal_enemy
.not_lanmola
    CMP.b #$92 : BNE .normal_enemy
      JSR Goron_HitDodongo_Near
      BCS .next
.normal_enemy
    LDA.w SprRecoil, Y : BNE .next          ; already recovering (1 hit per strike window)
      LDA.b 1, S : STA.b $06                ; restore caller recoil dir
      LDA.b 2, S                            ; damage
      JSL ExtraMasks_DamageSprite_Long|$800000
      LDA.l Goron_PunchTimer : BEQ +
      PHY : PHX
      REP #$20 : LDA.b $00 : PHA : LDA.b $02 : PHA : LDA.b $04 : PHA : LDA.b $06 : PHA
      SEP #$20 : LDY.b #0 : LDA.b #$1B : JSL $099395 ; native fist-height impact spark
      REP #$20 : PLA : STA.b $06 : PLA : STA.b $04 : PLA : STA.b $02 : PLA : STA.b $00
      SEP #$20 : PLX : PLY
    +
      ; Brief punch impact SFX3 enhancement
      LDA.b #$08 : STA.w $012F
.next
  DEY : BMI + : BRL .scan : +

  PLA : PLA
  RTS
}

if defined("OreWagonTrack")
; Called only for a same-floor point hit on a live cart, DBR=$7E.
Goron_StrikeOreWagon:
{
  LDA.b $1B : BNE + : RTS : +
  LDA.b $35 : ORA.b $A1 : BEQ + : RTS : +
  LDA.b $A0 : CMP.b #$99 : BNE .done
  LDA.w SprSubtype,Y : CMP.b #!OreWagonTrack : BNE .done
  LDA.w SprAction,Y : BNE .done
  LDA.l Goron_RollState : BNE .rolling
  LDA.l Goron_PunchTimer : CMP.b #$04 : BCC .done
  CMP.b #$08 : BCS .done
  LDA.w $0403 : BIT.b #(GoronOreExpressFlag>>8) : BNE .done
  LDA.w SprMiscG,Y : BNE .done
if defined("GoronRubbleEnabled")
  JSR Goron_FindBerthRubble : BCS .done
endif
  LDA.b #!OreWagonLoose : STA.w SprMiscG,Y
  LDA.b #$1F : STA.w $012F ; break
  RTS
.rolling
  CMP.b #$03 : BEQ .has_momentum
  CMP.b #$02 : BNE .done
  LDA.l Goron_RollTimer : CMP.b #$08 : BCC .done
.has_momentum
  LDA.l Goron_RollDir : CMP.b #$04 : BNE .done
  LDA.w $0403 : BIT.b #(GoronOreExpressFlag>>8) : BNE .board
  LDA.w SprMiscG,Y : CMP.b #!OreWagonLoose : BNE .done
if defined("GoronRubbleEnabled")
  JSR Goron_FindBerthRubble : BCS .done
endif
  LDA.w $0403 : ORA.b #(GoronOreExpressFlag>>8) : STA.w $0403
.board
  LDA.b #$00 : STA.w SprMiscG,Y
  JSR Goron_CancelRoll_Near
  LDA.b #$03 : STA.w SprTimerE,Y
.done
  RTS
}

; Draw cargo above the rim, plus the removable stone at the east wheel.
; Entry from the cart with its original DBR (low WRAM mirror).
Goron_DrawOreWagon:
{
  JSL Sprite_PrepOamCoord
  LDA.b #$08 : JSL OAM_AllocateFromRegionC
  LDY.b #$00
  REP #$20
  LDA.b $00 : SEC : SBC.w #$0005 : STA.b $04
  LDA.b $02 : SEC : SBC.w #$0013 : STA.b $06
  SEP #$20
  LDA.b #$02 : JSR Goron_DrawStone
  LDA.b $A0 : CMP.b #$99 : BNE .done
  LDA.w $0403 : BIT.b #(GoronOreExpressFlag>>8) : BNE .done
  LDA.w SprMiscG,X : BNE .done
if defined("GoronRubbleEnabled")
  JSR Goron_FindBerthRubble : BCS .done
endif
  REP #$20
  LDA.b $00 : CLC : ADC.w #$000D : STA.b $04
  LDA.b $02 : CLC : ADC.w #$0006 : STA.b $06
  SEP #$20
  LDY.b #$04
  LDA.b #$00 : JSR Goron_DrawStone
.done
  RTL
}

; One rock using scenery CHR. A = OAM size, Y = byte offset, $04/$06 = screen X/Y.
Goron_DrawStone:
{
  STA.b $08
  LDA.b $04 : STA ($90),Y : INY
  REP #$20
  LDA.b $06 : CLC : ADC.w #$0010 : CMP.w #$0100
  SEP #$20
  LDA.b $06 : BCC + : LDA.b #$F0 : +
  STA ($90),Y : INY
  ; LASTSPRSET1 caches the relative sheet currently loaded in OBJ slot 1.
  ; Elsewhere the common dungeon sheet provides a smaller pile of rock chips.
  LDA.l $7EC2FD : CMP.b #$0F : BNE .chips
  LDA.b #$46 : STA ($90),Y : INY
  LDA.b #$3D : BRA .property ; cart sheet, SP-6 stone ramp (5,2,3,4)
.chips
  LDA.b #$4E : STA ($90),Y : INY
  LDA.b #$30
.property
  STA ($90),Y
  TYA : LSR #2 : TAY
  LDA.b $05 : AND.b #$01
  ORA.b $08
  STA ($92),Y
  RTS
}
if defined("GoronRubbleEnabled")
incsrc "Sprites/Objects/goron_rubble.asm"
endif
endif

; Room $78 surfacing Lanmolas (Action $06): Spiked Roll ($03) staggers into Action $07;
; unspiked punch/roll tinks harmlessly to block bypass damage. Returns C=1 if handled.
Goron_HitLanmola_Near:
{
  LDA.b $1B : BEQ .normal
  LDA.b $A1 : BNE .normal
  LDA.b $A0 : CMP.b #$78 : BNE .normal
  LDA.w SprAction, Y : CMP.b #$06 : BNE .normal
    LDA.l Goron_RollState : CMP.b #$03 : BNE Goron_ArmoredTink_Near
      LDA.w !GORON_SPR_TIMERE, Y : BNE .handled
      LDA.b #$07 : STA.w SprAction, Y
      LDA.b #$30 : STA.w !GORON_SPR_TIMERC, Y
      LDA.b #$60 : STA.w !GORON_SPR_TIMERE, Y
      LDA.b #$10 : STA.w SprRecoil, Y
      LDA.w SprHealth, Y : CMP.b #$03 : BCC .sfx
        SEC : SBC.b #$02 : STA.w SprHealth, Y
.sfx
      LDA.b #$21 : STA.w $012F
      LDA.b #$08 : STA.w $012E
.handled
    SEC : RTS
.normal
  CLC : RTS
}

Goron_ArmoredTink_Near:
{
  LDA.b #$05 : STA.w $012E
  SEC : RTS
}

; King Dodongo ($92): while masked (SprMiscB < 3), only Spiked Roll ($03) clashes &
; chips skull armor (HP -= 2 clamped >= $08); Punch/unspiked Roll tinks harmlessly.
; Returns C=1 if handled (armored/clashed), C=0 if unmasked normal damage applies.
Goron_HitDodongo_Near:
{
  LDA.w !GORON_SPR_MISCB, Y : CMP.b #$03 : BCC + : CLC : RTS : +
    LDA.w SprRecoil, Y : BEQ + : BRL .handled : +
    LDA.l Goron_RollState : CMP.b #$03 : BNE Goron_ArmoredTink_Near
      LDA.w SprHealth, Y : CMP.b #$09 : BCC .hp_kept
        SEC : SBC.b #$02
        CMP.b #$08 : BCS .hp_set
          LDA.b #$08
.hp_set
        STA.w SprHealth, Y
.hp_kept
if !DISABLE_SPRITES == 0
      LDA.b $1B : BEQ .rebound
      LDA.b $A1 : BNE .rebound
      LDA.b $A0 : CMP.b #$C8 : BNE .rebound
      LDA.w SprAction, Y : CMP.b #$08 : BEQ + : CMP.b #$05 : BNE .rebound : +
        PHX : LDA.l Goron_RollDir : LSR : TAX : LDA.l .jaw_from_roll,X : PLX : STA.l KD_JawDir
        LDA.l KD_Race : BNE + : LDA.b #1 : STA.l KD_Race : +
        LDA.b #$03 : STA.w SprAction, Y ; both rolls collide, exposing the boss
        LDA.b #$70 : STA.w SprTimerA, Y
.rebound
endif
      LDA.b #$18 : STA.w SprRecoil, Y
      LDA.b #$21 : STA.w $012F
      LDA.b #$05 : STA.w $012E
      LDA.b #$04 : STA.l Goron_RollState
      LDA.b #10  : STA.l Goron_RollTimer
      LDA.b #$00 : STA.l Goron_StallCount : STA.l Goron_SpikeMpTimer
      LDA.b $22  : STA.l Goron_PrevX
      LDA.b $20  : STA.l Goron_PrevY
      LDA.b #$10 : STA.l $7E031F
      LDA.b #$02 : STA.l $7E011C : LDA.b #$00 : STA.l $7E011D
.handled
    SEC : RTS
.jaw_from_roll
  db 0,0,3,2 ; face the punch coming from the side, or use the front jaw
}

; Compute 16-bit target point ahead of Link ($22/$20 + Goron_HitOffX/Y[dir]) into $00/$02.
; In: A = dir (0/2/4/6), DBR=$7E, M/X=8. Out: $00/$01=X16, $02/$03=Y16, $06=dir.
Goron_ProjectAhead_Near:
{
  AND.b #$06 : STA.b $06
  TAX
  REP #$20
  LDA.b $22 : CLC : ADC.l Goron_HitOffX16, X : STA.b $00
  LDA.b $20 : CLC : ADC.l Goron_HitOffY16, X : STA.b $02
  SEP #$20
  RTS
}

; ------------------------------------------------------------------------------
; Goron_YActionTick (called from ExtraMasks_YActionTick when !CurrentMask == $0B)
; Entry: M/X=8, DBR=$7E. Preserves DP? Caller doesn't rely on DP $00..$0F.
; ------------------------------------------------------------------------------
Goron_YActionTick:
{
  LDA.l GoronMaskOwned : CMP.b #$01 : BEQ + : RTL : +

  ; Cancel roll safely on room/area transitions or unpaused non-playable modes
  LDA.l Goron_RollState : BEQ .after_area_chk
    LDA.b $1B : BNE .chk_rm
      LDA.b $8A : BRA .cmp_key
.chk_rm
    LDA.b $A0
.cmp_key
    CMP.l Goron_AreaKey : BNE .force_cancel
    LDA.b $10
    CMP.b #$07 : BEQ +
    CMP.b #$09 : BEQ +
    CMP.b #$0B : BNE .force_cancel
  +
    LDA.b $35 : ORA.b $11 : ORA.b $6C : ORA.b $5D : BNE .force_cancel
    BRA .after_area_chk
.force_cancel
    JSR Goron_CancelRoll_Near
.after_area_chk

  LDA.l Goron_RollState
  BEQ .state_idle
  CMP.b #$01 : BNE + : BRL .state_curl : +
  CMP.b #$02 : BNE + : BRL .state_roll : +
  CMP.b #$03 : BNE + : BRL .state_roll : +
  CMP.b #$04 : BNE + : BRL .state_bonk : +
  BRL .state_uncurl

; --- STATE 0: Idle / Walk — press Y to begin 8-frame Curl ---
.state_idle
if defined("GORON_EXPLOSIVES")
  JSR Goron_UseExplosive
endif
  LDA.l Goron_PunchTimer : CMP.b #4 : BCC + : BRL .done : +
  LDA.b $35 : BEQ + : BRL .done : +
  LDA.b $F4 : AND.b #$40 : BNE + : BRL .done : +
  LDA.b #$40 : TRB.b $F4
  LDA.b $11 : ORA.b $6C : ORA.b $5D : BEQ + : BRL .done : +
  LDA.l $7E0FFC : ORA.l $7E02E4 : ORA.b $46 : BEQ + : BRL .done : +
  LDA.l $7E0301 : ORA.l $7E037A : BEQ + : BRL .done : +

  LDA.b #$01 : STA.l Goron_RollState
  LDA.b #$08 : STA.l Goron_RollTimer
  LDA.b $2F : AND.b #$06 : STA.l Goron_RollDir
  LDA.b #$00 : STA.l Goron_StallCount : STA.l Goron_SpikeMpTimer
  LDA.b $22 : STA.l Goron_PrevX
  LDA.b $20 : STA.l Goron_PrevY
  LDA.b $1B : BNE .stamp_room
    LDA.b $8A : BRA .store_area
.stamp_room
  LDA.b $A0
.store_area
  STA.l Goron_AreaKey
  LDA.b #$23 : STA.l $7E012F                ; curl start swoosh
  BRL .lock_freeze_controls

; --- STATE 1: Curling into Ball (8f freeze) ---
.state_curl
  LDA.b $F0 : AND.b #$40 : BNE .curl_held
    ; Released Y early during curl -> quick uncurl
    LDA.b #$05 : STA.l Goron_RollState
    LDA.b #$04 : STA.l Goron_RollTimer
    BRL .lock_freeze_controls
.curl_held
  LDA.l Goron_RollTimer : DEC A : STA.l Goron_RollTimer
  BNE .curl_wait
    ; Transition into active Unspiked Roll
    LDA.b #$02 : STA.l Goron_RollState
    LDA.b #$00 : STA.l Goron_RollTimer : STA.l Goron_StallCount
    LDA.b $22 : STA.l Goron_PrevX
    LDA.b $20 : STA.l Goron_PrevY
    LDA.b #$23 : STA.l $7E012F
    BRL .apply_roll_controls
.curl_wait
  BRL .lock_freeze_controls

; --- STATE 2 & 3: Rolling & Spiked Rolling (hold Y to roll, steer with D-pad) ---
.state_roll
  ; Release Y ($F0 bit 6 = Y held) -> transition cleanly to State 5 (Uncurl)
  LDA.b $F0 : AND.b #$40 : BNE .still_rolling
    LDA.b #$05 : STA.l Goron_RollState
    LDA.b #$06 : STA.l Goron_RollTimer
    LDA.b #$00 : STA.l Goron_SpikeMpTimer
    BRL .lock_freeze_controls
.still_rolling

  ; At a bend accept the newly pressed direction while the old one is still held.
  LDA.b $F4 : AND.b #$0F : TAX
  LDA.l Goron_DpadToDir,X : BPL .steer
  LDA.b $F0 : AND.b #$0F : TAX
  LDA.l Goron_DpadToDir, X
  BMI .keep_roll_dir
.steer
  CMP.l Goron_RollDir : BEQ .keep_roll_dir
  STA.l Goron_RollDir
  JSR Goron_RollDust
.keep_roll_dir
if defined("GORON_EXPLOSIVES")
  LDA.l Goron_RollDir : STA.b $2F
  JSR Goron_UseExplosive
endif

  ; Wall collision stall check (skip first 2 frames so roll velocity starts cleanly)
  LDA.l Goron_RollState : CMP.b #$03 : BEQ .chk_stall
  LDA.l Goron_RollTimer : CMP.b #$02 : BCC .save_pos_only
.chk_stall
  LDA.b $22 : CMP.l Goron_PrevX : BNE .moved
  LDA.b $20 : CMP.l Goron_PrevY : BNE .moved
    LDA.l Goron_StallCount : INC A : STA.l Goron_StallCount
    CMP.b #$02 : BCC +
      BRL .trigger_bonk
    +
    BRA .after_stall
.moved
  ; Use the moving boots puff on dry ground. Avoid the allocator's
  ; replacement path when all five gameplay ancilla slots are busy.
  LDA.b $1A : AND.b #$07 : BNE .save_pos_only
  LDA.w $0351 : BNE .save_pos_only
  LDX.b #$04
.dust_slot
  LDA.w $0C4A, X : BEQ .dust
  DEX : BPL .dust_slot
  BRA .save_pos_only
.dust
  LDY.b #$00 : LDA.b #$1E
  JSL !GORON_ADD_DASH_DUST
.save_pos_only
  LDA.b $22 : STA.l Goron_PrevX
  LDA.b $20 : STA.l Goron_PrevY
  LDA.b #$00 : STA.l Goron_StallCount
.after_stall

  ; Momentum / Spikes progression
  LDA.l Goron_RollState : CMP.b #$03 : BEQ .tick_spikes
    LDA.l Goron_RollTimer : CMP.b #!GORON_SPIKE_CHARGE_FRAMES : BCS .try_erupt_spikes
      INC A : STA.l Goron_RollTimer
      BRA .roll_hit
.try_erupt_spikes
    LDA.l $7EF36E : BEQ .roll_hit           ; Current Magic == 0 -> remain unspiked
      DEC A : STA.l $7EF36E
      LDA.b #$03 : STA.l Goron_RollState
      LDA.b #!GORON_SPIKE_MP_INTERVAL : STA.l Goron_SpikeMpTimer
      JSR Goron_RollDust
      LDA.b #$27 : STA.l $7E012E            ; power spike erupt chime SFX2
      BRA .roll_hit

.tick_spikes
  LDA.l Goron_SpikeMpTimer : DEC A : STA.l Goron_SpikeMpTimer
  BNE .roll_hit
    LDA.b #!GORON_SPIKE_MP_INTERVAL : STA.l Goron_SpikeMpTimer
    LDA.l $7EF36E : BNE .drain_ok
      ; Out of MP -> smoothly revert to unspiked roll
      LDA.b #$02 : STA.l Goron_RollState
      LDA.b #$00 : STA.l Goron_RollTimer
      BRA .roll_hit
.drain_ok
    DEC A : STA.l $7EF36E

.roll_hit
  ; Hit enemies & cut bushes ahead every 2 frames
  LDA.b $1A : AND.b #$01 : BNE .go_roll_ctrl
    LDA.l Goron_RollDir : JSR Goron_ProjectAhead_Near
    LDA.l Goron_RollState : CMP.b #$03 : BEQ .dmg_spiked
      LDA.b #$03 : BRA .do_hit
.dmg_spiked
    LDA.b #$08
.do_hit
    JSR Goron_HitAtPoint_Near
.go_roll_ctrl
  LDA.l Goron_RollState : BNE + : BRL .done : +
  BRL .apply_roll_controls

.trigger_bonk
  ; Heavy Goron wall impact: 10-frame recoil + camera rumble + SFX
  LDA.b #$04 : STA.l Goron_RollState
  LDA.b #10  : STA.l Goron_RollTimer
  LDA.b #$00 : STA.l Goron_StallCount : STA.l Goron_SpikeMpTimer
  LDA.b $22 : STA.l Goron_PrevX
  LDA.b $20 : STA.l Goron_PrevY
  LDA.b #$03 : STA.l $7E012F                ; wall bonk thud SFX3
  ; Shake camera briefly on heavy wall impact
  LDA.b #$02 : STA.l $7E011C : LDA.b #$00 : STA.l $7E011D
  ; Cut bush / rock trigger right ahead of impact point
  LDA.l Goron_RollDir : JSR Goron_ProjectAhead_Near
  LDA.b #$04 : JSR Goron_HitAtPoint_Near
  BRL .apply_bonk_controls

; --- STATE 4: Wall Bonk Recoil (10f) ---
.state_bonk
  ; Rear-wall collision safety (stop recoil cleanly after 2 stalled frames)
  LDA.b $22 : CMP.l Goron_PrevX : BNE .bonk_moved
  LDA.b $20 : CMP.l Goron_PrevY : BNE .bonk_moved
    LDA.l Goron_StallCount : INC A : STA.l Goron_StallCount
    CMP.b #$02 : BCS .bonk_end
    BRA .bonk_tick
.bonk_moved
  LDA.b $22 : STA.l Goron_PrevX
  LDA.b $20 : STA.l Goron_PrevY
  LDA.b #$00 : STA.l Goron_StallCount
.bonk_tick
  ; Alternate small 16-bit sign-extended vertical shake (+/-2 px) while bonking
  LDA.l Goron_RollTimer : LSR A : BCC .shake_pos
    REP #$20
    LDA.w #$FFFE : STA.l $7E011C
    SEP #$20
    BRA .after_shake
.shake_pos
  REP #$20
  LDA.w #$0002 : STA.l $7E011C
  SEP #$20
.after_shake
  LDA.l Goron_RollTimer : DEC A : STA.l Goron_RollTimer
  BNE .apply_bonk_controls
.bonk_end
  LDA.l Goron_RollDir : AND.b #$06 : STA.b $2F
  JSR Goron_CancelRoll_Near
  BRA .done

; --- STATE 5: Uncurling Recovery (6f freeze) ---
.state_uncurl
  LDA.l Goron_RollTimer : DEC A : STA.l Goron_RollTimer
  BNE .lock_freeze_controls
    JSR Goron_CancelRoll_Near
    BRA .done

; Feed opposite vector to native collision while keeping Goron facing visual direction
.apply_bonk_controls
  LDA.l Goron_RollDir : AND.b #$06 : STA.b $2F
  LSR A : TAX
  LDA.l Goron_OppositeBit, X : STA.b $00
  BRA .write_controls

; Feed forward D-pad vector into native Link collision (keeps Start/Select $30 live)
.apply_roll_controls
  LDA.l Goron_RollDir : AND.b #$06 : STA.b $2F
  LSR A : TAX
  LDA.l Goron_FacingBit, X : STA.b $00
  BRA .write_controls

; Mask D-pad/face buttons; preserve Start/Select ($30) and Y-held ($40 -> $70) on $F0
.lock_freeze_controls
  STZ.b $00
.write_controls
  LDA.b $F0 : AND.b #$70 : ORA.b $00 : STA.b $F0
  LDA.b $F4 : AND.b #$30 : STA.b $F4
  LDA.b $F2 : AND.b #$0F : STA.b $F2
  LDA.b $F6 : AND.b #$0F : STA.b $F6

.done
  RTL
}

; ------------------------------------------------------------------------------
; Goron_FrameTick (called every frame from ExtraMasks_FrameTick when $02B2 == $0B)
; Entry: M/X=8, DBR=$7E. Ticks punch timers/hitbox & selects Goron_Frame (0..53).
; ------------------------------------------------------------------------------
Goron_RollDust:
  LDA.w $0351 : BNE .done
  LDY.b #0 : LDA.b #$1E : JSL $098FBA
.done
  RTS

if defined("GORON_EXPLOSIVES")
; X drops the equipped explosive without surrendering the roll or facing.
Goron_MapX:
  LDA.l $7E02B2 : CMP.b #$0B : BNE .map
  JSL Goron_ExplosiveEquipped : BCC .map
  LDA.b #0 : RTL
.map
  LDA.b $F6 : AND.b #$40 : RTL

; Carry signals a bound X explosive. HUD uses M16, input and map use M8.
Goron_ExplosiveEquipped:
{
  PHP : SEP #$20
  LDA.l ItemBindingSavedVersion : CMP.b #1 : BNE .none
  LDA.l ItemBindingSavedX : CMP.b #4 : BEQ .yes : CMP.b #$1C : BNE .none
  LDA.l BombchuOwned : CMP.b #1 : BNE .none
.yes
  PLP : SEC : RTL
.none
  PLP : CLC : RTL
}

Goron_UseExplosive:
{
  LDA.b $F6 : AND.b #$50 : CMP.b #$40 : BNE .done
  JSL Goron_ExplosiveEquipped : BCC .done
  LDA.b #$40 : TRB.b $F6
  LDA.b $10 : CMP.b #7 : BEQ + : CMP.b #9 : BEQ + : CMP.b #$0B : BNE .done : +
  LDA.b $11 : ORA.b $6C : ORA.b $5D : ORA.b $46 : ORA.b $35 : ORA.b $3C
  ORA.w $02E4 : ORA.w $0FFC : ORA.w $0301 : ORA.w $037A : ORA.w $02EC : BNE .done
  LDA.l $7EF3CC : CMP.b #$0D : BEQ .done
  LDA.l Goron_PunchTimer : BNE .done
  LDA.l Goron_RollState : BEQ .throw : CMP.b #2 : BEQ .throw : CMP.b #3 : BNE .done
.throw
  LDA.l ItemBindingSavedX : JSL Bombchu_AddSelected
.done
  RTS
}
endif


Goron_FrameTick:
{
  LDA.l GoronMaskOwned : CMP.b #$01 : BEQ + : BRL .done : +

  ; Tick punch combo window and active punch timer
  LDA.l Goron_PunchCombo : BEQ + : DEC A : STA.l Goron_PunchCombo : +
  LDA.l Goron_PunchTimer : BEQ .select_frame
    DEC A : STA.l Goron_PunchTimer
    CMP.b #$04 : BCC .select_frame
    CMP.b #$08 : BCS .select_frame
      ; Active strike frames 7..4 (hit damage scales up on right-hand combo follow-up!)
      LDA.l Goron_PunchDir : JSR Goron_ProjectAhead_Near
      JSL LooseRubble_Punch
      LDA.l Goron_PunchHand : AND.b #$01 : BEQ .dmg_first
        LDA.b #$06 : BRA .apply_punch_hit
.dmg_first
      LDA.b #$04
.apply_punch_hit
      JSR Goron_HitAtPoint_Near

.select_frame
  ; Priority 1: Pit Fall ($5B == $02) -> shrinking sequence frames 50..52
  LDA.b $5B : CMP.b #$02 : BNE .chk_water
    LDA.b $5A
    BEQ .pit0
    CMP.b #$01 : BEQ .pit1
      LDA.b #52 : BRL .store_frame
.pit0
    LDA.b #50 : BRL .store_frame
.pit1
    LDA.b #51 : BRL .store_frame

.chk_water
  ; Priority 2: Deep Water Sink ($5D == $04) -> frame 53
  LDA.b $5D : CMP.b #$04 : BNE .chk_item_get
    LDA.l Goron_RollState : BEQ + : JSR Goron_CancelRoll_Near : +
    LDA.b #53 : BRL .store_frame

.chk_item_get
  ; Priority 3: Item Get ($5D == $15 or $02E9 != 0) -> frame 49
  LDA.b $5D : CMP.b #$15 : BEQ .is_itemget
  LDA.w $02E9 : BEQ .chk_shock
.is_itemget
  LDA.b #49 : BRL .store_frame

.chk_shock
  ; Priority 4: Zap / Electrocuted ($5D == $07) -> frames 46..48
  LDA.b $5D : CMP.b #$07 : BNE .chk_damage
    LDA.b $2F : LSR A : AND.b #$03 : TAX
    LDA.l Goron_ShockFrame, X
    BRL .store_frame

.chk_damage
  ; Priority 5: Recoil / Knockback ($4D == $01 or $5D == $02/$06) -> frames 43..45
  LDA.b $4D : CMP.b #$01 : BEQ .is_dmg
  LDA.b $5D : CMP.b #$02 : BEQ .is_dmg
  CMP.b #$06 : BNE .chk_roll_state
.is_dmg
  LDA.b $2F : LSR A : AND.b #$03 : TAX
  LDA.l Goron_DamageFrame, X
  BRL .store_frame

.chk_roll_state
  ; Priority 6: Roll States 1..5
  LDA.l Goron_RollState : BNE +
    BRL .chk_punch
  +
  CMP.b #$01 : BNE .not_curl
    LDA.l Goron_RollTimer : CMP.b #$05 : BCS +
      LDA.b #34 : BRL .store_frame
    +
    LDA.b #33 : BRL .store_frame
.not_curl
  CMP.b #$05 : BNE .not_uncurl
    LDA.l Goron_RollTimer : CMP.b #$04 : BCS +
      LDA.b #33 : BRL .store_frame
    +
    LDA.b #34 : BRL .store_frame
.not_uncurl
  CMP.b #$04 : BNE .is_rolling
    ; Wall bonk stun -> sit/hurt pose facing impact direction
    LDA.l Goron_RollDir : LSR A : AND.b #$03 : TAX
    LDA.l Goron_DamageFrame, X
    BRL .store_frame

.is_rolling
  ; States 2 (Unspiked) & 3 (Spiked): U/D vs L/R 2-frame tumbling phase
  CMP.b #$03 : BEQ .spiked_frames
    LDA.b $1A : LSR #2 : AND.b #$01 : STA.b $00
    LDA.l Goron_RollDir : AND.b #$04 : BNE .roll_side
      LDA.b #35 : CLC : ADC.b $00 : BRL .store_frame
.roll_side
    LDA.b #37 : CLC : ADC.b $00 : BRL .store_frame
.spiked_frames
  LDA.b $1A : LSR A : AND.b #$01 : STA.b $00
  LDA.l Goron_RollDir : AND.b #$04 : BNE .spike_side
    LDA.b #39 : CLC : ADC.b $00 : BRL .store_frame
.spike_side
  LDA.b #41 : CLC : ADC.b $00 : BRL .store_frame

.chk_punch
  ; Priority 7: Punch (14..1 -> windup/extend x L/R hand)
  LDA.l Goron_PunchTimer : BEQ .chk_walk
    CMP.b #10 : BCS .p_wind
    CMP.b #3  : BCC .p_wind
      LDA.b #$01 : BRA .p_phase
.p_wind
    LDA.b #$00
.p_phase
    STA.b $00
    LDA.l Goron_PunchHand : AND.b #$01 : ASL A : ORA.b $00 : STA.b $00
    LDA.l Goron_PunchDir : LSR A : AND.b #$03 : TAX
    LDA.l Goron_PunchBaseFrame, X
    CLC : ADC.b $00
    BRA .store_frame

.chk_walk
  ; Priority 8: Walk vs Idle (advance 6-step walk cycle only while actively moving)
  LDA.b $5D : BNE .is_idle
  LDA.w $02E4 : BNE .is_idle
  LDA.b $26 : ORA.b $27 : BNE .is_walking
  LDA.b $F0 : AND.b #$0F : BEQ .is_idle
.is_walking
  ; High nibble of Goron_PunchHand stores walk step 0..5 ($00,$10..$50), ticking every 4f
  LDA.l Goron_PunchHand : AND.b #$0F : STA.b $01
  LDA.l Goron_PunchHand : LSR #4
  CMP.b #$06 : BCC + : LDA.b #$00 : +
  TAX
  LDA.b $1A : AND.b #$03 : BNE .keep_walk_step
    INX : CPX.b #$06 : BCC + : LDX.b #$00 : +
    TXA : ASL #4 : ORA.b $01 : STA.l Goron_PunchHand
.keep_walk_step
  STX.b $00
  LDA.b $2F : LSR A : AND.b #$03 : TAX
  LDA.l Goron_WalkBaseFrame, X
  CLC : ADC.b $00
  BRA .store_frame

.is_idle
  LDA.b $2F : LSR A : AND.b #$03 : TAX
  LDA.l Goron_WalkIdleFrame, X

.store_frame
  CMP.b #!GORON_FRAME_COUNT : BCC + : LDA.b #$00 : +
  STA.l Goron_Frame

.done
  RTL
}

; ------------------------------------------------------------------------------
; Goron_GetSubVel (tail-called from Masks/bunny_hood.asm LinkState_BunnyHoodRun)
; Entry: M=8, X=8, X = SubVelocityValues index (0=ground, 1=diag, $0C=slosh, etc.)
; Out:   A = sub-velocity byte, C=0 (CLC : RTL). Preserves X, Y, DBR.
; ------------------------------------------------------------------------------
Goron_GetSubVel:
{
  LDA.l Goron_RollState
  BEQ .normal_vel
  CMP.b #$01 : BEQ .freeze_vel
  CMP.b #$05 : BEQ .freeze_vel
  CMP.b #$04 : BEQ .bonk_vel
  CMP.b #$03 : BEQ .spike_vel

  ; State 2: Unspiked Roll speed ($28 ground, $1E diag/slosh)
  CPX.b #$00 : BNE +
    LDA.b #!GORON_ROLL_VEL : CLC : RTL
  +
  CPX.b #$01 : BEQ .roll_diag
  CPX.b #$0C : BNE .vanilla
.roll_diag
  LDA.b #!GORON_ROLL_DIAG : CLC : RTL

.spike_vel
  ; State 3: Spiked Roll speed ($36 ground, $28 diag/slosh)
  CPX.b #$00 : BNE +
    LDA.b #!GORON_SPIKE_VEL : CLC : RTL
  +
  CPX.b #$01 : BEQ .spike_diag
  CPX.b #$0C : BNE .vanilla
.spike_diag
  LDA.b #!GORON_SPIKE_DIAG : CLC : RTL

.bonk_vel
  LDA.b #!GORON_BONK_VEL : CLC : RTL

.freeze_vel
  LDA.b #$00 : CLC : RTL

.normal_vel
  ; Plant feet during heavy punch
  LDA.l Goron_PunchTimer : BNE .freeze_vel
  CPX.b #$00 : BNE +
    LDA.b #!GORON_WALK_VEL : CLC : RTL
  +
  CPX.b #$01 : BNE .vanilla
    LDA.b #!GORON_WALK_DIAG : CLC : RTL

.vanilla
  LDA.l $87E227, X                          ; SubVelocityValues
  CLC
  RTL
}

; ------------------------------------------------------------------------------
; Goron_DrawPose (jumped from FeatherFlip_DrawPoseHook in Items/jump_feather.asm)
; Entry: M=8, X=8, DBR=$0D, [3-byte JSL return inside LinkOAM_DrawPose on stack]
; Writes 4x 16x16 OAM slots cleanly at $0352 + $10, $14, $18, $1C (never touches Shadow).
; ------------------------------------------------------------------------------
Goron_DrawPose:
{
  ; Resolve Link's OAM slot block safely into Y ($0352+$10..+$1C)
  REP #$30
  LDA.w $0352
  CLC : ADC.w #$0010
  TAY
  SEP #$20

  ; Invisible Link ($4B == $0C): hide all 4 slots and exit
  LDA.b $4B : CMP.b #$0C : BNE .visible
    LDA.b #$F0
    STA.w $0801, Y : STA.w $0805, Y : STA.w $0809, Y : STA.w $080D, Y
    REP #$20
    TYA : LSR #2 : TAX
    SEP #$20
    LDA.b #$01
    STA.w $0A20, X : STA.w $0A21, X : STA.w $0A22, X : STA.w $0A23, X
    BRL .finish_oam

.visible
  ; Grounded base screen coords (BaseSX16 = $22 - $E2 - 8, BaseSY16 = $20 - $E8 - 8 - Z)
  LDA.b $25 : BMI .z_neg
    LDA.b $24 : BRA .z_ok
.z_neg
  LDA.b $24 : CMP.b #$F0 : BCC .z_ok
    LDA.b #$00
.z_ok
  REP #$20
  AND.w #$00FF : STA.b $0E
  LDA.b $22 : SEC : SBC.b $E2 : SEC : SBC.w #$0008 : STA.b $0A ; BaseSX16
  LDA.b $20 : SEC : SBC.b $E8 : SEC : SBC.w #$0008
  SEC : SBC.b $0E : STA.b $06                                  ; BaseSY16
  SEP #$20

  ; Validate frame index & check if H-flip ($40) applies (side-facing pose + facing Right $06)
  LDA.l Goron_Frame : CMP.b #!GORON_FRAME_COUNT : BCC +
    LDA.b #$00
  +
  REP #$20
  AND.w #$00FF
  TAX
  SEP #$20
  LDA.l Goron_FrameIsSide, X : BEQ .no_hflip

  ; Active direction depends on current Goron state (punch -> roll -> facing)
  LDA.l Goron_PunchTimer : BEQ +
    LDA.l Goron_PunchDir : BRA .chk_right
  +
  LDA.l Goron_RollState : BEQ +
    LDA.l Goron_RollDir : BRA .chk_right
  +
  LDA.b $2F
.chk_right
  AND.b #$06 : CMP.b #$06 : BNE .no_hflip
    LDA.b #$40 : BRA .set_attr
.no_hflip
  LDA.b #$00
.set_attr
  PHA                                       ; save HFlip flag (0 or $40)
  ORA.b $65 : ORA.w $0347 : STA.b $0C       ; Attribute byte ($65 bg prio | $0347 SP-7 | hflip)

  PLA : BEQ .idx_norm
    LDA.b #$04 : BRA .loop_init
.idx_norm
  LDA.b #$00
.loop_init
  ; Store H-flip table base (0 or 4) in DP $0F; loop counter i = 0..3 in DP $0E
  STA.b $0F
  STZ.b $0E
.emit_loop
  LDA.b $0F : CLC : ADC.b $0E
  REP #$20
  AND.w #$00FF : TAX
  SEP #$20
  LDA.l Goron_TileXOff, X : STA.b $08       ; dx (0 or 16)
  LDA.l Goron_TileYOff, X : STA.b $09       ; dy (0 or 16)

  LDA.b $0E
  REP #$20
  AND.w #$00FF : TAX
  SEP #$20
  LDA.l Goron_TileChr, X : STA.b $0D        ; CHR ($00, $02, $04, $06)
  JSR Goron_EmitOamSlot_Near
  INY #4

  INC.b $0E
  LDA.b $0E : CMP.b #$04 : BCC .emit_loop

.finish_oam
  SEP #$30
  PLA : PLA : PLA                           ; drop 3-byte JSL return inside LinkOAM_DrawPose
  JML $0DAA18                               ; LinkOAM_RunFinalAdjustments
}

; Writes one 16x16 OAM slot at $0800,Y + hi-table $0A20,(Y>>2).
; Entry: M=8, X=8, DBR=$0D, Y = OAM byte offset, $0A=BaseSX16, $06=BaseSY16,
;        $08=dx, $09=dy, $0D=CHR, $0C=attr. Preserves X ($0E safe), Y, $06, $0A, $0C.
Goron_EmitOamSlot_Near:
{
  PHY
  REP #$20
  LDA.b $08 : AND.w #$00FF
  CLC : ADC.b $0A : STA.b $00               ; tile X16
  CLC : ADC.w #$0010
  CMP.w #$0110 : BCS .hide                  ; outside [-16, 255]

  LDA.b $09 : AND.w #$00FF
  CLC : ADC.b $06 : STA.b $02               ; tile Y16
  CLC : ADC.w #$0010
  CMP.w #$00F0 : BCS .hide                  ; outside [-16, 223]

  SEP #$20
  LDA.b $00 : STA.w $0800, Y
  LDA.b $02 : STA.w $0801, Y
  LDA.b $0D : STA.w $0802, Y
  LDA.b $0C : STA.w $0803, Y

  ; Hi-table: size bit 1 ($02 for 16x16) | offscreen X bit 0 ($01 if X16 high byte != 0)
  LDA.b $01 : BNE .hi_neg
    LDA.b #$02 : BRA .store_hi
.hi_neg
  LDA.b #$03
  BRA .store_hi

.hide
  SEP #$20
  LDA.b #$F0 : STA.w $0801, Y
  LDA.b #$02

.store_hi
  PHA
  REP #$20
  TYA : LSR #2 : TAX
  SEP #$20
  PLA
  STA.w $0A20, X
  PLY
  RTS
}

; ------------------------------------------------------------------------------
; Goron_LinkDmaPrefix (chained from Mermaid_LinkDmaPrefix in NMI)
; Entry invariants: M=8, X=16, DBR=$00, VMAIN=$80, DMA0=$1801.
; Uploads 2x 256 B Goron 32x32 frame ($4000/$4100) on frame change, preserves
; $4090..$40DF/$4190..$41DF (Rupee/Shadow/Misc), and exits to JML $008ADB
; so $008A5C/$008AA2 NEVER overwrite Goron CHR tiles $05..$07 / $15..$17.
; ------------------------------------------------------------------------------
Goron_LinkDmaPrefix:
{
  LDA.w !CurrentMask : CMP.b #!GORON_FORM_ID : BEQ .active
    LDA.b #$FF : STA.l Goron_UploadedFrame
    LDY.w #$4100 : STY.w $2116
    JML $008A12

.active
  LDA.l Goron_Frame : CMP.b #!GORON_FRAME_COUNT : BCC +
    LDA.b #$00
  +
  CMP.l Goron_UploadedFrame : BEQ .restore_rupee_misc

  PHA                                       ; save new frame ID
  REP #$20
  AND.w #$00FF : XBA : ASL A                ; A = frame * 512
  CLC : ADC.w #$8000 : TAY                  ; Y = Bank $7B top-half ptr
  SEP #$20

  LDA.b #$7B : STA.w $4304                  ; DMA0 Bank $7B
  LDX.w #$4000 : STX.w $2116                ; VRAM $4000 (top halves $00..$07)
  STY.w $4302
  LDX.w #$0100 : STX.w $4305
  LDA.b #$01 : STA.w $420B

  LDX.w #$4100 : STX.w $2116                ; VRAM $4100 (bot halves $10..$17)
  REP #$20
  TYA : CLC : ADC.w #$0100 : TAY
  SEP #$20
  STY.w $4302
  LDX.w #$0100 : STX.w $4305
  LDA.b #$01 : STA.w $420B

  PLA
  STA.l Goron_UploadedFrame

.restore_rupee_misc
  ; Restore $7E banks and transfer ONLY $4090..$40DF & $4190..$41DF (skip $4050/$4070!)
  LDA.b #$7E
  STA.w $4304 : STA.w $4314 : STA.w $4324 : STA.w $4334 : STA.w $4344
  LDX.w #$0040

  LDY.w #$4090 : STY.w $2116
  LDY.w $0AC8  : STY.w $4322 : STX.w $4325  ; Misc ($09/$0A)
  LDY.w $0AE0  : STY.w $4332                ; Rupee ($0B)
  LDY.w #$0020 : STY.w $4335
  LDY.w $0AD8  : STY.w $4342 : STX.w $4345  ; Shadow/Misc ($0C/$0D)
  LDA.b #$1C   : STA.w $420B                ; channels 2, 3, 4

  LDY.w #$4190 : STY.w $2116
  LDY.w $0ACA  : STY.w $4322 : STX.w $4325
  LDY.w $0AE2  : STY.w $4332
  LDY.w #$0020 : STY.w $4335
  LDY.w $0ADA  : STY.w $4342 : STX.w $4345
  STA.w $420B

  JML $008ADB                               ; invariants: M=8, X=16, DBR=$00, X=$0040, DMA banks=$7E
}

Goron_HitBossPoint_Near:
{
  LDA.w SprState, Y : CMP.b #$09 : BNE .miss
  LDA.w SprPause, Y : ORA.w SprDeath, Y : BNE .miss
  LDA.w SprFloor, Y : CMP.b $EE : BNE .miss

  LDA.w SprX, Y : STA.b $04 : LDA.w SprXH, Y : STA.b $05
  REP #$20
  LDA.b $04 : CLC : ADC.w #$0008 : SEC : SBC.b $00
  BPL + : EOR.w #$FFFF : INC A : +
  CMP.w #24 : BCS .miss_sep
  SEP #$20

  LDA.w SprY, Y : STA.b $04 : LDA.w SprYH, Y : STA.b $05
  REP #$20
  LDA.b $04 : CLC : ADC.w #$0008 : SEC : SBC.b $02
  BPL + : EOR.w #$FFFF : INC A : +
  CMP.w #24 : BCS .miss_sep
  SEP #$20
  SEC : RTS
.miss_sep
  SEP #$20
.miss
  CLC : RTS
}

Goron_HitMineswitch_Near:
{
  ; Exclude stationary Bombchu targets ($D7, $D9, and $97 (9,20) north-shutter target).
  LDA.b $1B : BEQ .eligible
  LDA.b $A1 : BNE .eligible
  LDA.b $A0
  CMP.b #$D7 : BEQ .skip
  CMP.b #$D9 : BEQ .skip
  CMP.b #$97 : BNE .eligible
    LDA.w !GORON_SPR_SUBTYPE, Y : ORA.w SprFloor, Y : BNE .eligible
    LDA.w SprXH, Y : CMP.b #$0E : BNE .eligible
    LDA.w SprX, Y  : CMP.b #$90 : BNE .eligible
    LDA.w SprYH, Y : CMP.b #$13 : BNE .eligible
    LDA.w SprY, Y  : CMP.b #$40 : BNE .eligible
.skip
    RTS

.eligible
  LDA.w SprTimerA, Y : BNE .done
  LDA.w SprAction, Y
  BEQ .off_to_on
  CMP.b #$01 : BEQ .on_to_off
  CMP.b #$02 : BEQ .speed_to_on
  CMP.b #$03 : BEQ .speed_to_off
.done
  RTS

.off_to_on
  LDA.w !GORON_SPR_SUBTYPE, Y : TAX
  LDA.b #$01 : STA.w !GORON_SWITCH_RAM, X
  STA.w SprAction, Y : STA.w !GORON_SPR_FRAME, Y
  BRA .finish_sfx

.on_to_off
  LDA.w !GORON_SPR_SUBTYPE, Y : TAX
  LDA.b #$00 : STA.w !GORON_SWITCH_RAM, X
  STA.w SprAction, Y : STA.w !GORON_SPR_FRAME, Y
  BRA .finish_sfx

.speed_to_on
  LDA.b #$01 : STA.b $36
  LDA.b #$03 : STA.w SprAction, Y
  BRA .finish_sfx

.speed_to_off
  STZ.b $36
  LDA.b #$02 : STA.w SprAction, Y

.finish_sfx
  LDA.b #$10 : STA.w SprTimerA, Y
  LDA.b #$25 : STA.w $012F
  RTS
}

; ------------------------------------------------------------------------------
; D6HotFloor_OnRoomLoad
; Called at the end of CustomRoomCollision so Goron Mines embers ($DE) stamp
; strictly onto walkable ($00) tiles in verified zones ($99/$DA/$C8),
; preserving all tracks ($B0..$D3), walls, doors, statues, and chests.
; ABI-transparent: preserves A/X/Y/D/DBR/P across M=8 or M=16 callers.
; ------------------------------------------------------------------------------
D6HotFloor_OnRoomLoad:
{
  PHP
  PHB : PHK : PLB
  REP #$30
  PHA : PHX : PHY : PHD
  PEA $0000 : PLD
  LDA.b $00 : PHA : LDA.b $02 : PHA : LDA.b $04 : PHA
  SEP #$20

  LDA.b $1B : BNE + : .early_exit: BRL .exit : + ; Indoors only
  LDA.l $7E0FFF : BNE .early_exit    ; Light World Dungeons only (exclude DW/Eon $40+)
  LDA.b $A1 : BNE .early_exit        ; Rooms $0000..$00FF

  LDA.b $A0
  LDX.w #$0000
.find_room
  LDA.w D6HotFloor_RoomIds, X
  CMP.b #$FF : BEQ .early_exit
  CMP.b $A0  : BEQ .found
  INX
  BRA .find_room

.found
  REP #$20
  TXA : ASL A : TAX
  LDA.w D6HotFloor_RoomRectPtrs, X
  TAY
  SEP #$20

.rect_loop
  LDA.w $0000, Y : CMP.b #$FF : BEQ .early_exit
  REP #$20
  AND.w #$003F : STA.b $00
  LDA.w $0001, Y : AND.w #$003F : ASL #6 : CLC : ADC.b $00 : STA.b $00
  SEP #$20
  LDA.w $0002, Y : STA.b $02
  LDA.w $0003, Y : STA.b $03

.row_loop
  LDX.b $00
  LDA.b $02 : STA.b $04
.col_loop
  LDA.l $7F2000, X : BNE .skip_col
    LDA.b #$DE : STA.l $7F2000, X
.skip_col
  INX
  DEC.b $04 : BNE .col_loop

  REP #$20
  LDA.b $00 : CLC : ADC.w #$0040 : STA.b $00
  SEP #$20
  DEC.b $03 : BNE .row_loop

  INY : INY : INY : INY
  BRA .rect_loop

.exit
  REP #$30
  PLA : STA.b $04 : PLA : STA.b $02 : PLA : STA.b $00
  PLD : PLY : PLX : PLA
  PLB
  PLP
  RTL
}

D6HotFloor_RoomIds:
  ; The Wave 10 quarry vault ($B9) has a small-key chest on this approach.
  db $99, $DA, $C8, $FF
D6HotFloor_RoomRectPtrs:
  dw D6HotFloor_Rects_99
  dw D6HotFloor_Rects_DA
  dw D6HotFloor_Rects_C8

D6HotFloor_Rects_99:
  db 42, 46, 12,  8
  db $FF
D6HotFloor_Rects_DA:
  db 10, 45, 12,  2
  db 10, 51, 12,  2
  db 10, 47,  2,  4
  db 20, 47,  2,  4
  db $FF
D6HotFloor_Rects_C8:
  db 38, 39, 18,  2
  db 38, 56,  6,  2
  db 50, 56,  6,  2
  db $FF

Goron_Bank7BEnd:
print "Bank7B Goron Mask End:            ", pc, " (", dec($7C0000-pc()), " B free in Bank $7B, used ", dec(Goron_Bank7BEnd-Goron_Bank7BStart), " B)"
assert pc() <= $7C0000, "Masks/goron_mask.asm exceeded Bank $7B ($7BF020..$7BFFFF)"
pullpc

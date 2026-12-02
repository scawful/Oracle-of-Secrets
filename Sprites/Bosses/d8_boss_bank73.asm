; =========================================================
; Twin Cloud Mantas helpers in the bank $76 wardrobe tail ($76F060..$76FFFF,
; Oracle_main.asm; the D8 slots in bank $2E are full). JSL from
; Sprites/Bosses/d8_boss_draw.asm through the |$800000 mirror.
; =========================================================

; Orbs a Manta fires at the rider on its own back fly in its frame: each frame
; they move with it by its carry delta (the director has moved it, the ride
; physics has not yet stored its previous position), as Link standing on it
; does. An orb dropped on a rider (Manta_OrbSpawnPoint_Long) then falls onto
; where he stands, not onto where he stood: he sidesteps it, or faces up with
; the Mirror Shield. Called first thing in Manta_UpdateOrbs. M=8 X=8, any DBR;
; A, X, Y and P kept.
Manta_CarryRiderOrbs_Long:
{
  PHP : PHA : PHX : PHY
  SEP #$30
  JSR Manta_GustOrbs
  LDA.l Manta_RideState : DEC A : CMP.b #$02 : BCS .out ; A = carrier 0 Mother / 1 Gale
  STA.b $0E
  ASL A : TAX                          ; X = carrier word offset (Manta_X/Y)
  REP #$20
  LDA.l Manta_X, X : STA.b $0A
  LDA.l Manta_Y, X : STA.b $0C
  TXA : ASL A : TAX                    ; X = carrier offset in the prev X/Y pairs
  LDA.b $0A : SEC : SBC.l Manta_MotherPrevX, X : STA.b $0A ; dx this frame
  LDA.b $0C : SEC : SBC.l Manta_MotherPrevY, X : STA.b $0C ; dy this frame
  SEP #$20
  LDY.b #$02
  .orb
    TYX
    LDA.l Manta_OrbState, X : CMP.b #$01 : BNE .next
    LDA.l Manta_OrbOwner, X : AND.b #$01 : CMP.b $0E : BNE .next
    TYA : ASL A : TAX
    REP #$20
    LDA.l Manta_OrbX, X : CLC : ADC.b $0A : STA.l Manta_OrbX, X
    LDA.l Manta_OrbY, X : CLC : ADC.b $0C : STA.l Manta_OrbY, X
    SEP #$20
    .next
    DEY : BPL .orb
  .out
  SEP #$30
  PLY : PLX : PLA : PLP
  RTL
}

; Replaces the per-frame "RideState = 0" before the ride checks. Remembers the
; carrier Link stood on (Manta_AirFrom) so a Cape jump keeps its motion; the
; pad (3) clears it, open sky (0) leaves it. M=8; A = 0 on exit, X/Y kept.
Manta_RideReset_Long:
{
  LDA.l Manta_RideState : BEQ .free
  CMP.b #$03 : BCC + : LDA.b #$00 : +
  STA.l Manta_AirFrom
  .free
  LDA.b #$00 : STA.l Manta_RideState
  RTL
}

; Link in the air (Cape jump/glide, pad updraft): he moves with the Manta he
; jumped from (her carry delta this frame, as when he stands on her), unless she
; is down or the Mother is parked off screen; the D-pad steers him off her.
; Then the floor patch follows him (Manta_WriteGroundBlock). M=8 X=8 on entry
; and exit; scratch $0A/$0C.
Manta_AirCarry_Long:
{
  PHP : SEP #$30 : PHX
  JSL Manta_PadAirBoost_Long           ; Cape over the cloud pad: its updraft
  LDA.l Manta_AirFrom : DEC A : CMP.b #$02 : BCS .floor
  TAX
  LDA.l Manta_HP, X : BEQ .floor
  CPX.b #$00 : BNE +
    LDA.l Manta_MPat : CMP.b #$04 : BEQ .floor
  +
  TXA : ASL A : TAX
  REP #$20
  LDA.l Manta_X, X : STA.b $0A
  LDA.l Manta_Y, X : STA.b $0C
  TXA : ASL A : TAX
  LDA.b $0A : SEC : SBC.l Manta_MotherPrevX, X : CLC : ADC.b $22 : STA.b $22
  LDA.b $0C : SEC : SBC.l Manta_MotherPrevY, X : CLC : ADC.b $20 : STA.b $20
  .floor
  SEP #$30
  PLX : PLP
  JML Manta_WriteGroundBlock
}

; Mini contact with Link's body center ($22+8, $20+12): |dx|,|dy| < 12. A mini
; in the first 24 of its 90 circling frames has just been sent from under Link's
; carrier and is not clear of her yet: launch grace, no contact; nor while the
; Mirror light is live (Link holds the shield). Called from
; Manta_MiniCheckHits with M=16, DBR=$7E, Y = mini index, $00/$02 = mini X/Y.
; Carry set = contact. Exit M=8 or 16 (the caller sets it); X/Y kept.
Manta_MiniContact_Long:
{
  LDA.b $22 : CLC : ADC.w #$0008 : SEC : SBC.b $00 : JSR Manta_B76Abs16
  CMP.w #12 : BCS .no
  LDA.b $20 : CLC : ADC.w #$000C : SEC : SBC.b $02 : JSR Manta_B76Abs16
  CMP.w #12 : BCS .no
  SEP #$20
  JSL Manta_MiniHoldOff_Long|$800000 : BCS .no    ; harmless during spotlights, staggers, or Cloud Pad
  LDA.w Manta_MiniState, Y : CMP.b #$01 : BNE .yes ; !MiniSt_Circle
  LDA.w Manta_MiniTimer, Y : CMP.b #96 : BCS .no   ; timer counts 120 -> 0 (24f launch grace)
  .yes
  SEC
  RTL
  .no
  CLC
  RTL
}

; Gust Jar inhaling ($0273 == 1): a falling orb in front of the jar (the same
; 104x44 cone as the puffs and minis, from Link's centre $22+8/$20+12) is pulled
; 3 px/f toward the nozzle and swallowed within 24 px, before the orb moves and
; checks its hit this frame. Called from Manta_CarryRiderOrbs_Long, M=8 X=8,
; any DBR; A/X/Y and $00-$07 changed.
Manta_GustOrbs:
{
  LDA.l $7E0273 : CMP.b #$01 : BEQ + : RTS : +
  LDY.b #$02
  .orb
    TYX
    LDA.l Manta_OrbState, X : CMP.b #$01 : BEQ + : BRL .next : +
    TYA : ASL A : TAX
    REP #$20
    LDA.l Manta_OrbX, X : SEC : SBC.b $22 : SEC : SBC.w #$0008 : STA.b $00
    LDA.l Manta_OrbY, X : SEC : SBC.b $20 : SEC : SBC.w #$000C : STA.b $02
    ; $04 = distance ahead of the jar, $06 = distance to the side
    LDA.l $7E0277 : AND.w #$0006 : CMP.w #$0004 : BCS .horiz
      PHA : LDA.b $00 : STA.b $06 : LDA.b $02 : STA.b $04 : PLA
      BEQ .neg                          ; 0 = up: ahead is -dy
      BRA .cone
    .horiz
      PHA : LDA.b $02 : STA.b $06 : LDA.b $00 : STA.b $04 : PLA
      CMP.w #$0004 : BNE .cone          ; 6 = right: ahead is +dx
    .neg
      LDA.b $04 : EOR.w #$FFFF : INC A : STA.b $04
    .cone
    LDA.b $04 : CLC : ADC.w #$0008 : BMI .out16 : CMP.w #113 : BCS .out16
    LDA.b $06 : JSR Manta_B76Abs16 : CMP.w #45 : BCS .out16
    LDA.b $00 : JSR Manta_B76Abs16 : CMP.w #24 : BCS .pull
    LDA.b $02 : JSR Manta_B76Abs16 : CMP.w #24 : BCS .pull
      SEP #$20
      TYX
      LDA.b #$00 : STA.l Manta_OrbState, X
      LDA.b #$05 : STA.l $7E012E          ; the pop of a burst puff
      BRA .next
    .out16
    BRL .next16
    .pull
    LDA.b $00 : JSR .toward : CLC : ADC.l Manta_OrbX, X : STA.l Manta_OrbX, X
    LDA.b $02 : JSR .toward : CLC : ADC.l Manta_OrbY, X : STA.l Manta_OrbY, X
    .next16
    SEP #$20
    .next
    DEY : BMI .done : BRL .orb
  .done
  RTS

  ; M=16. A = orb minus Link; out A = step toward Link, at most 3 px.
  .toward
  BMI .tneg
    CMP.w #3 : BCC + : LDA.w #3 : +
    EOR.w #$FFFF : INC A
    RTS
  .tneg
    JSR Manta_B76Abs16
    CMP.w #3 : BCC + : LDA.w #3 : +
    RTS
}
; M=16 in/out: A = |A|.
Manta_B76Abs16:
  BPL + : EOR.w #$FFFF : INC A : +
  RTS

; Link over open sky (from Manta_UpdateRidePhysics; M=8, X = boss slot, DBR as
; the boss code). Before combat (arrival) he is set down on the Mother's back.
; In combat the patch under him stays pit (Manta_RestoreGroundBlock already
; restored $7F2000/$7F3000 to $2020) so open sky is always a native pit fall —
; never grant invisible midair floor over empty sky while a dead carrier's
; partner is off-screen or clamped away. Clear stale Manta_AirFrom when its
; carrier is dead. X kept.
Manta_OpenSky_Long:
{
  LDA.w SprAction, X : CMP.b #!MACT_Combat : BEQ .combat
    REP #$20
    LDA.l Manta_X+0 : SEC : SBC.w #$0008 : STA.b $22
    LDA.l Manta_Y+0 : SEC : SBC.w #$0010 : STA.b $20
    SEP #$20
    JML Manta_WriteGroundBlock
  .combat
  ; Killing Gale while riding her (AirFrom==2, HP+1==0, Flash+1!=0 from killing blow):
  ; bounce Link cleanly onto the Cloud Pad once instead of punishing the kill with a pit fall.
  ; Stale dead-carrier state (Flash+1==0) still clears AirFrom and falls natively (0 midair floor).
  LDA.l Manta_AirFrom : CMP.b #$02 : BNE .chk_stale
  LDA.l Manta_HP+1 : BNE .out
  LDA.l Manta_Flash+1 : BEQ .clear_air
    LDA.b #$00 : STA.l Manta_AirFrom
    REP #$20
    LDA.l Manta_CloudPadX : SEC : SBC.w #$0008 : STA.b $22
    LDA.l Manta_CloudPadY : SEC : SBC.w #$0016 : STA.b $20
    SEP #$20
    LDA.b #$10 : STA.b $24             ; crisp hop onto Cloud Pad
    LDA.b #$03 : STA.l Manta_RideState
    JML Manta_WriteGroundBlock
  .chk_stale
  DEC A : CMP.b #$02 : BCS .out
  PHX
  TAX
  LDA.l Manta_HP, X : BNE .keep
    LDA.b #$00 : STA.l Manta_AirFrom
  .keep
  PLX
  .out
  RTL
  .clear_air
  LDA.b #$00 : STA.l Manta_AirFrom
  RTL
}

; =========================================================
; Ground shape (scawful 2026-11-30: "improved collision ... not allowing the
; player to stand in mid air"). A carrier is ground only under its drawn body:
; one half-width per 8 px row, measured from the art (d8_solar_mother_bg2.4bpp,
; the Gale's hover pose in d8_gyorg_obj.4bpp) with a few px of edge inset. The
; old boxes counted the sky beside the Mother's head and tail and above the
; Gale's horns as ground, and missed the tips of the Mother's wings.
; ---------------------------------------------------------
; The same shape is the hurtbox (scawful 2026-11-30: "more consistent
; hitboxes"): sword tip and reflected orb test it via Manta_PointHitsBody_Long,
; so where Link can stand is where she can be struck, in every pose.
; ---------------------------------------------------------
; Entry M=16, X=8 (Manta_UpdateRidePhysics), Y = 0 Mother / 1 Gale, $00/$02 =
; Link's centre ($22+8, $20+12). Tested point: his feet ($20+18) against last
; frame's body (the carrier he stood on). Out: carry set = on her back.
; A changed; X, Y, $00/$02 kept; scratch $04/$06/$0A/$0C/$0E.
Manta_OnBody_Long:
{
  CPY.b #$01 : BNE +
    LDA.l Manta_GaleFlip : AND.w #$00FF : BEQ +
    CLC                                 ; the Gale rolled / belly-up: no footing
    RTL
  +
  PHX
  TYA : ASL #2 : TAX                    ; X = carrier offset in the prev X/Y pairs
  LDA.b $00 : SEC : SBC.l Manta_MotherPrevX, X : STA.b $0C
  LDA.b $02 : CLC : ADC.w #$0006 : SEC : SBC.l Manta_MotherPrevY, X : STA.b $0E
  PLX
  LDA.w #$0003 : STA.b $0A              ; +3 px wingtip/shoulder footing forgiveness (strictly on body)
  JSR Manta_ShapeHit
  RTL
}

; Entry M=16, X=8, Y = manta 0/1, $00/$02 = point (absolute), A = slack px
; added to each side (blade/orb reach). Tests the current body. Out: carry set
; = hit. A changed; X, Y, $00/$02/$08 kept; scratch $04/$06/$0A/$0C/$0E.
Manta_PointHitsBody_Long:
{
  STA.b $0A
  PHX
  TYA : ASL A : TAX
  LDA.b $00 : SEC : SBC.l Manta_X, X : STA.b $0C
  LDA.b $02 : SEC : SBC.l Manta_Y, X : STA.b $0E
  PLX
  JSR Manta_ShapeHit
  RTL
}

; Entry M=16, X=8, Y = manta, $0C/$0E = point minus body centre (signed),
; $0A = slack. Out: carry set = inside. X, Y kept; scratch $04/$06.
Manta_ShapeHit:
{
  PHX
  LDA.b $0E
  CPY.b #$00 : BNE .gale
    CLC : ADC.w #48 : CMP.w #96 : BCC + : PLX : CLC : RTS : +
    LSR #3 : TAX
    LDA.l Manta_BodyHalfW, X : AND.w #$00FF : STA.b $04 : STA.b $06
    BRA .test
  .gale
    CLC : ADC.w #24 : CMP.w #48 : BCS .no
    LSR #3 : STA.b $04                  ; row 0..5
    ; scawful 2026-11-30: "when the blue manta turns to its side and dips link
    ; should get less collision space". The shape follows the drawn pose
    ; (Manta_PickPoseTile): Charge 1 / Dive 6 = Bank (on her side, narrow and
    ; lopsided), Staggered 2 = Under (belly up), else Hover/Spread. Bank
    ; only for a real attack: Charge 1 and Dive 6 (not Recover).
    LDA.l Manta_GaleFlip : AND.w #$0080 : BEQ +
      LDA.w #5 : SEC : SBC.b $04 : STA.b $04 ; belly-up (V-flipped Under): rows mirrored
      LDA.w #24 : BRA .gale_pose
    +
    LDA.l Manta_State+1 : AND.w #$00FF
    CMP.w #!MState_Staggered : BNE +
      LDA.w #24 : BRA .gale_pose
    + CMP.w #!MState_Charge : BEQ .gale_bank
    CMP.w #!MState_Dive : BEQ .gale_bank
      LDA.w #0 : BRA .gale_pose
    .gale_bank
      LDA.w #12
    .gale_pose
    CLC : ADC.b $04 : TAX               ; X = pose base + row (left extents)
    LDA.l Manta_GaleBodyW+6, X : AND.w #$00FF : STA.b $06   ; right extent
    LDA.l Manta_GaleBodyW, X : AND.w #$00FF : STA.b $04     ; left extent
  .test
  LDA.b $04 : CLC : ADC.b $0A : STA.b $04
  LDA.b $06 : CLC : ADC.b $0A : STA.b $06
  LDA.b $0C : BPL .right
    EOR.w #$FFFF : INC A : CMP.b $04 : BCS .no
    PLX : SEC : RTS
  .right
    CMP.b $06 : BCS .no
    PLX : SEC : RTS
  .no
  PLX : CLC : RTS
}

; Half-widths per 8 px row from the body's top: Mother rows -48..+47 (12).
; 0 = no ground in that row (head, tail tip).
Manta_BodyHalfW:
  db  0,  0, 24, 28, 36, 50, 70, 62, 56, 36, 16,  0 ; Mother (BG2, 160x96)

; Gale (OAM, 64x48): per pose, 6 left extents then 6 right extents, one per 8 px
; row -24..+23, measured from each pose's solid pixels in d8_gyorg_obj.4bpp.
; Hover/Under widened +2 px for easier boarding; Bank stays narrow when tilted.
Manta_GaleBodyW:
  db  0, 12, 17, 20, 24, 15 : db  0, 12, 17, 20, 24, 15 ; +0  Hover/Spread
  db  0,  5,  9, 10,  9,  4 : db  0,  2,  4,  6,  8,  9 ; +12 Bank (tilted, narrow)
  db  0, 12, 16, 20, 24, 20 : db  0, 12, 16, 20, 24, 20 ; +24 Under (belly up)

; =========================================================
; Entry cinematic (scawful 2026-11-30: "have link fall and then show cinematic
; of the manta flying before link falls onto it"). Link is held above the
; screen while the Mother rises out of the clouds below and the Gale sweeps in
; from the right; then he falls onto the Mother's back with the native pit
; landing (Module07_07 $B0 = $10, gated by D8Intro_LandGate).
;   hole drop ($A6 hole -> $96): the fall's own fade-in, then the fly-in.
;   door / warp: the screen goes dark during the door scroll, the whole sky
;     tilemap is uploaded in 8 frames (a door scroll uploads only the quadrant it
;     shows; the drifting sky then wrapped into the old room's tiles), then the
;     same fall module runs so both routes land the same way.
; Steps (Manta_IntroStep): 1 wait, 2 upload, 3 fly-in, 4 drop, 5 done.
; Called from Sprite_D8Boss_Long while SprAction = 0; M=8 X=8, X = boss slot
; (kept), DBR = the boss bank.
; ---------------------------------------------------------
!Intro_Wait   = $01
!Intro_Upload = $02
!Intro_Fly    = $03
!Intro_Drop   = $04
!Intro_Done   = $05
!Intro_FlyLen = 112                    ; fly-in frames before the drop

Manta_IntroCine_Long:
{
  PHX
  LDA.l Manta_IntroStep : DEC A : CMP.b #$04 : BCS .out
  ASL A : TAX
  JMP (.steps, X)
  .out
  PLX : RTL
  .steps : dw .wait, .upload, .fly, .drop

  .wait
  LDA.b #$00 : STA.l $7E04A0             ; suppress B1 floor banner over open-sky intro
  JSR Manta_IntroPark
  LDA.b $10 : CMP.b #$07 : BNE .out
  LDA.b $11 : CMP.b #$07 : BNE .not_fall
    LDA.b $B0 : CMP.b #$10 : BNE .fall_hide_bg2 ; hole: fade-in done, landing held
    BRL .start_fly
  .fall_hide_bg2
    ; Hide BG2 (TM bit 1) across Module07_07 fade-in ($B0 < $10) so Palette_FadeIn
    ; lag frames where $02:87FC writes $0122=$1200 before Sprite_Main can never
    ; expose Solar Mother's top-left BG2 curl in the bottom-right corner.
    LDA.b $1C : AND.b #$FD : STA.b $1C
    BRA .out
  .not_fall
  CMP.b #$02 : BNE .not_door
    ; Door scroll ($A6->$96): fade $A6 cleanly to black before $B0=$08 scroll starts
    ; (2/f reaches $13=0 in 8 frames; prevents $A6 VRAM/scroll/OAM glitches).
    LDA.b $13 : BEQ .out
    SEC : SBC.b #$02 : BPL + : LDA.b #$00 : +
    STA.b $13 : BRA .out
  .not_door
  CMP.b #$00 : BNE .out                  ; warp fade etc.: wait for control
    STZ.b $13
    LDA.b #!Intro_Upload : STA.l Manta_IntroStep
    LDA.b #$00 : STA.l Manta_IntroT
    BRA .out

  .upload
  STZ.b $13
  LDA.b #$0C : STA.b $4B                 ; Link hidden until the drop
  ; Vanilla quadrant builders (Module07_07 states 06-0D, same order): even =
  ; BG1 at $045C, odd = BG2 then $045C += 4; quadrants TL, TR, BL, BR with
  ; $0418 = 0. Each queues 2 KB for the NMI tilemap DMA ($17 = 1).
  LDA.l Manta_IntroT : BNE +
    STZ.w $0418 : STZ.w $0419 : STZ.w $045C : STZ.w $045D
    LDA.b #$00
  +
  CMP.b #$08 : BCS .to_fall
  PHB : PEA $0000 : PLB : PLB          ; their tables are read with DBR = $00
  LSR A : BCS +
    JSL $0091D3                        ; TilemapPrep_NotWaterOnTag (BG1, $7E4000)
    BRA ++
  +
    JSL $00913F                        ; Underworld_PrepareNextRoomQuadrantUpload (BG2)
  ++
  PLB
  LDA.l Manta_IntroT : INC A : STA.l Manta_IntroT
  BRL .out
  .to_fall
  ; Door/warp entry ($A6->$96): Module07_02's LoadNewSpriteGFXSet + $0412 upload
  ; and any outgoing $A6 Puffstool NMI streamer ($5C00-$5DFF) ran/armed after
  ; Sprite_D8Boss_Prep. Screen is black ($13 == 0), so abort stale streamers,
  ; close $0412, and restore the static boss/cloud VRAM cleanly here.
  LDA.b #$00 : STA.l Puffstool_VramState
  LDA.b #$10 : STA.w $0412
  PHX
  JSL D8Boss_LoadGfx|$800000
  JSL AbyssGbc_CopyBgRows_Long|$800000
  PLX
  ; Snap room camera bounds & scroll to the NW arena quadrant (Manta_OriginX/Y).
  ; Entering from $A6 through the boss door lands in $96's South quadrant
  ; ($0600/$0602 = $1300); Manta_LockArenaCamera_Long then keeps $E2/$E8/$0600..
  ; pinned outside Sprite_Main's stack save/restore ($02:87F2-$02:884E).
  REP #$20
  JSR Manta_SnapArenaCamera
  ; Same state the hole drop arrives in (Module11_02 / pit fall values).
  ; $0200 = 0: Module07_07 reloads the tile attributes in its stages (0-5)
  ; and its last step waits for 5; another value would index past them.
  STZ.w $0200
  LDA.b #$04 : STA.b $5A
  LDA.b #$03 : STA.b $5B
  LDA.b #$10 : STA.b $57
  LDA.b #$10 : STA.b $B0
  LDA.b #$07 : STA.b $11

  .start_fly
  LDA.b $1C : ORA.b #$02 : STA.b $1C     ; re-enable BG2 for Solar Mother's rise
  LDA.b #!Intro_Fly : STA.l Manta_IntroStep
  LDA.b #$00 : STA.l Manta_IntroT
  LDA.b #$2D : STA.w $012E               ; low wind rumble (SFX2.2D)
  BRL .out

  .fly
  LDA.b #$00 : STA.l $7E04A0             ; keep B1 banner cleared across sky fly-in
  LDA.b $13 : CMP.b #$0F : BCS + : INC.b $13 : +   ; door route fades in here
  LDA.l Manta_IntroT : INC A : STA.l Manta_IntroT
  CMP.b #64 : BNE +
    LDA.b #$0C : STA.w $012E             ; her cry as she levels out
  +
  JSR Manta_IntroEase
  JSL Manta_SyncOpenSkyFrame_Long|$800000
  LDA.l Manta_IntroT : CMP.b #!Intro_FlyLen : BCC .fly_out
    ; Drop: Link falls from above the screen top onto her back.
    REP #$20
    LDA.l Manta_X+0 : SEC : SBC.w #$0008 : STA.b $22
    LDA.l Manta_Y+0 : SEC : SBC.w #$0010 : STA.b $51
    STA.b $20
    SEP #$20
    ; The landing's tile check must find floor: the room's attributes are all
    ; pit ($01E9 sky). The ride physics redoes the patch once he stands.
    JSL Manta_WriteGroundBlock|$800000
    REP #$20
    LDA.l Manta_OriginY : SEC : SBC.w #$0010 : STA.b $20
    SEP #$20
    LDA.b #!Intro_Drop : STA.l Manta_IntroStep
  .fly_out
  BRL .out

  .drop
  JSL Manta_SyncOpenSkyFrame_Long|$800000
  LDA.b $11 : BNE .drop_out              ; still falling / settling
    LDA.b #!Intro_Done : STA.l Manta_IntroStep
    LDA.b #36 : STA.l Manta_BlowTimer    ; a beat on her back, then the fight
  .drop_out
  BRL .out
}

; Hooked at $02:8852 (Module07_Underworld JSL LinkOAM_Main, M=8, X=8, DBR=$02).
; Runs every Module07 frame IMMEDIATELY AFTER $02:8844-$02:884E pops the saved
; $E6/$E0/$E8/$E2 camera words and BEFORE LinkOAM_Main ($0D:A18E) draws Link.
; In Room $0096 once the intro leaves door scroll (IntroStep >= !Intro_Fly),
; pins $E0/$E2/$E6/$E8 and quadrant bounds ($0600..$060E) to Manta_OriginX/Y
; so LinkOAM_Main, Underworld_HandleCamera, $02:87FB ($0122), and Ancilla_Main
; ($06:8394, including Ancilla29/22/3C/3E) always share exact NW coordinates
; (both on $A6->$96 boss door entry and after Module07_14 pit fall recovery).
Manta_PreLinkOam_Long:
{
  LDA.l Manta_Bg2ScrollActive : BEQ .chain
  LDA.b $1B : BEQ .chain
  LDA.b $A0 : CMP.b #$96 : BNE .chain
  LDA.b $A1 : BNE .chain
  ; D3: pin only while a live Twin Mantas sprite ($C3) is in the room. Prep exits
  ; early once the boss is beaten, so IntroStep can stay 5 on a later $96 visit.
  PHX
  LDX.b #$0F
.find_boss
  LDA.w $0E20, X : CMP.b #Sprite_D8Boss : BNE .next_slot
  LDA.w $0DD0, X : BNE .boss_live
.next_slot
  DEX : BPL .find_boss
  PLX
  BRA .chain
.boss_live
  PLX
  JSL Manta_LockArenaCamera_Long|$800000
.chain
  JML $0DA18E
}

Manta_LockArenaCamera_Long:
{
  PHP
  REP #$20
  LDA.l Manta_IntroStep : AND.w #$00FF
  CMP.w #!Intro_Fly : BCC .done
    JSR Manta_SnapArenaCamera
  .done
  PLP
  RTL
}

; Entry M=16, Exit M=8. Pins camera scroll & quadrant bounds to NW arena origin.
Manta_SnapArenaCamera:
{
  LDA.l Manta_OriginY
  STA.b $E6 : STA.b $E8 : STA.w $0600 : STA.w $0602
  CLC : ADC.w #$0010 : STA.w $0604 : STA.w $0606
  LDA.l Manta_OriginX
  STA.b $E0 : STA.b $E2 : STA.w $0608 : STA.w $060A : STA.w $060C : STA.w $060E
  SEP #$20
  STZ.b $A9 : STZ.b $AA
  RTS
}

; Mother below the screen, Gale off its right edge (start of the fly-in). M=8.
Manta_IntroPark:
{
  REP #$20
  ; (The prev X/Y keep Manta_InitArenaAndTwins' start spot, where the fly-in
  ; ends: the first ride check after the landing then sees no carry delta.)
  LDA.l Manta_OriginX : CLC : ADC.w #$0080 : STA.l Manta_X+0
  LDA.l Manta_OriginY : CLC : ADC.w #$0160 : STA.l Manta_Y+0
  LDA.l Manta_OriginX : CLC : ADC.w #$0150 : STA.l Manta_X+2
  LDA.l Manta_OriginY : CLC : ADC.w #$0010 : STA.l Manta_Y+2
  LDA.w #$0000 : STA.l Manta_Bg2Hofs     ; body off screen ($96 BG2 is blank there)
  LDA.w #$0180 : STA.l Manta_Bg2Vofs
  ; Module07_07 holewarp fade-in doesn't run Manta_FinishNmiScroll, so commit
  ; BG2 NMI scroll shadows directly except during Module07_02 ($0207) door fade.
  LDA.b $10 : CMP.w #$0207 : BEQ .no_shadow
    LDA.w #$0000 : STA.l $7E011E
    LDA.w #$0180 : STA.l $7E0122
  .no_shadow
  SEP #$20
  RTS
}

; One fly-in frame: each Manta closes 1/16 of the way (at least 1 px) to the
; spot the fight starts from (Manta_InitArenaAndTwins). M=8.
Manta_IntroEase:
{
  REP #$20
  LDA.l Manta_OriginY : CLC : ADC.w #$0094 : STA.b $04
  LDX.b #$00 : JSR .axis_y
  LDA.l Manta_OriginX : CLC : ADC.w #$00C8 : STA.b $04
  LDX.b #$02 : JSR .axis_x
  LDA.l Manta_OriginY : CLC : ADC.w #$0060 : STA.b $04
  JSR .axis_y
  SEP #$20
  RTS

  ; M=16. X = 0 Mother / 2 Gale, $04 = target.
  .axis_x
  LDA.l Manta_X, X : JSR .step : STA.l Manta_X, X
  RTS
  .axis_y
  LDA.l Manta_Y, X : JSR .step : STA.l Manta_Y, X
  RTS
  .step
  STA.b $06
  SEC : SBC.b $04 : BEQ .at
  BMI .below
    LSR #4 : INC A : EOR.w #$FFFF : INC A : BRA .add
  .below
    EOR.w #$FFFF : INC A : LSR #4 : INC A
  .add
  CLC : ADC.b $06
  RTS
  .at
  LDA.b $06
  RTS
}

; Module07_07_10 calls the pit landing here ($028EE0). In room $96 with the boss
; up and its cinematic before the drop, Link stays hidden above the screen and
; the landing waits; otherwise the vanilla landing runs. M=8 X=8.
pushpc
assert read4($028EE0) == $07952022, "Module07_07_10 pit landing call moved"
org $028EE0 ; @hook module=Sprites name=D8Intro_LandGate kind=jsl target=D8Intro_LandGate expected_m=8 expected_x=8 expected_exit_m=8 expected_exit_x=8 protected_size=4
  JSL D8Intro_LandGate
pullpc

D8Intro_LandGate:
{
  LDA.b $A0 : CMP.b #$96 : BNE .land
  LDA.b $A1 : BNE .land
  LDA.l Manta_IntroStep : BEQ .land
  CMP.b #!Intro_Drop : BCS .land
  PHX
  LDX.b #$0F
  .find
    LDA.w SprType, X : CMP.b #Sprite_D8Boss : BNE +
    LDA.w SprState, X : BNE .hold
    +
    DEX : BPL .find
  PLX
  .land
  JML $079520                          ; HandleUnderworldLandingFromPit
  .hold
  PLX
  LDA.b #$0C : STA.b $4B
  RTL
}

; RecoverPositionAfterDrowning ($02:9633, 6 bytes): replaces
; JSR Underworld_PlayBlipAndCacheQuadrantVisits : STZ $037B.
; In Room $0096 (Twin Cloud Mantas open-sky boss arena, indoors $1B != 0), an
; in-room sky fall recovers onto a carrier on the same floor: still cache
; visited quadrants ($02:B8CB) and clear $037B, but suppress the 1F floor banner
; ($04A0) and floor-change blip ($012F=$24). All other rooms and legitimate
; dungeon stair / inter-floor fall banners keep exact vanilla behavior.
; Entry/Exit: M=8, X=8, DBR=$02 preserved.
pushpc
assert read3($029633) == $8EC920 && read3($029636) == $037B9C, "RecoverPositionAfterDrowning floor-blip site moved"
org $029633 ; @hook module=Sprites name=D8Boss_PitRecoverFloorBanner kind=jsl target=D8Boss_PitRecoverFloorBanner expected_m=8 expected_x=8 expected_exit_m=8 expected_exit_x=8 protected_size=6
  JSL D8Boss_PitRecoverFloorBanner|$800000
  NOP #2
assert pc() == $029639
pullpc

D8Boss_PitRecoverFloorBanner:
{
  LDA.b $1B : BEQ .vanilla
  LDA.b $A0 : CMP.b #$96 : BNE .vanilla
  LDA.b $A1 : BNE .vanilla
    LDA.b #$00 : STA.l $7E04A0
    BRA .cache_quads
.vanilla
  LDA.b #$01 : STA.l $7E04A0
  LDA.b #$24 : STA.l $7E012F
.cache_quads
  JSL $02B8CB                          ; SetAndSaveVisitedQuadrantFlags (M=8, X=8, DBR=$02)
  LDA.b #$00 : STA.l $7E037B
  RTL
}

; BGR15. Room sky: $7EAF, $7FD3, $7FF7 (!SKY_ROOM_COLOR1-3).
Manta_EclipseSky: dw $2866, $34A9, $450D ; dim violet
Manta_StormSky:  dw $38E6, $4D8B, $5E51 ; navy, slate, grey-blue
Manta_GoldenSky: dw $32DF, $4B7F, $67FF ; amber, gold, cream


; =========================================================
; Room entry palette guard (called from Sprite_D8Boss_Long while SprAction is
; the intro; on a door entry only from the scroll on, $B0 >= 8). Prep writes
; only the target rows ($7EC3xx/$7EC4xx); the room's own palette loads then
; overwrite them during the transition. The sprite loop runs after the
; submodule each frame, so putting the rows back here lands them in the same
; NMI. M=8, any X/DBR.
; Out: carry set = the caller reloads target and live rows (D8Boss_LoadPalettes).
; While the warp (Module07_15) fades in, or the live rows are all black, the
; fade adds the target rows onto the live ones: only the target rows are
; written (live too would double them) and the live rows are left to the fade.
D8Boss_GuardIntroPalettes_Long:
{
  PHP
  REP #$20
  LDA.l D8Boss_SolarPal+4        : CMP.l $7EC4C4 : BNE .wrong
  LDA.l D8Boss_GalePal+4         : CMP.l $7EC464 : BNE .wrong
  LDA.l D8Boss_MiniVioletPal+$18 : CMP.l $7EC418 : BNE .wrong
  LDA.l D8Boss_SolarBg2Pal+4     : CMP.l $7EC3A4 : BNE .wrong
  JSR .is_fade : BCS .ok
  LDA.l D8Boss_SolarPal+4        : CMP.l $7EC6C4 : BNE .reload
  LDA.l D8Boss_GalePal+4         : CMP.l $7EC664 : BNE .reload
  LDA.l D8Boss_MiniVioletPal+$18 : CMP.l $7EC618 : BNE .reload
  LDA.l D8Boss_SolarBg2Pal+4     : CMP.l $7EC5A4 : BNE .reload
  .ok
  PLP : CLC : RTL
  .wrong
  JSR .is_fade : BCS .targets
  LDA.l $7EC6C4 : ORA.l $7EC664 : ORA.l $7EC5A4 : BEQ .targets
  .reload
  PLP : SEC : RTL
  .targets
  PLP
  JML D8Boss_LoadTargetPalettes_Long
  .is_fade
  LDA.b $10 : CMP.w #$1507 : BEQ .fy
  CMP.w #$0707 : BNE .fn
  LDA.b $B0 : AND.w #$00FF : CMP.w #$0010 : BCC .fy
  .fn : CLC : RTS
  .fy : SEC : RTS
}

;---------------------------------------------------------
; Orb spawn point (from Manta_SpawnOrbAtLink, M=16, any X/DBR). An orb leaves
; the Manta's centre+8; with Link standing on that spot (riding her, near her
; centre) it would be on him the frame it appears: no flight to read, no step
; aside, no Mirror turn. Then it starts 40 px above his centre instead and
; falls on him (2-3 px/f): face up with the Mirror or sidestep 15 px.
; In/out: $00/$02 = spawn X/Y.
Manta_OrbSpawnPoint_Long:
{
  LDA.b $22 : CLC : ADC.w #$0008 : SEC : SBC.b $00
  JSR Manta_B76Abs16
  CMP.w #24 : BCS .out
  LDA.b $20 : CLC : ADC.w #$000C : SEC : SBC.b $02
  JSR Manta_B76Abs16
  CMP.w #32 : BCS .out
    LDA.b $22 : CLC : ADC.w #$0008 : STA.b $00
    LDA.b $20 : SEC : SBC.w #28 : STA.b $02 ; centre ($20+12) - 40
  .out
  RTL
}

; Writes only the boss target rows (SP-6, SP-3, SP-0, BG row 5 at $7EC3xx/$7EC4xx);
; the live rows follow through the transition or the guard. Prep calls it: at
; Prep the old room (door) or the fade (warp) still owns the screen. Keeps SP-4
; ($7EC480) vanilla for Link shadow + Gust Jar. Any M/X/DBR, P preserved; out: carry clear.
D8Boss_LoadTargetPalettes_Long:
{
  PHP
  REP #$30
  PHX
  LDX.w #$001E
  .loop
    LDA.l D8Boss_SolarPal, X      : STA.l $7EC4C0, X
    LDA.l D8Boss_GalePal, X       : STA.l $7EC460, X
    LDA.l D8Boss_MiniVioletPal, X : STA.l $7EC400, X
    LDA.l D8Boss_SolarBg2Pal, X   : STA.l $7EC3A0, X
    DEX #2
    CPX.w #$0002 : BCS .loop
  PLX
  PLP : CLC : RTL
}

; A hit while Link rides a Manta or the pad keeps the damage, hop and stun but
; not the slide: the recoil aims away from the boss slot (not the attacker) and
; ~30 px of it throws him off the Gale's 64x48 back into a second, fall hit.
; Any M/X/DBR; A/P preserved.
Manta_KeepLinkOnCarrier_Long:
{
  PHP : PHA
  SEP #$20
  LDA.l Manta_RideState : ORA.l Manta_AirFrom : BEQ +
    STZ.b $27 : STZ.b $28
  +
  PLA : PLP
  RTL
}

; =========================================================
; Phase patterns, telegraphs and weak-point cues (scawful 2026-11-30: "help
; improve the gameplay further ... telegraphing of attacks, light beams and
; mirror shield reflection, different attack patterns").
;   calm, Mother here:  her orbs and Mirror Eclipse (tracking and sweeping
;                       beams in turn); the Gale's only attack is the dive pass.
;   calm, Mother away:  the Gale alternates orb shots and dive passes.
;   storm, Gale left:   figure-8 orbit, 2-orb volleys and chained dive passes
;                       (there and back), in turn.
;   storm, Mother left: sweeping beam, strike lines (3 in turn), vortex, minis.
; One demand at a time: no dive while a beam, strike or vortex is live, and
; none of those (nor the Mother's orbs) while the Gale dives.
; Every damaging attack tells >= 30 f and shows where it lands.
; ---------------------------------------------------------

!Dive_Tell      = 48                   ; calm: run to the edge, bank, coiled windup hold
!Dive_TellStorm = 42                   ; storm: >= 18f coiled anticipation at edge
!Dive_TellChain = 38                   ; storm pass back
!Dive_RowLo     = $0030                ; dive row limits (local Y)
!Dive_RowHi     = $00B8

; Fight start (Manta_FxCombat_Long, first combat frame). M=8 X=8; X kept.
Manta_PatternsReset_Long:
{
  PHX
  LDX.b #TwinMantas_WramEnd-Manta_DiveT-1
  LDA.b #$00
  .clr
    STA.l Manta_DiveT, X
    DEX : BPL .clr
  LDA.b #$01 : STA.l Manta_EclMode     ; the first eclipse toggles to 0 = tracking
  PLX
  RTL
}

; Entry M=8 X=8, A = X = manta (0 Mother, 1 Gale), from the orbit state when
; its timer is out. Exit: carry set = charge an orb now. Carry clear: either a
; dive pass started (Gale) or wait (Manta_Timer,X = 30). X kept.
Manta_MayCharge_Long:
{
  JSL Manta_CoolFrozen_Long|$800000 : BCS .no
  CPX.b #$01 : BEQ .gale
  LDA.l Manta_Phase2 : BNE .yes
  LDA.l Manta_MPat : CMP.b #!MPat_Tell : BCC .yes
  BRA .no
  .gale
  LDA.l Manta_GaleFlip : BNE .no       ; belly-up calling the light
  LDA.l Manta_Phase2 : BNE .g_pick
  LDA.l Manta_MPat : CMP.b #!MPat_Exit : BCS .g_pick
    ; Mother here: the Gale only dives (no Gale orbs while she is here).
    JSR Manta_TryDive : BCS .started
    BRA .no
  .g_pick
  ; Free to attack: orb and dive pass in turn (an orb when no pass is possible).
  LDA.l Manta_GaleNext : BEQ .yes
  JSR Manta_TryDive : BCS .started
  .yes
  SEC
  RTL
  .started
  CLC
  RTL
  .no
  LDA.b #50 : STA.l Manta_Timer, X
  CLC
  RTL
}

; Starts a dive pass on Link's row (X = 1). Not while he rides the Gale (she
; fires orbs then) or another spotlight/breather/stagger is live. Carry set = started. M=8.
Manta_TryDive:
{
  LDA.l Manta_RideState : CMP.b #$02 : BEQ .no
  JSL Manta_CanArmSpotlight_Long|$800000 : BCC .no
  JSL BossKit_CanSpend|$800000 : BCC .no
  LDA.l Manta_State+0 : CMP.b #!MState_Charge : BEQ .no
  LDA.l Manta_MPat : CMP.b #!MPat_Tell : BEQ .no
  JSR Manta_DiveRow
  ; From the far side of the arena, so the pass comes at him.
  REP #$20
  LDA.b $22 : CLC : ADC.w #$0008 : SEC : SBC.l Manta_OriginX : CMP.w #$0080
  SEP #$20
  LDA.b #$FF : BCC + : LDA.b #$01 : +
  STA.l Manta_DiveDir
  LDA.l Manta_Phase2 : STA.l Manta_DiveLeft ; storm: one pass back after this
  LDA.l Manta_Phase2 : BEQ + : LDA.b #!Dive_TellStorm : BRA ++ : + : LDA.b #!Dive_Tell : ++
  STA.l Manta_DiveT
  LDA.b #!MState_Dive : STA.l Manta_State+1
  LDA.b #$1E : STA.w $012F             ; SFX3.1E wing flapping
  SEC
  RTS
  .no
  CLC
  RTS
}

; Manta_DiveY = Link's centre row, kept inside the arena. M=8 in/out.
Manta_DiveRow:
{
  REP #$20
  LDA.b $20 : CLC : ADC.w #$000C : SEC : SBC.l Manta_OriginY
  CMP.w #!Dive_RowLo : BCS + : LDA.w #!Dive_RowLo : +
  CMP.w #!Dive_RowHi : BCC + : LDA.w #!Dive_RowHi : +
  CLC : ADC.l Manta_OriginY : STA.l Manta_DiveY
  SEP #$20
  RTS
}

; The Gale's dive state (Manta_TickOne, X = 1, M=8). Tell (Manta_DiveT > 0):
; she runs to the start edge on the dive row, banked, while three markers
; blink along the row (Manta_DrawHazardCues_Long). Dash (Manta_DiveT = 0):
; 5 px/f (storm 6) across to the far edge; her banked body hits Link once
; (1 heart) unless he rides her, is in the air (Roc's Cape) or left the row.
; A Cape jump that comes down on her back as she passes boards her.
Manta_DiveTick_Long:
{
  PHX : PHY
  LDA.l Manta_DiveT : BEQ .dash
    DEC A : STA.l Manta_DiveT
    LDA.l Manta_DiveDir : BMI .from_right
      REP #$20 : LDA.w #$0024 : BRA .edge ; 36: +5 Calm step -> 41 >= 40 (no frame-1 abort)
    .from_right
      REP #$20 : LDA.w #$00DC             ; 220: -5 Calm step -> 215 < 216 (strictly in [34..222])
    .edge
    CLC : ADC.l Manta_OriginX : STA.l Manta_X+2
    LDA.l Manta_DiveY : STA.l Manta_Y+2
    SEP #$20
    LDA.l Manta_DiveT : BEQ + : BRL .out : +
      LDA.b #$06 : STA.w $012F         ; SFX3.06 swoosh: the dash
    BRL .out
  .dash
  LDA.l Manta_Phase2 : CLC : ADC.b #$05 : STA.b $00 : STZ.b $01
  LDA.l Manta_DiveDir : BPL +
    REP #$20 : LDA.b $00 : EOR.w #$FFFF : INC A : STA.b $00 : SEP #$20
  +
  REP #$20
  LDA.l Manta_X+2 : CLC : ADC.b $00 : STA.l Manta_X+2
  LDA.l Manta_DiveY : STA.l Manta_Y+2
  LDA.l Manta_X+2 : SEC : SBC.l Manta_OriginX
  CMP.w #$0028 : BCC .far_edge         ; 40..216: even +-6 storm dash stops inside [34..221]
  CMP.w #$00D8 : BCS .far_edge
  SEP #$20
  JSR Manta_DiveHitsLink
  BRA .out
  .far_edge
  SEP #$20
  LDA.l Manta_DiveLeft : AND.b #$7F : BEQ .done
    DEC A : STA.l Manta_DiveLeft       ; also clears the hit bit
    LDA.l Manta_DiveDir : EOR.b #$FF : INC A : STA.l Manta_DiveDir
    JSR Manta_DiveRow
    LDA.b #!Dive_TellChain : STA.l Manta_DiveT
    LDA.b #$1E : STA.w $012F
    BRA .out
  .done
  LDA.b #!MState_Orbit : STA.l Manta_State+1
  LDA.b #$00 : STA.l Manta_GaleNext
  JSL Manta_SetBreather_Long|$800000   ; A=0: 75f Calm / 60f Storm breather
  ; Cooldown: 150 f Calm Mother-here, 110 f Storm, 60 f Calm Mother-away.
  LDA.l Manta_Phase2 : BEQ .cd_calm
    LDA.b #110 : BRA .set_cd
  .cd_calm
  LDA.l Manta_MPat : CMP.b #!MPat_Exit
  LDA.b #60 : BCS .set_cd
  LDA.b #150
  .set_cd
  STA.l Manta_Timer+1
  .out
  PLY : PLX
  RTL
}

; Dash frame: the Gale's banked body (its ride shape + !Manta_Slack) against
; Link's centre. Once per pass (Manta_DiveLeft bit 7). M=8.
Manta_DiveHitsLink:
{
  LDA.l Manta_DiveLeft : BMI .out
  LDA.l Manta_RideState : CMP.b #$02 : BEQ .out
  LDA.b $5B : CMP.b #$02 : BCS .out    ; falling
  LDA.b $24 : BMI + : CMP.b #$06 : BCS .out : + ; airborne (Cape jump/glide)
  REP #$20
  LDA.b $22 : CLC : ADC.w #$0008 : STA.b $00
  LDA.b $20 : CLC : ADC.w #$000C : STA.b $02
  LDY.b #$01
  LDA.w #!Manta_Slack : JSL Manta_PointHitsBody_Long
  SEP #$20
  BCC .out
    LDA.l Manta_DiveLeft : ORA.b #$80 : STA.l Manta_DiveLeft
    LDX.w $0FA0
    LDA.b #$04 : STA.w SprBump, X      ; bump class 4: one heart (as the orbs)
    JSL Sprite_AttemptDamageToPlayerPlusRecoil
    JSL Manta_KeepLinkOnCarrier_Long
  .out
  RTS
}

; After an orb leaves (Manta_TickOne, X = manta, M=8). Gale: the next attack
; is a dive pass. Storm Gale: the first orb of a volley charges 12 f more for
; a second one at Link's new spot; carry set = still charging. X kept.
Manta_AfterOrb_Long:
{
  CPX.b #$01 : BNE .no
  LDA.b #$01 : STA.l Manta_GaleNext
  LDA.l Manta_Phase2 : BEQ .no
  .volley
  LDA.l Manta_Volley : BNE .second
    LDA.b #$01 : STA.l Manta_Volley
    LDA.b #30 : STA.l Manta_Timer+1    ; 30f crisp telegraph for 2nd storm volley orb
    SEC
    RTL
  .second
  LDA.b #$00 : STA.l Manta_Volley
  .no
  LDA.b #24 : JSL Manta_SetBreather_Long|$800000 ; 0.4s beat before any spotlight arms
  CLC
  RTL
}

; Storm Gale orbit (after Manta_UpdateOrbitPos, X = manta, M=8): Y follows
; sin(2p) instead, so her path is a figure-8 across the arena. Scratch $00.
Manta_StormOrbit_Long:
{
  CPX.b #$01 : BNE .out
  LDA.l Manta_Phase2 : BEQ .out
  PHX
  LDA.l Manta_Angle+1 : LSR #2 : ASL A : AND.b #$3F : TAX ; 2p
  LDA.l Manta_OrbitDX, X
  REP #$20
  JSR Manta_B76Sext8 ; -104..104
  CMP.w #$8000 : ROR A : CMP.w #$8000 : ROR A : STA.b $00 ; /4
  CMP.w #$8000 : ROR A : CLC : ADC.b $00                ; 3/8: -39..39
  CLC : ADC.w #$0078
  CLC : ADC.l Manta_OriginY : STA.l Manta_Y+2
  SEP #$20
  PLX
  .out
  RTL
}

; Staggered Gale (Manta_TickOne, X = 1, M=8): she comes alongside the ground
; Link stands on (Mother or pad), 34 px to the arena-centre side with her
; widest rows at his feet, so his sword reaches her core. On her back or in
; the air: she holds where she is.
Manta_GaleStaggerSpot_Long:
{
  LDA.l Manta_RideState : CMP.b #$01 : BEQ .beside
  CMP.b #$03 : BEQ .beside
  RTL
  .beside
  REP #$20
  LDA.b $22 : CLC : ADC.w #$0008 : SEC : SBC.l Manta_OriginX
  CMP.w #$0080 : BCS .left
    CLC : ADC.w #30 : BRA .clamp       ; 30 px spacing: crisp sword reach + 1-hop boarding
  .left
    SEC : SBC.w #30
  .clamp
  CMP.w #34 : BCS + : LDA.w #34 : +    ; strictly inside [34..222] (0 viewport_clip)
  CMP.w #223 : BCC + : LDA.w #222 : +
  CLC : ADC.l Manta_OriginX : STA.l Manta_X+2
  LDA.b $20 : CLC : ADC.w #$000A : STA.l Manta_Y+2
  SEP #$20
  RTL
}

; Gale body props (Manta_DrawOneManta, M=8). Keeps Gale visible every frame during
; Manta_Flash+1 > 0 so @d8-visual-fx's SP-3 palette hit-flash reads cleanly (no vanish!).
; Stagger blinks 4/4 for the last 40 f before recovery. Belly-up: V-flipped.
; Out: carry set + A = props; carry clear = hidden this frame. X/Y kept.
Manta_GaleProps_Long:
{
  LDA.l Manta_State+1 : CMP.b #!MState_Staggered : BNE .plain
  LDA.l Manta_Timer+1 : CMP.b #40 : BCS .plain
    LDA.b $1A : AND.b #$04 : BNE .hide
  .plain
  LDA.l Manta_GaleFlip : CMP.b #$80
  LDA.b #!MProp_Gale
  BCC +
    ORA.b #$80
  +
  SEC
  RTL
  .hide
  CLC
  RTL
}

; Staggered Gale, or the Gale calling the light / holding a charge's aim: her
; weak-point core (gold / white, 8 f each) over her centre in front of the
; body: "strike here". Staggered, it blinks 4/4 for the last 40 f.
; $00/$02 = her screen centre (kept). Uses $04-$09/$0C; Y changed.
Manta_GaleCore_Long:
{
  LDA.b #$01 : JSL Manta_CasterGlow_Long|$800000 : BCS .show ; calling the light / its target
  LDA.l Manta_Withdraw : CMP.b #$01 : BNE +
    LDA.b $1A : AND.b #$08 : BNE .show   ; the Mother leaves at her floor: strike the Gale
  +
  LDA.l Manta_State+1 : CMP.b #!MState_Staggered : BNE .out
  LDA.l Manta_Timer+1 : CMP.b #40 : BCS .show
    LDA.b $1A : AND.b #$04 : BEQ .out
  .show
  REP #$20
  LDA.b $00 : SEC : SBC.w #$0008 : STA.b $04
  LDA.b $02 : SEC : SBC.w #$0008 : STA.b $06
  SEP #$20
  LDA.b #!MTile_OrbRefl : STA.b $08
  LDA.b #$02 : STA.b $09
  LDA.b #$01 : JSR Manta_CueBlink      ; gold / white: 8 f, 2/2 as the light lands
  BEQ + : LDA.b #!MProp_Flash : BRA ++ : + : LDA.b #!MProp_Solar : ++
  STA.b $0C
  JSL Manta_EmitOamSized_Long|$800000
  .out
  RTL
}

; A = manta. Out: A = nonzero on the weak spot's white frames: every other
; frame for the first 16 beam frames when A is the caster (the light lands),
; else 8 f on / 8 f off. Scratch $0F (Manta_CasterGlow_Long).
Manta_CueBlink:
{
  JSL Manta_CasterGlow_Long|$800000 : BCC .slow
  LDA.l Manta_LightCaster : CMP.b $0F : BNE .slow
  LDA.l Manta_EclTmr : CMP.b #!Ecl_Beam+1 : BCS .slow
  CMP.b #!Ecl_Beam-15 : BCC .slow
    LDA.b $1A : AND.b #$02
    RTS
  .slow
  LDA.b $1A : AND.b #$08
  RTS
}

; Mother's eye props (Manta_DrawMotherDorsalEye, $08 = tile, M=8). Hit flash
; 2/2. Staggered: gold / white every 8 f, blinking 4/4 for the last 40 f before
; she recovers. Out: carry clear = not drawn this frame; else A = props.
Manta_EyeProps_Long:
{
  LDA.l Manta_Flash+0 : BEQ +
    LDA.b $1A : AND.b #$02 : BNE .flash
    BRA .solar
  +
  LDA.l Manta_State+0 : CMP.b #!MState_Staggered : BNE .glow
  LDA.l Manta_Timer+0 : CMP.b #40 : BCS +
    LDA.b $1A : AND.b #$04 : BEQ .hide
  +
  LDA.b $1A : AND.b #$08 : BNE .flash
  BRA .solar
  .glow
  ; Calling the light / a held light's target: gold, white as the light lands.
  LDA.b #$00 : JSL Manta_CasterGlow_Long|$800000 : BCC .solar
  LDA.b #$00 : JSR Manta_CueBlink : BNE .flash
  .solar
  LDA.b #!MProp_Solar
  SEC
  RTL
  .flash
  LDA.b #!MProp_Flash
  SEC
  RTL
  .hide
  CLC
  RTL
}

; A Mini Gyorg's props (Manta_DrawMinisAndCharge, Y = mini, M=8): it blinks
; 2/2 for the last 30 f it circles before it swoops. Carry clear = hidden this
; frame, else A = props. X/Y kept.
Manta_MiniProps_Long:
{
  PHX
  TYX
  LDA.l Manta_MiniState, X : CMP.b #$01 : BNE .plain ; !MiniSt_Circle
  LDA.l Manta_MiniTimer, X : CMP.b #30 : BCS .plain
  LDA.b $1A : AND.b #$02 : BEQ .plain
    PLX
    CLC                                ; blinks 2/2 before the swoop (no palette swap)
    RTL
  .plain
  PLX
  TYA : LSR A : BCS .violet            ; odd minis violet (SP-0), even green (SP-3)
  LDA.b #!MProp_Gale
  SEC
  RTL
  .violet
  LDA.b #!MProp_MiniViolet
  SEC
  RTL
}

; Enemy orb vs Link (Manta_UpdateOrbs, M=8, X = orb*2, Y = orb). A Mirror
; Shield facing the orb meets it !Manta_ShieldR px before it would touch him;
; otherwise it hits at its drawn radius + !Manta_Slack (d8_boss.asm).
; Out: carry clear = no contact; carry set with A = 0 reflect, 1 hit. X/Y
; kept; scratch $0A/$0C.
Manta_OrbVsLink_Long:
{
  REP #$20
  LDA.l Manta_OrbX, X : SEC : SBC.b $22 : SEC : SBC.w #$0008
  JSR Manta_B76Abs16
  CMP.w #!Manta_OrbR+!Manta_Slack+!Manta_ShieldR : BCS .none
  STA.b $0A
  LDA.l Manta_OrbY, X : SEC : SBC.b $20 : SEC : SBC.w #$000C
  JSR Manta_B76Abs16
  CMP.w #!Manta_OrbR+!Manta_Slack+!Manta_ShieldR : BCS .none
  STA.b $0C
  SEP #$20
  JSR Manta_CanMirrorReflect : BCC .no_shield
    LDA.b #$00
    SEC
    RTL
  .no_shield
  REP #$20
  LDA.b $0A : CMP.w #!Manta_OrbR+!Manta_Slack : BCS .none
  LDA.b $0C : CMP.w #!Manta_OrbR+!Manta_Slack : BCS .none
  SEP #$20
  LDA.b #$01
  SEC
  RTL
  .none
  SEP #$20
  CLC
  RTL
}

; Entry: X = orb*2, M=8. Out: carry set if the Mirror Shield ($7EF35A == 3)
; faces the orb: it is on his shield side of his centre, with a few px of
; tolerance (so one coming in at an angle still bounces). Not while swinging,
; hidden, recoiling or inhaling. Y kept. (Moved from d8_boss_draw.asm.)
Manta_CanMirrorReflect:
{
  LDA.l $7EF35A : CMP.b #$03 : BNE .no
  LDA.b $3C : ORA.b $4B : ORA.b $4D : BNE .no
  LDA.w !Manta_GustState : BNE .no
  LDA.b $2F : AND.b #$06
  BEQ .face_up
  CMP.b #$02 : BEQ .face_down
  CMP.b #$04 : BEQ .face_left
    REP #$20 : LDA.b $22 : CLC : ADC.w #$0004 : CMP.l Manta_OrbX, X : SEP #$20
    BCC .yes : BEQ .yes : BRA .no
  .face_left                           ; orb left of Link's shield side (OrbX <= $22+12)
    REP #$20 : LDA.b $22 : CLC : ADC.w #12 : CMP.l Manta_OrbX, X : SEP #$20
    BCS .yes : BRA .no
  .face_up                             ; orb above (OrbY <= $20+16): one from above is
    REP #$20 : LDA.b $20 : CLC : ADC.w #16 : CMP.l Manta_OrbY, X : SEP #$20 ; first met above his top
    BCS .yes : BRA .no
  .face_down
    REP #$20 : LDA.b $20 : CLC : ADC.w #$0006 : CMP.l Manta_OrbY, X : SEP #$20
    BCC .yes : BEQ .yes
  .no
  CLC
  RTS
  .yes
  SEC
  RTS
}

; Sword on an armored or unstaggered Manta (Manta_CheckSwordAndContact, X =
; manta, $00/$02 = blade tip, M=8): a clink and a spark at the tip, at most
; once per 20 f. X/Y kept.
Manta_Tink_Long:
{
  LDA.l Manta_TinkTmr : BNE .out
  LDA.b #20 : STA.l Manta_TinkTmr
  REP #$20
  LDA.b $00 : STA.l Manta_TinkX
  LDA.b $02 : STA.l Manta_TinkY
  SEP #$20
  LDA.b #$05 : STA.w $012E             ; SFX2.05 clink
  .out
  RTL
}

; ---------------------------------------------------------
; Telegraph draw (Sprite_D8Boss_Draw combat, after the strike, before the
; Mantas: hazards in front). M=8 X=8, DBR = the boss bank. Pieces:
;   orb charge, per charging Manta: 1. At the orb's spawn point (above Link
;     when he stands at point blank). The small charge glow for the first
;     part, the full orb from 20 f out, flashing 2/2 for the last 12 f.
;   dive row: 3 wing-draft markers along the row, pointing the dash's way,
;     blinking 4/4, steady for the last 12 f of the tell.
; ---------------------------------------------------------
Manta_DrawHazardCues_Long:
{
  PHX : PHY
  LDY.b #$00
  .chg
    TYX
    LDA.l Manta_State, X : CMP.b #!MState_Charge : BNE .chg_next
    LDA.l Manta_Timer, X : STA.b $0E
    LDA.b #!MProp_Solar : STA.b $0C
    LDA.b #!MTile_OrbSolar : STA.b $0F
    CPY.b #$00 : BEQ +
      LDA.b #!MProp_Gale : STA.b $0C
      LDA.b #!MTile_OrbGale : STA.b $0F
    +
    LDA.b $0E : CMP.b #20 : BCC .grown
      LDA.b #!MTile_OrbCharge : STA.b $0F
      BRA .tile_ok
    .grown
    CMP.b #12 : BCS .tile_ok
      LDA.b $1A : AND.b #$02 : BEQ .tile_ok
      LDA.b #!MProp_Flash : STA.b $0C
    .tile_ok
    LDA.b $0F : STA.b $08
    TYA : ASL A : TAX
    PHY
    REP #$20
    LDA.l Manta_X, X : STA.b $00
    LDA.l Manta_Y, X : CLC : ADC.w #$0008 : STA.b $02
    JSL Manta_OrbSpawnPoint_Long
    LDA.b $00 : SEC : SBC.b $E2 : SEC : SBC.w #$0008 : STA.b $04
    LDA.b $02 : SEC : SBC.b $E8 : SEC : SBC.w #$0008 : STA.b $06
    SEP #$20
    LDA.b #$02 : STA.b $09
    JSL Manta_EmitOamSized_Long|$800000
    PLY
    .chg_next
    INY : CPY.b #$02 : BCS + : BRL .chg : +

  ; Dive row markers (tell only; solid locked for last 18f coiled anticipation).
  LDA.l Manta_State+1 : CMP.b #!MState_Dive : BNE .done
  LDA.l Manta_DiveT : BEQ .done
  CMP.b #18 : BCC .steady
    LDA.b $1A : AND.b #$04 : BEQ .done
  .steady
  LDA.b #!MTile_WingDraft : STA.b $08
  LDA.b #$02 : STA.b $09
  LDA.l Manta_DiveDir : ASL A           ; carry = dashing left: flip
  LDA.b #!MProp_Flash : BCC + : ORA.b #$40 : +
  STA.b $0C
  LDX.b #$02
  .mark
    REP #$20
    LDA.l .mark_x, X : AND.w #$00FF : CLC : ADC.l Manta_OriginX : SEC : SBC.b $E2 : STA.b $04
    LDA.l Manta_DiveY : SEC : SBC.b $E8 : SEC : SBC.w #$0008 : STA.b $06
    SEP #$20
    JSL Manta_EmitOamSized_Long|$800000
    DEX : BPL .mark
  .done
  PLY : PLX
  RTL
  .mark_x : db $38, $78, $B8               ; left edges: centres at local $40/$80/$C0
}

; ---------------------------------------------------------
; Cosmetic pieces (Sprite_D8Boss_Draw combat, last: these are the only pieces
; that can fall past the 32-slot block). M=8 X=8.
;   reflected orb trail: 1 per Mirror-reflected orb (state 2), even frames
;     (flicker), 2 frames of travel behind it: the bounced light.
;   fired Mirror light (state 3): a second white star 2 frames behind it,
;     every frame (it reads larger and brighter than any orb).
;   sword clink spark: 1, the first 8 of Manta_TinkTmr's 20 frames.
; Also counts Manta_TinkTmr down.
; ---------------------------------------------------------
Manta_DrawCosmetic_Long:
{
  PHX : PHY
  LDA.b #$02 : STA.b $09
  LDY.b #$02
  .orb
    TYX
    LDA.l Manta_OrbState, X : CMP.b #$02 : BCC .orb_next
    BEQ .refl
      ; Fired Mirror light: a second white star 2 frames behind, every frame.
      LDA.b #!MTile_StrikeFlash : STA.b $08
      LDA.b $1A : AND.b #$04 : ASL #4 : ORA.b #!MProp_Strike : STA.b $0C
      BRA .trail
    .refl
      LDA.b $1A : LSR A : BCS .orb_next ; reflected orb: even frames (flicker)
      LDA.b #!MTile_OrbCharge : STA.b $08
      LDA.b #!MProp_Draft : STA.b $0C
    .trail
    LDA.l Manta_OrbVX, X : ASL A : STA.b $0A
    LDA.l Manta_OrbVY, X : ASL A : STA.b $0E
    TYA : ASL A : TAX
    REP #$20
    LDA.b $0A : JSR Manta_B76Sext8 : STA.b $0A
    LDA.l Manta_OrbX, X : SEC : SBC.b $0A : SEC : SBC.b $E2 : SEC : SBC.w #$0008 : STA.b $04
    LDA.b $0E : JSR Manta_B76Sext8 : STA.b $0E
    LDA.l Manta_OrbY, X : SEC : SBC.b $0E : SEC : SBC.b $E8 : SEC : SBC.w #$0008 : STA.b $06
    SEP #$20
    PHY
    JSL Manta_EmitOamSized_Long|$800000
    PLY
    .orb_next
    DEY : BMI .tink
    BRL .orb
  .tink
  LDA.l Manta_TinkTmr : BEQ .done
  DEC A : STA.l Manta_TinkTmr
  CMP.b #12 : BCC .done
    REP #$20
    LDA.l Manta_TinkX : SEC : SBC.b $E2 : SEC : SBC.w #$0008 : STA.b $04
    LDA.l Manta_TinkY : SEC : SBC.b $E8 : SEC : SBC.w #$0008 : STA.b $06
    SEP #$20
    LDA.b #!MTile_OrbCharge : STA.b $08
    LDA.b #!MProp_Flash : STA.b $0C
    LDA.b #$02 : STA.b $09
    JSL Manta_EmitOamSized_Long|$800000
  .done
  PLY : PLX
  RTL
}
; M=16 in/out: sign-extend low byte of A to 16-bit.
Manta_B76Sext8:
  AND.w #$00FF : EOR.w #$0080 : SEC : SBC.w #$0080
  RTS

; =========================================================
; Option A Single-Spotlight Director + Breather Gate (scawful 2026-12-01)
; Shared long helpers in Bank $76 (all .l WRAM reads so any caller DBR works;
; M=8 in/out, X/Y preserved).
; =========================================================
!Pace_GapCalm    = 75  ; 1.25 s calm breather after any spotlight
!Pace_GapStorm   = 60  ; 1.00 s storm breather after any spotlight
!Pace_GapStagger = 90  ; 1.50 s breather after stagger recovery

; Carry SET = either Manta is Staggered or Hurt. M=8, X/Y kept.
Manta_AnyStaggered_Long:
{
  LDA.l Manta_State+0 : CMP.b #!MState_Staggered : BEQ .yes
  CMP.b #!MState_Hurt : BEQ .yes
  LDA.l Manta_State+1 : CMP.b #!MState_Staggered : BEQ .yes
  CMP.b #!MState_Hurt : BEQ .yes
  CLC : RTL
  .yes
  SEC : RTL
}

; Carry SET = parallel spotlight cooldowns stay frozen (spotlight, charged shield,
; stagger/hurt, active Gale barrel-roll, or active boss hit-flash). M=8, X/Y kept.
Manta_CoolFrozen_Long:
{
  JSL Manta_AnyStaggered_Long|$800000 : BCS .yes
  LDA.l Manta_EclTmr : ORA.l Manta_BoltTmr : ORA.l Manta_VortexTmr : BNE .yes
  LDA.l Manta_ShieldChg : ORA.l Manta_Flash+0 : ORA.l Manta_Flash+1 : BNE .yes
  LDA.l Manta_GaleFlip : AND.b #$7F : BNE .yes
  LDA.l Manta_State+1 : CMP.b #!MState_Dive : BEQ .yes
  CLC : RTL
  .yes
  SEC : RTL
}

; Carry SET = clear to arm a new spotlight attack (no breather, no spotlight/stagger/
; charge/recover/roll/flash animation currently queued or playing).
Manta_CanArmSpotlight_Long:
{
  LDA.l Manta_Breather : BNE .no
  JSL Manta_CoolFrozen_Long|$800000 : BCS .no
  LDA.l Manta_State+0 : CMP.b #!MState_Charge : BEQ .no
  CMP.b #!MState_Recover : BEQ .no
  LDA.l Manta_State+1 : CMP.b #!MState_Charge : BEQ .no
  CMP.b #!MState_Recover : BEQ .no
  SEC : RTL
  .no
  CLC : RTL
}

; Runs once per combat frame (Manta_FxCombat_Long). Counts Manta_Breather down
; only while no spotlight, charged shield, or stagger/hurt is live. M=8, X/Y kept.
Manta_PaceTick_Long:
{
  JSL Manta_CoolFrozen_Long|$800000 : BCS .hold
  LDA.l Manta_Breather : BEQ .hold
    DEC A : STA.l Manta_Breather
  .hold
  RTL
}

; Entry: M=8, A = requested gap frames (0 = auto 75f Calm / 60f Storm).
; Stores max(Manta_Breather, gap). X/Y kept.
Manta_SetBreather_Long:
{
  CMP.b #$00 : BNE .have
    LDA.l Manta_Phase2 : BEQ .calm
      LDA.b #!Pace_GapStorm : BRA .have
    .calm
      LDA.b #!Pace_GapCalm
  .have
  CMP.l Manta_Breather : BCC .keep
    STA.l Manta_Breather
  .keep
  RTL
}

; Carry SET = Mini-Gyorgs must orbit wide, stay harmless, and cancel any active swoop:
; during EclTmr | BoltTmr | VortexTmr | Dive | ShieldChg | Staggered/Hurt | Cloud Pad (RideState==3).
; M=8, any DBR, X/Y kept.
Manta_MiniHoldOff_Long:
{
  LDA.l Manta_RideState : CMP.b #$03 : BEQ .yes
  JML Manta_CoolFrozen_Long|$800000
  .yes
  SEC : RTL
}

; Post-stagger recovery (Manta_TickOne.recover_now, X = manta 0/1, M=8).
; Arms the 90f post-stagger breather and returns puff mask in A: $03 (2 puffs),
; or $07 (3 puffs) only in Storm on final HP <= 1. X/Y kept.
Manta_RecoverPuffsAndGap_Long:
{
  LDA.b #!Pace_GapStagger
  JSL Manta_SetBreather_Long|$800000
  LDA.l Manta_Phase2 : BEQ .two
  LDA.l Manta_HP, X : CMP.b #$02 : BCS .two
    LDA.b #$07 : RTL
  .two
  LDA.b #$03
  RTL
}

; Entry/exit: M=16 X=8, A = $00 = Gale target world X, $0A = Link centre world X.
; Mirrors across Link if outside [34..222], then clamps strictly inside [34..222]
; (zero Gale viewport_clip across both Manta_GaleClearLink & Manta_CastBias_Long). X/Y kept.
Manta_ClampGaleX_Long:
{
  SEC : SBC.l Manta_OriginX
  CMP.w #34 : BCC .flip
  CMP.w #223 : BCC .ok
  .flip
  LDA.b $0A : ASL A : SEC : SBC.b $00 : STA.b $00
  SEC : SBC.l Manta_OriginX
  BMI .lo
  CMP.w #34 : BCC .lo
  CMP.w #223 : BCC .ok
    LDA.w #222 : BRA .store
  .lo
    LDA.w #34
  .store
  CLC : ADC.l Manta_OriginX : STA.b $00
  .ok
  RTL
}

; Carry SET when Mirror Light caster is dead, staggered, or hurt (fade beam at once). M=8; X/Y kept.
Manta_EclCasterBad_Long:
{
  PHX
  LDA.l Manta_LightCaster : TAX
  LDA.l Manta_HP, X : BEQ .bad
  LDA.l Manta_State, X
  CMP.b #!MState_Staggered : BEQ .bad
  CMP.b #!MState_Hurt : BEQ .bad
  PLX : CLC : RTL
  .bad
  PLX : SEC : RTL
}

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
; carrier and is not clear of her yet: launch grace, no contact. Called from
; Manta_MiniCheckHits with M=16, DBR=$7E, Y = mini index, $00/$02 = mini X/Y.
; Carry set = contact. Exit M=8 or 16 (the caller sets it); X/Y kept.
Manta_MiniContact_Long:
{
  LDA.b $22 : CLC : ADC.w #$0008 : SEC : SBC.b $00 : BPL + : EOR.w #$FFFF : INC A : +
  CMP.w #12 : BCS .no
  LDA.b $20 : CLC : ADC.w #$000C : SEC : SBC.b $02 : BPL + : EOR.w #$FFFF : INC A : +
  CMP.w #12 : BCS .no
  SEP #$20
  LDA.w Manta_MiniState, Y : CMP.b #$01 : BNE .yes ; !MiniSt_Circle
  LDA.w Manta_MiniTimer, Y : CMP.b #66 : BCS .no   ; timer counts 90 -> 0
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
    LDA.b $06 : BPL + : EOR.w #$FFFF : INC A : + : CMP.w #45 : BCS .out16
    LDA.b $00 : BPL + : EOR.w #$FFFF : INC A : + : CMP.w #24 : BCS .pull
    LDA.b $02 : BPL + : EOR.w #$FFFF : INC A : + : CMP.w #24 : BCS .pull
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
    EOR.w #$FFFF : INC A
    CMP.w #3 : BCC + : LDA.w #3 : +
    RTS
}

; (Moved from d8_boss_ground.asm: the D8 part of bank $6B is full.)
; Entry M=8 X=8, A = manta (0 Mother, 1 Gale), X = manta. Exit: carry set =
; may charge an orb now; on clear, Manta_Timer,X is set to wait 30 f. X kept.
Manta_MayCharge_Long:
{
  PHA
  LDA.l Manta_Phase2 : BEQ +
    ; Storm: no new orb while a strike or the vortex is on (one demand at a time).
    LDA.l Manta_VortexTmr : ORA.l Manta_BoltTmr : BEQ .yes
    PLA : BRA .no
  +
  PLA : BNE .gale
  LDA.l Manta_MPat : CMP.b #!MPat_Tell : BCC .yes2
  BRA .no
  .gale
  LDA.l Manta_MPat : CMP.b #!MPat_Exit : BCS .yes2
  .no
  LDA.b #30 : STA.l Manta_Timer, X
  CLC
  RTL
  .yes
  PLA
  .yes2
  SEC
  RTL
}

; Link over open sky (from Manta_UpdateRidePhysics; M=8, X = boss slot, DBR as
; the boss code). Before combat (arrival) he is set down on the Mother's back.
; In combat the patch under him is pit again and the native pit fall (1 heart)
; takes him, unless the Manta he last stood on (Manta_AirFrom) has just been
; finished under him: then the patch stays solid and the survivor flies to him
; (4 px/f, over the director) until her ride check picks him up. X kept.
Manta_OpenSky_Long:
{
  LDA.w SprAction, X : CMP.b #!MACT_Combat : BEQ .combat
    REP #$20
    LDA.l Manta_X+0 : SEC : SBC.w #$0008 : STA.b $22
    LDA.l Manta_Y+0 : SEC : SBC.w #$0010 : STA.b $20
    SEP #$20
    JML Manta_WriteGroundBlock
  .combat
  PHX
  LDA.l Manta_AirFrom : DEC A : CMP.b #$02 : BCS .out
  TAX
  LDA.l Manta_HP, X : BNE .out          ; carrier still up: a real miss
  TXA : EOR.b #$01 : TAX
  LDA.l Manta_HP, X : BEQ .out          ; no survivor
  TXA : ASL A : TAX
  REP #$20
  LDA.b $22 : CLC : ADC.w #$0008 : SEC : SBC.l Manta_X, X : JSR .step
  CLC : ADC.l Manta_X, X : STA.l Manta_X, X
  LDA.b $20 : CLC : ADC.w #$0010 : SEC : SBC.l Manta_Y, X : JSR .step
  CLC : ADC.l Manta_Y, X : STA.l Manta_Y, X
  SEP #$20
  PLX
  JML Manta_WriteGroundBlock
  .out
  PLX
  RTL

  ; M=16. A = target minus position; out A = that, clamped to +-4.
  .step
  BMI .sneg
    CMP.w #5 : BCC + : LDA.w #4 : +
    RTS
  .sneg
    CMP.w #-4 : BCS + : LDA.w #-4 : +
    RTS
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
  PHX
  TYA : ASL #2 : TAX                    ; X = carrier offset in the prev X/Y pairs
  LDA.b $00 : SEC : SBC.l Manta_MotherPrevX, X : STA.b $0C
  LDA.b $02 : CLC : ADC.w #$0006 : SEC : SBC.l Manta_MotherPrevY, X : STA.b $0E
  PLX
  STZ.b $0A                             ; no slack: stand only on her drawn body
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
    CLC : ADC.w #48 : CMP.w #96 : BCS .no
    LSR #3 : TAX
    LDA.l Manta_BodyHalfW, X : AND.w #$00FF : STA.b $04 : STA.b $06
    BRA .test
  .gale
    CLC : ADC.w #24 : CMP.w #48 : BCS .no
    LSR #3 : STA.b $04                  ; row 0..5
    ; scawful 2026-11-30: "when the blue manta turns to its side and dips link
    ; should get less collision space". The shape follows the drawn pose
    ; (Manta_PickPoseTile): Charge 1 / Recover 4 = Bank (on her side, narrow and
    ; lopsided), Staggered 2 = Under (belly up), else Hover/Spread.
    LDA.l Manta_State+1 : AND.w #$00FF
    CMP.w #$0002 : BNE +
      LDA.w #24 : BRA .gale_pose
    + CMP.w #$0001 : BEQ .gale_bank
    CMP.w #$0004 : BEQ .gale_bank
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
  db  0,  0, 22, 24, 32, 46, 68, 60, 54, 32, 10,  0 ; Mother (BG2, 160x96)

; Gale (OAM, 64x48): per pose, 6 left extents then 6 right extents, one per 8 px
; row -24..+23, measured from each pose's solid pixels in d8_gyorg_obj.4bpp with
; ~2-4 px edge inset. Rows with 0/0 have no ground (horns).
Manta_GaleBodyW:
  db  0, 10, 15, 18, 22, 12 : db  0, 10, 15, 18, 22, 12 ; +0  Hover/Spread
  db  0,  5,  9, 10,  9,  4 : db  0,  2,  4,  6,  8,  9 ; +12 Bank (tilted, narrow)
  db  0,  7, 10, 14, 21, 18 : db  0,  7, 10, 14, 21, 18 ; +24 Under (belly up)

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
  JSR Manta_IntroPark
  LDA.b $10 : CMP.b #$07 : BNE .out
  LDA.b $11 : CMP.b #$07 : BNE .not_fall
    LDA.b $B0 : CMP.b #$10 : BNE .out    ; hole: fade-in done, landing held
    BRL .start_fly
  .not_fall
  CMP.b #$02 : BNE .not_door
    LDA.b $13 : BEQ .out                 ; door scroll: fade the old room out
    DEC.b $13 : BRA .out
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
  BRA .out
  .to_fall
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
  LDA.b #!Intro_Fly : STA.l Manta_IntroStep
  LDA.b #$00 : STA.l Manta_IntroT
  LDA.b #$2D : STA.w $012E               ; low wind rumble (SFX2.2D)
  BRL .out

  .fly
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

; ---- Moved from d8_boss_ground.asm (bank $77 tail is full). ----
; Sprite_D8Boss_Draw combat (after the minis). M=8 X=8, DBR=$2E. 6 OAM slots
; from region C while a strike is live.
Manta_DrawBolt_Long:
{
  LDA.l Manta_BoltTmr : BNE + : RTL : +
  PHX : PHY
  JSL Manta_BoltCenter_Long
  REP #$20
  LDA.b $00 : SEC : SBC.b $E2 : SEC : SBC.w #$0008 : STA.b $04
  LDA.b $02 : SEC : SBC.b $E8 : SEC : SBC.w #$0008 : STA.b $06
  SEP #$20
  LDA.l Manta_BoltTmr : CMP.b #!Bolt_Strike+1 : BCS + : BRL .strike : +
    LDA.b #$AA : STA.b $08               ; ring
    LDA.b #$2D : STA.b $0C               ; SP-6 gold (wing drafts are SP-3 blue)
    JSR Manta_BoltEmit
    LDA.l Manta_BoltTmr : CMP.b #!Bolt_Steady : BCC .reticle
    LDA.b $1A : AND.b #$02 : BNE .reticle : BRL .done
    .reticle
    ; Corner offset d = 8 + (timer - 8) / 2; 8x8 corner tiles of the star.
    LDA.l Manta_BoltTmr : SEC : SBC.b #!Bolt_Strike : LSR A : CLC : ADC.b #$08 : STA.b $0A
    LDA.b #$2B : STA.b $0C               ; SP-5 flash
    LDX.b #$03
    .corner
      REP #$20
      LDA.b $00 : SEC : SBC.b $E2 : SEC : SBC.w #$0004 : STA.b $04
      LDA.b $02 : SEC : SBC.b $E8 : SEC : SBC.w #$0004 : STA.b $06
      LDA.b $0A : AND.w #$00FF : STA.b $0E
      TXA : AND.w #$0001 : BNE +
        LDA.b $04 : SEC : SBC.b $0E : BRA ++
      + : LDA.b $04 : CLC : ADC.b $0E
      ++ : STA.b $04
      TXA : AND.w #$0002 : BNE +
        LDA.b $06 : SEC : SBC.b $0E : BRA ++
      + : LDA.b $06 : CLC : ADC.b $0E
      ++ : STA.b $06
      SEP #$20
      LDA.l Manta_BoltCornerChr, X : STA.b $08
      JSR Manta_BoltEmit8
      DEX : BPL .corner
    BRA .done
  .strike
    LDA.b #$C8 : STA.b $08               ; burst at the spot
    LDA.b #$2B : STA.b $0C
    JSR Manta_BoltEmit
    LDX.b #$04
    .bolt
      REP #$20
      LDA.b $06 : SEC : SBC.w #$0010 : STA.b $06
      SEP #$20
      LDA.b #$AC : STA.b $08             ; forked spine, flipped per piece and frame
      TXA : EOR.b $1A : AND.b #$01 : ASL #6 : ORA.b #$2B : STA.b $0C
      JSR Manta_BoltEmit
      DEX : BNE .bolt
  .done
  PLY : PLX
  RTL
}

Manta_BoltCornerChr: db $A8, $A9, $B8, $B9 ; TL, TR, BL, BR quarter of the star

; One piece: $04/$06 screen X/Y (words), $08 tile, $0C props, into the boss's
; OAM block (slot $0D; Manta_EmitOamSized clips and caps). Clobbers Y.
Manta_BoltEmit8:
  STZ.b $09
  BRA Manta_BoltEmitSized
Manta_BoltEmit:
  LDA.b #$02 : STA.b $09
Manta_BoltEmitSized:
  JSL Manta_EmitOamSized_Long|$800000
  RTS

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
  LDA.l D8Boss_SolarPal+4    : CMP.l $7EC4C4 : BNE .wrong
  LDA.l D8Boss_GalePal+4     : CMP.l $7EC464 : BNE .wrong
  LDA.l D8Boss_SolarBg2Pal+4 : CMP.l $7EC3A4 : BNE .wrong
  LDA.b $10 : CMP.w #$1507 : BEQ .ok        ; $10/$11 = module 7, warp $15
  LDA.l D8Boss_SolarPal+4    : CMP.l $7EC6C4 : BNE .reload
  LDA.l D8Boss_GalePal+4     : CMP.l $7EC664 : BNE .reload
  LDA.l D8Boss_SolarBg2Pal+4 : CMP.l $7EC5A4 : BNE .reload
  .ok
  PLP : CLC : RTL
  .wrong
  LDA.b $10 : CMP.w #$1507 : BEQ .targets
  LDA.l $7EC6C4 : ORA.l $7EC664 : ORA.l $7EC5A4 : BEQ .targets
  .reload
  PLP : SEC : RTL
  .targets
  PLP
  JML D8Boss_LoadTargetPalettes_Long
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
  BPL + : EOR.w #$FFFF : INC A : +
  CMP.w #24 : BCS .out
  LDA.b $20 : CLC : ADC.w #$000C : SEC : SBC.b $02
  BPL + : EOR.w #$FFFF : INC A : +
  CMP.w #32 : BCS .out
    LDA.b $22 : CLC : ADC.w #$0008 : STA.b $00
    LDA.b $20 : SEC : SBC.w #28 : STA.b $02 ; centre ($20+12) - 40
  .out
  RTL
}

; Writes only the boss target rows (SP-6, SP-3, BG row 5 at $7EC3xx/$7EC4xx);
; the live rows follow through the transition or the guard. Prep calls it: at
; Prep the old room (door) or the fade (warp) still owns the screen. Any M/X/DBR,
; P preserved; out: carry clear.
D8Boss_LoadTargetPalettes_Long:
{
  PHP
  REP #$30
  PHX
  LDX.w #$001E
  .loop
    LDA.l D8Boss_SolarPal, X    : STA.l $7EC4C0, X
    LDA.l D8Boss_GalePal, X     : STA.l $7EC460, X
    LDA.l D8Boss_SolarBg2Pal, X : STA.l $7EC3A0, X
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
  LDA.l Manta_RideState : BEQ +
    STZ.b $27 : STZ.b $28
  +
  PLA : PLP
  RTL
}

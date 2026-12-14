; =========================================================
; Power dream (Dream 2 "The Oracle's Choice")
;
; Canon: Docs/Planning/Status/decisions.org, "Dream structure: one dream per
; pendant, wake in the hut" (Power: Farore goes to Hyrule's king and
; discloses the prison), "Pendant dreams: bit on return, quiet room $00,
; fixed landing, no $1B8" and "Pendant dream arrivals: Power in room $00's
; NE arena". D2.01-D2.06 ($206-$20B) are the words scawful approved on
; 2026-10-15 (Data/dialogue/message_registry.json, owner dream-power).
;
; !ENABLE_DREAM_POWER_SCENE (needs !ENABLE_DREAM_ROOM_SHEETS for the landing
; and !ENABLE_DREAM_WISDOM_SCENE for the scene locks and their release):
;   1. Hut (maple.asm): Dream_Power puts Farore's sheet $55 in sprite slot 3
;      and warps Link to room $00.
;   2. Room load: DreamPower_KingSheet swaps the king's sheet $35 into slot
;      2 (two cache-store hooks below). DreamRoom_Stage (dream_rooms.asm)
;      sets the north-east arena landing, then calls DreamPower_Stage: the
;      king ($D3) and Farore ($D4) as $73 actors, Link hidden and frozen,
;      blank HUD, Farore's colors, BG1 off (Kydreeok's bone body is room
;      $00's only BG1 object), the Wisdom marker.
;   3. Farore (the director) runs DreamPower_Script: she walks up to the
;      king, D2.01-D2.04, turns to the camera, D2.05, then DreamReturn_Begin.
;   4. Hut reload: DreamWisdom_ReleaseLink shows Link; Maple says D2.06 once
;      (maple.asm, Maple_Idle), only after a finished scene.
;
; Fallbacks: as the Wisdom scene. No two free sprite slots -> no staging
; (the landing and the 8 s return as before). A stalled director stops
; holding the dream timer after !DP_Watchdog frames, so the 8 s return still
; fires; that return has no wake line.
;
; The script engine (DreamPower_Main) also runs the Wisdom fall
; (!ENABLE_DREAM_WISDOM_FALL, shots 3-5 in the great hall; decisions.org
; "Wisdom dream shots 3-5 stay in the great hall"): at the end of shot 2
; DreamWisdom_End turns Farore into this director ($D4) at
; DreamPower_Script_wisdom. Its actors: the Captain's men ($D5-$D7) and
; Kydrog's black silhouette ($D8, his own sheet $42 in slot 1).
;
; The engine also runs the Courage dream (Dream 3 "The Healing Revelation",
; room $31; decisions.org "DECIDED Courage dream text approved: the Captain's
; three plain lines", 2026-10-19): DreamCourage_Stage places the Captain
; inside Kydrog's black silhouette and an unseen director that shows C1-C3
; ($2C4-$2C6, DreamPower_Script_courage); Maple says $2C7 in the hut.
;
; !ENABLE_DREAM_BED_WAKE: the script's end leaves the wake word, and the hut
; reload tucks Link into Maple's bed (DreamWake_TuckIntoBed); Maple sits him
; up and says the dream's line (maple.asm). Off, the line plays at the door.
; =========================================================


!DP_KingSheet       = $35     ; vanilla king: HyruleDream frame 1, chars $8E/$AE
; In-room spots (room $00, base 0; camera $0100,$0010 from the landing).
; Screen x = X - $100, y = Y - $10. The Triforce floor is screen x 88-167,
; y 88-151; text boxes open at y 144.
!DP_KingX           = $0178   ; frame 1 spans x-8..x+23: centred on x 128
!DP_KingY           = $0060   ; spans y-16..y+15: screen 64-95, above the Triforce
!DP_FaroreX         = $0178
!DP_FaroreY         = $00A0   ; spans y-8..y+19: screen 136-163, below the floor
!DP_LinkScreenY     = $0030   ; hidden Link at screen y 48 (< $78): boxes at the bottom
!DP_FrameKing       = $01     ; Sprite_HyruleDream_Draw frames
!DP_FrameBack       = $07     ; Farore, back to the camera
!DP_FrameBackStepA  = $08
!DP_FrameBackStepB  = $09
!DP_FrameFront      = $0A     ; Farore facing the camera
!DP_WalkSpeed       = $F8     ; 0.5 px per frame up
!DP_Watchdog        = 1200    ; active frames the director holds the timer (scene ~264)
!DreamMsg_PowerFirst = $0206  ; D2.01; D2.02-D2.05 follow
; Courage (Dream 3): C1 ($2C4); C2 and C3 follow. OpLine adds its argument
; to the low byte of !DreamMsg_PowerFirst, so all three stay in page $02.
!DreamMsg_CourageFirst = $02C4
assert (!DreamMsg_CourageFirst+2)>>8 == !DreamMsg_PowerFirst>>8, "Courage lines must share the Power lines' page"
; In-room spots (room $31, base $0200,$0600; camera at the base from
; DreamRoom_CourageStage, so screen x/y = these). The silhouette spans
; x-8..x+23, y-12..y+35; the Captain (frame 3) x-4..x+19, y-10..y+13.
!DC_SilhouetteX     = $0078   ; screen 112-143, centred on 128
!DC_SilhouetteY     = $0050   ; screen 68-115
!DC_CaptainX        = $0078   ; inside it, centred on 128
!DC_CaptainY        = $005C   ; screen 82-105: his chest, inside the shape
!DC_LinkScreenY     = $0030   ; hidden Link at screen y 48: boxes at the bottom

; Script ops: two bytes each (op, argument).
!DP_OpWait          = $00     ; hold for argument frames
!DP_OpWalk          = $01     ; walk up for argument frames
!DP_OpLine          = $02     ; show !DreamMsg_PowerFirst + argument
!DP_OpFrame         = $03     ; set the frame, then the next op at once
!DP_OpEnd           = $04     ; the single exit: dream return
!DP_OpFadeOut       = $05     ; brightness ($13) to 0 over argument frames
!DP_OpFadeIn        = $06     ; brightness back to $0F over argument frames
!DP_OpSpawnMen      = $07     ; the Captain's three men appear
!DP_OpVanish        = $08     ; man <argument> blinks out
!DP_OpSfx           = $09     ; sound <argument> on SFX2 ($012E)
!DP_OpFlash         = $0A     ; white flash on (1) or off (0)
!DP_OpFall          = $0B     ; the Captain becomes Kydrog's silhouette
!DP_OpHeads         = $0C     ; Kydreeok's two heads: 0 appear, 1 mid, 2 down
!DP_OpBlade         = $0D     ; Link: 1 blade raised, 0 lowered, 2 hidden again
!DP_OpOcarina       = $0E     ; the Ocarina still: 1 shown, 0 gone (no song, no item)

!DP_FrameEmpty      = $0B     ; Sprite_HyruleDream_Draw frames (hyrule_dream.asm)
!DP_FrameSilhouette = $0C
!DP_FrameHeadsUp    = $0E     ; frames 14-16: both heads, up, mid, down
!DP_FrameOcarina    = $11     ; frame 17: the Ocarina still (16x16, chars $C0/$C1/$D0/$D1)
!DP_BladeScreenY    = $008C   ; Link on screen, south of the Captain (Dream 3)
!DP_FrameMan        = $02     ; the HyruleDream soldier, standing
!DP_VanishFrames    = $18     ; 24 frames of blinking, then gone
!DP_SilhouettePal   = $7EC6C2 ; OBJ palette 6 colors 1-15 (current; target at -$200)
; In-room spots of his men (room $51, around the Captain at $F0,$9C)
!DP_ManX0           = $00D0   ; left of him
!DP_ManY0           = $00A8
!DP_ManX1           = $0110   ; right of him (Farore's spot in shot 2)
!DP_ManY1           = $00A8
!DP_ManX2           = $00F0   ; in front of him
!DP_ManY2           = $00C4
; Maple's bed in the hut (room $0F, base $1E00,$0000): Sprite_PutLinkToSleep
; puts Link 24 px right of where he stands to talk to Maple.
!DreamWake_BedX     = $1F78
!DreamWake_BedY     = $0140

; Text pauses sprites, so each op after a line runs on the first frame
; after its box closes.
DreamPower_Script:
  db !DP_OpWait, $28                      ; 40: the tableau after the fade-in
  db !DP_OpWalk, $30                      ; 48 x 0.5 px: Farore walks 24 px up
  db !DP_OpWait, $10
  db !DP_OpLine, $00                      ; D2.01 Farore
  db !DP_OpWait, $08
  db !DP_OpLine, $01                      ; D2.02 Farore
  db !DP_OpWait, $18                      ; a beat before the king answers
  db !DP_OpLine, $02                      ; D2.03 the king
  db !DP_OpWait, $10
  db !DP_OpLine, $03                      ; D2.04 Farore
  db !DP_OpWait, $20
  db !DP_OpFrame, !DP_FrameFront          ; she turns from the king to us
  db !DP_OpWait, $20
  db !DP_OpLine, $04                      ; D2.05 her own thought
  db !DP_OpWait, $30
  db !DP_OpEnd, $00
; Wisdom shots 3-5 in the great hall. DreamWisdom_End starts it after D1.02
; (and its 48-frame hold). Lines: !DreamMsg_PowerFirst + 6 = $20C, + 7 = $20D.
.wisdom
  db !DP_OpWait, $10
  db !DP_OpFadeOut, $20                   ; years pass: to black
  db !DP_OpFrame, !DP_FrameEmpty          ; Farore leaves (the director stays)
  db !DP_OpSpawnMen, $00                  ; his men stand with him
  db !DP_OpWait, $04                      ; their Prep runs while it is black
  db !DP_OpFadeIn, $20
  db !DP_OpWait, $30
  db !DP_OpVanish, $01                    ; the men fade one by one
  db !DP_OpWait, $28
  db !DP_OpVanish, $00
  db !DP_OpWait, $28
  db !DP_OpVanish, $02
  db !DP_OpWait, $30                      ; the Captain alone
  db !DP_OpLine, $06                      ; D1.03 the prison
  db !DP_OpWait, $10
  db !DP_OpLine, $07                      ; D1.04 the prison
  db !DP_OpWait, $20
  db !DP_OpSfx, $05                       ; his sword hits the floor
  db !DP_OpFlash, $01
  db !DP_OpFall, $00                      ; Kydrog's silhouette in his place
  db !DP_OpWait, $0A
  db !DP_OpFlash, $00
  db !DP_OpWait, $40
  db !DP_OpEnd, $00
; Courage (Dream 3, room $31). DreamCourage_Stage places two Captains; the
; first op turns the later one into Kydrog's black silhouette, so the knight
; stands inside the prison's shape before the fade-in ends. C1-C3 are the
; Captain's lines ($2C4-$2C6 = !DreamMsg_PowerFirst + $BE..$C0).
.courage
  db !DP_OpFall, $00                      ; the prison's shape around him
  db !DP_OpWait, $40                      ; the tableau after the fade-in
  db !DP_OpLine, !DreamMsg_CourageFirst-!DreamMsg_PowerFirst   ; C1
  db !DP_OpWait, $18
  db !DP_OpLine, !DreamMsg_CourageFirst-!DreamMsg_PowerFirst+1 ; C2
  db !DP_OpWait, $18
  ; DRAFT D3 (scawful 2026-10-19: staging as drafted): Kydreeok's heads rise
  ; on both sides of the Captain, Link stands with his blade up, both heads
  ; fall at once, Link lowers the blade, a still Ocarina image, then C3
  ; (decisions.org: no song plays, no boss event, no item).
  db !DP_OpHeads, $00                     ; the silhouette gives way to the heads
  db !DP_OpBlade, $01
  db !DP_OpWait, $40
  db !DP_OpHeads, $01
  db !DP_OpWait, $0A
  db !DP_OpHeads, $02                     ; both heads down at once
  db !DP_OpWait, $40
  db !DP_OpBlade, $00                     ; the blade is lowered
  db !DP_OpWait, $30
  db !DP_OpBlade, $02                     ; Link hidden at y $30 again: C3's box at the bottom
  db !DP_OpOcarina, $01                   ; a still Ocarina image where the heads were
  db !DP_OpWait, $18
  db !DP_OpLine, !DreamMsg_CourageFirst-!DreamMsg_PowerFirst+2 ; C3
  db !DP_OpWait, $30
  db !DP_OpOcarina, $00
  db !DP_OpEnd, $00
.end
assert DreamPower_Script_end-DreamPower_Script < $FF, "dream scripts must fit an 8-bit index"

; ---------------------------------------------------------
; JSL from DreamRoom_Stage (dream_rooms.asm), Power only, after
; DreamRoom_PowerLanding and before DreamRoom_LoadSheets (so ClearPPU uploads
; the blank HUD). M = 8, X = 8, DB = $09 on entry; M = 8, X = 8 on exit.
DreamPower_Stage:
{
  PHB : PHK : PLB
  ; Two free slots X and X+1 (Kydreeok's slot is freed by its own Prep).
  LDX.b #$00
  .find
    LDA.w SprState, X : ORA.w SprState+1, X : BEQ .stage
    INX : CPX.b #$0F : BCC .find
  PLB
  RTL

  .stage
  LDY.b #$00
  .next_actor
    LDA.b #$08 : STA.w SprState, X        ; init: Prep runs in Sprite_Main
    LDA.b #Sprite_Farore : STA.w SprType, X
    LDA.w .subtype, Y : STA.w SprSubtype, X
    STZ.w SprFloor, X
    LDA.w .x_lo, Y : STA.w SprX, X
    LDA.w .x_hi, Y : CLC : ADC.w $0FB0 : STA.w SprXH, X
    LDA.w .y_lo, Y : STA.w SprY, X
    LDA.w .y_hi, Y : CLC : ADC.w $0FB1 : STA.w SprYH, X
    LDA.b #$FF : STA.w $0BC0, X           ; no room death bit
    STZ.w $0CBA, X                        ; no key drop
    INX : INY : CPY.b #$02 : BCC .next_actor

  REP #$20
  LDA.b $E8 : CLC : ADC.w #!DP_LinkScreenY : STA.b $20 ; X stays the landing's
  LDA.w #!DW_Live : STA.l DreamWisdom_Marker
  LDA.w #$0000 : STA.l DreamWisdom_Watchdog
  SEP #$20

  STZ.b $30 : STZ.b $31                   ; no movement: the camera holds
  STZ.b LinkState : STZ.b $5C             ; drop Link_WarpToRoom's pit state
  LDA.b #$0C : STA.b $4B                  ; Link invisible
  LDA.b #$01
  STA.w $02E4                             ; frozen
  STA.w $0FFC                             ; no menu
  STA.w $037B                             ; no damage
  STA.w $02F9                             ; follower not drawn
  STZ.w $04A0                             ; no floor indicator
  ; Step 4 (Module07_15_04) sets $1C/$1D from Underworld_SubscreenEnable
  ; by $0414: room $00's 3 puts BG1 on the main screen, 0 turns BG1 off.
  ; The translucency setup reads $0414 too: 0 and 3 give the same $9A. The
  ; hut header sets $0414 again.
  STZ.w $0414
  LDA.b #!DW_FaroreAux1 : STA.w $0AAD     ; Farore's overworld colors (OBJ5)
  LDA.b #$00 : STA.l SongTintTimer        ; a running tint repaints the BG palette
  STA.l DreamWisdom_Flash
  JSR DreamWisdom_BlankHUD
  PLB
  RTL

  .subtype
  db !DreamPower_SubKing, !DreamPower_SubFarore
  .x_lo
  db !DP_KingX&$FF, !DP_FaroreX&$FF
  .x_hi
  db !DP_KingX>>8, !DP_FaroreX>>8
  .y_lo
  db !DP_KingY&$FF, !DP_FaroreY&$FF
  .y_hi
  db !DP_KingY>>8, !DP_FaroreY>>8
}

; ---------------------------------------------------------
; JSL from DreamRoom_Stage (dream_rooms.asm), Courage only, after
; DreamRoom_CourageStage and before DreamRoom_LoadSheets (so ClearPPU uploads
; the blank HUD). M = 8, X = 8, DB = $09 on entry; M = 8, X = 8 on exit.
; Actors, in slot order: the Captain ($D1, drawn only), a second Captain
; that the script's first op turns into Kydrog's black silhouette (OpFall
; takes the highest slot), and the unseen director ($D4, DreamPower_Prep
; starts it at DreamPower_Script_courage). Fewer than three free slots: no
; staging; the landing and the 8 s return as before.
DreamCourage_Stage:
{
  PHB : PHK : PLB
  LDX.b #$00 : LDY.b #$00
  .count
    LDA.w SprState, X : BNE +
      INY
    +
    INX : CPX.b #$10 : BCC .count
  CPY.b #$03 : BCS .stage
    PLB
    RTL

  .stage
  LDY.b #$00                              ; actor
  LDX.b #$00                              ; slot
  .find
    LDA.w SprState, X : BNE .busy
      LDA.b #$08 : STA.w SprState, X      ; init: Prep runs in Sprite_Main
      LDA.b #Sprite_Farore : STA.w SprType, X
      LDA.w .subtype, Y : STA.w SprSubtype, X
      STZ.w SprFloor, X
      LDA.w .x_lo, Y : STA.w SprX, X
      LDA.w .x_hi, Y : CLC : ADC.w $0FB0 : STA.w SprXH, X
      LDA.w .y_lo, Y : STA.w SprY, X
      LDA.w .y_hi, Y : CLC : ADC.w $0FB1 : STA.w SprYH, X
      LDA.b #$FF : STA.w $0BC0, X         ; no room death bit
      STZ.w $0CBA, X                      ; no key drop
      INY : CPY.b #$03 : BCS .actors_done
    .busy
    INX : CPX.b #$10 : BCC .find
  .actors_done

  ; Link hidden and frozen, as in the Power scene (DreamPower_Stage).
  REP #$20
  LDA.b $E8 : CLC : ADC.w #!DC_LinkScreenY : STA.b $20
  LDA.w #!DW_Live : STA.l DreamWisdom_Marker
  LDA.w #$0000 : STA.l DreamWisdom_Watchdog
  SEP #$20
  STZ.b $30 : STZ.b $31                   ; no movement: the camera holds
  STZ.b LinkState : STZ.b $5C             ; drop Link_WarpToRoom's pit state
  LDA.b #$0C : STA.b $4B                  ; Link invisible
  LDA.b #$01
  STA.w $02E4                             ; frozen
  STA.w $0FFC                             ; no menu
  STA.w $037B                             ; no damage
  STA.w $02F9                             ; follower not drawn
  STZ.w $04A0                             ; no floor indicator
  LDA.b #$00 : STA.l SongTintTimer        ; a running tint repaints the BG palette
  STA.l DreamWisdom_Flash
  JSR DreamWisdom_BlankHUD
  PLB
  RTL

  .subtype ; the Captain, the Captain who becomes the silhouette, the director
  db !DreamWisdom_SubCaptain, !DreamWisdom_SubCaptain, !DreamPower_SubFarore
  .x_lo
  db !DC_CaptainX&$FF, !DC_SilhouetteX&$FF, !DC_SilhouetteX&$FF
  .x_hi
  db !DC_CaptainX>>8, !DC_SilhouetteX>>8, !DC_SilhouetteX>>8
  .y_lo
  db !DC_CaptainY&$FF, !DC_SilhouetteY&$FF, !DC_SilhouetteY&$FF
  .y_hi
  db !DC_CaptainY>>8, !DC_SilhouetteY>>8, !DC_SilhouetteY>>8
}

; ---------------------------------------------------------
; JMP from Sprite_HyruleDream_Prep (subtype >= $D3). X = slot, DB = $30.
; Sprite init (SpritePrep_ResetProperties) has cleared the timers, SprAction,
; SprMiscA/B/D and SprFrame; only the subtype tells the actors apart.
DreamPower_Prep:
{
  STZ.w SprTimerB, X
  STZ.w SprAction, X                      ; script position
  STZ.w SprMiscB, X                       ; continuous-op frames left
  LDA.w SprSubtype, X : CMP.b #!DreamPower_SubFarore : BEQ .farore
    CMP.b #!DreamPower_SubSilhouette : BEQ .silhouette
    CMP.b #!DreamPower_SubMan0 : BCS .man
    LDA.b #!DP_FrameKing : STA.w SprFrame, X
    ; Frame 1 is four 16x16 pieces; $73 reserves ($0E40 & $1F) + 1 = 3.
    LDA.w $0E40, X : AND.b #$E0 : ORA.b #$03 : STA.w $0E40, X
    RTS
  .farore
  ; Courage: an unseen director that starts at the .courage script.
  LDA.w CurrentDream : CMP.b #$02 : BNE .power_farore
    LDA.b #DreamPower_Script_courage-DreamPower_Script : STA.w SprAction, X
    LDA.b #!DP_FrameEmpty : STA.w SprFrame, X
    RTS
  .power_farore
  LDA.b #!DP_FrameBack : STA.w SprFrame, X
  RTS
    .man
    LDA.b #!DP_FrameMan : STA.w SprFrame, X
    RTS
    .silhouette
    LDA.b #!DP_FrameSilhouette : STA.w SprFrame, X
    LDA.w $0E40, X : AND.b #$E0 : ORA.b #$05 : STA.w $0E40, X ; 6 pieces
    RTS
}

; JMP from Sprite_HyruleDream_Main (subtype >= $D3); active frames only.
DreamPower_Main:
{
  JSL DreamReturn_IsDreaming : BCS .dreaming
    STZ.w SprState, X                     ; never outside the dream
    RTS
  .dreaming
  LDA.w SprSubtype, X : CMP.b #!DreamPower_SubFarore : BEQ .director
    CMP.b #!DreamPower_SubSilhouette : BCS .drawn_only
    CMP.b #!DreamPower_SubMan0 : BCS .man
  .drawn_only
  RTS                                     ; the king, the silhouette

    ; One of the Captain's men. DreamPower_OpVanish sets SprMiscB: blink
    ; (2 frames on, 2 off), then gone.
    .man
    LDA.w SprMiscB, X : BEQ .drawn_only
      DEC.w SprMiscB, X : BEQ .gone
      LDA.w SprMiscB, X : AND.b #$02 : BEQ .hide
        LDA.b #!DP_FrameMan : STA.w SprFrame, X
        RTS
      .hide
      LDA.b #!DP_FrameEmpty : STA.w SprFrame, X
      RTS
    .gone
    STZ.w SprState, X
    RTS

  .director
  ; Hold the 8 s dream timer, for the first !DP_Watchdog frames only.
  REP #$20
  LDA.l DreamWisdom_Watchdog : CMP.w #!DP_Watchdog : BCS .watchdog_out
    INC A : STA.l DreamWisdom_Watchdog
    SEP #$20
    LDA.b #!DreamReturn_Ticks : STA.w DreamReturnTimer
  .watchdog_out
  SEP #$20
  LDA.b #$01 : STA.w $037B                ; Ancilla_TerminateSelectInteractives
                                          ; clears it after Stage

  ; Continuous ops run for SprMiscB frames: walk up (SprMiscD 0) or, in the
  ; Wisdom fall, a brightness fade out (1) or in (2), one step per 2 frames.
  LDA.w SprMiscB, X : BEQ .script
    LDA.w SprMiscD, X : BEQ .walk
    CMP.b #$01 : BEQ .fade_out
      LDA.w SprMiscB, X : LSR A : BCS .tick
      LDA.b $13 : CMP.b #$0F : BCS .tick
      INC.b $13
      BRA .tick
    .fade_out
      LDA.w SprMiscB, X : LSR A : BCS .tick
      LDA.b $13 : BEQ .tick
      DEC.b $13
    .tick
    DEC.w SprMiscB, X
    RTS
    .walk
    %PlayAnimation(!DP_FrameBackStepA, !DP_FrameBackStepB, 8)
    LDA.b #!DP_WalkSpeed : STA.w SprYSpeed, X
    JSL Sprite_MoveVert
    DEC.w SprMiscB, X : BNE .done
      STZ.w SprYSpeed, X
      LDA.b #!DP_FrameBack : STA.w SprFrame, X
    RTS

  .script
  LDA.w SprTimerA, X : BNE .done
  .next_op
  LDY.w SprAction, X
  CPY.b #DreamPower_Script_end-DreamPower_Script : BCS .done ; after the end
  INC.w SprAction, X : INC.w SprAction, X
  LDA.w DreamPower_Script+1, Y : STA.b $05 ; argument (JumpTableLocal uses $00-$03)
  LDA.w DreamPower_Script, Y              ; op
  JSL JumpTableLocal

  dw DreamPower_OpWait                    ; 0
  dw DreamPower_OpWalk                    ; 1
  dw DreamPower_OpLine                    ; 2
  dw DreamPower_OpFrame                   ; 3
  dw DreamPower_OpEnd                     ; 4
    dw DreamPower_OpFadeOut               ; 5
    dw DreamPower_OpFadeIn                ; 6
    dw DreamPower_OpSpawnMen              ; 7
    dw DreamPower_OpVanish                ; 8
    dw DreamPower_OpSfx                   ; 9
    dw DreamPower_OpFlash                 ; A
    dw DreamPower_OpFall                  ; B
    dw DreamPower_OpHeads                 ; C
    dw DreamPower_OpBlade                 ; D
    dw DreamPower_OpOcarina               ; E

  .done
  RTS
}

; Script ops: X = director slot, $05 = argument, M = 8, X = 8, DB = $30.
DreamPower_OpWait:
{
  LDA.b $05 : STA.w SprTimerA, X
  RTS
}

DreamPower_OpWalk:
{
  LDA.b $05 : STA.w SprMiscB, X
  STZ.w SprMiscD, X
  RTS
}

; The next op runs on the first frame after the box closes (text pauses sprites).
DreamPower_OpLine:
{
  LDA.b $05 : CLC : ADC.b #!DreamMsg_PowerFirst&$FF
  LDY.b #!DreamMsg_PowerFirst>>8
  JSL Sprite_ShowMessageUnconditional
  RTS
}

DreamPower_OpFrame:
{
  LDA.b $05 : STA.w SprFrame, X
  JMP DreamPower_Main_next_op
}

; The single exit. $10 = $07 and $11 = 0 here, as DreamReturn_Begin needs.
DreamPower_OpEnd:
{
  LDA.b #$FF : STA.w SprAction, X         ; past every script
  STZ.w DreamReturnTimer                  ; as when the timer fires
  REP #$20
  LDA.w #!DreamPower_WakeLive : STA.l DreamPower_WakeLine
  SEP #$20
  PHX : JSR DreamReturn_Begin : PLX       ; Begin clobbers X
  RTS
}

DreamPower_OpFadeOut:
{
  LDA.b $05 : STA.w SprMiscB, X
  LDA.b #$01 : STA.w SprMiscD, X
  RTS
}

DreamPower_OpFadeIn:
{
  LDA.b $05 : STA.w SprMiscB, X
  LDA.b #$02 : STA.w SprMiscD, X
  RTS
}

; The three men in free slots (Prep runs in the next Sprite_Main).
DreamPower_OpSpawnMen:
{
  PHX
  LDY.b #$00                              ; man
  LDX.b #$00                              ; slot
  .find
    LDA.w SprState, X : BNE .busy
      LDA.b #$08 : STA.w SprState, X
      LDA.b #Sprite_Farore : STA.w SprType, X
      TYA : CLC : ADC.b #!DreamPower_SubMan0 : STA.w SprSubtype, X
      STZ.w SprFloor, X
      LDA.w .x_lo, Y : STA.w SprX, X
      LDA.w .x_hi, Y : CLC : ADC.w $0FB0 : STA.w SprXH, X
      LDA.w .y_lo, Y : STA.w SprY, X
      LDA.w .y_hi, Y : CLC : ADC.w $0FB1 : STA.w SprYH, X
      LDA.b #$FF : STA.w $0BC0, X         ; no room death bit
      STZ.w $0CBA, X                      ; no key drop
      INY : CPY.b #$03 : BCS .out
    .busy
    INX : CPX.b #$10 : BCC .find
  .out
  PLX
  RTS

  .x_lo
  db !DP_ManX0&$FF, !DP_ManX1&$FF, !DP_ManX2&$FF
  .x_hi
  db !DP_ManX0>>8, !DP_ManX1>>8, !DP_ManX2>>8
  .y_lo
  db !DP_ManY0&$FF, !DP_ManY1&$FF, !DP_ManY2&$FF
  .y_hi
  db !DP_ManY0>>8, !DP_ManY1>>8, !DP_ManY2>>8
}

DreamPower_OpVanish:
{
  LDA.b $05 : CLC : ADC.b #!DreamPower_SubMan0 : STA.b $06
  LDY.b #$0F
  .find
    LDA.w SprState, Y : BEQ .next
    LDA.w SprType, Y : CMP.b #Sprite_Farore : BNE .next
    LDA.w SprSubtype, Y : CMP.b $06 : BNE .next
      LDA.b #!DP_VanishFrames : STA.w SprMiscB, Y
      RTS
    .next
    DEY : BPL .find
  RTS
}

DreamPower_OpSfx:
{
  LDA.b $05 : STA.w $012E
  RTS
}

DreamPower_OpFlash:
{
  LDA.b $05 : BEQ .off
    JSR DreamWisdom_FlashOn
    RTS
  .off
  JSR DreamWisdom_FlashOff
  RTS
}

; The Captain ($D1) becomes Kydrog's silhouette: his pirate frame from sheet
; $42 (slot 1, Dream_Wisdom) drawn in OBJ palette 6, set to black here. The
; hut reload loads every palette again.
DreamPower_OpFall:
{
  LDY.b #$0F
  .find
    LDA.w SprState, Y : BEQ .next
    LDA.w SprType, Y : CMP.b #Sprite_Farore : BNE .next
    LDA.w SprSubtype, Y : CMP.b #!DreamWisdom_SubCaptain : BNE .next
      LDA.b #!DreamPower_SubSilhouette : STA.w SprSubtype, Y
      LDA.b #!DP_FrameSilhouette : STA.w SprFrame, Y
      LDA.w $0E40, Y : AND.b #$E0 : ORA.b #$05 : STA.w $0E40, Y ; 6 pieces
      BRA .palette
    .next
    DEY : BPL .find
  .palette
  PHX
  REP #$20
  LDX.b #$1C
  LDA.w #$0000
  .black
    STA.l !DP_SilhouettePal, X
    STA.l !DP_SilhouettePal-$200, X       ; fade target ($7EC300 copy)
    DEX : DEX : BPL .black
  SEP #$20
  PLX
  LDA.b #$01 : STA.b $15                  ; upload the palettes in NMI
  RTS
}

; Kydreeok's heads replace the silhouette (Dream 3). Argument 0 swaps slot 1
; of OBJ name table 1 (the silhouette's sheet $42) for slot 1 of
; Sprites/Bosses/kydreeok.bin, where the front heads sit (chars $40-$6F), and
; fills OBJ palette 6 with the boss's head colors; 1 and 2 only change the
; frame. The Captain's sheet (slot 2) is not touched, so he stays in the
; scene. The silhouette actor (subtype SubSilhouette) draws the heads.
DreamPower_OpHeads:
{
  LDY.b #$0F
  .find
    LDA.w SprState, Y : BEQ .next
    LDA.w SprType, Y : CMP.b #Sprite_Farore : BNE .next
    LDA.w SprSubtype, Y : CMP.b #!DreamPower_SubSilhouette : BNE .next
      LDA.b $05 : CLC : ADC.b #!DP_FrameHeadsUp : STA.w SprFrame, Y
      LDA.w $0E40, Y : AND.b #$E0 : ORA.b #$03 : STA.w $0E40, Y ; 4 pieces
      BRA .found
    .next
    DEY : BPL .find
  RTS                                     ; scene not staged
  .found
  LDA.b $05 : BNE .done
  JSR DreamCourage_LoadHeads
  .done
  RTS
}

; Forced blank, 2 KB of kydreeok.bin (offset $800) to VRAM word $5400, as
; ApplyKydreeokGraphics does for the whole 8 KB. M = 8, X = 8.
DreamCourage_LoadHeads:
{
  PHX
  REP #$20
  LDX.b #$80 : STX.w $2100
  STX.w $2115
  LDA.w #$5400 : STA.w $2116
  LDA.w #$1801 : STA.w $4300
  LDA.w #KydreeokGraphics+$0800 : STA.w $4302
  LDX.b #KydreeokGraphics>>16 : STX.w $4304
  LDA.w #$0800 : STA.w $4305
  LDX.b #$01 : STX.w $420B
  LDX.b #$0C                              ; palette 6 colors 1-7 (current + target)
  .color
    LDA.l .colors, X
    STA.l !DP_SilhouettePal, X
    STA.l !DP_SilhouettePal-$200, X
    DEX : DEX : BPL .color
  SEP #$30
  LDA.b #$01 : STA.b $15                  ; upload the palettes in NMI
  LDA.b $13 : STA.w $2100
  PLX
  RTS

  ; Kydreeok's part palette (kydreeok.asm ApplyPartPalette), colors 1-7.
  .colors
  dw $7FFF, $319B, $1596, $369E, $14A5, $7E56, $65CA
}

; Link in the Courage scene. 1: on screen south of the Captain, facing north,
; in the vanilla sword-up pose ($03EF, LinkOAM index $24: the pose the Master
; Sword pedestal uses); 0: the pose released (idle, blade down); 2: hidden
; again before the return.
DreamPower_OpBlade:
{
  LDA.b $05 : BEQ .lower
  CMP.b #$02 : BEQ .hide
    REP #$20
    LDA.b $E8 : CLC : ADC.w #!DP_BladeScreenY : STA.b $20
    SEP #$20
    STZ.b $2F                             ; facing north
    STZ.b $4B                             ; Link visible
    LDA.b #$01 : STA.w $03EF
    RTS
  .lower
  STZ.w $03EF
  RTS
  .hide
  STZ.w $03EF
  LDA.b #$0C : STA.b $4B
  ; Back to the staged hidden spot (DreamCourage_Stage): the box position
  ; follows Link's screen y (vanilla $0ED287 CMP #$78), so C3 stays at the
  ; bottom like C1/C2 instead of opening at the top from y !DP_BladeScreenY.
  REP #$20
  LDA.b $E8 : CLC : ADC.w #!DC_LinkScreenY : STA.b $20
  SEP #$20
  RTS
}

; The Ocarina still (Dream 3): the silhouette actor draws frame 17, one
; 16x16 piece, in place of the heads. Argument 1 loads the art and shows it;
; 0 puts the actor back to the empty frame. Nothing is written to SRAM and no
; song is started. A scene without the silhouette actor does nothing.
DreamPower_OpOcarina:
{
  LDA.b $05 : STA.b $06                   ; the argument before the loader uses DP
  LDY.b #$0F
  .find
    LDA.w SprState, Y : BEQ .next
    LDA.w SprType, Y : CMP.b #Sprite_Farore : BNE .next
    LDA.w SprSubtype, Y : CMP.b #!DreamPower_SubSilhouette : BNE .next
      LDA.b $06 : BEQ .gone
      LDA.b #!DP_FrameOcarina : STA.w SprFrame, Y
      LDA.w $0E40, Y : AND.b #$E0 : STA.w $0E40, Y ; 1 OAM piece
      BRA .show
      .gone
      LDA.b #!DP_FrameEmpty : STA.w SprFrame, Y
      RTS
    .next
    DEY : BPL .find
  RTS                                     ; scene not staged
  .show
  JSR DreamCourage_LoadOcarina
  RTS
}

; Forced blank. The Ocarina's four 8x8 tiles are the menu icon's HUD tiles
; ($0D4 $0D5 / $0E4 $0E5 of the HUD sheets, menu_gfx_table.asm OcarinaGFX;
; sheet $6B bytes $540/$550/$640/$650, Core/Generated/menu_icons/sheets/
; spr6B.bin after LC-LZ2). The HUD sheets sit in VRAM as 2bpp tiles from word
; $7000, so each tile is read back from there (word $76A0 $76A8 $7720 $7728)
; and written as a 4bpp OBJ tile: the same eight rows are bitplanes 0 and 1,
; bitplanes 2 and 3 are zero, so every pixel keeps its 2-bit index. They go to
; slot 3 of OBJ name table 1 (chars $C0 $C1 $D0 $D1 = words $5C00 $5C10 $5D00
; $5D10). The colors are HUD palette 3 as Menu/menu_palette.asm sets it
; ($1BD67A: $5987E0 blue, $F9F9F9 white; color 3 black, vanilla) in OBJ
; palette 6 colors 1-3 (the heads are gone). M = 8, X = 8.
DreamCourage_LoadOcarina:
{
  PHX : PHY
  SEP #$20
  LDA.b #$80 : STA.w $2100 : STA.w $2115  ; forced blank, step after the high byte
  REP #$30
  LDY.w #$0000
  .tile
    LDX.w #$0000
    .row
      TXA : CLC : ADC.w .src, Y : STA.w $2116
      LDA.w $2139                         ; low + high byte of one row
      STA.b $07
      TXA : CLC : ADC.w .dst, Y : STA.w $2116
      LDA.b $07 : STA.w $2118
      INX : CPX.w #$0008 : BNE .row
    LDX.w #$0008                          ; bitplanes 2 and 3: zero
    .zero
      STZ.w $2118
      DEX : BNE .zero
    INY : INY : CPY.w #$0008 : BNE .tile
  LDX.w #$0004
  .color
    LDA.l .colors, X
    STA.l !DP_SilhouettePal, X
    STA.l !DP_SilhouettePal-$200, X
    DEX : DEX : BPL .color
  SEP #$30
  LDA.b #$01 : STA.b $15                  ; upload the palettes in NMI
  LDA.b $13 : STA.w $2100
  PLY : PLX
  RTS

  .src
  dw $76A0, $76A8, $7720, $7728
  .dst
  dw $5C00, $5C10, $5D00, $5D10
  .colors
  dw $720B, $7FFF, $0000
}

; ---------------------------------------------------------
; The king's sheet in sprite slot 2. Group $57 (room $00) loads $27 there,
; so the slot-2 cache store takes the king's sheet instead while the Power
; dream loads room $00: LoadTransAuxGFX in Module07_15 step 2 (the upload
; buffer) and InitializeTilesets in DreamRoom_LoadSheets (VRAM). Pattern:
; HouseVillager_LoadSheet (Core/part00.asm, slot 1). The hut's group sets
; all four slots, so the swap ends with the dream.
pushpc
; LoadTransAuxGFX .skip_spr2 store: STA.l $7EC2FE (M = 8, X = 16, DB = $00)
org $00D757 ; @hook module=Sprites name=DreamPower_KingSheetTransition kind=jsl target=DreamPower_KingSheet expected_m=8
  JSL DreamPower_KingSheet
assert pc() == $00D75B
; InitializeTilesets .dont_change_c store: STA.l $7EC2FE (M = 8, X = 16, DB = $00)
org $00E1DE ; @hook module=Sprites name=DreamPower_KingSheetInitial kind=jsl target=DreamPower_KingSheet expected_m=8
  JSL DreamPower_KingSheet
assert pc() == $00E1E2
pullpc

; A = the group's slot-2 sheet. M = 8; X and Y (16-bit here) preserved.
DreamPower_KingSheet:
{
  PHA
  JSL DreamReturn_IsDreaming : BCC .check_d4 ; A only
  LDA.w CurrentDream : CMP.b #$02 : BEQ .courage
  CMP.b #$01 : BNE .keep
  LDA.b $A0 : ORA.b $A1 : BNE .keep          ; room $00 being loaded
    PLA
    LDA.b #!DP_KingSheet
    BRA .store
  .courage
  ; Courage, room $31: group $5A loads $34 into slot 2, over the Captain's
  ; sheet $35 (his frame 3 is chars $A4/$A6).
  LDA.b $A0 : CMP.b #$31 : BNE .keep
  LDA.b $A1 : BNE .keep
    PLA
    LDA.b #!DP_KingSheet
    BRA .store
  .check_d4
  ; D4 Zora Temple $0131 (sprset $11 -> $0AA3 == #$51): Slot 2 ($22 -> $95)
  ; lacks Rat ($6D) and Keese ($6F). Load $1C ($8F, Rat + Keese) while keeping
  ; Slot 0 ($92 BlueBari) and Slot 3 ($C6 CrystalSwitch) intact.
  LDA.b $1B : BEQ .keep
  LDA.b $A1 : CMP.b #$01 : BNE .keep
  LDA.b $A0 : CMP.b #$31 : BNE .keep
  LDA.w $0AA3 : CMP.b #$51 : BNE .keep
    PLA
    LDA.b #$1C
    BRA .store
  .keep
  PLA
  .store
  STA.l $7EC2FE
  RTL
}

; Courage (Dream 3, room $31): slot 1 takes Kydrog's sheet $42 (his silhouette,
; chars $4C-$6E). Room $31's group $5A ($1F $0F $34 $52, SheetsTable_AA3)
; sets slot 1 to $0F, which would overwrite Dream_Courage's staged $42 (the
; Wisdom hall's group $6A leaves slot 1 alone, so there the staging holds).
; JSL from HouseVillager_LoadSheet (Core/part00.asm), the slot-1 cache store
; of InitializeTilesets and LoadTransAuxGFX. A = the group's slot-1 sheet in
; and out; M = 8, X and Y preserved.
DreamCourage_Slot1Sheet:
{
  PHA
  JSL DreamReturn_IsDreaming : BCC .keep    ; A only
  LDA.w CurrentDream : CMP.b #$02 : BNE .keep
  LDA.b $A0 : CMP.b #$31 : BNE .keep
  LDA.b $A1 : BNE .keep
    PLA
    LDA.b #$42
    RTL
  .keep
  PLA
  RTL
}

; ---------------------------------------------------------
; JSR from DreamWisdom_ReleaseLink: the hut reload after a finished scene,
; at the end of the room's sprite list (Underworld_ResetSprites), where the
; vanilla intro calls Link_TuckIntoBed ($07:9A2C, after $02834C). Same state
; at the hut's bed: sleeping ($5D = $16), snoring ($037C = 0), the blanket.
; Maple sits him up later (maple.asm, Maple_WakeLink). M = 8, X = 8, DB = $30.
DreamWake_TuckIntoBed:
{
  REP #$20
  LDA.w #!DreamWake_BedY : STA.b $20 : STA.w $0FC4
  LDA.w #!DreamWake_BedX : STA.b $22 : STA.w $0FC2
  SEP #$20
  LDA.b #$16 : STA.b LinkState            ; asleep in bed
  STZ.w $037C : STZ.w $037D
  LDA.b #$03 : STA.w $0374
  LDA.b #$20 : JSL AncillaAdd_Blanket     ; ancilla slot 0, at the vanilla bed
  ; Move it onto Link, as Sprite_PutLinkToSleep (maple.asm) does.
  REP #$20
  LDA.b $20 : CLC : ADC.w #$0004
  SEP #$20
  STA.w $0BFA : XBA : STA.w $0C0E
  REP #$20
  LDA.b $22 : SEC : SBC.w #$0008
  SEP #$20
  STA.w $0C04 : XBA : STA.w $0C18
  JSR Blanket_UseBedColors                ; maple.asm: bed greys, not green
  RTS
}

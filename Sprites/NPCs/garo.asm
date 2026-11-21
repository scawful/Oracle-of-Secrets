; Garo in the Goron Mines approach: heal the existing sprite $57 in OW $36.
; Keep its current statue-derived drawing and placement. A fresh Song of
; Healing cast nearby grants the sixth mask, with a poof and milestone chime.
; No new dialogue or automatic R binding. GaroMaskOwned is the persistent
; completion flag; vanilla $57 behavior remains intact outside this area.
;
; Entry contract for both gateways: M=8, X=8, X=sprite slot. Preserve DBR/X.
; Main replaces a contact JSL, so A/Y and $00-$03 are caller scratch; C must
; be clear for Garo to skip the following vanilla statue collision response.

if !DISABLE_MASKS == 0

pushpc
; @hook Garo_Healing kind=jsl target=Garo_Healing
; @source usdasm/bank_05.asm:Sprite_57_DesertStatue ($059573)
; Drawing and Sprite_CheckIfActive_Bank05 have already run.
assert read4($059573) == $06F12922, "Garo contact hook moved"
org $059573
  JSL Garo_Healing
assert pc() == $059577, "Garo contact hook exceeds four bytes"

; @hook Garo_Prep kind=jsl target=Garo_Prep
; @source usdasm/bank_06.asm:SpritePrep_DesertStatue ($068F4D)
; Hide completed Garo before its first draw after loading the area.
assert read3($068F4D) == $0B6AAD, "Garo prep load moved"
assert read3($068F50) == $0D909D, "Garo prep store moved"
org $068F4D
  JSL Garo_Prep
  NOP #2
assert pc() == $068F53, "Garo prep hook exceeds six bytes"
pullpc

Garo_Prep:
{
  PHB : PHK : PLB
  JSR Garo_IsMinesNPC : BCC .original
  JSL GaroDuel_Prep
  .original
  PLB
  ; Reproduce both overwritten instructions for all sprite $57 instances.
  LDA.w $0B6A : STA.w $0D90, X
  RTL
}

Garo_Healing:
{
  PHB : PHK : PLB
  JSR Garo_IsMinesNPC : BCS .garo
    PLB
    JML Sprite_CheckDamageToPlayerSameLayer

  .garo
  ; Prevent vanilla $02F0 Book of Mudora statue chase on OW $36.
  LDA.b #$80 : STA.w SprAction, X
  JSL GaroDuel_Tick
  PLB
  CLC
  RTL
}

; C=1 only for the existing outdoor Garo placement's area. No new placement,
; dungeon/story flag write, or replacement of other vanilla desert statues.
Garo_IsMinesNPC:
{
  LDA.b $1B : BNE .no
  LDA.b $8B : BNE .no
  LDA.b $8A : CMP.b #$36 : BNE .no
  SEC
  RTS
  .no
  CLC
  RTS
}

; ---------------------------------------------------------
; Bank $6B Garo "Last Watchman" 3-Hit Duel State Machine (Q-OOS-12)
; Placed in Bank $6B ($6B9000..$6B9FFF, after Ferryman <= $6B9000; zero Bank $2B
; or Bank $31 code bloat). Runs with DBR=$00 so all WRAM accesses hit LowRAM.
; ---------------------------------------------------------
pushpc
assert Ferryman_Bank6B_End <= $6B9000, "Ferryman overran Garo Bank $6B slice ($6B9000)"
org $6B9000 ; @manifest-org-bank=$6B

!GaroDuel_MaxHits         = 3
!GaroDuel_BlinkFrames     = $10
!GaroDuel_HitIFrames      = $18

; Spot positions on OW $36 plateau (Spot 0 matches native EF8/EE8)
!Garo_Spot0X              = $0EF8
!Garo_Spot0Y              = $0EE8
!Garo_Spot1X              = $0ED8
!Garo_Spot1Y              = $0EC8
!Garo_Spot2X              = $0F18
!Garo_Spot2Y              = $0EC8
!Garo_ArenaMinX           = $0EC0
!Garo_ArenaMaxX           = $0F38
!Garo_ArenaMinY           = $0EC0
!Garo_ArenaMaxY           = $0F08

; Placeholder message IDs (zero invented story/canon dialogue)
!GaroMsg_Challenge        = $0165
!GaroMsg_NeedDuel         = $0165
!GaroMsg_Defeated         = $0165
!GaroMsg_Healed           = $0165

GaroDuel_IsCompleted:
{
  LDA.l GaroMaskOwned : BNE .yes
  LDA.l GaroQuestFlags : AND.b #!GaroQuest_Complete : BNE .yes
  CLC
  RTL
.yes
  SEC
  RTL
}

; Called from Garo_Prep on LW OW $36 (M=8, X=8, X=slot).
GaroDuel_Prep:
{
  PHP : PHB
  LDA.b #$00 : PHA : PLB
  SEP #$30

  JSL GaroDuel_IsCompleted : BCC .active
    STZ.w SprState, X
    PLB : PLP : RTL

.active
  LDA.b #$00
  STA.l GaroDuel_Hits
  STA.l GaroDuel_Timer
  STA.l GaroDuel_IFrames
  STA.w SprTimerE, X
  STA.w SprMiscE, X
  LDA.b #$36 : STA.l GaroDuel_AreaStamp
  LDA.b #$40 : STA.w SprHealth, X

  ; Default impervious while talking/blinking until duel begins; keep $0E40 bit7 set
  ; (Harmless NPC flag) so ShowSolicitedMessage ($05E1A7) succeeds cleanly
  LDA.w $0E40, X : ORA.b #$80 : STA.w $0E40, X
  LDA.w SprGfxProps, X : ORA.b #$40 : STA.w SprGfxProps, X
  LDA.w SprDefl, X : AND.b #$7F : STA.w SprDefl, X

  ; Resume from persistent milestone if returning to OW $36
  LDA.l GaroQuestFlags
  BIT.b #!GaroQuest_DuelWon : BNE .prep_defeated
  BIT.b #!GaroQuest_Talked  : BNE .prep_spot2
  AND.b #!GaroQuest_BlinkMask
  CMP.b #$02 : BEQ .prep_spot2
  CMP.b #$01 : BEQ .prep_spot1

  ; Blink 0 -> Spot 0 (keep native placement EF8/EE8)
  LDA.b #$00 : STA.l GaroDuel_State
  BRA .done

.prep_spot1
  LDA.b #!Garo_Spot1X&$FF : STA.w SprX, X
  LDA.b #!Garo_Spot1X>>8  : STA.w SprXH, X
  LDA.b #!Garo_Spot1Y&$FF : STA.w SprY, X
  LDA.b #!Garo_Spot1Y>>8  : STA.w SprYH, X
  LDA.b #$02 : STA.l GaroDuel_State
  BRA .done

.prep_spot2
  LDA.b #!Garo_Spot2X&$FF : STA.w SprX, X
  LDA.b #!Garo_Spot2X>>8  : STA.w SprXH, X
  LDA.b #!Garo_Spot2Y&$FF : STA.w SprY, X
  LDA.b #!Garo_Spot2Y>>8  : STA.w SprYH, X
  LDA.b #$04 : STA.l GaroDuel_State
  BRA .done

.prep_defeated
  LDA.b #!Garo_Spot0X&$FF : STA.w SprX, X
  LDA.b #!Garo_Spot0X>>8  : STA.w SprXH, X
  LDA.b #!Garo_Spot0Y&$FF : STA.w SprY, X
  LDA.b #!Garo_Spot0Y>>8  : STA.w SprYH, X
  LDA.b #$06 : STA.l GaroDuel_State

.done
  PLB : PLP
  RTL
}

; Writes sprite 16-bit X -> $00..$01, Y -> $02..$03; returns abs(dX) in $04..$05,
; abs(dY) in $06..$07, and max(|dX|,|dY|) in 16-bit $08..$09. Requires DBR=$00, M/X=8.
GaroDuel_CalcDistances:
{
  LDA.w SprX, X  : STA.b $00
  LDA.w SprXH, X : STA.b $01
  LDA.w SprY, X  : STA.b $02
  LDA.w SprYH, X : STA.b $03
  REP #$20
  LDA.b $22 : SEC : SBC.b $00 : BPL + : EOR.w #$FFFF : INC : +
  STA.b $04
  LDA.b $20 : SEC : SBC.b $02 : BPL + : EOR.w #$FFFF : INC : +
  STA.b $06
  CMP.b $04 : BCS + : LDA.b $04 : +
  STA.b $08
  SEP #$20
  RTS
}

; Returns C=1 when Link casts fresh Song of Healing within 48px on floor $EE.
; Preserves existing garo.asm / garo_acquisition.py exact Ocarina contract.
GaroDuel_CheckHealingSong:
{
  LDA.b $10 : CMP.b #$09 : BNE .no
  LDA.w SprFloor, X : CMP.b $EE : BNE .no
  LDA.w $02B2 : CMP.b #$03 : BEQ .no      ; Wolf cannot perform Healing
  LDA.w $0202 : CMP.b #$0D : BNE .no      ; Ocarina equipped
  LDA.w $0304 : CMP.b #$08 : BNE .no      ; effective flute action
  LDA.w CurrentSong : CMP.b #$01 : BNE .no
  LDA.b SongFlag : CMP.b #$01 : BNE .no
  LDA.b $3A : AND.b #$40 : BEQ .no        ; active flute pose
  LDA.w $03F0 : CMP.b #$80 : BNE .no      ; fresh cast frame

  JSR GaroDuel_CalcDistances
  REP #$20
  LDA.b $08 : CMP.w #$0030                ; <= 47px (matches +/-$30 box)
  SEP #$20
  BCC .yes
.no
  CLC
  RTS
.yes
  SEC
  RTS
}

GaroDuel_SpawnPoof:
{
  PHX
  JSL Sprite_SpawnPoofGarnish
  PLX
  LDA.b #$21 : STA.w $012E                ; brief vanish sound
  RTS
}

GaroDuel_Tick:
{
  PHB : LDA.b #$00 : PHA : PLB
  SEP #$30

  JSL GaroDuel_IsCompleted : BCC .not_done
    STZ.w SprState, X
    JMP .exit

.not_done
  ; Always check area/prep stamp match; keep alive only in OW gameplay $09
  JSL Sprite_PlayerCantPassThrough
  LDA.b $10 : CMP.b #$09 : BEQ .ow_active
    JMP .exit
.ow_active
  LDA.w SprFloor, X : CMP.b $EE : BEQ .same_floor
    JMP .exit
.same_floor

  LDA.l GaroDuel_State
  BEQ .state_spot0
  CMP.b #$01 : BEQ .state_blink1_settle
  CMP.b #$02 : BNE + : JMP .state_spot1 : +
  CMP.b #$03 : BNE + : JMP .state_blink2_settle : +
  CMP.b #$04 : BNE + : JMP .state_spot2_talk : +
  CMP.b #$05 : BNE + : JMP .state_duel : +
  CMP.b #$06 : BNE + : JMP .state_defeated : +
  JMP .exit

; --- State 0: Spot 0 -> Blink 1 ---
.state_spot0
  JSR GaroDuel_CheckHealingSong : BCC .s0_no_heal
    STZ.b SongFlag
    LDA.b #$3C : STA.w $012E             ; refuse early Song of Healing
.s0_no_heal
  JSR GaroDuel_CalcDistances
  REP #$20
  LDA.b $08 : CMP.w #$0024               ; within 36px triggers blink 1
  SEP #$20
  BCS .s0_wait
    JSR GaroDuel_SpawnPoof
    LDA.b #!Garo_Spot1X&$FF : STA.w SprX, X
    LDA.b #!Garo_Spot1X>>8  : STA.w SprXH, X
    LDA.b #!Garo_Spot1Y&$FF : STA.w SprY, X
    LDA.b #!Garo_Spot1Y>>8  : STA.w SprYH, X
    LDA.l GaroQuestFlags : AND.b #($FF^!GaroQuest_BlinkMask)
    ORA.b #$01 : STA.l GaroQuestFlags
    LDA.b #!GaroDuel_BlinkFrames : STA.l GaroDuel_Timer
    LDA.b #$01 : STA.l GaroDuel_State
.s0_wait
  JMP .exit

; --- State 1: Blink 1 settle ---
.state_blink1_settle
  LDA.l GaroDuel_Timer : BEQ .s1_done
    DEC : STA.l GaroDuel_Timer
    JMP .exit
.s1_done
  JSL Sprite_SpawnPoofGarnish
  LDA.b #$02 : STA.l GaroDuel_State
  JMP .exit

; --- State 2: Spot 1 -> Blink 2 ---
.state_spot1
  JSR GaroDuel_CheckHealingSong : BCC .s2_no_heal
    STZ.b SongFlag
    LDA.b #$3C : STA.w $012E
.s2_no_heal
  JSR GaroDuel_CalcDistances
  REP #$20
  LDA.b $08 : CMP.w #$0024               ; within 36px triggers blink 2
  SEP #$20
  BCS .s2_wait
    JSR GaroDuel_SpawnPoof
    LDA.b #!Garo_Spot2X&$FF : STA.w SprX, X
    LDA.b #!Garo_Spot2X>>8  : STA.w SprXH, X
    LDA.b #!Garo_Spot2Y&$FF : STA.w SprY, X
    LDA.b #!Garo_Spot2Y>>8  : STA.w SprYH, X
    LDA.l GaroQuestFlags : AND.b #($FF^!GaroQuest_BlinkMask)
    ORA.b #$02 : STA.l GaroQuestFlags
    LDA.b #!GaroDuel_BlinkFrames : STA.l GaroDuel_Timer
    LDA.b #$03 : STA.l GaroDuel_State
.s2_wait
  JMP .exit

; --- State 3: Blink 2 settle ---
.state_blink2_settle
  LDA.l GaroDuel_Timer : BEQ .s3_done
    DEC : STA.l GaroDuel_Timer
    JMP .exit
.s3_done
  JSL Sprite_SpawnPoofGarnish
  LDA.b #$04 : STA.l GaroDuel_State
  JMP .exit

; --- State 4: Spot 2 -> Talk -> Start 3-Hit Duel ---
.state_spot2_talk
  JSR GaroDuel_CheckHealingSong : BCC .s4_no_heal
    STZ.b SongFlag
    LDA.b #$3C : STA.w $012E             ; refuse Song of Healing before duel victory
    JMP .exit
.s4_no_heal
  LDA.w SprMiscE, X : BNE .s4_wait_dialog_close
    LDA.b #!GaroMsg_Challenge&$FF : LDY.b #!GaroMsg_Challenge>>8
    JSL $05E1A7                          ; Sprite_ShowSolicitedMessage
    BCC .s4_idle
      LDA.b #$01 : STA.w SprMiscE, X
      BRA .s4_idle
.s4_wait_dialog_close
  LDA.b $10 : CMP.b #$0E : BEQ .s4_idle  ; wait until text box closes
    LDA.b #$00 : STA.w SprMiscE, X
    LDA.l GaroQuestFlags : ORA.b #!GaroQuest_Talked : STA.l GaroQuestFlags
    ; Transition into 3-hit melee duel
    LDA.w SprGfxProps, X : AND.b #$BF : STA.w SprGfxProps, X
    LDA.b #$40 : STA.w SprHealth, X
    LDA.b #$00 : STA.l GaroDuel_Hits
    LDA.b #$08 : STA.l GaroDuel_IFrames
    LDA.b #$28 : STA.l GaroDuel_Timer
    LDA.b #$05 : STA.l GaroDuel_State
.s4_idle
  JMP .exit

; --- State 5: 3-Hit Melee Duel ---
.state_duel
  JSR GaroDuel_CheckHealingSong : BCC .s5_combat
    STZ.b SongFlag
    LDA.b #$3C : STA.w $012E             ; refuse Song of Healing mid-duel
.s5_combat
  LDA.w SprGfxProps, X : AND.b #$BF : STA.w SprGfxProps, X
  LDA.l GaroDuel_IFrames : BEQ .check_hit
    DEC : STA.l GaroDuel_IFrames
    LDA.b #$40 : STA.w SprHealth, X
    JMP .duel_motion

.check_hit
  LDA.b #$40 : STA.w SprHealth, X
  JSL Sprite_CheckDamageFromPlayer : BCS .hit_landed
  LDA.w SprHealth, X : CMP.b #$40 : BCC .hit_landed
  ; Fallback melee swing check (handles vanilla $57 sword-clink table cleanly)
  LDA.l $7EF359 : BNE + : JMP .duel_motion : +
  LDA.b $3C : BNE + : JMP .duel_motion : +
  CMP.b #$09 : BCC + : JMP .duel_motion : +
  JSR GaroDuel_CalcDistances
  REP #$20
  LDA.b $08 : CMP.w #$001C               ; within 28px melee slash reach
  SEP #$20
  BCC .hit_landed
    JMP .duel_motion

.hit_landed
  LDA.b #$40 : STA.w SprHealth, X
  LDA.b #!GaroDuel_HitIFrames : STA.l GaroDuel_IFrames
  LDA.b #$08 : STA.w $012E               ; sword strike sfx
  PHX : JSL Sprite_SpawnPoofGarnish : PLX
  LDA.l GaroDuel_Hits : INC : STA.l GaroDuel_Hits
  CMP.b #!GaroDuel_MaxHits : BCS .duel_won

  ; Counter-dash position on hits 1 and 2, clamped to arena plateau
  CMP.b #$01 : BNE .hit2_pos
    LDA.b #$C8 : STA.w SprX, X : LDA.b #$0E : STA.w SprXH, X
    LDA.b #$E0 : STA.w SprY, X : LDA.b #$0E : STA.w SprYH, X
    JMP .duel_motion
.hit2_pos
  LDA.b #$20 : STA.w SprX, X : LDA.b #$0F : STA.w SprXH, X
  LDA.b #$E0 : STA.w SprY, X : LDA.b #$0E : STA.w SprYH, X
  JMP .duel_motion

.duel_won
  LDA.l GaroQuestFlags : ORA.b #!GaroQuest_DuelWon : STA.l GaroQuestFlags
  LDA.b #$06 : STA.l GaroDuel_State
  LDA.w SprGfxProps, X : ORA.b #$40 : STA.w SprGfxProps, X
  LDA.b #!Garo_Spot0X&$FF : STA.w SprX, X
  LDA.b #!Garo_Spot0X>>8  : STA.w SprXH, X
  LDA.b #!Garo_Spot0Y&$FF : STA.w SprY, X
  LDA.b #!Garo_Spot0Y>>8  : STA.w SprYH, X
  PHX
  JSL Sprite_SpawnPoofGarnish
  LDA.b #!GaroMsg_Defeated&$FF : LDY.b #!GaroMsg_Defeated>>8
  JSL $05E219
  PLX
  JMP .exit

.duel_motion
  ; Bounded 1px stalk/pace toward Link inside [!Garo_ArenaMinX..MaxX, MinY..MaxY]
  LDA.l GaroDuel_Timer : INC : STA.l GaroDuel_Timer
  AND.b #$01 : BEQ + : JMP .exit : +     ; step every 2nd frame (~30px/s)
  JSR GaroDuel_CalcDistances
  REP #$20
  LDA.b $22 : CMP.b $00 : BEQ .step_y : BCC .move_left
    LDA.b $00 : CMP.w #!Garo_ArenaMaxX : BCS .step_y
    INC.b $00 : BRA .step_y
.move_left
  LDA.b $00 : CMP.w #!Garo_ArenaMinX : BCC .step_y
  BEQ .step_y
    DEC.b $00
.step_y
  LDA.b $20 : CMP.b $02 : BEQ .commit_pos : BCC .move_up
    LDA.b $02 : CMP.w #!Garo_ArenaMaxY : BCS .commit_pos
    INC.b $02 : BRA .commit_pos
.move_up
  LDA.b $02 : CMP.w #!Garo_ArenaMinY : BCC .commit_pos
  BEQ .commit_pos
    DEC.b $02
.commit_pos
  SEP #$20
  LDA.b $00 : STA.w SprX, X : LDA.b $01 : STA.w SprXH, X
  LDA.b $02 : STA.w SprY, X : LDA.b $03 : STA.w SprYH, X
  JMP .exit

; --- State 6: Defeated -> Song of Healing -> GaroMaskOwned + Latch ---
.state_defeated
  LDA.w SprGfxProps, X : ORA.b #$40 : STA.w SprGfxProps, X
  JSR GaroDuel_CheckHealingSong : BCS .grant_mask
    LDA.b #!GaroMsg_Defeated&$FF : LDY.b #!GaroMsg_Defeated>>8
    JSL $05E1A7                          ; polite reminder if talked to
    BRA .exit

.grant_mask
  LDA.b #$01 : STA.l GaroMaskOwned
  LDA.l GaroQuestFlags : ORA.b #!GaroQuest_Complete : STA.l GaroQuestFlags
  LDA.b #$07 : STA.l GaroDuel_State
  STZ.b SongFlag
if !ENABLE_OCARINA_SONG_TINT == 1
  PHX : LDA.b #!SongTint_Healing : JSL SongTint_Start : PLX
endif
  PHX : JSL Sprite_SpawnPoofGarnish : PLX
  LDA.b #$2D : STA.w $012F               ; milestone jingle
  STZ.w SprState, X

.exit
  PLB
  RTL
}

Garo_Bank6B_End:
pullpc

else
  Garo_Bank6B_End = Ferryman_Bank6B_End
endif

; =============================================================================
; Core/Cutscene/director.asm — Reusable In-World Cutscene Director & Emote FX
; =============================================================================
; Runs live inside Overworld ($09) and Underworld ($07) modules so Act I, II,
; and III scenes can choreograph real Link + NPC/boss sprite slots, hops,
; walks, facing turns, emotes, screen tremors, COLDATA pulses, and dialogue
; using compact macro bytecode instead of bespoke per-scene state machines.
;
; Memory & Bank Contract:
;   - ROM:  Bank $78 tail $78F700..$78FFFF (2,304 B), strictly after
;           Dungeons/sky_d8_gate.asm ($78F060..$78F6FF). 0 B Bank $2B/$2C/$30.
;   - WRAM: $7FF780..$7FF7BF (64 B in vanilla-free UNUSED_7FF180, strictly
;           after Core/Cutscene/experiment.asm $7FF600..$7FF77F and strictly
;           before GRN00_ID $7FF800).
;   - Bank $78 >= $40 does NOT mirror low WRAM: every JSL entry preserves DBR,
;     establishes DBR = $00 (PEA $0000 : PLB : PLB) for low WRAM & vanilla
;     calls, reads Bank $78 tables with .l, and restores DBR/P on exit.
; =============================================================================

!CUTSCENE_DIRECTOR_DEFINED = 1

; --- Emote Types (usable both in scripts and standalone via CsDir_SpawnEmote) ---
!CsEmote_None     = $00
!CsEmote_Exclaim  = $01 ; Gold ! alert pop with spring bounce
!CsEmote_Note     = $02 ; Cheerful rising twin chime/joy sparkles
!CsEmote_Sparkle  = $03 ; 3-point orbiting magic/Farore aura
!CsEmote_Sweat    = $04 ; Startle/relief side drop

; --- Actor Slot Indices (0..3 in CsDir_ActorSlots) ---
!CsAct_Primary    = $00 ; Bound to X passed into CsDir_StartScript
!CsAct_Link       = $01 ; Auto-bound to $FF (Link)
!CsAct_Farore     = $02 ; Auto-bound to Sprite_Farore ($73) if present, else $FE
!CsAct_Aux        = $03 ; Optional extra actor slot

!CsSlot_Link      = $FF
!CsSlot_None      = $FE

; --- Facing Constants for %cs_face ---
!CsDir_Up         = $00
!CsDir_Down       = $02
!CsDir_Left       = $04
!CsDir_Right      = $06
!CsDir_ToLink     = $FE
!CsDir_ToPrimary  = $FF

; --- WRAM Block ($7FF780..$7FF7BF, 64 bytes) ---
CsDir_WramStart   = $7FF780
CsDir_Active      = $7FF780 ; byte: 0=idle, 1=running bytecode script
CsDir_PcLo        = $7FF781 ; byte: 24-bit script PC low
CsDir_PcHi        = $7FF782 ; byte: 24-bit script PC high
CsDir_PcBank      = $7FF783 ; byte: 24-bit script PC bank
CsDir_WaitTmr     = $7FF784 ; byte: remaining wait frames
CsDir_WaitMode    = $7FF785 ; byte: 0=run, 1=timer, 2=msg, 3=walk, 4=hop
CsDir_LockLink    = $7FF786 ; byte: 1=hold InCutScene=1 while script runs
CsDir_Actors      = $7FF787 ; 4 bytes ($7FF787..$7FF78A): actor -> sprite slot ($FF=Link)
CsDir_WalkAct     = $7FF78B ; byte: actor index currently walking
CsDir_WalkDx      = $7FF78C ; byte: signed remaining delta X (pixels)
CsDir_WalkDy      = $7FF78D ; byte: signed remaining delta Y (pixels)
CsDir_WalkSpd     = $7FF78E ; byte: frame mask (0=every frame, 1=every 2f, 3=every 4f)
CsDir_HopAct      = $7FF78F ; byte: actor index currently hopping
CsDir_HopTmr      = $7FF790 ; byte: 16..1 parabolic Z-arc counter
CsDir_HopScale    = $7FF791 ; byte: 0=normal (8px), 1=high (14px), 2=rise-away
CsDir_ShakeTmr    = $7FF792 ; byte: screen tremor countdown (resets $011A/$011B)
CsDir_FlashTmr    = $7FF793 ; byte: COLDATA pulse countdown
CsDir_FlashCol    = $7FF794 ; byte: COLDATA value (e.g. $FF white, $5F green, $7F gold)
CsDir_FlashSaved  = $7FF795 ; byte: 1 if $9A/$9C/$9D/$9E saved
CsDir_Save9A      = $7FF796 ; byte: saved CGADSUB ($9A)
CsDir_Save9C      = $7FF797 ; byte: saved COLDATA R ($9C)
CsDir_Save9D      = $7FF798 ; byte: saved COLDATA G ($9D)
CsDir_Save9E      = $7FF799 ; byte: saved COLDATA B ($9E)
CsDir_LinkPoseTmr = $7FF79A ; byte: countdown holding Link $02DA pose
CsDir_LinkPoseVal = $7FF79B ; byte: Link $02DA pose value (e.g. 1=item raise)
CsDir_EmoteAny    = $7FF79C ; byte: non-zero when >=1 emote slot active
CsDir_LastMod     = $7FF79D ; byte: $10 module sanity check (auto-cancel on warp)
CsDir_HitStopTmr  = $7FF79E ; byte: global sprite-freeze frames; CineFx_FrameTick
                            ; (Sprites/Bosses/ganondorf_cinema.asm) re-arms $0FC1

; Two independent floating OAM emote slots ($7FF7A0..$7FF7AF, 8 bytes each):
;   +0 = type (0=free, 1=Exclaim, 2=Note, 3=Sparkle, 4=Sweat)
;   +1 = timer (remaining frames)
;   +2 = duration (initial frames, for pop-in animation)
;   +3 = target slot ($FF=Link, $00..$0F=sprite slot, $FE=fixed world X/Y)
;   +4..+5 = fixed/cached world X
;   +6..+7 = fixed/cached world Y
CsDir_Emote0      = $7FF7A0
CsDir_Emote1      = $7FF7A8
CsDir_WramEnd     = $7FF7B0
assert CsDir_WramEnd <= $7FF800, "Cutscene Director WRAM overlapped GRN00_ID ($7FF800)"

!CsDir_OamAllocC  = $0DBA88 ; vanilla OAM_AllocateFromRegionC (front priority)

; =============================================================================
; Bytecode Macros (usable from any bank / module)
; =============================================================================
macro cs_end()
  db $00
endmacro

macro cs_wait(frames)
  db $01, <frames>
endmacro

macro cs_text(msg16)
  db $02 : dw <msg16>
endmacro

; reg_idx: 0=$012D (SFX1), 1=$012E (SFX2), 2=$012F (SFX3)
macro cs_sfx(reg_idx, sfx_id)
  db $03, <reg_idx>, <sfx_id>
endmacro

macro cs_song(song_id)
  db $04, <song_id>
endmacro

macro cs_face(actor_idx, dir)
  db $05, <actor_idx>, <dir>
endmacro

; dx/dy are signed 8-bit pixel deltas (-128..+127); spd_mask: 0=1px/f, 1=1px/2f
macro cs_walk(actor_idx, dx, dy, spd_mask)
  db $06, <actor_idx>, <dx>, <dy>, <spd_mask>
endmacro

; scale: 0=8px hop, 1=14px high hop, 2=rising departure arc
macro cs_hop(actor_idx, scale)
  db $07, <actor_idx>, <scale>
endmacro

macro cs_emote(actor_idx, emote_type, frames)
  db $08, <actor_idx>, <emote_type>, <frames>
endmacro

macro cs_shake(frames)
  db $09, <frames>
endmacro

; coldata: $FF=white, $5F=emerald/green, $7F=gold/amber, $9F=cyan/sky
macro cs_flash(frames, coldata)
  db $0A, <frames>, <coldata>
endmacro

; For Link: sets $02DA pose for <dur> frames (1=one-hand raise, 2=two-hand)
; For sprite: sets SprFrame,X to <pose> (dur ignored)
macro cs_pose(actor_idx, pose, dur)
  db $0B, <actor_idx>, <pose>, <dur>
endmacro

macro cs_despawn(actor_idx)
  db $0C, <actor_idx>
endmacro

; ORs <mask> into SRAM byte at $7E:<addr16> (e.g. $F484 for SkyQuestFlags)
macro cs_set_sram(addr16, mask)
  db $0D : dw <addr16> : db <mask>
endmacro

macro cs_lock(state)
  db $0E, <state>
endmacro

; =============================================================================
; Bank $78 Implementation ($78F700..$78FFFF)
; =============================================================================
pushpc
org $78F700 ; @manifest-org-bank=$78

CsDir_Bank78Start:

; -----------------------------------------------------------------------------
; CsDir_StartScript
; Starts a 24-bit bytecode script in the live OW/UW world.
; Entry: M=8, X=8, any DBR.
;   $00/$01 = 16-bit script pointer (lo/hi)
;   $02     = script bank byte
;   X       = primary sprite slot bound to !CsAct_Primary ($FF for Link-only)
; Exit:  M=8, X=8, preserves X, Y, DBR.
; -----------------------------------------------------------------------------
CsDir_StartScript:
{
  PHP : PHB : SEP #$30 : PEA $0000 : PLB : PLB
  PHX : PHY

  LDA.b $00 : STA.l CsDir_PcLo
  LDA.b $01 : STA.l CsDir_PcHi
  LDA.b $02 : STA.l CsDir_PcBank

  TXA : STA.l CsDir_Actors+!CsAct_Primary
  LDA.b #!CsSlot_Link : STA.l CsDir_Actors+!CsAct_Link
  LDA.b #!CsSlot_None : STA.l CsDir_Actors+!CsAct_Farore
  STA.l CsDir_Actors+!CsAct_Aux

  ; Auto-bind Sprite_Farore ($73) to Actor 2 if currently alive in the room
  LDY.b #$0F
.scan_farore
  LDA.w SprState, Y : BEQ .next_f
  LDA.w SprType, Y  : CMP.b #$73 : BNE .next_f
    TYA : STA.l CsDir_Actors+!CsAct_Farore
    BRA .found_f
.next_f
  DEY : BPL .scan_farore
.found_f

  LDA.b #$00
  STA.l CsDir_WaitTmr
  STA.l CsDir_WaitMode
  STA.l CsDir_HopTmr
  STA.l CsDir_WalkDx
  STA.l CsDir_WalkDy
  STA.l CsDir_LinkPoseTmr
  LDA.b #$01
  STA.l CsDir_LockLink
  STA.l CsDir_Active
  STA.l InCutScene
  LDA.b $10 : STA.l CsDir_LastMod

  ; Clear Link velocity cleanly so he doesn't slide during script startup
  STZ.b $27 : STZ.b $28 : STZ.b $29

  PLY : PLX : PLB : PLP
  RTL
}

; -----------------------------------------------------------------------------
; CsDir_SpawnEmote
; Standalone emote spawner usable by any live NPC or gameplay event!
; Entry: M=8, X=8, any DBR.
;   A = emote type (1=Exclaim, 2=Note, 3=Sparkle, 4=Sweat)
;   Y = duration in frames (e.g. 28..48)
;   X = target sprite slot ($00..$0F, or $FF for Link)
; Exit:  M=8, X=8, preserves X, Y, DBR.
; -----------------------------------------------------------------------------
CsDir_SpawnEmote:
{
  PHP : PHB : SEP #$30 : PEA $0000 : PLB : PLB
  PHX : PHY
  PHA ; save emote type

  ; Choose slot 0 if free or older, else slot 1
  LDA.l CsDir_Emote0+0 : BEQ .use_slot0
  LDA.l CsDir_Emote1+0 : BEQ .use_slot1
  LDA.l CsDir_Emote0+1 : CMP.l CsDir_Emote1+1 : BCC .use_slot0
.use_slot1
  LDX.b #$08 : BRA .write_slot
.use_slot0
  LDX.b #$00
.write_slot
  PLA : STA.l CsDir_Emote0+0, X       ; type
  TYA : STA.l CsDir_Emote0+1, X       ; timer
  STA.l CsDir_Emote0+2, X             ; duration
  ; Recover caller's X (target slot) from stack: stack has [Y, X]
  LDA 2, S : STA.l CsDir_Emote0+3, X  ; target slot
  LDA.b #$01 : STA.l CsDir_EmoteAny

  PLY : PLX : PLB : PLP
  RTL
}

; -----------------------------------------------------------------------------
; CsDir_TriggerFx
; Standalone quick FX trigger (shake + optional COLDATA flash) for non-script
; events like Garrison Wind-Bell latch or D7 Kydrog intervention!
; Entry: M=8, X=8, any DBR.
;   A = shake frames (0 = none)
;   X = flash frames (0 = none)
;   Y = flash COLDATA byte (e.g. $FF white, $5F emerald, $7F gold)
; Exit:  M=8, X=8, preserves X, Y, DBR.
; -----------------------------------------------------------------------------
CsDir_TriggerFx:
{
  PHP : PHB : SEP #$30 : PEA $0000 : PLB : PLB
  CMP.b #$00 : BEQ .no_shake
    STA.l CsDir_ShakeTmr
.no_shake
  CPX.b #$00 : BEQ .no_flash
    JSR CsDir_ArmFlashInternal
.no_flash
  PLB : PLP
  RTL
}

; Internal helper (M=8, X=8, DBR=$00): X = flash frames, Y = COLDATA byte
CsDir_ArmFlashInternal:
{
  LDA.l CsDir_FlashSaved : BNE .already_saved
    LDA.b $9A : STA.l CsDir_Save9A
    LDA.b $9C : STA.l CsDir_Save9C
    LDA.b $9D : STA.l CsDir_Save9D
    LDA.b $9E : STA.l CsDir_Save9E
    LDA.b #$01 : STA.l CsDir_FlashSaved
.already_saved
  TXA : STA.l CsDir_FlashTmr
  TYA : STA.l CsDir_FlashCol
  ; Apply additive color-math tint to BG1/BG2/backdrop (never BG3 text)
  LDA.b #$23 : STA.b $9A
  TYA : AND.b #$1F : ORA.b #$20 : STA.b $9C ; Red channel
  TYA : AND.b #$40 : BEQ .g_lo
    LDA.b #$58 : BRA .set_g
.g_lo
  LDA.b #$40
.set_g
  STA.b $9D                                 ; Green channel
  TYA : AND.b #$80 : BEQ .b_lo
    LDA.b #$98 : BRA .set_b
.b_lo
  LDA.b #$80
.set_b
  STA.b $9E                                 ; Blue channel
  RTS
}

; -----------------------------------------------------------------------------
; CsDir_FrameTick
; Called once per frame from LinkMain_FrameHook (Masks/mask_routines.asm).
; Entry: M=8, X=8/16, DBR any. Fast-exits in ~20 cycles when idle.
; Exit:  Preserves A/X/Y/DBR/P.
; -----------------------------------------------------------------------------
CsDir_FrameTick:
{
  PHP : SEP #$20
  LDA.l CsDir_Active
  ORA.l CsDir_EmoteAny
  ORA.l CsDir_ShakeTmr
  ORA.l CsDir_FlashTmr
  ORA.l CsDir_LinkPoseTmr
  BNE .work
    PLP : RTL

.work
  PHB : REP #$30 : PHA : PHX : PHY
  SEP #$30 : PEA $0000 : PLB : PLB

  ; Abort cleanly if we left playable OW/UW/Dialog modules ($07/$09/$0E)
  LDA.b $10
  CMP.b #$07 : BEQ .mod_ok
  CMP.b #$09 : BEQ .mod_ok
  CMP.b #$0E : BEQ .mod_ok
    JSR CsDir_ResetAll
    JMP .exit

.mod_ok
  ; 1. Tick standalone emotes (works even when no script is running)
  JSR CsDir_TickEmotes

  ; 2. Tick screen shake
  JSR CsDir_TickShake

  ; 3. Tick COLDATA flash
  JSR CsDir_TickFlash

  ; 4. Tick Link pose hold
  LDA.l CsDir_LinkPoseTmr : BEQ .no_pose
    DEC : STA.l CsDir_LinkPoseTmr
    BNE .keep_pose
      STZ.w $02DA
      BRA .no_pose
  .keep_pose
    LDA.l CsDir_LinkPoseVal : STA.w $02DA
.no_pose

  ; 5. Tick active bytecode script
  LDA.l CsDir_Active : BNE + : JMP .exit : +
  LDA.l CsDir_LockLink : BEQ .no_lock
  ; While a %cs_text box is open (WaitMode 2) the message engine needs the
  ; joypad: InCutScene=1 makes Player2JoypadReturn ($0083F8) zero $F0-$FA.
  LDA.l CsDir_WaitMode : CMP.b #$02 : BEQ .no_lock
    LDA.b #$01 : STA.l InCutScene
    STZ.b $27 : STZ.b $28
.no_lock
  JSR CsDir_StepScript

.exit
  REP #$30 : PLY : PLX : PLA : PLB : PLP
  RTL
}

CsDir_ResetAll:
{
  JSR CsDir_RestoreFlash
  LDA.l CsDir_ShakeTmr : BEQ .no_s
    STZ.w $011A : STZ.w $011B
.no_s
  LDA.l CsDir_Active : BEQ .no_act
    LDA.b #$00 : STA.l InCutScene
.no_act
  LDA.b #$00
  STA.l CsDir_Active
  STA.l CsDir_WaitMode
  STA.l CsDir_LockLink
  STA.l CsDir_ShakeTmr
  STA.l CsDir_FlashTmr
  STA.l CsDir_LinkPoseTmr
  STA.l CsDir_EmoteAny
  STA.l CsDir_Emote0+0
  STA.l CsDir_Emote1+0
  RTS
}

CsDir_TickEmotes:
{
  LDA.b #$00 : STA.b $00
  ; Slot 0
  LDA.l CsDir_Emote0+0 : BEQ .chk1
    LDA.l CsDir_Emote0+1 : BEQ .clr0
      DEC : STA.l CsDir_Emote0+1
      BEQ .clr0
        INC.b $00 : BRA .chk1
  .clr0
    LDA.b #$00 : STA.l CsDir_Emote0+0
.chk1
  ; Slot 1
  LDA.l CsDir_Emote1+0 : BEQ .done_e
    LDA.l CsDir_Emote1+1 : BEQ .clr1
      DEC : STA.l CsDir_Emote1+1
      BEQ .clr1
        INC.b $00 : BRA .done_e
  .clr1
    LDA.b #$00 : STA.l CsDir_Emote1+0
.done_e
  LDA.b $00 : STA.l CsDir_EmoteAny
  RTS
}

CsDir_TickShake:
{
  LDA.l CsDir_ShakeTmr : BEQ .done
    DEC : STA.l CsDir_ShakeTmr
    BEQ .clear_shake
      LDA.b $1A : AND.b #$02 : BEQ .neg
        LDA.b #$02 : STA.w $011A : STZ.w $011B
        RTS
  .neg
      LDA.b #$FE : STA.w $011A
      LDA.b #$FF : STA.w $011B
      RTS
  .clear_shake
    STZ.w $011A : STZ.w $011B
.done
  RTS
}

CsDir_TickFlash:
{
  LDA.l CsDir_FlashTmr : BEQ .done
    DEC : STA.l CsDir_FlashTmr
    BNE .done
      JSR CsDir_RestoreFlash
.done
  RTS
}

CsDir_RestoreFlash:
{
  LDA.l CsDir_FlashSaved : BEQ .done
    LDA.l CsDir_Save9A : STA.b $9A
    LDA.l CsDir_Save9C : STA.b $9C
    LDA.l CsDir_Save9D : STA.b $9D
    LDA.l CsDir_Save9E : STA.b $9E
    LDA.b #$00 : STA.l CsDir_FlashSaved
.done
  RTS
}

; -----------------------------------------------------------------------------
; Script VM Stepper (M=8, X=8, DBR=$00)
; -----------------------------------------------------------------------------
CsDir_StepScript:
{
  LDA.l CsDir_WaitMode
  BEQ .fetch_loop
  CMP.b #$01 : BEQ .wait_timer
  CMP.b #$02 : BEQ .wait_msg
  CMP.b #$03 : BEQ .wait_walk
  CMP.b #$04 : BEQ .wait_hop
    LDA.b #$00 : STA.l CsDir_WaitMode
    BRA .fetch_loop

.wait_timer
  LDA.l CsDir_WaitTmr : BEQ .resume
    DEC : STA.l CsDir_WaitTmr
    BEQ .resume
      RTS

.wait_msg
  ; Wait until message module ($10 == $0E) and submodule ($11) are both clear
  LDA.b $10 : CMP.b #$0E : BEQ .still_waiting
  LDA.b $11 : BNE .still_waiting
    BRA .resume

.wait_walk
  JSR CsDir_TickWalk
  BCS .resume
.still_waiting
  RTS

.wait_hop
  JSR CsDir_TickHop
  BCS .resume
  RTS

.resume
  LDA.b #$00 : STA.l CsDir_WaitMode

.fetch_loop
  ; Process up to 8 instant opcodes per frame until a blocking op or %cs_end
  LDA.b #$08 : STA.b $0F
.next_op
  JSR CsDir_ReadByte
  CMP.b #$0F : BCC .valid_op
    JMP .op_end
.valid_op
  ASL A : TAX
  JSR (.op_table, X)
  LDA.l CsDir_Active : BEQ .done_step
  LDA.l CsDir_WaitMode : BNE .done_step
  DEC.b $0F : BNE .next_op
.done_step
  RTS

.op_table
  dw .op_end       ; $00
  dw .op_wait      ; $01
  dw .op_text      ; $02
  dw .op_sfx       ; $03
  dw .op_song      ; $04
  dw .op_face      ; $05
  dw .op_walk      ; $06
  dw .op_hop       ; $07
  dw .op_emote     ; $08
  dw .op_shake     ; $09
  dw .op_flash     ; $0A
  dw .op_pose      ; $0B
  dw .op_despawn   ; $0C
  dw .op_set_sram  ; $0D
  dw .op_lock      ; $0E

.op_end
  JSR CsDir_RestoreFlash
  LDA.b #$00
  STA.l CsDir_Active
  STA.l CsDir_WaitMode
  STA.l CsDir_LockLink
  STA.l InCutScene
  RTS

.op_wait
  JSR CsDir_ReadByte
  STA.l CsDir_WaitTmr
  LDA.b #$01 : STA.l CsDir_WaitMode
  RTS

.op_text
  JSR CsDir_ReadByte : PHA ; msg lo
  JSR CsDir_ReadByte : TAY ; msg hi
  PLA
  ; Temporarily allow message engine to take over cleanly
  JSL $05E219 ; Sprite_ShowMessageUnconditional
  LDA.b #$02 : STA.l CsDir_WaitMode
  ; Release the input clamp so [K]/[V] waits can be answered; the next tick
  ; after the box closes re-applies CsDir_LockLink (4F rescue hang, 2026-12-09).
  LDA.b #$00 : STA.l InCutScene
  RTS

.op_sfx
  JSR CsDir_ReadByte : TAX ; 0=$012D, 1=$012E, 2=$012F
  JSR CsDir_ReadByte
  STA.w $012D, X
  RTS

.op_song
  JSR CsDir_ReadByte
  STA.w $012C
  RTS

.op_face
  JSR CsDir_ReadByte : TAX ; actor idx
  JSR CsDir_ReadByte : STA.b $04 ; dir
  LDA.l CsDir_Actors, X
  CMP.b #!CsSlot_None : BEQ .face_done
  CMP.b #!CsSlot_Link : BNE .face_spr
    LDA.b $04 : AND.b #$06 : STA.b $2F
    RTS
.face_spr
  TAX
  LDA.b $04
  CMP.b #!CsDir_ToLink : BNE .face_fixed
    JSL Sprite_DirectionToFacePlayer ; Y=0:R, 1:L, 2:D, 3:U
    PHX : TYX : LDA.l CsDir_DirMapLoomi, X : PLX
    STA.w SprAction, X
    RTS
.face_fixed
  ; Convert $00(U)/$02(D)/$04(L)/$06(R) -> 1(U)/0(D)/3(L)/2(R)
  LSR A : PHX : TAX : LDA.l CsDir_DirFromLink, X : PLX
  STA.w SprAction, X
.face_done
  RTS

.op_walk
  JSR CsDir_ReadByte : STA.l CsDir_WalkAct
  JSR CsDir_ReadByte : STA.l CsDir_WalkDx
  JSR CsDir_ReadByte : STA.l CsDir_WalkDy
  JSR CsDir_ReadByte : STA.l CsDir_WalkSpd
  LDA.b #$03 : STA.l CsDir_WaitMode
  RTS

.op_hop
  JSR CsDir_ReadByte : STA.l CsDir_HopAct
  JSR CsDir_ReadByte : STA.l CsDir_HopScale
  LDA.b #$10 : STA.l CsDir_HopTmr
  LDA.b #$04 : STA.l CsDir_WaitMode
  RTS

.op_emote
  JSR CsDir_ReadByte : TAX
  LDA.l CsDir_Actors, X : STA.b $04 ; target slot
  JSR CsDir_ReadByte : PHA          ; emote type
  JSR CsDir_ReadByte : TAY          ; frames
  LDX.b $04
  PLA
  CPX.b #!CsSlot_None : BEQ .emote_skip
    JSL CsDir_SpawnEmote|$800000
.emote_skip
  RTS

.op_shake
  JSR CsDir_ReadByte : STA.l CsDir_ShakeTmr
  RTS

.op_flash
  JSR CsDir_ReadByte : TAX ; frames
  JSR CsDir_ReadByte : TAY ; coldata
  JSR CsDir_ArmFlashInternal
  RTS

.op_pose
  JSR CsDir_ReadByte : TAX
  LDA.l CsDir_Actors, X : STA.b $04
  JSR CsDir_ReadByte : STA.b $05 ; pose
  JSR CsDir_ReadByte : STA.b $06 ; duration
  LDA.b $04
  CMP.b #!CsSlot_None : BEQ .pose_done
  CMP.b #!CsSlot_Link : BNE .pose_spr
    LDA.b $05 : STA.w $02DA : STA.l CsDir_LinkPoseVal
    LDA.b $06 : STA.l CsDir_LinkPoseTmr
    RTS
.pose_spr
  TAX
  LDA.b $05 : STA.w SprFrame, X
.pose_done
  RTS

.op_despawn
  JSR CsDir_ReadByte : TAX
  LDA.l CsDir_Actors, X
  CMP.b #$10 : BCS .desp_done
    TAX
    STZ.w SprState, X
.desp_done
  RTS

.op_set_sram
  ; CsDir_ReadByte clobbers $00-$02, so read all three operands before
  ; building the pointer in $04-$06 (the old $00 pointer ORed into the script
  ; itself and never set the flag: 4F rescue $7EF484 stayed 0, 2026-12-09).
  JSR CsDir_ReadByte : PHA                ; addr lo
  JSR CsDir_ReadByte : PHA                ; addr hi
  JSR CsDir_ReadByte : STA.b $07          ; mask
  PLA : STA.b $05
  PLA : STA.b $04
  LDA.b #$7E : STA.b $06
  LDA.b [$04] : ORA.b $07 : STA.b [$04]
  RTS

.op_lock
  JSR CsDir_ReadByte
  STA.l CsDir_LockLink
  STA.l InCutScene
  RTS
}

; Read next bytecode byte from 24-bit CsDir_Pc and increment PC.
; Out: A = byte (M=8). Clobbers $00..$02.
CsDir_ReadByte:
{
  LDA.l CsDir_PcLo   : STA.b $00
  LDA.l CsDir_PcHi   : STA.b $01
  LDA.l CsDir_PcBank : STA.b $02
  LDA.b [$00]
  PHA
  REP #$20
  LDA.b $00 : INC A : STA.b $00
  SEP #$20
  LDA.b $00 : STA.l CsDir_PcLo
  LDA.b $01 : STA.l CsDir_PcHi
  PLA
  RTS
}

; Smooth 1-px/step walk for Link or bound sprite slot. Out: C=1 when done.
CsDir_TickWalk:
{
  LDA.l CsDir_WalkDx : ORA.l CsDir_WalkDy : BNE .moving
    SEC : RTS
.moving
  LDA.b $1A : AND.l CsDir_WalkSpd : BEQ .step
    CLC : RTS
.step
  LDA.l CsDir_WalkAct : TAX
  LDA.l CsDir_Actors, X
  CMP.b #!CsSlot_None : BNE + : JMP .walk_abort : +
  CMP.b #!CsSlot_Link : BNE + : JMP .walk_link : +
  TAX

  ; Sprite X step
  LDA.l CsDir_WalkDx : BEQ .spr_y
  BMI .spr_x_neg
    DEC : STA.l CsDir_WalkDx
    INC.w SprX, X : BNE .spr_y
    INC.w SprXH, X : BRA .spr_y
.spr_x_neg
    INC : STA.l CsDir_WalkDx
    LDA.w SprX, X : BNE + : DEC.w SprXH, X : +
    DEC.w SprX, X
.spr_y
  LDA.l CsDir_WalkDy : BEQ .chk_done
  BMI .spr_y_neg
    DEC : STA.l CsDir_WalkDy
    INC.w SprY, X : BNE .chk_done
    INC.w SprYH, X : BRA .chk_done
.spr_y_neg
    INC : STA.l CsDir_WalkDy
    LDA.w SprY, X : BNE + : DEC.w SprYH, X : +
    DEC.w SprY, X
.chk_done
  LDA.l CsDir_WalkDx : ORA.l CsDir_WalkDy : BNE .not_done
    SEC : RTS
.not_done
  CLC : RTS

.walk_link
  LDA.l CsDir_WalkDx : BEQ .lnk_y
  BMI .lnk_x_neg
    DEC : STA.l CsDir_WalkDx
    REP #$20 : INC.b $22 : SEP #$20
    LDA.b #$06 : STA.b $2F : BRA .lnk_y
.lnk_x_neg
    INC : STA.l CsDir_WalkDx
    REP #$20 : DEC.b $22 : SEP #$20
    LDA.b #$04 : STA.b $2F
.lnk_y
  LDA.l CsDir_WalkDy : BEQ .chk_done
  BMI .lnk_y_neg
    DEC : STA.l CsDir_WalkDy
    REP #$20 : INC.b $20 : SEP #$20
    LDA.b #$02 : STA.b $2F : BRA .chk_done
.lnk_y_neg
    INC : STA.l CsDir_WalkDy
    REP #$20 : DEC.b $20 : SEP #$20
    LDA.b #$00 : STA.b $2F : BRA .chk_done

.walk_abort
  LDA.b #$00 : STA.l CsDir_WalkDx : STA.l CsDir_WalkDy
  SEC : RTS
}

; Parabolic 16-frame hop (or rising departure arc). Out: C=1 when done.
CsDir_TickHop:
{
  LDA.l CsDir_HopTmr : BNE .tick
    SEC : RTS
.tick
  DEC : STA.l CsDir_HopTmr
  TAY
  LDA.l CsDir_HopAct : TAX
  LDA.l CsDir_Actors, X
  CMP.b #!CsSlot_None : BEQ .hop_done
  CMP.b #!CsSlot_Link : BEQ .hop_link
  TAX

  LDA.l CsDir_HopScale
  CMP.b #$02 : BEQ .hop_rise
  CMP.b #$01 : BEQ .hop_high
    PHX : TYX : LDA.l CsDir_HopArc8, X : PLX : STA.w SprHeight, X
    BRA .hop_chk
.hop_high
  PHX : TYX : LDA.l CsDir_HopArc14, X : PLX : STA.w SprHeight, X
  BRA .hop_chk
.hop_rise
  ; Rising departure: monotonically lift SprHeight upward by 2 px/f
  LDA.w SprHeight, X : CLC : ADC.b #$02 : STA.w SprHeight, X
  BRA .hop_chk

.hop_link
  TYX : LDA.l CsDir_HopArc8, X : STA.b $24
.hop_chk
  LDA.l CsDir_HopTmr : BNE .hop_more
    LDA.l CsDir_HopScale : CMP.b #$02 : BEQ .hop_done
      ; Ensure grounded at 0 on landing
      LDA.l CsDir_HopAct : TAX
      LDA.l CsDir_Actors, X
      CMP.b #!CsSlot_Link : BNE .clr_spr_h
        STZ.b $24 : BRA .hop_done
    .clr_spr_h
      TAX : STZ.w SprHeight, X
.hop_done
  SEC : RTS
.hop_more
  CLC : RTS
}

; -----------------------------------------------------------------------------
; CsDir_RenderOam
; Post-Ancilla OAM renderer for active floating emotes (2 slots max, 2-3 OAM
; tiles each). Called from GustJar_LinkPoseOamHook (Items/gust_jar.asm).
; Entry: M=8, X=8, DBR=$0D. Fast-exits in ~8 cycles when no emotes active.
; Exit:  Preserves $00..$0F, DBR, M=8, X=8.
; -----------------------------------------------------------------------------
CsDir_RenderOam:
{
  LDA.l CsDir_EmoteAny : BNE .draw
    RTL
.draw
  PHB
  REP #$20
  LDA.b $00 : PHA : LDA.b $02 : PHA : LDA.b $04 : PHA : LDA.b $06 : PHA
  LDA.b $08 : PHA : LDA.b $0A : PHA : LDA.b $0C : PHA : LDA.b $0E : PHA
  SEP #$30 : PEA $0000 : PLB : PLB

  LDA.b $11 : BNE .exit
  LDA.b $10 : CMP.b #$07 : BEQ .mod_ok
  CMP.b #$09 : BNE .exit
.mod_ok
  LDX.b #$00 : JSR CsDir_DrawOneEmote
  LDX.b #$08 : JSR CsDir_DrawOneEmote

.exit
  REP #$20
  PLA : STA.b $0E : PLA : STA.b $0C : PLA : STA.b $0A : PLA : STA.b $08
  PLA : STA.b $06 : PLA : STA.b $04 : PLA : STA.b $02 : PLA : STA.b $00
  SEP #$20 : PLB
  RTL
}

; Draws emote slot at X (0 or 8). DBR=$00, M=8, X=8.
CsDir_DrawOneEmote:
{
  LDA.l CsDir_Emote0+0, X : BNE .active
    RTS
.active
  STA.b $0C                           ; $0C = emote type (1..4)
  LDA.l CsDir_Emote0+1, X : STA.b $0D ; $0D = remaining timer
  ; Gentle blink on final 6 frames
  CMP.b #$07 : BCS .vis
    AND.b #$01 : BNE .vis
      RTS
.vis
  LDA.l CsDir_Emote0+2, X : SEC : SBC.b $0D : STA.b $0E ; $0E = elapsed frames

  ; Resolve anchor world X ($08) and world Y ($0A) above actor's head
  LDA.l CsDir_Emote0+3, X
  CMP.b #!CsSlot_Link : BEQ .anchor_link
  CMP.b #$10 : BCC .anchor_spr
    RTS

.anchor_link
  REP #$20
  LDA.b $22 : CLC : ADC.w #$0004 : STA.b $08
  LDA.b $20 : SEC : SBC.w #$0010 : STA.b $0A
  SEP #$20
  BRA .have_anchor

.anchor_spr
  PHX : TAX
  LDA.w SprState, X : BNE .spr_alive
    PLX : RTS
.spr_alive
  LDA.w SprX, X  : STA.b $08
  LDA.w SprXH, X : STA.b $09
  LDA.w SprY, X  : STA.b $0A
  LDA.w SprYH, X : STA.b $0B
  LDA.w SprHeight, X : STA.b $04 : STZ.b $05
  PLX
  REP #$20
  LDA.b $08 : CLC : ADC.w #$0004 : STA.b $08
  LDA.b $0A : SEC : SBC.b $04 : SEC : SBC.w #$0012 : STA.b $0A
  SEP #$20

.have_anchor
  ; Allocate 3 OAM slots ($0C bytes) from Region C
  PHX
  LDA.b #$0C : JSL !CsDir_OamAllocC
  LDY.b #$00 : LDX.b #$00

  ; Spring pop-in lift (first 8 frames rise 6px -> settle)
  LDA.b $0E : CMP.b #$08 : BCS .settled
    TAX : LDA.l CsDir_PopLift, X : BRA .apply_lift
.settled
  LDA.b $1A : LSR #3 : AND.b #$01 ; subtle 1px idle bob
.apply_lift
  STA.b $04 : STZ.b $05
  REP #$20
  LDA.b $0A : SEC : SBC.b $04 : STA.b $0A
  SEP #$20

  LDY.b #$00 : LDX.b #$00
  LDA.b $0C
  CMP.b #!CsEmote_Exclaim : BEQ .draw_exclaim
  CMP.b #!CsEmote_Note    : BEQ .draw_note
  CMP.b #!CsEmote_Sparkle : BEQ .draw_sparkle
    JMP .draw_sweat

.draw_exclaim
  ; Top gold burst ($8D) + lower dot ($B7) forming crisp '!' pop
  REP #$20
  LDA.b $08 : STA.b $00
  LDA.b $0A : SEC : SBC.w #$0006 : STA.b $02
  SEP #$20
  LDA.b #$34 : STA.b $06 ; Pal 2 gold
  LDA.b #$8D : JSR CsDir_EmitWorld8
  REP #$20
  LDA.b $08 : STA.b $00
  LDA.b $0A : STA.b $02
  SEP #$20
  LDA.b #$34 : STA.b $06
  LDA.b #$B7 : JSR CsDir_EmitWorld8
  PLX : RTS

.draw_note
  ; Two rising alternating cyan/gold sparkles swaying left & right
  LDA.b $0E : LSR #2 : CMP.b #$0A : BCC + : LDA.b #$09 : +
  STA.b $04 : STZ.b $05
  REP #$20
  LDA.b $08 : SEC : SBC.w #$0004 : STA.b $00
  LDA.b $0A : SEC : SBC.b $04 : STA.b $02
  SEP #$20
  LDA.b #$32 : STA.b $06 ; Pal 1 cyan
  LDA.b #$8D : JSR CsDir_EmitWorld8
  REP #$20
  LDA.b $08 : CLC : ADC.w #$0006 : STA.b $00
  LDA.b $0A : SEC : SBC.b $04 : SEC : SBC.w #$0004 : STA.b $02
  SEP #$20
  LDA.b #$34 : STA.b $06 ; Pal 2 gold
  LDA.b #$B7 : JSR CsDir_EmitWorld8
  PLX : RTS

.draw_sparkle
  ; 3-point twinkling aura orbiting above actor
  LDA.b $1A : LSR #2 : AND.b #$07 : STA.b $07
  LDA.b #$00 : STA.b $0F
.sp_loop
  PHX
  LDA.b $07 : CLC : ADC.b $0F : ADC.b $0F : ADC.b $0F : AND.b #$07 : TAX
  LDA.l CsDir_OrbitDx, X : JSR CsDir_SignExt16 : CLC : ADC.b $08 : STA.b $00
  SEP #$20
  LDA.l CsDir_OrbitDy, X : JSR CsDir_SignExt16 : CLC : ADC.b $0A : STA.b $02
  SEP #$20
  PLX
  LDA.b $0F : EOR.b $1A : AND.b #$01 : BEQ .sp_p2
    LDA.b #$32 : STA.b $06 : LDA.b #$B7 : BRA .sp_emit
.sp_p2
  LDA.b #$34 : STA.b $06 : LDA.b #$8D
.sp_emit
  JSR CsDir_EmitWorld8
  INC.b $0F : LDA.b $0F : CMP.b #$03 : BCC .sp_loop
  PLX : RTS

.draw_sweat
  ; Side startle drop drifting down-right
  LDA.b $0E : LSR #2 : CMP.b #$08 : BCC + : LDA.b #$07 : +
  STA.b $04 : STZ.b $05
  REP #$20
  LDA.b $08 : CLC : ADC.w #$0008 : STA.b $00
  LDA.b $0A : CLC : ADC.b $04 : STA.b $02
  SEP #$20
  LDA.b #$32 : STA.b $06
  LDA.b #$B7 : JSR CsDir_EmitWorld8
  PLX : RTS
}

; Sign-extend 8-bit A -> 16-bit A (exits M=16!)
CsDir_SignExt16:
{
  REP #$20
  AND.w #$00FF
  BIT.w #$0080 : BEQ .pos
    ORA.w #$FF00
.pos
  RTS
}

; Emit one 8x8 OAM sprite at world ($00, $02), char A, props $06.
; Advances Y (+4) and X (+1). DBR=$00, M=8, X=8.
CsDir_EmitWorld8:
{
  PHA
  REP #$20
  LDA.b $00 : SEC : SBC.b $E2 : STA.b $00
  LDA.b $02 : SEC : SBC.b $E8 : STA.b $02
  LDA.b $00 : CLC : ADC.w #$0008 : CMP.w #$0108 : BCS .off
  LDA.b $02 : CLC : ADC.w #$0008 : CMP.w #$00F0 : BCS .off
  SEP #$20
  LDA.b $00 : STA.b ($90), Y : INY
  LDA.b $02 : STA.b ($90), Y : INY
  PLA : STA.b ($90), Y : INY
  LDA.b $06 : STA.b ($90), Y : INY
  ; Write ext OAM high-X bit into ($92), X (preserve Y = main OAM offset)
  PHY
  TXY
  LDA.b $01 : AND.b #$01 : STA.b ($92), Y
  PLY
  INX
  RTS
.off
  SEP #$20
  PLA
  INY : INY : INY : INY
  INX
  RTS
}

; =============================================================================
; Lookup Tables (Bank $78)
; =============================================================================
CsDir_DirMapLoomi:
  ; Sprite_DirectionToFacePlayer Y (0:R, 1:L, 2:D, 3:U) -> 0:D, 1:U, 2:R, 3:L
  db $02, $03, $00, $01

CsDir_DirFromLink:
  ; Link dir >> 1 (0:U, 1:D, 2:L, 3:R) -> 0:D, 1:U, 2:R, 3:L
  db $01, $00, $03, $02

CsDir_HopArc8:
  ; 16-frame smooth 8px parabolic bounce (indexed by HopTmr 15..0)
  db 0, 2, 4, 6, 7, 8, 8, 8, 8, 7, 6, 4, 3, 2, 1, 0

CsDir_HopArc14:
  ; 16-frame expressive 14px high hop
  db 0, 3, 6, 9, 11, 13, 14, 14, 14, 13, 11, 9, 6, 4, 2, 0

CsDir_PopLift:
  db 1, 3, 5, 6, 6, 5, 4, 3

CsDir_OrbitDx:
  db 9, 6, 0, -6, -9, -6, 0, 6

CsDir_OrbitDy:
  db 0, 5, 7, 5, 0, -5, -7, -5

CsDir_Bank78End:
print "CutsceneDirector Bank $78 end PC: ", pc, " (", dec(CsDir_Bank78End-CsDir_Bank78Start), " B, ", dec($790000-CsDir_Bank78End), " B free)"
assert pc() <= $790000, "Core/Cutscene/director.asm exceeded Bank $78 tail ($78F700..$78FFFF)"
pullpc

; =========================================================
; D7 (Dragon Ship) crystal ceremony — Farore takes the maiden's place
;
; Hooks only the D7 paths of sprite $AB ($040C == $18); the Sky gateways
; (sky_d8_award.asm) at $1ECD8B/$1ECE1B/$1ECECE are left as they are. The
; vanilla stage machine (crystal growth, emerge, PaletteFilter_SP5F fade-in,
; speech, exit) is kept; only her graphics, palette and speech change:
; - Spawn: sheet $55 (Farore) is decoded into the upload buffer for sprite
;   slot 3 and her aux1 colors go to the OBJ5 target buffer. No follower
;   graphics (vanilla Zelda), $7EF3CC ends 0 as in vanilla.
; - Upload: the buffer goes to VRAM one $200-byte chunk per frame.
; - Draw: from stage 3 her front frame (HyruleDream frame 10).
; - Speech: one placeholder message, then stage 8 (KickOutOfDungeon).
; Progression is not set here: KydrogBoss_D7CrystalCommit ($08CC48) raises
; GameState when the crystal is collected, before Module07_18.
; CI seeds the readN() guards below (.github/workflows/test-rom.yml), so
; they use literal addresses only.
; =========================================================

!D7Farore_Sheet = $55     ; Farore sprite sheet (dream scenes)
!D7Farore_Aux1  = $03     ; !DW_FaroreAux1: OBJ5 colors 1-7
!D7Farore_Msg   = $0138   ; temporary rescue text until scawful's line lands
!D7Farore_DepartFrames = $30 ; Stage 7 warp-together pause/shimmer frames
!D7Farore_BeatIdx   = SprMiscE ; multi-beat dialogue cursor ($0EB0,X)
!D7Farore_DepartTmr = SprMiscF ; Stage 7 departure countdown ($0EC0,X)
!D7Farore_LiftY     = SprMiscG ; upward hover lift during Stage 7 ($0ED0,X)
D7Farore_Bank00RTL = $00E33A ; RTL (end of InitializeTilesets)

assert read1($00E33A) == $6B, "Bank $00 RTL trampoline moved"
assert read1($00E772) == $B9 || read1($00E772) == $5C || read1($00E772) == $22, "Decompress_sprite_arbitrary moved"
assert read2($00DFB8) == $0C84, "Do3To4Low16Bit moved"
assert read1($00DEFF) == $AE, "Graphics_IncrementalVRAMUpload moved"
assert read2($1BECC5) == $31C2, "Palettes_Load_SpriteAux1 moved"

pushpc

; CrystalCutscene_SpawnMaiden, D7 branch: LDA.b #$09 : STA.w $0F50,Y
assert read4($1ECD92) == $509909A9, "Maiden D7 palette override moved"
assert read1($1ECD96) == $0F, "Maiden D7 palette override moved"
assert read2($1ECDAD) == $289C, "Maiden offset setup moved"
org $1ECD92 : JML D7Farore_Spawn ; @hook module=Dungeons name=D7Farore_Spawn kind=jml target=D7Farore_Spawn expected_m=8 expected_x=8 expected_exit_m=8 expected_exit_x=8 protected_size=5
NOP
assert pc() == $1ECD97

; Sprite_AB_CrystalMaiden entry: REP #$20 : LDA.w $0FD8
assert read4($1ECE03) == $D8AD20C2, "Maiden entry moved"
assert read1($1ECE07) == $0F, "Maiden entry moved"
assert read1($1ECE08) == $38, "Maiden entry SEC moved"
org $1ECE03 : JML D7Farore_Upload ; @hook module=Dungeons name=D7Farore_Upload kind=jml target=D7Farore_Upload expected_m=8 expected_x=8 expected_exit_m=16 expected_exit_x=8 protected_size=5
NOP
assert pc() == $1ECE08

; Sprite_AB_CrystalMaiden visible draw: JSL SpriteDraw_Maiden ($0DCE5F)
assert read4($1ECE22) == $0DCE5F22, "Maiden draw call moved"
org $1ECE22 : JSL D7Farore_Draw ; @hook module=Dungeons name=D7Farore_Draw kind=jsl target=D7Farore_Draw expected_m=8 expected_x=8 expected_exit_m=8 expected_exit_x=8 protected_size=4
assert pc() == $1ECE26

; CrystalMaiden_GiveSpeech, D7 (Y == $0E) branch: LDA.l $7EF37A
assert read4($1ECEEB) == $7EF37AAF, "Maiden D7 speech branch moved"
assert read1($1ECF07) == $AF, "Maiden speech MapIcon tail moved"
org $1ECEEB : JML D7Farore_Speech ; @hook module=Dungeons name=D7Farore_Speech kind=jml target=D7Farore_Speech expected_m=8 expected_x=8 expected_exit_m=8 expected_exit_x=8 protected_size=4
assert pc() == $1ECEEF

; CrystalMaiden_GoodLuckKid ($0D80 == 7): D7 Stage 7 warp-together beat
assert read4($1ECF24) == $F01CE8AD, "Maiden stage 7 gate moved"
assert read1($1ECF28) == $06, "Maiden stage 7 branch offset moved"
org $1ECF24 : JML D7Farore_Stage7Gate ; @hook module=Dungeons name=D7Farore_Stage7Gate kind=jml target=D7Farore_Stage7Gate expected_m=8 expected_x=8 expected_exit_m=8 expected_exit_x=8 protected_size=5
NOP
assert pc() == $1ECF29

; ParseText_SetWindowType ($0EC65D): force bordered window ($1CD4=0) for D7 Farore rescue msg ($0138)
assert read4($0EC65D) == $D48D04B7, "ParseText_SetWindowType moved"
assert read1($0EC661) == $1C, "ParseText_SetWindowType STA moved"
assert read1($0EC662) == $C8, "ParseText_SetWindowType INY moved"
org $0EC65D : JML D7Farore_WindowType ; @hook module=Dungeons name=D7Farore_WindowType kind=jml target=D7Farore_WindowType expected_m=8 expected_x=16 expected_exit_m=8 expected_exit_x=16 protected_size=5
NOP
assert pc() == $0EC662

pullpc

; Expanded Bank $2E body ($2EB000-$2EB3FF; WRAM-mirroring < $40, 4.6 KiB clear after menu.asm)
; Frees Bank $2C bytes while allowing PHB : PHK : PLB safely for deferred OAM draws.
pushpc
org $2EB000

; Entry $1ECD92 (D7 only), M=8 X=8, Y = maiden slot, X kept.
; The maiden's $0F50 stays $0B (palette 5, name table 1): the vanilla D7
; override to $09 is skipped.
; Exit: $1ECDAD (maiden scroll offsets), X/Y as on entry.
D7Farore_Spawn:
{
  PHX : PHY
  PHB
  LDA.b #$00 : PHA : PLB
  ; Decompress_sprite_arbitrary ($00E772, RTS): sheet Y -> $7E7800.
  STZ.b $00
  LDA.b #$78 : STA.b $01
  LDA.b #$7E : STA.b $02
  LDY.b #!D7Farore_Sheet
  PHK : PEA.w .decoded-1
  PEA.w D7Farore_Bank00RTL-1
  JML $00E772
  .decoded
  ; Do3To4Low16Bit ($00DFB8, RTS): 64 tiles, plane 3 = 0, into the upload
  ; buffer for slot 3 ($7F1800 = chunks $0C-$0F).
  LDA.b #$7E : STA.b $02 : STA.b $05
  REP #$31
  LDA.w #$7800 : LDX.w #$1800 : LDY.w #$0040
  PHK : PEA.w .converted-1
  PEA.w D7Farore_Bank00RTL-1
  JML $00DFB8
  .converted
  SEP #$30
  ; Palettes_Load_SpriteAux1 reads $0AAD and writes the OBJ5 target buffer;
  ; CrystalMaiden_DelaySpeech fades it in.
  LDA.w $0AAD : PHA
  LDA.b #!D7Farore_Aux1 : STA.w $0AAD
  JSL $1BECC5
  PLA : STA.w $0AAD
  PLB
  LDA.b #$0C : STA.w $0412
  LDA.b #!D7Farore_Sheet : STA.l LASTSPRSET3
  LDA.b #$00 : STA.l $7EF3CC
  PLY : PLX
  ; Clear D7 multi-beat & Stage 7 departure state on newly spawned maiden slot Y.
  LDA.b #$00
  STA.w !D7Farore_BeatIdx, Y
  STA.w !D7Farore_DepartTmr, Y
  STA.w !D7Farore_LiftY, Y
  STA.w SprHeight, Y
  JML $1ECDAD
}

; Entry $1ECE03 (every maiden frame), M=8 X=8, X = maiden slot.
; NMI sends the $19 chunk with VMADDH only, so no chunk is queued while a
; HUD ($16) or tilemap ($14) upload is pending.
; Exit: $1ECE08 with M=16 and A = $0FD8, as the replaced code leaves them.
D7Farore_Upload:
{
  LDA.w $040C : CMP.b #$18 : BNE .done
  LDA.w $0412 : CMP.b #$10 : BCS .done
  LDA.b $16 : ORA.b $14 : BNE .done
    PHX
    JSL $00DEFF ; Graphics_IncrementalVRAMUpload
    PLX
  .done
  REP #$20
  LDA.w $0FD8
  JML $1ECE08
}

; JSL from $1ECE22 (stage >= 3), M=8 X=8, X = maiden slot, $0FD8/$0FDA
; already moved by the crystal backdrop offsets ($0422/$0424).
; Other dungeons: vanilla SpriteDraw_Maiden. Returns with RTL.
D7Farore_Draw:
{
  LDA.w $040C : CMP.b #$18 : BEQ .farore
    JML $0DCE5F ; SpriteDraw_Maiden
  .farore
  PHB : PHK : PLB
  PHX

  ; Animate idle bob ($0E90), speech gesture ($0D80==5 & $11!=0), Stage 7 shimmer ($0D80==7).
  LDA.w $0D80, X
  CMP.b #$07 : BNE .not_departure
    LDA.w $0E90, X : AND.b #$04 : BEQ .shimmer_a
      LDY.b #10
      BRA .have_pose
    .shimmer_a
    LDY.b #8
    BRA .have_pose

  .not_departure
  CMP.b #$05 : BNE .idle_bob
  LDA.b $11 : BEQ .idle_bob
    LDA.w $0E90, X : AND.b #$10 : BEQ .idle_bob
      LDY.b #6
      BRA .have_pose

  .idle_bob
  LDA.w $0E90, X : LSR #3 : AND.b #$03
  CMP.b #$01 : BEQ .bob_up
  CMP.b #$03 : BEQ .bob_dn
    LDY.b #0
    BRA .have_pose
  .bob_up
  LDY.b #2
  BRA .have_pose
  .bob_dn
  LDY.b #4

  .have_pose
  REP #$20
  LDA.w D7Farore_PoseTable, Y : STA.b $08
  LDA.w #$0002 : STA.b $06
  SEP #$30

  LDA.w !D7Farore_LiftY, X : STA.w SprHeight, X
  JSL $05DF75 ; SpriteDraw_Tabulated_player_deferred (uses $0FDA - SprHeight,X)
  PLX
  PLB
  RTL
}

D7Farore_PoseTable:
  dw D7Farore_Oam_Idle0
  dw D7Farore_Oam_IdleUp
  dw D7Farore_Oam_IdleDn
  dw D7Farore_Oam_Speak
  dw D7Farore_Oam_ShimmerA
  dw D7Farore_Oam_ShimmerB

; HyruleDream Sheet $55 frames (props EOR $0F50 ($0B): keep bit 0 = 0 so nametable 1 stays $0B).
D7Farore_Oam_Idle0:
  dw 0, -8 : db $E8, $00, $00, $02
  dw 0,  4 : db $EA, $00, $00, $02

D7Farore_Oam_IdleUp:
  dw 0, -9 : db $E8, $00, $00, $02
  dw 0,  3 : db $EA, $00, $00, $02

D7Farore_Oam_IdleDn:
  dw 0, -7 : db $E8, $00, $00, $02
  dw 0,  5 : db $EA, $00, $00, $02

D7Farore_Oam_Speak:
  dw 0, -8 : db $CA, $00, $00, $02
  dw 0,  4 : db $EC, $00, $00, $02

D7Farore_Oam_ShimmerA:
  dw 0, -9 : db $E8, $00, $00, $02
  dw 0,  3 : db $EA, $00, $00, $02

D7Farore_Oam_ShimmerB:
  dw 0, -9 : db $CA, $02, $00, $02
  dw 0,  3 : db $EC, $02, $00, $02

; Multi-beat D7 rescue table ($FFFF terminates without an empty box).
; Keeps strictly !D7Farore_Msg ($0138) until scawful lands canon beats.
D7Farore_BeatMsgTable:
  dw !D7Farore_Msg
  dw $FFFF

; Entry $1ECEEB (stage 5, D7 only), M=8 X=8, X = maiden slot.
; Steps D7Farore_BeatMsgTable; on $FFFF arms Stage 7 DepartureBeat ($0D80 = 7).
D7Farore_Speech:
{
  PHB : PHK : PLB
  LDA.w !D7Farore_BeatIdx, X
  ASL A
  TAY
  REP #$20
  LDA.w D7Farore_BeatMsgTable, Y
  CMP.w #$FFFF : BEQ .all_beats_done
    PHA
    SEP #$20
    INC.w !D7Farore_BeatIdx, X
    PLA
    PLY
    PLB
    JSL $05E219 ; Sprite_ShowMessageUnconditional
    JML $1ECF17 ; RTS (stay at stage 5 while $11 != 0)

  .all_beats_done
  SEP #$20
  LDA.b #$07 : STA.w $0D80, X
  LDA.b #!D7Farore_DepartFrames : STA.w !D7Farore_DepartTmr, X
  STZ.w !D7Farore_LiftY, X
  LDA.b #$2A : STA.w $012F
  PLB
  JML $1ECF07 ; vanilla all-crystals MapIcon tail, RTS
}

; Entry $1ECF24 (stage 7, CrystalMaiden_GoodLuckKid), M=8 X=8, X = maiden slot.
; Non-D7 preserves vanilla Yes/No & GoodLuckKid flow; D7 runs a 48-frame
; sparkle/lift departure beat before advancing to stage 8 (KickOutOfDungeon).
D7Farore_Stage7Gate:
{
  LDA.w $040C : CMP.b #$18 : BEQ .d7_departure
    LDA.w $1CE8 : BEQ .vanilla_clear
      JML $1ECF29
    .vanilla_clear
    JML $1ECF2F

  .d7_departure
  LDA.w !D7Farore_DepartTmr, X : BNE .counting
    LDA.b #$08 : STA.w $0D80, X
    JML $1ECF3A ; RTS

  .counting
  DEC A
  STA.w !D7Farore_DepartTmr, X
  AND.b #$03 : BNE .no_lift
    INC.w !D7Farore_LiftY, X
  .no_lift
  LDA.w !D7Farore_DepartTmr, X
  AND.b #$07 : BNE .skip_sparkle
    JSR D7Farore_SpawnDepartureSparkle
  .skip_sparkle
  JML $1ECF3A ; RTS
}

; Spawn Ancilla $3C sparkle alternating between Link ($20/$22) and lifted Farore (SprY-LiftY, SprX).
; Entry/exit: M=8 X=8, preserves X and DB.
D7Farore_SpawnDepartureSparkle:
{
  PHB : PHK : PLB
  LDA.w !D7Farore_DepartTmr, X : AND.b #$08 : BNE .at_link
    SEC
    LDA.w SprY, X : SBC.w !D7Farore_LiftY, X : STA.b $00
    LDA.w SprYH, X : SBC.b #$00 : STA.b $01
    LDA.w SprX, X : STA.b $02
    LDA.w SprXH, X : STA.b $03
    BRA .alloc
  .at_link
    LDA.b $20 : STA.b $00
    LDA.b $21 : STA.b $01
    LDA.b $22 : STA.b $02
    LDA.b $23 : STA.b $03
  .alloc
  LDY.b #$09
  .find_slot
  LDA.w $0C4A, Y : BEQ .found
    DEY : BPL .find_slot
    PLB
    RTS
  .found
  LDA.b #$3C : STA.w $0C4A, Y
  LDA.b $EE : STA.w $0C7C, Y
  LDA.b #$00 : STA.w $0C5E, Y
  LDA.b #$04 : STA.w $0C68, Y
  LDA.b $00 : STA.w $0BFA, Y
  LDA.b $01 : STA.w $0C0E, Y
  LDA.b $02 : STA.w $0C04, Y
  LDA.b $03 : STA.w $0C18, Y
  PLB
  RTS
}

; Entry $0EC65D (ParseText_SetWindowType), M=8 X=16, Y = $1CDD + 1.
; Forces bordered message box ($1CD4 = $00) for D7 Farore rescue ($040C == $18, $1CF0 == !D7Farore_Msg)
; without modifying canon message bytes in ROM. Other dungeons/messages preserve [W:xx] verbatim.
; Exit: $0EC662 with M=8 X=16, Y preserved.
D7Farore_WindowType:
{
  LDA.b [$04], Y
  PHA
  LDA.l $7E040C : CMP.b #$18 : BNE .vanilla
  LDA.l $7E1CF1 : CMP.b #(!D7Farore_Msg>>8) : BNE .vanilla
  LDA.l $7E1CF0 : CMP.b #(!D7Farore_Msg&$FF) : BNE .vanilla
    PLA
    LDA.b #$00
    BRA .store
  .vanilla
  PLA
  .store
  STA.l $7E1CD4
  JML $0EC662
}

assert pc() <= $2EB400
pullpc

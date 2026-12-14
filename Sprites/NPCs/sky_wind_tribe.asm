; =============================================================================
; The Wind Tribe — Sky Islands & Temple Interior NPCs
;
; SPRITE ID:            Sprite_WindTribe ($3E — 0 vanilla OW/UW/ASM conflicts)
; GRAPHICS SHEET:       OOSG v1 Global $F8 (spr-rel $85), Worlds [2, 3], Slot 2 ($80-$BF)
;                       Source: Data/graphics/sprites/gF8_wind_tribe.{txt, _editable.png}
; SPRITESETS:           OW $3F ($84+$85 Wind Tribe Island), OW $3E ($86/$8D/$8E),
;                       UW $7B (hdr $3B — Wind Tribe Temple Interior Room $00F7!)
; PALETTE:              Universal LW SP4 ($08, attr $29/$69) — 100% identical Outdoors
;                       (Day/Night) and Indoors (Room $00F7), 0 B custom palette DMA!
;
; SUBTYPES (SprSubtype, X — auto-assigned from area/coords in _Prep if 0):
;   $00 : Elder Gregal    (D/U/R/L, 2 OAM tiles + shadow)
;   $01 : Maiden Hailey   (D/U/R/L, 2 OAM tiles + shadow)
;   $02 : Matriarch Siroc (Front/Mirrored w/ wooden sage staff, 5 OAM tiles + shadow)
;   $03 : Sky Scholar     (D/U, 3 OAM tiles + shadow — reuses Hailey's cloak blocks!)
;
; OAM BUDGET:
;   !NbrTiles = $05 (6 OAM slots max: 5 sprite tiles for Matriarch Siroc + 1 shadow)
; =============================================================================

!SPRID              = Sprite_WindTribe
!WIND_TRIBE_NMI_UPLOAD = 1
!NbrTiles           = 05  ; Zero-based: max 5 tiles (Siroc) + 1 shadow = 6 OAM slots
!Harmless           = 01
!HVelocity          = 00
!Health             = 00
!Damage             = 00
!DeathAnimation     = 00
!ImperviousAll      = 01
!SmallShadow        = 00
!Shadow             = 01
!Palette            = 04  ; Universal LW SP4 ($08)
!Hitbox             = 02
!Persist            = 01  ; Keep NW Dais NPCs alive in tall 2-quadrant Room $00F7 & Wide $84+$85
!Statis             = 00
!CollisionLayer     = 00
!CanFall            = 00
!DeflectArrow       = 00
!WaterSprite        = 00
!Blockable          = 00
!Prize              = 00
!Sound              = 00
!Interaction        = 00
!Statue             = 00
!DeflectProjectiles = 00
!ImperviousArrow    = 01
!ImpervSwordHammer  = 01
!Boss               = 00

%Set_Sprite_Properties(Sprite_WindTribe_Prep, Sprite_WindTribe_Long)

; Returns Carry SET if current screen/room is an authorized Sky/Temple Wind Tribe location.
Sprite_WindTribe_IsAllowedLocation:
{
  LDA.b INDOORS : BNE .check_uw
    LDA.b OWSCR
    CMP.b #$84 : BCC .no
    CMP.b #$88 : BCC .yes        ; $84..$87 Upper Sky
    CMP.b #$8C : BCC .no
    CMP.b #$90 : BCC .yes        ; $8C..$8F Lower Sky
    BRA .no
  .check_uw
    REP #$20
    LDA.b $A0
    CMP.w #$00F7 : BEQ .yes16    ; Wind Tribe Temple 1F Sanctuary
    CMP.w #$0065 : BEQ .yes16    ; Optional Wind Tribe 2F Observatory
    CMP.w #$013F : BEQ .yes16    ; Wind Tribe 4F Rescue Peak
    CMP.w #$0129 : BCC .no16
    CMP.w #$012E : BCC .yes16    ; OOSR Sky Interiors
  .no16
    SEP #$20
  .no
    CLC : RTS
  .yes16
    SEP #$20
  .yes
    SEC : RTS
}

Sprite_WindTribe_Prep:
{
  PHB : PHK : PLB
  JSR Sprite_WindTribe_IsAllowedLocation : BCS .allowed
    STZ.w SprState, X
    PLB : RTL

  .allowed
  JSL WindTribe_EnsureVramLoaded
  ; If SprSubtype was already set nonzero (e.g. UW b0/b1 subtype or test), honor it.
  LDA.w SprSubtype, X : BEQ +
    JMP .have_subtype
  +

  LDA.b INDOORS : BNE .resolve_uw

  ; Wide 2x1 ($84+$85): $84 is col 4 (SprXH=$08/$09 -> &3 = 0/1 -> x=0..31),
  ; $85 is col 5 (SprXH=$0A/$0B -> &3 = 2/3 -> x=32..63)!
  LDA.w SprXH, X : AND.b #$03 : ASL #4 : STA.b $00
  LDA.w SprX, X  : LSR #4 : ORA.b $00 : STA.b $00
  LDA.w SprYH, X : AND.b #$01 : ASL #4 : STA.b $01
  LDA.w SprY, X  : LSR #4 : ORA.b $01 : STA.b $01

  LDY.b #$00
  .scan_ow
    LDA.w .roster_84_85, Y : CMP.b #$FF : BEQ .fallback_hash
    CMP.b $00 : BNE .next_ow
    LDA.w .roster_84_85+1, Y : CMP.b $01 : BNE .next_ow
      LDA.w .roster_84_85+2, Y : BRA .store_sub
  .next_ow
    INY : INY : INY
    BRA .scan_ow

  .resolve_uw
  ; Room $00F7 (512x512 -> local_x 0..31, local_y 0..31)
  LDA.w SprXH, X : AND.b #$01 : ASL #4 : STA.b $00
  LDA.w SprX, X  : LSR #4 : ORA.b $00 : STA.b $00
  LDA.w SprYH, X : AND.b #$01 : ASL #4 : STA.b $01
  LDA.w SprY, X  : LSR #4 : ORA.b $01 : STA.b $01

  LDY.b #$00
  .scan_uw
    LDA.w .roster_room_f7, Y : CMP.b #$FF : BEQ .fallback_hash
    CMP.b $00 : BNE .next_uw
    LDA.w .roster_room_f7+1, Y : CMP.b $01 : BNE .next_uw
      LDA.w .roster_room_f7+2, Y : BRA .store_sub
  .next_uw
    INY : INY : INY
    BRA .scan_uw

  .fallback_hash
  LDA.b $00 : CLC : ADC.b $01 : AND.b #$03

  .store_sub
  STA.w SprSubtype, X

  .have_subtype
  LDA.w SprSubtype, X : CMP.b #$04 : BCC +
    LDA.b #$00 : STA.w SprSubtype, X
  +
  STZ.w SprAction, X                     ; Facing: 0=Down, 1=Up, 2=Right, 3=Left
  STZ.w SprFrame, X
  PLB
  RTL

  .roster_84_85 ; (parent_x [0..63], local_y [0..31], subtype) on Wide $84+$85
  db 15, 10, $00 ; $84 (15,10) Basin Lorekeeper (Elder Gregal)
  db 12, 13, $03 ; $84 (12,13) Wind Basin Scholar
  db 19, 16, $01 ; $84 (19,16) Basin Attendant (Maiden Hailey)
  db 47, 13, $01 ; $85 (15,13) Temple Greeter (Maiden Hailey)
  db 54, 13, $00 ; $85 (22,13) Wind Tribe Elder (Gregal)
  db 48, 20, $02 ; $85 (16,20) South Bridge Sentinel (Matriarch Siroc)
  db $FF

  .roster_room_f7 ; (uw_x [0..31], uw_y [0..31], subtype) inside Room $00F7 Wind Tribe Temple 1F
  db  6,  4, $00 ; North Dais West (solid floor north of west pit) — Elder Gregal
  db  7,  6, $00 ; Legacy North Wind Crest Dais coordinate — Elder Gregal
  db 10, 11, $02 ; Nave East (solid floor south of east pit) — Matriarch Siroc
  db  9,  7, $02 ; Legacy North Dais East coordinate — Matriarch Siroc
  db  5, 18, $01 ; Processional Nave West — Maiden Hailey
  db 10, 18, $03 ; Processional Nave East — Wind-Bell Scholar
  db 10, 24, $03 ; South Foyer East — Foyer Scholar
  db $FF
}

Sprite_WindTribe_Long:
{
  PHB : PHK : PLB
  JSR Sprite_WindTribe_IsAllowedLocation : BCS .allowed
    STZ.w SprState, X
    PLB : RTL

  .allowed
  JSL WindTribe_EnsureVramLoaded|$800000
  JSR Sprite_WindTribe_Draw
  BCS .skip_shadow
    JSL Sprite_DrawShadow
  .skip_shadow
  JSL Sprite_CheckActive : BCC .inactive
    JSR Sprite_WindTribe_Main
  .inactive
  PLB
  RTL
}

Sprite_WindTribe_Main:
{
  JSL Sprite_PlayerCantPassThrough
  ; Stagger 4-way facing updates across sprite slots (every 4 frames = 66 ms max latency).
  TXA : EOR.b $1A : AND.b #$03 : BNE .skip_face
    JSL Sprite_DirectionToFacePlayer ; Y = 0:Right, 1:Left, 2:Down, 3:Up
    LDA.w .dir_map, Y : STA.w SprAction, X
  .skip_face
if defined("SKY_D8_GATE_DEFINED")
  JSL SkyWindTribe_Interact|$800000
endif
  RTS

  .dir_map
  db $02, $03, $00, $01
}

; =============================================================================
; Draw — Decodes directly from Slot 2 ($80-$BF, Global $F8 / spr $85), Universal LW SP4.
; =============================================================================
Sprite_WindTribe_Draw:
{
  JSL Sprite_PrepOamCoord : BCC .on_screen
    SEC
    RTS
  .on_screen
  JSL Sprite_OAM_AllocateDeferToPlayer

  ; Pose index -> Y:
  ;   0..3 = Gregal  (D, U, R, L)
  ;   4..7 = Hailey  (D, U, R, L)
  ;   8..9 = Siroc   (Staff-Left, Staff-Right)
  ;  10..11 = Scholar (D, U)
  LDA.w SprSubtype, X
  BEQ .pose_gregal
  CMP.b #$01 : BEQ .pose_hailey
  CMP.b #$02 : BEQ .pose_siroc
    ; Scholar ($03): Down unless Link is north (Action==1 -> Up)
    LDA.w SprAction, X : CMP.b #$01 : BEQ .schol_up
      LDY.b #$0A : BRA .emit
    .schol_up
      LDY.b #$0B : BRA .emit
  .pose_gregal
    LDA.w SprAction, X : TAY : BRA .emit
  .pose_hailey
    LDA.w SprAction, X : CLC : ADC.b #$04 : TAY : BRA .emit
  .pose_siroc
    LDA.w SprAction, X : CMP.b #$02 : BEQ .siroc_r
      LDY.b #$08 : BRA .emit
    .siroc_r
      LDY.b #$09

  .emit
  LDA.w .start_index, Y : STA.b $06
  PHX
  LDA.w .nbr_of_tiles, Y : TAX
  LDY.b #$00
  JSL WindTribe_FastDrawLoop|$800000
  BCC .done

  .nextTile
    PHX
    TXA : CLC : ADC.b $06
    PHA
    ASL A : TAX

    REP #$20
    LDA.b $00 : CLC : ADC.w WindTribe_x_offsets, X : STA.b ($90), Y
    AND.w #$0100 : STA.b $0E
    INY
    LDA.b $02 : CLC : ADC.w WindTribe_y_offsets, X : STA.b ($90), Y
    CLC : ADC.w #$0010 : CMP.w #$0100
    SEP #$20
    BCC .on_screen_y
      LDA.b #$F0 : STA.b ($90), Y
      STA.b $0E
    .on_screen_y

    PLX
    INY
    LDA.w WindTribe_chr, X : STA.b ($90), Y
    INY
    LDA.w WindTribe_properties, X : STA.b ($90), Y

    PHY
    TYA : LSR #2 : TAY
    LDA.w WindTribe_sizes, X : ORA.b $0F : STA.b ($92), Y
    PLY : INY

    PLX : DEX : BPL .nextTile
  .done
  PLX
  CLC
  RTS

  .start_index
  ;  0   1   2   3   4   5   6   7   8   9  10  11
  db 0,  2,  4,  6,  8, 10, 12, 14, 16, 21, 26, 29

  .nbr_of_tiles ; zero-based count per pose
  ;  0   1   2   3   4   5   6   7   8   9  10  11
  db 1,  1,  1,  1,  1,  1,  1,  1,  4,  4,  2,  1

WindTribe_x_offsets:
  dw 0, 0              ; 0: Gregal D  (Body $82, Head $80)
  dw 0, 0              ; 1: Gregal U  (Body $8A, Head $88)
  dw 0, 0              ; 2: Gregal R  (Body $86 H, Head $84 H)
  dw 0, 0              ; 3: Gregal L  (Body $86, Head $84)
  dw 0, 0              ; 4: Hailey D  (Cloak $8E, Head $8C)
  dw 0, 0              ; 5: Hailey U  (Cloak $A6, Head $A4)
  dw 0, 0              ; 6: Hailey R  (Cloak $A2 H, Head $A0 H)
  dw 0, 0              ; 7: Hailey L  (Cloak $A2, Head $A0)
  dw 0, 0, 3, -5, -5   ; 8: Siroc L   (Robe $AA, Head $A8, Bun $AF, Staff $AE/$BE)
  dw 0, 0, 5, 13, 13   ; 9: Siroc R   (Robe $AA H, Head $A8 H, Bun $AF H, Staff $AE/$BE H)
  dw 0, 4, 0           ; 10: Scholar D (Cloak $8E, Topknot $BF, Head $AC)
  dw 0, 0              ; 11: Scholar U (Cloak $A6, Head $A4)

WindTribe_y_offsets:
  dw 0, -10            ; 0: Gregal D
  dw 0, -11            ; 1: Gregal U
  dw 0, -10            ; 2: Gregal R
  dw 0, -10            ; 3: Gregal L
  dw 0, -10            ; 4: Hailey D
  dw 0, -10            ; 5: Hailey U
  dw 0, -10            ; 6: Hailey R
  dw 0, -10            ; 7: Hailey L
  dw 0, -4, -10, -2, 6 ; 8: Siroc L
  dw 0, -4, -10, -2, 6 ; 9: Siroc R
  dw 0, -13, -7        ; 10: Scholar D
  dw 0, -10            ; 11: Scholar U

WindTribe_chr: ; Slot 2 ($80-$BF) tile indices from Data/graphics/sprites/gF8_wind_tribe.txt
  db $82, $80
  db $8A, $88
  db $86, $84
  db $86, $84
  db $8E, $8C
  db $A6, $A4
  db $A2, $A0
  db $A2, $A0
  db $AA, $A8, $AF, $AE, $BE
  db $AA, $A8, $AF, $AE, $BE
  db $8E, $BF, $AC
  db $A6, $A4

WindTribe_properties: ; $29 = pri 2, LW SP4 ($08), nametable 1; $69 = H-flipped LW SP4!
  db $29, $29
  db $29, $29
  db $69, $69
  db $29, $29
  db $29, $29
  db $29, $29
  db $69, $69
  db $29, $29
  db $29, $29, $29, $29, $29
  db $69, $69, $69, $69, $69
  db $29, $29, $29
  db $29, $29

WindTribe_sizes: ; $02 = 16x16, $00 = 8x8
  db $02, $02
  db $02, $02
  db $02, $02
  db $02, $02
  db $02, $02
  db $02, $02
  db $02, $02
  db $02, $02
  db $02, $02, $00, $00, $00
  db $02, $02, $00, $00, $00
  db $02, $00, $02
  db $02, $02
}

; =============================================================================
; Bank $67 Slot-2 8-Stage Metered NMI 4BPP VRAM Streamer ($5800..$5BFF)
; Upgrades Wind Tribe ($80-$BF) at runtime to 14-color 4BPP on Universal LW SP4
; while keeping OOSG $F8 intact in ROM as Yaze 3BPP editor fallback.
; =============================================================================
pushpc
org $679610 ; @manifest-org-bank=$67
assert SeaZoraCast_Bank67End <= $679610, "SeaZoraCast overlapped WindTribe Bank $67 slice ($679610)"

WindTribe_Bank67Start:

; -----------------------------------------------------------------------------
; WindTribe_EnsureVramLoaded
; Arms the 8-stage 4BPP Slot-2 DMA on room/area entry or invalidation.
; Preserves full 16-bit A, X, Y, caller P, and DBR. Pure DP+Long (0 DP writes).
; -----------------------------------------------------------------------------
WindTribe_EnsureVramLoaded:
{
  PHP
  REP #$30
  PHA : PHX : PHY
  SEP #$30

  LDA.b INDOORS : BNE .indoors
    LDA.b #$00 : TAY                       ; Y = ind_key ($00 outdoors)
    LDA.b OWSCR : TAX                      ; X = area
    BRA .got_key
.indoors
  LDA.b $A1 : AND.b #$01 : ORA.b #$80 : TAY
  LDA.b $A0 : TAX                          ; X = room low byte

.got_key
  ; Defer/re-arm across vanilla Graphics_IncrementalVRAMUpload ($0412 = $01..$0F or $19 != 0)
  ; so Slot-2 4BPP tiles always overwrite the 16-frame 3BPP incremental stream cleanly.
  LDA.b $19 : BNE .arm
  LDA.l $7E0412 : BEQ +
  CMP.b #$10 : BCC .arm
+
  LDA.l WindTribe_VramState : BEQ .arm
  TXA : CMP.l WindTribe_LastArea : BNE .arm
  TYA : CMP.l WindTribe_LastInd : BNE .arm
  REP #$30
  PLY : PLX : PLA
  PLP
  RTL

.arm
  TXA : STA.l WindTribe_LastArea
  TYA : STA.l WindTribe_LastInd
  LDA.b #$80 : STA.l WindTribe_VramState
  REP #$30
  PLY : PLX : PLA
  PLP
  RTL
}

; -----------------------------------------------------------------------------
; WindTribe_NmiUpload
; Called from MidframeGuards_NmiDispatch ($008B25) when WindTribe_VramState < 0.
; Entry: M=8, X=16, DBR=$00, VMAIN=$80, DMA0=$1801.
; Exit : M=8, X=16, DBR=$00, $4304=#$7E, $4302=$0ADC; Carry SET if DMA ran.
; -----------------------------------------------------------------------------
WindTribe_NmiUpload:
{
  SEP #$20
  REP #$10

  ; Verify live context matches cached area/room and is an allowed Sky/Temple scene.
  LDA.b INDOORS : BNE .check_uw
    LDA.l WindTribe_LastInd : BNE .abort_near
    LDA.b OWSCR : CMP.l WindTribe_LastArea : BNE .abort_near
    CMP.b #$84 : BCC .abort_near
    CMP.b #$88 : BCC .ctx_ok
    CMP.b #$8C : BCC .abort_near
    CMP.b #$90 : BCS .abort_near
    BRA .ctx_ok

.check_uw
  LDA.b $A1 : AND.b #$01 : ORA.b #$80
  CMP.l WindTribe_LastInd : BNE .abort_near
  LDA.b $A0 : CMP.l WindTribe_LastArea : BNE .abort_near
  REP #$20
  LDA.b $A0
  CMP.w #$00F7 : BEQ .ctx_ok16
  CMP.w #$0065 : BEQ .ctx_ok16
  CMP.w #$013F : BEQ .ctx_ok16
  CMP.w #$0129 : BCC .abort16
  CMP.w #$012E : BCC .ctx_ok16
.abort16
  SEP #$20
.abort_near
  JMP .abort
.ctx_ok16
  SEP #$20

.ctx_ok
  LDA.l WindTribe_VramState
  BPL .idle_near
  CMP.b #$88 : BCS .abort_near
  ; Wait until vanilla Graphics_IncrementalVRAMUpload ($19 / $0412) finishes Slot-0..3
  ; before streaming our 4BPP tiles into VRAM $5800..$5BFF (costs 0 VBlank bytes).
  LDA.b $19 : BNE .yield_near
  LDA.w $0412 : BEQ +
  CMP.b #$10 : BCC .yield_near
+
  BRA .check_budget
.idle_near
  JMP .idle
.yield_near
  JMP .yield
.check_budget

  if defined("NMI_ARBITER_DEFINED")
    REP #$20
    LDA.w #256
    JSL NmiArbiter_TrySpend|$800000
    SEP #$20
    BCC +
      JMP .yield
    +
  endif

  PHX : PHY
  LDA.b #$80 : STA.w $2115
  LDA.b #WindTribe_GfxStart>>16 : STA.w $4304

  ; Stage s = WindTribe_VramState & #$07 (0..7)
  REP #$20
  LDA.w #$1801 : STA.w $4300
  LDA.l WindTribe_VramState : AND.w #$0007
  XBA                                      ; s << 8 ($0000..$0700)
  PHA
  CLC : ADC.w #WindTribe_GfxStart&$FFFF : STA.w $4302
  PLA
  LSR A                                    ; s << 7 ($0000..$0380)
  CLC : ADC.w #$5800 : STA.w $2116
  LDA.w #$0100 : STA.w $4305               ; 256 B linear burst
  SEP #$20
  LDA.b #$01 : STA.w $420B

  LDA.l WindTribe_VramState : INC A
  CMP.b #$88 : BCC +
    LDA.b #$01                             ; Stage 7 complete -> live!
  +
  STA.l WindTribe_VramState

  ; Restore animated BG DMA defaults for $008B5C
  LDA.b #$7E : STA.w $4304
  REP #$20
  LDA.w $0ADC : STA.w $4302
  SEP #$20
  PLY : PLX
  SEC
  RTL

.abort
  LDA.b #$00 : STA.l WindTribe_VramState
.yield
.idle
  CLC
  RTL
}

; 2,048 bytes: 128x32 linear 4BPP sheet -> Slot 2 CHR $80..$BF ($5800..$5BFF)
WindTribe_GfxStart:
  incbin "Data/graphics/npcs/sky_wind_tribe_4bpp.4bpp"
WindTribe_GfxEnd:

assert WindTribe_GfxEnd-WindTribe_GfxStart == $0800, "WindTribe 4BPP GFX must be 2048 bytes (128x32 linear)"
assert (WindTribe_GfxStart>>16) == ((WindTribe_GfxEnd-1)>>16), "WindTribe GFX DMA source crossed bank"

; -----------------------------------------------------------------------------
; WindTribe_FastDrawLoop (FastROM $E7, DB=$32 inherited — NEVER PHK:PLB)
; Fast interior OAM emitter when $00 in [$08..$DF] and $02 in [$14..$CB].
; Every WindTribe tile (dx in [-5..+13], dy in [-13..+6]) lies strictly inside
; [3..236] x [7..209] (x_msb=0, y<$E0) -> skip 16-bit clipping & LSR #2.
; Entry: M=8, X=8, DB=$32, $06=start_index, X=nbr_of_tiles (0-based), Y=0.
; Exit : CLC if drawn; SEC if near screen edge (X, Y=0, $06 preserved).
; -----------------------------------------------------------------------------
WindTribe_FastDrawLoop:
{
  LDA.b $01 : ORA.b $03 : BNE .edge
  LDA.b $00 : SEC : SBC.b #$08 : CMP.b #$D8 : BCS .edge
  LDA.b $02 : SEC : SBC.b #$14 : CMP.b #$B8 : BCS .edge

  TXA : CLC : ADC.b $06 : TAX       ; tile index = start + count (matches .nextTile order)
  STZ.b $07                         ; high-OAM slot counter (0, 1, 2, ...)
.tile
  PHX
  TXA : ASL A : TAX
  LDA.b $00 : CLC : ADC.w WindTribe_x_offsets, X : STA.b ($90), Y : INY
  LDA.b $02 : CLC : ADC.w WindTribe_y_offsets, X : STA.b ($90), Y : INY
  PLX
  LDA.w WindTribe_chr, X : STA.b ($90), Y : INY
  LDA.w WindTribe_properties, X : STA.b ($90), Y : INY
  STY.b $08
  LDY.b $07
  LDA.w WindTribe_sizes, X : STA.b ($92), Y
  INC.b $07
  LDY.b $08
  DEX
  CPX.b $06 : BPL .tile
  CLC
  RTL
.edge
  SEC
  RTL
}

WindTribe_Bank67End:
print "WindTribe Bank $67 end PC: ", pc, " (", dec(WindTribe_Bank67End-WindTribe_Bank67Start), " bytes)"
assert pc() <= $67A000, "WindTribe exceeded Bank $67 slice ($679610..$679FFF before SkyLoomi)"
pullpc

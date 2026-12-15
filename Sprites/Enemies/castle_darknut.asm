;
; Reads the room as a WORD. Slot 3 must actually be raw $52 (global $C5).
; A scratch, retain P except C = applicable. Called after native sheet setup.
CastleDarknut_IsRoom:
{
  PHP : SEP #$20
  LDA.l $7E001B : BEQ .no
  LDA.l $7EF3CA : CMP.b #$40 : BEQ .no
  LDA.l $7EC2FF : CMP.b #$52 : BNE .no
  REP #$20
  LDA.l $7E00A0 : CMP.w #$0070 : BEQ .west
  CMP.w #$0071 : BEQ .east_or_29
  CMP.w #$0029 : BNE .no
.east_or_29
  SEP #$20
  LDA.l $7E0AA3 : CMP.b #$61 : BNE .no
  BRA .yes
.west
  SEP #$20
  LDA.l $7E0AA3 : CMP.b #$41 : BNE .no
.yes
  PLP : SEC : RTL
.no
  PLP : CLC : RTL
}

; Private Castle layout. $70 slots 0/1, $71 slots 1/2 have distinct parity.
; Two live records, one spare. Bits 6..3 = pose, 2 = flip, 1..0 = window.
; Bit 7 means uninitialized. NMI publishes only after stage four.
CastleLive    = $7F5A89
CastleSpare   = $7F5A8B
CastlePending = $7F5A8C
CastleStage   = $7F5A8D
CastleActor   = $7F5A8E
CastleSeen    = $7F5A8F
assert MapleEvent_WramEnd <= CastleLive && CastleSeen < $7F5A90

!CastleUploadRequest = $FE ; outside Wind Tribe's $80..$87 stage range

CastleFull_Reset:
{
  PHP : REP #$20 : PHA : SEP #$20
  LDA.b #$00 : STA.l CastleStage : STA.l CastleActor
  LDA.b #$80 : STA.l CastleLive : INC : STA.l CastleLive+1
  LDA.b #$02 : STA.l CastleSpare
  REP #$20 : PLA : PLP : RTL
}

; Multiplex the existing NMI dispatch between mutually exclusive indoor scenes.
; The original callback and its idle timing are unchanged in other rooms.
; M=8, X=16, DB=0. Carry set on transfer so the arbiter yields other optional DMA.
CastleFull_OrWindTribe_Nmi:
{
  CMP.b #!CastleUploadRequest : BEQ .castle
  JML WindTribe_NmiUpload|$800000
.castle
  LDA.b $10 : CMP.b #$07 : BNE .release
  LDA.b $11 : BNE .release
  JSL CastleDarknut_IsRoom : BCC .release
  LDA.b $1A : CMP.l CastleSeen : BEQ .drawn
.release
  ; The palette mirror still contains the room's exact original colors.
  ; A pending native CGRAM update also restores this row in this VBlank.
  LDA.b $15 : BNE .clear_request
  REP #$20 : LDA.w #30
  JSL NmiArbiter_TrySpend|$800000 : SEP #$20 : BCS .defer
  LDA.b #$81 : STA.w $2121
  REP #$20
  LDA.w #$2200 : STA.w $4310
  LDA.w #$C602 : STA.w $4312
  LDA.w #30 : STA.w $4315
  SEP #$20
  LDA.b #$7E : STA.w $4314
  LDA.b #$02 : STA.w $420B
  LDA.b #$00 : STA.l WindTribe_VramState
  SEC : RTL
.clear_request
  LDA.b #$00 : STA.l WindTribe_VramState
.defer
  CLC : RTL
.drawn
  JML CastleFull_Nmi|$800000
}

; Upload at most one stage to the hidden window per eligible VBlank.
; In Room $0029 (Captain Phantom), also uploads Variant A OBJ0 palette (30 B)
; and performs a one-shot 256 B Spectral Plume upload to Slot 1 ($5400/$5500),
; tracked in bit 7 of CastleActor (cleared by CastleFull_Reset on room entry).
CastleFull_Nmi:
{
  LDA.l Nmi_CustomDmaUsed : BEQ .can_dma
  CLC : RTL
.can_dma
  ; Check Room $0029 one-shot 256 B Spectral Plume upload before pose streaming.
  LDA.b $A0 : CMP.b #$29 : BNE .normal_budget
  LDA.b $A1 : BNE .normal_budget
  LDA.l CastleActor : BMI .normal_budget
  JMP .plume_upload

.normal_budget
  LDA.l CastleStage : BEQ .pal_only
  REP #$20 : LDA.w #288 : BRA .budget
.pal_only
  REP #$20 : LDA.w #30
.budget
  JSL NmiArbiter_TrySpend|$800000 : SEP #$20 : BCS .skip
  ; OBJ 0 indices 1..15. Keep channel 0 configured for later native VRAM DMA.
  LDA.b #$81 : STA.w $2121
  REP #$20
  LDA.w #$2200 : STA.w $4310
  LDA.b $A0 : CMP.w #$0029 : BEQ .cap_pal
  LDA.w #((CastleFull_Colors+2)&$FFFF) : BRA .set_pal_src
.cap_pal
  LDA.w #((CaptainPhantom_Colors+2)&$FFFF)
.set_pal_src
  STA.w $4312
  LDA.w #30 : STA.w $4315
  SEP #$20
  LDA.b #$F9 : STA.w $4314
  LDA.b #$02 : STA.w $420B
  LDA.l CastleStage : DEC : CMP.b #$04 : BCS .pal_done
  JMP .stream
.pal_done
  SEC : RTL
.skip
  CLC : RTL
.plume_upload
  REP #$20 : LDA.w #286
  JSL NmiArbiter_TrySpend|$800000 : SEP #$20 : BCS .skip
  ; Upload Variant A OBJ0 palette (C1..C15, 30 B) -> CGRAM $81
  LDA.b #$81 : STA.w $2121
  REP #$20
  LDA.w #$2200 : STA.w $4310
  LDA.w #((CaptainPhantom_Colors+2)&$FFFF) : STA.w $4312
  LDA.w #30 : STA.w $4315
  SEP #$20
  LDA.b #$F9 : STA.w $4314
  LDA.b #$02 : STA.w $420B
  ; Upload 256 B Spectral Plume to Slot 1: 128 B -> $5400 (CHR $40..$43), 128 B -> $5500 (CHR $50..$53)
  LDA.b #$80 : STA.w $2115
  REP #$20
  LDA.w #$1801 : STA.w $4300
  LDA.w #(CaptainPhantom_PlumeGfx&$FFFF) : STA.w $4302
  LDA.w #$5400 : STA.w $2116
  LDA.w #128 : STA.w $4305
  SEP #$20
  LDA.b #$F9 : STA.w $4304
  LDA.b #$01 : STA.w $420B
  REP #$20
  LDA.w #((CaptainPhantom_PlumeGfx+$80)&$FFFF) : STA.w $4302
  LDA.w #$5500 : STA.w $2116
  LDA.w #128 : STA.w $4305
  SEP #$20
  LDA.b #$01 : STA.w $420B
  LDA.b #$01 : STA.l Nmi_CustomDmaUsed
  LDA.l CastleActor : ORA.b #$80 : STA.l CastleActor
if defined("HYLIAN_GUARD_WRAM_DEFINED")
  LDA.b #$00 : STA.l HylianGuard_VramState
endif
  SEC : RTL
.stream
  ; Pose data is stored as two 14-tile rows. Each row is split 8+6.
  ; Split again at the rat or switch hole without changing source order.
  PHX
  REP #$20
  LDA.l CastlePending : AND.w #$0078 : LSR #2 : TAX
  CPX.w #28 : BCS .extra_src
  LDA.l CastleFull_Source,X : BRA .got_src
.extra_src
  LDA.l CaptainPhantom_ExtraSource-28,X
.got_src
  PHA
  LDA.l CastlePending : AND.w #$0003 : ASL #2
  CLC : ADC.l CastleStage : AND.w #$00FF : DEC : ASL : TAX
  PLA : CLC : ADC.l CastleFull_Offset,X : STA.w $4302
  LDA.w #$1801 : STA.w $4300
  LDA.l CastleFull_Dst,X : STA.w $2116
  LDA.l CastleFull_Len,X : STA.w $4305
  SEP #$20
  LDA.b #$F9 : STA.w $4304
  LDA.b #$01 : STA.w $420B
  REP #$20
  LDA.l CastleFull_Len2,X : BEQ .done
  STA.w $4305
  LDA.l CastleFull_Dst2,X : STA.w $2116
  SEP #$20
  LDA.b #$01 : STA.w $420B
.done
  SEP #$20
  LDA.b #$01 : STA.l Nmi_CustomDmaUsed
  LDA.l CastleStage : INC : CMP.b #$05 : BCC .save
  REP #$20
  LDA.l CastleActor : AND.w #$0001 : TAX
  SEP #$20
  LDA.l CastleLive,X : AND.b #$03 : STA.l CastleSpare
  LDA.l CastlePending : STA.l CastleLive,X
  LDA.b #$00
.save
  STA.l CastleStage
  PLX : SEC : RTL
}

CastleDarknut_TryDraw:
{
  JSL CastleDarknut_IsRoom : BCS .castle
  RTL
.castle
  ; Leave native particles and the last shadow entry alone while dying.
  LDA.w SprState,X : CMP.b #$06 : BNE .alive
  SEC : RTL
.alive
  PHX
  LDA.l WindTribe_VramState : CMP.b #!CastleUploadRequest : BNE .reset
  LDA.b $1A : SEC : SBC.l CastleSeen : CMP.b #$02 : BCC .prepared
.reset
  JSL CastleFull_Reset
  LDA.b #!CastleUploadRequest : STA.l WindTribe_VramState
.prepared
  LDA.b $1A : STA.l CastleSeen
  LDA.w SprMiscA,X : AND.b #$03 : ASL #3 : STA.b $04
  LDA.w SprDeath,X : BEQ .phase
  LDA.b #$20 : STA.b $04
.phase
  TXA : AND.b #$01 : STA.b $05
  TYA : ORA.b $04 : TAX
  LDA.l .poses,X : ASL #3 : STA.b $06
  TYA : CMP.b #$06 : BCC +
    LDA.b $06 : ORA.b #$04 : STA.b $06
  +
  LDX.b $05
  LDA.l CastleLive,X : AND.b #$FC : CMP.b $06 : BEQ .draw
  LDA.l CastleStage : BNE .draw
  LDA.l CastleActor : AND.b #$80 : ORA.b $05 : STA.l CastleActor
  LDA.l CastleSpare : ORA.b $06 : STA.l CastlePending
  LDA.b #$01 : STA.l CastleStage
.draw
  LDA.l CastleLive,X : BPL .ready
  PLX : SEC : RTL
.ready
  STA.b $04 : AND.b #$03 : STA.b $05
  LDA.b $04 : AND.b #$04 : ASL #4 : EOR.b $08 : ORA.b #$31 : STA.b $08
  LDA.b $04 : AND.b #$78 : LSR #3 : TAX
  LDA.l CastleFull_Count,X : STA.b $07
  TXA : ASL #3 : TAX
  LDY.b #$00
.next
  PHX : TXA : ASL : TAX
  LDA.b $04 : AND.b #$04 : BEQ .left
  REP #$20 : LDA.l CastleFull_FlipDX,X : BRA .add
.left
  REP #$20 : LDA.l CastleFull_DX,X
.add
  CLC : ADC.b $00 : STA ($90),Y
  AND.w #$0100 : STA.b $0E
  INY
  LDA.l CastleFull_DY,X : CLC : ADC.b $02 : STA ($90),Y
  CLC : ADC.w #$0010 : CMP.w #$0100
  SEP #$20 : BCC +
    LDA.b #$F0 : STA ($90),Y
  +
  PLX : INY
  LDA.b $05 : BEQ .first
  DEC : BEQ .second
  LDA.l CastleFull_Chr2,X : BRA .chr
.second
  LDA.l CastleFull_Chr1,X : BRA .chr
.first
  LDA.l CastleFull_Chr0,X
.chr
  STA ($90),Y : INY
  LDA.b $08 : STA ($90),Y
  PHY : TYA : LSR #2 : TAY
  LDA.l CastleFull_Size,X : ORA.b $0F : STA ($92),Y
  PLY : INY : INX
  CPY.b $07 : BCC .next
  PLX : SEC : RTL
.poses
  db 2,5,0,3,1,4,1,4      ; patrol
  db 2,5,7,7,8,8,8,8      ; wind-up
  db 2,5,6,6,9,9,9,9      ; lunge
  db 11,11,13,13,12,12,12,12
  db 10,10,10,10,10,10,10,10
}

incsrc "Sprites/Enemies/castle_darknut_data.asm"

; =============================================================================
; Captain Phantom ($B9, Room $0029) Variant A Darknut Commander Renderer
; Shares CastleFull_Art0..13 + 3 rotating DMA windows; adds 256 B Slot 1 Plume
; ($5400/$5500) and Poses 14..15 (Charged Lightning Guard Tell) in Bank $79.
; =============================================================================

; JSL, M=8, X=8, DBR=$00. Preserves X and DBR.
; Out: C=1 when Room $0029 Variant A palette + plume + live pose window are on screen.
CaptainPhantom_DarknutDrawReady:
{
  JSL CastleDarknut_IsRoom : BCC .no
  LDA.l WindTribe_VramState : CMP.b #!CastleUploadRequest : BNE .no
  LDA.l CastleActor : BPL .no ; bit 7 = 256 B plume uploaded
  LDA.l CastleLive : BMI .no  ; bit 7 clear = pose window live in VRAM
  SEC : RTL
.no
  CLC : RTL
}

; JSL, M=8, X=8, DBR=$00, X=sprite slot. Preserves X and DBR.
; Reads SprMiscA,X (semantic pose 0..5) and SprMiscC,X (facing 0=E,1=W,2=S,3=N).
CaptainPhantom_DrawDarknut:
{
  JSL Sprite_PrepOamCoord|$800000 : BCC .on_screen
  RTL
.on_screen
  JSL Sprite_OAM_AllocateDeferToPlayer|$800000
  LDA.w SprFlash, X : ASL A : AND.b #$0E : STA.b $08
  LDA.b $05 : STA.b $0A ; preserve Sprite_PrepOamCoord priority byte across $05 reuse
  PHX
  JSL CastleDarknut_IsRoom : BCS .room_ok
  PLX : RTL
.room_ok
  LDA.l WindTribe_VramState : CMP.b #!CastleUploadRequest : BNE .reset
  LDA.b $1A : SEC : SBC.l CastleSeen : CMP.b #$02 : BCC .prepared
.reset
  JSL CastleFull_Reset
  LDA.b #!CastleUploadRequest : STA.l WindTribe_VramState
.prepared
  LDA.b $1A : STA.l CastleSeen

  ; Look up semantic pose + flip from CaptainPhantom_PoseMap[(SprMiscA*4) + (SprMiscC&3)].
  LDA.w SprMiscA, X : CMP.b #$06 : BCC .pose_in_range
  LDA.b #$00
.pose_in_range
  ASL #2 : STA.b $04
  LDA.w SprMiscC, X : AND.b #$03 : ORA.b $04 : TAY
  ; Save moving walk-stride flag in $05 before clobbering X.
  STZ.b $05
  LDA.w SprMiscA, X : BNE .no_stride
  LDA.w SprXSpeed, X : ORA.w SprYSpeed, X : BEQ .no_stride
  LDA.b $1A : AND.b #$08 : BEQ .no_stride
  LDA.b #$03 : STA.b $05 ; alternate down0->down1 (0->3), side0->side1 (1->4), up0->up1 (2->5)
.no_stride
  TYX
  LDA.l CaptainPhantom_PoseMap, X
  PHA
  AND.b #$0F : CLC : ADC.b $05 : ASL #3 : STA.b $06
  PLA : BPL .no_flip
  LDA.b $06 : ORA.b #$04 : STA.b $06
.no_flip

  ; Queue 4-stage DMA into spare window if target pose/flip differs from CastleLive[0].
  LDA.l CastleLive : AND.b #$FC : CMP.b $06 : BEQ .try_draw
  LDA.l CastleStage : BNE .try_draw
  LDA.l CastleActor : AND.b #$80 : STA.l CastleActor ; actor 0, preserve plume flag bit 7
  LDA.l CastleSpare : ORA.b $06 : STA.l CastlePending
  LDA.b #$01 : STA.l CastleStage

.try_draw
  LDA.l CastleLive : BPL .ready
  PLX : RTL

.ready
  STA.b $04 : AND.b #$03 : STA.b $05 ; $05 = window (0..2)
  LDA.b $04 : AND.b #$04 : ASL #4 : EOR.b $08 : ORA.b #$31 : STA.b $08 ; prop byte
  LDA.b $04 : AND.b #$78 : LSR #3 : STA.b $06 ; $06 = live pose (0..15)
  LDY.b #$00

  ; 1. Emit 16x16 Spectral Plume overlay (OAM slot 0) for shared poses 0..13.
  LDX.b $06
  LDA.l CaptainPhantom_PlumeChr, X : BEQ .no_plume
  PHA ; save plume CHR ($40 or $42)
  LDA.l CastleActor : BPL .drop_plume
  TXA : ASL A : TAX
  LDA.b $04 : AND.b #$04 : BEQ .plume_unflip
  REP #$20 : LDA.l CaptainPhantom_PlumeFlipDX, X : BRA .plume_add_x
.plume_unflip
  REP #$20 : LDA.l CaptainPhantom_PlumeDX, X
.plume_add_x
  CLC : ADC.b $00 : STA ($90), Y
  AND.w #$0100 : STA.b $0E
  INY
  LDA.l CaptainPhantom_PlumeDY, X : CLC : ADC.b $02 : STA ($90), Y
  CLC : ADC.w #$0010 : CMP.w #$0100
  SEP #$20 : BCC +
    LDA.b #$F0 : STA ($90), Y
  +
  INY
  PLA : STA ($90), Y : INY ; plume CHR
  LDA.b $08 : STA ($90), Y ; prop byte
  LDA.b #$02 : ORA.b $0F : STA ($92) ; OAM slot 0: 16x16 + X-hi bit
  INY ; Y = 4
  BRA .no_plume
.drop_plume
  PLA

.no_plume
  ; 2. Emit body OAM tiles: shared poses 0..13 vs Boss Charged Guard poses 14..15.
  STY.b $07 ; save starting Y (0 or 4)
  LDA.b $06 : CMP.b #14 : BCC .base_body
  JMP .extra_body
.base_body

  ; Shared CastleFull poses 0..13 (exact CastleFull tables, 0 bytes duplicated).
  TAX
  LDA.l CastleFull_Count, X : CLC : ADC.b $07 : STA.b $07
  TXA : ASL #3 : TAX
.base_loop
  PHX : TXA : ASL A : TAX
  LDA.b $04 : AND.b #$04 : BEQ .base_left
  REP #$20 : LDA.l CastleFull_FlipDX, X : BRA .base_add
.base_left
  REP #$20 : LDA.l CastleFull_DX, X
.base_add
  CLC : ADC.b $00 : STA ($90), Y
  AND.w #$0100 : STA.b $0E
  INY
  LDA.l CastleFull_DY, X : CLC : ADC.b $02 : STA ($90), Y
  CLC : ADC.w #$0010 : CMP.w #$0100
  SEP #$20 : BCC +
    LDA.b #$F0 : STA ($90), Y
  +
  PLX : INY
  LDA.b $05 : BEQ .base_w0
  DEC : BEQ .base_w1
  LDA.l CastleFull_Chr2, X : BRA .base_chr
.base_w1
  LDA.l CastleFull_Chr1, X : BRA .base_chr
.base_w0
  LDA.l CastleFull_Chr0, X
.base_chr
  STA ($90), Y : INY
  LDA.b $08 : STA ($90), Y
  PHY : TYA : LSR #2 : TAY
  LDA.l CastleFull_Size, X : ORA.b $0F : STA ($92), Y
  PLY : INY : INX
  CPY.b $07 : BCC .base_loop
  JMP .draw_shadow

.extra_body
  ; Boss-exclusive Charged Lightning Guard Tell poses 14 (South) & 15 (Side).
  SEC : SBC.b #14 : TAX
  LDA.l CaptainPhantom_ExtraCount, X : CLC : ADC.b $07 : STA.b $07
  TXA : ASL #3 : TAX
.extra_loop
  PHX : TXA : ASL A : TAX
  LDA.b $04 : AND.b #$04 : BEQ .extra_left
  REP #$20 : LDA.l CaptainPhantom_ExtraFlipDX, X : BRA .extra_add
.extra_left
  REP #$20 : LDA.l CaptainPhantom_ExtraDX, X
.extra_add
  CLC : ADC.b $00 : STA ($90), Y
  AND.w #$0100 : STA.b $0E
  INY
  LDA.l CaptainPhantom_ExtraDY, X : CLC : ADC.b $02 : STA ($90), Y
  CLC : ADC.w #$0010 : CMP.w #$0100
  SEP #$20 : BCC +
    LDA.b #$F0 : STA ($90), Y
  +
  PLX : INY
  LDA.b $05 : BEQ .extra_w0
  DEC : BEQ .extra_w1
  LDA.l CaptainPhantom_ExtraChr2, X : BRA .extra_chr
.extra_w1
  LDA.l CaptainPhantom_ExtraChr1, X : BRA .extra_chr
.extra_w0
  LDA.l CaptainPhantom_ExtraChr0, X
.extra_chr
  STA ($90), Y : INY
  LDA.b $08 : STA ($90), Y
  PHY : TYA : LSR #2 : TAY
  LDA.l CaptainPhantom_ExtraSize, X : ORA.b $0F : STA ($92), Y
  PLY : INY : INX
  CPY.b $07 : BCC .extra_loop

.draw_shadow
  ; 3. Emit grounded 16x16 vanilla shadow tile ($6C) directly after body tiles
  ;    so higher OAM index draws strictly BEHIND boots and Priority >= 2 draws
  ;    strictly IN FRONT OF Room $29's BG2 floor (SP4 palette $08 stays dark
  ;    even when SprFlash flashes Captain Phantom's armor!).
  REP #$20
  LDA.b $00 : STA ($90), Y
  AND.w #$0100 : STA.b $0E
  INY
  LDA.b $02 : CLC : ADC.w #$000A : STA ($90), Y
  CLC : ADC.w #$0010 : CMP.w #$0100
  SEP #$20 : BCC +
    LDA.b #$F0 : STA ($90), Y
  +
  INY
  LDA.b #$6C : STA ($90), Y : INY ; vanilla 16x16 oval shadow tile ($6C)
  LDA.b $0A : AND.b #$30 : BNE +
    LDA.b #$20                    ; guarantee Priority 2+ above BG2 floor
  +
  ORA.b #$08 : STA ($90), Y       ; SP4 vanilla dark shadow palette
  PHY : TYA : LSR #2 : TAY
  LDA.b #$02 : ORA.b $0F : STA ($92), Y ; 16x16 size + X-hi bit
  PLY
  PLX
  RTL
}

incsrc "Data/graphics/enemies/captain_phantom/captain_phantom_poses.asm"

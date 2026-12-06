; =========================================================
; Playable Farore Form (!CurrentMask = #$0A, Bank $61)
; Active 28 KB Link sheet built via Scripts/Generate/build_farore_playable_art.py
; (multi-body Yaze editable workflow supporting saria / maiden / marin bodies
; grafted with Farore's live Follower head).
; Farore carries no shield (LinkOAM_CheckForDrawShield + HeavySword_ShieldLevel)
; and always displays the Lv2 Meadow Blade palette ($32EA, $67F8, $19F6).
; =========================================================

pushpc
; Hook Palettes_Load_Sword ($1BED05, `LDA.l $7EF359`, M=16): force Lv2 Meadow
; Blade colors whenever Playable Farore (!CurrentMask == #$0A) is active.
org $1BED05 ; @hook module=Masks name=Farore_SwordPalette kind=jsl target=Farore_ResolveSwordLevelForPalette expected_m=16 expected_x=8 protected_size=4
  assert read4($1BED05) == $7EF359AF, "Farore: $1BED05 is not LDA.l $7EF359"
  JSL Farore_ResolveSwordLevelForPalette
pullpc

; Entry: M=16 (called from Palettes_Load_Sword at $1BED05).
; Exit: A = sword level ($0002 = Lv2 Meadow Blade while Farore is active, else $7EF359).
Farore_ResolveSwordLevelForPalette:
{
  LDA.l $7E02B2 : AND.w #$00FF : CMP.w #$000A : BNE .normal
    LDA.w #$0002
    RTL
  .normal
  LDA.l $7EF359
  RTL
}

UpdateFarorePalette:
{
  PHP : PHD : REP #$30 : PHX : PHY
  PEA.w $0000 : PLD
  SEP #$20
  LDX.w #FaroreLinkPalette&$FFFF
  LDA.b #FaroreLinkPalette>>16
  JSL Mask_LoadSp7PaletteTimed
  ; Always sync SP-5 sword colors ($7EC6B2/$7EC4B2) to Lv2 Meadow Blade ($1BD636),
  ; routed through LoadDayNightPaletteEffect for outdoor dusk/night parity.
  REP #$30
  LDY.w #$0004
  .sword_loop
    PHY
    TYX : LDA.l $1BD636, X : PHA
    TYA : CLC : ADC.w #$01B2 : TAX
    PLA
    JSL LoadDayNightPaletteEffect
    REP #$30
    PLY
    TYX : STA.l $7EC6B2, X
    DEY : DEY : BPL .sword_loop
  SEP #$20
if !ENABLE_D8_FARORE_GRAPHICS == 1
  LDA.l FaroreSwap_Active : BEQ .no_parked_pal
    JSL FaroreSwap_ApplyParkedLinkPalette
  .no_parked_pal
endif
  INC.b $15
  REP #$10 : PLY : PLX : PLD : PLP
  RTL
}

FaroreLinkPalette:
  ; 16-color BGR555 SP-7 palette matching yaze_4bpp_kit.py "farore_mask":
  ; Slots 1..7 are bit-identical to Live Follower Aux[03] ($1BD50A).
  ; Slots 8..D add forest shade, lime shine, boot tan/umber, and Oracle cyan.
  ; Slots E..F match vanilla Link SP-7 highlights.
  dw $0000, $7FFF, $237E, $1175, $369E, $14A5, $1B71, $1E60
  dw $1180, $4FF5, $2E7B, $08D1, $7790, $5E45, $1571, $7A18
assert pc()-FaroreLinkPalette == $20

; ==============================================================================
; Playable Farore L-Swap Partner State Machine (Bank $61)
; ==============================================================================
; Allows swapping between Link (!CurrentMask $00 / $06 DW) and Playable Farore
; (!CurrentMask #$0A, !LinkGraphics #$61) with a rising-edge L press ($F6 & $20)
; strictly inside partner-active scenes / D8, without disturbing Pause/Map ($0E)
; L/R page switching, cutscenes, solo rooms, or existing masks ($01..$05,$07..$09).
; ==============================================================================

if not(defined("POST_B1_WRAM_DEFINED"))
  !POST_B1_WRAM_DEFINED = 1
  Ferryman_MenuState        = $7F5F62
  Ferryman_DestStop         = $7F5F63
  Ferryman_OriginStop       = $7F5F64
  Ferryman_StagedArea       = $7F5F65
  Ferryman_SprSlot          = $7F5F66
  GaroDuel_State            = $7F5F67
  GaroDuel_Hits             = $7F5F68
  GaroDuel_Timer            = $7F5F69
  GaroDuel_IFrames          = $7F5F6A
  GaroDuel_AreaStamp        = $7F5F6B
  Crescent_DuelState        = $7F5F6C
  Crescent_DuelHits         = $7F5F6D
  Crescent_TempScratch      = $7F5F6E
  FaroreSwap_Active         = $7F5F6F
  FaroreSwap_PartnerReady   = $7F5F70
  FaroreSwap_Cooldown       = $7F5F71
  FaroreSwap_SavedMask      = $7F5F72
  FaroreSwap_SavedGfx       = $7F5F73
  FaroreSwap_AnchorX        = $7F5F74
  FaroreSwap_AnchorY        = $7F5F76
  FaroreSwap_AnchorRoom     = $7F5F78
  FaroreSwap_AllowOverride  = $7F5F7A
  FaroreSwap_InputPrev      = $7F5F7B
endif

!FaroreSwap_MaskId          = $0A
!FaroreSwap_GfxBank         = $61
!FaroreSwap_SpriteId        = $73        ; Sprite_Farore
!FaroreSwap_CooldownFrames  = $10

; Hook Link_Main ($078005: `LDA.b $22 : STA.w $0FC2`, M=16, X=8, DBR=$07)
; before LinkMain_FrameHook ($07800F) so L-swap executes once per active frame.
pushpc
assert read4($078005) == $C28D22A5 && read1($078009) == $0F, "FaroreSwap: Link_Main $078005 preimage moved"
org $078005 ; @hook module=Masks name=FaroreSwap_LinkFramePre kind=jsl target=FaroreSwap_LinkFramePre expected_m=16 expected_x=8 expected_exit_m=16 expected_exit_x=8 protected_size=5
  JSL FaroreSwap_LinkFramePre
  NOP
assert pc() == $07800A
pullpc

; Entry: M=16, X=8, DBR=$07. Preserves A/X/Y/P/DBR and replays LDA $22 : STA $0FC2.
FaroreSwap_LinkFramePre:
{
  PHP : REP #$30 : PHA : PHX : PHY : PHB
  SEP #$30
  LDA.b #$00 : PHA : PLB                 ; DBR=$00 for LowRAM safety
  JSL FaroreSwap_FrameTick
  PLB : REP #$30 : PLY : PLX : PLA : PLP
  LDA.b $22
  STA.w $0FC2
  RTL
}

; Scans active sprite slots 0..15 for a live Farore NPC ($73).
; Requires DBR=$00, M/X=8. Out: C=1 with Y=slot if found, C=0 otherwise.
FaroreSwap_FindPartnerSlot:
{
  LDY.b #$0F
.scan
  LDA.w $0DD0, Y : BEQ .next             ; SprState != 0
  LDA.w $0E20, Y : CMP.b #!FaroreSwap_SpriteId : BEQ .found
.next
  DEY : BPL .scan
  CLC
  RTS
.found
  SEC
  RTS
}

; Checks whether the current scene/form permits L-swap residency.
; Does NOT depend on transient action/carry flags ($5D/$0308/$0FC1/$02E4)
; so taking damage or lifting a pot will not detransform/teleport swapped Farore.
; Requires DBR=$00, M/X=8. Out: C=1 scene eligible, C=0 exited partner scene.
FaroreSwap_IsSceneEligible:
{
  ; Only ordinary Indoors ($07) or Overworld ($09) gameplay (never Pause $0E)
  LDA.b $10
  CMP.b #$07 : BEQ .mod_ok
  CMP.b #$09 : BNE .no
.mod_ok
  ; Preserve all other masks (Deku/Zora/Wolf/Bunny/Minish/Moosh/Garo/Horse)
  LDA.w !CurrentMask
  BEQ .mask_ok                           ; Human Link ($00)
  CMP.b #$06 : BEQ .mask_ok              ; DW GBC Link ($06)
  CMP.b #!FaroreSwap_MaskId : BNE .no    ; Playable Farore ($0A)
.mask_ok

  ; Require partner-active scene: explicit override, live Farore NPC, or D8 pre-crystal.
  ; FaroreSwap_PartnerReady is valid ONLY inside D8 so it can never leak elsewhere.
  ; Solo D8 boss room $0096 forbids L-swap unless overridden.
  LDA.l FaroreSwap_AllowOverride : BNE .yes
  JSL LinkGraphics_IsD8 : BCC .check_partner
  LDA.b $A1 : BNE .partner_ok
  LDA.b $A0
  CMP.b #$96 : BEQ .no
  .partner_ok
  JSR FaroreSwap_FindPartnerSlot : BCS .yes
  LDA.l FaroreSwap_PartnerReady  : BNE .yes
  LDA.l Crystals : AND.b #$80 : BNE .no  ; D8 Sky crystal already cleared -> solo
  BRA .yes
.check_partner
if !ENABLE_D8_FARORE_GRAPHICS == 1 && defined("GARRISON_WIND_BELL_DEFINED")
  JSL D8Farore_IsPartnerAllowlisted : BCS .yes
endif
  JSR FaroreSwap_FindPartnerSlot : BCS .yes
  BRA .no

.yes
  SEC
  RTS
.no
  CLC
  RTS
}

; Checks whether transient player/input state allows toggling on rising-edge L.
; Requires DBR=$00, M/X=8. Out: C=1 ready to toggle, C=0 locked/busy.
FaroreSwap_CanToggleNow:
{
  LDA.b $11 : ORA.w $0FC1 : ORA.w $02E4 : ORA.l InCutScene : BNE .locked
  LDA.b $5D : ORA.w $0308 : BNE .locked
  SEC
  RTS
.locked
  CLC
  RTS
}

; Combined check kept for callers expecting full L-swap eligibility.
; Requires DBR=$00, M/X=8. Out: C=1 eligible, C=0 blocked.
FaroreSwap_IsEligible:
{
  JSR FaroreSwap_IsSceneEligible : BCC .no
  JSR FaroreSwap_CanToggleNow : BCC .no
  SEC
  RTS
.no
  CLC
  RTS
}

; Swaps Link world (X,Y) with companion Farore slot Y when placed (SprMiscB,Y != 0).
; Also updates FaroreSwap_AnchorX/Y. Requires DBR=$00, M/X=8, Y = partner slot.
FaroreSwap_SwapActorPositions:
{
  LDA.w SprMiscB, Y : BEQ .no_move       ; not placed on floor yet -> transform in place
  LDA.w SprX, Y  : STA.b $00
  LDA.w SprXH, Y : STA.b $01
  LDA.w SprY, Y  : STA.b $02
  LDA.w SprYH, Y : STA.b $03

  LDA.b $22 : STA.w SprX, Y  : STA.l FaroreSwap_AnchorX
  LDA.b $23 : STA.w SprXH, Y : STA.l FaroreSwap_AnchorX+1
  LDA.b $20 : STA.w SprY, Y  : STA.l FaroreSwap_AnchorY
  LDA.b $21 : STA.w SprYH, Y : STA.l FaroreSwap_AnchorY+1

  LDA.b $00 : STA.b $22
  LDA.b $01 : STA.b $23
  LDA.b $02 : STA.b $20
  LDA.b $03 : STA.b $21

  ; Keep Link ($EE) and Farore companion (SprFloor,Y) on the exact same floor layer.
  LDA.w SprFloor, Y : PHA
  LDA.b $EE : STA.w SprFloor, Y
  PLA : STA.b $EE

  RTL
.no_move
  LDA.b $22 : STA.l FaroreSwap_AnchorX
  LDA.b $23 : STA.l FaroreSwap_AnchorX+1
  LDA.b $20 : STA.l FaroreSwap_AnchorY
  LDA.b $21 : STA.l FaroreSwap_AnchorY+1
  RTL
}

; Swaps player form between Link and Playable Farore ($0A / Bank $61).
; Requires DBR=$00, M/X=8. Out: C=1 swapped, C=0 kept unchanged.
FaroreSwap_Toggle:
{
  LDA.w !CurrentMask : CMP.b #!FaroreSwap_MaskId : BNE .enter_farore
    BRL .to_link
.enter_farore

  ; --- Enter Playable Farore ($0A) ---
  STA.l FaroreSwap_SavedMask
  LDA.b !LinkGraphics : STA.l FaroreSwap_SavedGfx

  JSR FaroreSwap_FindPartnerSlot : BCC .no_slot_enter
    LDA.w SprMiscB, Y : BEQ .swap_pos
      ; Preserve Link's facing ($2F: 0=U, 2=D, 4=L, 6=R) as Parked Link pose ($10..$13)
      ; on the companion slot so Link remains visibly standing idle at his saved spot.
      LDA.b $2F : AND.b #$06 : LSR A : ORA.b #$10 : STA.w SprGfx, Y
      LDA.b #$00 : STA.w SprFrame, Y
if !ENABLE_D8_FARORE_GRAPHICS == 1
      ; Adopt Companion Farore's facing for Playable Farore (zero turn pop).
      LDA.l D8Farore_LastDir : AND.b #$03 : ASL A : STA.b $2F
endif
  .swap_pos
    JSL FaroreSwap_SwapActorPositions
if !ENABLE_D8_FARORE_GRAPHICS == 1
    LDA.w SprMiscB, Y : BEQ .apply_farore
      PHX : TYX : JSL D8Farore_SyncRenderState : PLX
endif
    BRA .apply_farore
.no_slot_enter
  LDA.b $22 : STA.l FaroreSwap_AnchorX
  LDA.b $23 : STA.l FaroreSwap_AnchorX+1
  LDA.b $20 : STA.l FaroreSwap_AnchorY
  LDA.b $21 : STA.l FaroreSwap_AnchorY+1
.apply_farore
  LDA.b #!FaroreSwap_MaskId : STA.w !CurrentMask
  LDA.b #!FaroreSwap_GfxBank : STA.b !LinkGraphics
  LDA.b #$01 : STA.l FaroreSwap_Active
  LDA.b #!FaroreSwap_CooldownFrames : STA.l FaroreSwap_Cooldown
if !ENABLE_D8_FARORE_GRAPHICS == 1
  LDA.b #$00
  STA.l D8Farore_HoldActive
  STA.l D8Farore_HoldTouchGrace
  STA.l D8Farore_StuckTimer
endif
  JSL PlayerTransform
  JSL Palette_ArmorAndGloves
  SEC
  RTL

.to_link
  JSL FaroreSwap_RestoreLink
  LDA.b #!FaroreSwap_CooldownFrames : STA.l FaroreSwap_Cooldown
  JSL PlayerTransform
  SEC
  RTL
}

; Restores Link cleanly from L-swapped Playable Farore state.
; Requires DBR=$00, M/X=8.
FaroreSwap_RestoreLink:
{
  LDA.l FaroreSwap_Active : BEQ .apply_reset
  JSR FaroreSwap_FindPartnerSlot : BCC .apply_reset
    ; Capture Parked Link's saved facing ($10..$13 in SprGfx,Y) before
    ; D8Farore_CheckPlateAutoLatch overwrites SprGfx,Y with Farore's pose.
    LDA.w SprMiscB, Y : BEQ .use_cur_dir
    LDA.w SprGfx, Y : CMP.b #$10 : BCC .use_cur_dir
    CMP.b #$14 : BCS .use_cur_dir
      AND.b #$03 : ASL A
      BRA .have_link_dir
  .use_cur_dir
    LDA.b $2F
  .have_link_dir
    PHA
    JSL FaroreSwap_SwapActorPositions
if !ENABLE_D8_FARORE_GRAPHICS == 1
    LDA.w SprMiscB, Y : BEQ .pop_dir
      JSL D8Farore_CheckPlateAutoLatch
endif
  .pop_dir
    PLA : STA.b $2F
    LDA.b #$00 : STA.w SprFrame, Y
.apply_reset
  LDA.b #$00 : STA.l FaroreSwap_Active
if !ENABLE_D8_FARORE_GRAPHICS == 1
  JSL FaroreSwap_RestoreFaroreAuxPalette
endif
  JSL ResetToLinkGraphics
  JSL Palette_ArmorAndGloves
  RTL
}

; Per-frame L-Swap state machine tick.
; Safe from any caller (sets DBR=$00, M/X=8).
FaroreSwap_FrameTick:
{
  PHP : PHB
  LDA.b #$00 : PHA : PLB
  SEP #$30

  ; Keep FaroreSwap_Active, SP-6 Aux3 palette, and companion SprGfx synchronized
  ; if form was changed externally (e.g. player equipped Deku/Zora/Wolf/Minish).
  LDA.w !CurrentMask : CMP.b #!FaroreSwap_MaskId : BEQ .check_cooldown
    LDA.l FaroreSwap_Active : BEQ .check_cooldown
      LDA.b #$00 : STA.l FaroreSwap_Active
if !ENABLE_D8_FARORE_GRAPHICS == 1
      JSL FaroreSwap_RestoreFaroreAuxPalette
      JSR FaroreSwap_FindPartnerSlot : BCC .check_cooldown
        LDA.w SprGfx, Y : CMP.b #$10 : BCC .check_cooldown
        CMP.b #$14 : BCS .check_cooldown
          LDA.b #$00 : STA.w SprGfx, Y : STA.w SprFrame, Y
endif

.check_cooldown
  LDA.l FaroreSwap_Cooldown : BEQ .check_d8_latch
    DEC : STA.l FaroreSwap_Cooldown

.check_d8_latch
  ; Never allow FaroreSwap_PartnerReady ($7F5F70) to outlive partner scenes across exits/warps.
  JSL LinkGraphics_IsD8 : BCS .check_scene
if !ENABLE_D8_FARORE_GRAPHICS == 1 && defined("GARRISON_WIND_BELL_DEFINED")
  JSL D8Farore_IsPartnerAllowlisted : BCS .check_scene
endif
    LDA.b #$00 : STA.l FaroreSwap_PartnerReady

.check_scene
  JSR FaroreSwap_IsSceneEligible : BCS .scene_ok
    ; Left partner scene cleanly while swapped -> return player to Link form
    LDA.l FaroreSwap_Active : BEQ .clear_input
      LDA.b $10 : CMP.b #$07 : BEQ .exit_scene
      CMP.b #$09 : BNE .clear_input
.exit_scene
      LDA.b $11 : BNE .clear_input
      JSL FaroreSwap_RestoreLink
.clear_input
    LDA.b $F6 : AND.b #$20 : STA.l FaroreSwap_InputPrev
    BRA .done

.scene_ok
  JSR FaroreSwap_CanToggleNow : BCC .clear_input

.eligible
  ; Rising-edge L button check ($F6 bit 5 = $20) with cooldown gate
  LDA.b $F6 : AND.b #$20 : BEQ .no_press
  PHA
  LDA.l FaroreSwap_InputPrev : BNE .held
  LDA.l FaroreSwap_Cooldown : BNE .held
  PLA
  STA.l FaroreSwap_InputPrev
  JSL FaroreSwap_Toggle
  BRA .done

.held
  PLA
  STA.l FaroreSwap_InputPrev
  BRA .done

.no_press
  LDA.b #$00 : STA.l FaroreSwap_InputPrev

.done
  PLB : PLP
  RTL
}

if !ENABLE_D8_FARORE_GRAPHICS == 1
; ==============================================================================
; Parked Idle Link Sprite Support (Bank $61, Slot 3 CHR $CA/$CC/$CE & $EA/$EC/$EE)
; ==============================================================================
; While Playable Farore (!CurrentMask == #$0A) is active in a D8 partner room,
; Link's dynamic OBJ Page 0 VRAM ($4000..$43FF) holds farore_link.4bpp and SP-7
; holds FaroreLinkPalette. To keep Link visibly standing idle at his saved spot
; with zero runtime NMI DMA and zero pot/enemy bleed, D8 rooms statically overlay
; 6 x 16x16 7-color (plane 3 == 0) Minish Cap Link idle blocks into collision-free
; Slot 3 VRAM ($5CA0..$5CFF/$5DA0..$5DFF: $CA/$CC Down, $CE Up-Head;
; $5EA0..$5EFF/$5FA0..$5FFF: $EA Up-Body, $EC/$EE Side) — preserving Room $94
; EyeLaser ($C6..$C9/$D6..$D9) & LaserBeam ($C2/$D2/$E2/$F3), Room $93 CrystalSwitch
; ($E4/$F4), and Farore SideStrideB ($E8/$F8) — and sync SP-6 colors 1..7
; ($7EC4C2/$7EC6C2, exclusively owned by D8 Farore Aux2[3] while swapped) to
; Link's current mail ($7EF35B: Green/Blue/Red).
; ==============================================================================

; Called by D8Farore_OverlayBuffer with M=16, X=16, DBR=$7F.
; Copies 4 x 192 B ($00C0) contiguous chunks into $7F:1940/$1B40/$1D40/$1F40.
FaroreSwap_OverlayLinkBuffer:
{
  LDX.w #$00BE
.loop
  LDA.l FaroreSwap_LinkTilesRow0, X     : STA.w $1940, X ; VRAM $5CA0..$5CFF ($CA/$CC/$CE top)
  LDA.l FaroreSwap_LinkTilesRow1, X     : STA.w $1B40, X ; VRAM $5DA0..$5DFF ($CA/$CC/$CE bot)
  LDA.l FaroreSwap_LinkTilesRow0+$C0, X : STA.w $1D40, X ; VRAM $5EA0..$5EFF ($EA/$EC/$EE top)
  LDA.l FaroreSwap_LinkTilesRow1+$C0, X : STA.w $1F40, X ; VRAM $5FA0..$5FFF ($EA/$EC/$EE bot)
  DEX : DEX : BPL .loop
  RTL
}

; Called by D8Farore_OverlayVram with M=16, X=16 under forced blank & HDMA0 clear
; ($2115=$80, $4300=$1801 already configured).
FaroreSwap_OverlayLinkVram:
{
  SEP #$20
  LDA.b #FaroreSwap_LinkTilesRow0>>16 : STA.l $004304
  REP #$20
  LDA.w #$5CA0 : STA.l $002116
  LDA.w #FaroreSwap_LinkTilesRow0 : STA.l $004302
  LDA.w #$00C0 : STA.l $004305
  SEP #$20
  LDA.b #$01 : STA.l $00420B
  REP #$20
  LDA.w #$5DA0 : STA.l $002116
  LDA.w #FaroreSwap_LinkTilesRow1 : STA.l $004302
  LDA.w #$00C0 : STA.l $004305
  SEP #$20
  LDA.b #$01 : STA.l $00420B
  REP #$20
  LDA.w #$5EA0 : STA.l $002116
  LDA.w #FaroreSwap_LinkTilesRow0+$C0 : STA.l $004302
  LDA.w #$00C0 : STA.l $004305
  SEP #$20
  LDA.b #$01 : STA.l $00420B
  REP #$20
  LDA.w #$5FA0 : STA.l $002116
  LDA.w #FaroreSwap_LinkTilesRow1+$C0 : STA.l $004302
  LDA.w #$00C0 : STA.l $004305
  SEP #$20
  LDA.b #$01 : STA.l $00420B
  REP #$20
  RTL
}

; Writes Link's mail-matched 7 colors to SP-6 colors 1..7 (aux $7EC4C2 + live $7EC6C2)
; in D8 partner rooms. Never touches SP-6 colors 8..15 (dungeon pots/switches).
; Safe from any M/X/DBR/D; preserves A/X/Y/P.
FaroreSwap_ApplyParkedLinkPalette:
{
  PHP : REP #$30 : PHA : PHX
  JSL D8Farore_IsMember : BCC .done
  ; Base colors 1..5: White, Blond Hair/Trim, Brown Boots/Belt, Link Peach Skin, Outline
  LDX.w #$0008
.base_loop
  LDA.l FaroreSwap_ParkedLinkBasePal, X
  STA.l $7EC4C2, X : STA.l $7EC6C2, X
  DEX : DEX : BPL .base_loop
  ; Mail tunic bright/dark colors 6..7 from SRAM Armor ($7EF35B: 0=Green, 1=Blue, 2=Red)
  SEP #$20
  LDA.l $7EF35B : CMP.b #$03 : BCC + : LDA.b #$00 : +
  ASL A : ASL A
  REP #$20
  AND.w #$00FF : TAX
  LDA.l FaroreSwap_ParkedLinkMailPal, X
  STA.l $7EC4CC : STA.l $7EC6CC
  LDA.l FaroreSwap_ParkedLinkMailPal+2, X
  STA.l $7EC4CE : STA.l $7EC6CE
  SEP #$20
  LDA.l $7E0015 : INC A : STA.l $7E0015
.done
  REP #$30 : PLX : PLA : PLP
  RTL
}

; Restores Companion Farore's exact Aux2[3] ($1BD50A) colors 1..7 to SP-6 aux + live.
; Safe from any M/X/DBR/D; preserves A/X/Y/P.
FaroreSwap_RestoreFaroreAuxPalette:
{
  PHP : REP #$30 : PHA : PHX
  JSL D8Farore_IsMember : BCC .done
  LDX.w #$000C
.loop
  LDA.l $1BD50A, X
  STA.l $7EC4C2, X : STA.l $7EC6C2, X
  DEX : DEX : BPL .loop
  SEP #$20
  LDA.l $7E0015 : INC A : STA.l $7E0015
.done
  REP #$30 : PLX : PLA : PLP
  RTL
}

FaroreSwap_ParkedLinkBasePal:
  ; Slots 1..5: White ($7FFF), Gold Hair ($237E), Brown Boots/Belt ($1571),
  ; Link Peach Skin ($5F9F), Charcoal Outline ($14A5)
  dw $7FFF, $237E, $1571, $5F9F, $14A5

FaroreSwap_ParkedLinkMailPal:
  ; Slots 6..7 per mail ($7EF35B): bright tunic, dark tunic
  dw $0340, $0E06 ; 0 = Green Mail
  dw $7E00, $4100 ; 1 = Blue Mail
  dw $1CFF, $0014 ; 2 = Red Mail

; 6 x 16x16 (768 B, 2 x 384 B contiguous rows) 7-color Minish Cap Link idle tiles
; quantized from Bank $10 ($0040/$04C0 Down, $0080/$0840 Up, $0000/$0400 Side-Right),
; plane 3 == 0 guaranteed (OBJ6 colors 1..7, zero pot bleed).
FaroreSwap_LinkTilesRow0:
  db $00, $00, $07, $03, $18, $0F, $30, $1F, $28, $1F, $70, $3F, $60, $7F, $A8, $BF
  db $00, $00, $07, $00, $1F, $00, $3F, $00, $30, $00, $60, $00, $80, $00, $40, $00
  db $00, $00, $E0, $C0, $18, $F0, $0C, $F8, $14, $F8, $0E, $FC, $26, $FE, $55, $DD
  db $00, $00, $E0, $00, $F8, $00, $FC, $00, $0C, $00, $06, $00, $01, $00, $22, $00
  db $00, $00, $00, $00, $00, $00, $00, $00, $10, $00, $28, $18, $4F, $3F, $9F, $07
  db $00, $00, $00, $00, $00, $00, $00, $00, $10, $00, $30, $00, $7F, $00, $FF, $00
  db $00, $00, $00, $00, $00, $00, $00, $00, $08, $00, $14, $18, $F2, $FC, $F9, $E0
  db $00, $00, $00, $00, $00, $00, $00, $00, $08, $00, $0C, $00, $FE, $00, $FF, $00
  db $00, $00, $04, $03, $08, $07, $10, $0F, $30, $1F, $30, $1F, $B8, $BF, $38, $3F
  db $00, $00, $04, $00, $0B, $00, $1F, $00, $3F, $00, $3F, $00, $7F, $00, $FF, $00
  db $00, $00, $08, $F8, $04, $FC, $02, $FE, $0C, $FA, $0C, $F8, $1D, $FD, $1C, $FC
  db $00, $00, $00, $00, $E0, $00, $F8, $00, $FC, $00, $FC, $00, $FE, $00, $FF, $00
  db $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $10, $00, $28, $10, $4F, $3F
  db $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $10, $00, $38, $00, $7F, $00
  db $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $08, $00, $14, $08, $F2, $FC
  db $00, $00, $00, $00, $00, $00, $00, $00, $00, $00, $08, $00, $1C, $00, $FE, $00
  db $00, $00, $00, $07, $18, $1F, $30, $3F, $78, $7F, $78, $7F, $FF, $FF, $FF, $FF
  db $00, $00, $07, $00, $1F, $00, $3F, $00, $7F, $00, $7F, $00, $FF, $00, $FE, $00
  db $00, $00, $70, $F0, $04, $FC, $02, $FE, $91, $FF, $09, $EF, $26, $E6, $04, $C0
  db $00, $00, $C0, $00, $C0, $00, $80, $00, $80, $00, $10, $00, $18, $00, $3C, $00
  db $00, $00, $00, $00, $00, $00, $00, $00, $1F, $0F, $1F, $0D, $1C, $0B, $3C, $1B
  db $00, $00, $00, $00, $00, $00, $00, $00, $1F, $00, $1F, $00, $1F, $00, $37, $00
  db $00, $00, $00, $00, $00, $00, $00, $00, $E0, $C0, $F0, $E0, $E8, $70, $E8, $70
  db $00, $00, $00, $00, $00, $00, $00, $00, $E0, $00, $F0, $00, $E8, $00, $88, $00
assert pc()-FaroreSwap_LinkTilesRow0 == $0180
FaroreSwap_LinkTilesRow1:
  db $B0, $BF, $53, $3F, $5E, $36, $5E, $32, $36, $00, $18, $08, $0C, $0C, $00, $00
  db $40, $00, $40, $00, $49, $00, $45, $00, $3D, $00, $17, $00, $03, $00, $00, $00
  db $95, $9D, $0A, $0C, $3A, $2C, $7A, $4C, $6C, $00, $18, $10, $30, $30, $00, $00
  db $62, $00, $F2, $00, $D2, $00, $A2, $00, $BC, $00, $E8, $00, $C0, $00, $00, $00
  db $D6, $5F, $72, $0F, $1C, $07, $3F, $18, $3E, $1C, $1C, $00, $00, $00, $00, $00
  db $B8, $00, $7E, $00, $1F, $00, $27, $00, $22, $00, $1C, $00, $00, $00, $00, $00
  db $6B, $FA, $4E, $F0, $38, $E0, $FC, $18, $7C, $38, $38, $00, $00, $00, $00, $00
  db $1D, $00, $7E, $00, $F8, $00, $E4, $00, $44, $00, $38, $00, $00, $00, $00, $00
  db $BC, $BF, $7E, $77, $5F, $37, $2F, $17, $1F, $03, $0F, $0B, $07, $05, $01, $00
  db $7F, $00, $1F, $00, $4F, $00, $2F, $00, $1F, $00, $0F, $00, $07, $00, $01, $00
  db $3D, $FD, $7E, $EE, $FA, $EC, $F4, $E8, $F8, $C0, $F0, $D0, $E0, $A0, $80, $00
  db $FE, $00, $F8, $00, $F2, $00, $F4, $00, $F8, $00, $F0, $00, $E0, $00, $80, $00
  db $9F, $07, $B7, $3F, $70, $0F, $3C, $17, $1F, $0E, $0E, $00, $00, $00, $00, $00
  db $FF, $00, $D8, $00, $7F, $00, $2F, $00, $11, $00, $0E, $00, $00, $00, $00, $00
  db $F2, $EC, $EC, $F8, $08, $F0, $3C, $E8, $F8, $70, $70, $00, $00, $00, $00, $00
  db $FE, $00, $1C, $00, $F8, $00, $F4, $00, $88, $00, $70, $00, $00, $00, $00, $00
  db $FF, $6F, $F1, $61, $E9, $48, $ED, $44, $47, $08, $05, $00, $00, $00, $00, $00
  db $FE, $00, $FE, $00, $E7, $00, $EB, $00, $47, $00, $05, $00, $00, $00, $00, $00
  db $9C, $C8, $5A, $C0, $5A, $C0, $44, $C0, $48, $C0, $70, $A0, $00, $00, $00, $00
  db $34, $00, $2E, $00, $2E, $00, $3C, $00, $38, $00, $70, $00, $00, $00, $00, $00
  db $34, $1B, $14, $08, $0C, $00, $07, $00, $03, $00, $00, $00, $00, $00, $00, $00
  db $3F, $00, $1F, $00, $0F, $00, $07, $00, $03, $00, $00, $00, $00, $00, $00, $00
  db $88, $70, $90, $60, $E0, $00, $F0, $E0, $F0, $E0, $E0, $00, $00, $00, $00, $00
  db $F8, $00, $F0, $00, $E0, $00, $10, $00, $10, $00, $E0, $00, $00, $00, $00, $00
assert pc()-FaroreSwap_LinkTilesRow1 == $0180
endif

assert pc() <= $620000, "Masks/farore_form.asm exceeded Bank $61"

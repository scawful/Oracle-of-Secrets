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
  ; Solo D8 rooms $0096 (Boss) and $00B0 (Vault) forbid L-swap unless overridden.
  LDA.l FaroreSwap_AllowOverride : BNE .yes
  JSL LinkGraphics_IsD8 : BCC .check_partner
  LDA.b $A1 : BNE .partner_ok
  LDA.b $A0
  CMP.b #$96 : BEQ .no
  CMP.b #$B0 : BEQ .no
  .partner_ok
  JSR FaroreSwap_FindPartnerSlot : BCS .yes
  LDA.l FaroreSwap_PartnerReady  : BNE .yes
  LDA.l Crystals : AND.b #$80 : BNE .no  ; D8 Sky crystal already cleared -> solo
  BRA .yes
.check_partner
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
  LDA.w !CurrentMask : CMP.b #!FaroreSwap_MaskId : BEQ .to_link

  ; --- Enter Playable Farore ($0A) ---
  STA.l FaroreSwap_SavedMask
  LDA.b !LinkGraphics : STA.l FaroreSwap_SavedGfx

  JSR FaroreSwap_FindPartnerSlot : BCC .no_slot_enter
    JSL FaroreSwap_SwapActorPositions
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
    JSL FaroreSwap_SwapActorPositions
if !ENABLE_D8_FARORE_GRAPHICS == 1
    LDA.w SprMiscB, Y : BEQ .apply_reset
      JSL D8Farore_CheckPlateAutoLatch
endif
.apply_reset
  LDA.b #$00 : STA.l FaroreSwap_Active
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

  ; Keep AnchorRoom & FaroreSwap_Active synchronized if form was reset externally
  LDA.w !CurrentMask : CMP.b #!FaroreSwap_MaskId : BEQ .check_cooldown
    LDA.b #$00 : STA.l FaroreSwap_Active

.check_cooldown
  LDA.l FaroreSwap_Cooldown : BEQ .check_d8_latch
    DEC : STA.l FaroreSwap_Cooldown

.check_d8_latch
  ; Never allow FaroreSwap_PartnerReady ($7F5F70) to outlive D8 across exits/warps.
  JSL LinkGraphics_IsD8 : BCS .check_scene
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

assert pc() <= $620000, "Masks/farore_form.asm exceeded Bank $61"

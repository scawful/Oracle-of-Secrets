; =========================================================
; Native In-Game Debug, Cheat & Telemetry Console (Bank $6E)
; =========================================================
; Works on real SNES hardware, SNES Classic (Canoe & RetroArch), Retroid,
; and Mesen2 — zero external emulator bridge required and 0 B Bank $2B / $2D delta.
;
; Secret Unlock Combo (hidden from normal players):
;   Hold L + R and press Select (or X, RetroArch-safe) inside the Journal OR on the Quest screen.
;
; Controls inside Debug Console:
;   L / R             Switch tabs: STATE | CHEATS | WARPS
;   Up / Down         Move cursor / scroll list
;   Left / Right      Adjust custom hex Area/Room on WARPS rows 0..1 (hold Y for +/-$10)
;                     Switch tabs on STATE / CHEATS
;   A                 Run selected cheat or queue selected warp (auto-closes pause menu)
;   B / Start         Exit back to Pause Menu / Gameplay (handled by Menu_Journal)
;
; Bank $6E does NOT mirror low WRAM ($0000-$1FFF), so every $7E1000..$7E17FF
; tilemap write and $7E0100..$7E1FFF WRAM access uses 24-bit long addressing
; (or explicit DBR=$7E inside DebugMenu_GameplayTick_Long).
; =========================================================

pushpc
org $0296BA ; @hook module=Menu name=DebugMenu_RoomWarpHook kind=jml target=DebugMenu_RoomWarpHook_Long expected_m=8 expected_x=8 expected_exit_m=8 expected_exit_x=8 protected_size=4
  assert read4($0296BA) == $01FEB022, "Module07_15_04 ApplyGrayscaleFixed_Incremental moved"
  JML DebugMenu_RoomWarpHook_Long
assert pc() == $0296BE
pullpc

pushpc
org $6E8000 ; @manifest-org-bank=$6E
DebugMenu_Bank6EStart:

!DBG_PAL_WHITE = $2400                  ; Pal 1 crisp white on opaque black
!DBG_PAL_GRAY  = $3000                  ; Pal 4 muted silver-gray
!DBG_PAL_GOLD  = $3400                  ; Pal 5 bright gold
!DBG_PIP_ON    = $256A                  ; Pal 1 crisp white bullet dot
!DBG_PIP_ACT   = $356A                  ; Pal 5 bright gold bullet dot
!DBG_PIP_OFF   = $316A                  ; Pal 4 muted silver bullet dot
!DBG_ARROW_R   = $7419                  ; Pal 5 gold right-pointing triangle
!DBG_ARROW_L   = $3419                  ; Pal 5 gold left-pointing triangle

!DBG_CHEAT_CNT = 9
!DBG_WARP_CNT  = 22                     ; 2 custom hex dialers + 8 OW/SW + 12 UW presets
!DBG_VIS_ROWS  = 8

!DBG_P2_MAGIC_WORD = $2B7C              ; Matches Sprites/Players/player2.asm !P2_MAGIC
!DBG_P2_LEAD_PORT2 = $7FF462            ; Matches codex/beta2-coop P2_LeadPort2 (0 on solo)
!DBG_CREATE_MSG_PTRS = $0ED3EB
!DBG_LOAD_SPR_PROPS  = $00FC41
!DBG_RELOAD_OW_SPR   = $09C499

; ---------------------------------------------------------
; Entry: Open Debug Console from Journal or Quest Screen
; In: any M/X, any DBR. Out: SEP #$30, C set (input consumed), DBR preserved.
; ---------------------------------------------------------
DebugMenu_Open_Long:
{
  SEP #$30
  LDA.b #$01 : STA.l DebugMenu_Active
  LDA.b #$00
  STA.l DebugMenu_Tab
  STA.l DebugMenu_Cursor
  STA.l DebugMenu_Scroll
  STA.l DebugMenu_LastMsg
  STA.l $7E0207

  ; Seed custom hex Area & Room dialers from Link's live position
  LDA.l $7E008A : CMP.b #$C0 : BCC .area_ok
    LDA.b #$00
.area_ok
  STA.l DebugMenu_WarpArea
  LDA.l $7E00A0 : STA.l DebugMenu_WarpRoomLo
  LDA.l $7E00A1 : AND.b #$01 : STA.l DebugMenu_WarpRoomHi

  ; Full-screen 32x28 BG3 origin (matching Journal_OpenDefault_Long)
  REP #$20
  LDA.w #$FF00 : STA.b $EA
  SEP #$20
  LDA.b #!MENU_STATE_JOURNAL : STA.l $7E0200
  LDA.b #$2D : STA.l $7E012F            ; crisp chime SFX confirming secret unlock

  JSL DebugMenu_Draw_Long

  SEP #$30
  LDA.b $E5 : BNE .up_right
    LDA.b #$22 : BRA .up_set
.up_right
  LDA.b #$23
.up_set
  STA.l $7E0116
  LDA.b #$01 : STA.b $17
  SEC
  RTL
}

; ---------------------------------------------------------
; Per-frame input handler while DebugMenu_Active != 0.
; JML'd from Journal_Handler (after Journal_Handler's PLB).
; Out: SEP #$30, DBR preserved, returns to Menu_Journal via RTL.
; ---------------------------------------------------------
DebugMenu_Handler_Long:
{
  PHB : PHK : PLB
  SEP #$30

  ; Tab switch: L ($F6 bit 5) / R ($F6 bit 4)
  LDA.b $F6 : BIT.b #$20 : BNE .tab_prev
  BIT.b #$10 : BNE .tab_next

  ; On WARPS rows 0..1, Left/Right adjusts the custom hex dialer.
  ; On all other tabs/rows, Left/Right switches tabs (matching Journal UX).
  LDA.b $F4 : BIT.b #$03 : BEQ .chk_vert
    LDA.l DebugMenu_Tab : CMP.b #$02 : BNE .lr_tab
    LDA.l DebugMenu_Cursor : CMP.b #$02 : BCS .lr_tab
      JSR DebugMenu_AdjustCustomWarp_Near
      BRL .redraw_cursor_sfx
.lr_tab
    LDA.b $F4 : BIT.b #$02 : BNE .tab_prev
    BRA .tab_next

.chk_vert
  LDA.b $F4 : BIT.b #$08 : BNE .row_up
  BIT.b #$04 : BNE .row_down

  ; A button ($F6 bit 7): execute selected Cheat or Warp
  LDA.b $F6 : BPL .ret_idle
    BRL .press_a
.ret_idle
  PLB : RTL

.tab_prev
  LDA.l DebugMenu_Tab : DEC : BPL .set_tab
  LDA.b #$02 : BRA .set_tab
.tab_next
  LDA.l DebugMenu_Tab : INC : CMP.b #$03 : BCC .set_tab
  LDA.b #$00
.set_tab
  STA.l DebugMenu_Tab
  LDA.b #$00
  STA.l DebugMenu_Cursor
  STA.l DebugMenu_Scroll
  STA.l DebugMenu_LastMsg
  LDA.b #$06 : STA.l $7E012F            ; page turn SFX
  JSL DebugMenu_Draw_Long
  SEP #$30 : PLB : RTL

.row_up
  JSR DebugMenu_GetTabCount_Near        ; A = count (0 on STATE)
  BEQ .idle
  STA.b $0A
  LDA.l DebugMenu_Cursor : BEQ .wrap_bot
    DEC : BRA .apply_row
.wrap_bot
  LDA.b $0A : DEC : BRA .apply_row

.row_down
  JSR DebugMenu_GetTabCount_Near
  BEQ .idle
  STA.b $0A
  LDA.l DebugMenu_Cursor : INC : CMP.b $0A : BCC .apply_row
  LDA.b #$00

.apply_row
  STA.l DebugMenu_Cursor
  ; Clamp DebugMenu_Scroll so scroll <= cursor < scroll + !DBG_VIS_ROWS
  CMP.l DebugMenu_Scroll : BCS .chk_below
    STA.l DebugMenu_Scroll : BRA .redraw_cursor_sfx
.chk_below
  LDA.l DebugMenu_Scroll : CLC : ADC.b #(!DBG_VIS_ROWS-1)
  CMP.l DebugMenu_Cursor : BCS .redraw_cursor_sfx
    LDA.l DebugMenu_Cursor : SEC : SBC.b #(!DBG_VIS_ROWS-1)
    STA.l DebugMenu_Scroll

.redraw_cursor_sfx
  LDA.b #$20 : STA.l $7E012F
  JSL DebugMenu_Draw_Long
.idle
  SEP #$30 : PLB : RTL

.press_a
  LDA.l DebugMenu_Tab
  CMP.b #$01 : BEQ .do_cheat
  CMP.b #$02 : BEQ .do_warp
    ; On STATE tab, A refreshes live telemetry readout
    LDA.b #$20 : STA.l $7E012F
    JSL DebugMenu_Draw_Long
    SEP #$30 : PLB : RTL
.do_cheat
  JSR DebugMenu_ExecCheat_Near
  JSL DebugMenu_Draw_Long
  SEP #$30 : PLB : RTL
.do_warp
  JSR DebugMenu_ExecWarp_Near
  JSL DebugMenu_Draw_Long
  SEP #$30 : PLB : RTL
}

; Out: A = entry count for active DebugMenu_Tab (0 for STATE). M/X=8.
DebugMenu_GetTabCount_Near:
{
  LDA.l DebugMenu_Tab
  CMP.b #$01 : BEQ .c
  CMP.b #$02 : BEQ .w
  LDA.b #$00 : RTS
.c
  LDA.b #!DBG_CHEAT_CNT : RTS
.w
  LDA.b #!DBG_WARP_CNT : RTS
}

; ---------------------------------------------------------
; Left/Right custom hex dialer for WARPS rows 0 (Area) & 1 (Room).
; Hold Y ($F0 bit 6) for +/-$10 fast stepping. M/X=8.
; ---------------------------------------------------------
DebugMenu_AdjustCustomWarp_Near:
{
  LDA.b $F0 : AND.b #$40 : BEQ .step_one
    LDA.b #$10 : BRA .have_step
.step_one
  LDA.b #$01
.have_step
  STA.b $00                             ; $00 = step magnitude ($01 or $10)

  LDA.l DebugMenu_Cursor : BNE .adj_room

  ; Row 0: Custom OW/SW Area ($00..$BF)
  LDA.b $F4 : BIT.b #$01 : BNE .area_inc
    LDA.l DebugMenu_WarpArea : SEC : SBC.b $00 : BPL .area_store
    CLC : ADC.b #$C0 : BRA .area_store
.area_inc
    LDA.l DebugMenu_WarpArea : CLC : ADC.b $00
    CMP.b #$C0 : BCC .area_store
    SEC : SBC.b #$C0
.area_store
  STA.l DebugMenu_WarpArea
  RTS

.adj_room
  ; Row 1: Custom UW Room ($0000..$013F, 320 expanded rooms)
  REP #$20
  LDA.b $00 : AND.w #$00FF : STA.b $02
  LDA.l DebugMenu_WarpRoomLo            ; 16-bit LE ($7EC9EA..$7EC9EB)
  SEP #$20
  LDX.b $F4 : TXA : BIT.b #$01 : BNE .room_inc
    REP #$20
    LDA.l DebugMenu_WarpRoomLo : SEC : SBC.b $02 : BPL .room_store
    CLC : ADC.w #$0140 : BRA .room_store
.room_inc
    REP #$20
    LDA.l DebugMenu_WarpRoomLo : CLC : ADC.b $02
    CMP.w #$0140 : BCC .room_store
    SEC : SBC.w #$0140
.room_store
  STA.l DebugMenu_WarpRoomLo
  SEP #$20
  RTS
}

; ---------------------------------------------------------
; Auto-close Pause Menu so queued gameplay op runs on next frame. M/X=8.
; ---------------------------------------------------------
DebugMenu_RequestClose_Near:
{
  LDA.b #$00 : STA.l DebugMenu_Active
  REP #$20
  LDA.w #$FF12 : STA.b $EA
  SEP #$20
  LDA.b #!MENU_STATE_INIT_SCROLL_DOWN : STA.l $7E0200
  RTS
}

; ---------------------------------------------------------
; Tab 1: Execute selected cheat (DebugMenu_Cursor 0..8). M/X=8.
; ---------------------------------------------------------
DebugMenu_ExecCheat_Near:
{
  LDA.l DebugMenu_Cursor
  CMP.b #!DBG_CHEAT_CNT : BCC .ok
    RTS
.ok
  ASL : TAX
  JMP (.jt, X)

.jt
  dw .c0_full_kit
  dw .c1_refill
  dw .c2_keys
  dw .c3_songs_soar
  dw .c4_time_plus6
  dw .c5_gamestate
  dw .c6_inf_hpmp
  dw .c7_coop_swap
  dw .c8_reload_caches

.c0_full_kit
  ; Non-destructive full testing kit (matches Util/item_cheat.asm, preserves Crystals/GameState/OOSPROG)
  LDA.b #$50 : STA.l Bombs
  LDA.b #$02 : STA.l MagicPowder
               STA.l Gloves
               STA.l Armor
               STA.l MagicUsage
               STA.l Boomerang
               STA.l Mirror
               STA.l CustomRods
  LDA.b #$01 : STA.l FireRod
               STA.l IceRod
               STA.l BunnyHood
               STA.l DekuMask
               STA.l ZoraMask
               STA.l WolfMask
               STA.l StoneMask
               STA.l Book
               STA.l Somaria
               STA.l Boots
               STA.l Flippers
               STA.l BottleIndex
               STA.l Hookshot
               STA.l RocsFeather
               STA.l Lamp
               STA.l Hammer
               STA.l Pearl
               STA.l FishingRod
               STA.l PortalRodOwned
               STA.l GoldstarOwned
               STA.l ByrnaOwned
               STA.l BombchuOwned
               STA.l SwitchHookOwned
               STA.l GaroMaskOwned
if defined("COL21_ITEMS_SRAM_DEFINED")
               STA.l ClockworkBeetleOwned
               STA.l ThunderRodOwned
               STA.l LensOfTruthOwned
               STA.l FaroresWindOwned
endif
  LDA.b #$A5 : STA.l GoldstarInventoryVersion
  LDA.b #!BOMBCHU_AMMO_MAX : STA.l BombchuAmmo
  LDA.b #$04 : STA.l Sword
               STA.l SwordStoryBlade
  LDA.l SwordSlotFlags
  AND.b #!SwordSlot_HeavyEquipped^$FF
  ORA.b #(!SwordSlot_Initialized|!SwordSlot_HeavyOwned|!SwordSlot_HeavyReforged)
  STA.l SwordSlotFlags
  LDA.b #$03 : STA.l Shield
               STA.l Bow
               STA.l Bottle1
  LDA.b #$05 : STA.l Bottle2
  LDA.b #$04 : STA.l Bottle3
  LDA.b #$06 : STA.l Bottle4
  LDA.b #$32 : STA.l Arrows
  LDA.b #$E7 : STA.l Rupees : STA.l RupeesDisplay
  LDA.b #$03 : STA.l RupeesGoal : STA.l RupeesDisplay+1
  LDA.b #$6E : STA.l Ability
  LDA.b #$A0 : STA.l MAXHP : STA.l CurrentHealth : STA.l HeartRefill
  LDA.b #$80 : STA.l MagicPower
  LDA.b #$07 : STA.l Flute
  LDA.b #$BF : STA.l SongBits
  LDA.l SideQuestProgress2 : ORA.b #!SideQuest2_EponaSong : STA.l SideQuestProgress2
  LDA.b #!SKY_SOARING_LEARNED : STA.l SkySoaringLearned
  LDA.b #$01 : STA.l DebugMenu_LastMsg
  LDA.b #$2B : STA.l $7E012F
  RTS

.c1_refill
  LDA.l MAXHP : BNE + : LDA.b #$18 : STA.l MAXHP : +
  STA.l CurrentHealth : STA.l HeartRefill
  LDA.b #$80 : STA.l MagicPower
  LDA.b #$50 : STA.l Bombs
  LDA.b #$32 : STA.l Arrows
  LDA.b #!BOMBCHU_AMMO_MAX : STA.l BombchuAmmo
  LDA.b #$E7 : STA.l Rupees : STA.l RupeesDisplay
  LDA.b #$03 : STA.l RupeesGoal : STA.l RupeesDisplay+1
  LDA.b #$02 : STA.l DebugMenu_LastMsg
  LDA.b #$2B : STA.l $7E012F
  RTS

.c2_keys
  LDA.l $7EF36F : CMP.b #$09 : BCS .key_cap
    INC : STA.l $7EF36F
.key_cap
  ; Sync the active dungeon's key slot through the shared saver (same as the
  ; vanilla SaveDungeonKeys hooks): $00..$1A -> $7EF37C+ID/2 ($02 keeps its own
  ; byte), $1C/$1E and $20..$3E -> their expansion slots, $FF/odd/>= $40 skipped.
  ; Preserves P and X.
  JSL OOSX_SaveDungeonKeys
  LDA.b #$FF : STA.l BigKeySet1 : STA.l BigKeySet2
  LDA.b #$03 : STA.l DebugMenu_LastMsg
  LDA.b #$2B : STA.l $7E012F
  RTS

.c3_songs_soar
  LDA.b #$07 : STA.l Flute
  LDA.b #$BF : STA.l SongBits
  LDA.l SideQuestProgress2 : ORA.b #!SideQuest2_EponaSong : STA.l SideQuestProgress2
  LDA.b #!SKY_SOARING_LEARNED : STA.l SkySoaringLearned
  LDA.b #$04 : STA.l DebugMenu_LastMsg
  LDA.b #$2B : STA.l $7E012F
  RTS

.c4_time_plus6
  LDA.l TimeState.Hours : CLC : ADC.b #$06
  CMP.b #$18 : BCC .hr_ok
    SEC : SBC.b #$18
.hr_ok
  STA.l TimeState.Hours
  LDA.b #$00 : STA.l TimeState.Minutes
  LDA.b #$FF : STA.l HudClockLastMinutes
  LDA.b #$05 : STA.l DebugMenu_PendingOp
  LDA.b #$05 : STA.l DebugMenu_LastMsg
  LDA.b #$2B : STA.l $7E012F
  RTS

.c5_gamestate
  LDA.l GameState : INC : AND.b #$03 : STA.l GameState
  LDA.b #$06 : STA.l DebugMenu_LastMsg
  LDA.b #$2B : STA.l $7E012F
  RTS

.c6_inf_hpmp
  LDA.l DebugMenu_Flags : EOR.b #$01 : STA.l DebugMenu_Flags
  LDA.b #$07 : STA.l DebugMenu_LastMsg
  LDA.b #$2B : STA.l $7E012F
  RTS

.c7_coop_swap
  LDA.l P2_Magic : CMP.b #!DBG_P2_MAGIC_WORD&$FF : BNE .no_p2
  LDA.l P2_Magic+1 : CMP.b #!DBG_P2_MAGIC_WORD>>8 : BNE .no_p2
    LDA.l !DBG_P2_LEAD_PORT2 : AND.b #$01 : EOR.b #$01
    STA.l !DBG_P2_LEAD_PORT2
    LDA.b #$09 : STA.l DebugMenu_LastMsg
    LDA.b #$2B : STA.l $7E012F
    RTS
.no_p2
  LDA.b #$0C : STA.l DebugMenu_LastMsg  ; "P2 NOT JOINED"
  LDA.b #$3C : STA.l $7E012F
  RTS

.c8_reload_caches
  LDA.b #$04 : STA.l DebugMenu_PendingOp
  LDA.b #$08 : STA.l DebugMenu_LastMsg
  LDA.b #$2B : STA.l $7E012F
  JSR DebugMenu_RequestClose_Near
  RTS
}

; ---------------------------------------------------------
; Tab 2: Execute selected warp (DebugMenu_Cursor 0..21). M/X=8.
; ---------------------------------------------------------
DebugMenu_ExecWarp_Near:
{
  LDA.l DebugMenu_Cursor
  BEQ .custom_ow
  CMP.b #$01 : BEQ .custom_uw
  CMP.b #!DBG_WARP_CNT : BCC .preset
  RTS

.custom_ow
  LDA.l DebugMenu_WarpArea : STA.l DebugMenu_TargetArea
  LDA.b #$01 : STA.l DebugMenu_PendingOp
  BRA .queued

.custom_uw
  ; Room fall requires Link to already be indoors ($7E001B != 0)
  LDA.l $7E001B : BNE .uw_ok
    LDA.b #$0B : STA.l DebugMenu_LastMsg ; "NEED INDOORS FIRST"
    LDA.b #$3C : STA.l $7E012F
    RTS
.uw_ok
  LDA.l DebugMenu_WarpRoomLo : STA.l DebugMenu_TargetRoomLo
  LDA.l DebugMenu_WarpRoomHi : STA.l DebugMenu_TargetRoomHi
  LDA.b #$03 : STA.l DebugMenu_PendingOp
  BRA .queued

.preset
  ; Preset index = cursor - 2 (0..19), 6 bytes per row:
  ;   +0: kind (1=OW/SW area, 2=UW entrance)
  ;   +1: param (OW area or Entrance ID lo)
  ;   +2: world ($00 or $40 for UW entrance; 0 for OW)
  ;   +3: pad (0)
  ;   +4: name_ptr (word in Bank $6E)
  SEC : SBC.b #$02
  REP #$30
  AND.w #$00FF : ASL : STA.b $00        ; *2
  ASL : CLC : ADC.b $00                 ; *4 + *2 = *6
  CLC : ADC.w #DebugMenu_WarpPresets : TAY
  SEP #$20
  LDA.w $0000, Y : STA.l DebugMenu_PendingOp
  LDA.w $0001, Y : STA.l DebugMenu_TargetArea
  LDA.w $0002, Y : STA.l DebugMenu_TargetRoomLo
  LDA.b #$00     : STA.l DebugMenu_TargetRoomHi
  SEP #$10

.queued
  LDA.b #$0A : STA.l DebugMenu_LastMsg  ; "WARP QUEUED"
  LDA.b #$2B : STA.l $7E012F
  JSR DebugMenu_RequestClose_Near
  RTS
}

; =========================================================
; Master 32x28 BG3 Renderer for Debug Console (Bank $6E)
; Writes $7E1000..$7E17FF completely. Out: SEP #$30, DBR preserved.
; =========================================================
DebugMenu_Draw_Long:
{
  PHB : PHK : PLB
  SEP #$30
  LDA.b #$00 : STA.l $7E0207

  ; Sanitize tab
  LDA.l DebugMenu_Tab : CMP.b #$03 : BCC .tab_ok
    LDA.b #$00 : STA.l DebugMenu_Tab
.tab_ok

  ; 1. Draw opaque 32x28 Oracle double frame
  JSR DebugMenu_DrawFrame_Near

  ; 2. Draw Tab Header Bar (Row 2) + Control Legend (Row 25)
  JSR DebugMenu_DrawTabs_Near

  REP #$30
  LDA.w #!DBG_PAL_GRAY : STA.b $06
  LDX.w #menu_offset(25,3)
  LDY.w #Dbg_LegendStr
  JSR DebugMenu_DrawCStr_Near

  ; 3. Dispatch active tab body
  SEP #$30
  LDA.l DebugMenu_Tab
  CMP.b #$01 : BEQ .t_cheats
  CMP.b #$02 : BEQ .t_warps
    JSR DebugMenu_DrawStateTab_Near
    BRA .done
.t_cheats
    JSR DebugMenu_DrawCheatsTab_Near
    BRA .done
.t_warps
    JSR DebugMenu_DrawWarpsTab_Near
.done
  SEP #$30
  PLB
  RTL
}

; ---------------------------------------------------------
; Frame + Tabs + String/Hex/Dec Helpers (DBR = $6E, long writes to $7E1000)
; ---------------------------------------------------------
DebugMenu_DrawFrame_Near:
{
  REP #$30
  LDA.w #$3417
  LDX.w #$00FE
.fill
  STA.l $7E1000, X : STA.l $7E1100, X : STA.l $7E1200, X : STA.l $7E1300, X
  STA.l $7E1400, X : STA.l $7E1500, X : STA.l $7E1600, X : STA.l $7E1700, X
  DEX #2 : BPL .fill

  LDX.w #$0036
.top_bot
  LDA.w #$3831 : STA.l $7E1000+menu_offset(0,2), X
  LDA.w #$3821 : STA.l $7E1000+menu_offset(1,2), X
  LDA.w #$B821 : STA.l $7E1000+menu_offset(26,2), X
  LDA.w #$B831 : STA.l $7E1000+menu_offset(27,2), X
  LDA.w #$303F
  STA.l $7E1000+menu_offset(3,2), X
  STA.l $7E1000+menu_offset(22,2), X
  DEX #2 : BPL .top_bot

  ; Corners
  LDA.w #$3800 : STA.l $7E1000+menu_offset(0,0)
  LDA.w #$3801 : STA.l $7E1000+menu_offset(0,1)
  LDA.w #$7801 : STA.l $7E1000+menu_offset(0,30)
  LDA.w #$7800 : STA.l $7E1000+menu_offset(0,31)

  LDA.w #$3810 : STA.l $7E1000+menu_offset(1,0)
  LDA.w #$3811 : STA.l $7E1000+menu_offset(1,1)
  LDA.w #$7811 : STA.l $7E1000+menu_offset(1,30)
  LDA.w #$7810 : STA.l $7E1000+menu_offset(1,31)

  LDA.w #$B810 : STA.l $7E1000+menu_offset(26,0)
  LDA.w #$B811 : STA.l $7E1000+menu_offset(26,1)
  LDA.w #$F811 : STA.l $7E1000+menu_offset(26,30)
  LDA.w #$F810 : STA.l $7E1000+menu_offset(26,31)

  LDA.w #$B800 : STA.l $7E1000+menu_offset(27,0)
  LDA.w #$B801 : STA.l $7E1000+menu_offset(27,1)
  LDA.w #$F801 : STA.l $7E1000+menu_offset(27,30)
  LDA.w #$F800 : STA.l $7E1000+menu_offset(27,31)

  ; Vertical edges (rows 2..25)
  LDX.w #menu_offset(2,0)
  LDY.w #24
.sides
  LDA.w #$3832 : STA.l $7E1000, X
  LDA.w #$3820 : STA.l $7E1002, X
  LDA.w #$7820 : STA.l $7E103C, X
  LDA.w #$7832 : STA.l $7E103E, X
  TXA : CLC : ADC.w #$0040 : TAX
  DEY : BNE .sides
  RTS
}

DebugMenu_DrawTabs_Near:
{
  SEP #$30
  ; Tab 0: STATE (col 4..8, arrows 3 & 9)
  LDA.l DebugMenu_Tab : BNE .t0_off
    REP #$30
    LDA.w #!DBG_ARROW_R : STA.l $7E1000+menu_offset(2,3)
    LDA.w #!DBG_ARROW_L : STA.l $7E1000+menu_offset(2,9)
    LDA.w #!DBG_PAL_GOLD : BRA .t0_go
.t0_off
  REP #$30
  LDA.w #!DBG_PAL_GRAY
.t0_go
  STA.b $06
  LDX.w #menu_offset(2,4)
  LDY.w #Dbg_Tab0Str
  JSR DebugMenu_DrawCStr_Near

  ; Tab 1: CHEATS (col 13..18, arrows 12 & 19)
  SEP #$20
  LDA.l DebugMenu_Tab : CMP.b #$01 : BNE .t1_off
    REP #$30
    LDA.w #!DBG_ARROW_R : STA.l $7E1000+menu_offset(2,12)
    LDA.w #!DBG_ARROW_L : STA.l $7E1000+menu_offset(2,19)
    LDA.w #!DBG_PAL_GOLD : BRA .t1_go
.t1_off
  REP #$30
  LDA.w #!DBG_PAL_GRAY
.t1_go
  STA.b $06
  LDX.w #menu_offset(2,13)
  LDY.w #Dbg_Tab1Str
  JSR DebugMenu_DrawCStr_Near

  ; Tab 2: WARPS (col 23..27, arrows 22 & 28)
  SEP #$20
  LDA.l DebugMenu_Tab : CMP.b #$02 : BNE .t2_off
    REP #$30
    LDA.w #!DBG_ARROW_R : STA.l $7E1000+menu_offset(2,22)
    LDA.w #!DBG_ARROW_L : STA.l $7E1000+menu_offset(2,28)
    LDA.w #!DBG_PAL_GOLD : BRA .t2_go
.t2_off
  REP #$30
  LDA.w #!DBG_PAL_GRAY
.t2_go
  STA.b $06
  LDX.w #menu_offset(2,23)
  LDY.w #Dbg_Tab2Str
  JSR DebugMenu_DrawCStr_Near
  RTS
}

; In: M/X=16, X = tilemap offset, Y = Bank $6E null-terminated ASCII string, $06 = pal word.
; Out: M/X=16, X advanced past string.
DebugMenu_DrawCStr_Near:
{
  SEP #$20
.loop
  LDA.w $0000, Y : BEQ .done
  INY
  JSR DebugMenu_AsciiToTile_Near        ; returns M=16 tile word in A
  STA.l $7E1000, X
  INX #2
  SEP #$20
  BRA .loop
.done
  REP #$20
  RTS
}

; In: M=8, X=16, $06 = pal word. Out: M=16, X=16, A = tile word.
DebugMenu_AsciiToTile_Near:
{
  CMP.b #$41 : BCC .not_alpha
  CMP.b #$5B : BCS .not_alpha
    SEC : SBC.b #$41
    REP #$20 : AND.w #$00FF : CLC : ADC.w #$0150 : ORA.b $06 : RTS
.not_alpha
  CMP.b #$30 : BCC .not_digit
  CMP.b #$3A : BCS .not_digit
    SEC : SBC.b #$30
    REP #$20 : AND.w #$00FF : CLC : ADC.w #$0170 : ORA.b $06 : RTS
.not_digit
  CMP.b #$3A : BNE .not_colon           ; ':'
    REP #$20 : LDA.w #$016B : ORA.b $06 : RTS
.not_colon
  CMP.b #$2E : BNE .not_dot             ; '.'
    REP #$20 : LDA.w #$016A : ORA.b $06 : RTS
.not_dot
  CMP.b #$2D : BNE .space               ; '-'
    REP #$20 : LDA.w #$003F : ORA.b $06 : RTS
.space
  REP #$20 : LDA.w #$0017 : ORA.b $06 : RTS
}

; Draw 1 hex nibble (low 4 bits of 8-bit A) at $7E1000+X. In: M=8, X=16, $06=pal. Out: M=16, X+=2.
DebugMenu_DrawNibble_Near:
{
  AND.b #$0F
  CMP.b #$0A : BCS .hex_alpha
    REP #$20 : AND.w #$00FF : CLC : ADC.w #$0170 : ORA.b $06
    STA.l $7E1000, X : INX #2 : RTS
.hex_alpha
  SEC : SBC.b #$0A
  REP #$20 : AND.w #$00FF : CLC : ADC.w #$0150 : ORA.b $06
  STA.l $7E1000, X : INX #2 : RTS
}

; Draw 8-bit hex byte (2 digits) at $7E1000+X. In: M=8, X=16, A=val, $06=pal. Out: M=16, X+=4. Clobbers $00.
DebugMenu_DrawHex8_Near:
{
  STA.b $00
  LSR #4
  JSR DebugMenu_DrawNibble_Near
  SEP #$20
  LDA.b $00
  JSR DebugMenu_DrawNibble_Near
  RTS
}

; Safe 16-bit hex drawer. In: M=16, X=16, A=val, $06=pal. Out: M=16, X+=8.
DebugMenu_DrawHex16Safe_Near:
{
  PHA
  XBA                                   ; high byte into low byte
  SEP #$20
  JSR DebugMenu_DrawHex8_Near
  PLA                                   ; M=16 after DrawHex8
  SEP #$20
  JSR DebugMenu_DrawHex8_Near
  RTS
}

; Draw 2-digit zero-padded decimal (00..99). In: M=8, X=16, A=val, $06=pal. Out: M=16, X+=4. Clobbers $00, Y.
DebugMenu_DrawDec2_Near:
{
  LDY.w #$0000
.tens
  CMP.b #10 : BCC .done_tens
  SEC : SBC.b #10 : INY : BRA .tens
.done_tens
  STA.b $00
  REP #$20
  TYA : AND.w #$00FF : CLC : ADC.w #$0170 : ORA.b $06
  STA.l $7E1000, X : INX #2
  LDA.b $00 : AND.w #$00FF : CLC : ADC.w #$0170 : ORA.b $06
  STA.l $7E1000, X : INX #2
  RTS
}

; Draw footer feedback string from DebugMenu_LastMsg at Row 23, col 3. In: M/X=16.
DebugMenu_DrawFooterStatus_Near:
{
  SEP #$20
  LDA.l DebugMenu_LastMsg
  CMP.b #13 : BCC .msg_ok
    LDA.b #$00
.msg_ok
  REP #$30
  AND.w #$00FF : ASL : TAY
  LDA.w Dbg_StatusPtrs, Y : TAY
  LDA.w #!DBG_PAL_GOLD : STA.b $06
  LDX.w #menu_offset(23,3)
  JSR DebugMenu_DrawCStr_Near
  RTS
}

; ---------------------------------------------------------
; Tab 0: STATE (Live Telemetry / Bug-Report Card for Screenshots!)
; ---------------------------------------------------------
DebugMenu_DrawStateTab_Near:
{
  REP #$30
  ; Row 4: Title banner
  LDA.w #!DBG_PAL_GOLD : STA.b $06
  LDX.w #menu_offset(4,3)
  LDY.w #Dbg_StateBannerStr
  JSR DebugMenu_DrawCStr_Near

  ; Row 6: "AREA:XX  ROOM:XXXX  IND:XX"
  LDA.w #!DBG_PAL_GOLD : STA.b $06
  LDX.w #menu_offset(6,3) : LDY.w #Dbg_LblArea : JSR DebugMenu_DrawCStr_Near
  LDA.w #!DBG_PAL_WHITE : STA.b $06
  SEP #$20 : LDA.l $7E008A : JSR DebugMenu_DrawHex8_Near

  LDA.w #!DBG_PAL_GOLD : STA.b $06
  LDX.w #menu_offset(6,12) : LDY.w #Dbg_LblRoom : JSR DebugMenu_DrawCStr_Near
  LDA.w #!DBG_PAL_WHITE : STA.b $06
  LDA.l $7E00A0 : JSR DebugMenu_DrawHex16Safe_Near

  LDA.w #!DBG_PAL_GOLD : STA.b $06
  LDX.w #menu_offset(6,23) : LDY.w #Dbg_LblInd : JSR DebugMenu_DrawCStr_Near
  LDA.w #!DBG_PAL_WHITE : STA.b $06
  SEP #$20 : LDA.l $7E001B : JSR DebugMenu_DrawHex8_Near

  ; Row 8: "POS X:XXXX  Y:XXXX  LYR:XX"
  LDA.w #!DBG_PAL_GOLD : STA.b $06
  LDX.w #menu_offset(8,3) : LDY.w #Dbg_LblPosX : JSR DebugMenu_DrawCStr_Near
  LDA.w #!DBG_PAL_WHITE : STA.b $06
  LDA.l $7E0022 : JSR DebugMenu_DrawHex16Safe_Near

  LDA.w #!DBG_PAL_GOLD : STA.b $06
  LDX.w #menu_offset(8,14) : LDY.w #Dbg_LblPosY : JSR DebugMenu_DrawCStr_Near
  LDA.w #!DBG_PAL_WHITE : STA.b $06
  LDA.l $7E0020 : JSR DebugMenu_DrawHex16Safe_Near

  LDA.w #!DBG_PAL_GOLD : STA.b $06
  LDX.w #menu_offset(8,22) : LDY.w #Dbg_LblLyr : JSR DebugMenu_DrawCStr_Near
  LDA.w #!DBG_PAL_WHITE : STA.b $06
  SEP #$20 : LDA.l $7E00EE : JSR DebugMenu_DrawHex8_Near

  ; Row 10: "WLD:XX GS:XX P1:XX P2:XX"
  LDA.w #!DBG_PAL_GOLD : STA.b $06
  LDX.w #menu_offset(10,3) : LDY.w #Dbg_LblWld : JSR DebugMenu_DrawCStr_Near
  LDA.w #!DBG_PAL_WHITE : STA.b $06
  SEP #$20 : LDA.l SavedWorld : JSR DebugMenu_DrawHex8_Near

  LDA.w #!DBG_PAL_GOLD : STA.b $06
  LDX.w #menu_offset(10,10) : LDY.w #Dbg_LblGs : JSR DebugMenu_DrawCStr_Near
  LDA.w #!DBG_PAL_WHITE : STA.b $06
  SEP #$20 : LDA.l GameState : JSR DebugMenu_DrawHex8_Near

  LDA.w #!DBG_PAL_GOLD : STA.b $06
  LDX.w #menu_offset(10,16) : LDY.w #Dbg_LblPrg1 : JSR DebugMenu_DrawCStr_Near
  LDA.w #!DBG_PAL_WHITE : STA.b $06
  SEP #$20 : LDA.l OOSPROG : JSR DebugMenu_DrawHex8_Near

  LDA.w #!DBG_PAL_GOLD : STA.b $06
  LDX.w #menu_offset(10,22) : LDY.w #Dbg_LblPrg2 : JSR DebugMenu_DrawCStr_Near
  LDA.w #!DBG_PAL_WHITE : STA.b $06
  SEP #$20 : LDA.l StoryProgress2 : JSR DebugMenu_DrawHex8_Near

  ; Row 12: "CRYS:XX  PEND:XX  KEYS:XX"
  LDA.w #!DBG_PAL_GOLD : STA.b $06
  LDX.w #menu_offset(12,3) : LDY.w #Dbg_LblCrys : JSR DebugMenu_DrawCStr_Near
  LDA.w #!DBG_PAL_WHITE : STA.b $06
  SEP #$20 : LDA.l Crystals : JSR DebugMenu_DrawHex8_Near

  LDA.w #!DBG_PAL_GOLD : STA.b $06
  LDX.w #menu_offset(12,12) : LDY.w #Dbg_LblPend : JSR DebugMenu_DrawCStr_Near
  LDA.w #!DBG_PAL_WHITE : STA.b $06
  SEP #$20 : LDA.l Pendants : JSR DebugMenu_DrawHex8_Near

  LDA.w #!DBG_PAL_GOLD : STA.b $06
  LDX.w #menu_offset(12,21) : LDY.w #Dbg_LblKeys : JSR DebugMenu_DrawCStr_Near
  LDA.w #!DBG_PAL_WHITE : STA.b $06
  SEP #$20 : LDA.l $7EF36F : JSR DebugMenu_DrawHex8_Near

  ; Row 14: "MASK:XX  TIME:HH:MM  SNG:XX"
  LDA.w #!DBG_PAL_GOLD : STA.b $06
  LDX.w #menu_offset(14,3) : LDY.w #Dbg_LblMask : JSR DebugMenu_DrawCStr_Near
  LDA.w #!DBG_PAL_WHITE : STA.b $06
  SEP #$20 : LDA.l $7E02B2 : JSR DebugMenu_DrawHex8_Near

  LDA.w #!DBG_PAL_GOLD : STA.b $06
  LDX.w #menu_offset(14,11) : LDY.w #Dbg_LblTime : JSR DebugMenu_DrawCStr_Near
  LDA.w #!DBG_PAL_WHITE : STA.b $06
  SEP #$20 : LDA.l TimeState.Hours : JSR DebugMenu_DrawDec2_Near
  LDA.w #$016B : ORA.b $06 : STA.l $7E1000, X : INX #2 ; ':'
  SEP #$20 : LDA.l TimeState.Minutes : JSR DebugMenu_DrawDec2_Near

  LDA.w #!DBG_PAL_GOLD : STA.b $06
  LDX.w #menu_offset(14,22) : LDY.w #Dbg_LblSng : JSR DebugMenu_DrawCStr_Near
  LDA.w #!DBG_PAL_WHITE : STA.b $06
  SEP #$20 : LDA.l SongBits : JSR DebugMenu_DrawHex8_Near

  ; Row 16: "HP:XX-XX  MP:XX  SOAR:XX"
  LDA.w #!DBG_PAL_GOLD : STA.b $06
  LDX.w #menu_offset(16,3) : LDY.w #Dbg_LblHp : JSR DebugMenu_DrawCStr_Near
  LDA.w #!DBG_PAL_WHITE : STA.b $06
  SEP #$20 : LDA.l CurrentHealth : JSR DebugMenu_DrawHex8_Near
  LDA.w #$003F : ORA.b $06 : STA.l $7E1000, X : INX #2 ; '-'
  SEP #$20 : LDA.l MAXHP : JSR DebugMenu_DrawHex8_Near

  LDA.w #!DBG_PAL_GOLD : STA.b $06
  LDX.w #menu_offset(16,13) : LDY.w #Dbg_LblMp : JSR DebugMenu_DrawCStr_Near
  LDA.w #!DBG_PAL_WHITE : STA.b $06
  SEP #$20 : LDA.l MagicPower : JSR DebugMenu_DrawHex8_Near

  LDA.w #!DBG_PAL_GOLD : STA.b $06
  LDX.w #menu_offset(16,20) : LDY.w #Dbg_LblSoar : JSR DebugMenu_DrawCStr_Near
  LDA.w #!DBG_PAL_WHITE : STA.b $06
  SEP #$20 : LDA.l SkySoaringLearned : JSR DebugMenu_DrawHex8_Near

  ; Row 18: "COOP:ON/OFF  LEAD:P1/P2"
  LDA.w #!DBG_PAL_GOLD : STA.b $06
  LDX.w #menu_offset(18,3) : LDY.w #Dbg_LblCoop : JSR DebugMenu_DrawCStr_Near
  LDA.l P2_Magic : CMP.w #!DBG_P2_MAGIC_WORD : BNE .coop_off
    LDA.w #!DBG_PAL_WHITE : STA.b $06
    LDY.w #Dbg_OnStr : JSR DebugMenu_DrawCStr_Near
    BRA .draw_lead
.coop_off
  LDA.w #!DBG_PAL_GRAY : STA.b $06
  LDY.w #Dbg_OffStr : JSR DebugMenu_DrawCStr_Near
.draw_lead
  LDA.w #!DBG_PAL_GOLD : STA.b $06
  LDX.w #menu_offset(18,16) : LDY.w #Dbg_LblLead : JSR DebugMenu_DrawCStr_Near
  LDA.w #!DBG_PAL_WHITE : STA.b $06
  SEP #$20 : LDA.l !DBG_P2_LEAD_PORT2 : AND.b #$01 : BNE .lead_p2
    REP #$20 : LDY.w #Dbg_P1Str : BRA .lead_go
.lead_p2
    REP #$20 : LDY.w #Dbg_P2Str
.lead_go
  JSR DebugMenu_DrawCStr_Near

  ; Row 20: "INF HP-MP:ON/OFF  MOD:XX"
  LDA.w #!DBG_PAL_GOLD : STA.b $06
  LDX.w #menu_offset(20,3) : LDY.w #Dbg_LblInf : JSR DebugMenu_DrawCStr_Near
  SEP #$20 : LDA.l DebugMenu_Flags : BIT.b #$01 : BEQ .inf_off
    REP #$20 : LDA.w #!DBG_PAL_GOLD : STA.b $06
    LDY.w #Dbg_OnStr : BRA .inf_go
.inf_off
    REP #$20 : LDA.w #!DBG_PAL_GRAY : STA.b $06
    LDY.w #Dbg_OffStr
.inf_go
  JSR DebugMenu_DrawCStr_Near

  LDA.w #!DBG_PAL_GOLD : STA.b $06
  LDX.w #menu_offset(20,20) : LDY.w #Dbg_LblDng : JSR DebugMenu_DrawCStr_Near
  LDA.w #!DBG_PAL_WHITE : STA.b $06
  SEP #$20 : LDA.l $7E040C : JSR DebugMenu_DrawHex8_Near

  ; Row 23: Hint / Screenshot prompt
  LDA.w #!DBG_PAL_GOLD : STA.b $06
  LDX.w #menu_offset(23,3)
  LDY.w #Dbg_StateFooterStr
  JSR DebugMenu_DrawCStr_Near
  RTS
}

; ---------------------------------------------------------
; Tab 1: CHEATS (9 Scrollable Tester Actions)
; ---------------------------------------------------------
DebugMenu_DrawCheatsTab_Near:
{
  REP #$30
  LDA.w #!DBG_PAL_GOLD : STA.b $06
  LDX.w #menu_offset(4,3)
  LDY.w #Dbg_CheatBannerStr
  JSR DebugMenu_DrawCStr_Near

  ; Scroll indicators
  SEP #$30
  LDA.l DebugMenu_Scroll : BEQ .no_up
    REP #$30 : LDA.w #!DBG_PAL_GOLD : STA.b $06
    LDX.w #menu_offset(5,27) : LDY.w #Dbg_UpStr : JSR DebugMenu_DrawCStr_Near
    SEP #$30
.no_up
  LDA.l DebugMenu_Scroll : CLC : ADC.b #!DBG_VIS_ROWS
  CMP.b #!DBG_CHEAT_CNT : BCS .no_dn
    REP #$30 : LDA.w #!DBG_PAL_GOLD : STA.b $06
    LDX.w #menu_offset(21,27) : LDY.w #Dbg_DnStr : JSR DebugMenu_DrawCStr_Near
    SEP #$30
.no_dn

  STZ.b $0F                             ; slot 0..7
.loop
  SEP #$30
  LDA.l DebugMenu_Scroll : CLC : ADC.b $0F
  CMP.b #!DBG_CHEAT_CNT : BCC .ok
    BRL .done_rows
.ok
  STA.b $04                             ; entry index 0..8

  REP #$30
  LDA.b $0F : AND.w #$00FF : XBA : LSR
  CLC : ADC.w #menu_offset(6,0) : STA.b $02

  SEP #$20
  LDA.b $04 : CMP.l DebugMenu_Cursor : BNE .not_sel
    REP #$20
    LDX.b $02
    LDA.w #!DBG_ARROW_R : STA.l $7E1006, X
    LDA.w #!DBG_PAL_GOLD : STA.b $06
    BRA .pip
.not_sel
  REP #$20
  LDA.w #!DBG_PAL_WHITE : STA.b $06

.pip
  LDX.b $02
  LDA.w #!DBG_PIP_ACT : STA.l $7E1008, X

  ; Draw cheat label at col 6 ($02 + 12)
  LDA.b $02 : CLC : ADC.w #12 : TAX
  LDA.b $04 : AND.w #$00FF : ASL : TAY
  LDA.w Dbg_CheatNamePtrs, Y : TAY
  JSR DebugMenu_DrawCStr_Near

  ; Right-side live badge for dynamic rows (Time=4, GameState=5, InfHP=6)
  SEP #$20
  LDA.b $04 : CMP.b #$04 : BEQ .badge_time
  CMP.b #$05 : BEQ .badge_gs
  CMP.b #$06 : BEQ .badge_inf
  BRL .next

.badge_time
  REP #$20
  LDA.w #!DBG_PAL_WHITE : STA.b $06
  LDA.b $02 : CLC : ADC.w #48 : TAX     ; col 24: "HH:MM"
  SEP #$20 : LDA.l TimeState.Hours : JSR DebugMenu_DrawDec2_Near
  LDA.w #$016B : ORA.b $06 : STA.l $7E1000, X : INX #2
  SEP #$20 : LDA.l TimeState.Minutes : JSR DebugMenu_DrawDec2_Near
  BRA .next

.badge_gs
  REP #$20
  LDA.w #!DBG_PAL_WHITE : STA.b $06
  LDA.b $02 : CLC : ADC.w #52 : TAX     ; col 26: "XX"
  SEP #$20 : LDA.l GameState : JSR DebugMenu_DrawHex8_Near
  BRA .next

.badge_inf
  LDA.l DebugMenu_Flags : BIT.b #$01 : BEQ .inf_off_b
    REP #$20 : LDA.w #!DBG_PAL_GOLD : STA.b $06
    LDA.b $02 : CLC : ADC.w #52 : TAX : LDY.w #Dbg_OnStr
    JSR DebugMenu_DrawCStr_Near
    BRA .next
.inf_off_b
  REP #$20 : LDA.w #!DBG_PAL_GRAY : STA.b $06
  LDA.b $02 : CLC : ADC.w #50 : TAX : LDY.w #Dbg_OffStr
  JSR DebugMenu_DrawCStr_Near

.next
  SEP #$30
  INC.b $0F
  LDA.b $0F : CMP.b #!DBG_VIS_ROWS : BCS .done_rows
  BRL .loop
.done_rows
  REP #$30
  JSR DebugMenu_DrawFooterStatus_Near
  RTS
}

; ---------------------------------------------------------
; Tab 2: WARPS (2 Custom Hex Dialers + 20 OW/SW/UW Presets)
; ---------------------------------------------------------
DebugMenu_DrawWarpsTab_Near:
{
  REP #$30
  LDA.w #!DBG_PAL_GOLD : STA.b $06
  LDX.w #menu_offset(4,3)
  LDY.w #Dbg_WarpBannerStr
  JSR DebugMenu_DrawCStr_Near

  SEP #$30
  LDA.l DebugMenu_Scroll : BEQ .no_up
    REP #$30 : LDA.w #!DBG_PAL_GOLD : STA.b $06
    LDX.w #menu_offset(5,27) : LDY.w #Dbg_UpStr : JSR DebugMenu_DrawCStr_Near
    SEP #$30
.no_up
  LDA.l DebugMenu_Scroll : CLC : ADC.b #!DBG_VIS_ROWS
  CMP.b #!DBG_WARP_CNT : BCS .no_dn
    REP #$30 : LDA.w #!DBG_PAL_GOLD : STA.b $06
    LDX.w #menu_offset(21,27) : LDY.w #Dbg_DnStr : JSR DebugMenu_DrawCStr_Near
    SEP #$30
.no_dn

  STZ.b $0F
.loop
  SEP #$30
  LDA.l DebugMenu_Scroll : CLC : ADC.b $0F
  CMP.b #!DBG_WARP_CNT : BCC .ok
    BRL .done_rows
.ok
  STA.b $04                             ; entry index 0..21

  REP #$30
  LDA.b $0F : AND.w #$00FF : XBA : LSR
  CLC : ADC.w #menu_offset(6,0) : STA.b $02

  SEP #$20
  LDA.b $04 : CMP.l DebugMenu_Cursor : BNE .not_sel
    REP #$20
    LDX.b $02
    LDA.w #!DBG_ARROW_R : STA.l $7E1006, X
    LDA.w #!DBG_PAL_GOLD : STA.b $06
    BRA .row_kind
.not_sel
  REP #$20
  LDA.w #!DBG_PAL_WHITE : STA.b $06

.row_kind
  SEP #$20
  LDA.b $04 : BEQ .draw_custom_ow
  CMP.b #$01 : BEQ .draw_custom_uw
  BRA .draw_preset

.draw_custom_ow
  REP #$20
  LDX.b $02 : LDA.w #!DBG_PIP_ON : STA.l $7E1008, X
  LDA.b $02 : CLC : ADC.w #12 : TAX
  LDY.w #Dbg_CustomOwStr : JSR DebugMenu_DrawCStr_Near
  LDA.w #!DBG_PAL_GOLD : STA.b $06
  LDA.b $02 : CLC : ADC.w #52 : TAX     ; col 26: "XX"
  SEP #$20 : LDA.l DebugMenu_WarpArea : JSR DebugMenu_DrawHex8_Near
  BRL .next

.draw_custom_uw
  REP #$20
  LDX.b $02 : LDA.w #!DBG_PIP_ON : STA.l $7E1008, X
  LDA.b $02 : CLC : ADC.w #12 : TAX
  LDY.w #Dbg_CustomUwStr : JSR DebugMenu_DrawCStr_Near
  LDA.w #!DBG_PAL_GOLD : STA.b $06
  LDA.b $02 : CLC : ADC.w #48 : TAX     ; col 24: "XXXX"
  LDA.l DebugMenu_WarpRoomLo : JSR DebugMenu_DrawHex16Safe_Near
  BRL .next

.draw_preset
  ; Entry offset = (idx - 2) * 6
  SEC : SBC.b #$02
  REP #$30
  AND.w #$00FF : ASL : STA.b $00
  ASL : CLC : ADC.b $00
  CLC : ADC.w #DebugMenu_WarpPresets : TAY
  STY.b $08                             ; stash preset pointer

  ; Pip color: Gold for OW/SW (kind=1), Green for UW/Dungeon (kind=2)
  LDX.b $02
  SEP #$20
  LDA.w $0000, Y : CMP.b #$02 : BEQ .pip_uw
    REP #$20 : LDA.w #!DBG_PIP_ACT : BRA .store_pip
.pip_uw
    REP #$20 : LDA.w #!DBG_PIP_ON
.store_pip
  STA.l $7E1008, X

  ; Name at col 6
  LDA.b $02 : CLC : ADC.w #12 : TAX
  LDY.b $08 : LDA.w $0004, Y : TAY
  JSR DebugMenu_DrawCStr_Near

  ; Right tag at col 24..27: "OWXX" or "ENXX"
  LDA.w #!DBG_PAL_GRAY : STA.b $06
  LDA.b $02 : CLC : ADC.w #48 : TAX
  LDY.b $08
  SEP #$20
  LDA.w $0000, Y : CMP.b #$02 : BEQ .tag_en
    REP #$20 : LDY.w #Dbg_OwTagStr : BRA .tag_draw
.tag_en
    REP #$20 : LDY.w #Dbg_EnTagStr
.tag_draw
  JSR DebugMenu_DrawCStr_Near
  LDY.b $08
  SEP #$20 : LDA.w $0001, Y : JSR DebugMenu_DrawHex8_Near

.next
  SEP #$30
  INC.b $0F
  LDA.b $0F : CMP.b #!DBG_VIS_ROWS : BCS .done_rows
  BRL .loop
.done_rows
  REP #$30
  JSR DebugMenu_DrawFooterStatus_Near
  RTS
}

; =========================================================
; Per-Frame Gameplay Tick (called from P2_Tick on BOTH solo & co-op paths)
; Ultra-low-overhead fast path (~18 cycles) when idle.
; Preserves A, X, Y, P, DBR.
; =========================================================
DebugMenu_GameplayTick_Long:
{
  PHP
  SEP #$20
  PHA
  LDA.l DebugMenu_Flags : ORA.l DebugMenu_PendingOp : BNE .active
    PLA : PLP : RTL

.active
  PLA                                   ; restore original A lo before full save
  REP #$30
  PHA : PHX : PHY
  PHB
  SEP #$30
  LDA.b #$7E : PHA : PLB                ; DBR = $7E for safe WRAM & hardware access

  ; 1. Infinite HP + MP toggle (active in Modes $07/$09/$0B only)
  LDA.l DebugMenu_Flags : BIT.b #$01 : BEQ .chk_op
    LDA.b $10
    CMP.b #$07 : BEQ .do_inf
    CMP.b #$09 : BEQ .do_inf
    CMP.b #$0B : BNE .chk_op
.do_inf
    LDA.l MAXHP : BEQ + : STA.l CurrentHealth : +
    LDA.b #$80 : STA.l MagicPower

.chk_op
  LDA.l DebugMenu_PendingOp : BNE .have_op
    BRL .done
.have_op
  ; Wait until menu closes cleanly back into playable gameplay (Submode == $00)
  LDA.b $10
  CMP.b #$07 : BEQ .mode_ok
  CMP.b #$09 : BEQ .mode_ok
  CMP.b #$0B : BEQ .mode_ok
    BRL .done
.mode_ok
  LDA.b $11 : BEQ .exec_op
    BRL .done

.exec_op
  LDA.l DebugMenu_PendingOp
  PHA
  LDA.b #$00 : STA.l DebugMenu_PendingOp
  PLA
  CMP.b #$01 : BNE + : BRL .op1_ow_warp : +
  CMP.b #$02 : BNE + : BRL .op2_uw_entrance : +
  CMP.b #$03 : BNE + : BRL .op3_uw_fall : +
  CMP.b #$04 : BNE + : BRL .op4_reload_caches : +
  CMP.b #$05 : BNE + : BRL .op5_sync_time_pal : +
  BRL .done

; --- Op 1: Native Overworld / Special Overworld cached-exit warp (Module $08) ---
.op1_ow_warp
  LDA.l DebugMenu_TargetArea : CMP.b #$C0 : BCC .ow_area_ok
    BRL .done
.ow_area_ok
  ; Preserve DP scratch $00-$05
  REP #$20
  LDA.b $00 : PHA : LDA.b $02 : PHA : LDA.b $04 : PHA

  SEP #$20
  LDA.l DebugMenu_TargetArea : STA.b $8A : STA.w $040A
  REP #$20
  SEP #$10
  JSL NewOverworld_SetCameraBounds      ; M16/X8 -> fills $0600..$0607, $0610..$0617
  REP #$20

  ; Safe center-interior spawn ($0604+$80, $0600+$A0)
  LDA.w $0604 : CLC : ADC.w #$0080 : STA.b $04 ; Link X
  LDA.w $0600 : CLC : ADC.w #$00A0 : STA.b $02 ; Link Y

  LDA.l DebugMenu_TargetArea : AND.w #$00FF
  STA.w $C140 : STA.w $C14C
  LDA.w #$0016 : STA.w $C142
  LDA.b $02 : STA.w $C148               ; Link Y
  LDA.b $04 : STA.w $C14A               ; Link X
  LDA.b $02 : CLC : ADC.w #$001F : STA.w $C150
  LDA.b $04 : CLC : ADC.w #$0007 : STA.w $C152

  ; ScrollY = clamp(LinkY - $50, $0600, $0602)
  LDA.b $02 : SEC : SBC.w #$0050 : BCC .sy_lo
  CMP.w $0600 : BCC .sy_lo
  CMP.w $0602 : BCC .sy_ok
  LDA.w $0602 : BRA .sy_ok
.sy_lo
  LDA.w $0600
.sy_ok
  STA.w $C144 : STA.b $00

  ; ScrollX = clamp(LinkX - $78, $0604, $0606)
  LDA.b $04 : SEC : SBC.w #$0078 : BCC .sx_lo
  CMP.w $0604 : BCC .sx_lo
  CMP.w $0606 : BCC .sx_ok
  LDA.w $0606 : BRA .sx_ok
.sx_lo
  LDA.w $0604
.sx_ok
  STA.w $C146 : STA.b $02

  ; TilemapOrigin ($C14E)
  LDA.b $00 : SEC : SBC.w $0600 : AND.w #$FFF0 : ASL #3 : STA.b $00
  LDA.b $02 : SEC : SBC.w $0604 : AND.w #$FFF0 : LSR #3 : ORA.b $00
  STA.w $C14E

  ; Copy camera bounds
  LDA.w $0600 : STA.w $C154 : LDA.w $0602 : STA.w $C156
  LDA.w $0604 : STA.w $C158 : LDA.w $0606 : STA.w $C15A
  LDA.w $0610 : STA.w $C15C : LDA.w $0612 : STA.w $C15E
  LDA.w $0614 : STA.w $C160 : LDA.w $0616 : STA.w $C162

  SEP #$20
  LDA.l DebugMenu_TargetArea : CMP.b #$40 : BCC .gfx_lw
  CMP.b #$80 : BCS .gfx_lw
    REP #$20 : LDA.w #$2100 : BRA .gfx_set
.gfx_lw
  REP #$20 : LDA.w #$2000
.gfx_set
  STA.w $C164 : STZ.w $C166
  STZ.w $C168 : STZ.w $C16A : STZ.w $C16C : STZ.w $C16E : STZ.w $C170
  STZ.w $0696 : STZ.w $0698
  LDA.w #!GoronCheckpoint_CacheRoom : STA.b $A0
  STZ.w $010A : STZ.w $04AA : STZ.w $0FFF

  PLA : STA.b $04 : PLA : STA.b $02 : PLA : STA.b $00

  SEP #$20
  LDA.l DebugMenu_TargetArea : CMP.b #$40 : BCC .sw_zero
  CMP.b #$80 : BCS .sw_zero
    LDA.b #$40 : BRA .sw_set
.sw_zero
  LDA.b #$00
.sw_set
  STA.l SavedWorld
  STZ.w $03F0 : STZ.b $3A
  STZ.w $0300 : STZ.w $0301 : STZ.w $037A
  STZ.b $5D : STZ.w $03EF : STZ.w $02E4
  STZ.b $B0 : STZ.b $11
  LDA.b #$80 : STA.b $13
  STZ.b $9B
  LDA.b #$08 : STA.b $10                ; Module $08: LoadOverworldFromUnderworld
  BRL .done

; --- Op 2: Native Dungeon / Interior Entrance Warp (Module $06) ---
.op2_uw_entrance
  LDA.l DebugMenu_TargetRoomLo : STA.l SavedWorld
  LDA.l DebugMenu_TargetArea   : STA.w $010E
  LDA.l DebugMenu_TargetRoomHi : STA.w $010F
  LDA.b #$01 : STA.w $010A : STA.b $1B  ; skip OW exit recache, mark indoors
  STZ.w $04AA : STZ.w $04AB             ; select EntranceData ($010E), not SpawnPointData
  STZ.w $03F0 : STZ.b $3A
  STZ.w $0300 : STZ.w $0301 : STZ.w $037A
  STZ.b $5D : STZ.w $03EF : STZ.w $02E4
  STZ.b $B0 : STZ.b $11
  LDA.b #$80 : STA.b $13
  STZ.b $9B
  LDA.b #$06 : STA.b $10                ; Module $06: UnderworldLoad
  BRL .done

; --- Op 3: Native Dungeon Room Fall (Submode $15, indoors only) ---
.op3_uw_fall
  LDA.b $10 : CMP.b #$07 : BNE .done
  LDA.l DebugMenu_SafeLandMode : BNE +
    LDA.b #$01 : STA.l DebugMenu_SafeLandMode
  +
  JSL DebugMenu_TriggerRoomWarp_Long
  BRA .done

; --- Op 4: Reload Message & Sprite Runtime Caches ---
.op4_reload_caches
  REP #$30
  JSL !DBG_CREATE_MSG_PTRS
  JSL !DBG_LOAD_SPR_PROPS
  SEP #$20
  LDA.b $1B : BNE .done
    REP #$30
    JSL !DBG_RELOAD_OW_SPR
  BRA .done

; --- Op 5: Sync Time-of-Day HUD & Palette Outdoors ---
.op5_sync_time_pal
  LDA.b #$FF : STA.l HudClockLastMinutes
  LDA.b $1B : BNE .done
    JSL TimeSystem_PalStage1|$800000

.done
  PLB
  REP #$30
  PLY : PLX : PLA
  PLP
  RTL
}

; =========================================================
; DebugMenu_TriggerRoomWarp_Long
; Safe dungeon room warp entry shared by Debug Console Op 3 & Util/item_cheat.asm.
; Preconditions: $7E0010 == $07, DebugMenu_TargetRoomLo/Hi & DebugMenu_SafeLandMode set.
; Exit: DBR, D, M/X, stack preserved.
; =========================================================
DebugMenu_TriggerRoomWarp_Long:
{
  PHP : PHB : PHD
  PEA.w $0000 : PLD
  PEA.w $7E7E : PLB : PLB
  SEP #$30

  ; Copy full 16-bit previous room $A0 -> $A2 so Underworld_AdjustCameraArbitrary
  ; computes clean bank-aware deltas across dungeon superblocks ($00xx <-> $01xx).
  LDA.b $A0 : STA.b $A2
  LDA.b $A1 : STA.b $A3
  LDA.l DebugMenu_TargetRoomLo : STA.b $A0
  LDA.l DebugMenu_TargetRoomHi : STA.b $A1

  ; Reset volatile player, transition, shutter/door, water/dive, and curtain state.
  STZ.b $24 : STZ.b $25
  STZ.b $4B : STZ.b $4D : STZ.b $4E
  STZ.b $55 : STZ.b $57 : STZ.b $5B : STZ.b $5C : STZ.b $5D : STZ.b $5E
  STZ.b $6C : STZ.b $B0 : STZ.b $EE
  STZ.w $02E4 : STZ.w $0345 : STZ.w $0372 : STZ.w $03F3
  STZ.w $0412 : STZ.w $0418 : STZ.w $0458 : STZ.w $045C : STZ.w $0468
  STZ.w $0641 : STZ.w $0642 : STZ.w $068E : STZ.w $0690
  STZ.w $0AAB : STZ.w $0AB9 : STZ.w $0ABA : STZ.w $0FFC

  LDA.b #$15 : STA.b $11                ; Submode $15: Module07_15_WarpPad

  PLD : PLB : PLP
  RTL
}

; =========================================================
; DebugMenu_RoomWarpHook_Long
; Hooked at $0296BA (Module07_15_04_SyncRoomPropsAndBuildOverlay, M=8, X=8, DBR=$02).
; Runs 3 phases when DebugMenu_SafeLandMode != 0:
;   Phase 0 (mode 1/2 -> 3/4): Pause incremental sprite upload, PrepTransAuxGfx + BGC34 DMA.
;   Phase 1 (mode 3/4 -> 5/6): Keep incremental sprite upload paused + BGC56 DMA.
;   Phase 2 (mode 5/6 -> 0): Restore sprite tiles ($7F0000) via LoadNewSpriteGFXSet, restart $0412=0,
;     run interior 3x3 COLMAPA/B auto-land (or explicit XY), sync quadrant, bounds, $0618..$061F, $99/$9A.
; =========================================================
DebugMenu_RoomWarpHook_Long:
{
  LDA.l DebugMenu_SafeLandMode : BNE .active
  JSL $01FEB0                           ; ApplyGrayscaleFixed_Incremental (vanilla path)
  JML $0296BE

.active
  CMP.b #$03 : BCS .not_phase0
  ; --- Phase 0: pause incremental sprite upload so $7F0000 BG tiles don't go to SP VRAM ---
  CLC : ADC.b #$02 : STA.l DebugMenu_SafeLandMode
  LDA.b #$10 : STA.l $7E0412
  STZ.b $19
  PHB
  LDA.b #$00 : PHA : PLB                ; Bank $00 mirror for PrepTransAuxGfx
  JSL $00DF1A                           ; PrepTransAuxGfx
  PLB
  LDA.b #$09 : STA.b $17 : STA.l $7E0710 ; NMI_UpdateBGChar3and4
  JML $0296EB

.not_phase0
  CMP.b #$05 : BCS .phase2
  ; --- Phase 1: keep sprite incremental upload paused & queue BGC5/6 DMA ---
  CLC : ADC.b #$02 : STA.l DebugMenu_SafeLandMode
  LDA.b #$10 : STA.l $7E0412
  STZ.b $19
  LDA.b #$0A : STA.b $17 : STA.l $7E0710 ; NMI_UpdateBGChar5and6
  JML $0296EB

.phase2
  PHA                                   ; preserve mode (5/6) across LoadNewSpriteGFXSet ($0C clobbered)
  LDA.b #$00 : STA.l DebugMenu_SafeLandMode
  PHB
  LDA.b #$00 : PHA : PLB                ; Bank $00 for LoadNewSpriteGFXSet
  JSL $00E031                           ; LoadNewSpriteGFXSet ($7E7800 -> $7F0000), returns SEP #$30
  PLB                                   ; restore caller DBR=$02
  PLA                                   ; A = saved mode (5/6)
  PHB
  PEA.w $7E7E : PLB : PLB               ; DBR=$7E for WRAM/bounds/water cleanup
  STZ.w $0412                           ; restart Graphics_IncrementalVRAMUpload across steps $05..$0E
  STZ.b $19
  STA.b $0C                             ; $0C = mode (bit 0: 1=auto-land, 0=explicit XY)

  LDA.b $0C : LSR A : BCS .auto_land
    REP #$20
    LDA.l DebugMenu_SafeLandX : AND.w #$01FF : STA.b $04
    LDA.l DebugMenu_SafeLandY : AND.w #$01FF : STA.b $06
    JMP .have_local_xy

.auto_land
  STZ.b $0D                             ; pass = 0 (dry), 1 (shallow $09), 2 (deep $08)
.pass_loop
  LDA.b #$26 : STA.b $02                ; ty = 38 down to 14 step -2
.ty_loop
  LDA.b #$12 : STA.b $00                ; tx = 18 up to 42 step +2
.tx_loop
  REP #$30                              ; M=16, X=16
  LDA.b $02 : AND.w #$00FF
  ASL #6
  STA.b $0E
  LDA.b $00 : AND.w #$00FF : ORA.b $0E
  TAX
  SEP #$20                              ; M=8, X=16
  JSR DebugMenu_ChkWarpCell_Near
  BCS .found_cell
  SEP #$10                              ; M=8, X=8
  LDA.b $00 : CLC : ADC.b #$02 : STA.b $00
  CMP.b #$2C : BCC .tx_loop
  LDA.b $02 : SEC : SBC.b #$02 : STA.b $02
  CMP.b #$0E : BCS .ty_loop
  INC.b $0D
  LDA.b $0D : CMP.b #$03 : BCC .pass_loop

  REP #$20 : SEP #$10
  LDA.w #$00F8 : STA.b $04
  LDA.w #$0138 : STA.b $06
  BRA .have_local_xy

.found_cell
  REP #$20 : SEP #$10                   ; M=16, X=8
  LDA.b $00 : AND.w #$00FF : ASL #3 : STA.b $04
  LDA.b $02 : AND.w #$00FF : ASL #3 : STA.b $06

.have_local_xy
  ; 16-bit room world origin baseX ($08/$062C), baseY ($0A/$062E)
  LDA.b $A0 : AND.w #$000F : ASL A : XBA
  STA.b $08 : STA.w $062C
  LDA.b $A0 : AND.w #$0FF0 : LSR A : LSR A : LSR A : XBA
  STA.b $0A : STA.w $062E

  LDA.b $08 : CLC : ADC.b $04 : STA.b $22
  LDA.b $0A : CLC : ADC.b $06 : STA.b $20

  SEP #$20                              ; M=8, X=8
  LDA.b $05 : AND.b #$01 : STA.b $A9
  LDA.b $07 : AND.b #$01 : ASL A : STA.b $AA
  JSL $02B5DC                           ; Underworld_AdjustForRoomLayout -> M=8, X=8, DBR=$7E

  REP #$20                              ; M=16, X=8
  LDA.b $0A
  LDX.b $AA : BEQ +
    CLC : ADC.w #$0100
  +
  STA.b $0C
  STA.w $0600
  CLC : ADC.w #$0010 : STA.w $0604
  LDA.b $0A : STA.w $0602
  CLC : ADC.w #$0110 : STA.w $0606

  LDA.b $08
  LDX.b $A9 : BEQ +
    CLC : ADC.w #$0100
  +
  STA.b $0E
  STA.w $0608
  STA.w $060C
  LDA.b $08 : STA.w $060A
  CLC : ADC.w #$0100 : STA.w $060E

  STZ.w $0610
  LDA.w #$0110 : STA.w $0612
  STZ.w $0614
  LDA.w #$0100 : STA.w $0616
  LDA.w #$01F8 : STA.b $EC

  ; Compute clamped room-local camera offsets cy_off ($00) and cx_off ($02)
  LDA.b $06 : CMP.w #$0068 : BCS +
    LDA.w #$0000 : BRA ++
  +
    SEC : SBC.w #$0068
  ++
  STA.b $00
  STZ.b $0C
  LDA.w #$0110 : STA.b $0E
  LDA.b $A7 : AND.w #$00FF : BNE .clamp_y
    LDA.b $AA : AND.w #$00FF : BNE +
      LDA.w #$0010 : STA.b $0E
      BRA .clamp_y
    +
      LDA.w #$0100 : STA.b $0C
.clamp_y
  LDA.b $00
  CMP.b $0C : BCS + : LDA.b $0C : +
  CMP.b $0E : BCC + : LDA.b $0E : +
  STA.b $00

  LDA.b $04 : CMP.w #$0078 : BCS +
    LDA.w #$0000 : BRA ++
  +
    SEC : SBC.w #$0078
  ++
  STA.b $02
  STZ.b $0C
  LDA.w #$0100 : STA.b $0E
  LDA.b $A6 : AND.w #$00FF : BNE .clamp_x
    LDA.b $A9 : AND.w #$00FF : BNE +
      STZ.b $0E
      BRA .clamp_x
    +
      LDA.w #$0100 : STA.b $0C
.clamp_x
  LDA.b $02
  CMP.b $0C : BCS + : LDA.b $0C : +
  CMP.b $0E : BCC + : LDA.b $0E : +
  STA.b $02

  LDA.b $0A : CLC : ADC.b $00 : STA.b $E8 : STA.b $E6
  LDA.b $08 : CLC : ADC.b $02 : STA.b $E2 : STA.b $E0

  LDA.b $00 : CLC : ADC.w #$0078 : STA.w $0618
  INC A : INC A : STA.w $061A
  LDA.b $02 : CLC : ADC.w #$007F : STA.w $061C
  INC A : INC A : STA.w $061E

  SEP #$20                              ; M=8, X=8
  LDA.b #$02 : STA.b $99
  LDA.b #$B3
  LDX.w $0414 : BEQ .set_9a
    LDA.b #$32
    CPX.b #$07 : BEQ .set_9a
      LDA.b #$62
      CPX.b #$04 : BEQ .set_9a
        LDA.b #$20
.set_9a
  STA.b $9A

  STZ.b $5D
  STZ.b $5E
  STZ.b $EE
  STZ.b $4B
  STZ.w $02E4
  STZ.w $0345
  STZ.w $0372
  STZ.w $03F3
  STZ.w $0AAB
  STZ.w $0AB9
  STZ.w $0ABA
  STZ.w $0FFC

  PLB                                   ; restore DBR=$02
  JSL $01FEB0
  JML $0296BE
}

; =========================================================
; DebugMenu_ChkWarpCell_Near
; Checks 3x3 Tile8 block starting at tile index X against COLMAPA/B pass $0D.
; Entry: M=8, X=16, X=ty*64+tx, $0D=pass (0=dry, 1=shallow $09, 2=deep $08).
; Exit : C=1 if valid 3x3 landing cell, C=0 otherwise. Preserves M=8, X=16.
; =========================================================
DebugMenu_ChkWarpCell_Near:
{
  LDY.w #$0003
.row_loop
  JSR .chk_one : BCC .fail
  INX
  JSR .chk_one : BCC .fail
  INX
  JSR .chk_one : BCC .fail
  REP #$20
  TXA : CLC : ADC.w #62 : TAX
  SEP #$20
  DEY : BNE .row_loop
  SEC
  RTS
.fail
  CLC
  RTS

.chk_one
  LDA.b $0D : BNE .not_p0
    LDA.l $7F2000,X : BNE .one_fail
    LDA.l $7F3000,X : CMP.b #$08 : BEQ .one_fail
    SEC : RTS
.not_p0
  CMP.b #$01 : BNE .is_p2
    LDA.l $7F2000,X : CMP.b #$09 : BNE .one_fail
    LDA.l $7F3000,X : CMP.b #$08 : BEQ .one_fail
    SEC : RTS
.is_p2
  LDA.l $7F3000,X : CMP.b #$08 : BNE .one_fail
  SEC : RTS
.one_fail
  CLC : RTS
}

; =========================================================
; Data Tables & Strings (Bank $6E, cleartable ASCII)
; =========================================================
pushtable
cleartable

Dbg_Tab0Str:        db "STATE",0
Dbg_Tab1Str:        db "CHEATS",0
Dbg_Tab2Str:        db "WARPS",0
Dbg_LegendStr:      db "L.R:TAB A:GO Y.LR:10 B:EX",0
Dbg_StateBannerStr: db "ORACLE DEBUG CONSOLE V0.9",0
Dbg_CheatBannerStr: db "TESTER CHEATS  A:EXECUTE",0
Dbg_WarpBannerStr:  db "QUICK WARPS  LR:HEX A:GO",0
Dbg_StateFooterStr: db "SNAP PHOTO FOR BUG REPORT",0

Dbg_LblArea:        db "AREA:",0
Dbg_LblRoom:        db "ROOM:",0
Dbg_LblInd:         db "IND:",0
Dbg_LblPosX:        db "POS X:",0
Dbg_LblPosY:        db "Y:",0
Dbg_LblLyr:         db "LYR:",0
Dbg_LblWld:         db "WLD:",0
Dbg_LblGs:          db "GS:",0
Dbg_LblPrg1:        db "P1:",0
Dbg_LblPrg2:        db "P2:",0
Dbg_LblCrys:        db "CRYS:",0
Dbg_LblPend:        db "PEND:",0
Dbg_LblKeys:        db "KEYS:",0
Dbg_LblMask:        db "MASK:",0
Dbg_LblTime:        db "TIME:",0
Dbg_LblSng:         db "SNG:",0
Dbg_LblHp:          db "HP:",0
Dbg_LblMp:          db "MP:",0
Dbg_LblSoar:        db "SOAR:",0
Dbg_LblCoop:        db "COOP:",0
Dbg_LblLead:        db "LEAD:",0
Dbg_LblInf:         db "INF HP-MP:",0
Dbg_LblDng:         db "DNG:",0

Dbg_OnStr:          db "ON",0
Dbg_OffStr:         db "OFF",0
Dbg_P1Str:          db "P1",0
Dbg_P2Str:          db "P2",0
Dbg_UpStr:          db "UP",0
Dbg_DnStr:          db "DN",0
Dbg_OwTagStr:       db "OW",0
Dbg_EnTagStr:       db "EN",0
Dbg_CustomOwStr:    db "CUSTOM OW AREA",0
Dbg_CustomUwStr:    db "CUSTOM UW ROOM",0

Dbg_CheatNamePtrs:
  dw .ch0, .ch1, .ch2, .ch3, .ch4, .ch5, .ch6, .ch7, .ch8
.ch0 db "FULL TEST KIT",0
.ch1 db "REFILL HP MP AMMO",0
.ch2 db "ADD KEY AND BIGKEY",0
.ch3 db "ALL SONGS AND SOAR",0
.ch4 db "TIME PLUS 6H",0
.ch5 db "CYCLE GAMESTATE",0
.ch6 db "INF HP AND MP",0
.ch7 db "COOP SWAP LEAD",0
.ch8 db "RELOAD MSG AND SPR",0

; 20 Presets x 6 bytes = 120 B: db kind(1=OW,2=Ent), param, world($00/$40), 0 : dw name_ptr
DebugMenu_WarpPresets:
  db 1, $29, $00, 0 : dw .w00
  db 1, $00, $00, 0 : dw .w01
  db 1, $B0, $00, 0 : dw .w02
  db 1, $A8, $00, 0 : dw .w03
  db 1, $A6, $00, 0 : dw .w04
  db 1, $86, $00, 0 : dw .w05
  db 1, $40, $40, 0 : dw .w06
  db 1, $5A, $40, 0 : dw .w07
  db 2, $01, $00, 0 : dw .w08
  db 2, $26, $00, 0 : dw .w09
  db 2, $15, $00, 0 : dw .w10
  db 2, $28, $00, 0 : dw .w11
  db 2, $25, $00, 0 : dw .w12
  db 2, $34, $00, 0 : dw .w13
  db 2, $27, $00, 0 : dw .w14
  db 2, $35, $00, 0 : dw .w15
  db 2, $29, $00, 0 : dw .w16
  db 2, $09, $00, 0 : dw .w17
  db 2, $0C, $00, 0 : dw .w18
  db 2, $37, $40, 0 : dw .w19
assert (pc()-DebugMenu_WarpPresets) == (!DBG_WARP_CNT-2)*6

.w00 db "WAYWARD VILLAGE",0
.w01 db "LOOM RANCH",0
.w02 db "MT CRENEL CALDERA",0
.w03 db "DEKU VILLAGE",0
.w04 db "COURAGE JUNGLE",0
.w05 db "SKY ISLANDS LOOMI",0
.w06 db "ABYSS PYRAMID",0
.w07 db "ABYSS MAKU 5A",0
.w08 db "LINKS HOUSE",0
.w09 db "D1 SHROOM GROTTO",0
.w10 db "D2 TAIL PALACE",0
.w11 db "D3 KALYXO CASTLE",0
.w12 db "D4 ZORA TEMPLE",0
.w13 db "D5 GLACIA ESTATE",0
.w14 db "D6 GORON MINES",0
.w15 db "D7 DREAD GALLEON",0
.w16 db "D8 AETHER SPIRE",0
.w17 db "SHRINE OF POWER",0
.w18 db "SHRINE OF COURAGE",0
.w19 db "FORTRESS SECRETS",0

Dbg_StatusPtrs:
  dw .s00, .s01, .s02, .s03, .s04, .s05, .s06, .s07, .s08, .s09, .s10, .s11, .s12
.s00 db "READY  PRESS A TO RUN",0
.s01 db "FULL TEST KIT GRANTED",0
.s02 db "HP MP AMMO REFILLED",0
.s03 db "KEY AND BIGKEYS ADDED",0
.s04 db "SONGS AND SOARING ON",0
.s05 db "CLOCK ADVANCED 6 HOURS",0
.s06 db "GAMESTATE CYCLED",0
.s07 db "INF HP-MP TOGGLED",0
.s08 db "CACHE RELOAD QUEUED",0
.s09 db "COOP LEAD SWAPPED",0
.s10 db "WARP QUEUED  CLOSING",0
.s11 db "ENTER DUNGEON FIRST",0
.s12 db "P2 NOT JOINED YET",0

pulltable

DebugMenu_Bank6EEnd:
assert pc() <= $6EA000, "Menu/menu_debug.asm exceeded Bank $6E debug console slice ($6EA000)"
pullpc

; =========================================================
; WRAM in Use
; Vanilla-free block (usdasm UNUSED_7E1E70, 0x90 bytes). Until 2026-10-19
; this block sat at $7E0730, inside the minecart track tables
; ($0728-$07E7, Sprites/Objects/minecart.asm): ResetTrackVars zeroed it on
; every underworld entry and track 4-15 writes landed on these bytes.
org $008000
base $7E1E70
{
MenuScrollLevelV:         skip 1
MenuScrollLevelH:         skip 1
MenuScrollHDirection:     skip 2
MenuItemValueSpoof:       skip 2
ShortSpoof:               skip 1
MusicNoteValue:           skip 2
GoldstarOrHookshot:       skip 1
Neck_Index:               skip 1
Neck1_OffsetX:            skip 1
Neck1_OffsetY:            skip 1
Neck2_OffsetX:            skip 1
Neck2_OffsetY:            skip 1
Neck3_OffsetX:            skip 1
Neck3_OffsetY:            skip 1
Offspring1_Id:            skip 1
Offspring2_Id:            skip 1
Offspring3_Id:            skip 1
Kydreeok_Id:              skip 1
FishingOrPortalRod:       skip 1
SongTintTimer:            skip 1  ; Frames remaining for song color tint
SongTintColor:            skip 1  ; SongTint_Table entry index of the running tint
; Persistent across graphics loads; reset/restore owner joins gated resources.
SpecialOverworldMainCache: skip 4 ; Underlying native sheets for slots 0/1/2/7
; Native BG column8 history only; palette lifecycle consumer remains unbound.
; Six words follow BG rows2..7: relative palette offsets50/70/90/B0/D0/F0.
SpecialOverworldPaletteHoleReference: skip 12
SpecialOverworldPaletteHoleEffective: skip 12
SpecialOverworldPaletteHoleState: skip 1 ; Reset to0 before any capture/read.
SpecialOverworldPaletteHoleArea: skip 1  ; Reset toFF; validate full8A first.
GanondorfFight:           skip 1  ; $7E1EA6 finale: 0 none, 1 Ganondorf spawned, 2 defeated, 3 beast alive (door shut)
BossReinject:             skip 1  ; $7E1EA7 fairy revive in room $00: bosses re-inject their graphics next frame, then clear it
FinaleBeat:               skip 1  ; $7E1EA8 0 Kydreeok not dead yet, N>1 placeholder beat counting down, 1 Ganondorf may spawn
WallSel_Buffer:           skip 32 ; $7E1EA9-$7E1EC8 Dungeons/wall_profile_selector.asm span window (read via $01:1EA9 mirror)
SongTintContext:          skip 2  ; $7E1EC9 $1B and area ($8A) or room ($A0) the tint started in
assert pc() <= $7E1F00, "Core/symbols.asm WRAM block overflows free RAM $7E1E70-$7E1EFF"
}
base off

; Abyss small map that holds the Girl Maku Tree (sprite $9E) and her CHR/palette
; scene. Ruling 2026-11-22 "A: move her to $5A"; she was on $50 before.
!GirlMakuArea = $5A

; Kalyxo ferry transient tail. Keep the legacy 91-byte block invariant.
!Boat_Magic = $B04F
base $7E1ECB
{
Boat_Marker:             skip 2 ; 7E1ECB; owned only by ferry module0C
Boat_State:              skip 1
Boat_Endpoint:           skip 1 ; endpoint word-table offset0 or2
Boat_Timer:              skip 2
Boat_SourceModule:       skip 1
Boat_PlankChanged:       skip 1
Boat_SaveY:              skip 2
Boat_SaveX:              skip 2
Boat_PlankIndex:         skip 2
Boat_PlankTile:          skip 2
Boat_LoadTries:          skip 2
Boat_Face:               skip 1
Boat_TransientEnd:       skip 0
assert Boat_Marker == $7E1ECB && Boat_TransientEnd == $7E1EDE
assert pc() <= $7E1F00, "Ferry transient state exceeds its bounded WRAM tail"
}
base off

; Glade ambush Abyss landing (Sprites/Bosses/kydrog.asm).
; Vanilla-unused $7E02B8-$7E02B9 (usdasm UNUSED_7E02B8/B9, zero at boot); the
; item binding bytes end at $7E02B7. The $7E1E70 block has no room: the ferry
; block starts at $7E1ECB. Not persistent; no bulk owner clears it.
AbyssLanding = $7E02B8 ; state (0 off, 1 armed, 2 mosaic, 3 pan); +1 = camera rows left
GladeCameraTargetY = AbyssLanding+1 ; SW $80 ambush smooth Y_cam target / 2 (0 = off; $38=$0070, $90=$0120)
assert AbyssLanding+2 <= $7E02C0

; Menu cursor flow (Menu/menu_cursor_flow.asm; Items in
; Menu/menu_item_bindings.asm and Menu/menu_select_item.asm).
; Vanilla-unused $7E02BA-$7E02BE (usdasm UNUSED_7E02BA-BE, zero at boot).
; Not persistent: the cursors last across menu opens until power-off.
MenuFlow_EquipCursor = $7E02BA ; Equipment slot + 1 (0 = none)
MenuFlow_MapCursor   = $7E02BB ; Map cell + 1 (0 = none)
MenuFlow_CrossRow    = $7E02BC ; D-pad page cross: source row ordinal + 1 (0 = none)
MenuFlow_CrossDir    = $7E02BD ; 0 = turned right (land left), $1F = turned left
MenuFlow_ItemsCursor = $7E02BE ; Items cursor item ID (0 = none / follow Y)
MenuFlow_LastPage    = $7E02BF ; Last visited pause menu page (0=Items, 1=Quest, 2=Equip, 3=Map)
assert AbyssLanding+2 == MenuFlow_EquipCursor
assert MenuFlow_LastPage+1 <= $7E02C0

if !ENABLE_HORSE_FORM == 1
base $7E1EDE
{
Horse_Marker:            skip 2
Horse_State:             skip 1
Horse_JumpTimer:         skip 1
Horse_JumpCooldown:      skip 1
Horse_JumpDir:           skip 1
Horse_JumpZ:             skip 1
Horse_AnimTimer:         skip 1
Horse_Frame:             skip 1
Horse_UploadedFrame:     skip 1
Horse_NpcActive:         skip 1
Horse_NpcFrame:          skip 1
Horse_NpcUploadedFrame:  skip 1
Horse_PalLoaded:         skip 1
Horse_DismountCooldown:  skip 1
Horse_HasAnchor:         skip 1
Horse_JumpStep:          skip 1
Horse_PushTimer:         skip 1
Horse_JumpStartX:        skip 2
Horse_JumpStartY:        skip 2
Horse_JumpEndX:          skip 2
Horse_JumpEndY:          skip 2
Horse_AnchorX:           skip 2
Horse_AnchorY:           skip 2
Horse_NpcSlot:           skip 1
Horse_InteractDelay:     skip 1
if !ENABLE_HORSE_PARK_ANYWHERE == 1
Horse_AnchorArea:        skip 1   ; $8A of parked outdoor dismount (WRAM-only)
endif
Horse_TransientEnd:      skip 0
assert Horse_Marker == $7E1EDE
if !ENABLE_HORSE_PARK_ANYWHERE == 1
assert Horse_TransientEnd == $7E1EFF
else
assert Horse_TransientEnd == $7E1EFE
endif
assert pc() <= $7E1F00, "Horse transient state exceeds its bounded WRAM tail"
}
base off
endif

; Dual-item binding volatile state. The 2026-11-14 grant at $7E1EDE was
; later taken by the Horse Form transient block, so these four bytes moved to
; vanilla-unused $7E02B3-$7E02B6 (usdasm UNUSED_7E02B3..B6; ancilla arrays end
; at $02B1, $02B2 is !CurrentMask). Never cleared by a bulk owner here; reset
; explicitly on file load or action cancellation; not persistent.
ItemBindingCursor  = $7E02B3
ItemBindingLogical = $7E02B4
ItemBindingAction  = $7E02B5
ItemBindingButton  = $7E02B6
; Menu session only: the Y item while the menu cursor browses in $0202.
; Written on every menu open, read on close; never read in gameplay.
ItemBindingMenuY   = $7E02B7
assert ItemBindingCursor == $7E02B3 && ItemBindingButton+1 == ItemBindingMenuY
assert ItemBindingMenuY+1 == $7E02B8

; 2-item HUD layout corner cells. 14 bytes in the
; vanilla-free $7EC84A-$7EC87F gap after the RebuildHUD copy ($7EC700+$14A).
; +0..+8 = rupee icon (2) + 3 digits for BG3 $6342 (screen row 26, cols 2-6);
; +$0A..+$0D = key icon + digit for BG3 $635C (row 26, cols 28-29).
; Written by HUD_Update every HUD frame, read by HUD_NMIUpload and the menu
; close scroll. Not persistent; not cleared by any bulk owner.
HudCornerBuffer    = $7EC84A
HudCornerBufferEnd = HudCornerBuffer+14
assert HudCornerBufferEnd <= $7EC880

; Bottom-center 12-hour Sun/Moon HUD clock buffer + dirty-check cache.
; Contiguous with HudCornerBuffer so HUD_NMIUpload streams all three
; row-26 segments without reloading DMA0ADDRL.
; +0..+$0B = 6 tilemap words for BG3 $634D (screen row 26, cols 13-18):
;   2-digit hour (10..12): [Icon][1][0..2][:][M10][M1]
;   1-digit hour (1..9):   [$207F][Icon][1..9][:][M10][M1]
; +$0C = HudClockLastHours, +$0D = HudClockLastMinutes (dirty cache).
HudClockBuffer      = HudCornerBufferEnd ; $7EC858..$7EC863 (6 tiles = 12 bytes)
HudClockLastHours   = HudClockBuffer+12  ; $7EC864
HudClockLastMinutes = HudClockBuffer+13  ; $7EC865
HudClockBufferEnd   = HudClockBuffer+14  ; $7EC866
assert HudClockBuffer == $7EC858 && HudClockBufferEnd == $7EC866

; Epona carrot stamina meter buffers centered above the bottom clock
; (BG3 rows 24-25, cols 14-18 -> VRAM $630E/$632E). Contiguous after
; HudClockBufferEnd inside the unused $7EC84A-$7EC87F gap.
!Horse_CarrotHudWramDefined = 1
HudCarrotTopBuffer  = HudClockBufferEnd      ; $7EC866..$7EC86F (5 tiles = 10 bytes)
HudCarrotBotBuffer  = HudCarrotTopBuffer+10  ; $7EC870..$7EC879 (5 tiles = 10 bytes)
HudCarrotBufferEnd  = HudCarrotBotBuffer+10  ; $7EC87A
HudChrCache         = HudCarrotBufferEnd     ; $7EC87A: bits0-1 Sun(1)/Moon(2), bit2 FormHud X/Y, bit3 RocsCape HUD icon ($08), bit7 Carrots CHR
HudChrContext       = HudChrCache+1          ; $7EC87B: cached $10 module for CHR invalidation
HudChrCacheEnd      = HudChrCache+2          ; $7EC87C
!TRADING_QUEST_CHR_CACHE_DEFINED = 1
TradingQuestChrCache = HudChrCacheEnd        ; $7EC87C: cached step ($01..$0A) for menu VRAM $7820/$78A0
HudTradeChrCache     = TradingQuestChrCache+1 ; $7EC87D: cached step ($01..$0A) for gameplay HUD VRAM $7820/$78A0
JournalIconChrCache  = HudTradeChrCache+1    ; $7EC87E: 1 when Journal Book CHR ($121/$122/$13B/$13C) resident in menu
!FORM_HUD_CHR_CACHE_DEFINED = 1
HudActionChrCache    = JournalIconChrCache+1 ; $7EC87F: packed (x_icon<<4)|y_icon resident in gameplay BG3 VRAM
assert HudCarrotTopBuffer == $7EC866 && HudCarrotBotBuffer == $7EC870
assert HudActionChrCache+1 <= $7EC880

!HUD_DIRTY_WRAM_DEFINED = 1
HudBufferDirty      = $7EC9D7                ; non-zero when tilemap buffer $7EC700 needs $16 upload (after HudCache_CodexFoll)
HudNmiLastMode      = $7EC9D8                ; cached $10 for HUD_NMIUpload CHR/status transitions
HudNmiLastSub       = $7EC9D9                ; cached $11 for HUD_NMIUpload mode transitions
HudNmiLastHide      = $7EC9DA                ; cached $7EC73A hide-HUD flag
!TIMESTATE_MAP_SAVED_WRAM = 1
TimeState_MapSavedHours   = $7EC9DB          ; saved TimeState.Hours across Dungeon Map overlay (SH2-F8)
TimeState_MapSavedMinutes = $7EC9DC          ; saved TimeState.Minutes across Dungeon Map overlay (SH2-F8)
; Ocarina audio cooldown & BGM-ducking guard (Items/ocarina_songs_engine.asm).
; Volatile WRAM in vanilla-free UNUSED_7EC900 gap directly after TimeState_MapSavedMinutes.
; Ticked per frame in LinkMain_FrameHook; cleared on transitions, file load, and Soaring cancel.
!OCARINA_COOLDOWN_WRAM_DEFINED = 1
Ocarina_Cooldown   = $7EC9DD                 ; frames remaining before next Ocarina cast (0 = ready)
Ocarina_BgmDucked  = $7EC9DE                 ; bit 0 set while Ocarina song holds BGM duck ($F2 pending $F3)
Ocarina_ActiveSong = $7EC9DF                 ; song ID 1..6 currently in cooldown window (0 = idle)
assert Ocarina_ActiveSong+1 <= $7EC9E0       ; must stay strictly below BombchuPackPending ($7EC9E0)

!JOURNAL_SUBMENU_WRAM_DEFINED = 1
Journal_Tab               = $7EC9E1          ; active full-screen Journal tab (0=STORY, 1=QUESTS, 2=TRADE; clear of $7EC9DD-$7EC9DF Ocarina & $7EC9E0 Bombchu)
Journal_Cursor            = $7EC9E2          ; highlighted entry index within active Journal tab
Journal_Scroll            = $7EC9E3          ; top visible row index within active Journal tab
; Native In-Game Debug, Cheat & Telemetry Console (Menu/menu_debug.asm, Bank $6E).
; Uses 13 volatile bytes ($7EC9E4-$7EC9F0) strictly below DungeonWeb_BurnedMask ($7ECA00).
!DEBUG_CONSOLE_WRAM_DEFINED = 1
DebugMenu_Active          = $7EC9E4          ; 0=normal Journal, 1=Debug Console active
DebugMenu_Tab             = $7EC9E5          ; 0=STATE, 1=CHEATS, 2=WARPS
DebugMenu_Cursor          = $7EC9E6          ; selected row in active Debug tab
DebugMenu_Scroll          = $7EC9E7          ; top visible row in active Debug tab
DebugMenu_Flags           = $7EC9E8          ; bit 0 = INF HP+MP active
DebugMenu_WarpArea        = $7EC9E9          ; custom OW/SW hex area ($00..$BF)
DebugMenu_WarpRoomLo      = $7EC9EA          ; custom UW hex room lo ($00..$FF)
DebugMenu_WarpRoomHi      = $7EC9EB          ; custom UW hex room hi ($00..$01)
DebugMenu_PendingOp       = $7EC9EC          ; 0=none, 1=OW warp, 2=UW ent, 3=UW fall, 4=reload, 5=time pal
DebugMenu_TargetArea      = $7EC9ED          ; target OW area (op=1) or Entrance ID lo (op=2)
DebugMenu_TargetRoomLo    = $7EC9EE          ; target UW room lo (op=3) or WorldFlag (op=2)
DebugMenu_TargetRoomHi    = $7EC9EF          ; target UW room hi (op=3) or Entrance ID hi (op=2)
DebugMenu_LastMsg         = $7EC9F0          ; last action feedback status index (0..12)
assert DebugMenu_LastMsg+1 <= $7ECA00        ; strictly inside $7EC9E1..$7EC9FF before DungeonWeb_BurnedMask ($7ECA00)
; Link's House Back-Room Wardrobe BG3 Menu (Menu/menu_wardrobe.asm, Bank $6C).
; Uses 3 volatile bytes ($7EC9F1-$7EC9F3) directly after DebugMenu_LastMsg, strictly < $7ECA00.
!WARDROBE_WRAM_DEFINED    = 1
WardrobeMenu_Active       = $7EC9F1          ; 0=inactive, 1=Wardrobe BG3 menu open
WardrobeMenu_Cursor       = $7EC9F2          ; highlighted outfit slot (0..5)
WardrobeMenu_Status       = $7EC9F3          ; footer status (0=select prompt, 1=equipped)
assert WardrobeMenu_Status+1 <= $7ECA00      ; strictly inside $7EC9E1..$7EC9FF before DungeonWeb_BurnedMask ($7ECA00)
; Safe dungeon room warp state (Menu/menu_debug.asm Bank $6E, shared with Util/item_cheat.asm).
; Uses 5 volatile bytes ($7EC9F4-$7EC9F8) strictly below DungeonWeb_BurnedMask ($7ECA00).
DebugMenu_SafeLandMode    = $7EC9F4          ; 0=off, 1/3/5=auto-land phases 0..2, 2/4/6=explicit-XY phases 0..2
DebugMenu_SafeLandX       = $7EC9F5          ; word: explicit room-local X ($0000..$01FF) when mode=2
DebugMenu_SafeLandY       = $7EC9F7          ; word: explicit room-local Y ($0000..$01FF) when mode=2
assert DebugMenu_SafeLandY+2 <= $7ECA00      ; strictly inside $7EC9E1..$7EC9FF before DungeonWeb_BurnedMask ($7ECA00)

; Burnable doorway webs (Sprites/Objects/dungeon_web.asm). 16-bit per-room
; mask across all 320 underworld rooms ($000-$13F) in vanilla-free UNUSED_7EC900
; after music_cache_reservation ($7EC900-$7EC9BF) and BombchuPackPending ($7EC9E0).
; Cleared on file load ($02816C) and Overworld load ($0283EA); not saved to SRAM.
DungeonWeb_BurnedMask    = $7ECA00
DungeonWeb_BurnedMaskEnd = DungeonWeb_BurnedMask+$0280
assert DungeonWeb_BurnedMaskEnd == $7ECC80

; Non-Ranch Magic Bean Flower/Bean dynamic Page 1 OAM/VRAM cache
; (Sprites/NPCs/bean_vendor.asm). Transient WRAM inside vanilla-free UNUSED_7EC900
; after DungeonWeb_BurnedMaskEnd ($7ECC80); cleared/guarded by $424E magic. Not saved to SRAM.
!MAGIC_BEAN_WRAM_DEFINED = 1
MagicBean_WramStart      = $7ECC80
MagicBean_Magic          = $7ECC80 ; word: $424E ("BN") initialized marker
MagicBean_ReqMask        = $7ECC82 ; byte: bits 0..2 requested non-Ranch blocks (FlowerTop/Bot/Bean)
MagicBean_ResidentMask   = $7ECC83 ; byte: bits 0..2 uploaded & valid in Page 1 VRAM
MagicBean_PendingUpload  = $7ECC84 ; byte: bits 0..2 allocated, waiting NMI backup+upload
MagicBean_PendingRestore = $7ECC85 ; byte: bits 0..2 displaced, waiting NMI backup restore
MagicBean_TrackCount     = $7ECC86 ; byte: tracked non-Ranch MagicBean OAM spans this frame (0..8)
MagicBean_BlockSlot      = $7ECC87 ; 3 bytes: Page 1 sheet slot index 0..3 ($7EC2FC+s) for k=0..2
MagicBean_BlockChr       = $7ECC8A ; 3 bytes: Page 1 OAM top-left char ($00..$EE) for k=0..2
MagicBean_BackupSheet    = $7ECC8D ; 3 bytes: $7EC2FC+slot sheet ID at allocation/backup ($FF=none)
MagicBean_HoldFrames     = $7ECC90 ; 3 bytes: idle hysteresis countdown before restoring block k
MagicBean_TrackMask      = $7ECC93 ; 8 bytes: required block bitmask per tracked OAM span (0..7)
MagicBean_TrackOff       = $7ECC9B ; 16 bytes: 8 x 16-bit OAM buffer offsets ($0000..$01FC)
MagicBean_TrackEnd       = $7ECCAB ; 16 bytes: 8 x 16-bit exclusive OAM buffer end offsets
MagicBean_Occ            = $7ECCBB ; 8 bytes: 64-block Page 1 OAM occupancy bitmask (FrameEndScan)
MagicBean_BackupBuf      = $7ECCC3 ; 3 x 132 = 396 bytes ($018C): 2B prefetch + 64B row0 + 2B + 64B row1
MagicBean_Scratch0       = $7ECE4F ; 4 bytes: local FrameEndScan / NmiUpload scratch (zero DP use)
MagicBean_Scratch1       = $7ECE50
MagicBean_Scratch2       = $7ECE51
MagicBean_Scratch3       = $7ECE52
MagicBean_WramEnd        = $7ECE53
assert MagicBean_BackupBuf+396 == MagicBean_Scratch0
assert MagicBean_WramEnd <= $7ECE60

; Extra Masks (#7 Goron, #8 Frog, #9 Fierce Deity) & Extra Rings volatile state ($7ECF00-$7ECF4F).
; Allocated exclusively in vanilla-free UNUSED_7EC900 strictly after MagicBean_WramEnd ($7ECE53)
; and strictly below TimeState ($7EE000). Cleared on boot, unmask, and Save & Quit; not saved to SRAM.
!EXTRA_MASK_WRAM_DEFINED    = 1
ExtraMask_WramStart         = $7ECF00
; Room $099 uses chest 0. Reserve native chest flag 2 for the ore express.
GoronOreExpressFlag         = $0400 ; $0402 live word; packed right four on room exit
Goron_PunchTimer            = $7ECF00 ; 0=idle, 14..1 active punch countdown
Goron_PunchHand             = $7ECF01 ; bit 0: 0=L hand, 1=R hand alternating combo
Goron_PunchCombo            = $7ECF02 ; window frames (26..0) to chain 2nd stronger punch
Goron_RollState             = $7ECF03 ; 0=none, 1=curl 8f, 2=roll, 3=spiked, 4=bonk 10f, 5=uncurl 6f
Goron_RollTimer             = $7ECF04 ; state countdown / momentum buildup (36 -> spikes)
Goron_RollDir               = $7ECF05 ; 0=U, 2=D, 4=L, 6=R
Goron_SpikeMpTimer          = $7ECF06 ; 16-frame countdown for 1 MP drain during spiked roll
Goron_PrevX                 = $7ECF07 ; low byte $22 for 2-frame wall stall detection
Goron_PrevY                 = $7ECF08 ; low byte $20 for 2-frame wall stall detection
FrogTongue_State            = $7ECF09 ; 0=idle, 1=extending, 2=retracting
FrogTongue_Length           = $7ECF0A ; extension length in pixels (0..56)
FrogTongue_Dir              = $7ECF0B ; facing 0=U, 2=D, 4=L, 6=R
FrogTongue_TipXLo           = $7ECF0C ; 16-bit world tip X
FrogTongue_TipXHi           = $7ECF0D
FrogTongue_TipYLo           = $7ECF0E ; 16-bit world tip Y
FrogTongue_TipYHi           = $7ECF0F
FrogTongue_Cooldown         = $7ECF10 ; lash debounce frames
FrogTongue_GrabSlot         = $7ECF11 ; grabbed pickup sprite slot (0..$0F) or $FF=none
HelixBeam_Active            = $7ECF12 ; 0=inactive, 1=flying (~160 px @ 4 px/frame)
HelixBeam_Timer             = $7ECF13 ; remaining flight frames (40..0)
HelixBeam_Dir               = $7ECF14 ; facing 0=U, 2=D, 4=L, 6=R
HelixBeam_XLo               = $7ECF15 ; 16-bit world X
HelixBeam_XHi               = $7ECF16
HelixBeam_YLo               = $7ECF17 ; 16-bit world Y
HelixBeam_YHi               = $7ECF18
HelixBeam_AreaKey           = $7ECF19 ; area/room low byte stamp
HelixBeam_SpinPhase         = $7ECF1A ; helix wave oscillation counter
ManaRing_Timer              = $7ECF1B ; 0..95 frame counter (+1 MP every 96 frames up to $80)
FrogTongue_Hold             = $7ECF1C ; brief 3-frame peak/hit snap hold
HelixTempest_Timer          = $7ECF1D ; Fierce Deity Y Helix Tempest Spin timer (28..0)
HelixTempest_Dist           = $7ECF1E ; radial Helix beam distance (8..112 px)
HelixTempest_WaveMask       = $7ECF1F ; bit0=U, bit1=D, bit2=L, bit3=R active radial beams
HelixTempest_SavedDir       = $7ECF20 ; original facing restored after spin burst
HelixTempest_AreaKey        = $7ECF21 ; area/room low byte stamp
HelixTempest_XLo            = $7ECF22 ; 16-bit radial beam origin X
HelixTempest_XHi            = $7ECF23
HelixTempest_YLo            = $7ECF24 ; 16-bit radial beam origin Y
HelixTempest_YHi            = $7ECF25
HelixBeam_BurstTimer        = $7ECF26 ; 4..0 B-beam wall/enemy impact burst timer
HelixTempest_DiagMask       = $7ECF27 ; bit0=UR, bit1=DR, bit2=DL, bit3=UL diagonal starburst orbs
HelixTempest_DiagDist       = $7ECF28 ; diagonal starburst per-axis distance (px)
HelixTempest_BurstTimer     = $7ECF29 ; 5..0 Tempest vaporize/impact burst timer
HelixTempest_BurstXLo       = $7ECF2A ; 16-bit world X of Tempest impact/vaporize burst
HelixTempest_BurstXHi       = $7ECF2B
HelixTempest_BurstYLo       = $7ECF2C ; 16-bit world Y of Tempest impact/vaporize burst
HelixTempest_BurstYHi       = $7ECF2D
HelixTempest_Vaporized      = $7ECF2E ; projectiles vaporized during current Tempest spin
FierceDeity_SwordActive     = $7ECF2F ; 1 while Double Helix Sword 4BPP is loaded in GFX_SWORD ($7E9000)
ExtraMask_WramEnd           = $7ECF30
assert ExtraMask_WramEnd == $7ECF30 && ExtraMask_WramEnd <= $7ED000

!SWITCH_HOOK_WRAM_DEFINED   = 1
SwitchHook_TileFlag         = $7ECF30 ; 1 = latched pot/bush throwable ($EC); relocated from $0270 (high byte of !SwitchHookHeldRoom)
assert SwitchHook_TileFlag < $7ED000

!MERMAID_FORM_WRAM_DEFINED  = 1
Mermaid_UploadedFrame       = $7ECF31 ; Cached Mermaid Link frame (0..11; $FF = dirty/inactive)
Mermaid_BubbleTimer         = $7ECF32 ; Ambient swim ripple / bubble tick counter
assert Mermaid_BubbleTimer < $7ED000

!LENS_V2_WRAM_DEFINED       = 1
Lens_RoomMode               = $7ECF33 ; Current room Lens opt-in mode (0=default, 1=reveal BG1, 2=peel BG1)
Lens_SavedTSW               = $7ECF34 ; Saved $1F (TSWQ) mirror while Lens is active
Lens_ChimeCooldown          = $7ECF35 ; Frames remaining before next Lens true-sight reveal chime
Lens_RevealHit              = $7ECF36 ; Nonzero when an uncollected glint/wisp/sprite enters circle
Lens_LoadedItemId           = $7ECF37 ; Cached item ID ($FF=none) currently decoded at $7E:BD40
Lens_RevealArtReady         = $7ECF38 ; 1 when $7E:BD40..$7E:BDBF is valid for VRAM $4090/$4190 DMA
Lens_RevealArtWidth         = $7ECF39 ; Cached receipt width (0=8x16 narrow $09/$19, 2=16x16 wide $09)
Lens_RevealArtProp          = $7ECF3A ; Cached OAM attr ((prop << 1) | $30)
Lens_ChestGameWin           = $7ECF3B ; Winning chest index (0..2) in Village Chest Game ($0100)
Lens_ChestGameSeen          = $7ECF3C ; Nonzero once Room $0100 inspected with Lens this visit
Lens_HoleShown              = $7ECF3D ; 1 while VRAM shows the Lens-only D3 $65 crawl mouth (0 = buffer cover)
Lens_PowerFloorShown        = $7ECF3E ; room $074 BG2 landing stripe is visible
!SHRINE_POWER_FLOOR_WRAM    = 1
assert Lens_PowerFloorShown < $7ECF40

; D3 cell $65 Minish crawl mouth: object $6E subtype 1 at Tile8 (27,26), 3x4 cells.
; Room draw skips it (d3_prison_objects.asm); Lens_SyncHiddenHole shows it in the Lens circle.
!LensHole65_Room            = $0065
; Must match the room's object position (x 27, y !LensHole65_TileY).
!LensHole65_TileX           = 27
!LensHole65_TileY           = 27 ; live room $65 object row (moved to the wall base 2026-12-01)
assert !LensHole65_TileX+2 < 32 && !LensHole65_TileY+3 < 32, "Lens hole stripe assumes one BG1 screen block"
!LensHole65_Offset          = (!LensHole65_TileY*64+!LensHole65_TileX)*2 ; byte offset in the BG1 tilemap buffer
!LensHole65_Buf             = $7E4000        ; BG1 buffer (object layer 1); under the mouth it is blank $01EB over the BG2 wall
!LensHole65_Vram            = $1000+(!LensHole65_TileY*32)+!LensHole65_TileX ; BG1 tilemap word address (64x64 map at $1000)
!LensHole65_WorldX          = $0A00+(!LensHole65_TileX*8)+12 ; mouth center ($0AE4)
!LensHole65_WorldY          = $0C00+(!LensHole65_TileY*8)+20 ; ($0CEC at y 27)

; Magic Rings polish volatile WRAM ($7ECF40..$7ECF4F inside UNUSED_7EC900)
!RINGS_POLISH_WRAM_DEFINED  = 1
RingsPolish_WramStart       = $7ECF40 ; Base of 16-byte Rings feedback/regen WRAM
Ring_ActiveFlashTimer       = $7ECF40 ; 0..16f Link proc glint countdown
Ring_ActiveFlashStyle       = $7ECF41 ; OAM palette bits ($02/$04/$06/$08)
Ring_SfxCooldown            = $7ECF42 ; 0..32f anti-spam cooldown for ring SFX
Ring_PrevEquipped           = $7ECF43 ; Last RingSlot1 seen in ExtraMasks_FrameTick
Ring_HeartTimer             = $7ECF44 ; 0..63 smooth +1 HP tick counter
Ring_BlastBurstTimer        = $7ECF45 ; 0..12f Blast Bomb/Bombchu ember burst timer
Ring_BlastBurstXLo          = $7ECF46 ; 16-bit world X of exploding Bomb/Bombchu
Ring_BlastBurstXHi          = $7ECF47
Ring_BlastBurstYLo          = $7ECF48 ; 16-bit world Y of exploding Bomb/Bombchu
Ring_BlastBurstYHi          = $7ECF49
Ring_ChargeReadyChime       = $7ECF4A ; 1-shot latch once $79 >= #$30
RingsPolish_WramEnd         = $7ECF4B ; ExtraMasks_ClearAll clears $7ECF40..$7ECF4A; Goron_ClearState owns the tail
Goron_Frame                 = $7ECF4B ; selected pose frame 0..53
Goron_UploadedFrame         = $7ECF4C ; NMI DMA cache tag ($FF = force upload)
Goron_StallCount            = $7ECF4D ; consecutive stalled roll frames (>= 2 -> bonk)
Goron_AreaKey               = $7ECF4E ; area/room stamp ($8A/$A0) to cancel active action
Goron_PunchDir              = $7ECF4F ; locked facing during punch (0/2/4/6)
Goron_WramEnd               = $7ECF50
assert Goron_WramEnd <= $7ECF50

; Portal Rod polish volatile WRAM ($7ECF50..$7ECF57 inside UNUSED_7EC900)
!PORTAL_POLISH_WRAM_DEFINED = 1
Portal_WarpFxTimer          = $7ECF50 ; 16-frame warp sparkle burst countdown ($10..$00)
Portal_WarpFxDstSlot        = $7ECF51 ; Destination portal slot (0..15, $FF = none)
Portal_WarpFxColor          = $7ECF52 ; OAM palette/prio byte ($24 Blue / $22 Orange)
Portal_ExitXLo              = $7ECF53 ; Resolved safe exit X low byte
Portal_ExitXHi              = $7ECF54 ; Resolved safe exit X high byte
Portal_ExitYLo              = $7ECF55 ; Resolved safe exit Y low byte
Portal_ExitYHi              = $7ECF56 ; Resolved safe exit Y high byte
Portal_WarpFxSrcSlot        = $7ECF57 ; Source portal slot (0..15, $FF = none)
assert Portal_WarpFxSrcSlot < $7ECF60

HelixTempest_CrystalHits      = $7ECF58 ; 16 sprite-slot bits, cleared per Tempest cast / Goron roll
HelixTempest_CrystalRefresh   = $7ECF5A ; this Tempest tick / Goron hit scan requested a peg swap
assert Portal_WarpFxSrcSlot < HelixTempest_CrystalHits && HelixTempest_CrystalRefresh < $7ECF60

; Mask / Form Abilities volatile runtime WRAM ($7ECF60..$7ECF8F, 48 B inside UNUSED_7EC900)
FormAbilities_WramStart     = $7ECF60 ; Base of 48-byte FormAbilities volatile WRAM
FormAnim_Pose               = $7ECF60 ; OAM Pose ID override ($FF = inactive)
FormAnim_Frame              = $7ECF61 ; OAM animation step ($02) override
FormAnim_Timer              = $7ECF62 ; Frames remaining for FormAnim_Pose ($FF cleared at 0)
FormAnim_Flags              = $7ECF63 ; Bits0..2 = FormAbilities $037B invuln ownership
FormAction_Cooldown         = $7ECF64 ; Shared cooldown frames (Deku Shell / Wolf Howl)
FormAction_AreaKey          = $7ECF65 ; Last seen ($1B ^ $8A ^ $A0) transition key
Moosh_State                 = $7ECF66 ; 0=idle, 1=flutter, 2=dive, 3=slam, 4=bear charge
Moosh_Stamina               = $7ECF67 ; Moosh flutter stamina ($00..$78)
Moosh_Timer                 = $7ECF68 ; Moosh slam/charge timer
Moosh_ZSub                  = $7ECF69 ; Sub-counter for soft glide descent
Moosh_SwoopSpeed            = $7ECF6A ; Nonzero when flutter launched from Bear Charge
Moosh_ShockXLo              = $7ECF6B ; Ground-pound shockwave world X low
Moosh_ShockXHi              = $7ECF6C ; Ground-pound shockwave world X high
Moosh_ShockYLo              = $7ECF6D ; Ground-pound shockwave world Y low
Moosh_ShockYHi              = $7ECF6E ; Ground-pound shockwave world Y high
DekuSpin_Timer              = $7ECF6F ; Deku B Spin Attack active frames (14 -> 0)
DekuSpin_SavedDir           = $7ECF70 ; LinkFaceDir ($2F) saved at spin start
DekuSpin_CD                 = $7ECF71 ; Deku Spin cooldown frames (22 -> 0)
DekuBubble_Charge           = $7ECF72 ; Reserved / charge timer byte
DekuWater_Hops              = $7ECF73 ; Consecutive deep-water hops used (0..5)
DekuWater_HopTimer          = $7ECF74 ; Active 14-frame water-hop arc timer
DekuShell_Timer             = $7ECF75 ; Active 16-frame Shell Tuck guard timer
DekuAir_VelX                = $7ECF76 ; Reserved airborne X velocity
DekuAir_VelY                = $7ECF77 ; Reserved airborne Y velocity
DekuAir_SubX                = $7ECF78 ; Reserved airborne subpixel X
DekuAir_SubY                = $7ECF79 ; Reserved airborne subpixel Y
WolfPounce_Timer            = $7ECF7A ; Wolf B Pounce Lunge Bite active frames (14 -> 0)
WolfPounce_CD               = $7ECF7B ; Wolf Pounce cooldown frames (22 -> 0)
WolfPounce_Dir              = $7ECF7C ; LinkFaceDir ($2F) locked at Wolf Pounce start
WolfHowl_Timer              = $7ECF7D ; Wolf X Howl Sonic Stun active frames (24 -> 0)
WolfScent_Timer             = $7ECF7E ; Wolf Scent Sense compass beacon frames (180 -> 0)
ZoraBarrier_Timer           = $7ECF7F ; Zora X Electric Fin Barrier frames (36 -> 0)
ZoraBarrier_CD              = $7ECF80 ; Zora Electric Barrier cooldown frames (48 -> 0)
ZoraSurge_Timer             = $7ECF81 ; Zora Swim Aqua-Jet Surge burst frames (14 -> 0)
BunnyHop_Timer              = $7ECF82 ; Bunny Hood X Long-Leap active frames (16 -> 0)
BunnyHop_CD                 = $7ECF83 ; Bunny Long-Leap cooldown frames (22 -> 0)
BunnySprint_Speed           = $7ECF84 ; Nonzero during Bunny X Long-Leap air boost
MinishScurry_Timer          = $7ECF85 ; Minish B Scurry-Roll active frames (14 -> 0)
MinishScurry_CD             = $7ECF86 ; Minish Scurry-Roll cooldown frames (20 -> 0)
MinishScurry_Dir            = $7ECF87 ; LinkFaceDir ($2F) locked at Minish Scurry start
ZoraSwipe_Timer             = $7ECF88 ; Zora B Fin Swipe melee active frames (10 -> 0)
ZoraSwipe_CD                = $7ECF89 ; Zora B Fin Swipe cooldown frames (16 -> 0)
; Reserved tail $7ECF8A..$7ECF8F (6 B)
FormAbilities_WramEnd       = $7ECF90
assert FormAbilities_WramEnd == $7ECF90 && FormAbilities_WramEnd <= $7ED000

; Portal Rod V2 + Travelers volatile runtime WRAM ($7ECF90..$7ECFBE inside UNUSED_7EC900)
!PORTAL_V2_WRAM_DEFINED     = 1
Portal_AimState             = $7ECF90 ; 1B: 0=idle, 1=holding/aiming, 2=cast follow-through
Portal_AimHoldFrames        = $7ECF91 ; 1B: held frame count (0..255; <10 = tap, >=10 = gliding reticle)
Portal_AimDist              = $7ECF92 ; 1B: live reticle distance (20..128 px)
Portal_AimDir               = $7ECF93 ; 1B: locked cast dir (0=U, 1=D, 2=L, 3=R)
Portal_AimXLo               = $7ECF94 ; 1B: 16-bit reticle world X low
Portal_AimXHi               = $7ECF95 ; 1B: 16-bit reticle world X high
Portal_AimYLo               = $7ECF96 ; 1B: 16-bit reticle world Y low
Portal_AimYHi               = $7ECF97 ; 1B: 16-bit reticle world Y high
Portal_AimValid             = $7ECF98 ; 1B: 0=invalid, 1=valid safe floor inside pair window
Portal_AimColor             = $7ECF99 ; 1B: preview next cast color (1=Blue SP-2, 0=Orange SP-1)
Portal_AimBtnMode           = $7ECF9A ; 1B: 0=Y ($F0&$40), 1=X ($F2&$40)
Portal_AimCastTimer         = $7ECF9B ; 1B: cast follow-through timer (10..0)
Portal_BloomTimer           = $7ECF9C ; 1B: 12..0 bloom countdown (4f each: bloom_0..2)
Portal_BloomSlot            = $7ECF9D ; 1B: blooming sprite slot (0..15, $FF=none)
Portal_VramLastOpen         = $7ECF9E ; 1B: cached steady portal signature at $4EE0 ($FF=uninit)
Portal_VramLastRoom         = $7ECF9F ; 1B: ($1B ^ $8A ^ $A0) transition stamp
Portal_TargetDist           = $7ECFA0 ; 1B: per-cast max flight range in px (20..128)
Portal_BeetleCD             = $7ECFA1 ; 1B: Clockwork Beetle warp cooldown (32..0)
Portal_SprCD                = $7ECFA2 ; 16B ($7ECFA2..$7ECFB1): per-sprite warp cooldown
Portal_AncCD                = $7ECFB2 ; 10B ($7ECFB2..$7ECFBB): per-ancilla warp cooldown
Portal_CooldownFrame        = $7ECFBC ; 1B: last $1A frame cooldowns ticked
Portal_ExitDir              = $7ECFBD ; 1B: resolved exit dir (0..3) set by Portal_ResolveExitPos
Portal_WramV2End            = $7ECFBE
assert Portal_WramV2End <= $7ED000

; Unified Multi-Directional Minish Portal Engine WRAM ($7ECFBE..$7ECFC9, 12 bytes)
!MINISH_HOP_WRAM_DEFINED    = 1
MinishHop_WramStart         = $7ECFBE
assert MinishHop_WramStart == Portal_WramV2End
MinishHop_State             = $7ECFBE ; 1B: 0=idle, 1=queued, 2=jumping_flip, 3=windup_spin, 4=post_settle
MinishHop_Timer             = $7ECFBF ; 1B: state countdown / safety timeout
MinishHop_TargetX           = $7ECFC0 ; 2B: centered pot/stump target X
MinishHop_TargetY           = $7ECFC2 ; 2B: centered pot/stump target Y
MinishHop_Kind              = $7ECFC4 ; 1B: 0=OW stump/portal, 1=UW pot/pad
MinishHop_AreaStamp         = $7ECFC5 ; 2B: $8A (OW) or RoomIndex (UW)
MinishHop_OrigDir           = $7ECFC7 ; 1B: Link facing ($2F) prior to spin windup
MinishHop_SpinPhase         = $7ECFC8 ; 1B: spin sub-step / sparkle phase counter
MinishHop_FlipActive        = $7ECFC9 ; 1B: 1 while portal jump FeatherFlip/FormAnim flip is active
MinishHop_WramEnd           = $7ECFCA
assert MinishHop_WramEnd <= $7ED000

; Roc's Cape NMI mantle dirty-cache tag ($7ECFCA, strictly < $7ED000)
!ROCS_CAPE_MANTLE_TAG_DEFINED = 1
RocsCape_MantleUploadedTag  = $7ECFCA ; 1B: 0=invalid/dirty, $80|frame=uploaded to $4070
RocsCape_MantleWramEnd      = $7ECFCB
assert RocsCape_MantleWramEnd <= $7ED000

; Mirror Shield Light-Beam & Color-Math Engine WRAM ($7ECFCB..$7ECFED + HDMA $7ED300..$7ED3FF)
if not(defined("MIRROR_SHIELD_LIGHT_WRAM_DEFINED"))
  !MIRROR_SHIELD_LIGHT_WRAM_DEFINED = 1
  MirrorLight_WramStart       = $7ECFCB
  MirrorLight_Magic           = $7ECFCB ; 2B: $4D4C ("ML") cold-init sentinel
  MirrorLight_RoomLo          = $7ECFCD ; 1B: cached room low byte ($A0)
  MirrorLight_RoomHi          = $7ECFCE ; 1B: cached room high byte ($A1)
  MirrorLight_Mode            = $7ECFCF ; 1B: 0=off, 1=Case1, 2=Case2, 3=Case3
  MirrorLight_Active          = $7ECFD0 ; 1B: 0=off, 1=Mirror Shield catching & reflecting light
  MirrorLight_Dir             = $7ECFD1 ; 1B: beam direction (0=N, 2=S, 4=W, 6=E)
  MirrorLight_LenPx           = $7ECFD2 ; 1B: raycast length in pixels (0..240)
  MirrorLight_EndXLo          = $7ECFD3 ; 2B: beam impact room-local X
  MirrorLight_EndXHi          = $7ECFD4
  MirrorLight_EndYLo          = $7ECFD5 ; 2B: beam impact room-local Y
  MirrorLight_EndYHi          = $7ECFD6
  MirrorLight_HitKind         = $7ECFD7 ; 1B: 0=none, 1=wall, 2=receptor
  MirrorLight_Charge          = $7ECFD8 ; 1B: receptor charge frames (0..24)
  MirrorLight_SolvedMask      = $7ECFD9 ; 1B: cached solved mask synced with $7EF000,X / OOSR2
  MirrorLight_NmiStage        = $7ECFDA ; 1B: NMI DMA stage (0,1,2..5,6..7,8,$80)
  MirrorLight_PalLoaded       = $7ECFDB ; 1B: 1 when BG Pal 7 LOW C4..C6 synced
  MirrorLight_HdmaActive      = $7ECFDC ; 1B: 1 while Case-2 HDMA Ch4 ($10) armed
  MirrorLight_RoomIdx         = $7ECFDD ; 1B: matched MirrorLight_RoomTable index ($FF=none)
  MirrorLight_OriginXLo       = $7ECFDE ; 2B: beam origin room-local X
  MirrorLight_OriginXHi       = $7ECFDF
  MirrorLight_OriginYLo       = $7ECFE0 ; 2B: beam origin room-local Y
  MirrorLight_OriginYHi       = $7ECFE1
  MirrorLight_Flags           = $7ECFE2 ; 1B: flags
  MirrorLight_SourceLit       = $7ECFE3 ; 1B: 1 when current skylight/window gate is open
  MirrorLight_PrevSrcLit      = $7ECFE4 ; 1B: last rendered SourceLit state
  MirrorLight_QuadTop         = $7ECFE5 ; 1B: 0 or 32 (pool_ty & $20)
  MirrorLight_Case2SavedValid = $7ECFE6 ; 1B: 1 if PPU $98/$99/$9A/$9C/$9D/$9E saved
  MirrorLight_Case2SavedPpu   = $7ECFE7 ; 6B: saved $98, $99, $9A, $9C, $9D, $9E
  MirrorLight_ObjUploaded     = $7ECFED ; 1B: 1 when static OBJ $DF & $FA..$FD are loaded
  MirrorLight_WramEnd         = $7ECFEE
  assert MirrorLight_WramEnd <= $7ED000, "MirrorLight WRAM overlapped Lens_HdmaTable ($7ED000)"

  MirrorLight_HdmaTable       = $7ED300 ; 256B Case-2 Window-1 HDMA Ch4 table
  MirrorLight_HdmaTableEnd    = $7ED400
  assert MirrorLight_HdmaTable >= $7ED300 && MirrorLight_HdmaTableEnd <= $7EE000
endif

; OW $87 Ent 0x29 D8 Tempest Harp Seal & Sky Quest Ceremony WRAM ($7ECFEE..$7ECFF0, 3 B)
; Strictly after MirrorLight_WramEnd ($7ECFEE) and strictly below Lens_HdmaTable ($7ED000).
!SKY_D8_GATE_WRAM_DEFINED = 1
SkyD8Gate_WramStart     = $7ECFEE
SkyD8Gate_ShatterTmr    = $7ECFEE ; 1B: shatter FX countdown (0=idle, >0 counting down)
SkyD8Gate_BeatPending   = $7ECFEF ; 1B: 1 when Farore post-unseal reaction beat triggers
SkyD8Gate_CeremonyTmr   = $7ECFF0 ; 1B: 4F rescue sparkle / Harp celebration halo timer
SkyD8Gate_WramEnd       = $7ECFF1
assert MirrorLight_WramEnd <= SkyD8Gate_WramStart && SkyD8Gate_WramEnd <= $7ED000, "SkyD8Gate WRAM overlapped MirrorLight or Lens_HdmaTable"
; Dynamic weather (Overworld/weather_dynamic.asm), $7ECFF1..$7ECFF6, after the
; SkyArc MirrorLight/SkyD8Gate reservation ($7ECFCB..$7ECFF0), strictly < $7ED000.
; Volatile: garbage is reset to Clear by Weather_Validate on first use.
Weather_Current             = $7ECFF1 ; 1B: effective tier here (0 Clear,1 Overcast,2 Rain,3 Storm)
Weather_Target              = $7ECFF2 ; 1B: global ambient tier rolled on hour rollover
Weather_Source              = $7ECFF3 ; 1B: 0 ambient, 1 story, 2 Song of Storms
Weather_HoursLeft           = $7ECFF4 ; 1B: in-game hours until the next ambient roll (0-6)
Weather_LastHour            = $7ECFF5 ; 1B: last TimeState.Hours seen by Weather_HourTick
Weather_OverlaySubState     = $7ECFF6 ; 1B: sync tag (Source<<4 | Current) from the last resolve
Weather_WramEnd             = $7ECFF7
assert Weather_Current == $7ECFF1 && Weather_WramEnd <= $7ED000

; Lens of Truth circular HDMA Window 1 (WH0/WH1) Direct HDMA table ($7ED000..$7ED1FF, 512 B)
; inside vanilla-free UNUSED_7EC900, strictly after ExtraMask_WramEnd and below $7EE000.
!LENS_HDMA_WRAM_DEFINED     = 1
Lens_HdmaTable              = $7ED000 ; up to ~192 bytes per frame (radius 44 px circle)
Lens_HdmaTableEnd           = $7ED200
assert Lens_HdmaTable == $7ED000 && Lens_HdmaTableEnd <= $7EE000

; Minish interior/OOSR return stack context & pending entrance + tiny-room flag ($7ED200..$7ED23E, 63 B)
; inside UNUSED_7EC900 immediately after Lens_HdmaTableEnd and below TimeState ($7EE000).
!MINISH_WARPS_WRAM_DEFINED  = 1
MinishReturn_WramStart      = $7ED200
MinishReturn_Ctx            = $7ED200 ; 54-byte return context block
MinishReturn_Valid          = $7ED200 ; 1B: 0 = empty, 1 = active caller snapshot
MinishReturn_Mode           = $7ED201 ; 1B: saved $10 MODE ($09 OW, $07 UW, etc.)
MinishReturn_Indoors        = $7ED202 ; 1B: saved $1B INDOORS (0 = OW, 1 = UW)
MinishReturn_Facing         = $7ED203 ; 1B: saved $2F Link facing ($00/$02/$04/$06)
MinishReturn_AreaOrRoom     = $7ED204 ; 2B: saved $8A (low byte) when OW, $A0 when UW
MinishReturn_X              = $7ED206 ; 2B: saved $22 Link X
MinishReturn_Y              = $7ED208 ; 2B: saved $20 Link Y
MinishReturn_ScrollX        = $7ED20A ; 2B: saved $E2 Camera X
MinishReturn_ScrollY        = $7ED20C ; 2B: saved $E8 Camera Y
MinishReturn_Layer          = $7ED20E ; 1B: saved $EE Link layer
MinishReturn_SavedWorld     = $7ED20F ; 1B: saved $7EF3CA SavedWorld (0=LW, $40=DW)
MinishReturn_OwTilemapIdx   = $7ED210 ; 2B: saved $1C -> $7EC142 OW tilemap/BG index
MinishReturn_OwOffset       = $7ED212 ; 2B: saved $84 -> $7EC14E OW VRAM offset
MinishReturn_OwBoundsX0     = $7ED214 ; 2B: saved $0618 -> $7EC150 camera X min
MinishReturn_OwBoundsX1     = $7ED216 ; 2B: saved $061C -> $7EC152 camera X max
MinishReturn_OwBounds0      = $7ED218 ; 8B: saved $0600..$0606 -> $7EC154..$7EC15A
MinishReturn_OwBounds1      = $7ED220 ; 8B: saved $0610..$0616 -> $7EC15C..$7EC162
MinishReturn_OwBounds2      = $7ED228 ; 8B: saved $0624..$062A -> $7EC16A..$7EC170
MinishReturn_OwMainGfx      = $7ED230 ; 4B: saved $0AA0..$0AA3 -> $7EC164..$7EC167
MinishReturn_ExitHold       = $7ED234 ; 1B: $01 suppresses immediate re-trigger until leaving bbox
MinishReturn_PendingFacing  = $7ED235 ; 1B: $FF = none; $00/$02/$04/$06 restored on first OW $09 frame
MinishOosr_Pending          = $7ED236 ; 1B: $01 = Module06_UnderworldLoad applies OOSR entrance override
MinishOosr_Dir              = $7ED237 ; 1B: target OOSR Link facing ($00/$02/$04/$06)
MinishOosr_Room             = $7ED238 ; 2B: target OOSR room ID ($014B/$014C/$014D/etc.)
MinishOosr_X                = $7ED23A ; 2B: target OOSR Link X
MinishOosr_Y                = $7ED23C ; 2B: target OOSR Link Y
MinishTinyRoom_Active       = $7ED23E ; 1B: 1 while a Minish tiny-room box grew Link (Masks/minish_tiny_room.asm)
MinishReturn_WramEnd        = $7ED23F

; One bit per native interactive slot in each of 512 dungeon rooms, per visit.
; Both a cracked face and a cleared space survive an interior room transition.
; $7ED300..$7ED4FF belongs to the D8 sky rooms (MirrorLight_HdmaTable, Twin Mantas).
LooseRubble_VisitMask       = $7ED500
LooseRubble_VisitBytes      = $0400
assert LooseRubble_VisitMask >= $7ED500 && LooseRubble_VisitMask >= MinishReturn_WramEnd
LooseRubble_CrackedMask     = LooseRubble_VisitMask+LooseRubble_VisitBytes
LooseRubble_RoomAttrs       = LooseRubble_CrackedMask+LooseRubble_VisitBytes ; 16 slots x 4 cells
; One word per route, indexed with the native room/X/Y table offset.
; Low byte = $80 | heading for a temporary rubble stop, high byte = floor.
Minecart_RubbleParking = LooseRubble_RoomAttrs+$40
assert Minecart_RubbleParking+$40 <= $7EE000
assert MinishReturn_WramStart == Lens_HdmaTableEnd && MinishReturn_WramEnd <= $7EE000

; GBC Dungeon Mechanics transient WRAM ($7EDD80..$7EDD87, 8 bytes),
; strictly inside the free gap ($7EDD80..$7EDDFF) after Minecart_RubbleParking
; ($7EDD40..$7EDD7F) and below KingDodongo ($7EDE00), leaving $7ECFF7..$7ECFFF
; free for Act III (OracleCredits_ExitDelay / D9ColorFloor / GarrisonBell).
!GBC_DUNGEON_MECH_WRAM_DEFINED = 1
GbcMech_WramStart           = $7EDD80
GbcMech_LastRoomLo          = $7EDD80 ; 1B: cached $A0 low byte for room-entry edge detection
GbcMech_LastRoomHi          = $7EDD81 ; 1B: cached $A1 high byte
GbcMech_PrevCrystal         = $7EDD82 ; 1B: cached ($7EC172 & 1) crystal switch state in current room
GbcMech_NmiPending          = $7EDD83 ; 1B: $00=idle, $80=pending NMI bridge BG1 VRAM DMA
GbcMech_NmiBridgeIdx        = $7EDD84 ; 1B: byte offset into GbcMech_BridgeTable
GbcMech_FlashTimer          = $7EDD85 ; 1B: bridge materialization shimmer countdown
GbcMech_PrevShutter         = $7EDD86 ; 1B: cached $0468 shutter state for room-clear persistence
GbcMech_CurrentRipple       = $7EDD87 ; 1B: active water-current zone latch/cadence
GbcMech_WramEnd             = $7EDD88
assert GbcMech_WramStart == Minecart_RubbleParking+$40 && GbcMech_WramEnd <= $7EDE00, "GbcMech WRAM overlapped Minecart_RubbleParking or $7EDE00"

; Lens-Safe Overworld Overlay HDMA Ch2/Ch3 WRAM ($7EDD88..$7EDD97, 16 bytes)
; Strictly after GbcMech_WramEnd ($7EDD88) and strictly below KingDodongo ($7EDE00).
!OVERLAY_HDMA_WRAM_DEFINED  = 1
OverlayHdma_WramStart       = $7EDD88
OverlayHdma_Bg1Table        = $7EDD88 ; 13B ($7EDD88..$7EDD94): 4x3B Mode-2 BG1HOFS HDMA table + $00
OverlayHdma_ActivePreset    = $7EDD95 ; 1B: currently armed hdma_preset (0=off, 1=BG1HOFS, 2=COLDATA)
OverlayHdma_WramEnd         = $7EDD98
assert OverlayHdma_WramStart == GbcMech_WramEnd && OverlayHdma_WramEnd <= $7EDE00, "OverlayHdma WRAM overlapped GbcMech or $7EDE00"

; D7 Dread Galleon first-landing pan frames left (0 = idle), Overworld/d7_galleon_approach.asm.
; Strictly after OverlayHdma_WramEnd ($7EDD98) and below KingDodongo ($7EDE00).
GalleonTour_Timer           = $7EDD98 ; 1B
GalleonTour_WramEnd         = $7EDD99
assert GalleonTour_Timer == OverlayHdma_WramEnd && GalleonTour_WramEnd <= $7EDE00, "D7 Galleon pan WRAM overlapped OverlayHdma or $7EDE00"

; D1 Mushroom Grotto crystal-peg graphics refresh flag, Sprites/Objects/stretch_mushroom.asm
; (0 idle, 1 entrance restored a red peg colour, 2 graphics refresh running).
; Strictly after GalleonTour_WramEnd ($7EDD99) and below KingDodongo ($7EDE00).
D1Peg_Pending               = $7EDD99 ; 1B
D1Peg_WramEnd               = $7EDD9A
assert D1Peg_Pending == GalleonTour_WramEnd && D1Peg_WramEnd <= $7EDE00, "D1 peg WRAM overlapped GalleonTour or $7EDE00"

; Map page: the map request made on the page, run once by Menu_Exit.
; Separate conditional owner after the horse tail. $7E1EFE is Horse_AnchorArea
; when park-anywhere is on (the menu cleared her park on every open), so this
; byte sits at $7E1EFF.
base $7E1EFF
{
MenuMapTravel_Pending:   skip 1 ; 0 none, 1 field map, 3 map open: reopen page
assert MenuMapTravel_Pending == $7E1EFF
assert pc() <= $7E1F00, "Map page pending byte exceeds its bounded WRAM tail"
}
base off

; Explicit bounded aliases for the reserved palette history; no consumer yet.
SpecialOverworldPaletteHoleCache = $7E1E8C
SpecialOverworldPaletteHoleCacheEnd = $7E1EA6
assert SpecialOverworldPaletteHoleCache == SpecialOverworldPaletteHoleReference
assert SpecialOverworldPaletteHoleCacheEnd == SpecialOverworldPaletteHoleArea+1
assert SpecialOverworldPaletteHoleCacheEnd-SpecialOverworldPaletteHoleCache == 26

; SongTint_Table entry indexes (Items/ocarina.asm).
!SongTint_Healing = $00
!SongTint_Secrets = $01

if !ENABLE_HORSE_PARK_ANYWHERE == 1
; Off-Ranch parked Epona (Masks/horse_park_anywhere.asm). Her NPC cells
; replace sprite VRAM $5000-$51FF (page1 chars $00-$1F); the native cells
; are copied here first and written back. UNUSED_7F5000 has $0800 free.
Horse_OffDma   = $7F5000 ; VRAM read lands here: duplicated first word + buffer
Horse_OffBuf   = $7F5002 ; $0400 bytes, copy of VRAM $5000-$51FF
Horse_OffState = $7F5402 ; $A1 saved, $A2 Epona cells in VRAM, else native
Horse_OffClear = $7F5403 ; frames with no other page1 $00-$1F OAM user
Horse_OffSheet = $7F5404 ; $7EC2FC when the copy was taken
Horse_OffOam   = $7F5405 ; word: $0800-$09E0 OAM base of sprite $2D this frame (0 = none)
endif

; Epona overhaul transient WRAM ($7F5670-$7F57FF inside UNUSED_7F5000,
; leaving $7F5408-$7F5409 to AbyssGbc_LoadedStyle/PalStyle, $7F540A-$7F540C
; to NightPoe_Vram*, $7F540D-$7F540F to LyraSea_Vram*, $7F5410-$7F545F to
; HorseGame_*, and $7F5460-$7F5663 to KORL_Dock*).
!DYNAMIC_VRAM_WRAM_DEFINED = 1
NightPoe_VramState      = $7F540A ; 0=idle, $80=pending NMI DMA, $01=live in VRAM $5EC0/$5EE0
NightPoe_LastArea       = $7F540B ; cached $8A (OW) or $A0 low byte (UW)
NightPoe_LastInd        = $7F540C ; cached $00 (OW) or $80|($A1&1) (UW)
LyraSea_VramState       = $7F540D ; 0=idle, $80=stage1 Cheep, $81=stage2 Blooper, $01=live
LyraSea_LastArea        = $7F540E ; cached $8A (OW) or $A0 low byte (UW)
LyraSea_LastInd         = $7F540F ; cached $00 (OW) or $80|($A1&1) (UW)
!Horse_OverhaulWramDefined = 1
Horse_AnchorDir         = $7F5670 ; saved $2F facing (0=N, 2=S, 4=W, 6=E; $FF=unset)
Horse_Carrots           = $7F5671 ; current stamina carrots (0..5)
Horse_SpurTimer         = $7F5672 ; active spur decay frames (0 = base canter)
Horse_RegenTimer        = $7F5673 ; frames until next carrot restores
Horse_HudState          = $7F5674 ; cached HUD state ($FF=uninit, 0=cleared, $80|N=mounted)
Horse_JumpPrevX         = $7F5675 ; word: pre-JumpTick Link X for camera delta $31
Horse_JumpPrevY         = $7F5677 ; word: pre-JumpTick Link Y for camera delta $30
Horse_JumpCamActive     = $7F5679 ; 1 when JumpTick updated coords needing camera scroll sync
Horse_PrioCacheX        = $7F567A ; word: cached Link X for FencePriority fast skip
Horse_PrioCacheY        = $7F567C ; word: cached Link Y for FencePriority fast skip
Horse_PrioCacheDir      = $7F567E ; cached $2F for FencePriority fast skip
Horse_PrioCacheArea     = $7F567F ; cached $8A for FencePriority fast skip
Horse_PrioCacheState    = $7F5680 ; cached Horse_State for FencePriority fast skip
Horse_PrioCacheResult   = $7F5681 ; cached priority result (0 or 1)
Horse_PrioCacheValid    = $7F5682 ; 1 when FencePriority cache matches current frame
Horse_TrampleCacheX     = $7F5683 ; word: cached (LinkX & $FFF8) for bush trample fast skip
Horse_TrampleCacheY     = $7F5685 ; word: cached (LinkY & $FFF8) for bush trample fast skip
Horse_TrampleCacheDir   = $7F5687 ; cached ($F0 & $0F) for bush trample fast skip
Horse_TrampleCacheArea  = $7F5688 ; cached $8A for bush trample fast skip
Horse_TrampleCacheValid = $7F5689 ; 1 when trample grid cell already cleared
Horse_NpcLastDir        = $7F568A ; last NPC direction uploaded/drawn
Horse_PalCachedColor    = $7F568B ; word: cached tinted HorsePalette+12
Horse_PalCachedHour     = $7F568D ; cached TimeState.Hours for palette check
Horse_PalCacheValid     = $7F568E ; 1 when palette cache populated
Horse_NorthCacheValid   = $7F568F ; 1 when north solid base cache valid
Horse_NorthCacheRes     = $7F5690 ; cached north solid base result (0/1)
Horse_NorthCacheArea    = $7F5691 ; cached $8A for north solid base
Horse_NorthCacheY8      = $7F5692 ; word: cached ($20-4)>>3
Horse_NorthCacheXL      = $7F5694 ; word: cached ($22+2)>>3
Horse_NorthCacheXR      = $7F5696 ; word: cached ($22+13)>>3
Horse_NorthCacheT16L    = $7F5698 ; word: cached Tile16 at left north probe
Horse_NorthCacheT16R    = $7F569A ; word: cached Tile16 at right north probe
Horse_CgiCacheValid        = $7F569C ; 1 when 16-slot ConstrainGroundInput fallback cache initialized
Horse_FrameFenceCheckedDir = $7F569D ; dir (0..3) cleared by CheckFenceJump this frame, or $FF
Horse_CgiCache             = $7F56A0 ; 16 slots * 8 bytes ($7F56A0..$7F571F): x8,y8,tile16,area,attr
Horse_SafeTile16Cache      = $7F5720 ; 32 slots * 4 bytes ($7F5720..$7F579F): tile16,area,clear
Horse_SafeTile16Valid      = $7F57A0 ; 1 when SafeTile16Cache initialized
Horse_PrioFenceCacheHdr    = $7F57A1 ; word: (valid<<8) | $8A for 2x3 PriorityFence cache
Horse_PrioFenceCacheRes    = $7F57A3 ; cached 2x3 PriorityFence result (0=none, 1=hit)
Horse_PrioFenceCacheXZ     = $7F57A4 ; word: ($22 & $FFF0) | x_zone
Horse_PrioFenceCacheYZ     = $7F57A6 ; word: ($20 & $FFF0) | y_zone
!Horse_PolishWramDefined   = 1
Horse_Momentum             = $7F57A8 ; gallop acceleration ramp 0..24 (0=standstill, 24=full stride)
Horse_PrevMoveDir          = $7F57A9 ; previous frame cardinal facing ($2F: 0,2,4,6; $FF=unset)
Horse_PrevDpad             = $7F57AA ; previous frame D-pad nibble ($F0 & $0F) for smooth diagonal banking
Horse_CgiCache_End         = $7F57AB ; last byte used by Epona in UNUSED_7F5000
WaywardQuest_AnjuCount     = $7F57AC ; per-visit Cucco count brought near Anju (0..3)
WaywardQuest_AnjuMaskLo    = $7F57AD ; bitmask of Cucco sprite slots 0..7 counted this visit
WaywardQuest_AnjuMaskHi    = $7F57AE ; bitmask of Cucco sprite slots 8..15 counted this visit
WaywardQuest_GrannyFed     = $7F57AF ; per-visit flag (0=ready to heal +2 hearts, 1=done)
WaywardQuest_VisitArea     = $7F57B0 ; cached $8A (resets per-visit Anju/Granny latches)
!GORON_CAST_WRAM_DEFINED   = 1
GoronCast_VramState        = $7F57B1 ; 0=idle, $80..$87=8-stage NMI DMA, $01=live ($5400-$57FF)
GoronCast_LastArea         = $7F57B2 ; cached $A0/$8A low byte matching Slot 1 load
GoronCast_LastInd          = $7F57B3 ; cached $1B indoors/outdoors flag
GoronCast_PalSynced        = $7F57B4 ; cached room/area low byte synced to PALB_SPR6A+2..+30
GoronCast_PalInd           = $7F57B5 ; cached $1B indoors/outdoors flag for SP6 sync
GoronCast_PalHour          = $7F57B6 ; cached TimeState.Hours for Day/Night tinting
!MM_DEKU_WRAM_DEFINED      = 1
MmDeku_VramState           = $7F57B7 ; 0=idle, $80..$87=8-stage NMI DMA, $01=live ($5400-$57FF)
MmDeku_LastArea            = $7F57B8 ; cached $8A (OW) or $A0 low byte (UW)
MmDeku_LastInd             = $7F57B9 ; cached $00 (OW) or $80|($A1&1) (UW)
MmDeku_PalSynced           = $7F57BA ; cached room/area low byte synced to PAL_SPR6A+2..+30
MmDeku_PalInd              = $7F57BB ; cached $00/$80|($A1&1) for SP-6 sync
MmDeku_PalHour             = $7F57BC ; cached TimeState.Hours ($FF=force resync)
MmDeku_PalPreset           = $7F57BD ; active SP-6 preset (0=Coral-Teal/King, 1=Jade, 2=Cobalt)
!SEA_ZORA_CAST_WRAM_DEFINED = 1
SeaZoraCast_VramState      = $7F57BE ; 0=idle, $80..$87=8-stage NMI DMA, $01=live ($5400-$57FF)
SeaZoraCast_LastArea       = $7F57BF ; cached $8A (OW) or $A0 low byte (UW)
SeaZoraCast_LastInd        = $7F57C0 ; cached $00 (OW) or ($80|($A1&1)) (UW)
SeaZoraCast_PalSynced      = $7F57C1 ; reserved SP2 tint sync ($FF=unset)
SeaZoraCast_PalInd         = $7F57C2
SeaZoraCast_PalHour        = $7F57C3
!MM_HMS_WRAM_DEFINED       = 1
MmHms_VramState            = $7F57C4 ; 0=idle, $80..$87=8-stage NMI DMA, $01=live ($5400-$57FF)
MmHms_LastArea             = $7F57C5 ; cached $A0 low byte (indoor room)
MmHms_LastInd              = $7F57C6 ; cached ($80|($A1&1)) (indoor high-byte)
MmHms_PalSynced            = $7F57C7 ; 0=unsynced, 1=synced SP6 C1..C15 for current room
assert MmHms_PalSynced < $7F57C8, "Slot-1 cast transient WRAM collided with Horse_AnimCacheValid ($7F57C8)"
!HORSE_ANIM_CACHE_WRAM_DEFINED = 1
Horse_AnimCacheValid       = $7F57C8 ; $5A when cached $0ADC->$0134 matches current area/set/mode
Horse_AnimCacheSrc         = $7F57C9 ; word: cached $0ADC WRAM staging pointer
Horse_AnimCacheVram        = $7F57CB ; word: cached $0134 VRAM destination word address
Horse_AnimCacheSet         = $7F57CD ; word: cached $0FC0 animated tile/area word
Horse_AnimCacheArea        = $7F57CF ; byte: cached $8A overworld area
Horse_AnimCacheMod         = $7F57D0 ; byte: cached $10 main game module
!NMI_CUSTOM_DMA_WRAM_DEFINED = 1
Nmi_CustomDmaUsed          = $7F57D1 ; byte: non-zero if a custom slot-1 NMI uploader ran DMA this VBlank
Korok_VramState            = $7F57D2 ; byte: 0=unloaded, $80..$97=24-stage 256B NMI DMA, $01=live ($5000-$5BFF)
assert Korok_VramState < HylianGuard_VramState
!HYLIAN_GUARD_WRAM_DEFINED = 1
HylianGuard_VramState      = $7F57D8 ; 0=idle, $80..$87=8-stage NMI DMA, $01=live ($5400-$57FF)
HylianGuard_LastArea       = $7F57D9 ; cached $8A (OW) or $A0 low byte (UW)
HylianGuard_LastInd        = $7F57DA ; cached $00 (OW) or $80|($A1&1) (UW)
HylianGuard_PalSynced      = $7F57DB ; cached room/area low byte synced to PALB_SPR5A+2..+15
HylianGuard_PalInd         = $7F57DC ; cached $00/$80|($A1&1) for Tier 3 Indigo SP5 sync
HylianGuard_PalHour        = $7F57DD ; cached TimeState.Hours ($FF=force resync)
HylianGuard_CacheFrame     = $7F57DE ; cached ($1A ^ $0AA3) key for IsHylianSheet
HylianGuard_CacheVal       = $7F57DF ; 0=invalid, $80=cached C=0, $81=cached C=1
WorkspaceNpc_Obj5PalTag    = $7F57E0 ; 0=none, 1=Emerald aux3[$03] (GreatFairy/GbcTingle), 2=Goron 7c
GreatFairy_PalSynced       = $7F57E1 ; cached room/area low byte synced to OBJ5 Low C1..C7
GreatFairy_PalInd          = $7F57E2 ; cached $00 (OW) or $80|($A1&1) (UW) for OBJ5 Low sync
WorkspaceNpc_Obj5PalHour   = $7F57E3 ; cached TimeState.Hours ($FF=force resync)
HylianGuard_PalC7          = $7F57E4 ; word ($7F57E4-$7F57E5): expected tinted C7 at PALB_SPR5A+14/PAL_SPR5A+14
; ($7F57E6-$7F57E9 freed: GreatFairy/GbcTingle/PunchGoron all migrated to native 3BPP sheets $AC/$FA/$FB!)
WaywardNpc_VramState       = $7F57EA ; 0=idle, $80..$87=8-stage NMI DMA, $01=live ($5400-$57FF)
WaywardNpc_LastArea        = $7F57EB ; cached $8A (OW) or $A0 low byte (UW)
WaywardNpc_LastInd         = $7F57EC ; cached $00 (OW) or $80|($A1&1) (UW)
WaywardTravel_LastArea     = $7F57ED ; cached $8A (OW) for WaywardTravel_Tick
WaywardTravel_LastInd      = $7F57EE ; cached $80 (OW synced) / $01 (indoors/invalidated)
WaywardTravel_LastHour     = $7F57EF ; cached TimeState.Hours ($FF=force resync)
WaywardTravel_LastFlags    = $7F57F0 ; cached SideQuestProg2 & !SideQuest2_RanchGirl
WaywardNpc_VramPack        = $7F57F1 ; active Slot 1 pack (0=Wave 1, 1=Wave 2)
!WAYWARD_WRAM_DEFINED      = 1
assert WaywardQuest_VisitArea < GoronCast_VramState, "WaywardQuest transient WRAM collided with GoronCast_* ($7F57B1)"
assert GoronCast_PalHour < MmDeku_VramState, "GoronCast transient WRAM collided with MmDeku_* ($7F57B7)"
assert MmDeku_PalPreset < SeaZoraCast_VramState, "MmDeku transient WRAM collided with SeaZoraCast_* ($7F57BE)"
assert SeaZoraCast_PalHour < MmHms_VramState, "SeaZoraCast transient WRAM collided with MmHms_* ($7F57C4)"
assert MmHms_PalSynced < Horse_AnimCacheValid, "MmHms transient WRAM collided with Horse_AnimCacheValid ($7F57C8)"
assert MmHms_PalSynced < HylianGuard_VramState, "MmHms transient WRAM collided with HylianGuard_* ($7F57D8)"
assert HylianGuard_CacheVal < WorkspaceNpc_Obj5PalTag, "HylianGuard transient WRAM collided with WorkspaceNpc_* ($7F57E0)"
assert HylianGuard_PalC7+1 < WaywardNpc_VramState, "HylianGuard_PalC7 collided with WaywardNpc_VramState ($7F57EA)"
assert WaywardNpc_VramPack < $7F57F2, "Wayward NPC transient WRAM collided with DekuBaba_* ($7F57F2)"
DekuBaba_VramState         = $7F57F2 ; 0=idle, $80..$83=4-stage NMI DMA, $01=live
DekuBaba_LastArea          = $7F57F3 ; cached $8A (OW) or $A0 low byte (UW)
DekuBaba_LastInd           = $7F57F4 ; cached $00 (OW) or $80|($A1&1) (UW)
!DEKU_LEAF_WRAM_DEFINED    = 1
DekuLeaf_VramState         = $7F57F5 ; 0=idle, $80=stage1 OpenPad, $81=stage2 CoiledBud, $01=live
DekuLeaf_LastArea          = $7F57F6 ; cached $8A (OW) or $A0 low byte (UW)
DekuLeaf_LastInd           = $7F57F7 ; cached $00 (OW) or $80|($A1&1) (UW)
ConsumableHarvest_LastArea = $7F57F8 ; cached $8A ($FF resets latches on OW re-entry)
ConsumableHarvest_LatchLo  = $7F57F9 ; per-visit harvested bitmask for pins 0..7
ConsumableHarvest_LatchHi  = $7F57FA ; per-visit harvested bitmask for pins 8..11
ConsumableHarvest_Cooldown = $7F57FB ; frame debounce (12 pickup, 24 bag-full)
ConsumableHarvest_Award   = $7F57FF ; $80=pending banana art, otherwise visible frames remaining
assert ConsumableHarvest_Award+1 == $7F5800, "Banana award must end before Goldstar ancilla WRAM"
PigMoblin_VramState        = $7F57FC ; 0=idle, $80..$84=5-stage NMI DMA, $01=live
PigMoblin_LastArea         = $7F57FD ; cached $8A (OW) or $A0 low byte (UW)
PigMoblin_LastInd          = $7F57FE ; cached $00 (OW) or $80|($A1&1) (UW)

; PLACEHOLDER for the Song of Healing beat between Kydreeok and Ganondorf (decisions.org canon
; order: Kydreeok, Song frees Kydrog, Ganon). Until that scene exists, Ganondorf waits this many
; door-gate frames (3 s) after the Kydreeok body is dismissed. Replace with the real beat's flag.
!FinaleBeat_Frames = $B4

; =========================================================

function RGBto555(R,G,B) = ((R/8)<<10)|((G/8)<<5)|(B/8) ; zarby
function menu_offset(y,x) = (y*64)+(x*2)

; Current Dream ID (0x00-0x03)
CurrentDream   = $0426

; Dream return timer (!ENABLE_DREAM_RETURN, Sprites/NPCs/maple.asm).
; 0 = no dream in progress; else ticks (4 frames each) until Link is
; reloaded through the Dream Hut entrance. Vanilla-unused byte (Core/ram.asm).
DreamReturnTimer = $0427

; Pending consumable action requested from menu (0 = none, 1 = Honeycomb swarm, 2 = Deku Stick).
; Uses former vanilla-unused byte $0434; Core/ram.asm records this owner.
PendingSupplyAction      = $0434
!SUPPLY_ACTION_NONE      = $00
!SUPPLY_ACTION_HONEYCOMB = $01
!SUPPLY_ACTION_DEKUSTICK = $02

; Wisdom dream scene (!ENABLE_DREAM_WISDOM_SCENE, Sprites/NPCs/dream_wisdom.asm).
; Subtypes of the two staged $73 actors; room data never produces them.
; WRAM $7FF370-$7FF37F is taken (vanilla-free UNUSED_7FF180, Core/ram.asm;
; the text shade ends at $7FF367, the 2P PoC starts at $7FF400).
!DreamWisdom_SubCaptain = $D1
!DreamWisdom_SubFarore  = $D2
; Transient D3 exit-message queue. TextShade reserves through $7FF367;
; dream scene state begins at $7FF370. No SRAM or shared Lyra/BossKit scratch.
D3Prison_ExitMessage = $7FF368 ; word: $D355 only after completed escape
!D3_PRISON_ASM_LINKED = 1
DreamWisdom_Marker   = $7FF370 ; word: $D1A5 while the scene owns Link (garbage-safe)
DreamWisdom_Watchdog = $7FF372 ; word
DreamWisdom_Save99   = $7FF374 ; $99,$9A,$9C,$9D,$9E during the flash
DreamWisdom_Flash    = $7FF379 ; nonzero while the flash is on
DreamWisdom_WorldTag = $7FF37C ; word: !DW_WorldTag while DreamWisdom_SavedWorld is live
DreamWisdom_SavedWorld = $7FF37E ; $7EF3CA (world) before the hall was staged

; Power dream scene (!ENABLE_DREAM_POWER_SCENE, Sprites/NPCs/dream_power.asm).
; Two more staged $73 actors; the scene uses the Wisdom marker and locks.
!DreamPower_SubKing   = $D3
!DreamPower_SubFarore = $D4
!DreamPower_WakeLive = $D2A6
; Wisdom fall (!ENABLE_DREAM_WISDOM_FALL): the Captain's men ($D5-$D7, one
; subtype each: sprite init clears SprMiscA) and Kydrog's silhouette ($D8).
!DreamPower_SubMan0       = $D5
!DreamPower_SubSilhouette = $D8
DreamPower_WakeLine  = $7FF37A ; word: !DreamPower_WakeLive = Maple says D2.06 in the hut

; BossKit (Sprites/Bosses/boss_kit.asm) uses WRAM $7FF380-$7FF384 in the same
; vanilla-free UNUSED_7FF180 block: the boss frame load meter and earthquake.
; BossDirector (Sprites/Bosses/boss_director.asm) uses $7FF388-$7FF39D after
; it: the boss attack token, rest, hit grace, cooldowns and 8 boss bytes.
; Attract storybook (Core/Cutscene/attract_storybook.asm) uses $7FF3A0-$7FF3AF.
;
; Minish Cap Tap-to-Roll volatile state (Items/tap_roll.asm).
; Uses 11 bytes of vanilla-free UNUSED_7FF180 ($7FF3B0-$7FF3BA, strictly < $7FF3C0),
; between attract_storybook ($7FF3AF) and DBG_REINIT ($7FF3C0). Guarded by $524C ('RL').
!TAP_ROLL_WRAM_DEFINED = 1
TapRoll_Marker     = $7FF3B0 ; word: $524C ('RL') cold-init sentinel
TapRoll_State      = $7FF3B2 ; byte: 0=idle, 1=A-tap-arming, 2=active roll, 3=kneel recovery
TapRoll_Timer      = $7FF3B3 ; byte: state 1=hold frames (1..12); state 2=18..1; state 3=6..1
TapRoll_Dir        = $7FF3B4 ; byte: latched roll facing ($00=U, $02=D, $04=L, $06=R)
TapRoll_Frame      = $7FF3B5 ; byte: active 2-tile visual pose index (0..20)
TapRoll_Active     = $7FF3B6 ; byte: 1=roll visual+velocity armed (states 2..3), 0=native Link
TapRoll_LastFrame  = $7FF3B7 ; byte: $1A continuity stamp (cancels arming across NPC/menu/scroll)
TapRoll_PrevX      = $7FF3B8 ; byte: previous frame Link X low byte ($22) for wall-stall abort
TapRoll_PrevY      = $7FF3B9 ; byte: previous frame Link Y low byte ($20) for wall-stall abort
TapRoll_StallCount = $7FF3BA ; byte: consecutive zero-displacement roll frames (>=2 aborts)
assert TapRoll_StallCount < $7FF3C0, "TapRoll WRAM block reached DBG mailbox ($7FF3C0)"
;
; Debug tools mailbox (!ENABLE_DEBUG_TOOLS, Util/item_cheat.asm): WRAM
; $7FF3C0-$7FF3CF (reserved block $7FF3C0-$7FF3DF before 2P PoC $7FF400).
; Relocated from legacy $7E0730-$7E075F which overlapped minecart track tables.
DBG_REINIT_FLAGS      = $7FF3C0 ; bitfield: 01 dialog, 02 sprites, 04 overlays, 08 msgbank, 10 roomcache
DBG_REINIT_STATUS     = $7FF3C1 ; completed bits
DBG_REINIT_ERROR      = $7FF3C2 ; failed bits
DBG_REINIT_LAST       = $7FF3C3 ; last bit executed
DBG_WARP_REQUEST      = $7FF3C4 ; 0=idle, 1=overworld/special warp, 2=same-area xy, 3=dungeon room fall
DBG_WARP_AREA         = $7FF3C5 ; target overworld/special area ($00-$BF)
DBG_WARP_X_LO         = $7FF3C6 ; target Link X (16-bit LE)
DBG_WARP_X_HI         = $7FF3C7
DBG_WARP_Y_LO         = $7FF3C8 ; target Link Y (16-bit LE)
DBG_WARP_Y_HI         = $7FF3C9
DBG_WARP_STATUS       = $7FF3CA ; $5A=armed, 2=in progress, 3=complete
DBG_WARP_ERROR        = $7FF3CB ; 0=ok, 1=bad mode, 2=bad req/mode, 4=bad req, 5=unarmed, 6=bad status, 7=bad area
DBG_WARP_GFX_PENDING  = $7FF3CC ; 0=none, 1=mosaic, 2=cached-exit, 3=dungeon fall
DBG_WARP_ARM          = $7FF3CD ; write $A5 to arm
DBG_WARP_ROOM_LO      = $7FF3CE ; target dungeon room ID (16-bit LE, req=3)
DBG_WARP_ROOM_HI      = $7FF3CF
assert DBG_WARP_ROOM_HI < $7FF400

; Heavy Sword / Goronblade Hurricane Spin volatile state (Items/heavy_sword.asm).
; Uses 3 bytes of vanilla-free UNUSED_7FF180 ($7FF3D0-$7FF3D2, strictly < $7FF400).
; Not saved to SRAM; self-clears whenever Link is not spinning or dizzy.
HeavySword_HurricaneActive = $7FF3D0 ; 0 = normal spin, 1 = steerable Hurricane Spin active
HeavySword_HurricaneRevs   = $7FF3D1 ; extra Hurricane revolutions completed this spin (0..4)
HeavySword_DizzyTimer      = $7FF3D2 ; Wind Waker dizzy recovery countdown (0..45 frames)
assert HeavySword_DizzyTimer < $7FF400

; Courage boardwalk over/under crossing (Overworld/courage_crossing.asm) owns
; $7FF3D3 (CourageCrossing_State, defined there): bit0 lower trail, bit7 deck
; tilemap state known, bit6 deck drawn above Link. Volatile, not saved.

; Minish Cap Roc's Feather somersault flip volatile state (Items/jump_feather.asm).
; Uses 6 bytes of vanilla-free UNUSED_7FF180 ($7FF3F4-$7FF3F9, strictly < $7FF400),
; immediately after KORL_DockOam ($7FF3F2-$7FF3F3). Guarded by magic marker $464C ('FL').
!FEATHER_FLIP_WRAM_DEFINED = 1
FeatherFlip_Marker   = $7FF3F4 ; word: $464C ('FL') cold-init sentinel
FeatherFlip_Timer    = $7FF3F6 ; byte: remaining somersault frames (0=inactive, 1..29)
FeatherFlip_Frame    = $7FF3F7 ; byte: active 16x16 flip frame index (0..14)
FeatherFlip_Dir      = $7FF3F8 ; byte: latched takeoff facing ($00=U, $02=D, $04=L, $06=R)
FeatherFlip_Active   = $7FF3F9 ; byte: 1=flip active & NMI/OAM armed, 0=native Link
assert FeatherFlip_Active < $7FF400, "FeatherFlip WRAM block reached 2P PoC ($7FF400)"

; Roc's Cape ($7EF34D == 2) volatile glide state ($7FF3FA-$7FF3FF, strictly < $7FF400).
!ROCS_CAPE_WRAM_DEFINED = 1
RocsCape_Timer       = $7FF3FA ; byte: remaining glide frames (0=inactive)
RocsCape_Tick        = $7FF3FB ; byte: elapsed glide frames (1-based)
RocsCape_State       = $7FF3FC ; byte: bit0=armed, bit1=gliding, bit2=released/used, bit3=dash/updraft, bit4=X-btn
RocsCape_Dir         = $7FF3FD ; byte: latched takeoff facing ($00/$02/$04/$06)
RocsCape_Frame       = $7FF3FE ; byte: 0..14 active cape glide frame
RocsCape_UpdraftTmr  = $7FF3FF ; byte: cooldown frames before next updraft re-boost
assert RocsCape_UpdraftTmr < $7FF400, "RocsCape WRAM block reached 2P PoC ($7FF400)"

; Current Song
CurrentSong    = $030F

; 01 - Song of Healing
; 02 - Song of Time
; 03 - Song of Storms
SongFlag       = $FE

; Overlay camera cache variable
CameraCache    = $0632

; =========================================================
; The record format for the low table is 4 bytes:
;   byte OBJ*4+0: xxxxxxxx
;   byte OBJ*4+1: yyyyyyyy
;   byte OBJ*4+2: cccccccc
;   byte OBJ*4+3: vhoopppN

; The record format for the high table is 2 bits:
;   bit 0/2/4/6 of byte OBJ/4: X
;   bit 1/3/5/7 of byte OBJ/4: s

; Xxxxxxxxx = X position of the sprite. signed but see below.
; yyyyyyyy  = Y position of the sprite.
; cccccccc  = First tile of the sprite.
; N         = Name table of the sprite. See below for VRAM address calculation
; ppp       = Palette of the sprite. The first palette index is 128+ppp*16.
; oo        = Sprite priority. See below for details.
; h/v       = Horizontal/Vertical flip flags.
; s         = Sprite size flag. See below for details.

OamPtr       = $90
OamPtrH      = $92
OamBackup   = $0FEC

; =========================================================
; Sprite RAM

SprY         = $0D00
SprX         = $0D10
SprYH        = $0D20
SprXH        = $0D30

SprYSpeed    = $0D40
SprXSpeed    = $0D50

SprYRound    = $0D60
SprXRound    = $0D70

SprCachedX   = $0FD8
SprCachedY   = $0FDA

SprAction    = $0D80 ; Indexes the action jump table
SprFrame     = $0D90 ; Indexes the SprGfx for drawing
SprGfx       = $0DC0 ; Determine the GFX used for the sprite

SprMiscA     = $0DA0 ; Direction, position, or other misc usage
SprMiscB     = $0DB0 ; Prober parent sprite ID, misc
SprMiscC     = $0DE0 ; Cardinal direction the sprite is facing
SprMiscD     = $0E90 ; Pikit stolen item, misc usage
SprMiscE     = $0EB0 ; Head direction 0123 -> udlr
SprMiscF     = $0EC0 ; Clones
SprMiscG     = $0ED0 ; Probe whistle sfx

SprCustom    = $1CC0 ;

; Used in sprite state 0x03 (falling in water)
; used as delay in most of the sprites
SprDelay     = $0E80
SprFlash     = $0B89 ; Enemy color flash buffer

SprTimerA    = $0DF0 ; Action,    decreased by 1 each frame
SprTimerB    = $0E00 ; Animation, decreased by 1 each frame
SprTimerC    = $0E10 ;            decreased by 1 each frame
SprTimerD    = $0EE0 ;            decreased by 1 each frame
SprTimerE    = $0F10 ;            decreased by 1 each frame
SprTimerF    = $0F80 ; Gravity,   decreased by 2 each frame

SprSlot      = $0FA0 ; Current sprite slot being executed

SprStunTimer = $0B58 ; counts down from 0xFF

SprPause     = $0F00 ; Inactive if nonzero
SprFloor     = $0F20 ; 0 (top layer), 1 (bottom layer)
SprType      = $0E20 ; Sprite ID
SprSubtype   = $0E30 ; Sprite subtype

; hmwo oooo
;   o - define the number of OAM slots used by the sprite
;   w - Causes enemies to go towards the walls
;   m - Master sword ceremony sprite flag
;   h - If set, harmless. Unset you take damage from contact.
SprNbrOAM    = $0E40
SprHealth    = $0E50

; 0x00 - Sprite is dead, totally inactive
; 0x01 - Sprite falling into a pit with generic animation.
; 0x02 - Sprite transforms into a puff of smoke, often producing an item
; 0x03 - Sprite falling into deep water (optionally making a fish jump up?)
; 0x04 - Death mode for bosses
; 0x05 - Sprite falling into a pit that has a special animation
; 0x06 - Death Mode for normal creatures.
; 0x08 - Sprite is being spawned at load time.
;      An initialization routine will be run for one frame,
;      and then move on to the active state (0x09) next frame.
; 0x09 - Sprite is in the normal, active mode.
; 0x0A - Sprite is being carried by the player.
; 0x0B - Sprite is frozen and / or stunned.
SprState     = $0DD0

; nios pppt
;   n - if set, don't draw extra death anim
;   i - impervious to attacks and collision (0: normal | 1: clink)
;   o - shadow size (0: normal | 1: small)
;   s - shadow (0: no shadow | 1: shadow)
;   p - palette used for OAM props
;   t - name table used for OAM props
SprGfxProps  = $0E60

; Direction of sprite collision with wall
SprCollision = $0E70

; Definitely closely tied to the process of a sprite taking damage.
; Seems to serve as a palette cycling index, or a state variable.
; When this value is positive
; 0x80 -  Signal that the recoil process has finished
;         and will terminate during this frame.
SprRecoil    = $0EA0 ; Recoil Timer

; abbbbbbb:
;   a - start death timer
;   b - death timer
SprDeath     = $0EF0

SprYRecoil   = $0F30
SprXRecoil   = $0F40

; DIWS UUUU
;   D - boss death
;   I - Impervious to all attacks
;   W - Water slash
;   S - Draw Shadow
;   U - Unused
SprProps     = $0F50

; ISPH HHHH
;   I - ignore collisions
;   S - Statis (not alive eg beamos)
;   P - Persist code still run outside of camera
;   H - Hitbox
SprHitbox    = $0F60
SprHeight    = $0F70 ; Distance from the shadow
SprHeightS   = $0F90 ; Distance from the shadow subpixel
SprFreeze    = $0FC1 ; Seems to freeze sprites

; Primarily deals with bump damage
; tzpd bbbb
;   t - TODO
;   z - High priority target for bees to give hints
;   p - Powder interaction (0: normal | 1: ignore)
;   d - Behavior when a boss spawns (0: die | 1: live)
;   b - bump damage class
;   Bump damage classes are read from a table at $06F427 (Sprite_BumpDamageGroups)
;   Each table entry has 3 values, for green, blue, and red mails
;   class   g    b    r
;   0x00    2    1    1
;   0x01    4    4    4
;   0x02    0    0    0
;   0x03    8    4    2
;   0x04    8    8    8
;   0x05   16    8    4
;   0x06   32   16    8
;   0x07   32   24   16
;   0x08   24   16    8
;   0x09   64   48   24
SprBump      = $0CD2

; Damage sprite is enduring
SprDmgTaken       = $0CE2

; Sprite Deflection Properties
;   abcdefgh
;   a - If set, sprite is active
;   b - Same as bit 'a' for Zora.
;   c - Never queried, pushable interaction flag
;   d - If hit from front, deflect Ice Rod, Somarian missile,
;       boomerang, hookshot, and sword beam, and arrows stick in
;       it harmlessly.  If bit 1 is also set, frontal arrows will
;       instead disappear harmlessly.
;   e - If set, sprite collides with less tiles than usual
;   f - If set, impervious to sword and hammer type attacks
;   g - If set, impervious to arrows, but may have other additional meanings.
;   h - Handles behavior with previous deaths flagged in $7FDF80 (0: default | 1: ignore)
SprDefl      = $0CAA

; iwbs pppp
;   i - disable tile interaction
;   w - something water
;   b - sprite is blocked by shield
;   s - taking damage sfx to use TODO name
;   p - prize pack
SprPrize     = $0BE0

; tttt a.bp
;   t - tile interaction hitbox
;   a - deflect arrows TODO VERIFY
;   b - boss death
;   p - Sprite ignores falling into a pit when frozen?
SprTileDie   = $0B6B

; For sprites that interact with speical objects (arrows in particular)
; the special object will identify its type to the sprite via this location.
SprSpecial   = $0BB0

; If nonzero, ancillae do not interact with the sprite
; Bulletproof
SprBulletproof = $0BA0

SprRoom      = $0C9A ;X W Contains the area or room id the sprite has been loaded in
SprDrop      = $0CBA ;X W 00: Drop nothing, 01: drop normal key, 03: Drop green rupee, OtherValues: Drop big key

; Overlord
OverlordId   = $0B00
OverlordX    = $0B08
OverlordXH   = $0B10
OverlordY    = $0B18
OverlordYH   = $0B20

OverlordTimerA = $0B28
OverlordTimerB = $0B30
OverlordTimerC = $0B38

; =========================================================
; Sprite Functions

SpriteData_OAMProp = $0DB359

; Clear all properties for sprites
SpritePrep_ResetProperties = $0DB871

; set the oam coordinate for the sprite draw
Sprite_PrepOamCoord =  $06E416

; Draw the sprite depending of the position of the player
; (if he has to be over or under link)
Sprite_OAM_AllocateDeferToPlayer = $06F864

OAM_AllocateFromRegionA = $0DBA80 ; Above
OAM_AllocateFromRegionB = $0DBA84 ; Below
OAM_AllocateFromRegionC = $0DBA88 ; Above
OAM_AllocateFromRegionD = $0DBA8C ; Above
OAM_AllocateFromRegionE = $0DBA90 ; Above
OAM_AllocateFromRegionF = $0DBA94 ; Above

Sprite_DrawMultiple_quantity_preset = $05DF70

; check if the sprite is getting damage from player or items
Sprite_CheckDamageFromPlayer = $06F2AA

; check if the sprite is touching the player to damage
Sprite_CheckDamageToPlayer = $06F121

; damage the player everywhere on screen?
Sprite_AttemptDamageToPlayerPlusRecoil = $06F41F

; makes all the sprites on screen shaking
ApplyRumbleToSprites = $0680FA

Sprite_MoveLong = $1D808C

Sprite_ProjectSpeedTowardsPlayer = $06EA1A

Sprite_Decelerate_X = $05E657
Sprite_Decelerate_Y = $05E666

; =========================================================
; returns carry clear if there was no overlap
; args:
pos1_x_low    = $00
pos1_y_low    = $01
pos1_size     = $02
pos1_height   = $03

pos2_x_low    = $04
pos2_y_low    = $05
pos2_size     = $06
pos2_height   = $07

pos1_x_high   = $08
pos1_y_high   = $09
pos2_x_high   = $0A
pos2_y_high   = $0B

ans_low     = $0F
ans_high    = $0C

CheckIfHitBoxesOverlap = $0683E6

; $0FD8 = sprite's X coordinate
; $0FDA = sprite's Y coordinate
Sprite_Get16BitCoords_Local = $0684C1
Sprite_Get_16_bit_Coords = $0684BD

; load / draw a 16x16 sprite
Sprite_PrepAndDrawSingleLarge = $06DBF0

; load / draw a 8x8 sprite
Sprite_PrepAndDrawSingleSmall = $06DBF8

; draw shadow (requires additional oam allocation)
Sprite_DrawShadow = $06DC54

Sprite_DrawWaterRipple = $059FFA
Sprite_DrawRippleIfInWater = $1EFF8D

; check if the sprite is colliding with a solid tile set $0E70, X
; ----udlr , u = up, d = down, l = left, r = right
Sprite_CheckTileCollision = $06E496
Sprite_CheckTileCollision_long = $06E496

; $00[0x02]  - Entity Y coordinate
; $02[0x03?] - Entity X coordinate
; $0FA5      - Tile ID result
Sprite_GetTileAttr = $06E87B

; check if the sprite is colliding with a solid sloped tile
Sprite_CheckSlopedTileCollision = $06E8FD

; set the velocity x,y towards the player (A = speed)
Sprite_ApplySpeedTowardsPlayer = $06EA12

; \return $0E is low byte of player_y_pos - sprite_y_pos
; \return $0F is low byte of player_x_pos - sprite_x_pos
Sprite_DirectionToFacePlayer = $06EAA0

; if Link is to the left of the sprite, Y = 1, otherwise Y = 0.
Sprite_IsToRightOfPlayer = $06EACD

; return Y=1 sprite is below player, otherwise Y = 0
Sprite_IsBelowPlayer = $06EAE4

; $06 = sprite's Y coordinate
; $07 = sprite's X coordinate
Sprite_IsBelowLocation = $06EB1D

; check damage done to player if they collide on same layer
Sprite_CheckDamageToPlayerSameLayer = $06F129

; check damage done to player if they collide even if they are not on same layer
Sprite_CheckDamageToPlayerIgnoreLayer = $06F131

; play a sound loaded in A
Sound_SetSfx1PanLong = $0DBB6E
Sound_SetSfx2PanLong = $0DBB7C
Sound_SetSfx3PanLong = $0DBB8A

; =========================================================
; spawn a new sprite on screen, A = sprite id
; when using this function you have to set the position yourself
; these values belong to the sprite who used that function not the new one
; $00 low x, $01 high x
; $02 low y, $03 high y
; $04 height, $05 low x (overlord)
; $06 high x (overlord), $07 low y (overlord)
; $08 high y (overlord)
Sprite_SpawnDynamically = $1DF65D
Sprite_SpawnDynamically_slot_limited = $1DF65F

Sprite_SetSpawnedCoords = $09AE64
Sprite_SetSpawnedCoordinates = $09AE64

; move the sprite if he stand on a conveyor belt
Sprite_ApplyConveyorAdjustment = $1D8010

; Setup sprite hitbox for comparison with scrap ram
Sprite_SetupHitBoxLong = $0683EA

; player can't pass through the sprite
Sprite_BehaveAsBarrier = $1EF4F3
Sprite_PlayerCantPassThrough = $1EF4F3

; player can't hookshot to that sprite
Sprite_CancelHookshot = $0FF540
Sprite_NullifyHookshotDrag = $0FF540

; show a message box without any condition
; A = low byte of message ID to use.
; Y = high byte of message ID to use.
Sprite_ShowMessageUnconditional = $05E219

; show a message if we press A and face the sprite
; A = low byte of message ID to use.
; Y = high byte of message ID to use.
Sprite_ShowSolicitedMessage = $05E1A7
Sprite_ShowSolicitedMessageIfPlayerFacing = $05E1A7

; show a message if we touch the sprite
; should be used with Sprite_PlayerCantPassThrough
; A = low byte of message ID to use.
; Y = high byte of message ID to use.
Sprite_ShowMessageOnContact = $05E1F0
Sprite_ShowMessageFromPlayerContact = $05E1F0

; Parameters: Stack, A
JumpTableLocal = $008781
UseImplicitRegIndexedLocalJumpTable = $008781

EnableForceBlank = $00893D

Snitch_SpawnGuard = $09C02F

Sprite_KillFriends = $09EF56

Sprite_KillSelf = $09F1F8

Dungeon_SpriteInducedTilemapUpdate = $01E7A9

; =========================================================
; $04 = X
; $05 = HighX
; $06 = Y
; $07 = HighY
;   A = Speed
; \return $00 - Y Velocity
; \return $01 - X Velocity

Sprite_ProjectSpeedTowardsEntityLong = $06EA22

; =========================================================
; Guard and Prober functions
; SprMiscB contains the ID of the parent sprite to alert

Guard_ChaseLinkOnOneAxis = $05C542
Guard_ParrySwordAttacks = $06EB5E
Probe_CheckTileSolidity = $0DC26E

ProbeAndSparkCheckDirXSpeed = $05C359
ProbeAndSparkCheckDirYSpeed = $05C361
ProbeAndSparkXSpeed = $05C369
ProbeAndSparkYSpeed = $05C371

ColinearDirections = $05C381
OrthogonalDirections = $05C389
ColinearNextDirections = $05C391
OrthogonalNextDirections = $05C399

Sprite_SpawnProbeAlways_long = $05C66E

Sprite_TrackBodyToHead = $05DCA2

; =========================================================
; Misc long functions

GetRandomInt = $0DBA71

Sprite_SpawnFireball = $0DDA06
Sprite_SpawnSmallSplash = $1EA820
Sprite_SpawnSparkleGarnish = $058008
Sprite_SpawnPoofGarnish = $05AB9C

Sprite_CheckIfLifted = $06AA0C

Sprite_TransmuteToBomb = $06AD50

Sprite_RepelDash = $079291

Sprite_LoadGfxProperties = $00FC41

ThrownSprite_TileAndSpriteInteraction_long = $06DFF2

Overworld_DrawMap16_Persist = $1BC97C

; =========================================================
; Local functions which may be useful for sprites
; Sprite_AttemptZapDamage - 06EC02

; =========================================================
; Misc RAM

FrameCounter = $1A ; value that is increasing every frame
Indoor       = $1B ; 0: outside, 1: indoor
UpdPalFlag   = $15 ; Update all palettes $7EC500-$7EC700 if non-zero

RoomIndex    = $A0 ; Return the current room ID
AreaIndex    = $8A ; Return the current overworld area ID

MsgChoice    = $1CE8 ; Choice made in a message box

; D3 Prison Sequence Message IDs (expanded bank)
!Msg_GuardCaptureTaunt   = $1CC
!Msg_PrisonWakeUp        = $1CD
!Msg_PrisonCellDesc      = $1CE
!Msg_CellmateHint1       = $1CF
!Msg_CellmateHint2       = $1D0
!Msg_PostEscapeFlavor    = $1D1

; set the mosaic setting ($2106) XXXXDCBA
;   [ABCD BG1/BG2/BG3/BG4][X size of the mosaic pixels 0-16]
Mosaic       = $95

DungeonMainCheck = $021B
SpriteRanCheck = $8E

; Underworld:
;    Flags sprite deaths in underworld based on slot.
;    Indexed by 2 * room ID.
; Overworld:
;    Holds ID+1 of sprite with each position being assigned a unique byte
;    0x00 indicates no sprite in this slot
UWDEATH         = $7FDF80

RebuildHUD_long = $0DFA58

ForcePrizeDrop_long = $06FA54

TileDetect_BigArea_long = $07CF0A

Follower_Initialize = $099EFC

HandleFollowersAfterMirroring = $07AAA2

; =========================================================
; Controllers

; BYSTUDLR
;   [B BButton][Y YButton]
;   [SSelect Button][TStart Button]
;   [UDLR dpad buttons Up, Down, Left, Right]
RawJoypad1L  = $F0
; AXLRIIII
;   [A AButton][X Xbutton][L LButton][R RButton][I = controller ID]
RawJoypad1H  = $F2

; BYSTUDLR
;  [B BButton][Y YButton]
;  [SSelect Button][TStart Button]
;  [UDLR dpad buttons Up, Down, Left, Right]
PressPad1L   = $F4

; AXLRIIII
;  [A AButton][X Xbutton]
;  [L LButton][R RButton][I = controller ID]
PressPad1H   = $F6

ButtonAFlag  = $3B ; bit7: Button A is down (A-------)

; Timer for B button
; ssss tttt
;   s - spin attack in action; set to 0x9
;   t - sword swing timer
;       0x00 - No swing
;      —0x08 - Sword swing
;       0x09 - Sword primed
;      —0x0C - Poking wall
;
; Also used as a 16-bit countdown for various cutscenes:
;   Ether tablet:  0x00C0
;   Bombos tablet: 0x00E0
;   Desert tablet: 0x0001
BFLAG           = $3C

; =========================================================
; Ancilla

AnciOAMPrior = $0280 ; Ancilla oam priority if non zero use highest priority for draw
AnciColTimer = $028A ; Ancilla collision timer to prevent doing collision code too often set to 06 after a collision
AnciZSpeed   = $0294 ; Ancilla Z Speed
AnciHeight   = $029E ; Ancilla Height how far it is from its shadow
AnciHeightH  = $02A8 ; Ancilla Height hight byte how far it is from its shadow

AnciMiscA    = $0BF0 ; This can be used to do anything in ancilla
AnciMiscB    = $0C54 ; This can be used to do anything in ancilla
AnciMiscC    = $0C5E ; This can be used to do anything in ancilla (often used to track item received)
AnciMiscD    = $0C72 ; This can be used to do anything in ancilla (often used to track direction)

; General use variable for ancillae. Only intended for front slots.
; LENGTH: 0x05
AnciMiscJ    = $03CA

; General use variable for ancillae.
; LENGTH: 0x0A
ANC0MISCB    = $0385

AnciTimerA   = $0C68 ; This is a timer, value is decreased by 1 every frame

AnciY        = $0BFA ; Position Y of the ancilla (Up to Down)
AnciX        = $0C04 ; Position X of the ancilla (Left to Right)
AnciYH       = $0C0E ; High (often determine the room) Position Y of the ancilla (Up to Down)
AnciXH       = $0C18 ; High (often determine the room) Position X of the ancilla (Left to Right)
AnciXSpeed   = $0C22 ; Y Speed of the ancilla can go negative to go up
AnciYSpeed   = $0C2C ; X Speed of the ancilla can go negative to go left
AnciLayer    = $0C7C ; return the floor where the ancilla is
AnciOamBuf   = $0C86 ; Oam buffer?
AnciOAMNbr   = $0C90 ; Number of OAM slots used

AnciYsub     = $0C36 ; sub pixel for Y position for ancilla
AnciXsub     = $0C40 ; sub pixel for X position for ancilla

; Ancilla IDs
; db $00 ; 0x00 - NOTHING
; db $08 ; 0x01 - SOMARIA BULLET
; db $0C ; 0x02 - FIRE ROD SHOT
; db $10 ; 0x03 - UNUSED
; db $10 ; 0x04 - BEAM HIT
; db $04 ; 0x05 - BOOMERANG
; db $10 ; 0x06 - WALL HIT
; db $18 ; 0x07 - BOMB
; db $08 ; 0x08 - DOOR DEBRIS
; db $08 ; 0x09 - ARROW
; db $08 ; 0x0A - ARROW IN THE WALL
; db $00 ; 0x0B - ICE ROD SHOT
; db $14 ; 0x0C - SWORD BEAM_BOUNCE
; db $00 ; 0x0D - SPIN ATTACK FULL CHARGE SPARK
; db $10 ; 0x0E - BLAST WALL EXPLOSION
; db $28 ; 0x0F - BLAST WALL EXPLOSION
; db $18 ; 0x10 - BLAST WALL EXPLOSION
; db $10 ; 0x11 - ICE ROD WALL HIT
; db $10 ; 0x12 - BLAST WALL EXPLOSION
; db $10 ; 0x13 - ICE ROD SPARKLE
; db $10 ; 0x14 - BAD POINTER
; db $0C ; 0x15 - SPLASH
; db $08 ; 0x16 - HIT STARS
; db $08 ; 0x17 - SHOVEL DIRT
; db $50 ; 0x18 - ETHER SPELL
; db $00 ; 0x19 - BOMBOS SPELL
; db $10 ; 0x1A - POWDER DUST
; db $08 ; 0x1B - SWORD WALL HIT
; db $40 ; 0x1C - QUAKE SPELL
; db $00 ; 0x1D - SCREEN SHAKE
; db $0C ; 0x1E - DASH DUST
; db $24 ; 0x1F - HOOKSHOT
; db $10 ; 0x20 - BLANKET
; db $0C ; 0x21 - SNORE
; db $08 ; 0x22 - ITEM GET
; db $10 ; 0x23 - LINK POOF
; db $10 ; 0x24 - GRAVESTONE
; db $04 ; 0x25 - BAD POINTER
; db $0C ; 0x26 - SWORD SWING SPARKLE
; db $1C ; 0x27 - DUCK
; db $00 ; 0x28 - WISH POND ITEM
; db $10 ; 0x29 - MILESTONE ITEM GET
; db $14 ; 0x2A - SPIN ATTACK SPARKLE A
; db $14 ; 0x2B - SPIN ATTACK SPARKLE B
; db $10 ; 0x2C - SOMARIA BLOCK
; db $08 ; 0x2D - SOMARIA BLOCK FIZZ
; db $20 ; 0x2E - SOMARIA BLOCK FISSION
; db $10 ; 0x2F - LAMP FLAME
; db $10 ; 0x30 - BYRNA WINDUP SPARK
; db $10 ; 0x31 - BYRNA SPARK
; db $04 ; 0x32 - BLAST WALL FIREBALL
; db $00 ; 0x33 - BLAST WALL EXPLOSION
; db $80 ; 0x34 - SKULL WOODS FIRE
; db $10 ; 0x35 - MASTER SWORD GET
; db $04 ; 0x36 - FLUTE
; db $30 ; 0x37 - WEATHERVANE EXPLOSION
; db $14 ; 0x38 - CUTSCENE DUCK
; db $10 ; 0x39 - SOMARIA PLATFORM POOF
; db $00 ; 0x3A - BIG BOMB EXPLOSION
; db $10 ; 0x3B - SWORD UP SPARKLE
; db $00 ; 0x3C - SPIN ATTACK CHARGE SPARKLE
; db $00 ; 0x3D - ITEM SPLASH
; db $08 ; 0x3E - RISING CRYSTAL
; db $00 ; 0x3F - BUSH POOF
; db $10 ; 0x40 - DWARF POOF
; db $08 ; 0x41 - WATERFALL SPLASH
; db $78 ; 0x42 - HAPPINESS POND RUPEES
; db $80 ; 0x43 - GANONS TOWER CUTSCENE
AnciType     = $0C4A

AncillaInit_SetCoordsAndExit = $0980C3
Ancilla_PrepOAMCoord_long = $08F6D9
Ancilla_SetOAM_XY_long = $08F6FE
Ancilla_GetRadialProjection_long = $08FB23

Ancilla_CheckForAvailableSlot = $0FF577
Ancilla_CheckInitialTile_A = $099DD3

Ancilla_CheckSpriteCollision_long = $088DA2

Ancilla_CheckTileCollision_long = $08923B
Ancilla_CheckTileCollision_Class2_long = $089243

Ancilla_CalculateSFXPan = $0DBB5E

Ancilla_CheckDamageToSprite = $06ECB7

; Table of ancilla properties
AncillaObjectAllocation = $08806F

AncillaAdd_BombosSpell = $08AF66
AncillaAdd_FireRodShot = $0880B3
AncillaAdd_Snoring = $0980C8
AncillaAdd_Bomb = $09811F
AncillaAdd_Boomerang = $09820F
AncillaAdd_BoomerangAsClink = $098345
AncillaAdd_DugUpFlute = $098C73
AncillaAdd_ChargedSpinAttackSparkle = $098CB1
AncillaAdd_ExplodingWeatherVane = $098D11
AncillaAdd_CutsceneDuck = $098D90
AncillaAdd_SomariaPlatformPoof = $098DD2
AncillaAdd_SuperBombExplosion = $098DF9

ConfigureRevivalAncillae = $098E4E

AncillaAdd_CaneOfByrnaInitSpark = $098EE0
AncillaAdd_LampFlame = $098F1C
AncillaAdd_ShovelDirt = $098F5B
AncillaAdd_BlastWallFireball = $099031
AncillaAdd_Arrow = $0990A4
AncillaAdd_CapePoof = $09912C
AncillaAdd_BushPoof = $0991C3
AncillaAdd_EtherSpell = $0991FC
AncillaAdd_VictorySpin = $0992AC
AncillaAdd_MagicPowder = $0992F0
AncillaAdd_WallTapSpark = $099395
AncillaAdd_SwordSwingSparkle = $0993C2
AncillaAdd_QuakeSpell = $099589
AncillaAdd_IceRodShot = $099863
AncillaAdd_Splash = $0998FC
AncillaAdd_Hookshot = $099B10
AncillaAdd_Blanket = $098091

AddHappinessPondRupees = $098AE0

DeleteBoomAndByrnaSparks = $0FFD86

Sparkle_PrepOAMFromRadial = $08DA17

Fireball_SpawnTrailGarnish = $09B020

SpriteSFX_QueueSFX2WithPan = $0DBB7C
SpriteSFX_QueueSFX3WithPan = $0DBB8A

; =========================================================
; NMI Arbiter & VBlank Byte-Budget State (Option 1A)
; Verified free LowRAM tail ($7E022C-$7E023F in UNUSED_7E0224) +
; extended WRAM ($7F5F02-$7F5F21 in UNUSED_7F5F02); avoids $7F57B1-$7F57FF
; and $7F5800+ (ANC_7F5800 / Items/goldstar.asm).
; =========================================================
!NMI_ARBITER_WRAM_DEFINED = 1
!NMI_VBLANK_BUDGET        = 2560    ; $0A00 B total VBlank DMA budget per frame

!Slot1Owner_None          = $00
!Slot1Owner_HylianGuard   = $01
!Slot1Owner_WaywardNpc    = $02
!Slot1Owner_GoronCast     = $03     ; Held post-Beta-1 registration slot
!Slot1Owner_MmDeku        = $04     ; Held post-Beta-1 registration slot
!Slot1Owner_SeaZoraCast   = $05     ; Held post-Beta-1 registration slot
!Slot1Owner_MmHms         = $06     ; Held post-Beta-1 registration slot
!Slot1Owner_MapleEvent    = $07     ; World-aware Overworld Maple Event (MC LW / GBC Abyss)
!Slot1Owner_AbyssGbcEnm   = $08     ; Lane 7 Eon Abyss GBC Enemy variants ($47/$49/$4D/$B4)
!Slot1Owner_SkyLoomi      = $09     ; Sky Loomi ($2F) 4BPP NMI sheet -> Slot 1 ($5400..$57FF)
!Slot1Owner_FrogChoir       = $0A     ; Lyra Sea $AA 5-Color MM.png Frog Choir 4BPP -> Slot 1 ($5400..$57FF)
!Slot1Owner_CrescentThieves = $0B     ; Crescent Island $B3 MC Thieves 4BPP -> Slot 1 ($5400..$57FF)
!Slot1Owner_Count           = $0C
assert !Slot1Owner_Count <= 12, "Slot1_Lane* arrays hold at most 12 owners (0..11)"

Slot1_ActiveOwner         = $7E022C ; 1B: 0=none, 1..8=registered Slot-1 owner ID
Slot1_Stage               = $7E022D ; 1B: $00=idle/resident, $80..$87=active streaming chunk
Slot1_SubState            = $7E022E ; 1B: active lane pack/sub-pack index (e.g. Wayward pack 0/1)
Slot1_ArbiterActive       = $7E022F ; 1B: $01 while NmiArbiter_BeginVBlank initialized this frame
VBlank_BudgetRem          = $7E0230 ; 2B: signed remaining VBlank DMA bytes in current frame
VBlank_FrameSpent         = $7E0232 ; 2B: total VBlank DMA bytes accounted this frame
VBlank_MandatoryBytes     = $7E0234 ; 2B: Priority-1 mandatory DMA reserved at NMI start
VBlank_YieldMask          = $7E0236 ; 1B: bit0=AnimBG yielded, bit1=Slot1 yielded, bit2=KORL yielded
VBlank_LinkAdjusted       = $7E0237 ; 1B: bit0=+$340 (+832B) shortened Link prefix credit applied
Slot1_TransferBytes       = $7E0238 ; 2B: requested byte budget for active Slot-1 stage
HudTransfer_Stage         = $7E023A ; 1B: 0=idle, $05=deferred clock ($16=2), $10=CHR, $11=upper1, $12=upper2, $13=row26+done
HudTransfer_Repeat        = $7E023B ; 1B: non-zero if new $16=1 arrived mid-pass (coalesce next pass)
HudTransfer_CgramPending  = $7E023C ; 1B: non-zero if $15 CGRAM deferred 1 frame off $17 scroll
Slot1_ArbiterSpare        = $7E023D ; 3B reserved ($7E023D..$7E023F)
assert Slot1_ArbiterSpare+3 <= $7E0268, "NMI arbiter LowRAM collided with switch_hook ($0268)"

SwitchRam_Start           = $7E0240 ; 32B ($7E0240..$7E025F): D6 minecart switch channels 0..31. Mineswitch subtype $1E (30) is the $87 express lever, not channel 30 (state in D6CrewFlags bit4)
SwitchRam_End             = $7E0260
assert Slot1_ArbiterSpare+3 <= SwitchRam_Start, "NMI arbiter LowRAM overlapped SwitchRam ($0240)"
assert SwitchRam_End <= $7E0268, "SwitchRam overlapped switch_hook ($0268)"

Slot1_LaneVramMirror      = $7F5F02 ; 12B ($7F5F02..$7F5F0D): per-owner stage/state mirror
Slot1_LaneAreaCache       = $7F5F0E ; 12B ($7F5F0E..$7F5F19): per-owner last area/room key
CrescentThieves_VramState = Slot1_LaneVramMirror+!Slot1Owner_CrescentThieves
CrescentThieves_LastArea  = Slot1_LaneAreaCache+!Slot1Owner_CrescentThieves
NmiArbiter_YieldCount     = $7F5F1A ; 2B: cumulative Slot-1 yields (P2 mutex or budget overrun)
NmiArbiter_Slot1XferCnt   = $7F5F1C ; 2B: cumulative Slot-1 256B stage transfers executed
NmiArbiter_AnimYieldCnt   = $7F5F1E ; 2B: cumulative AnimBG yields
NmiArbiter_DiagFlags      = $7F5F20 ; 2B: diagnostic status flags ($7F5F20..$7F5F21)
assert Slot1_LaneAreaCache+12 <= NmiArbiter_YieldCount, "Slot1_Lane* overlapped NmiArbiter counters"
assert NmiArbiter_DiagFlags+2 <= $7F5F22, "NMI arbiter WRAM block exceeded 32 bytes ($7F5F02..$7F5F21)"

; =============================================================================
; Staged VBlank NMI Upload State (exclusive slice $7F5F22..$7F5F41)
; Eliminates mid-frame $2100=#$80 forced blanking & $4212 active spin-waits.
; =============================================================================
!MIDFRAME_NMI_WRAM_DEFINED = 1
MidframeGuards_WramBase  = $7F5F22
Wolfos_VramState         = $7F5F22 ; $00=idle, $80..$8F=16 VBlank 256B stages, $01=loaded
Wolfos_LastArea          = $7F5F23 ; Cached $8A world area for Wolfos art residency
Wolfos_LastInd           = $7F5F24 ; Cached $1B indoor flag for Wolfos art residency
D8Boss_NmiState          = $7F5F25 ; $00=idle, reserved cleanly for D8 boss GFX sync
Goldstar_NmiPending      = $7F5F26 ; $00=idle, $01=queue 64B directional handle/link DMA ($41E0/$40E0)
Goldstar_HandleSrc       = $7F5F27 ; 2B ($7F5F27..$7F5F28): 16-bit ROM offset (GFX_D6A0/C0)
Slingshot_NmiPending     = $7F5F29 ; $00=idle, $01=upload pebble+drop DMA, $02=restore bow+arrow DMA
Slingshot_VramTier       = $7F5F2A ; $00=dirty/uninit, $01=Slingshot VRAM+$7E9800, $02=Full Bow
Slingshot_PrevBowTmp     = $7F5F2B ; Pre-receipt $7EF340 scratch across AncillaAdd_ItemReceipt
Slingshot_PebbleTimers   = $7F5F2C ; 10B ($7F5F2C..$7F5F35): per-ancilla pebble range countdown
!SKYD8_LYRA_DROP_DEFINED = 1
SkyD8_LyraDropPending    = $7F5F36 ; $00=idle, $A4=D8 drop into OW $A4, $B7=D7 Kydrog escape to the OW $B7 cove
SkyD8_ArriveArea         = $7F5F37 ; OW area ($A4 or $B7) whose arrival choreography KORL_FrameTick drives
MidframeGuards_WramEnd   = $7F5F38
assert MidframeGuards_WramEnd <= $7F5F42, "Midframe NMI WRAM exceeded $7F5F22..$7F5F41"

; Twin Cloud Mantas ($C3, Room $0096) runtime state ($7ED400..$7ED477), strictly
; after MirrorLight_HdmaTableEnd ($7ED400) and strictly below $7EE000.
!TWIN_MANTAS_WRAM_DEFINED = 1
Manta_OriginX            = $7ED400 ; 2B: room $0096 base X (SprX & $FE00)
Manta_OriginY            = $7ED402 ; 2B: room $0096 base Y (SprY & $FE00)
Manta_BlowTimer          = $7ED404 ; 1B: intro blowout / death sub-timer
Manta_Phase2             = $7ED405 ; 1B: 0=both alive, 1=one defeated -> survivor enraged
Manta_Sanctuary          = $7ED406 ; 1B: 1=Sanctuary Cloud active beneath Link
Manta_FrameFlags         = $7ED407 ; 1B: bit0=blowout committed to SkyQuestFlags
Manta_X                  = $7ED408 ; 4B (2 words: Solar Manta 0, Gale Manta 1)
Manta_Y                  = $7ED40C ; 4B (2 words)
Manta_State              = $7ED410 ; 2B (0=Orbit, 1=Charge, 2=Staggered, 3=Hurt, 4=Recover, 5=Dead, 6=Dive)
Manta_HP                 = $7ED412 ; 2B (per-Manta HP: 5 -> 0)
Manta_PuffMask           = $7ED414 ; 2B (bits 0..2 = 3 Cloud Armor puffs per Manta)
Manta_Timer              = $7ED416 ; 2B (per-Manta state countdown)
Manta_Angle              = $7ED418 ; 2B (orbit / flap phase accumulator)
Manta_Flash              = $7ED41A ; 2B (hit/stun flash countdown)
Manta_TargetDeck         = $7ED41C ; 2B (0=DeckA SW, 1=DeckB N, 2=DeckC E)
Manta_StunHits           = $7ED41E ; 2B (sword strikes landed during current stagger)
Manta_PuffMode           = $7ED420 ; 6B (6 puffs: 0=orbit, 1=Gust-pulled, 2=popped)
Manta_PuffX              = $7ED426 ; 12B (6 words)
Manta_PuffY              = $7ED432 ; 12B (6 words)
Manta_OrbState           = $7ED43E ; 3B (3 orbs: 0=free, 1=enemy, 2=Mirror-reflected)
Manta_OrbOwner           = $7ED441 ; 3B (firing Manta 0/1)
Manta_OrbX               = $7ED444 ; 6B (3 words)
Manta_OrbY               = $7ED44A ; 6B (3 words)
Manta_OrbVX              = $7ED450 ; 3B (signed px/f X velocity)
Manta_OrbVY              = $7ED453 ; 3B (signed px/f Y velocity)
Manta_DraftTmr           = $7ED456 ; 2B (2 wing-draft gale eddies)
Manta_DraftX             = $7ED458 ; 4B (2 words)
Manta_DraftY             = $7ED45C ; 4B (2 words)
Manta_DebrisX            = $7ED460 ; 8B (4 blowout debris shards, words)
Manta_DebrisY            = $7ED468 ; 8B (4 words)
Manta_DebrisVX           = $7ED470 ; 4B (signed px/f)
Manta_DebrisVY           = $7ED474 ; 4B (signed px/f)
Manta_MotherPrevX        = $7ED478 ; 2B: previous Solar Mother Manta X (BG2 carry delta)
Manta_MotherPrevY        = $7ED47A ; 2B: previous Solar Mother Manta Y
Manta_GalePrevX          = $7ED47C ; 2B: previous Gale Azure Manta X (OAM carry delta)
Manta_GalePrevY          = $7ED47E ; 2B: previous Gale Azure Manta Y
Manta_SkyScrollX         = $7ED480 ; 2B: endless BG1 SkyRoom_Clouds scroll X
Manta_SkyScrollY         = $7ED482 ; 2B: endless BG1 SkyRoom_Clouds scroll Y
Manta_Bg2Hofs            = $7ED484 ; 2B: $0096 BG2 Solar Mother Manta HOFS shadow
Manta_Bg2Vofs            = $7ED486 ; 2B: $0096 BG2 Solar Mother Manta VOFS shadow
Manta_Bg2ScrollActive    = $7ED488 ; 1B: 1 while $0096 Option A1 BG2 Manta + endless BG1 sky active
Manta_RideState          = $7ED489 ; 1B: 0=free, 1=riding Mother, 2=riding Gale, 3=cloud pad
D8A0_BridgeState         = $7ED48A ; 1B: 1 after $00A0 SW bridge switch pressed (persistent per room visit)
SkyD8_LoomiDropTmr       = $7ED48B ; 1B: Ow $A4 Loomi flies Farore down countdown (120 -> 0)
Manta_CloudPadX          = $7ED48C ; 2B: emergency Buoyant Cloud-Puff spring pad X
Manta_CloudPadY          = $7ED48E ; 2B: emergency Buoyant Cloud-Puff spring pad Y
Manta_MiniState          = $7ED490 ; 2B: Mini Gyorg 0/1 (0=rest, 1=circle, 2=swoop, 3=pop)
Manta_MiniTimer          = $7ED492 ; 2B: per-mini state countdown / respawn cooldown
Manta_MiniAngle          = $7ED494 ; 2B: per-mini circle phase (0..63)
Manta_MiniVX             = $7ED496 ; 4B (2 words): signed swoop px/f X
Manta_MiniVY             = $7ED49A ; 4B (2 words): signed swoop px/f Y
Manta_MiniX              = $7ED49E ; 4B (2 words, center)
Manta_MiniY              = $7ED4A2 ; 4B (2 words, center)
Manta_MiniWramEnd        = $7ED4A6
Manta_GroundBlk          = $7ED4A6 ; 2B: collision offset of the floor patch under Link ($FFFF none)
Manta_FellFlag           = $7ED4A8 ; 1B: 1 while Link falls through open sky; respawn on a back
Manta_IslandX            = $7ED4AA ; 2B: Sanctuary Cloud island, Link X when both Mantas fell
Manta_IslandY            = $7ED4AC ; 2B: Sanctuary Cloud island, Link Y
Manta_BoltTmr            = $7ED4AE ; 1B: storm strike countdown (44 -> 0; tell > 8, strike <= 8)
Manta_BoltCool           = $7ED4AF ; 1B: frames until the next storm strike
Manta_BoltDX             = $7ED4B0 ; 2B: strike target X offset from its carrier Manta
Manta_BoltDY             = $7ED4B2 ; 2B: strike target Y offset from its carrier Manta
Manta_BoltCarrier        = $7ED4B4 ; 1B: carrier word index (0 = Mother, 2 = Gale)
Manta_VortexTmr          = $7ED4B5 ; 1B: storm vortex countdown (200 -> 0; tell > 140, surge <= 140)
Manta_VortexCool         = $7ED4B6 ; 1B: vortex cooldown (counts every other frame)
Manta_VortexDir          = $7ED4B7 ; 1B: push direction, $01 = right, $FF = left
Manta_EclTmr             = $7ED4B8 ; 1B: Mirror Eclipse countdown (150 -> 0; tell <= 120, beam <= 80, fade <= 32)
Manta_EclCool            = $7ED4B9 ; 1B: eclipse cooldown (counts every other frame)
Manta_EclX               = $7ED4BA ; 2B: light column world X
Manta_EclFlags           = $7ED4BC ; 1B: 1 = burned Link, 2 = reflected (once per beam)
Manta_EclSky             = $7ED4BD ; 6B: sky colours 113-115 saved at the eclipse
Manta_MPat               = $7ED4C3 ; 1B: Mother pattern (0 glide, 1 sweep, 2 depart tell, 3 exit, 4 away, 5 return)
Manta_MPatTmr            = $7ED4C4 ; 2B: frames left in the pattern
Manta_MPosX              = $7ED4C6 ; 2B: Mother eased X (director)
Manta_MPosY              = $7ED4C8 ; 2B: Mother eased Y
Manta_GPosX              = $7ED4CA ; 2B: Gale eased X (= Manta_MPosX+4)
Manta_GPosY              = $7ED4CC ; 2B: Gale eased Y
Manta_MSide              = $7ED4CE ; 1B: departure side, 0 = right, 1 = left
Manta_MSpeed             = $7ED4CF ; 1B: exit speed cap (px/f)
Manta_MCycle             = $7ED4D0 ; 1B: glide count (every 2nd glide ends in a departure)
Manta_PadState           = $7ED4D1 ; 1B: cloud pad 0 = up, 1 = fading, 2 = gone
Manta_PadTmr             = $7ED4D2 ; 2B: frames left in the pad state
Manta_PadAnchor          = $7ED4D4 ; 1B: pad anchor 0 = W, 1 = NE, 2 = E
Manta_AirFrom            = $7ED4D5 ; 1B: carrier Link last stood on (1 Mother, 2 Gale, 0 none); carries him in a Cape jump
Manta_IntroStep          = $7ED4D6 ; 1B: entry cinematic 0 off, 1 wait, 2 sky upload, 3 fly-in, 4 drop, 5 done
Manta_IntroT             = $7ED4D7 ; 1B: frames in the cinematic step
Manta_DiveT              = $7ED4D8 ; 1B: Gale dive pass countdown (tell > !Dive_Dash, then the dash)
Manta_DiveY              = $7ED4D9 ; 2B: dive row (world Y of the Gale's centre)
Manta_DiveDir            = $7ED4DB ; 1B: dash direction, $01 = right, $FF = left
Manta_DiveLeft           = $7ED4DC ; 1B: bits 0-6 = passes left after this one; bit 7 = hit Link this pass
Manta_GaleNext           = $7ED4DD ; 1B: Gale's next attack while it may fire: 0 = orb, 1 = dive pass
Manta_Volley             = $7ED4DE ; 1B: 1 while the second orb of a storm volley charges
Manta_TinkTmr            = $7ED4DF ; 1B: sword-on-armor tink spark / cooldown (20 -> 0)
Manta_TinkX              = $7ED4E0 ; 2B: tink spark world X
Manta_TinkY              = $7ED4E2 ; 2B: tink spark world Y
Manta_EclMode            = $7ED4E4 ; 1B: Mirror Eclipse 0 = tracking beam, 1 = sweeping beam
Manta_EclDir             = $7ED4E5 ; 1B: sweep direction, $01 = right, $FF = left
Manta_BoltMode           = $7ED4E6 ; 1B: storm strike 0 = one spot, 1 = line of 3
Manta_BoltDir            = $7ED4E7 ; 1B: line order, $01 = left to right, $FF = right to left
Manta_EclStart           = $7ED4E8 ; 2B: sweeping beam start X (world)
Manta_LightCaster        = $7ED4EA ; 1B: Manta calling the light now (0 Mother, 1 Gale)
Manta_ShieldAbs          = $7ED4EB ; 1B: frames the Mirror Shield has absorbed this light (saturates)
Manta_ShieldChg          = $7ED4EC ; 1B: held-light frames left (0 = no charge)
Manta_ShieldDir          = $7ED4ED ; 1B: Link facing ($2F) while absorbing; any other facing fires
Manta_ShieldTgt          = $7ED4EE ; 1B: the held light's target (the caster, 0/1)
Manta_ShieldImm          = $7ED4EF ; 1B: burn immunity after firing inside a live beam
Manta_PadTime            = $7ED4F0 ; 1B: frames Link has stood on the cloud pad (saturates)
Manta_ShieldCue          = $7ED4F1 ; 1B: bit0 tick played this cast, bit1 absorbing, bit2 armed
Manta_GaleFlip           = $7ED4F2 ; 1B: bit7 Gale belly-up, bits 0-6 roll frames left
Manta_BankPrevX          = $7ED4F3 ; 2B: the Mother's X last storm frame (Manta_MotherBank_Long)
Manta_Withdraw           = $7ED4F5 ; 1B: Mother at her HP floor: 0 no, 1 leaving, 2 away (Gale solo), 3 back
Manta_Stance             = $7ED4F6 ; 1B: aggro Mother stance (0 = LOW warm gold, 1 = HIGH crimson flare)
Manta_StanceTmr          = $7ED4F7 ; 2B: frames left in current aggro Mother stance
Manta_StancePal          = $7ED4F9 ; 1B: currently loaded Mother BG2 Row 5 palette (0=gold, 1=crimson, 2=flash, 3=windup)
Manta_PadPhase           = $7ED4FA ; 1B: cloud pad lower-sky wave drift phase (0..255)
Manta_PadSubTick         = $7ED4FB ; 1B: fractional tick for 0.5x cloud pad drift
Manta_Breather           = $7ED4FC ; 1B: global inter-attack breather countdown (Option A pacing)
Manta_BankSlide          = $7ED4FD ; 1B: 0=normal; bits 0-5 countdown, bit 6 (0=Gale bank, 1=Mother HIGH surge), bit 7 (0=Right/+X, 1=Left/-X toward Cloud Pad)
Manta_BankThrow          = $7ED4FE ; 1B: 0=none; bits 0-6 no-reattach grace frames, bit 7 throw dir toward Cloud Pad (0=Right/+X, 1=Left/-X)
Manta_AggroSep           = $7ED4FF ; 1B: Solo Aggro separation/retreat state & surge timer (bits 0-5 climb timer, bit 6 recover->HIGH latch)
TwinMantas_WramEnd       = $7ED500
assert TwinMantas_WramEnd <= $7ED500, "Twin Cloud Mantas WRAM exceeded $7ED400..$7ED4FF"

; Desert Garo NPC ($57 OW $36) VRAM streamer & duel visual state ($7F5F7C..$7F5F81,
; inside the post-Beta-1 block $7F5F62..$7F5F81 cleared by CrescentThieves_OnFileLoad).
!GARO_VRAM_WRAM_DEFINED = 1
Garo_VramState          = $7F5F7C ; 0=idle, $80..$83=4x256B NMI stages -> $5200-$53FF, $01=live
Garo_LastArea           = $7F5F7D ; cached $8A OW area matching VRAM $5200-$53FF upload
Garo_LastInd            = $7F5F7E ; cached $1B indoor/outdoor flag
GaroDuel_AnimTick       = $7F5F7F ; per-frame animation tick (stride / flame / crouch)
GaroDuel_SubPhase       = $7F5F80 ; duel sub-phase: 0=stalk, 1=telegraph, 2=lunge, 3=recover
GaroDuel_Facing         = $7F5F81 ; 0=Down, 1=Up, 2=Left, 3=Right
assert GaroDuel_Facing < $7F5F82, "Garo WRAM overlapped MinecartTrack_Magic ($7F5F82)"

; Resizable straight minecart track objects 0x57-0x5A (Dungeons/Objects/minecart_track_objects.asm).
; Bounded inside @dungeon-tooling's UNUSED_7F5F02 slice ($7F5F82..$7F5FA1, Core/ram.asm:6119).
MinecartTrack_Magic   = $7F5F82 ; word: $5452 ("TR") armed when a 0x57-0x5A track draws
MinecartTrack_RoomTag = $7F5F84 ; word: room ID ($A0) matching the armed draw pass
assert MinecartTrack_Magic >= $7F5F82 && MinecartTrack_RoomTag+2 <= $7F5FA2, "MinecartTrack WRAM escaped $7F5F82-$7F5FA1"

; Eon Abyss GBC mini-boss VRAM/palette/shockwave runtime slice ($7F5F86..$7F5FA1).
AbyssBoss_NmiState   = $7F5F86 ; $00=idle, $80..$8F=16x256B NMI stages -> $5800..$5FFF, $01=loaded
AbyssBoss_LoadedKind = $7F5F87 ; 0=none, 1=BigTektite, 2=Dodongo, 3=Kholdstare, 4=Gleeok, 5=Manhandla
AbyssBoss_LastRoom   = $7F5F88 ; 2B cached room ID ($A0) matching uploaded VRAM
AbyssBoss_PalKind    = $7F5F8A ; cached SP-6 palette id (bit 7 = angry/vulnerable pulse)
AbyssBoss_QuakeTimer = $7F5F8B ; local quake frames after stomp shockwave
AbyssBoss_ShockTimer = $7F5F8C ; shockwave burst countdown
AbyssBoss_ShockX     = $7F5F8D ; 2B room X of shockwave ring
AbyssBoss_ShockY     = $7F5F8F ; 2B room Y of shockwave ring
AbyssBoss_ActiveSlot = $7F5F91 ; active boss slot for NMI / shockwave coordination
AbyssBoss_WramEnd    = $7F5F92
assert AbyssBoss_WramEnd <= $7F5FA2, "AbyssBoss WRAM escaped $7F5F86..$7F5FA1"

; D8 Fractured Spire Farore companion & 8th Essence ceremony runtime slice ($7F5F92..$7F5FA1).
D8Farore_WramStart      = $7F5F92
D8Farore_HoldActive     = $7F5F92 ; 0=follow, 1=holding floor/pressure plate
D8Farore_HoldTouchGrace = $7F5F93 ; touch-release / toggle debounce frames
D8Farore_StuckTimer     = $7F5F94 ; consecutive blocked-follow frames (>=45 triggers rejoin)
D8Farore_HoldRoomLo     = $7F5F95 ; low room byte ($A0) where hold was latched
D8Farore_CueTimer       = $7F5F96 ; proximity puzzle-sparkle cooldown timer
SkyD8_RingPhase         = $7F5F97 ; 0=7-orbit, 1=8th drop-in, 2=lock+flash, 3=Farore beside Link
SkyD8_RingTimer         = $7F5F98 ; frame timer within current SkyD8_RingPhase
SkyD8_RingAngle         = $7F5F99 ; 0..255 ring rotation angle
SkyD8_Saved99           = $7F5F9A ; saved CGWSEL mirror ($99)
SkyD8_Saved9A           = $7F5F9B ; saved CGADSUB mirror ($9A)
SkyD8_Saved9C           = $7F5F9C ; saved COLDATA R ($9C)
SkyD8_Saved9D           = $7F5F9D ; saved COLDATA G ($9D)
SkyD8_Saved9E           = $7F5F9E ; saved COLDATA B ($9E)
SkyD8_FlashSaved        = $7F5F9F ; 1 while $99/$9A/$9C/$9D/$9E snapshot is live
D8Farore_LastDir        = $7F5FA0 ; last dominant walk axis/dir for facing/anim
D8Farore_Reserved       = $7F5FA1
D8Farore_WramEnd        = $7F5FA2
assert D8Farore_WramEnd <= $7F5FA2, "D8Farore/SkyD8 WRAM escaped $7F5F92..$7F5FA1"

; Sky Elevation & Hera-Parallax Engine volatile runtime WRAM ($7F5FB3..$7F5FBA, 8 B).
; Strictly past Horse_ArrowVramLoaded ($7F5FA2) and planned OOSD slot table ($7F5FA3..$7F5FB2),
; strictly below Col21_WramStart ($7F5FC2). Leaves $7F5FBB..$7F5FC1 (7 B) free.
!SKY_ELEV_WRAM_DEFINED  = 1
if defined("DISABLE_DUNGEON") && defined("DISABLE_ITEMS")
  if !DISABLE_DUNGEON == 0 && !DISABLE_ITEMS == 0
    !SKY_ELEV_DEFINED     = 1
  endif
endif
Elev_WramStart          = $7F5FB3
Elev_Flags              = $7F5FB3 ; bit0=updraft_boosted, bit1=dual_tier_sky, bit2=ascent_pending, bit3=forced_drop_E3, bit4=cloud_riding, bit5=parallax_sky_active
Elev_UpdraftZ           = $7F5FB4 ; sustained updraft upward-lift frame counter (0..16)
Elev_LayerGrace         = $7F5FB5 ; anti-oscillation cooldown frames after $EE flip or vent launch
Elev_ShaftDstRoom       = $7F5FB6 ; 2B: 16-bit target room ID ($0000..$014F) for active ascent shaft
Elev_ShaftDstX          = $7F5FB8 ; 1B: destination Tile8 X (0..63) on shaft arrival
Elev_ShaftDstY          = $7F5FB9 ; 1B: destination Tile8 Y (0..63) on shaft arrival
Elev_ShaftDstEE         = $7F5FBA ; 1B: destination $EE layer (0=upper, 1=lower)
Elev_WramEnd            = $7F5FBB
assert Elev_WramStart == $7F5FB3 && Elev_WramEnd <= $7F5FC2, "SkyElevation WRAM escaped $7F5FB3..$7F5FC1"

; Sky D8 Victory Ending OW $A4 Arrival Choreography WRAM ($7F5FBB..$7F5FC1, 7 B).
; Strictly after Elev_WramEnd ($7F5FBB) and strictly below Col21_WramStart ($7F5FC2).
SkyD8_ArriveWramStart   = $7F5FBB
SkyD8_ArriveStage       = $7F5FBB ; 1B: 0=idle, 1=FadeIn+LinkDrop+Splash, 2=BoatLeft+FaroreTop, 3=Catch+FaroreLand, 4=Settle+Merge
SkyD8_ArriveTmr         = $7F5FBC ; 1B: per-stage frame timer
SkyD8_LinkDropY         = $7F5FBD ; 1B: Link height above Lyra Sea water surface (116 -> 0)
SkyD8_BoatOffX          = $7F5FBE ; 2B: signed KoRL X offset relative to Link (-160 -> 0)
SkyD8_FaroreOffY        = $7F5FC0 ; 1B: solo Farore height above landing beside KoRL (160 -> 0)
SkyD8_FaroreSway        = $7F5FC1 ; 1B: sinusoidal horizontal glide phase while Farore descends
SkyD8_ArriveWramEnd     = $7F5FC2
assert SkyD8_ArriveWramStart == $7F5FBB && SkyD8_ArriveWramEnd <= $7F5FC2, "SkyD8 Arrive WRAM escaped $7F5FBB..$7F5FC1"

; Col 21 Main Items volatile runtime state (Items/col21_items.asm, Bank $69).
; Exclusive 52-byte slice inside vanilla-free UNUSED_7F5F02 ($7F5FC2..$7F5FF5),
; strictly after Horse_ArrowVramLoaded (< $7F5FC2) and strictly below DMGTABLE ($7F6000).
; Self-initialized via $3231 ("21") sentinel; volatile WRAM, never saved to SRAM.
!COL21_ITEMS_WRAM_DEFINED = 1
Col21_WramStart       = $7F5FC2
Col21_Magic           = $7F5FC2 ; word: $3231 ("21") cold-init sentinel
Beetle_Active         = $7F5FC4 ; 0=idle, 1=flying, 2=smooth camera return to Link
Beetle_Timer          = $7F5FC5 ; remaining flight frames (240..0) or return cap (60..0)
Beetle_XLo            = $7F5FC6 ; 16-bit world X
Beetle_XHi            = $7F5FC7
Beetle_YLo            = $7F5FC8 ; 16-bit world Y
Beetle_YHi            = $7F5FC9
Beetle_Dir            = $7F5FCA ; 0=U, 2=D, 4=L, 6=R
Beetle_Anim           = $7F5FCB ; wing flap animation counter
Beetle_SavedRoomLo    = $7F5FCC ; room/area stamp for transition auto-cancel
Beetle_SavedRoomHi    = $7F5FCD ; ($1B&1) | (($A1&1)<<1)
Beetle_PrevHp         = $7F5FCE ; Link CurrentHealth at launch (damage auto-cancel)
Beetle_CamPrevX       = $7F5FCF ; previous $E2 low byte during camera return
Beetle_CamPrevY       = $7F5FD0 ; previous $E8 low byte during camera return
Tempest_State         = $7F5FD1 ; 0=idle, 1=raised-aloft harp melody, 2=thunderbolt strikes
Tempest_Timer         = $7F5FD2 ; phase frame countdown
Tempest_BoltCount     = $7F5FD3 ; active thunderbolt OAM strike points (1..3)
Tempest_Bolt0XLo      = $7F5FD4 ; strike target 0 world XY
Tempest_Bolt0XHi      = $7F5FD5
Tempest_Bolt0YLo      = $7F5FD6
Tempest_Bolt0YHi      = $7F5FD7
Tempest_Bolt1XLo      = $7F5FD8 ; strike target 1 world XY
Tempest_Bolt1XHi      = $7F5FD9
Tempest_Bolt1YLo      = $7F5FDA
Tempest_Bolt1YHi      = $7F5FDB
Tempest_Bolt2XLo      = $7F5FDC ; strike target 2 world XY
Tempest_Bolt2XHi      = $7F5FDD
Tempest_Bolt2YLo      = $7F5FDE
Tempest_Bolt2YHi      = $7F5FDF
Tempest_SavedRoomLo   = $7F5FE0 ; room/area stamp
Tempest_SavedRoomHi   = $7F5FE1
Lens_Active           = $7F5FE2 ; 0=off, 1=true-sight active
Lens_DrainTimer       = $7F5FE3 ; frames until next 1-MP drain (16..1)
Lens_PpuSaved         = $7F5FE4 ; 1 when PPU mirrors saved & pending restore
Lens_HdmaActive       = $7F5FE5 ; 1 when HDMA Ch5 circular Window 1 is active
Lens_SavedRoomLo      = $7F5FE6 ; room/area stamp for transition auto-deactivate
Lens_SavedRoomHi      = $7F5FE7
Lens_SavedTM          = $7F5FE8 ; saved $1C (TMQ)
Lens_SavedTS          = $7F5FE9 ; saved $1D (TSQ)
Lens_SavedTMW         = $7F5FEA ; saved $1E (TMWQ)
Lens_SavedW12         = $7F5FEB ; saved $96 (W12SELQ)
Lens_SavedWOBJ        = $7F5FEC ; saved $98 (WOBJSELQ)
Lens_SavedCGWSEL      = $7F5FED ; saved $99 (CGWSELQ)
Lens_SavedCGADSUB     = $7F5FEE ; saved $9A (CGADSUBQ)
Lens_SavedHDMAEN      = $7F5FEF ; saved $9B (HDMAENQ)
Lens_SavedColR        = $7F5FF0 ; saved $9C (COLDATA R)
Lens_SavedColG        = $7F5FF1 ; saved $9D (COLDATA G)
Lens_SavedColB        = $7F5FF2 ; saved $9E (COLDATA B)
Tempest_PpuSaved      = $7F5FF3 ; 1 when Tempest storm/flash color-math mirrors saved
Tempest_SavedDir      = $7F5FF4 ; saved Link facing ($2F) during forward harp cast
Tempest_SavedCGWSEL   = $7F5FF5 ; saved $99 (CGWSELQ)
Tempest_SavedCGADSUB  = $7F5FF6 ; saved $9A (CGADSUBQ)
Tempest_SavedColR     = $7F5FF7 ; saved $9C (COLDATA R)
Tempest_SavedColG     = $7F5FF8 ; saved $9D (COLDATA G)
Tempest_SavedColB     = $7F5FF9 ; saved $9E (COLDATA B)
Beetle_Flags          = $7F5FFA ; bit0=A-boost active, bit1=Y-swoop active
Beetle_AuxTimer       = $7F5FFB ; end-of-flight burst (14..0) or swoop timer (12..0)
Tempest_SubPhase      = $7F5FFC ; Tempest Harp subphase helper
Tempest_RingRad       = $7F5FFD ; Tempest Harp expanding vortex radius
Tempest_RingAng       = $7F5FFE ; Tempest Harp vortex angle
Tempest_BgmDucked     = $7F5FFF ; 1 when Tempest Harp ducked BGM ($F2 -> $F3)
Col21_WramEnd         = $7F6000
assert Col21_WramStart == $7F5FC2 && Col21_WramEnd == $7F6000

; Expanded Doors runtime slot shadow table (OOSD v1, $7F5FA3..$7F5FB2, 16B).
; Strictly between Horse_ArrowVramLoaded ($7F5FA2) and Col21_WramStart ($7F5FC2).
ExpandedDoor_WramStart = $7F5FA3
ExpandedDoor_SlotType  = $7F5FA3 ; 16B ($7F5FA3..$7F5FB2): per-slot door type ($00=vanilla, $80..$FE=OOSD)
ExpandedDoor_WramEnd   = $7F5FB3
assert ExpandedDoor_WramStart > $7F5FA2 && ExpandedDoor_WramEnd <= Col21_WramStart, "ExpandedDoor WRAM escaped $7F5FA3..$7F5FB2"

; World-aware Overworld Maple Event transient WRAM ($7F5A58..$7F5A88 inside UNUSED_7F5A58..$7F5AFF).
!MAPLE_EVENT_WRAM_DEFINED = 1
MapleEvent_VramState     = $7F5A58 ; 1B: 0=idle, $80..$87=8x256B NMI stages, $01=live ($5400-$57FF)
MapleEvent_LastArea      = $7F5A59 ; 1B: cached $8A overworld area
MapleEvent_LastWorld     = $7F5A5A ; 1B: cached SavedWorld $7EF3CA ($00=LW, $40=Abyss, $FF=unset)
MapleEvent_PalSynced     = $7F5A5B ; 1B: 0=unsynced, 1=SP-6 synced for current event
MapleEvent_PalHour       = $7F5A5C ; 1B: cached TimeState.Hours ($FF=unset)
MapleEvent_PalSaved      = $7F5A5D ; 1B: 0=none, 1=original SP-6 C1..C15 backed up
MapleEvent_SavedPalBuf   = $7F5A5E ; 30B ($7F5A5E..$7F5A7B): saved PALB_SPR6A+2..+30 words
MapleEvent_DebugTrigger  = $7F5A7C ; 1B: deterministic test mailbox (1=force spawn if eligible)
MapleEvent_Cooldown      = $7F5A7D ; 1B: post-event cooldown frames before re-trigger
MapleEvent_KillHookSeen  = $7F5A7E ; 1B: diagnostic outdoor kill counter incremented by hook
MapleEvent_ActiveSlot    = $7F5A7F ; 1B: $FF=none, 0..15=live Sprite_MapleEvent slot
MapleEvent_BroomXLo      = $7F5A80 ; 1B: detached broom world X low byte
MapleEvent_BroomXHi      = $7F5A81 ; 1B: detached broom world X high byte
MapleEvent_BroomYLo      = $7F5A82 ; 1B: detached broom world Y low byte
MapleEvent_BroomYHi      = $7F5A83 ; 1B: detached broom world Y high byte
MapleEvent_DropSlots     = $7F5A84 ; 5B ($7F5A84..$7F5A88): spawned collectible sprite slots ($FF=empty)
MapleEvent_WramEnd       = $7F5A89
assert MapleEvent_WramEnd <= $7F5A90, "MapleEvent transient WRAM overlapped AbyssGbc_ItemsFx ($7F5A90)"

; Reserved inside UNUSED_7F5A58: $7F5A90..$7F5A9F = AbyssGbc_ItemsFx_* (Items/abyss_gbc_items_fx.asm)

; Lane 7 Eon Abyss GBC Enemy WRAM ($7F5AA0..$7F5AAF inside UNUSED_7F5A58)
!ABYSS_GBC_ENEMIES_WRAM_DEFINED = 1
AbyssGbcEnm_VariantsVramState = $7F5AA0 ; 0=idle, $80..$87=8-stage NMI DMA, $01=live ($5400-$57FF)
AbyssGbcEnm_VariantsArea      = $7F5AA1 ; cached $8A (OW) or $A0 low byte (UW)
AbyssGbcEnm_VariantsInd       = $7F5AA2 ; cached $00 (OW) or $80|($A1&1) (UW)
AbyssGbcEnm_PoesStage         = $7F5AA3 ; reserved Poe Abyss 3-stage tag
assert AbyssGbcEnm_PoesStage < $7F5AB0, "AbyssGbcEnm WRAM overlapped AbyssNpc ($7F5AB0)"

; D4 Zora Temple SeaUrchin ($AE) Slot-3 ($CC/$CE) NMI VRAM cache ($7F5AA4..$7F5AA5 inside UNUSED_7F5A58)
!SEA_URCHIN_D4_WRAM_DEFINED = 1
SeaUrchin_VramState = $7F5AA4 ; 1B: 0=idle, $80=pending 256B NMI DMA -> $5CC0/$5DC0/$5CE0/$5DE0, $01=live
SeaUrchin_LastRoom  = $7F5AA5 ; 1B: cached $A0 room low byte (D4 $0034/$0035)
assert SeaUrchin_LastRoom+1 <= $7F5AB0, "SeaUrchin D4 WRAM overlapped AbyssNpc ($7F5AB0)"

; Eon Abyss GBC NPCs runtime Slot-3 & palette cache ($7F5AB0..$7F5AB6 inside UNUSED_7F5A58)
AbyssNpc_LoadedPack  = $7F5AB0 ; 1B: active runtime pack ID (0..7), $FF = uninit
AbyssNpc_AreaKeyLo   = $7F5AB1 ; 1B: cached $A0 low byte (UW) or $8A (OW)
AbyssNpc_AreaKeyHi   = $7F5AB2 ; 1B: cached $A1 (UW) or $80 (OW)
AbyssNpc_VramMode    = $7F5AB3 ; 1B: 0=full $C0..$FF, 1=low $C0..$DF, 2=high $E0..$FF
AbyssNpc_Pal5Tag     = $7F5AB4 ; 1B: reserved palette 5 cache tag
AbyssNpc_Pal6Tag     = $7F5AB5 ; 1B: reserved palette 6 cache tag
AbyssNpc_AnimTick    = $7F5AB6 ; 1B: shared animation counter
assert AbyssNpc_AnimTick+1 <= $7F5AC0, "AbyssNpc WRAM overlapped Slot1_LaneIndCache ($7F5AC0)"

; Extended 12-owner Slot-1 indoor cache ($7F5AC0..$7F5ACB inside UNUSED_7F5A58; leaves $7F5ACC..$7F5AFF free)
Slot1_LaneIndCache   = $7F5AC0 ; 12B ($7F5AC0..$7F5ACB): per-owner last indoor flag
assert Slot1_LaneIndCache+12 <= $7F5B00, "Slot1_LaneIndCache overlapped TEXTDECOMP ($7F5B00)"

; Light World Koume & Kotake Slot-2 NMI VRAM cache ($7F5ACC..$7F5ACF inside UNUSED_7F5A58; leaves $7F5AD0..$7F5AFF free)
!GLACIA_WITCHES_WRAM_DEFINED = 1
GlaciaWitches_VramState = $7F5ACC ; 1B: 0=idle, $80/$81=2-stage 256B/f NMI DMA -> $5A00/$5B00, $01=live
GlaciaWitches_LastArea  = $7F5ACD ; 1B: cached $8A overworld area
GlaciaWitches_LastInd   = $7F5ACE ; 1B: cached $00 outdoors flag
GlaciaWitches_FlashStep = $7F5ACF ; 1B: vanish flash phase / spare transient byte
assert GlaciaWitches_FlashStep+1 <= $7F5B00, "GlaciaWitches WRAM overlapped TEXTDECOMP ($7F5B00)"

; Lost Woods Squirrel ($5A on $29) palette cache ($7F5AD0..$7F5AD3 inside UNUSED_7F5A58)
LwSquirrel_PalArea = $7F5AD0 ; 1B: last $8A overworld area where OBJ Pal 0 was synced
LwSquirrel_PalHour = $7F5AD1 ; 1B: last TimeState.Hours synced
LwSquirrel_PalC7   = $7F5AD2 ; 1B: last C7/palette epoch synced (+1B spare at $7F5AD3)
assert LwSquirrel_PalC7+2 <= $7F5B00, "LwSquirrel WRAM overlapped TEXTDECOMP ($7F5B00)"

; Col 21 shared VRAM $4090/$4190 dirty flag ($7F5AD4 inside UNUSED_7F5A58..$7F5AFF;
; Col21_WramStart..End $7F5FC2..$7F6000 is full). Set when Col21Items_NmiUpload
; overwrites $4090/$4190 and cleared after restoring vanilla Hookshot tiles.
!COL21_SLOT09_DIRTY_DEFINED = 1
Col21_Slot09Dirty  = $7F5AD4
assert Col21_Slot09Dirty < $7F5B00, "Col21_Slot09Dirty overlapped TEXTDECOMP ($7F5B00)"

; Wind Tribe ($3E) Slot-2 linear 4BPP NMI VRAM cache ($7F5AD5..$7F5AD7 inside UNUSED_7F5A58..$7F5AFF)
!WIND_TRIBE_WRAM_DEFINED = 1
WindTribe_VramState = $7F5AD5 ; 1B: 0=idle, $80..$87=8-stage 256B/f NMI DMA -> $5800..$5BFF, $01=live
WindTribe_LastArea  = $7F5AD6 ; 1B: cached $8A overworld area or $A0 room low byte
WindTribe_LastInd   = $7F5AD7 ; 1B: cached $00 outdoors or ($80|($A1&$01)) indoors
assert WindTribe_LastInd+1 <= $7F5B00, "WindTribe WRAM overlapped TEXTDECOMP ($7F5B00)"

; Sky Loomi ($2F) Slot-1 linear 4BPP NMI VRAM cache ($7F5AD8..$7F5ADA inside UNUSED_7F5A58..$7F5AFF)
!SKY_LOOMI_WRAM_DEFINED = 1
SkyLoomi_VramState  = $7F5AD8 ; 1B: 0=idle, $80..$87=8-stage 256B/f NMI DMA -> $5400..$57FF, $01=live
SkyLoomi_LastArea   = $7F5AD9 ; 1B: cached $8A overworld area or $A0 room low byte
SkyLoomi_LastInd    = $7F5ADA ; 1B: cached $00 outdoors or ($80|($A1&$01)) indoors
assert SkyLoomi_LastInd+1 <= $7F5B00, "SkyLoomi WRAM overlapped TEXTDECOMP ($7F5B00)"

; Running Man ($74) Slot-3 linear 4BPP NMI VRAM cache ($7F5ADB..$7F5ADD inside UNUSED_7F5A58..$7F5AFF)
!RUNNING_MAN_WRAM_DEFINED = 1
RunningMan_VramState = $7F5ADB ; 1B: 0=idle, $80..$87=8-stage 256B/f NMI DMA -> $5C00..$5FFF, $01=live
RunningMan_LastArea  = $7F5ADC ; 1B: cached $8A overworld area
RunningMan_LastInd   = $7F5ADD ; 1B: cached $00 outdoors

; Lyra Sea $AA 5-Color Frog Choir Slot-1 linear 4BPP NMI VRAM cache ($7F5ADE..$7F5ADF inside UNUSED_7F5A58..$7F5AFF)
!FROG_CHOIR_WRAM_DEFINED = 1
FrogChoir_VramState = $7F5ADE ; 1B: 0=idle, $80..$87=8-stage 256B/f NMI DMA -> $5400..$57FF, $01=live
FrogChoir_LastArea  = $7F5ADF ; 1B: cached $8A overworld area ($AA)
assert FrogChoir_LastArea+1 <= $7F5AE0, "FrogChoir WRAM overlapped Minecart_VramState ($7F5AE0)"
assert RunningMan_LastInd+1 <= $7F5B00, "RunningMan WRAM overlapped TEXTDECOMP ($7F5B00)"

; MC Stretch-Mushroom ($32) Slot-2 linear 4BPP NMI VRAM cache ($7F5AB7..$7F5AB9 inside UNUSED_7F5A58..$7F5AFF)
!STRETCH_MUSHROOM_WRAM_DEFINED = 1
StretchMushroom_VramState = $7F5AB7 ; 1B: 0=idle, $80..$87=8-stage 256B/f NMI DMA -> $5800..$5BFF, $01=live
StretchMushroom_LastArea  = $7F5AB8 ; 1B: cached $8A overworld area or $A0 room low byte
StretchMushroom_LastInd   = $7F5AB9 ; 1B: cached $00 outdoors or ($80|($A1&$01)) indoors
assert StretchMushroom_LastInd+1 <= $7F5AC0, "StretchMushroom WRAM overlapped Slot1_LaneIndCache ($7F5AC0)"

; Puffstool ($B1) Slot-3 linear 4BPP NMI VRAM cache ($7F5ABA..$7F5ABC inside UNUSED_7F5A58..$7F5AFF)
!PUFFSTOOL_WRAM_DEFINED = 1
Puffstool_VramState = $7F5ABA ; 1B: 0=idle, $80..$87=8-stage 256B/f NMI DMA -> $5C00..$5FFF, $01=live, $90..$93=Syrup stir pose pending
Puffstool_LastArea  = $7F5ABB ; 1B: cached $8A overworld area or $A0 room low byte
Puffstool_LastInd   = $7F5ABC ; 1B: cached $00 outdoors or ($80|($A1&$01)) indoors
assert Puffstool_LastInd+1 <= $7F5AC0, "Puffstool WRAM overlapped Slot1_LaneIndCache ($7F5AC0)"

; Minecart/SwitchTrack 4BPP + Village Cats & Cuccos 4BPP WRAM ($7F5AE0..$7F5AEF)
!MINECART_CUCCO_CAT_WRAM_DEFINED = 1
Minecart_VramState   = $7F5AE0 ; 1B: 0=idle, $80..$87=8-stage 256B/f NMI DMA -> $5400..$57FF, $01=live
Minecart_LastRoomLo  = $7F5AE1 ; 1B: cached $A0 room ID low byte
Minecart_LastRoomHi  = $7F5AE2 ; 1B: cached $A1 room ID high byte
Minecart_LastInd     = $7F5AE3 ; 1B: cached $1B indoors flag
Minecart_PalApplied  = $7F5AE4 ; 1B: 0=idle, 1=armed pre-fade, 2=SP6 C8..C15 live
Minecart_LastWorld   = $7F5AE5 ; 1B: cached $7EF3CA world flag
Cat_VramState        = $7F5AE6 ; 1B: 0=idle, $80..$85=staged 256B/f NMI DMA -> $5D00..$5FFF / $5E00..$5FFF, $01=live
Cat_LastArea         = $7F5AE7 ; 1B: cached $8A / $A0 low byte for Cat VRAM cache
Cat_LastRoomHi       = $7F5AE8 ; 1B: cached $A1 room ID high byte for Cat VRAM cache
Cat_LastInd          = $7F5AE9 ; 1B: cached $1B indoors flag for Cat VRAM cache
Cat_CoatPage         = $7F5AEA ; 1B: active coat index (0..3) loaded in Cat VRAM slot
Cat_StageMask        = $7F5AEB ; 1B: 0=full r1..r3 ($5D00..$5FFF, 6 stages), 1=co-located r2..r3 ($5E00..$5FFF, 4 stages)
Cucco_VramState      = $7F5AEC ; 1B: 0=idle, $80..$87=staged 256B/f NMI DMA -> $5C00..$5FFF / $5200..$53FF, $01=live
Cucco_LastArea       = $7F5AED ; 1B: cached $8A / $A0 low byte for Cucco VRAM cache
Cucco_LastInd        = $7F5AEE ; 1B: cached $1B indoors flag for Cucco VRAM cache
Cucco_LayoutMode     = $7F5AEF ; 1B: 0=Slot3 full $C0..$FF (8st), 1=OW00 Slot0hi $20..$3F (4st), 2=Slot3lo $C0..$DF (4st)
assert Cucco_LayoutMode+1 <= $7F5AF0, "Minecart/Cats/Cuccos WRAM overlapped Lane C ($7F5AF0..$7F5AFF)"

; King Dodongo ($92, Room $00C8) 4BPP NMI VRAM cache + SP-5 palette guard ($7F5AF0..$7F5AF4)
!KING_DODONGO_WRAM_DEFINED = 1
KingDodongo_VramState  = $7F5AF0 ; 1B: 0=idle, $80..$8F=NMI DMA stage index, $01=live
KingDodongo_LastRoomLo = $7F5AF1 ; 1B: cached $A0 room low ($C8)
KingDodongo_LastRoomHi = $7F5AF2 ; 1B: cached $A1 room high ($00)
KingDodongo_PalApplied = $7F5AF3 ; 1B: 0=default/restored, 1=Volcanic SP-5 loaded in PALB/PAL
KingDodongo_DmaCtrl    = $7F5AF4 ; 1B: bit6=target buf (0/1), bit5=completion pending, bits0..3=block ID
assert KingDodongo_DmaCtrl+1 <= $7F5AF5, "KingDodongo WRAM overflowed reserved partition"

; Captain Kydrog ($7B NPC / $CB D7 Boss) 4BPP NMI VRAM cache + SP-4 palette guard ($7F5AF5..$7F5AFA)
!KYDROG_4BPP_WRAM_DEFINED = 1
Kydrog4bpp_VramState   = $7F5AF5 ; 1B: 0=idle, $80..$97=256B/f NMI DMA stages, $01=live
Kydrog4bpp_Mode        = $7F5AF6 ; 1B: 0=none, 1=NPC Slot1 (spr43 -> $5400), 2=D7 Boss Slots1..3 ($5400..$5FFF)
Kydrog4bpp_LastLocLo   = $7F5AF7 ; 1B: cached $8A (outdoors) or $A0 (indoors)
Kydrog4bpp_LastLocHi   = $7F5AF8 ; 1B: cached $00 (outdoors) or ($80|$A1) (indoors)
Kydrog4bpp_PalApplied  = $7F5AF9 ; 1B: 0=vanilla/restored, 1=Kydrog SP-4 loaded in PALB/PAL
Kydrog4bpp_StageEnd    = $7F5AFA ; 1B: exclusive NMI end stage ($88 for Mode 1, $98 for Mode 2)

GrottoManhandla_VramState = $7F5AFD ; 0=idle, 1=guard, 2=bloom, $80..$8F guard DMA, $A0..$A5 bloom DMA
assert Kydrog4bpp_StageEnd+1 <= $7F5B00, "Kydrog4bpp WRAM overlapped TEXTDECOMP ($7F5B00)"

; D1 Light World Boss/Miniboss ($005B Giant ChuChu / $005A Manhandla) NMI VRAM stream ($7F5AFB..$7F5AFC)
!D1BOSS_GFX_WRAM_DEFINED = 1
D1BossGfx_VramState    = $7F5AFB ; 1B: 0=idle, $80..$9F=256B/f NMI DMA ($5000..$5FFF), $01=live
D1BossGfx_LoadedRoom   = $7F5AFC ; 1B: cached $A0 ($3B or $5A)
assert D1BossGfx_LoadedRoom+1 <= $7F5B00, "D1BossGfx WRAM overlapped TEXTDECOMP ($7F5B00)"

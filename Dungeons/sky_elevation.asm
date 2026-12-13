; ==============================================================================
; Sky Elevation Engine + Tower of Hera-Style Parallaxing Pit Masking (Bank $58)
; ==============================================================================
; Owns:
;   1. Tower of Hera-style half-rate BG1 sky/cloud parallax masked cleanly
;      behind BG2 pit cutouts ($1E9 + cliff lips $1DA-$1DF) with zero door-scroll
;      axis drift ($02:BB7B UnderworldSyncBG1and2Scroll -> BG1 = BG2 >> 1).
;   2. SkyRoom_DualTierList BG1 preserve guard ($4000,Y != $0000 && != $01E9)
;      so Dual-Tier Open-Sky rooms keep authored Layer-2 BG1 decks + subscreen
;      sky clouds in empty chasm cells (Astra Zora Invariant 100% preserved).
;   3. Custom UW tile types $E0..$E3 (Bank $07:D998..$D99F + bridges $07:FFC0..$FFD3):
;        $E0 = UpdraftGust  (boosts Roc's Cape to $24 >= $1A; auto-launches on foot)
;        $E1 = UpdraftShaft (vertical room-up launch via Elev_AscentTable)
;        $E2 = CloudLedge   (pass-through upper cloud floor)
;        $E3 = ForcedDropPit (bypasses RoomsWithPitDamage_Ext at $07:94A5)
;   4. Intra-room $EE elevation promotion (1->0 when $24 >= $1A + Map A clear)
;      and safe upper-to-lower drop probe (0->1 at $07:8867 & $07:9427 when
;      Map B below is walkable).
;   5. Inverse ascent-shaft room transitions ($02:8EC3 INC $A4, $07:9520 pop-up).
;   6. Roc's Cape Lv2 chest upgrade hook ($09:863E: item $21 in $012E or when
;      $7EF34D >= 1 upgrades $7EF34D -> $02 without touching Bank $2B).
;
; Resource budget:
;   - 0 B in Bank $2B or Bank $2C (all code/tables in Bank $58 $E000..$EFFF,
;     between title data and attract choreography).
;   - 8 volatile WRAM bytes at $7F5FB3..$7F5FBA (Core/symbols.asm).
;   - 20 B Bank $07 bridges at $07:FFC0..$07:FFD3 (past HotFloor $07:FFA0..$FFBF).
;
; DBR INVARIANT: Bank $58 (>= $40) does NOT mirror $0000-$1FFF or hardware I/O.
; With DBR set to the code bank, access WRAM/SRAM/ROM tables via 24-bit .l or DP .b.
; ==============================================================================

!SKY_ELEV_Z_PROMOTE     = $1A   ; 26 px — strictly above Roc's Feather $15 (21.3 px) apex
!SKY_ELEV_Z_CEILING     = $26   ; 38 px — sustained updraft climb ceiling
!SKY_ELEV_UPDRAFT_HOLD  = $12   ; 18 frames of strong upward lift on vent catch/launch
!SKY_ELEV_GRACE_FRAMES  = $10   ; 16 frames anti-oscillation cooldown

; Elev_Flags ($7F5FB3) bit definitions
!ElevFlag_UpdraftBoost  = $01
!ElevFlag_DualTierSky   = $02
!ElevFlag_AscentPending = $04
!ElevFlag_ForcedDropE3  = $08
!ElevFlag_CloudRiding   = $10
!ElevFlag_ParallaxSky   = $20
!ElevFlag_ColBMirrored  = $40

pushpc

; ==============================================================================
; Vanilla & Oracle Hook Sites (Banks $02, $07, $09, $1D)
; ==============================================================================

; 1. UnderworldSyncBG1and2Scroll ($02:BB7B, 10 of 13 bytes) — Hera half-rate parallax
assert read4($02BB7B) == $E2A520C2 && read4($02BB7F) == $E8A5E085, "UnderworldSyncBG1and2Scroll bytes moved"
assert read4($02BB83) == $20E2E685 && read1($02BB87) == $60, "UnderworldSyncBG1and2Scroll tail moved"
; $02BB85-$02BB87 (vanilla .exit: SEP #$20 : RTS) stays untouched: the BEQ at
; $02BB64 and the BNE at $02BB79 branch there when $A0 == $FFFF or $0414 is 1/5.
org $02BB7B ; @hook module=Dungeons name=SkyElev_SyncOrParallaxBG1 kind=jsl target=SkyElev_SyncOrParallaxBG1 expected_m=8 expected_x=8 expected_exit_x=8 protected_size=10
  JSL SkyElev_SyncOrParallaxBG1
  SEP #$20
  RTS
  NOP #3
assert pc() == $02BB85

; 2. Module07_07_0F_FallingFadeIn ($02:8EC3, 6 bytes) — floor INC $A4 on ascent
;    Replaces CMP #$A7 : BEQ .is_hera_fairies : DEC $A4. $02:8EC9
;    (Underworld_PlayBlipAndCacheQuadrantVisits) stays vanilla: stairs, drowning
;    and Module11 JSR into it to set the floor banner ($04A0).
assert read4($028EC3) == $11F0A7C9 && read2($028EC7) == $A4C6, "Module07_07_0F Hera/DEC $A4 site moved"
assert read2($028EC9) == $01A9 && read3($028ECB) == $04A08D, "Underworld_PlayBlipAndCacheQuadrantVisits moved"
org $028EC3 ; @hook module=Dungeons name=SkyElev_FloorCounter kind=jsl target=SkyElev_FloorCounter expected_m=8 expected_x=8 expected_exit_m=8 expected_exit_x=8 protected_size=6
  JSL SkyElev_FloorCounter
  db $B0, $0F                  ; BCS $028ED8 (.is_hera_fairies) when room $A7
assert pc() == $028EC9

; 3. Link_HandleRecoilVelocity pit trigger ($07:8867, 8 bytes, past $07:885F)
assert read4($078867) == $5D8501A9 && read4($07886B) == $5E8504A9, "Link_HandleRecoilVelocity pit trigger moved"
org $078867 ; @hook module=Dungeons name=SkyElev_OnRecoilPitFall kind=jsl target=SkyElev_OnRecoilPitFall expected_m=8 expected_x=8 expected_exit_m=8 expected_exit_x=8 protected_size=8
  JSL SkyElev_OnRecoilPitFall
  NOP #4
assert pc() == $07886F

; 4. DetermineConsequencesOfFalling entry ($07:9427, 4 bytes) — walk-off drop
assert read4($079427) == $46645064, "DetermineConsequencesOfFalling entry moved"
org $079427 ; @hook module=Dungeons name=SkyElev_OnWalkPitFall kind=jml target=SkyElev_OnWalkPitFall expected_m=8 expected_x=8 expected_exit_m=8 expected_exit_x=8 protected_size=4
  JML SkyElev_OnWalkPitFall
assert pc() == $07942B

; 5. Pit damage table dispatch ($07:94A5) is wired directly from
;    Dungeons/sky_pit_damage.asm (JML SkyElev_PitRule -> D6HubGate_PitRule)
;    to keep one canonical org site per address for check_org_overlap.py.

; 6. HandleUnderworldLandingFromPit ($07:9520, 7 bytes) — upward pop on ascent
assert read4($079520) == $22AB4B8B && read3($079524) == $0DA18E, "HandleUnderworldLandingFromPit entry moved"
org $079520 ; @hook module=Dungeons name=SkyElev_LandingFromShaft kind=jml target=SkyElev_LandingFromShaft expected_m=8 expected_x=8 expected_exit_m=8 expected_exit_x=8 protected_size=7
  JML SkyElev_LandingFromShaft
  NOP #3
assert pc() == $079527

; 7. AncillaAdd_ItemReceipt SRAM write ($09:863E) is wired directly from
;    Items/goldstar.asm (JSL RocsCape_ItemReceiptUpgrade -> ItemReceipt_KeepGoldstar)
;    to keep one canonical org site per address for check_org_overlap.py.

; 7b. AncillaAdd_ItemReceipt 4BPP GFX load ($09:87A0, 4 bytes) — red Roc's Cape receipt
assert read4($0987A0) == $00D4ED22, "AncillaAdd_ItemReceipt WriteTo4BPPBuffer_item_gfx moved"
org $0987A0 ; @hook module=Items name=RocsCape_ItemReceiptGfx kind=jsl target=RocsCape_ItemReceiptGfx expected_m=8 expected_x=8 expected_exit_m=8 expected_exit_x=8 protected_size=4
  JSL RocsCape_ItemReceiptGfx
assert pc() == $0987A4

; 8. Custom UW tile type vectors $E0..$E3 ($07:D998..$07:D99F) & sprite class ($1D:F6CF+$E0..$E3)
assert read4($07D998) == $DC54DC54 && read4($07D99C) == $DC54DC54, "UW tile vectors $E0..$E3 already occupied"
org $07D7D8+($E0*2) ; @hook module=Dungeons name=SkyElev_TileVectors kind=data protected_size=8
  dw SkyElev_Bridge_UpdraftGust    ; $E0
  dw SkyElev_Bridge_UpdraftShaft   ; $E1
  dw SkyElev_Bridge_CloudLedge     ; $E2
  dw SkyElev_Bridge_ForcedDropPit  ; $E3
assert pc() == $07D9A0

org $1DF6CF+$E0 ; @hook module=Dungeons name=SkyElev_SpriteTileClass kind=data protected_size=4
  db $00, $00, $00, $00            ; $E0..$E3 walkable/passable for sprites
assert pc() == $1DF7B3

; 9. Bank $07 Tile-Behavior Bridges ($07:FFC0..$07:FFD3, 20 B strictly past HotFloor $07:FFA0..$FFBF)
for sky_b7_chk = $07FFC0..$07FFD4
  assert read1(!sky_b7_chk) == $FF || read1(!sky_b7_chk) == $00, "Bank $07:FFC0..$FFD3 bridge slot is not free"
endfor
org $07FFC0 ; @hook module=Dungeons name=SkyElev_Bank07Bridges kind=code protected_size=20
SkyElev_Bridge_UpdraftGust:
  JSL SkyElev_TileUpdraftGust
  RTS
SkyElev_Bridge_UpdraftShaft:
  JSL SkyElev_TileUpdraftShaft
  RTS
SkyElev_Bridge_CloudLedge:
  JSL SkyElev_TileCloudLedge
  RTS
SkyElev_Bridge_ForcedDropPit:
  JSL SkyElev_TileForcedDropPit
  RTS
assert pc() == $07FFD4

; ==============================================================================
; Bank $58 Code & Tables ($58E000..$58EFFF)
; ==============================================================================
!SkyElev_InputOffset = 0
while !SkyElev_InputOffset < $1000
  assert read4($58E000+!SkyElev_InputOffset) == 0, "SkyElev allocation is occupied in the editable ROM"
  !SkyElev_InputOffset #= !SkyElev_InputOffset+4
endwhile
org $58E000 ; @manifest-org-bank=$58
SkyElev_CodeStart:

; ------------------------------------------------------------------------------
; SkyRoom_DualTierList — rooms with BOTH authored Layer-2 BG1 lower deck AND
; open-sky subscreen clouds in empty chasm cells (kept 1:1 scroll-synced).
; ------------------------------------------------------------------------------
SkyRoom_DualTierList:
  dw $013B                       ; Wind Tribe 3F (Cloud-Tier Gallery: BG1 lower deck + BG2 upper tier)
  dw $FFFF

; ------------------------------------------------------------------------------
; Elev_AscentTable — 8-byte entries for $E1 UpdraftShaft room-up launches:
;   dw src_room_16 : db src_tx, src_ty : dw dst_room_16 : db dst_tx, dst_ty_ee
;   (dst_ty_ee: bits 0..5 = dst Tile8 Y 0..63, bit 7 = dst $EE layer)
; Terminated by dw $FFFF.
; ------------------------------------------------------------------------------
Elev_AscentTable:
  dw $012E : db 28,  8 : dw $013B : db 28, 12  ; Wind Tribe 2F -> 3F ($013B North Balcony, $EE=0)
  dw $013B : db 49, 15 : dw $013F : db 12, 48  ; Wind Tribe 3F -> 4F Rescue Peak ($013F SW, $EE=0)
  dw $013F : db 10, 46 : dw $013B : db 46, 16  ; 4F SW return vent -> 3F ($013B NE, $EE=0)
  dw $013F : db 49, 19 : dw $00F7 : db 15, 42  ; 4F NE 1-way rescue vent -> 1F ($00F7, $EE=0)
  dw $FFFF

; ------------------------------------------------------------------------------
; SkyElev_SyncOrParallaxBG1 (JSL from $02:BB7B UnderworldSyncBG1and2Scroll)
; Entry: X=8, any M, D=$0000. Exit: M=16 (caller runs SEP #$20 : RTS).
; For Parallax Open-Sky rooms (Elev_Flags & $20 && $1B != 0):
;   BG1HOFS ($E0) = BG2HOFS ($E2) >> 1  (exact 0.5x Tower of Hera parallax)
;   BG1VOFS ($E6) = BG2VOFS ($E8) >> 1
; For all other rooms: exact vanilla 1:1 sync ($E0=$E2, $E6=$E8).
; ------------------------------------------------------------------------------
SkyElev_SyncOrParallaxBG1:
{
  SEP #$20
  LDA.b $1B : BEQ .sync
  LDA.l Elev_Flags : BIT.b #!ElevFlag_ParallaxSky : BEQ .sync
    REP #$20
    LDA.b $E2 : LSR A : STA.b $E0
    LDA.b $E8 : LSR A : STA.b $E6
    RTL
.sync
  REP #$20
  LDA.b $E2 : STA.b $E0
  LDA.b $E8 : STA.b $E6
  RTL
}

; ------------------------------------------------------------------------------
; SkyElev_FillRoomBG1 (JSL from SkyRoom_LoadRoom in Dungeons/sky_room_sky.asm)
; Entry: M=16, X=16, D=$0000, $A0 = current open-sky room ID.
; Exit : M=16, X=16, DBR preserved.
;   Mode D (DualTierSky): remaps BG2 cliff lips; preserves authored BG1 lower
;     tiles ($4000,Y != $0000 && != $01E9); fills only open-sky chasm cells
;     with $1D00 + SkyRoom_Clouds; keeps 1:1 scroll sync.
;   Mode P (Parallax Open-Sky, default when no floor-seated Slot-6 pipes):
;     remaps BG2 cliff lips; fills ALL 4,096 cells of $7E4000 with $1D00 +
;     full 64x64 periodic SkyRoom_Clouds; sets ElevFlag_ParallaxSky ($20) and
;     initializes $E0/$0120 = $E2>>1, $E6/$0124 = $E8>>1 for Hera parallax!
;   Mode F (Floor-Seated Pipe room): falls back to exact SkyRoom_BlankOrPipe
;     1:1 selective fill so floor-seated rounded pipe mouths never slide.
; ------------------------------------------------------------------------------
SkyElev_FillRoomBG1:
{
  PHB
  SEP #$20 : LDA.b #$7E : PHA : PLB : REP #$20

  ; Reset per-room D8 $00A0 bridge & $0096 BG2 Mother Manta state cleanly (never clobber LoomiDropTmr)
  SEP #$20
  LDA.b #$00
  STA.l D8A0_BridgeState
  STA.l Manta_Bg2ScrollActive
  REP #$20

  ; Special wall-free endless-sky boss chamber ($0096): BG2 hosts 160x96 Solar Mother Manta
  LDA.b $A0 : CMP.w #$0096 : BNE +
    JSR SkyElev_InitRoom0096_Near
    PLB
    RTL
  +

  ; 1. Check SkyRoom_DualTierList
  LDX.w #$0000
.chk_dual
  LDA.l SkyRoom_DualTierList,X : CMP.w #$FFFF : BNE + : BRL .not_dual : +
  CMP.b $A0 : BEQ .do_dual
  INX #2
  BRA .chk_dual

.do_dual
  SEP #$20
  LDA.l Elev_Flags : ORA.b #!ElevFlag_DualTierSky : AND.b #($FF-!ElevFlag_ParallaxSky) : STA.l Elev_Flags
  REP #$20
  LDY.w #$1FFE
.dual_cell
  LDA.w $2000,Y : AND.w #$03FF : CMP.w #$01E9 : BEQ .dual_sky
  CMP.w #$01DA : BCC .dual_crack
  CMP.w #$01E0 : BCS .dual_bg2_solid
    JSR SkyElev_RemapCliffAtY
    BRA .dual_sky
.dual_crack
  JSR SkyElev_IsSkyCrackChar : BCS .dual_sky
.dual_bg2_solid
  ; BG2 is solid here: preserve authored BG1 lower floor if present; else $01E9
  LDA.w $4000,Y : BEQ .dual_put_blank
  CMP.w #$01E9 : BNE .dual_keep
.dual_put_blank
  LDA.w #$01E9 : STA.w $4000,Y
  BRA .dual_keep
.dual_sky
  ; BG2 is pit/sky here: preserve authored BG1 lower deck if present; else $1D00 sky!
  LDA.w $4000,Y : BEQ .dual_put_sky
  CMP.w #$01E9 : BNE .dual_keep
.dual_put_sky
  LDA.w #$1D00 : STA.w $4000,Y
.dual_keep
  DEY : DEY : BPL .dual_cell
  JSR SkyElev_StampClouds
  PLB
  RTL

.not_dual
  ; 2. Scan BG2 ($7E2000) for any floor-seated Slot-6 pipe ($0180..$01A7).
  ;    Also remap BG2 cliff-lips ($1DA..$1DF) in the same pass!
  LDX.w #$0000                   ; X != 0 iff any floor-seated pipe found
  LDY.w #$1FFE
.scan_bg2
  LDA.w $2000,Y : AND.w #$03FF
  CMP.w #$01DA : BCC .chk_pipe
  CMP.w #$01E0 : BCS .scan_next
    PHX
    JSR SkyElev_RemapCliffAtY
    PLX
    BRA .scan_next
.chk_pipe
  CMP.w #$0180 : BCC .scan_next
  CMP.w #$01A8 : BCS .scan_next
    ; Slot-6 pipe present: test if floor-seated via SkyRoom_BlankOrPipe
    PHX
    JSL SkyRoom_BlankOrPipe
    PLX
    CMP.w #$1D00 : BEQ .scan_next
    CMP.w #$01E9 : BEQ .scan_next
      LDX.w #$0001               ; floor-seated pipe needs 1:1 BG1 backing
.scan_next
  DEY : DEY : BPL .scan_bg2

  TXA : BNE .do_pipe_1to1

  ; 3. Mode P — Pure Tower of Hera Parallax Open-Sky!
  ;    Fill ALL 4,096 cells of $7E4000 with $1D00, stamp full 64x64 clouds,
  ;    arm ElevFlag_ParallaxSky, and initialize BG1 scroll to BG2 >> 1.
  SEP #$20
  LDA.l Elev_Flags : ORA.b #!ElevFlag_ParallaxSky : STA.l Elev_Flags
  REP #$20
  LDY.w #$1FFE
  LDA.w #$1D00
.fill_all_sky
  STA.w $4000,Y
  DEY : DEY : BPL .fill_all_sky
  JSR SkyElev_StampClouds

  LDA.b $E2 : LSR A : STA.b $E0 : STA.l $7E0120
  LDA.b $E8 : LSR A : STA.b $E6 : STA.l $7E0124
  PLB
  RTL

.do_pipe_1to1
  ; Mode F — Legacy 1:1 selective fill for rooms with floor-seated Slot-6 pipes.
  SEP #$20
  LDA.l Elev_Flags : AND.b #($FF-!ElevFlag_ParallaxSky) : STA.l Elev_Flags
  REP #$20
  LDY.w #$1FFE
.pipe_cell
  LDA.w $2000,Y : AND.w #$03FF : CMP.w #$01E9 : BEQ .pipe_sky
  JSR SkyElev_IsSkyCrackChar : BCS .pipe_sky
  JSL SkyRoom_BlankOrPipe : BRA .pipe_put
.pipe_sky
  LDA.w #$1D00
.pipe_put
  STA.w $4000,Y
  DEY : DEY : BPL .pipe_cell
  JSR SkyElev_StampClouds
  PLB
  RTL
}

; Near helper (DBR=$7E, M=16, X=16): A = BG2 char ($1DA..$1DF), Y = offset.
; Remaps vanilla pit-lip char at $2000,Y to sunlit sandstone cliff char. Clobbers A, X.
SkyElev_RemapCliffAtY:
{
  SEC : SBC.w #$01DA : ASL : TAX
  LDA.w $2000,Y : BPL .keep_v
  CPX.w #$000A : BNE .keep_v
    AND.w #$6000 : ORA.w #$0CF9 : STA.w $2000,Y
    RTS
.keep_v
  AND.w #$E000 : ORA.l SkyRoom_CliffRemap,X : STA.w $2000,Y
  RTS
}

; Near helper (M=16): A = BG2 char ($0000..$03FF). Returns C=1 if sky crack / remapped cliff.
SkyElev_IsSkyCrackChar:
{
  CMP.w #$00C7 : BCC .no
  CMP.w #$00CB : BCC .yes
  CMP.w #$00D4 : BCC .no
  CMP.w #$00DC : BCC .yes
  CMP.w #$00E9 : BCC .no
  CMP.w #$00EB : BCC .yes
  CMP.w #$00F9 : BEQ .yes
.no
  CLC : RTS
.yes
  SEC : RTS
}

; Near helper (DBR=$7E, M=16, X=16): Stamps all 4 quadrant copies of SkyRoom_Clouds
; onto any $7E4000 cell holding plain sky ($1D00).
SkyElev_StampClouds:
{
  LDX.w #$0000
.loop
  LDA.l SkyRoom_Clouds+2,X : AND.w #$003F : ORA.w #$1D00 : PHA
  LDA.l SkyRoom_Clouds+2,X : AND.w #$00C0 : XBA : ORA 1,S : STA 1,S
  LDA.l SkyRoom_Clouds,X : TAY
  JSR .stamp
  TYA : CLC : ADC.w #$0040 : TAY : JSR .stamp
  TYA : CLC : ADC.w #$0FC0 : TAY : JSR .stamp
  TYA : CLC : ADC.w #$0040 : TAY : JSR .stamp
  PLA
  INX #3
  CPX.w #SkyRoom_CloudsEnd-SkyRoom_Clouds : BCC .loop
  RTS
.stamp
  LDA.w $4000,Y : CMP.w #$1D00 : BNE ..skip
  LDA 3,S : STA.w $4000,Y
..skip
  RTS
}

; ------------------------------------------------------------------------------
; SkyElev_ProbeCenter_Near
; Computes 16-bit collision cell offset in X ($0000..$0FFF) for Link's center.
; Entry: M=8, X=8.
; Exit : M=8, X=16, X = cell offset ($0000..$0FFF) in Map A ($7F2000) / Map B ($7F3000).
; Preserves Y, $02..$0F, DBR.
; ------------------------------------------------------------------------------
SkyElev_ProbeCenter_Near:
{
  REP #$30
  LDA.b $22 : CLC : ADC.w #$0008 : AND.w #$01FF : LSR #3 : PHA
  LDA.b $20 : CLC : ADC.w #$0010 : AND.w #$01F8 : ASL #3
  CLC : ADC 1,S : TAX
  PLA
  SEP #$20
  RTS
}

; ------------------------------------------------------------------------------
; SkyElev_IsSolidTile_Near (M=8) — C=1 iff tile A is solid wall ($01/$02/$03/$26/$43).
; ------------------------------------------------------------------------------
SkyElev_IsSolidTile_Near:
{
  CMP.b #$01 : BEQ .solid
  CMP.b #$02 : BEQ .solid
  CMP.b #$03 : BEQ .solid
  CMP.b #$26 : BEQ .solid
  CMP.b #$43 : BEQ .solid
  CLC : RTS
.solid
  SEC : RTS
}

; ------------------------------------------------------------------------------
; SkyElev_TriggerUpdraft_Near (M=8, X=8)
; Shared launch/boost handler for $E0 UpdraftGust (both on-foot and mid-air).
; ------------------------------------------------------------------------------
SkyElev_TriggerUpdraft_Near:
{
  JSL RocsCape_ContextEligible_Long : BCS + : RTS : +

  ; In D8 $00A0 West Wing (tx < 24), NW updraft (14,15) requires Farore holding Resonance Plate (8,12)
  LDA.b $A0 : CMP.b #$A0 : BNE .allow_updraft
  LDA.b $A1 : BNE .allow_updraft
    REP #$20
    LDA.b $22 : AND.w #$01FF : CMP.w #$00C0
    SEP #$20
    BCS .allow_updraft
    LDA.l D8Farore_HoldActive : BNE .allow_updraft
      RTS
  .allow_updraft

  LDA.l Elev_Flags : ORA.b #!ElevFlag_UpdraftBoost : STA.l Elev_Flags

  ; Case 1: Already gliding with Roc's Cape -> extend to 52f & strong Z lift
  JSL RocsCape_IsActive : BCC .not_gliding
    LDA.l RocsCape_UpdraftTmr : BNE .already_boosted
      JSL RocsCape_ApplyUpdraftBoost
      LDA.b #!SKY_ELEV_UPDRAFT_HOLD : STA.l Elev_UpdraftZ
      LDA.b #$18 : STA.b $29
  .already_boosted
    RTS

.not_gliding
  ; Case 2: Airborne jump ($5D=$02, $4D=$02) -> auto-catch into boosted cape glide
  LDA.b $5D : CMP.b #$02 : BNE .chk_ground
  LDA.b $4D : CMP.b #$02 : BNE .chk_ground
    BRA .engage_launch

.chk_ground
  ; Case 3: Walking/standing on $E0 ($5D=$00, $24=$00) -> auto-launch updraft boost!
  LDA.b $5D : BNE .ret
  LDA.l Elev_LayerGrace : BNE .ret
  LDA.b $11 : ORA.b $6C : BNE .ret
  LDA.l $7E02E4 : ORA.l $7E0FFC : BNE .ret
    ; Keep Elev_LayerGrace at 0 here so $EE 1->0 promotion fires immediately as soon
    ; as $24 crosses !SKY_ELEV_Z_PROMOTE ($1A) instead of waiting 16 frames!
    LDA.b #$02 : STA.b $5D : STA.b $4D
    LDA.b #$20 : STA.b $46
    LDA.b #$03 : STA.l $7E02C6
    STZ.b $6B : STZ.b $30 : STZ.b $31
    LDA.b #$06 : STA.b $24
    STZ.b $25

.engage_launch
  if defined("FEATHER_FLIP_WRAM_DEFINED")
    LDA.b #$00
    STA.l FeatherFlip_Active
    STA.l FeatherFlip_Timer
  endif
  LDA.b #$24 : STA.b $29 : STA.l $7E02C7
  LDA.b $2F : STA.l RocsCape_Dir
  ; Arm & engage boosted cape glide; keep X-button bit if X is currently held
  LDA.b #$0A
  BIT.b $F2 : BVC +
    ORA.b #$10
  +
  STA.l RocsCape_State
  LDA.b #!ROCS_CAPE_BOOST_FRAMES : STA.l RocsCape_Timer
  LDA.b #$01 : STA.l RocsCape_Tick
  LDA.b #$18 : STA.l RocsCape_UpdraftTmr
  LDA.b #!SKY_ELEV_UPDRAFT_HOLD : STA.l Elev_UpdraftZ
  LDA.b #$21 : STA.l $7E012E     ; SFX2.$21 updraft whoosh
.ret
  RTS
}

; ------------------------------------------------------------------------------
; SkyElev_TileUpdraftGust ($E0) — called from Bank $07 bridge (M=16, X=16).
; ------------------------------------------------------------------------------
SkyElev_TileUpdraftGust:
{
  PHP : REP #$30 : PHA : PHX : PHY
  SEP #$30
  LDA.b $10 : CMP.b #$07 : BNE .done
  LDA.b $11 : BNE .done
  JSR SkyElev_TriggerUpdraft_Near
.done
  REP #$30 : PLY : PLX : PLA : PLP
  RTL
}

; ------------------------------------------------------------------------------
; SkyElev_SnapCamWithBase_Near (M=8, X=8, $04=room_base_x, $06=room_base_y)
; Updates $A9/$AA, $0600..$060E, $E2/$011E, $E8/$0122, $E0/$0120, $E6/$0124, $0618..$061E
; to match destination quadrant & clamped camera centered on ($22, $20). Preserves Y.
; ------------------------------------------------------------------------------
SkyElev_SnapCamWithBase_Near:
{
  LDA.l Elev_ShaftDstX : LSR #5 : AND.b #$01 : STA.b $A9
  LDA.l Elev_ShaftDstY : LSR #4 : AND.b #$02 : STA.b $AA

  REP #$20
  LDA.b $A9 : AND.w #$0001 : XBA : STA.b $08 ; qx_off = $0000 or $0100
  LDA.b $AA : AND.w #$0002 : LSR A : XBA : STA.b $0A ; qy_off = $0000 or $0100

  ; Horizontal bounds $0608..$060E
  LDA.b $04 : STA.l $7E060A
  CLC : ADC.w #$0100 : STA.l $7E060E
  LDA.b $04 : CLC : ADC.b $08 : STA.l $7E0608 : STA.l $7E060C

  ; Vertical bounds $0600..$0606
  LDA.b $06 : STA.l $7E0602
  CLC : ADC.w #$0110 : STA.l $7E0606
  LDA.b $06 : CLC : ADC.b $0A : STA.l $7E0600
  CLC : ADC.w #$0010 : STA.l $7E0604

  ; X scroll = clamp($22 - $0078, $0608[+2], $060C[+2])
  SEP #$10
  LDA.b $A6 : AND.w #$0002 : TAX
  LDA.b $22 : CMP.w #$0078 : BCC .use_xmin
    SEC : SBC.w #$0078
    CMP.l $7E0608,X : BCS +
.use_xmin:
    LDA.l $7E0608,X
+
    CMP.l $7E060C,X : BCC +
    LDA.l $7E060C,X
+
  STA.b $E2 : STA.l $7E011E

  ; Y scroll = clamp($20 - $0060, $0600[+2], $0604[+2])
  LDA.b $A7 : AND.w #$0002 : TAX
  LDA.b $20 : CMP.w #$0060 : BCC .use_ymin
    SEC : SBC.w #$0060
    CMP.l $7E0600,X : BCS +
.use_ymin:
    LDA.l $7E0600,X
+
    CMP.l $7E0604,X : BCC +
    LDA.l $7E0604,X
+
  STA.b $E8 : STA.l $7E0122

  ; BG1 scroll sync (1:1 or 0.5x when ElevFlag_ParallaxSky set)
  SEP #$20
  LDA.l Elev_Flags : BIT.b #!ElevFlag_ParallaxSky : REP #$20 : BEQ .bg1_sync
    LDA.b $E2 : LSR A : STA.b $E0 : STA.l $7E0120
    LDA.b $E8 : LSR A : STA.b $E6 : STA.l $7E0124
    BRA .triggers
.bg1_sync
  LDA.b $E2 : STA.b $E0 : STA.l $7E0120
  LDA.b $E8 : STA.b $E6 : STA.l $7E0124

.triggers
  LDA.b $E8 : AND.w #$01FF : CLC : ADC.w #$006E : STA.l $7E0618 : INC #2 : STA.l $7E061A
  LDA.b $E2 : AND.w #$01FF : CLC : ADC.w #$007E : STA.l $7E061C : INC #2 : STA.l $7E061E
  SEP #$30
  RTS
}

; ------------------------------------------------------------------------------
; SkyElev_TryAscentShaft_Near (M=8, X=8)
; Scans Elev_AscentTable for current room $A0 matching Link's Tile8 center
; (tx, ty within +/- 2 Tile8 of src_tx, src_ty); initiates inverse vertical ascent!
; ------------------------------------------------------------------------------
SkyElev_TryAscentShaft_Near:
{
  LDA.l $7EF34D : CMP.b #$02 : BCC .ret_early
  LDA.b $10 : CMP.b #$07 : BNE .ret_early
  LDA.b $11 : BNE .ret_early
  LDA.l Elev_Flags : BIT.b #!ElevFlag_AscentPending : BEQ .begin_scan
.ret_early
  RTS

.begin_scan
  REP #$30
  LDA.b $22 : CLC : ADC.w #$0008 : AND.w #$01FF : LSR #3 : STA.b $00 ; tx
  LDA.b $20 : CLC : ADC.w #$0010 : AND.w #$01FF : LSR #3 : STA.b $02 ; ty
  LDX.w #$0000
.scan
  LDA.l Elev_AscentTable,X : CMP.w #$FFFF : BNE + : BRL .done_m16 : +
  CMP.b $A0 : BEQ + : BRL .next : +
  ; Match (src_tx, src_ty) within +/- 2 Tile8
  LDA.l Elev_AscentTable+2,X : AND.w #$00FF
  SEC : SBC.b $00 : BPL + : EOR.w #$FFFF : INC A : +
  CMP.w #$0003 : BCC + : BRL .next : +
  LDA.l Elev_AscentTable+3,X : AND.w #$00FF
  SEC : SBC.b $02 : BPL + : EOR.w #$FFFF : INC A : +
  CMP.w #$0003 : BCC + : BRL .next : +
  ; 4F $013F NE 1-way rescue vent (tx >= 40) unlocks only after rescuing 4F NPC;
  ; SW backtrack vent (tx < 40) is always active to return to 3F $013B.
  LDA.b $A0 : CMP.w #$013F : BNE .matched
    LDA.l Elev_AscentTable+2,X : AND.w #$00FF : CMP.w #40 : BCC .matched
    if defined("SKY_QUEST_SRAM_DEFINED")
      SEP #$20
      LDA.l SkyQuestFlags : BIT.b #!SkyQuest_Rescued4F
      REP #$20
      BNE .matched
      BRL .next
    endif
.matched
    ; Match found — load destination & trigger Module07_07 ascent
    LDA.l Elev_AscentTable+4,X : STA.l Elev_ShaftDstRoom
    SEP #$20
    LDA.l Elev_AscentTable+6,X : STA.l Elev_ShaftDstX
    LDA.l Elev_AscentTable+7,X : PHA
    AND.b #$3F : STA.l Elev_ShaftDstY
    PLA : ASL A : LDA.b #$00 : ROL A : STA.l Elev_ShaftDstEE

    ; Save current room flags (OOSR v2 safe)
    REP #$30
    LDA.b $A0 : ASL A : TAX
    LDA.l $7E0402 : LSR #4 : PHA
    LDA.l $7E0400 : AND.w #$F000 : ORA.l $7E0408
    ORA 1,S
    JSL OOSR2_WriteRoomFlags
    PLA

    ; Set destination room and position in source-room base so Module07_07
    ; Underworld_AdjustCameraArbitrary ($02A2F0) shifts Link, camera & bounds
    ; cleanly to the destination room & quadrant during fade-in!
    LDA.b $A0 : STA.b $A2
    LDA.l Elev_ShaftDstRoom : STA.b $A0
    LDA.b $22 : AND.w #$FE00 : STA.b $04
    LDA.l Elev_ShaftDstX : AND.w #$003F : ASL #3 : ORA.b $04 : STA.b $22
    ; Align $20 bit 13 ($2000) with Elev_ShaftDstRoom ($0100..$01FF => $2xxx)
    ; so ExpandedRooms_LoadSpriteYBase ($09:C29F) spawns destination sprites
    ; in the same $2xxx Y-plane that SkyElev_LandingFromShaft places Link/camera.
    LDA.b $20 : AND.w #$DE00 : STA.b $06
    LDA.l Elev_ShaftDstRoom : BIT.w #$0100 : BEQ +
      LDA.b $06 : ORA.w #$2000 : STA.b $06
    +
    LDA.l Elev_ShaftDstY : AND.w #$003F : ASL #3 : ORA.b $06 : STA.b $20
    SEP #$30
    JSR SkyElev_SnapCamWithBase_Near
    LDA.l Elev_Flags : ORA.b #!ElevFlag_AscentPending : STA.l Elev_Flags
    LDA.b #$21 : STA.l $7E012E   ; rising wind SFX
    LDA.b #$07 : STA.b $11       ; Module07_07_FallingTransition
    STZ.b $B0 : STZ.b $5B
    JSL RocsCape_Clear|$800000
    RTS
.next
  TXA : CLC : ADC.w #$0008 : TAX
  BRL .scan
.done_m16
  SEP #$30
  RTS
}

; ------------------------------------------------------------------------------
; SkyElev_TileUpdraftShaft ($E1) — called from Bank $07 bridge (M=16, X=16).
; ------------------------------------------------------------------------------
SkyElev_TileUpdraftShaft:
{
  PHP : REP #$30 : PHA : PHX : PHY
  SEP #$30
  JSR SkyElev_TryAscentShaft_Near
  REP #$30 : PLY : PLX : PLA : PLP
  RTL
}

; ------------------------------------------------------------------------------
; SkyElev_TileCloudLedge ($E2) — pass-through upper cloud floor (walkable on $EE=0).
; ------------------------------------------------------------------------------
SkyElev_TileCloudLedge:
  RTL

; ------------------------------------------------------------------------------
; SkyElev_TileForcedDropPit ($E3) — pit + bypass RoomsWithPitDamage_Ext at $07:94A5.
; ------------------------------------------------------------------------------
SkyElev_TileForcedDropPit:
{
  PHP : SEP #$20
  LDA.l $7E02F5 : BNE .skip
    LDA.l Elev_Flags : ORA.b #!ElevFlag_ForcedDropE3 : STA.l Elev_Flags
    REP #$20
    LDA.b $0A : TSB.b $59
.skip
  PLP
  RTL
}

; ------------------------------------------------------------------------------
; SkyElev_FrameTick (JSL from RocsCape_FrameTick in Bank $65)
; Entry/Exit: preserves A, X, Y, P, DBR.
; Runs every gameplay frame:
;   1. Ticks Elev_LayerGrace & Elev_UpdraftZ.
;   2. While airborne indoors, probes tile under Link for $E0/$E1 (since vanilla
;      LinkState_Recoil skips TileDetect_MainHandler while $24 > 0!).
;   3. Handles intra-room $EE promotion (1 -> 0) when updraft-boosted & $24 >= $1A
;      and Map A 4-corner footprint is clear of solid walls.
; ------------------------------------------------------------------------------
SkyElev_FrameTick:
{
  PHP : REP #$30 : PHA : PHX : PHY
  SEP #$30
  LDA.b $10 : CMP.b #$07 : BNE .exit_near
  LDA.b $11 : BNE .exit_near
  LDA.b $1B : BEQ .exit_near
  JSR SkyElev_TickD8A0Bridge_Near

  ; Lazy one-shot Map A -> Map B $E0 mirror for DualTierSky rooms.
  ; Runs on the first gameplay frame (STRICTLY AFTER CustomRoomCollision $01:B95B
  ; has finished populating $7F2000 with custom $E0 tiles).
  LDA.l Elev_Flags
  BIT.b #!ElevFlag_DualTierSky : BEQ .mirror_done
  BIT.b #!ElevFlag_ColBMirrored : BNE .mirror_done
    ORA.b #!ElevFlag_ColBMirrored : STA.l Elev_Flags
    REP #$10
    LDX.w #$0FFF
  .mirror_e0
    LDA.l $7F2000,X : CMP.b #$E0 : BNE .mirror_next
    LDA.l $7F3000,X : CMP.b #$20 : BEQ .mirror_next
    JSR SkyElev_IsSolidTile_Near : BCS .mirror_next
      LDA.b #$E0 : STA.l $7F3000,X
  .mirror_next
    DEX : BPL .mirror_e0
    SEP #$10
.mirror_done

  LDA.l Elev_LayerGrace : BEQ + : DEC A : STA.l Elev_LayerGrace : +

  ; Clear airborne-only elevation latches once grounded
  LDA.b $5D : CMP.b #$02 : BEQ .airborne
    LDA.l Elev_Flags : AND.b #($FF-!ElevFlag_UpdraftBoost) : STA.l Elev_Flags
    LDA.b #$00 : STA.l Elev_UpdraftZ
.exit_near
    BRL .exit

.airborne
  LDA.l Elev_UpdraftZ : BEQ + : DEC A : STA.l Elev_UpdraftZ : +

  ; Probe current layer collision cell under Link while gliding/jumping
  JSR SkyElev_ProbeCenter_Near   ; M=8, X=16, X = cell offset ($0000..$0FFF)
  LDA.b $EE : BEQ .read_map_a
    LDA.l $7F3000,X : BRA .have_tile
.read_map_a
  LDA.l $7F2000,X
.have_tile
  SEP #$10
  CMP.b #$E0 : BNE .not_e0
    JSR SkyElev_TriggerUpdraft_Near
    BRA .chk_promote
.not_e0
  CMP.b #$E1 : BNE .chk_promote
    JSR SkyElev_TryAscentShaft_Near
    BRL .exit

.chk_promote
  ; Intra-room $EE promotion (1 -> 0) in dual-tier rooms when updraft-boosted
  ; and height $24 >= $1A (26 px, strictly > Roc's Feather $15 max apex).
  LDA.b $EE : CMP.b #$01 : BNE .exit
  LDA.l Elev_LayerGrace : BNE .exit
  LDA.l Elev_Flags : BIT.b #!ElevFlag_UpdraftBoost : BEQ .exit
  ; Require dual-tier room ($0414 == 3 or ElevFlag_DualTierSky)
  BIT.b #!ElevFlag_DualTierSky : BNE .tier_ok
  LDA.l $7E0414 : CMP.b #$03 : BNE .exit
.tier_ok
  LDA.b $24 : BMI .exit
  CMP.b #!SKY_ELEV_Z_PROMOTE : BCC .exit

  ; 4-corner Map A ($7F2000) clearance check so Link never clips into upper walls
  JSR SkyElev_CheckMapAClear_Near : BCC .exit
    STZ.b $EE
    LDA.b #!SKY_ELEV_GRACE_FRAMES : STA.l Elev_LayerGrace
    LDA.b #$21 : STA.l $7E012E   ; promotion chime/whoosh

.exit
  REP #$30 : PLY : PLX : PLA : PLP
  RTL
}

; Near helper (M=8, X=8): probes 4 hitbox corners on Map A ($7F2000).
; Returns C=1 iff all 4 corners are non-solid (safe to promote $EE=1 -> 0).
SkyElev_CheckMapAClear_Near:
{
  LDY.b #$00
.corner
  REP #$30
  TYX
  LDA.l SkyElev_CornerDX,X : AND.w #$00FF
  CLC : ADC.b $22 : AND.w #$01FF : LSR #3 : PHA
  LDA.l SkyElev_CornerDY,X : AND.w #$00FF
  CLC : ADC.b $20 : AND.w #$01F8 : ASL #3
  CLC : ADC 1,S : TAX
  PLA
  SEP #$20
  LDA.l $7F2000,X
  SEP #$10
  JSR SkyElev_IsSolidTile_Near : BCS .blocked
  INY : CPY.b #$04 : BCC .corner
  SEC : RTS
.blocked
  CLC : RTS
}

SkyElev_CornerDX: db 2, 13, 2, 13
SkyElev_CornerDY: db 8,  8, 19, 19

; ------------------------------------------------------------------------------
; SkyElev_TryUpperDrop_Near (M=8, X=8)
; Called when Link on $EE=0 hits a Map A pit ($20). In dual-tier rooms, probes
; Map B ($7F3000) below: if walkable/safe, cancels pit death and drops cleanly
; to $EE=1 with Roc's Cape armed! Returns C=1 if dropped safely, C=0 if true pit.
; ------------------------------------------------------------------------------
SkyElev_TryUpperDrop_Near:
{
  LDA.b $1B : BEQ .no
  LDA.b $EE : BNE .no
  LDA.l Elev_LayerGrace : BNE .no
  LDA.l Elev_Flags : BIT.b #!ElevFlag_ForcedDropE3 : BNE .no
  ; Soft drops only in SkyRoom_DualTierList rooms. The old $0414 == 3 fallback
  ; matched non-sky BG1-collision rooms whose Map B is the $1C overlay mask, and
  ; turned Kydreeok $0002's post-Healing plate (holewarp $00 -> Ganondorf) into a
  ; hop. No $0414 == 3 room has a pit over walkable Map B (finale fix,
  ; decisions.org 2026-12-09 item 10, fix A).
  BIT.b #!ElevFlag_DualTierSky : BEQ .no
  JSR SkyElev_ProbeCenter_Near   ; M=8, X=16, X = cell offset
  LDA.l $7F3000,X
  SEP #$10
  CMP.b #$20 : BEQ .no           ; open sky void below -> real pit
  CMP.b #$E3 : BEQ .no           ; forced drop chute below -> real pit
  ; $27 fills $013B's Map B under the open sky north of the upper bridge;
  ; landing in it on $EE=1 embedded Link with no way out (3F softlock D1,
  ; 2026-12-09). Fall as a real pit instead (pit damage + respawn).
  CMP.b #$27 : BEQ .no
  JSR SkyElev_IsSolidTile_Near : BCS .no

  ; Walkable lower deck below -> soft drop to $EE=1!
  LDA.b #$01 : STA.b $EE
  LDA.b #!SKY_ELEV_GRACE_FRAMES : STA.l Elev_LayerGrace
  LDA.b #$02 : STA.b $5D : STA.b $4D
  LDA.b #$14 : STA.b $24
  STZ.b $25
  LDA.b #$FE : STA.b $29
  LDA.b #$0C : STA.b $46
  STZ.b $5A : STZ.b $5B : STZ.b $5C : STZ.b $59
  ; Arm Roc's Cape if Lv2 owned so holding Y/X mid-drop glides out smoothly
  LDA.l $7EF34D : CMP.b #$02 : BCC .no_cape_arm
    LDA.b #$01 : STA.l RocsCape_State
    LDA.b $2F  : STA.l RocsCape_Dir
.no_cape_arm
  LDA.b #$20 : STA.l $7E012E     ; SFX2.$20 ledge hop whoosh
  SEC : RTS
.no
  CLC : RTS
}

; ------------------------------------------------------------------------------
; SkyElev_OnRecoilPitFall (JSL from $07:8867, replaces LDA #$01:STA $5D:LDA #$04:STA $5E)
; Entry/Exit: M=8, X=8, D=$0000.
; ------------------------------------------------------------------------------
SkyElev_OnRecoilPitFall:
{
  PHX : PHY
  JSR SkyElev_TryUpperDrop_Near : BCS .dropped
    LDA.b #$01 : STA.b $5D
    LDA.b #$04 : STA.b $5E
.dropped
  PLY : PLX
  RTL
}

; ------------------------------------------------------------------------------
; SkyElev_OnWalkPitFall (JML from $07:9427 DetermineConsequencesOfFalling)
; Entry: M=8, X=8. Drops safely to $EE=1 if upper deck over lower floor;
; else replays STZ $50 : STZ $46 and resumes at $07:942B.
; ------------------------------------------------------------------------------
SkyElev_OnWalkPitFall:
{
  PHX : PHY
  JSR SkyElev_TryUpperDrop_Near : BCC .real_pit
    PLY : PLX
    JML $079426                  ; RTS out of DetermineConsequencesOfFalling
.real_pit
  PLY : PLX
  STZ.b $50
  STZ.b $46
  JML $07942B
}

; ------------------------------------------------------------------------------
; SkyElev_PitRule (JML from $07:94A5, chains to D6HubGate_PitRule)
; Entry: M=16, X=16. If ElevFlag_ForcedDropE3 ($08) is set, clears it and jumps
; directly to $07:94B4 (ExpandedRooms_LoadHoleWarp), bypassing pit-damage reset.
; ------------------------------------------------------------------------------
SkyElev_PitRule:
{
  SEP #$20
  LDA.l Elev_Flags : BIT.b #!ElevFlag_ForcedDropE3 : BEQ .normal
    AND.b #($FF-!ElevFlag_ForcedDropE3) : STA.l Elev_Flags
    REP #$20
    JML $0794B4                  ; skip RoomsWithPitDamage_Ext -> holewarp
.normal
  REP #$20
  JML D6HubGate_PitRule
}

; ------------------------------------------------------------------------------
; SkyElev_FloorCounter (JSL from $02:8EC3, replaces CMP #$A7 : BEQ : DEC $A4)
; Entry: M=8, X=8, A = room ($A0). Exit: C=1 for room $A7 (vanilla Hera fairy
; path); else C=0 after setting the destination floor or decrementing on a fall.
; Vanilla $02:8EC9 then sets the floor banner.
; ------------------------------------------------------------------------------
SkyElev_FloorCounter:
{
  CMP.b #$A7 : BEQ .hera
  LDA.l Elev_Flags : BIT.b #!ElevFlag_AscentPending : BEQ .down
    JML SkyElev_ShaftFloor
.down
  DEC.b $A4
  CLC
  RTL
.hera
  SEC
  RTL
}

; ------------------------------------------------------------------------------
; SkyElev_LandingFromShaft (JML from $07:9520 HandleUnderworldLandingFromPit)
; Entry: M=8, X=8. On upward ascent shaft, places Link at Elev_ShaftDst(X,Y,EE)
; and pops him gently upward out of the destination vent; else normal pit land.
; ------------------------------------------------------------------------------
SkyElev_LandingFromShaft:
{
  LDA.l Elev_Flags : BIT.b #!ElevFlag_AscentPending : BNE +
    BRL .vanilla
  +
    AND.b #($FF-!ElevFlag_AscentPending) : STA.l Elev_Flags
    ; Compute exact destination room base from $A0 and snap quadrant/camera!
    REP #$20
    LDA.b $A0 : AND.w #$000F : XBA : ASL A : STA.b $04
    LDA.l Elev_ShaftDstX : AND.w #$003F : ASL #3 : ORA.b $04 : STA.b $22
    LDA.b $A0 : AND.w #$FFF0 : ASL #5 : STA.b $06
    LDA.l Elev_ShaftDstY : AND.w #$003F : ASL #3 : ORA.b $06 : STA.b $20
    SEP #$20
    LDA.l Elev_ShaftDstEE : STA.b $EE
    LDA.l Elev_ShaftDstX : LSR #5 : AND.b #$01 : STA.b $A9
    LDA.l Elev_ShaftDstY : LSR #4 : AND.b #$02 : STA.b $AA
    JSL $02B5DC                    ; Underworld_AdjustForRoomLayout ($A8/$A6/$A7)
    REP #$20
    LDA.b $A0 : AND.w #$000F : XBA : ASL A : STA.b $04
    LDA.b $A0 : AND.w #$FFF0 : ASL #5 : STA.b $06
    SEP #$20
    JSR SkyElev_SnapCamWithBase_Near
    STZ.b $4B                    ; visible
    LDA.b #$02 : STA.b $5D : STA.b $4D
    LDA.b #$20 : STA.b $24 : STZ.b $25
    LDA.b #$04 : STA.b $29
    LDA.b #$10 : STA.b $46
    STZ.b $5A : STZ.b $5B
    LDA.b #!SKY_ELEV_GRACE_FRAMES : STA.l Elev_LayerGrace
    STZ.b $11                    ; finish Module07_07 -> normal player control
    STZ.b $B0
    LDA.b #$21 : STA.l $7E012E   ; arrival gust whoosh
    RTL
.vanilla
  PHB
  LDA.b #$07 : PHA : PLB         ; match vanilla PHK : PLB in Bank $07!
  JSL $0DA18E                    ; LinkOAM_Main
  JML $079527
}

; ------------------------------------------------------------------------------
; RocsCape_ItemReceiptUpgrade (JSL from $09:863E, chains to ItemReceipt_KeepGoldstar)
; Entry: M=8, X=8, A = .sram_value (N flag live), Y = item ID, [$00] = SRAM target.
; When Y == $21 (Roc's Feather / Cape receipt -> $7EF34D):
;   - If in Wind Tribe 2F ($012E) OR Link already owns Roc's Feather ($7EF34D >= 1),
;     writes #$02 (Roc's Cape Lv2!) to [$00] and returns cleanly.
;   - Otherwise chains to ItemReceipt_KeepGoldstar (writes #$01 Roc's Feather Lv1).
; 0 B Bank $2B delta!
; ------------------------------------------------------------------------------
RocsCape_ItemReceiptUpgrade:
{
  BMI .chain                     ; preserve negative-sentinel skip in ItemReceipt_KeepGoldstar
  CPY.b #$21 : BNE .chain
  PHA
  LDA.l $7E00A1 : CMP.b #$01 : BNE .chk_owned
  LDA.l $7E00A0 : CMP.b #$2E : BEQ .grant_cape
.chk_owned
  LDA.l $7EF34D : BNE .grant_cape
  PLA
.chain
  ; KeepGoldstar opens with BMI on .sram_value: re-derive N from A, since the
  ; CPY above left N from Y-$21 (every receipt below $21 skipped its write).
  ORA.b #$00
  JML ItemReceipt_KeepGoldstar

.grant_cape
  PLA
  LDA.b #$02
  STA.b [$00]
  RTL
}

; ------------------------------------------------------------------------------
; RocsCape_ItemReceiptGfx (JSL from $09:87A0, replaces JSL WriteTo4BPPBuffer_item_gfx)
; Entry: M=8, X=8, A = $72 (item GFX ID), $02D8 = item receipt ID.
; When $02D8 == #$21 AND $7EF34D >= #$02 (upgraded to Roc's Cape Lv2), copies our
; 128-byte 4BPP SP-2 White/Cobalt/Gold Roc's Cape icon into $7EBD40..$7EBDBF
; (rendered with SP-2 palette via BombchuReceipt_Prop == $02); else chains $00:D4ED.
; ------------------------------------------------------------------------------
RocsCape_ItemReceiptGfx:
{
  PHP
  SEP #$20
  PHA
  LDA.l $7E02D8 : CMP.b #$21 : BNE .vanilla
  LDA.l $7EF34D : CMP.b #$02 : BCC .vanilla
    PLA
    REP #$30 : PHA : PHX : PHY
    LDX.w #$007E
  .copy
    LDA.l RocsCape_Receipt4bpp,X : STA.l $7EBD40,X
    DEX : DEX : BPL .copy
    PLY : PLX : PLA : PLP
    RTL
.vanilla
  PLA : PLP
  JML $00D4ED
}

; 16x16 (4 x 8x8 TL/TR/BL/BR = 128 B) 4BPP Minish Cap White/Cobalt/Gold Roc's Cape receipt sprite
; Generated deterministically by Scripts/Generate/build_rocs_cape_art.py (SP-2 high-half).
RocsCape_Receipt4bpp:
  incbin "Data/graphics/item_receipts/rocs_cape.4bpp"
assert pc()-RocsCape_Receipt4bpp == $0080, "RocsCape_Receipt4bpp must be 128 B (16x16 4BPP)"

; ------------------------------------------------------------------------------
; SkyElev_InitRoom0096_Near (DBR=$7E, M=16, X=16 on entry and exit)
; Initializes Wall-Free Endless Sky Boss Arena ($0096) for Option A1:
;   - BG1 ($7E:4000): $1D00 open sky + full 64x64 SkyRoom_Clouds
;   - BG2 ($7E:2000): $01E9 transparent blank + 20x12 Solar Mother Manta at cols 22..41, rows 26..37
;   - Map A ($7F:2000): 0x00 across room (Manta_UpdateRidePhysics owns aerial footing)
; ------------------------------------------------------------------------------
SkyElev_InitRoom0096_Near:
{
  LDA.b $00 : PHA : LDA.b $02 : PHA : LDA.b $04 : PHA : LDA.b $06 : PHA : LDA.b $08 : PHA

  LDX.w #$1FFE
  LDA.w #$1D00
  .fill_bg1
    STA.w $4000, X
    DEX #2
    BPL .fill_bg1
  JSR SkyElev_StampClouds

  LDX.w #$1FFE
  LDA.w #$01E9
  .fill_bg2
    STA.w $2000, X
    DEX #2
    BPL .fill_bg2

  LDX.w #$0FFE
  LDA.w #$0000
  .clr_map_a
    STA.l $7F2000, X
    DEX #2
    BPL .clr_map_a

  ; Stamp 20x12 BG2 Solar Mother Manta: 10x12 left half (d8_solar_mother_bg2.4bpp, 120 tiles)
  ; + H-flipped right half, centered on tilemap pixel (256,256) like the old 14x8 body, so
  ; Manta_Bg2Hofs/Vofs = $0100 - (Manta pos - origin) still centers it on Manta_X/Y+0.
  ; Tiles 0..111 -> CHR $140-$1AF; 112..119 skip the $1B0-$1CF animated range -> $1D0-$1D7
  ; (matches the split upload in D8Boss_LoadGfx). Priority 0 behind Link OAM, BG pal 5.
  LDA.w #$0140 : STA.b $00              ; row base tile index
  LDA.w #$0D2C : STA.b $02              ; row 26, col 22 offset in $7E2000
  LDA.w #$0000 : STA.b $04              ; row 0..11
  .manta_row
    LDY.w #$0000                        ; col 0..9
    .manta_col
      TYA : ASL A : CLC : ADC.b $02 : STA.b $06               ; left:  col 22+Y
      LDA.b $02 : CLC : ADC.w #38 : SEC : SBC.b $06 : CLC : ADC.b $02 : STA.b $08 ; right: col 41-Y
      TYA : CLC : ADC.b $00
      CMP.w #$01B0 : BCC + : CLC : ADC.w #$0020 : +
      LDX.b $06 : ORA.w #$1400 : STA.w $2000, X
      AND.w #$03FF
      LDX.b $08 : ORA.w #$5400 : STA.w $2000, X
      INY : CPY.w #$000A : BCC .manta_col
    LDA.b $00 : CLC : ADC.w #$000A : STA.b $00
    LDA.b $02 : CLC : ADC.w #$0080 : STA.b $02
    INC.b $04 : LDA.b $04 : CMP.w #$000C : BCC .manta_row

  SEP #$20
  LDA.b #$01 : STA.l Manta_Bg2ScrollActive
  REP #$20
  LDA.w #$0000 : STA.l Manta_Bg2Hofs : STA.l Manta_SkyScrollX : STA.l Manta_SkyScrollY
  LDA.w #$0180 : STA.l Manta_Bg2Vofs
  ; Commit blank-row BG2 scroll shadows immediately except during Module07_02 ($0207) door fade.
  LDA.b $10 : CMP.w #$0207 : BEQ +
    LDA.w #$0000 : STA.l $7E011E
    LDA.w #$0180 : STA.l $7E0122
  +

  PLA : STA.b $08 : PLA : STA.b $06 : PLA : STA.b $04 : PLA : STA.b $02 : PLA : STA.b $00
  RTS
}

; ------------------------------------------------------------------------------
; SkyElev_TickD8A0Bridge_Near (M=8, X=8 on entry and exit)
; Triggers when Link steps onto $00A0 SW Switch (14,34) while grounded:
; clears Map A collision x=12..17, y=20..33, writes floor1 bridge into $7E2000,
; and pushes 10 live NMI stripes ($7E1002/$14=1) for rows y=22..31.
; ------------------------------------------------------------------------------
SkyElev_TickD8A0Bridge_Near:
{
  LDA.b $A0 : CMP.b #$A0 : BNE .bail
  LDA.b $A1 : BNE .bail
  LDA.l D8A0_BridgeState : BNE .bail
  LDA.b $5B : ORA.b $24 : BNE .bail

  REP #$20
  LDA.b $22 : CLC : ADC.w #$0008 : AND.w #$01FF
  CMP.w #$0068 : BCC .bail_m8
  CMP.w #$0088 : BCS .bail_m8
  LDA.b $20 : CLC : ADC.w #$0010 : AND.w #$01FF
  CMP.w #$0108 : BCC .bail_m8
  CMP.w #$0128 : BCS .bail_m8

  ; Require sufficient headroom inside $7E:1002..$7E:10FE NMI stripe buffer
  LDA.l $7E1000 : CMP.w #$0050 : BCC .proceed
.bail_m8
  SEP #$30
.bail
  RTS
.proceed

  SEP #$20
  LDA.b #$01 : STA.l D8A0_BridgeState
  LDA.b #$2B : STA.l $7E012E          ; Puzzle chime SFX2.$2B

  REP #$30
  PHX : PHY : PHB
  PHK : PLB                           ; DBR = code bank for .col_row_off table
  LDY.w #$0000
  .col_row
    LDX.w .col_row_off, Y
    LDA.w #$0000
    STA.l $7F2000, X
    STA.l $7F2002, X
    STA.l $7F2004, X
    INY #2
    CPY.w #28 : BCC .col_row
  PLB

  LDA.b $00 : PHA : LDA.b $02 : PHA : LDA.b $04 : PHA : LDA.b $06 : PHA
  LDA.b $08 : PHA : LDA.b $0A : PHA : LDA.b $0C : PHA : LDA.b $0E : PHA

  ; Sample clean ivory floor1 2x2 from SW deck (12..13, 40..41) -> $7E3418/1A, $7E3498/9A
  LDA.l $7E3418 : STA.b $00
  LDA.l $7E341A : STA.b $02
  LDA.l $7E3498 : STA.b $04
  LDA.l $7E349A : STA.b $06

  LDA.l $7E1000 : TAX                  ; X = $7E1002 append cursor
  LDA.w #$02CC : STA.b $08             ; BG2 VRAM word addr y=22, col=12
  LDA.w #$0B18 : STA.b $0A             ; $7E2000 offset y=22, col=12
  LDY.w #$0000
  .bridge_row
    TYA : AND.w #$0001 : BNE .odd_row
      LDA.b $00 : STA.b $0C
      LDA.b $02 : STA.b $0E
      BRA .write_row
    .odd_row
      LDA.b $04 : STA.b $0C
      LDA.b $06 : STA.b $0E
    .write_row
    PHX
    LDX.b $0A
    LDA.b $0C : STA.l $7E2000, X : STA.l $7E2004, X : STA.l $7E2008, X
    LDA.b $0E : STA.l $7E2002, X : STA.l $7E2006, X : STA.l $7E200A, X
    PLX

    LDA.b $08 : XBA : STA.l $7E1002, X
    LDA.w #$0B00 : STA.l $7E1004, X
    LDA.b $0C : STA.l $7E1006, X : STA.l $7E100A, X : STA.l $7E100E, X
    LDA.b $0E : STA.l $7E1008, X : STA.l $7E100C, X : STA.l $7E1010, X

    TXA : CLC : ADC.w #$0010 : TAX
    LDA.b $08 : CLC : ADC.w #$0020 : STA.b $08
    LDA.b $0A : CLC : ADC.w #$0080 : STA.b $0A
    INY : CPY.w #10 : BCC .bridge_row

  LDA.w #$FFFF : STA.l $7E1002, X
  TXA : STA.l $7E1000
  SEP #$20
  LDA.b #$01 : STA.b $14
  REP #$20

  PLA : STA.b $0E : PLA : STA.b $0C : PLA : STA.b $0A : PLA : STA.b $08
  PLA : STA.b $06 : PLA : STA.b $04 : PLA : STA.b $02 : PLA : STA.b $00
  PLY : PLX
.done_m8
  SEP #$30
.done
  RTS

.col_row_off
  dw $050C, $054C, $058C, $05CC, $060C, $064C, $068C, $06CC
  dw $070C, $074C, $078C, $07CC, $080C, $084C
}

; Shared D8 Sky-Pipe room gate + vanilla pipe property initializer for sprites $AE/$AF/$B0/$B1.
; Lives in the elevation code bank to avoid Bank $30-$32 duplication and keep $30 under $30F800.
SkyElev_D8Pipe_IsActiveRoomLong:
{
  JSR SkyElev_D8Pipe_IsActiveRoomNear
  RTL
}

SkyElev_D8Pipe_IsActiveRoomNear:
{
  LDA.b $1B : BEQ .no
  LDA.l $7EF3CA : CMP.b #$40 : BEQ .no
  ; Once a sprite slot is initialized by SkyElev_D8Pipe_PrepLong (SprNbrOAM=$80,
  ; SprGfxProps=$C3, SprHitbox=$1B), keep it in vanilla pipe mode ($1E8B11) even
  ; after $A0 flips to a non-pipe destination room (e.g. $A6 -> $96) during sub=2!
  LDA.l $7E0E40, X : CMP.b #$80 : BNE .chk_room
  LDA.l $7E0E60, X : CMP.b #$C3 : BNE .chk_room
  LDA.l $7E0F60, X : CMP.b #$1B : BEQ .yes
.chk_room
  LDA.b $A1 : BNE .no
  LDA.b $A0
  CMP.b #$91 : BEQ .yes
  CMP.b #$94 : BEQ .yes
  CMP.b #$95 : BEQ .yes
  CMP.b #$A0 : BEQ .yes
  CMP.b #$A6 : BEQ .yes
  CMP.b #$A7 : BEQ .yes
  CMP.b #$B0 : BEQ .yes
  .no
  CLC
  RTS
  .yes
  SEC
  RTS
}

SkyElev_D8SeaUrchin_Long:
{
  JSR SkyElev_D8Pipe_IsActiveRoomNear : BCC .ordinary
    JML $1E8B11
  .ordinary
  JML Sprite_SeaUrchin_Long
}

SkyElev_D8SeaUrchin_Prep:
{
  JSR SkyElev_D8Pipe_IsActiveRoomNear : BCC .ordinary
    JML SkyElev_D8Pipe_PrepLong
  .ordinary
  JML Sprite_SeaUrchin_Prep
}

SkyElev_D8RotatingTrack_Long:
{
  JSR SkyElev_D8Pipe_IsActiveRoomNear : BCC .ordinary
    JML $1E8B11
  .ordinary
  JML Sprite_RotatingTrack_Long
}

SkyElev_D8RotatingTrack_Prep:
{
  JSR SkyElev_D8Pipe_IsActiveRoomNear : BCC .ordinary
    JML SkyElev_D8Pipe_PrepLong
  .ordinary
  JML Sprite_RotatingTrack_Prep
}

SkyElev_D8LeverSwitch_Long:
{
  JSR SkyElev_D8Pipe_IsActiveRoomNear : BCC .ordinary
    JML $1E8B11
  .ordinary
  JML Sprite_LeverSwitch_Long
}

SkyElev_D8LeverSwitch_Prep:
{
  JSR SkyElev_D8Pipe_IsActiveRoomNear : BCC .ordinary
    JML SkyElev_D8Pipe_PrepLong
  .ordinary
  JML Sprite_LeverSwitch_Prep
}

SkyElev_D8Pipe_PrepLong:
{
  PHB
  LDA.b #$7E : PHA : PLB
  LDA.b #$80 : STA.w SprNbrOAM, X
               STA.w SprDefl, X
  LDA.b #$C3 : STA.w SprGfxProps, X
  LDA.b #$03 : STA.w $0F50, X
  LDA.b #$1B : STA.w SprHitbox, X
  STZ.w SprHealth, X
  STZ.w SprBump, X
  STZ.w $0B6B, X
  STZ.w $0BE0, X
  PLB
  RTL
}

; ------------------------------------------------------------------------------
; SkyElev_CheckOw84Door (JSL from Overworld/entrances.asm, M=16, X=16, D=$0000)
; Checks OW $84/$85 custom Sky doors (Loomi Temple $039E/$03A0 -> Ent 0x89;
; Wind Tribe Tower $0564/$0566 -> Ent 0x71). Returns C=1 on match, C=0 on miss.
; ------------------------------------------------------------------------------
SkyElev_CheckOw84Door:
{
  CPY.w #$039E : BEQ .loomi_left
  CPY.w #$03A0 : BEQ .loomi_right
  CPY.w #$0564 : BEQ .wt_left
  CPY.w #$0566 : BNE .miss
    TYX : LDA.l $7E2000, X : AND.w #$3FFF : CMP.w #$0CD8 : BNE .miss
    SEC : RTL
.wt_left
  TYX : LDA.l $7E2000, X : AND.w #$3FFF : CMP.w #$0CD6 : BNE .miss
  SEC : RTL
.loomi_right
  TYX : LDA.l $7E2000, X : AND.w #$3FFF : CMP.w #$0D88 : BNE .miss
  DEY : DEY
  SEC : RTL
.loomi_left
  TYX : LDA.l $7E2000, X : AND.w #$3FFF : CMP.w #$0D87 : BEQ .hit
  LDA.b $00 : CMP.w #$00BF : BNE .miss
  LDA.b $02 : CMP.w #$00BE : BNE .miss
.hit
  SEC : RTL
.miss
  CLC : RTL
}

; $E1 launches use the falling transition even for the two return vents.
; Set the HUD floor from the destination. Repeated visits through the 4F
; southwest vent must always return to 3F, and the rescue shortcut to 1F.
SkyElev_ShaftFloor:
{
  REP #$20
  LDA.b $A0
  CMP.w #$00F7 : BEQ .lobby
  CMP.w #$013B : BEQ .gallery
  CMP.w #$013F : BEQ .peak
  SEP #$20
  INC.b $A4                     ; ordinary upward shaft
  CLC : RTL
.lobby
  LDA.w #$0000 : BRA .set       ; HUD encodes 1F as zero
.gallery
  LDA.w #$0002 : BRA .set
.peak
  LDA.w #$0003
.set
  SEP #$20
  STA.b $A4
  CLC : RTL
}

SkyElev_CodeEnd:
print "Bank58 SkyElevation End:         ", pc, " (", dec($58F000-pc()), " B free in slot, used ", dec(SkyElev_CodeEnd-SkyElev_CodeStart), " B)"
assert pc() <= $58F000, "Dungeons/sky_elevation.asm exceeded its Bank $58 slot ($58E000..$58EFFF)"
pullpc

; ==============================================================================
; Sprites/Enemies/hylian_guard.asm — Multi-Tier Minish Cap Hylian Spear Guards
; ==============================================================================
; Replaces vanilla ALTTP Hylian soldiers on Sheet $BC (Slot 1 == $49) with
; authentic Capcom Minish Cap Spear Guards across 3 approved noble tiers while
; preserving 100% of Sheet $80 (Slot 1 == $0D) Stalfos skeletons untouched
; (Dragon Ship, Fortress of Secrets, Wayward Village Ph0 intro patrol, OW Ph2).
;
; Guard Tier Mapping (Slot 1 == $49 / Sheet $BC ONLY):
;   - Tier 1 — Iconic MC Emerald Royal Guard ($42 Green Sword, $4B Green Recruit):
;       Universal LW SP4 body ($29/$69) + Universal LW SP1 steel helm/halberd ($23/$63)
;       -> 0 CGRAM writes!
;   - Tier 2 — Royal Cobalt & Silver Guard ($41 Blue Sword, $44 Blue Barrier):
;       Universal LW SP2 body ($25/$65) + Universal LW SP1 steel helm/halberd ($23/$63)
;       -> 0 CGRAM writes!
;   - Tier 3 — Midnight Indigo Royal Elite ($43 Red Spear, $45 Red Spear Guard, $48 Red Javelin):
;       SP5 Low (C1..C7 synced into PALB_SPR5A+2 / PAL_SPR5A+2 + INC $15, leaving
;       PALB_SPR5B $7EC4B0 Mirror Shield/Sword 100% untouched!) + LW SP1 helm/halberd ($23/$63).
;
; Unarmed Friendly NPC Mode:
;   - Any $BC soldier with (SprSubtype, X & #$08) != 0 draws as an unarmed Royal Guard
;     (Helmet + Body only, 2 OAM tiles) and skips sword parry & contact damage via
;     stalfos_patrol.asm hooks (HylianGuard_IsFriendlyNpc).
;   - Vanilla $4B (Green Recruit, $0DB080+$4B == $02) also renders cleanly as an
;     unarmed 2-OAM-tile Emerald MC Guard inside its native 2-slot OAM budget.
;
; Combat & Animation Enhancements:
;   - Subtle 1px walk step bob + 2-frame directional stride (E/W/S/N, H-flip R).
;   - Alert / Notice (SprAction == 3): raises upright halberd 2px.
;   - Pursuit / Charge (SprAction == 4): directional halberd lunge thrust ($49/$58/$59)
;     HylianGuard_ParryWeapon parries/hurts with two points on the drawn halberd
;     (spearhead tip, then middle), like the Darknut.
;   - Preserves vanilla OAM priority ($05 & $30), damage hit-flash (SprFlash), and
;     Guard_DrawShadow ($05C68C / $06DC54).
;
; Memory & Hardware Placement:
;   - Self-wrapped in pushpc/pullpc at Bank $5E ($5EE000-$5EEFFF, 4,096 B slice
;     strictly after TapRoll < $5EE000 and before HorseBank5EHelpers at $5EF000).
;   - LoROM Bank $5E NEVER mirrors low WRAM or MMIO -> NEVER executes PHK : PLB!
;     Preserves caller DBR ($05 from guard hooks, $00 from NMI) and reads all
;     Bank $5E ROM tables via 24-bit LDA.l Table, X.
;   - VRAM: 2,048 B (16 x 16x16 blocks) streamed into OBJ Page 1 Slot 1 ($5400-$57FF,
;     CHR $40-$7F) in 8 VBlank frames (<= 256 B/frame) via HylianGuard_NmiUpload.
;   - Transient WRAM: 8 bytes at $7F57D8..$7F57DF (between WaywardQuest_VisitArea $7F57B0
;     and WorkspaceNpc_Obj5PalTag $7F57E0).
; ==============================================================================

!HYLIAN_GUARD_NMI_UPLOAD = 1
if not(defined("OOS_UNITTEST_HYLIAN_GUARD"))
  !OOS_UNITTEST_HYLIAN_GUARD = 0
endif

if not(defined("HYLIAN_GUARD_WRAM_DEFINED"))
  HylianGuard_VramState  = $7F57D8 ; 0=idle, $80..$87=8-stage NMI DMA, $01=live
  HylianGuard_LastArea   = $7F57D9 ; last synced $8A (OW) or $A0 (UW)
  HylianGuard_LastInd    = $7F57DA ; last synced $00 (OW) or ($80|($A1&1)) (UW)
  HylianGuard_PalSynced  = $7F57DB ; $FF=unsynced, else synced area/room key
  HylianGuard_PalInd     = $7F57DC ; synced indoor/outdoor key for Indigo SP5
  HylianGuard_PalHour    = $7F57DD ; synced TimeState.Hours for Indigo SP5
  HylianGuard_CacheFrame = $7F57DE ; cached ($1A ^ $0AA3) key for IsHylianSheet
  HylianGuard_CacheVal   = $7F57DF ; 0=invalid, $80=cached C=0, $81=cached C=1
  HylianGuard_PalC7      = $7F57E4 ; word ($7F57E4-$7F57E5): expected tinted C7 at PALB_SPR5A+14/PAL_SPR5A+14
endif

pushpc

; ------------------------------------------------------------------------------
; Bank $05 Vanilla Draw Hooks for $44 (Blue Barrier), $48 (Red Javelin),
; and $4B (Green Recruit). ($41/$42/$43/$45 route through stalfos_patrol.asm.)
; ------------------------------------------------------------------------------
; $44 Draw ($05CCD8: LDY #$0C : JSR $B160 -> ends at $05CCE5 JMP $C68C)
assert read4($05CCD8) == $60200CA0 && read1($05CCDC) == $B1, "Vanilla $44 guard draw moved"
org $05CCD8 ; @hook module=Sprites name=HylianGuard_Draw44Hook kind=jsl target=HylianGuard_Draw44 expected_m=8 expected_x=8 expected_exit_m=8 expected_exit_x=8 protected_size=5
  JSL HylianGuard_Draw44
  NOP
assert pc() == $05CCDD

; $48 Draw ($05D195: LDY #$0C : JSR $B160 -> ends at $05D1A9 JMP $C68C)
assert read4($05D195) == $60200CA0 && read1($05D199) == $B1, "Vanilla $48 guard draw moved"
org $05D195 ; @hook module=Sprites name=HylianGuard_Draw48Hook kind=jsl target=HylianGuard_Draw48 expected_m=8 expected_x=8 expected_exit_m=8 expected_exit_x=8 protected_size=5
  JSL HylianGuard_Draw48
  NOP
assert pc() == $05D19A

; $4B Draw ($05BD81: LDA $0DC0, X : STA $06 -> ends at $05BE05 JSL $06DC54 : RTS)
assert read4($05BD81) == $850DC0BD && read1($05BD85) == $06, "Vanilla $4B guard draw moved"
org $05BD81 ; @hook module=Sprites name=HylianGuard_Draw4BHook kind=jsl target=HylianGuard_Draw4B expected_m=8 expected_x=8 expected_exit_m=8 expected_exit_x=8 protected_size=5
  JSL HylianGuard_Draw4B
  NOP
assert pc() == $05BD86

; $45 / $44 parry sites: JSL Guard_ParrySwordAttacks -> two-point halberd parry.
; ($41/$42/$43 reach HylianGuard_ParryWeapon through stalfos_patrol.asm.)
assert read4($05CBE9) == $06EB5E22, "Vanilla $45 guard parry moved"
org $05CBE9 ; @hook module=Sprites name=HylianGuard_Parry45Hook kind=jsl target=HylianGuard_ParryWeapon expected_m=8 expected_x=8 expected_exit_m=8 expected_exit_x=8 protected_size=4
  JSL HylianGuard_ParryWeapon
assert read4($05CC6E) == $06EB5E22, "Vanilla $44 guard parry moved"
org $05CC6E ; @hook module=Sprites name=HylianGuard_Parry44Hook kind=jsl target=HylianGuard_ParryWeapon expected_m=8 expected_x=8 expected_exit_m=8 expected_exit_x=8 protected_size=4
  JSL HylianGuard_ParryWeapon

; $45 / $44 body contact sites: skip Sprite_CheckDamageToLink_long when unarmed
; friendly NPC (SprSubtype & $08 on Sheet $BC), matching stalfos_patrol.asm ($41-$43).
assert read4($05CBF6) == $06F12122, "Vanilla $45 guard contact moved"
org $05CBF6 ; @hook module=Sprites name=HylianGuard_Contact45Hook kind=jsl target=HylianGuard_CheckContact expected_m=8 expected_x=8 expected_exit_m=8 expected_exit_x=8 protected_size=4
  JSL HylianGuard_CheckContact
assert read4($05CC7B) == $06F12122, "Vanilla $44 guard contact moved"
org $05CC7B ; @hook module=Sprites name=HylianGuard_Contact44Hook kind=jsl target=HylianGuard_CheckContact expected_m=8 expected_x=8 expected_exit_m=8 expected_exit_x=8 protected_size=4
  JSL HylianGuard_CheckContact

; $06E812 (Sprite_CheckTileProperty): PHX : TYX : LDA.l $1DF6CF, X : PLX (7B)
assert read4($06E812) == $CFBFBBDA && read3($06E816) == $FA1DF6, "Vanilla Sprite_CheckTileProperty table lookup moved"
org $06E812 ; @hook module=Sprites name=HylianGuard_WaterCollisionHook kind=jsl target=HylianGuard_CheckTileSolid expected_m=8 expected_x=8 expected_exit_m=8 expected_exit_x=8 protected_size=7
  JSL HylianGuard_CheckTileSolid
  NOP #3
assert pc() == $06E819

; ------------------------------------------------------------------------------
; Bank $5E Resident Slice ($5EE000..$5EEFFF, 4,096 B budget)
; ------------------------------------------------------------------------------
org $5EE000 ; @manifest-org-bank=$5E
; TapRoll ($5E9000) assembles after this file (Items/ after Sprites/), so its own
; end assert in Items/tap_roll.asm (pc() <= $5EE000) is the guard for this boundary.
assert pc() == $5EE000, "HylianGuard Bank $5E slice misaligned (TapRoll enforces <= $5EE000 at TapRoll_Bank5EEnd)"

HylianGuard_CodeStart:

; ------------------------------------------------------------------------------
; Check whether current room/area loads Sheet $BC (Slot 1 raw ID == $49) in
; SpriteBlockset ($00DB57 + $0AA3 * 4 + 1). Uses 16-bit X so SPRSET1 >= $40
; (indoor rooms) never wraps!
; Out: Carry set = Sheet $BC (Hylian), Carry clear = $80 Stalfos / other.
; Preserves X, Y, DBR; entry/exit M=8, X=8.
; ------------------------------------------------------------------------------
HylianGuard_IsHylianSheet:
{
  LDA.l HylianGuard_CacheVal : BPL .eval
  LDA.b $1A : EOR.w $0AA3
  CMP.l HylianGuard_CacheFrame : BNE .eval
    LDA.l HylianGuard_CacheVal : LSR A ; bit 0 -> Carry
    RTS
.eval
  LDA.b $1A : EOR.w $0AA3 : STA.l HylianGuard_CacheFrame
  LDA.w $0AA3 : CMP.b #$90 : BCS .no
  PHX
  REP #$30
  AND.w #$00FF
  ASL #2
  TAX
  SEP #$20
  LDA.l $00DB57+1, X
  SEP #$10
  PLX
  CMP.b #$49 : BNE .no
if defined("WAYWARD_WRAM_DEFINED")
  ; Yield Slot 1 ($5400-$57FF) cleanly whenever a live Wayward Traveler ($30,
  ; or Ranch Girl $3D on OW $00) is active outdoors (live scan, never stale area cache).
  LDA.b $1B : BNE .no_wayward_clash
  PHY
  LDY.b #$0F
.wayward_scan
  LDA.w SprState, Y : BEQ .scan_next
  LDA.w SprType, Y
  CMP.b #Sprite_WaywardVillager : BEQ .wayward_live
  CMP.b #$3D : BNE .scan_next
    LDA.b $8A : BEQ .wayward_live
.scan_next
  DEY : BPL .wayward_scan
  PLY
.no_wayward_clash
endif
  LDA.b #$81 : STA.l HylianGuard_CacheVal
  SEC
  RTS
.wayward_live
  PLY
.no
  LDA.b #$80 : STA.l HylianGuard_CacheVal
  CLC
  RTS
}

; ------------------------------------------------------------------------------
; Check if sprite X is an unarmed friendly Hylian NPC guard:
;   (SprSubtype, X & #$08) != 0 FIRST (skips full scan on hostile soldiers!)
;   AND Sheet $BC (Slot 1 == $49).
; Called via JSL from stalfos_patrol.asm (GuardParry / GuardContact).
; Out: Carry set = friendly NPC (skip sword parry & contact damage); Carry clear = hostile.
; Preserves X, Y, DBR; entry/exit M=8, X=8.
; ------------------------------------------------------------------------------
HylianGuard_IsFriendlyNpc:
{
  LDA.w SprSubtype, X : AND.b #$08 : BEQ .hostile
  JSR HylianGuard_IsHylianSheet : BCC .hostile
  SEC
  RTL
.hostile
  CLC
  RTL
}

; ------------------------------------------------------------------------------
; Two-point halberd parry (Darknut pattern). Replaces JSL Guard_ParrySwordAttacks
; for $41-$45. Not Sheet $BC: vanilla parry with the vanilla draw's sword point.
; Unarmed friendly (SprSubtype & $08): no parry, no weapon damage.
; Armed: spearhead tip, then halberd middle. The second call exits by itself once
; the first clinked or hurt Link ($46/$4D). Points sit on the drawn halberd
; (EmitHalberd art); the vanilla call returns $00-$0B clobbered, so this may too.
; Entry/exit M=8, X=8, X = slot; preserves X and DBR.
; ------------------------------------------------------------------------------
HylianGuard_ParryWeapon:
{
  JSR HylianGuard_IsHylianSheet : BCS .hylian
  JML $06EB5E ; Guard_ParrySwordAttacks
.hylian
  LDA.w SprSubtype, X : AND.b #$08 : BEQ .armed
  RTL
.armed
  ; index = pose*8 + dir*2 (pose 0 patrol, 1 alert, 2 lunge; same rules as the draw)
  LDA.w SprMiscC, X : AND.b #$03 : ASL A : STA.b $00
  LDA.w SprType, X : CMP.b #$44 : BEQ .got_pose
  LDA.w SprAction, X
  CMP.b #$03 : BEQ .alert
  CMP.b #$04 : BNE .got_pose
    LDA.b #$10 : BRA .add_pose
.alert
  LDA.b #$08
.add_pose
  ORA.b $00 : STA.b $00
.got_pose
  LDA.b $00 : PHA
  JSR .set_point
  JSL $06EB5E
  PLA : INC A
  JSR .set_point
  JML $06EB5E

.set_point ; A = table index; preserves X (sprite slot)
  PHX : TAX
  LDA.l .box_x, X : STA.w $0FAB
  LDA.l .box_y, X : STA.w $0FAA
  PLX
  RTS

; [pose][dir E,W,S,N][tip, middle]: 3x3 box top-left, signed px from SprX/SprY.
.box_x
  db  13, 18,   0, -5,  -1, -2,  12, 13 ; patrol: spearhead, axe blade
  db  13, 18,   0, -5,  -1, -2,  12, 13 ; alert (raised 2px)
  db  24, 17, -11, -4,  -1, -1,  12, 12 ; lunge: spear point, shaft
.box_y
  db  -5,  1,  -5,  2,  -6,  0,  -6,  0
  db  -7, -1,  -7,  0,  -8, -2,  -8, -2
  db   7,  7,   7,  7,  21, 14, -14, -6
}

; ------------------------------------------------------------------------------
; Compute area/room key for VRAM & SP5 palette tracking.
; Out: A = $8A (OW) or $A0 (UW); Y = $00 (OW) or ($80 | ($A1 & 1)) (UW).
; Preserves X, DBR.
; ------------------------------------------------------------------------------
HylianGuard_GetAreaKey:
{
  LDA.b $1B : BNE .indoors
    LDA.b $8A
    LDY.b #$00
    RTS
.indoors
  LDA.b $A1 : AND.b #$01 : ORA.b #$80 : TAY
  LDA.b $A0
  RTS
}

; ------------------------------------------------------------------------------
; Ensure 8-stage HylianGuard 4BPP VRAM upload is armed for current room/area.
; Preserves X, DBR.
; ------------------------------------------------------------------------------
HylianGuard_EnsureVram:
{
  LDA.l HylianGuard_VramState : BEQ .need
if defined("NMI_ARBITER_DEFINED")
  LDA.l Slot1_ActiveOwner : CMP.b #!Slot1Owner_HylianGuard : BNE .need
endif
  JSR HylianGuard_GetAreaKey
  CMP.l HylianGuard_LastArea : BNE .need
  TYA : CMP.l HylianGuard_LastInd : BNE .need
  RTS

.need
  JSR HylianGuard_GetAreaKey
  STA.l HylianGuard_LastArea
  TYA : STA.l HylianGuard_LastInd
if defined("NMI_ARBITER_DEFINED")
  PHP : REP #$30 : PHX : PHY
  LDA.l HylianGuard_LastInd : XBA : AND.w #$FF00
  PHA
  LDA.l HylianGuard_LastArea : AND.w #$00FF
  ORA 1, S : TAX
  PLA
  LDY.w #$0000
  SEP #$20
  LDA.b #!Slot1Owner_HylianGuard
  JSL Slot1_Acquire
  REP #$30 : PLY : PLX : PLP
else
  LDA.b #$80 : STA.l HylianGuard_VramState
endif
  ; Force Indigo SP5 palette re-sync on new area/room ($FF is impossible for PalInd)
  LDA.b #$FF : STA.l HylianGuard_PalSynced : STA.l HylianGuard_PalInd : STA.l HylianGuard_PalHour
  RTS
}

; ------------------------------------------------------------------------------
; Sync Tier 3 Midnight Indigo SP5 Low (C1..C7 -> PALB_SPR5A+2 / PAL_SPR5A+2 + INC $15)
; routed through LoadDayNightPaletteEffect (respecting outdoors hour tint), once
; per room/area/hour. Leaves PALB_SPR5B ($7EC4B0, Mirror Shield/Sword) 100% untouched!
; Preserves X, Y, DBR.
; ------------------------------------------------------------------------------
HylianGuard_SyncIndigoPalette:
{
  PHY
  ; Never write CGRAM or latch PalSynced while a scroll/transition or palette filter
  ; is active ($11 != 0 or $7EC005/$7EC007 != 0), otherwise ZSCustomOverworld transition
  ; blending overflows Indigo into Aux1. Once settled, self-heal both buffers via PalC7.
  LDA.b $11 : BNE .early_exit
  LDA.l $7EC005 : ORA.l $7EC007 : BEQ .settled
.early_exit
  PLY
  RTS
.settled
  JSR HylianGuard_GetAreaKey
  CMP.l HylianGuard_PalSynced : BNE .do_sync
  TYA : CMP.l HylianGuard_PalInd : BNE .do_sync
  LDA.b $1B : BNE .check_sentinel
  LDA.l TimeState.Hours : CMP.l HylianGuard_PalHour : BNE .do_sync

.check_sentinel
  REP #$20
  LDA.l PALB_SPR5A+14 : CMP.l HylianGuard_PalC7 : BNE .resync_sep
  LDA.l PAL_SPR5A+14  : CMP.l HylianGuard_PalC7 : BNE .resync_sep
  SEP #$20
  BRA .already_synced
.resync_sep
  SEP #$20

.do_sync
  JSR HylianGuard_GetAreaKey
  STA.l HylianGuard_PalSynced
  TYA : STA.l HylianGuard_PalInd
  LDA.l TimeState.Hours : STA.l HylianGuard_PalHour

  PHX
  REP #$30
  LDY.w #$0000
.pal_loop
  TYX
  LDA.l HylianGuard_IndigoPal, X : PHA
  TYA : CLC : ADC.w #$01A2 : TAX
  PLA
  JSL LoadDayNightPaletteEffect
  TYX
  STA.l PAL_SPR5A+2, X
  INY #2
  CPY.w #14 : BNE .pal_loop
  STA.l HylianGuard_PalC7
  SEP #$30
  PLX
  INC.b $15 ; NMICGRAM: request CGRAM DMA on next VBlank

.already_synced
  PLY
  RTS
}

; Approved V3 Option 5 Midnight Indigo SP5 Low (7 BGR555 words, C1..C7):
;   C1=#FFFFFF white glint, C2=#DEBD62 gold buckle, C3=#9C6B39 leather/boots,
;   C4=#F6A46A Hylian peach face, C5=#292929 outline/soles,
;   C6=#736BD6 royal indigo hi, C7=#393984 midnight indigo tunic.
HylianGuard_IndigoPal:
  dw $7FFF, $32FB, $1D93, $369E, $14A5, $69AE, $40E7

; ------------------------------------------------------------------------------
; Hooks for $44 (Blue Barrier), $48 (Red Javelin), and $4B (Green Recruit).
; Entry: DBR=$05, M=8, X=8, $00-$05 & $90-$93 prepared by Sprite_PrepOAMCoord_Bank05.
; ------------------------------------------------------------------------------
HylianGuard_Draw44:
{
  JSR HylianGuard_TryDrawCore : BCC .fallback
  PLA : PLA : PLA ; drop JSL return
  JML $05CCE5     ; JMP Guard_DrawShadow ($05C68C)
.fallback
  LDY.b #$0C
  PHK : PER .ret44-1 : PEA.w $C67E : JML $05B160
.ret44
  RTL
}

HylianGuard_Draw48:
{
  JSR HylianGuard_TryDrawCore : BCC .fallback
  PLA : PLA : PLA ; drop JSL return
  JML $05D1A9     ; JMP Guard_DrawShadow ($05C68C)
.fallback
  LDY.b #$0C
  PHK : PER .ret48-1 : PEA.w $C67E : JML $05B160
.ret48
  RTL
}

HylianGuard_Draw4B:
{
  JSR HylianGuard_TryDrawCore : BCC .fallback
  PLA : PLA : PLA ; drop JSL return
  JML $05BE05     ; JSL Sprite_DrawShadowLong : RTS
.fallback
  LDA.w $0DC0, X : STA.b $06
  RTL
}

; ------------------------------------------------------------------------------
; Main JSL entrypoint called from stalfos_patrol.asm (IntroPatrol_DrawParts).
; Out: Carry set = handled (caller RTLs into Guard_DrawShadow);
;      Carry clear = not a $BC Hylian soldier (caller runs vanilla Stalfos/guard draw).
; Preserves X, DBR, $00-$05, $90-$93; entry/exit M=8, X=8.
; ------------------------------------------------------------------------------
HylianGuard_TryDraw:
{
  JSR HylianGuard_TryDrawCore
  RTL
}

; ------------------------------------------------------------------------------
; Core Multi-Tier Hylian Spear Guard Renderer (internal RTS).
; Local DP usage ($04 saved/restored; $06-$0F scratch; $00-$03, $05, $90-$93 untouched!):
;   $04 = packed state:
;         bits 0..1: dir (0=E, 1=W, 2=S, 3=N)
;         bit  2 ($04): walk_step (0 or 1 while moving)
;         bit  3 ($08): unarmed (1 for $4B or SprSubtype & $08)
;         bit  4 ($10): alert_raise (SprAction == 3 on $41/$42/$43/$45)
;         bit  5 ($20): lunge_thrust (SprAction == 4 on $41/$42/$43/$45)
;         bits 6..7: tier ($00=T1 Emerald, $40=T2 Cobalt, $80=T3 Indigo)
;   $06 = saved sprite slot X
;   $07 = base OAM prop mask: (($05 & #$30) | #$01) EOR ((SprFlash, X << 1) & #$0E)
; ------------------------------------------------------------------------------
HylianGuard_TryDrawCore:
{
  ; 1. Fast gate: Slot 1 MUST be Sheet $BC ($49) — keeps all $80 Stalfos 100% untouched!
  JSR HylianGuard_IsHylianSheet : BCC .not_handled

  ; 2. Resolve sprite ID ($41/$42/$43/$44/$45/$48/$4B) -> Tier bits ($00/$40/$80)
  LDA.w SprType, X
  CMP.b #$42 : BEQ .tier_emerald
  CMP.b #$4B : BEQ .tier_emerald
  CMP.b #$41 : BEQ .tier_cobalt
  CMP.b #$44 : BEQ .tier_cobalt
  CMP.b #$43 : BEQ .tier_indigo
  CMP.b #$45 : BEQ .tier_indigo
  CMP.b #$48 : BEQ .tier_indigo

.not_handled
  CLC
  RTS

.tier_emerald
  LDA.b #$00 : BRA .got_tier
.tier_cobalt
  LDA.b #$40 : BRA .got_tier
.tier_indigo
  LDA.b #$80

.got_tier
  ; Save caller $04 and pack state flags in $04
  PHA
  LDA.b $04 : PHA
  STX.b $06
  ; Retrieve tier bits from stack (currently at 2,S; $04 is at 1,S)
  LDA.b 2, S : STA.b $04

  ; 3. Arm 8-stage NMI VRAM upload for current area/room
  JSR HylianGuard_EnsureVram

  ; If Tier 3 Indigo, sync SP5 Low C1..C7 once per area/room (skip in Abyss; uses DW SP1)
  LDA.b $04 : AND.b #$C0 : CMP.b #$80 : BNE .skip_pal
  LDA.l $7EF3CA : CMP.b #$40 : BEQ .skip_pal
    JSR HylianGuard_SyncIndigoPalette
.skip_pal

  ; Gate visual emission on completed 8-stage NMI DMA (zero half-uploaded tile flash!)
  LDA.l HylianGuard_VramState : CMP.b #$01 : BEQ .vram_ready
    LDY.b #$00
    JSR HylianGuard_HideRemainingSlots
    JMP .finish_ok

.vram_ready
  ; 4. Pack facing direction (SprMiscC & 3: 0=E, 1=W, 2=S, 3=N) into $04[1:0]
  LDA.w SprMiscC, X : AND.b #$03 : ORA.b $04 : STA.b $04

  ; 5. Walk step toggle (bit 2 = $04) every 8 frames while moving
  LDA.w SprXSpeed, X : ORA.w SprYSpeed, X : BEQ .still
  LDA.b $1A : AND.b #$08 : BEQ .still
    LDA.b $04 : ORA.b #$04 : STA.b $04
.still

  ; 6. Check Unarmed mode ($4B Recruit OR SprSubtype & #$08 Friendly NPC OR $48 post-throw)
  LDA.w SprType, X : CMP.b #$4B : BEQ .set_unarmed
  LDA.w SprSubtype, X : AND.b #$08 : BNE .set_unarmed
  LDA.w SprType, X : CMP.b #$48 : BNE .check_combat
  LDA.w $0DC0, X : CMP.b #$14 : BCS .set_unarmed
  BRA .check_combat

.set_unarmed
  LDA.b $04 : ORA.b #$08 : STA.b $04
  BRA .build_prop_mask

.check_combat
  ; Alert ($03) -> raise halberd ($10); Pursuit/Charge ($04) -> directional thrust ($20)
  LDA.w SprType, X
  CMP.b #$44 : BEQ .build_prop_mask
  CMP.b #$48 : BEQ .build_prop_mask
  LDA.w SprAction, X
  CMP.b #$03 : BEQ .set_alert
  CMP.b #$04 : BNE .build_prop_mask
    LDA.b $04 : ORA.b #$20 : STA.b $04
    BRA .build_prop_mask
.set_alert
  LDA.b $04 : ORA.b #$10 : STA.b $04

.build_prop_mask
  ; 7. Compute base prop mask $07 = (($05 & #$30) | #$01) EOR ((SprFlash << 1) & #$0E)
  LDA.b $05 : AND.b #$30 : ORA.b #$01 : STA.b $07
  LDA.w SprFlash, X : BEQ .no_flash
    ASL A : AND.b #$0E : EOR.b $07 : STA.b $07
.no_flash

  ; 8. Emit OAM parts (SNES priority: lower OAM slot draws IN FRONT of higher OAM slot!)
  ;    - Facing North (dir == 3): Helmet -> Body -> Halberd (behind!)
  ;    - Facing E/W/S (dir != 3): Halberd (in front!) -> Helmet -> Body
  ;    - Unarmed ($04 & $08):     Helmet -> Body (2 slots only!)
  ; Save $92/$93 so EmitOam writes high-table bytes via STA.b ($92) directly
  ; with zero PHY/TYA/LSR #2/TAY/PLY overhead, then restore before HideRemainingSlots.
  LDY.b #$00
  LDA.b $92 : PHA
  LDA.b $93 : PHA
  LDA.b $04 : AND.b #$08 : BNE .emit_unarmed
  LDA.b $04 : AND.b #$03 : CMP.b #$03 : BEQ .emit_north_armed

  ; E/W/S Armed: Halberd first (front), then Helmet, then Body
  JSR HylianGuard_EmitHalberd
  JSR HylianGuard_EmitHelmet
  JSR HylianGuard_EmitBody
  BRA .clear_rest

.emit_north_armed
  ; North Armed: Helmet + Body first (front), then Halberd (behind!)
  JSR HylianGuard_EmitHelmet
  JSR HylianGuard_EmitBody
  JSR HylianGuard_EmitHalberd
  BRA .clear_rest

.emit_unarmed
  ; Unarmed NPC / $4B Recruit: Helmet + Body only (2 slots!)
  JSR HylianGuard_EmitHelmet
  JSR HylianGuard_EmitBody

.clear_rest
  PLA : STA.b $93
  PLA : STA.b $92
  JSR HylianGuard_HideRemainingSlots
  ; Trim SprNbrOAM ($0E40,X, preserving top 3 flags $E0) to exact drawn count:
  ;   2 slots unarmed ($4B / friendly NPC / $48 post-throw), 4 slots armed!
  LDA.b $04 : AND.b #$08 : BEQ .oam_armed
    LDA.b #$02 : BRA .oam_apply
.oam_armed
  LDA.b #$04
.oam_apply
  STA.b $0F
  LDX.b $06
  LDA.w SprNbrOAM, X : STA.b $0E
  AND.b #$1F : CMP.b $0F : BEQ .finish_ok
    LDA.b $0E : AND.b #$E0 : ORA.b $0F : STA.w SprNbrOAM, X

.finish_ok
  LDX.b $06
  PLA : STA.b $04 ; restore caller $04
  PLA             ; drop saved tier byte
  SEC
  RTS
}

; ------------------------------------------------------------------------------
; Hide remaining unused OAM slots from Y up to (SprNbrOAM & #$1F) * 4 so no
; stale ghost tiles remain while never overwriting Guard_DrawShadow's slot!
; Preserves $06; restores X = $06.
; ------------------------------------------------------------------------------
HylianGuard_HideRemainingSlots:
{
  LDX.b $06
  LDA.w SprNbrOAM, X : AND.b #$1F : ASL #2 : STA.b $0F
  CPY.b $0F : BCS .done
.loop
  LDA.b #$00 : STA.b ($90), Y : INY
  LDA.b #$F0 : STA.b ($90), Y : INY
  LDA.b #$00 : STA.b ($90), Y : INY
  STA.b ($90), Y
  PHY
  TYA : LSR #2 : TAY
  LDA.b #$00 : STA.b ($92), Y
  PLY : INY
  CPY.b $0F : BCC .loop
.done
  RTS
}

; ------------------------------------------------------------------------------
; Emit Shared SP1 Steel Helmet (16x16 at x=$00, y=$02 - 14 - walk_bob).
; In/Out: Y advances by 4, $92/$93 advances by 1; preserves $00-$07, $90-$91.
; ------------------------------------------------------------------------------
HylianGuard_EmitHelmet:
{
  LDX.b #$0E
  LDA.b $04 : AND.b #$04 : BEQ .no_bob
    INX
.no_bob
  STX.b $0A : STZ.b $0B
  REP #$20
  LDA.b $00 : STA.b $08
  LDA.b $02 : SEC : SBC.b $0A : STA.b $0A
  SEP #$20

  ; Lookup Helmet CHR ($42, $42, $40, $44) and Flip ($40, $00, $00, $00) by dir
  LDA.b $04 : AND.b #$03 : TAX
  LDA.l .helm_chr, X : STA.b $0E
  LDA.l .helm_flip, X
  ORA.b $07 : EOR.b #$02 : STA.b $0D ; SP1 pal bits ($02) EOR flash mask
  LDA.b #$02 : STA.b $0C             ; 16x16 size
  JMP HylianGuard_EmitOam

.helm_chr
  db $42, $42, $40, $44 ; E, W, S, N
.helm_flip
  db $40, $00, $00, $00 ; H-flip East only
}

; ------------------------------------------------------------------------------
; Emit Tier-Specific Body (16x16 at x=$00, y=$02 - walk_bob).
;   Tier 1 Emerald ($00 -> SP4 pal bits $08): Down=$4A, Side=$4C/$4E, Up=$60
;   Tier 2 Cobalt  ($40 -> SP2 pal bits $04): Down=$62, Side=$64/$66, Up=$68
;   Tier 3 Indigo  ($80 -> SP5 pal bits $0A): Down=$6A, Side=$6C/$6C, Up=$6E
; In/Out: Y advances by 4, $92/$93 advances by 1; preserves $00-$07, $90-$91.
; ------------------------------------------------------------------------------
HylianGuard_EmitBody:
{
  LDA.b $04 : AND.b #$04 : LSR #2 : STA.b $0A : STZ.b $0B
  REP #$20
  LDA.b $00 : STA.b $08
  LDA.b $02 : SEC : SBC.b $0A : STA.b $0A
  SEP #$20

  ; Compute table index = tier*8 + dir*2 + walk_step (0..23)
  ; $04 bits: [7:6]=tier (0..2), [2]=walk_step (0..1), [1:0]=dir (0..3)
  LDA.b $04 : AND.b #$C0 : LSR #3 : STA.b $0F ; tier * 8 (0, 8, 16)
  LDA.b $04 : AND.b #$03 : ASL A : ORA.b $0F : STA.b $0F
  LDA.b $04 : AND.b #$04 : BEQ .step0
    INC.b $0F
.step0
  LDX.b $0F
  LDA.l .body_chr, X : STA.b $0E

  ; Compute H-flip: East (dir==0) always $40; South/North (dir>=2) flip on walk_step==1
  LDA.b $04 : AND.b #$03
  BEQ .flip_on
  CMP.b #$01 : BEQ .flip_off
  LDA.b $04 : AND.b #$04 : BNE .flip_on
.flip_off
  LDA.b #$00 : BRA .apply_pal
.flip_on
  LDA.b #$40

.apply_pal
  STA.b $0F
  ; Lookup tier palette bits ($08 SP4, $04 SP2, $0A SP5 -> $02 SP1 in Abyss)
  LDA.b $04 : LSR #6 : TAX
  LDA.l .tier_pal, X
if defined("ABYSS_GBC_ENEMIES_NMI_DEFINED")
  JSL AbyssGbcEnm_Guard_TierPal
endif
  EOR.b $07 : ORA.b $0F : STA.b $0D
  LDA.b #$02 : STA.b $0C ; 16x16 size
  JMP HylianGuard_EmitOam

.tier_pal
  db $08, $04, $0A, $08 ; T1=SP4 ($08), T2=SP2 ($04), T3=SP5 ($0A)

; 24 bytes: [tier 0..2][dir E,W,S,N][step 0,1]
.body_chr
  ; Tier 1 Emerald (SP4)
  db $4C, $4E, $4C, $4E, $4A, $4A, $60, $60
  ; Tier 2 Cobalt (SP2)
  db $64, $66, $64, $66, $62, $62, $68, $68
  ; Tier 3 Indigo (SP5)
  db $6C, $6C, $6C, $6C, $6A, $6A, $6E, $6E
}

; ------------------------------------------------------------------------------
; Emit Shared SP1 Halberd (2 OAM objects). Weapon hit points: HylianGuard_ParryWeapon.
;   - Patrol / Alert: 16x16 Upright Top ($46) + 8x8 Lower Wood Shaft ($48)
;     (raised -2px when Alert bit $10 is set!)
;   - Pursuit Lunge ($04 & $20):
;     - East / West:  8x8 Extended Spearhead Tip ($58) + 8x8 Axe/Shaft ($49)
;     - South / North: 8x8 Thrust Tip ($59, V-flip South) + 8x8 Shaft ($48)
; In/Out: Y advances by 8, $92/$93 advances by 2; preserves $00-$07, $90-$91.
; ------------------------------------------------------------------------------
HylianGuard_EmitHalberd:
{
  LDA.b $04 : AND.b #$20 : BNE .lunge

  ; --- PATROL / ALERT UPRIGHT HALBERD ---
  LDA.b $04 : AND.b #$03 : TAX
  LDA.b $05 : AND.b #$30 : ORA.b #$03 : ORA.l .patrol_flip, X : STA.b $0D
  TXA : ASL A : TAX ; X = dir * 2 for 16-bit coordinate offsets (preserved by EmitOam)

  ; Part A: 16x16 Halberd Top ($46)
  REP #$20
  LDA.b $00 : CLC : ADC.l .patrol_top_dx, X : STA.b $08
  LDA.b $02 : CLC : ADC.l .patrol_top_dy, X : STA.b $0A
  LDA.w #$0010 : BIT.b $04 : BEQ .no_alert_a
    DEC.b $0A : DEC.b $0A
.no_alert_a
  SEP #$20
  LDA.b #$46 : STA.b $0E
  LDA.b #$02 : STA.b $0C ; 16x16
  JSR HylianGuard_EmitOam

  ; Part B: 8x8 Halberd Lower Wood Shaft ($48, x = top_x + 4, y = top_y + 16)
  REP #$20
  LDA.b $00 : CLC : ADC.l .patrol_shaft_dx, X : STA.b $08
  LDA.b $02 : CLC : ADC.l .patrol_shaft_dy, X : STA.b $0A
  LDA.w #$0010 : BIT.b $04 : BEQ .no_alert_b
    DEC.b $0A : DEC.b $0A
.no_alert_b
  SEP #$20
  LDA.b #$48 : STA.b $0E
  STZ.b $0C ; 8x8
  JMP HylianGuard_EmitOam

.lunge
  ; --- DIRECTIONAL HALBERD LUNGE THRUST (SprAction == 4) ---
  LDA.b $04 : AND.b #$03 : ASL A : TAX ; word index (dir * 2, preserved by EmitOam)

  ; Part A: 8x8 Extended Spearhead Tip ($58 horiz / $59 vert)
  LDA.l .lunge_tip_chr, X : STA.b $0E
  LDA.b $05 : AND.b #$30 : ORA.b #$03 : ORA.l .lunge_tip_flip, X : STA.b $0D
  STZ.b $0C ; 8x8
  REP #$20
  LDA.b $00 : CLC : ADC.l .lunge_tip_dx, X : STA.b $08
  LDA.b $02 : CLC : ADC.l .lunge_tip_dy, X : STA.b $0A
  SEP #$20
  JSR HylianGuard_EmitOam

  ; Part B: 8x8 Rear Axe/Shaft ($49 horiz / $48 vert)
  LDA.l .lunge_rear_chr, X : STA.b $0E
  LDA.b $05 : AND.b #$30 : ORA.b #$03 : ORA.l .lunge_rear_flip, X : STA.b $0D
  STZ.b $0C ; 8x8
  REP #$20
  LDA.b $00 : CLC : ADC.l .lunge_rear_dx, X : STA.b $08
  LDA.b $02 : CLC : ADC.l .lunge_rear_dy, X : STA.b $0A
  SEP #$20
  JMP HylianGuard_EmitOam

; Patrol / Alert tables (E, W, S, N)
.patrol_flip     db $40, $00, $00, $40
.patrol_top_dx   dw   7,  -7,  -8,   6
.patrol_top_dy   dw  -8,  -8,  -9,  -9
.patrol_shaft_dx dw  11,  -3,  -4,  10
.patrol_shaft_dy dw   8,   8,   7,   7

; Lunge Thrust tables (word-aligned by dir*2 for E, W, S, N)
.lunge_tip_dx    dw  20, -12,  -4,  10
.lunge_tip_dy    dw   5,   5,  16, -14
.lunge_rear_dx   dw  12,  -4,  -4,  10
.lunge_rear_dy   dw   5,   5,   8,  -6
.lunge_tip_chr   db $58, 0, $58, 0, $59, 0, $59, 0
.lunge_tip_flip  db $40, 0, $00, 0, $80, 0, $40, 0
.lunge_rear_chr  db $49, 0, $49, 0, $48, 0, $48, 0
.lunge_rear_flip db $40, 0, $00, 0, $00, 0, $40, 0
}

; ------------------------------------------------------------------------------
; True 9-bit SNES OAM emitter (supports 16x16 and 8x8 tiles with exact offscreen clip).
; In:  Y     = OAM buffer byte offset (0, 4, 8, ...); advances +4
;      $92   = OAM high-table pointer at current slot; advances +1
;      $08/9 = 16-bit signed screen X
;      $0A/B = 16-bit signed screen Y
;      $0C   = OAM high-table size bit ($02 = 16x16, $00 = 8x8)
;      $0D   = OAM property byte (VHOOPPPN)
;      $0E   = OAM tile CHR byte
; Out: Y advanced by 4, $92/$93 advanced by 1; preserves X, DBR.
; ------------------------------------------------------------------------------
HylianGuard_EmitOam:
{
  LDA.b $09 : BEQ .x_pos
  CMP.b #$FF : BNE .hide_tile
  ; Negative X clip: >= -15 ($F1) for 16x16, >= -7 ($F9) for 8x8
  LDA.b $0C : BNE .clip16
    LDA.b $08 : CMP.b #$F9 : BCC .hide_tile
    BRA .x_neg_ok
.clip16
  LDA.b $08 : CMP.b #$F1 : BCC .hide_tile
.x_neg_ok
  STA.b ($90), Y
  LDA.b $0C : ORA.b #$01 : STA.b $0F
  BRA .check_y
.x_pos
  LDA.b $08 : STA.b ($90), Y
  LDA.b $0C : STA.b $0F
.check_y
  INY
  LDA.b $0B : BNE .hide_y
  LDA.b $0A : CMP.b #$E0 : BCS .hide_y
  STA.b ($90), Y
  BRA .write_chr
.hide_tile
  LDA.b #$00 : STA.b ($90), Y
  INY
.hide_y
  LDA.b #$F0 : STA.b ($90), Y
  STZ.b $0F
.write_chr
  INY
  LDA.b $0E : STA.b ($90), Y
  INY
  LDA.b $0D : STA.b ($90), Y
  LDA.b $0F : STA.b ($92)
  INC.b $92 : BNE .hi_ok
    INC.b $93
.hi_ok
  INY
  RTS
}

; ==============================================================================
; 8-Frame Staged NMI VRAM Streamer (<= 256 B/frame, Bank $5E -> VRAM $5400-$57FF).
; Streams 2,048 B (16 x 16x16 blocks = CHR $40-$7F) across states $80..$87 -> $01.
; Entry: M=8, X=16 (or X=8), DBR=$00; DMA0=$1801, VMAIN=$80.
; Exit : A, X, Y, P, DBR preserved; $4304=$7E, $4302=$0ADC restored cleanly.
; ==============================================================================
HylianGuard_NmiUpload:
if defined("NMI_ARBITER_DEFINED")
  JML NmiArbiter_RunSlot1

; Arbiter-invoked 1-stage (256 B) VRAM uploader.
; Entry: M=8, X=16, DBR=$00. Returns updated HylianGuard_VramState in A (M=8, X=16, DBR=$00).
HylianGuard_ArbiterStage:
endif
{
if defined("NMI_ARBITER_DEFINED")
  REP #$30
  PHX : PHY
  SEP #$20
else
  PHP : SEP #$20 : PHA
  LDA.l HylianGuard_VramState : BPL .fast_exit

  LDA.b $10 : CMP.b #$07 : BEQ .mod_ok
  CMP.b #$09 : BEQ .mod_ok
  CMP.b #$0B : BEQ .mod_ok
.fast_exit
  PLA : PLP
  if defined("WAYWARD_NPC_NMI_UPLOAD")
    JML WaywardNpc_NmiUpload
  else
    RTL
  endif

.mod_ok
if defined("WAYWARD_WRAM_DEFINED")
  ; Slot 1 mutual exclusion: invalidate any stale Wayward NPC cache before streaming.
  LDA.b #$00 : STA.l WaywardNpc_VramState
endif
if defined("GORON_CAST_WRAM_DEFINED")
  LDA.b #$00 : STA.l GoronCast_VramState
endif
if defined("MM_DEKU_WRAM_DEFINED")
  LDA.b #$00 : STA.l MmDeku_VramState
endif
if defined("SEA_ZORA_CAST_WRAM_DEFINED")
  LDA.b #$00 : STA.l SeaZoraCast_VramState
endif
if defined("MM_HMS_WRAM_DEFINED")
  LDA.b #$00 : STA.l MmHms_VramState
endif
  REP #$30
  PHA : PHX : PHY
  SEP #$20
endif

  ; Compute stage index (0..7) -> X = stage * 2, Y = HylianGuard_GfxStart + stage * $0100
  LDA.l HylianGuard_VramState : AND.b #$07
  PHA ; save stage (0..7)
  REP #$20
  AND.w #$0007
  PHA
  ASL A : TAX                           ; X = stage * 2 (for 16-bit table lookup)
  PLA : XBA
if defined("ABYSS_GBC_ENEMIES_NMI_DEFINED")
  PHA
  SEP #$20
  LDA.l $7EF3CA : CMP.b #$40 : BEQ .abyss_src
  REP #$20
  PLA : CLC : ADC.w #HylianGuard_GfxStart : TAY
  LDA.l .stage_vram, X : TAX
  SEP #$20
  LDA.b #HylianGuard_GfxStart>>16 : STA.w $4304
  BRA .bursts
.abyss_src
  REP #$20
  PLA : CLC : ADC.w #AbyssGuard_Gfx4bpp : TAY
  LDA.l .stage_vram, X : TAX
  SEP #$20
  LDA.b #AbyssGuard_Gfx4bpp>>16 : STA.w $4304
.bursts
else
  CLC : ADC.w #HylianGuard_GfxStart : TAY
  LDA.l .stage_vram, X : TAX
  SEP #$20
  LDA.b #HylianGuard_GfxStart>>16 : STA.w $4304
endif

  ; Burst 1: Blk A top 64 B -> vbase + $0000
  JSR .dma_row
  ; Burst 2: Blk A bot 64 B -> vbase + $0100, src + $0040
  REP #$20
  TXA : CLC : ADC.w #$0100 : TAX
  TYA : CLC : ADC.w #$0040 : TAY
  SEP #$20
  JSR .dma_row
  ; Burst 3: Blk B top 64 B -> vbase + $0020, src + $0080
  REP #$20
  TXA : SEC : SBC.w #$00E0 : TAX
  TYA : CLC : ADC.w #$0040 : TAY
  SEP #$20
  JSR .dma_row
  ; Burst 4: Blk B bot 64 B -> vbase + $0120, src + $00C0
  REP #$20
  TXA : CLC : ADC.w #$0100 : TAX
  TYA : CLC : ADC.w #$0040 : TAY
  SEP #$20
  JSR .dma_row

  ; Advance stage: $80..$86 -> +1, $87 (stage 7) -> $01 (live!)
  PLA
  CMP.b #$07 : BEQ .mark_live
    ORA.b #$80 : INC A : STA.l HylianGuard_VramState
    BRA .restore
.mark_live
  LDA.b #$01 : STA.l HylianGuard_VramState

.restore
if defined("NMI_CUSTOM_DMA_WRAM_DEFINED")
  LDA.b #$01 : STA.l Nmi_CustomDmaUsed
endif
  LDA.b #$7E : STA.w $4304
  REP #$20
  LDA.w $0ADC : STA.w $4302
if defined("NMI_ARBITER_DEFINED")
  REP #$30
  PLY : PLX
  SEP #$20
  LDA.l HylianGuard_VramState
  RTL
else
  REP #$30
  PLY : PLX : PLA
  SEP #$20
  PLA : PLP
  RTL
endif

.dma_row
  STX.w $2116
  STY.w $4302
  REP #$20
  LDA.w #$0040 : STA.w $4305
  SEP #$20
  LDA.b #$01 : STA.w $420B
  RTS

.stage_vram
  dw $5400, $5440, $5480, $54C0, $5600, $5640, $5680, $56C0
}

; ------------------------------------------------------------------------------
; Treat deep water TileType $08 and $4B as solid specifically for Hyrule Soldiers
; / Hylian Guards ($41..$4B), without altering GeneralizedSpriteTileInteraction
; globally (Land Octoroks $08 still enter deep water $08 to transform).
; Entry: M=8, X=8, DBR=$06, X=sprite slot, Y=tile type ($0FA5).
; Exit : M=8, X=8, A=tile interaction ($00 walkable, !=0 solid); X preserved.
; ------------------------------------------------------------------------------
HylianGuard_CheckTileSolid:
{
  PHX
  TYX
  LDA.l $1DF6CF, X
  PLX               ; Note: PLX modifies N/Z flags! Must test A explicitly.
  CMP.b #$00 : BNE .done
  CPY.b #$08 : BEQ .check_guard
  CPY.b #$4B : BNE .done
.check_guard
  LDA.w SprType, X
  CMP.b #$41 : BCC .not_guard
  CMP.b #$4C : BCS .not_guard
    LDA.b #$01
    RTL
.not_guard
  LDA.b #$00
.done
  RTL
}

; 2,048 bytes = 16 x 16x16 blocks (Shared SP1 Helmets+Halberd + 3-Tier Bodies).
; Generated & verified by Scripts/Generate/build_hylian_guard_art.py.
HylianGuard_GfxStart:
  incbin "Data/graphics/enemies/hylian_guard.4bpp"
HylianGuard_GfxEnd:

assert HylianGuard_GfxEnd-HylianGuard_GfxStart == $0800, "HylianGuard GFX must be 2048 bytes (16 x 16x16)"
assert (HylianGuard_GfxStart>>16) == ((HylianGuard_GfxEnd-1)>>16), "HylianGuard DMA source crossed bank"

; ------------------------------------------------------------------------------
; Body contact guard for $44/$45 ($05CC7B / $05CBF6).
; Replaces JSL Sprite_CheckDamageToLink_long ($06F121):
;   - Unarmed friendly Hylian NPC (SprSubtype & $08 on Sheet $BC): CLC : RTL
;   - Hostile or non-$BC (e.g. Sheet $80 Stalfos): tail-call $06F121
; Entry/exit M=8, X=8, X = slot; preserves X and DBR.
; ------------------------------------------------------------------------------
HylianGuard_CheckContact:
{
  LDA.w SprSubtype, X : AND.b #$08 : BEQ .hostile
  JSR HylianGuard_IsHylianSheet : BCS .friendly
.hostile
  JML $06F121 ; Sprite_CheckDamageToLink_long
.friendly
  CLC
  RTL
}

HylianGuard_CodeEnd:
print "Hylian Guard end PC: ", pc, " (", dec(HylianGuard_CodeEnd-HylianGuard_CodeStart), " bytes)"
assert pc() <= $5EF000, "HylianGuard Bank $5E slice crossed HorseBank5EHelpers at $5EF000"

pullpc

; Source-owned Night p2 sprite roster (SPR-07 / beta audit P1-2). Skipped in LakeSnes unit harness.
if !OOS_UNITTEST_HYLIAN_GUARD == 0
  incsrc "Data/overworld/sprite_sets_night_p2_vram.asm"
endif

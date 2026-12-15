; =========================================================
; D4 Zora Temple - Full Living Water Engine (Bank $6F Tail)
; =========================================================
; Owns $6FC000-$6FFFFF (16 KiB after AbyssGbcEnm $6FA7F2). Zero Bank $2B/$2C/$50 bloat.
;
; Independent Waterways:
;   System A (Connected Moving vs Still River): $038 -> $037 -> $036 East Canal
;     Uses !SeaCurrentDir ($7E0AB9) while surface swimming ($5D == $04).
;     Zora Diving (!ZoraDiving != 0) bypasses surface current in calm undertow,
;     while D4DiveZone_Table governs submerged barriers, curtains & deep currents.
;     Still pools ($036 Center Pool, $026, $027, $008) remain calm.
;     Aqueduct ($0038) [A] Sluice Lever toggles !D4Water_CurrentCalmed ($80),
;     calming Connected River currents across $0038 -> $0037 -> $0036 in-place.
;   System B (Controllable Drain Plugs + Cistern):
;     WaterGateStates ($7EF411) — D4 living-water nibble (low bits owned by dam hub):
;       $01/$02/$04/$08 = Room27 / Room25 / High / Latch  (d4_water_control.asm)
;       $10 (!D4Water_Inlet)        = Spillway inlet (d4_water_control) — DO NOT reuse
;       $20 (!D4Water_Plug36Drained)= $036 Center Pool drained via [A]-pull plug (+ $12B valve)
;       $40 (!D4Water_Raft36Weighted)= $036 sunken raft on weight switch ($0642=1)
;            was wrongly $10 (collided with Inlet); Plug26 cistern deferred (no free bit)
;       $80 (!D4Water_CurrentCalmed)= Connected River sluice calm bit ($038 lever)
;
; Also hosts Zora Baby Act 1 persistence/diving-bubble OAM, OW $1E/$90 Zora Quest
; dialogue stages ($01A4-$01A6 placeholders), and D4Warden helpers to save Bank $2C.
; =========================================================

!D4_LIVING_WATER_DEFINED = 1

!D4Water_Raft36Weighted  = $40
!D4Water_Plug36Drained   = $20
; !D4Water_Plug26Drained deferred — $40 reassigned to Raft (Inlet owns $10).
!D4Water_CurrentCalmed   = $80

!D4LW_SeaCurrentDir      = $7E0AB9
!D4LW_RootCurtainOver    = $7E0ABA
!D4LW_ZoraDiving         = $7E0AAB

!D4DZ_KIND_GATE          = $01
!D4DZ_KIND_CURTAIN       = $02
!D4DZ_KIND_UNDERCURRENT  = $03

pushpc
org $6FC000 ; @manifest-org-bank=$6F
D4LivingWater_Bank6FStart:

; ---------------------------------------------------------
; D4LivingWater_RoomStateTable
; Table-driven alternative room object streams by WaterGateStates ($7EF411).
; Record format (7 bytes): dw room_id : db flag_mask, flag_expect : dl stream_ptr
; Terminated by dw $FFFF.
; $036 drained stream: Data/Rooms/d4_water/36-drained.bin (Wave 5 Layout A:
; live flooded minus 11 L1 C9/D9; east-canal C8×5 + FB1@(30,35) kept).
; ---------------------------------------------------------
D4LivingWater_RoomStateTable:
  dw $0036
  db !D4Water_Plug36Drained, !D4Water_Plug36Drained
  dl D4Water36Drained
  dw $FFFF

; ---------------------------------------------------------
; D4LivingWater_SelectRoom36 / D4LivingWater_SelectRoom
; Chained via JML from D4Water_SelectObjects when ROOM matches.
; Entry: D=$0000, M=16, X=16, X=room*3.
; Exit : $B7/$B8/$B9 set, X/Y/DBR preserved, M=16, X=16.
; ---------------------------------------------------------
D4LivingWater_SelectRoom36:
D4LivingWater_SelectRoom:
{
  PHX : PHY
  LDX.w #$0000
.scan
  LDA.l D4LivingWater_RoomStateTable,X : CMP.w #$FFFF : BEQ .fallback
  CMP.l $7E00A0 : BNE .next
  SEP #$20
  LDA.l D4LivingWater_RoomStateTable+3,X
  PHA
  LDA.l WaterGateStates
  AND.l D4LivingWater_RoomStateTable+2,X
  CMP $01,S : BEQ .matched_pop
  PLA
  REP #$20
.next
  TXA : CLC : ADC.w #$0007 : TAX
  BRA .scan

.matched_pop
  PLA
  REP #$20
  LDA.l D4LivingWater_RoomStateTable+4,X : STA.b $B7
  LDA.l D4LivingWater_RoomStateTable+5,X : STA.b $B8
  PLY : PLX
  RTL

.fallback
  PLY : PLX
  LDA.l !D4Water_ObjectTable+1,X : STA.b $B8
  LDA.l !D4Water_ObjectTable,X   : STA.b $B7
  RTL
}

; ---------------------------------------------------------
; D4LivingWater_IsWaterReloadRoom
; Entry: M=8, X=8. Preserves X/Y/D/DBR.
; Exit : C=1 iff indoor $A0 == $A2 and room in Dam Spine ($25, $26, $27, $36, $18).
; ---------------------------------------------------------
D4LivingWater_IsWaterReloadRoom:
{
  LDA.l $7E001B : BEQ .no
  REP #$20
  LDA.l $7E00A0 : CMP.l $7E00A2 : BNE .no16
  CMP.w #$0025 : BEQ .yes16
  CMP.w #$0026 : BEQ .yes16
  CMP.w #$0027 : BEQ .yes16
  CMP.w #$0036 : BEQ .yes16
  CMP.w #$0018 : BEQ .yes16
.no16
  SEP #$20
.no
  CLC : RTL
.yes16
  SEP #$20
  SEC : RTL
}

; ---------------------------------------------------------
; Current Zones Table (12-byte fixed records, terminated by dw $FFFF)
; Fields: dw room_id, xmin, xmax, ymin, ymax, db dir_or_80, db calm_mask
; dir bits: $81=N, $82=S, $83=W, $84=E (processed by ZoraSwim_LatchSeaCurrent)
; ---------------------------------------------------------
D4LivingWater_CurrentZones:
  ; Room $0036 East Moving River Canal (x=45..60 tiles, y=7..55; Center Still Pool untouched)
  dw $0036, $0168, $01E0, $0038, $01B8 : db $82, !D4Water_CurrentCalmed
  ; Room $0037 Spillway Moving Canal (westward stream toward $036)
  dw $0037, $0030, $01D0, $0110, $01D0 : db $83, !D4Water_CurrentCalmed
  ; Room $0038 East Waterfall Canal (x=50..57 tiles, y=8..41 -> South current toward lower aqueduct)
  dw $0038, $0190, $01C8, $0040, $0148 : db $82, !D4Water_CurrentCalmed
  dw $FFFF

; ---------------------------------------------------------
; D4DiveZone_Table (12-byte fixed records, terminated by dw $FFFF)
; Fields: dw room_id, xmin, xmax, ymin, ymax, db kind_dir, db disable_mask
; kind_dir: low nibble = kind ($01=GATE, $02=CURTAIN, $03=UNDERCURRENT),
;           high nibble = dir ($10=N, $20=S, $30=W, $40=E) for UNDERCURRENT.
; ---------------------------------------------------------
D4DiveZone_Table:
  ; $0036 Center Sanctum Lip: submerged dive barrier & anti-surface until Drain Plug ($20) pulled
  dw $0036, $00D0, $0128, $0100, $0118 : db !D4DZ_KIND_GATE, !D4Water_Plug36Drained
  ; $0037 Spillway Underwater Current (West $30 | UNDERCURRENT): calmable via $0038 Sluice ($80)
  dw $0037, $0040, $0138, $0118, $01C8 : db ($30|!D4DZ_KIND_UNDERCURRENT), !D4Water_CurrentCalmed
  ; $0044 Covered Dive Deck Overhead Curtain (x=42..47, y=44..57 -> $0150..$0180, $0160..$01CE)
  dw $0044, $0148, $0188, $0160, $01CE : db !D4DZ_KIND_CURTAIN, $00
  ; $0045 Option B southeast dive curtain (tile x=30..43, y=40..51).
  dw $0045, $00F0, $0160, $0140, $01A0 : db !D4DZ_KIND_CURTAIN, $00
  dw $FFFF

; ---------------------------------------------------------
; D4DiveZone_Tick
; Evaluates D4DiveZone_Table (GATE / CURTAIN / UNDERCURRENT) for active indoor dive.
; Preserves $4B ownership in rooms $0037/$0044 (DiveGate_Room37_Tick / DiveGate_Main).
; Entry: DBR=$7E, D=$0000, M=8, X=8, $00=x_local, $02=y_local.
; Exit : M=8, X=8.
; ---------------------------------------------------------
D4DiveZone_Tick:
{
  STZ.b $0A
  LDA.l !D4LW_ZoraDiving : BNE .start_scan
    JMP .done_scan

.start_scan
  REP #$30
  LDA.b $22 : CLC : ADC.w #$0008 : AND.w #$01FF : STA.b $04
  LDA.b $20 : CLC : ADC.w #$000C : AND.w #$01FF : STA.b $06
  LDX.w #$0000
.loop
  LDA.l D4DiveZone_Table,X : CMP.w #$FFFF : BNE +
    JMP .done_scan16
  +
  CMP.b $A0 : BNE .to_next
  LDA.b $04 : CMP.l D4DiveZone_Table+2,X : BCC .to_next
              CMP.l D4DiveZone_Table+4,X : BCS .to_next
  LDA.b $06 : CMP.l D4DiveZone_Table+6,X : BCC .to_next
              CMP.l D4DiveZone_Table+8,X : BCC .box_ok
.to_next
  JMP .next
.box_ok
  SEP #$20
  LDA.l D4DiveZone_Table+11,X : BEQ .active_zone
  PHA
  LDA.l WaterGateStates : AND $01,S : BNE .pop_next
  PLA
.active_zone
  LDA.l D4DiveZone_Table+10,X : STA.b $0B
  AND.b #$0F
  CMP.b #!D4DZ_KIND_GATE : BNE .not_gate
    LDA.b #$0C : STA.b $4B
    LDA.b #$01 : STA.b $0A
    BRA .next_m16
.not_gate
  CMP.b #!D4DZ_KIND_CURTAIN : BNE .not_curtain
    LDA.b #$0C : STA.b $4B
    LDA.b #$01 : STA.l !D4LW_RootCurtainOver : STA.b $0A
    BRA .next_m16
.not_curtain
  CMP.b #!D4DZ_KIND_UNDERCURRENT : BNE .next_m16
    LDA.b $0B : LSR #4
    BEQ .next_m16
    STA.w $03F3                     ; Vanilla Link_ApplyConveyor (pre-scroll & pre-collision)
    BRA .next_m16

.pop_next
  PLA
.next_m16
  REP #$20
.next
  TXA : CLC : ADC.w #$000C : TAX
  JMP .loop

.done_scan16
  SEP #$30
.done_scan
  LDA.b $0A : BNE .exit
  REP #$20
  LDA.b $A0
  CMP.w #$0036 : BEQ .clear_4b
  CMP.w #$0045 : BEQ .clear_4b_and_curtain
  CMP.w #$0044 : BEQ .clear_curtain_only
  SEP #$20
.exit
  RTS

.clear_curtain_only
  SEP #$20
  LDA.b #$00 : STA.l !D4LW_RootCurtainOver
  RTS

.clear_4b_and_curtain
  SEP #$20
  LDA.b #$00 : STA.l !D4LW_RootCurtainOver
.clear_4b
  SEP #$20
  LDA.b $4B : CMP.b #$0C : BNE .exit
  STZ.b $4B
  RTS
}

; ---------------------------------------------------------
; D4DiveZone_CanSurface
; Chained via JSL from Dungeons/dive_gate.asm DiveGate_CanSurface (.allow).
; Exit : C=1 allow resurfacing, C=0 deny. Preserves X, Y, D, DBR, caller M/X.
; ---------------------------------------------------------
D4DiveZone_CanSurface:
{
  PHP : REP #$30
  PHX : PHY : PHB : PHD
  LDA.w #$0000 : TCD
  LDA.l $7E001B : AND.w #$00FF : BNE +
    JMP .allow
  +

  LDA.l $7E0020 : CLC : ADC.w #$000C : AND.w #$01FF : PHA ; probe_y -> $03,S
  LDA.l $7E0022 : CLC : ADC.w #$0008 : AND.w #$01FF : PHA ; probe_x -> $01,S
  LDX.w #$0000
.loop
  LDA.l D4DiveZone_Table,X : CMP.w #$FFFF : BEQ .allow_pop
  CMP.l $7E00A0 : BNE .next
  LDA $01,S : CMP.l D4DiveZone_Table+2,X : BCC .next
              CMP.l D4DiveZone_Table+4,X : BCS .next
  LDA $03,S : CMP.l D4DiveZone_Table+6,X : BCC .next
              CMP.l D4DiveZone_Table+8,X : BCS .next
  SEP #$20
  LDA.l D4DiveZone_Table+11,X : BEQ .chk_kind
  PHA
  LDA.l WaterGateStates : AND $01,S : BNE .pop_skip
  PLA
.chk_kind
  LDA.l D4DiveZone_Table+10,X : AND.b #$0F
  CMP.b #!D4DZ_KIND_GATE : BEQ .deny_pop
  CMP.b #!D4DZ_KIND_CURTAIN : BEQ .deny_pop
  REP #$20
.next
  TXA : CLC : ADC.w #$000C : TAX
  BRA .loop

.pop_skip
  PLA
  REP #$20
  BRA .next

.deny_pop
  REP #$20
  PLA : PLA
  PLD : PLB : PLY : PLX : PLP
  CLC : RTL

.allow_pop
  PLA : PLA
.allow
  PLD : PLB : PLY : PLX : PLP
  SEC : RTL
}

; ---------------------------------------------------------
; D4Rotunda_Tick (layout A, scawful 2026-12-02)
; Rotunda $012A dive chute -> Main Drain $012B; resurfacing in $012B returns to
; the $012A basin; [A] while diving at the $012B valve toggles the Drain bit ($20).
; Runs only once $012A/$012B are staged in Bank $22. Independent of
; !ENABLE_D4_LIVING_WATER_ROOMS (no currents or dive zones in $036-$038).
; Called every frame from D4Water_PlayerControl. Preserves P, A, X, Y, D, DBR.
; ---------------------------------------------------------
D4Rotunda_Tick:
{
  PHP : REP #$30
  PHA : PHX : PHY : PHB : PHD
  LDA.w #$0000 : TCD
  SEP #$20
  LDA.b #$7E : PHA : PLB
  LDA.b $1B : BEQ .done_near
  LDA.b $10 : CMP.b #$07 : BNE .done_near
  LDA.b $11 : ORA.w $02E4 : ORA.w $0FFC : BEQ .active
.done_near
  JMP .done

.active
  REP #$20
  LDA.b $22 : AND.w #$01FF : STA.b $00
  LDA.b $20 : AND.w #$01FF : STA.b $02
  LDA.b $A0
  CMP.w #$012A : BEQ .room12a
  CMP.w #$012B : BNE .done_near16
  JMP .room12b
.done_near16
  SEP #$20
  JMP .done

.room12a
  ; Chute: Zora Diving inside tile8 (28,15)..(35,21) of the North Dive Basin
  LDA.l $228000+($012B*2) : CMP.w #$8000 : BCC .done_near16
  SEP #$20
  LDA.l !D4LW_ZoraDiving : BEQ .done_near
  REP #$20
  LDA.b $00 : CMP.w #$00E0 : BCC .done_near16 : CMP.w #$0120 : BCS .done_near16
  LDA.b $02 : CMP.w #$0078 : BCC .done_near16 : CMP.w #$00B0 : BCS .done_near16
  ; Land clear of $012B's north feed conduit (px 248..263)
  LDA.b $00 : CMP.w #$00EA : BCC .chute_x_ok : CMP.w #$0108 : BCS .chute_x_ok
    LDA.b $22 : AND.w #$FE00 : ORA.w #$00E2 : STA.b $22
.chute_x_ok
  ; Land on the clear band north of the valve statues (tile8 rows 19..24 at
  ; cols 27-28 / 35-36): y=$78 keeps the feet on rows 16-17. The chute window
  ; is y $78..$AF, so a kept y could land Link on a statue.
  LDA.b $20 : AND.w #$FE00 : ORA.w #$0078 : STA.b $20
  ; Camera Y inside $012B's north quadrant (scroll $x00..$x10). Module 07.15
  ; keeps $012A's camera ($x1F..$x21), past that bound; the scroll clamp then
  ; never engages, the camera follows Link, and the mid-room shutter scroll
  ; wraps his y. Scroll thresholds $0618/$061A track camera low byte + $77/$79.
  LDA.b $E8 : AND.w #$FE00 : ORA.w #$0010 : STA.b $E8 : STA.b $E6
  LDA.w #$0087 : STA.w $0618
  LDA.w #$0089 : STA.w $061A
  LDA.w #$012A : STA.b $A2
  LDA.w #$012B : STA.b $A0
  SEP #$20
  LDA.b #$38 : STA.w $012E            ; SFX2.38 water rush
  STZ.b $B0 : STZ.w $0200
  LDA.b #$15 : STA.b $11
  JMP .done

.room12b
  SEP #$20
  LDA.l !D4LW_ZoraDiving : BEQ + : JMP .valve : +
  LDA.b $5D : CMP.b #$04 : BEQ .resurface
  JMP .done
.resurface
  REP #$20
  LDA.l $228000+($012A*2) : CMP.w #$8000 : BCS + : JMP .done16 : +
  ; Back to the $012A North Dive Basin (x=$F8, y=$90), NW quadrant camera
  LDA.b $22 : AND.w #$FE00 : ORA.w #$00F8 : STA.b $22
  LDA.b $20 : AND.w #$FE00 : ORA.w #$0090 : STA.b $20
  LDA.b $E2 : AND.w #$FE00 : ORA.w #$0080 : STA.b $E2 : STA.b $E0
  LDA.b $E8 : AND.w #$FE00 : ORA.w #$0024 : STA.b $E8 : STA.b $E6
  LDA.w #$009C : STA.w $0618
  LDA.w #$009E : STA.w $061A
  LDA.w #$00FF : STA.w $061C
  LDA.w #$0101 : STA.w $061E
  LDA.w #$012B : STA.b $A2
  LDA.w #$012A : STA.b $A0
  SEP #$20
  STZ.b $AA : STZ.b $A9 : STZ.w $0476
  LDA.b #$01 : STA.b $EE              ; basin is layer-1 water, matches $5D=$04 swim
  LDA.b #$38 : STA.w $012E
  STZ.b $B0 : STZ.w $0200
  LDA.b #$15 : STA.b $11
  JMP .done

.valve
  ; Keep the underwater blend ($9A=$72) and slow walk ($5E=$08)
  LDA.b #$72 : STA.b $9A
  LDA.b #$08 : STA.b $5E
  LDA.b $F6 : AND.b #$80 : BEQ .sync_shutter
  REP #$20
  ; Drain valve bbox tile8 (27,18)..(35,27) around pedestal at (30,19)
  LDA.b $00 : CMP.w #$00D8 : BCC .sync_shutter16 : CMP.w #$0120 : BCS .sync_shutter16
  LDA.b $02 : CMP.w #$0090 : BCC .sync_shutter16 : CMP.w #$00E0 : BCS .sync_shutter16
  SEP #$20
  LDA.l WaterGateStates : EOR.b #!D4Water_Plug36Drained : STA.l WaterGateStates
  LDA.b #$25 : STA.w $012F            ; SFX3.25 pressure switch
  LDA.b #$38 : STA.w $012E
  BRA .sync_shutter

.sync_shutter16
  SEP #$20
.sync_shutter
  ; Option B1: persistently sync $012B pos 7 0x18 shutter (door 0 -> $8000 in $068C)
  ; with WaterGateStates & !D4Water_Plug36Drained via OperateShutterDoors ($11=$05).
  LDA.l WaterGateStates : AND.b #!D4Water_Plug36Drained : BEQ .want_closed
  REP #$20
  LDA.w $068C : AND.w #$8000 : BNE .done16
  STZ.w $0468
  STZ.w $068E
  STZ.w $0690
  SEP #$20
  LDA.b #$05 : STA.b $11
  BRA .done
.want_closed
  REP #$20
  LDA.w $068C : AND.w #$8000 : BEQ .done16
  LDA.w #$0001 : STA.w $0468
  STZ.w $068E
  STZ.w $0690
  SEP #$20
  LDA.b #$05 : STA.b $11
  BRA .done

.done16
  SEP #$20
.done
  REP #$30
  PLD : PLB : PLY : PLX : PLA : PLP
  RTL
}

; ---------------------------------------------------------
; D4LivingWater_Tick
; Called every frame from D4Water_PlayerControl.
; Preserves full P, A, X, Y, D, DBR.
; ---------------------------------------------------------
D4LivingWater_Tick:
{
  PHP : REP #$30
  PHA : PHX : PHY : PHB : PHD
  LDA.w #$0000 : TCD
  SEP #$20
  LDA.b #$7E : PHA : PLB

  ; Only run during active indoor gameplay
  LDA.b $1B : BEQ .done_near
  LDA.b $10 : CMP.b #$07 : BNE .done_near
  LDA.b $11 : ORA.w $02E4 : ORA.w $0FFC : BEQ .active
.done_near
  JMP .done

.active
  ; Scope Living Water ticks to D4 moving-canal & dive-zone rooms ($36,$37,$38,$44,$45)
  REP #$20
  LDA.b $A0
  CMP.w #$0036 : BEQ .in_d4_lw_room
  CMP.w #$0037 : BEQ .in_d4_lw_room
  CMP.w #$0038 : BEQ .in_d4_lw_room
  CMP.w #$0044 : BEQ .dive_zones_only
  CMP.w #$0045 : BEQ .dive_zones_only
  JMP .done

.dive_zones_only
  LDA.b $22 : AND.w #$01FF : STA.b $00
  LDA.b $20 : AND.w #$01FF : STA.b $02
  SEP #$30
  JSR D4DiveZone_Tick
  JMP .done

.in_d4_lw_room
  ; Compute 16-bit room-local player coords: $00 = x_local, $02 = y_local
  LDA.b $22 : AND.w #$01FF : STA.b $00
  LDA.b $20 : AND.w #$01FF : STA.b $02
  SEP #$20

  ; -------------------------------------------------------
  ; 1. Moving Water Current Zones ($0036/$0037/$0038)
  ;    - Calmed by WaterGateStates & zone.calm_mask ($80)
  ;    - Zora Diving ($0AAB != 0): clear $0AB9 (D4DiveZone_Tick routes undercurrents via $03F3)
  ;    - Surface Swim ($5D == $04): latch dir|$80 into $0AB9 (camera-safe pre-scroll $07E53A)
  ;    - Shallow Wading / Dry land / Center Still Pool: clear $0AB9 = $00 (no post-scroll push)
  ; -------------------------------------------------------
  LDA.l !D4LW_ZoraDiving : BNE .clear_current
  LDA.b $5D : CMP.b #$04 : BEQ .zone_search

.clear_current
  SEP #$30
  LDA.b #$00 : STA.l !D4LW_SeaCurrentDir
  JMP .after_currents

.zone_search
  REP #$30
  LDX.w #$0000
.zone_loop
  LDA.l D4LivingWater_CurrentZones,X : CMP.w #$FFFF : BEQ .clear_current
  CMP.b $A0 : BNE .zone_next
  LDA.b $00 : CMP.l D4LivingWater_CurrentZones+2,X : BCC .zone_next
  CMP.l D4LivingWater_CurrentZones+4,X : BCS .zone_next
  LDA.b $02 : CMP.l D4LivingWater_CurrentZones+6,X : BCC .zone_next
  CMP.l D4LivingWater_CurrentZones+8,X : BCS .zone_next
    SEP #$20
    LDA.l D4LivingWater_CurrentZones+11,X : BEQ .zone_active
    PHA
    LDA.l WaterGateStates : AND $01,S : BNE .zone_calmed_pop
    PLA
  .zone_active
    ; Surface swimmers can steer along masonry and line up with the west stair.
    LDA.b $A0 : CMP.b #$37 : BNE .latch_current
    LDA.b $EE : CMP.b #$01 : BNE .latch_current
    JSR D4LivingWater_SpillwaySheltered : BCS .clear_current
  .latch_current
    LDA.l D4LivingWater_CurrentZones+10,X
    STA.l !D4LW_SeaCurrentDir
    SEP #$30
    JMP .after_currents

.zone_calmed_pop
  PLA
  BRA .clear_current

.zone_next
  TXA : CLC : ADC.w #$000C : TAX
  BRA .zone_loop

.after_currents
  SEP #$30
  JSR D4DiveZone_Tick

  ; -------------------------------------------------------
  ; 2. Room-Specific Interactive Water Controls ($0036 & $0038)
  ; -------------------------------------------------------
  REP #$20
  LDA.b $A0
  CMP.w #$0036 : BEQ .room36_controls
  CMP.w #$0038 : BEQ .room38_controls_near
  SEP #$20
  JMP .done

.room38_controls_near
  JMP .room38_controls

.room36_controls
  SEP #$20
  ; Keep $0642 ($SPRTAG) synced whenever the sunken raft rests on weight switch
  LDA.l WaterGateStates : AND.b #!D4Water_Raft36Weighted : BEQ +
    LDA.b #$01 : STA.w $0642
  +

  ; Newly pressed A button ($F6 JOY1B_NEW bit 7)
  LDA.b $F6 : AND.b #$80 : BEQ .done_far

  LDA.l WaterGateStates : AND.b #!D4Water_Plug36Drained : BNE .check_reflood

  ; Flooded -> Drained: requires Zora Diving ($0AAB != 0) over Sunken Drain Plug (30,42)
  LDA.l !D4LW_ZoraDiving : BEQ .done_far
  REP #$20
  LDA.b $00 : CMP.w #$00D8 : BCC .done16 : CMP.w #$0118 : BCS .done16
  LDA.b $02 : CMP.w #$0138 : BCC .done16 : CMP.w #$0170 : BCS .done16
  SEP #$20

  LDA.l WaterGateStates : ORA.b #(!D4Water_Plug36Drained|!D4Water_Raft36Weighted) : STA.l WaterGateStates
  LDA.b #$01 : STA.w $0642
  LDA.b #$00
  STA.l !D4LW_ZoraDiving
  STZ.b $5D
  STZ.b $EE
  STZ.b $5E
  LDA.b $4B : CMP.b #$0C : BNE +
    STZ.b $4B
  +
  LDA.b #$1B : STA.w $012F            ; SFX3.1B Puzzle jingle (raft drops onto switch)
  BRA .do_reload_sfx2

.done16
  SEP #$20
.done_far
  JMP .done

.check_reflood
  ; Drained -> Flooded: dry-land rim valve (22, 22) [$00A0..$00D0, $009C..$00CC]
  LDA.l !D4LW_ZoraDiving : BNE .done_far
  LDA.b $EE : BNE .done_far
  LDA.b $5D : BEQ + : CMP.b #$11 : BNE .done_far
  +
  REP #$20
  LDA.b $00 : CMP.w #$00A0 : BCC .done16 : CMP.w #$00D0 : BCS .done16
  LDA.b $02 : CMP.w #$009C : BCC .done16 : CMP.w #$00CC : BCS .done16
  SEP #$20

  STZ.b $5D : STZ.w $0372
  LDA.l WaterGateStates : AND.b #((!D4Water_Plug36Drained|!D4Water_Raft36Weighted)^$FF) : STA.l WaterGateStates
  STZ.w $0642
  LDA.b #$25 : STA.w $012F            ; SFX3.25 Pressure switch

.do_reload_sfx2
  LDA.b #$38 : STA.w $012E            ; SFX2.38 Water Rush
  REP #$30
  LDA.b $A0 : ASL : TAX
  LDA.w $0402 : LSR #4 : PHA
  LDA.w $0400 : AND.w #$F000 : ORA.w $0408
  ORA $01,S : STA.l $7EF000,X
  PLA
  LDA.b $A0 : STA.b $A2
  SEP #$20
  STZ.b $B0 : STZ.w $0200
  LDA.b #$15 : STA.b $11
  BRA .done

.room38_controls
  SEP #$20
  ; Room $0038 Aqueduct SE Sluice Calm Lever deck (47..55, 43..51 -> x=$0178..$01B8, y=$015C..$019C)
  LDA.b $F6 : AND.b #$80 : BEQ .done
  LDA.l !D4LW_ZoraDiving : BNE .done
  LDA.b $EE : BNE .done
  LDA.b $5D : BEQ + : CMP.b #$11 : BNE .done
  +
  REP #$20
  LDA.b $00 : CMP.w #$0178 : BCC .done38_16 : CMP.w #$01B8 : BCS .done38_16
  LDA.b $02 : CMP.w #$015C : BCC .done38_16 : CMP.w #$019C : BCS .done38_16
  SEP #$20
  STZ.b $5D : STZ.w $0372
  LDA.l WaterGateStates : EOR.b #!D4Water_CurrentCalmed : STA.l WaterGateStates
  AND.b #!D4Water_CurrentCalmed : BEQ +
    LDA.b #$00 : STA.l !D4LW_SeaCurrentDir
  +
  LDA.b #$1B : STA.w $012F            ; SFX3.1B Puzzle jingle
  LDA.b #$38 : STA.w $012E            ; SFX2.38 Water Rush
  BRA .done

.done38_16
  SEP #$20

.done
  REP #$30
  PLD : PLB : PLY : PLX : PLA : PLP
  RTL
}

; Room $37 surface swim only. Check both rows on the west edge after
; the two-pixel push in ZoraSwim_ApplySeaCurrent. C=1 for solid wall.
; M8/X16, D=0. Preserves the zone index X. Uses Y and scratch $04.
D4LivingWater_SpillwayWallAhead:
{
  PHX
  REP #$20
  LDA.b $00 : SEC : SBC.w #$0002 : AND.w #$01FF : LSR #3 : STA.b $04
  LDY.w #$0008
  .probe
  TYA : CLC : ADC.b $02 : AND.w #$01F8 : ASL #3
  ORA.b $04 : TAX
  SEP #$20
  LDA.l $7F3000,X
  CMP.b #$01 : BEQ .wall
  CMP.b #$02 : BEQ .wall
  CPY.w #$000F : BEQ .open
  LDY.w #$000F
  REP #$20
  BRA .probe
.open
  PLX : CLC : RTS
.wall
  PLX : SEC : RTS
}

; =========================================================
; Track 1: Zora Baby Rule P7 Persistence, Bubble Draw & Zora Quest Dialogue
; =========================================================

; ---------------------------------------------------------
; D4LivingWater_SaveFollower
; Jumped via JML from D4Hub_SaveFollower ($09:F554).
; Entry: A = follower ($7EF3CC), M=8, X=8, D=$0000, DBR=$09.
; Exit : Exits via JML $09F55E (keep) or JML $09F558 (clear), M=8, X=8.
; ---------------------------------------------------------
D4LivingWater_SaveFollower:
{
  PHA
  CMP.b #$09 : BNE .legacy
  LDA.l $7EF302 : AND.b #$01 : BNE .clear ; Princess already rescued -> purge stale Baby
  LDA.l $7E001B : BEQ .legacy             ; Overworld -> defer to D4HubContacts / Room25
  REP #$20
  LDA.l $7E00A0
  CMP.w #$0025 : BEQ .act1_keep
  CMP.w #$0026 : BEQ .act1_keep
  CMP.w #$0027 : BEQ .act1_keep
  CMP.w #$0028 : BEQ .act1_keep
  CMP.w #$0034 : BEQ .act1_keep
  CMP.w #$0035 : BEQ .act1_keep
  CMP.w #$0036 : BEQ .act1_keep
  CMP.w #$0037 : BEQ .act1_keep
  CMP.w #$0038 : BEQ .act1_keep
  CMP.w #$0046 : BEQ .act1_keep
  SEP #$20
  BRA .legacy

.act1_keep
  SEP #$20
  PLA
  JML $09F55E

.clear
  PLA
  JML $09F558

.legacy
  LDA.l D4HubContacts : CMP.b #$02 : BNE .recover
  LDA.l D4HubContacts+1 : CMP.b #$01 : BNE .recover
  PLA : PHA : CMP.b #$09 : BEQ .owned
.recover
  JSL D4Hub_RecoverStagedBaby : BCC .ordinary
.owned
  PLA
  JML $09F55E
.ordinary
  PLA : CMP.b #$09 : BNE .keep
  JML $09F558
.keep
  JML $09F55E
}

; ---------------------------------------------------------
; D4LivingWater_BabyOutdoorExit
; Called via JSL from CheckForZoraBabyTransitionToSprite when $1B == 0.
; Entry/Exit: M=8, X=8, D=$0000. Preserves X, Y, D, DBR.
; ---------------------------------------------------------
D4LivingWater_BabyOutdoorExit:
{
  LDA.l $7E0010 : CMP.b #$09 : BNE .done
  LDA.b #$00 : STA.l $7EF3CC
  LDA.b #$25 : STA.l $7E012F            ; gentle despawn audio cue
.done
  RTL
}

; ---------------------------------------------------------
; D4LivingWater_DrawDivingBaby
; Jumped via JML from FollowerDraw_GateCheck when $0AAB != 0 && $7EF3CC == $09.
; Renders an animated 2-tile underwater bubble trail at follower coords.
; Preserves P, A, X, Y, D, DBR and exits via JML $09A90C (bank $09 RTS).
; ---------------------------------------------------------
D4LivingWater_DrawDivingBaby:
{
  PHP : REP #$30
  PHA : PHX : PHY : PHB : PHD
  LDA.w #$0000 : TCD
  SEP #$20
  LDA.b #$7E : PHA : PLB
  SEP #$10

  LDA.w $02CF
  CMP.b #$14 : BCC +
    LDA.b #$00
  +
  TAX
  LDA.w $1A00,X : STA.b $00
  LDA.w $1A14,X : STA.b $01
  LDA.w $1A28,X : STA.b $02
  LDA.w $1A3C,X : STA.b $03

  LDA.b $1A : AND.b #$08 : LSR #2 : STA.b $04
  STZ.b $05

  REP #$20
  LDA.b $00 : SEC : SBC.b $E8 : CLC : ADC.w #$0008 : CLC : ADC.b $04 : STA.b $00
  CMP.w #$00E0 : BCS .skip_draw16
  LDA.b $02 : SEC : SBC.b $E2 : STA.b $02
  CMP.w #$00F0 : BCS .skip_draw16
  SEP #$20

  ; Smooth ping-pong water bubble/ripple CHR ($D8 -> $D9 -> $DA -> $D9)
  LDA.b $1A : LSR #3 : AND.b #$03
  CMP.b #$03 : BNE +
    LDA.b #$01
  +
  CLC : ADC.b #$D8 : STA.b $06

  LDA.b #$08 : JSL OAM_AllocateFromRegionB

  REP #$20
  LDA.b $90
  CMP.w #$0800 : BCC .skip_draw16
  CMP.w #$09F9 : BCS .skip_draw16
  SEP #$20

  LDY.b #$00
  LDA.b $02 : STA.b ($90),Y : INY
  LDA.b $00 : STA.b ($90),Y : INY
  LDA.b $06 : STA.b ($90),Y : INY
  LDA.b #$24 : STA.b ($90),Y : INY
  LDA.b $02 : CLC : ADC.b #$08 : STA.b ($90),Y : INY
  LDA.b $00 : STA.b ($90),Y : INY
  LDA.b $06 : STA.b ($90),Y : INY
  LDA.b #$64 : STA.b ($90),Y

  LDY.b #$00 : LDA.b #$00
  STA.b ($92),Y : INY
  STA.b ($92),Y

.skip_draw16
  REP #$30
  PLD : PLB : PLY : PLX : PLA : PLP
  JML $09A90C
}

; ---------------------------------------------------------
; D4Quest_GetZoraStage
; Returns progression stage for Sea/River Zora NPCs (placeholder dialogue IDs only).
; Exit: M=8, preserves X/Y/DBR.
;   A = 0: Pre-D3 (Crystals & !Crystal_D3_KalyxoCastle == 0)
;   A = 1: Post-D3 / Pre-D4 (Crystals & !Crystal_D3_KalyxoCastle != 0, Crystals & !Crystal_D4_ZoraTemple == 0)
;   A = 2: Post-D4 without Zora Mask (Crystals & !Crystal_D4_ZoraTemple != 0, $7EF302 & $01 == 0)
;   A = 3: Post-D4 with Zora Mask ($7EF302 & $01 != 0)
; ---------------------------------------------------------
D4Quest_GetZoraStage:
{
  SEP #$20
  LDA.l Crystals : AND.b #!Crystal_D4_ZoraTemple : BNE .post_d4
  LDA.l Crystals : AND.b #!Crystal_D3_KalyxoCastle : BNE .post_d3
  LDA.b #$00
  RTL
.post_d3
  LDA.b #$01
  RTL
.post_d4
  LDA.l $7EF302 : AND.b #$01 : BNE .with_mask
  LDA.b #$02
  RTL
.with_mask
  LDA.b #$03
  RTL
}

; ---------------------------------------------------------
; D4Quest_HandleSeaZoraDialogue
; Called via JSL from Sprites/NPCs/zora.asm Zora_HandleDialogue.
; Uses progression stages on OW $1E (River Scout) & SW $90 (Lyra Quay) with
; existing placeholder messages ($01A4/$01A5/$01A6); preserves vanilla facing elsewhere.
; Entry: M=8, X=8, D=$0000, X=sprite slot, caller DBR preserved.
; ---------------------------------------------------------
D4Quest_HandleSeaZoraDialogue:
{
  LDA.l $7E001B : BNE .vanilla
  LDA.l $7E008A
  CMP.b #$1E : BEQ .quest_area
  CMP.b #$90 : BNE .vanilla
.quest_area
  JSL D4Quest_GetZoraStage
  CMP.b #$02 : BCS .msg_1a6
  CMP.b #$01 : BEQ .msg_1a5
  BRA .msg_1a4

.vanilla
  LDA.l Crystals : AND.b #$20 : BNE .msg_1a6
  LDA.l $7E0000+SprAction,X : BNE .msg_1a5
.msg_1a4
  LDY.b #$01 : LDA.b #$A4
  JSL Sprite_ShowSolicitedMessageIfPlayerFacing
  RTL
.msg_1a5
  LDY.b #$01 : LDA.b #$A5
  JSL Sprite_ShowSolicitedMessageIfPlayerFacing
  RTL
.msg_1a6
  LDY.b #$01 : LDA.b #$A6
  JSL Sprite_ShowSolicitedMessageIfPlayerFacing
  RTL
}

; ---------------------------------------------------------
; D4Warden_CheckReliefValve
; Order A alternate stun trigger at UL center valve (tile8 16,18 = px $0080,$0090).
; Entry: M=8, X=8, D=$0000, X=Warden sprite slot.
; Exit : C=1 if triggered (cooldown SprTimerC=$F0 set + SFX queued), else C=0.
;        Preserves X, DBR, M=8, X=8.
; ---------------------------------------------------------
D4Warden_CheckReliefValve:
{
  LDA.l $7E0000+SprTimerC,X : BNE .no
  LDA.b $EE : BNE .no
  LDA.b $23 : AND.b #$01 : BNE .no
  LDA.b $21 : AND.b #$01 : BNE .no
  LDA.b $22 : CMP.b #$70 : BCC .no : CMP.b #$94 : BCS .no
  LDA.b $20 : CMP.b #$80 : BCC .no : CMP.b #$A4 : BCS .no
  LDA.b $F6 : AND.b #$80 : BNE .hit
  LDA.b $3C : BEQ .no
.hit
  LDA.b #$F0 : STA.l $7E0000+SprTimerC,X
  LDA.b #$0D : JSL SpriteSFX_QueueSFX2WithPan
  LDA.b #$09 : STA.l $7E012E
  SEC : RTL
.no
  CLC : RTL
}

; ---------------------------------------------------------
; D4Warden_RestoreBaseDisplayPalettes_Long & D4Warden_LinkInArena_Long
; Relocated from Bank $2C to preserve Bank $2C sprite headroom.
; Entry: M=8, X=8, D=$0000, X=Warden sprite slot.
; ---------------------------------------------------------
D4Warden_RestoreBaseDisplayPalettes_Long:
{
  LDA.l $7E0010 : CMP.b #$07 : BNE .skip
  LDA.l $7E0011 : BNE .skip
  PHX
  REP #$20
  LDX.b #$0C
.copy
  LDA.l D4Zora_Palette_warden_armor, X : STA.l $7EC6A2, X
  LDA.l D4Zora_Palette_warden_iron, X : STA.l $7EC6C2, X
  DEX : DEX : BPL .copy
  SEP #$20
  PLX
.skip
  RTL
}

D4Warden_LinkInArena_Long:
{
  LDA.l $7E0000+SprFloor, X : CMP.b $EE : BNE .no
  LDA.b $23 : AND.b #$01 : BNE .no
  LDA.b $21 : AND.b #$01 : BNE .no
  LDA.b $22 : CMP.b #$20 : BCC .no
  CMP.b #$E0 : BCS .no
  LDA.b $20 : CMP.b #$30 : BCC .no
  CMP.b #$E0 : BCS .no
  SEC : RTL
.no
  CLC : RTL
}

; ---------------------------------------------------------
; D4Warden_UpdatePaletteCue_Long
; Relocated from Bank $2C to give Bank $2C sprite stream comfortable headroom.
; Entry: M=8, X=8, D=$0000, X=Warden sprite slot.
; Exit : Preserves X/Y/DBR/D, M=8, X=8.
; ---------------------------------------------------------
D4Warden_UpdatePaletteCue_Long:
{
  JSL D4Warden_RestoreBaseDisplayPalettes_Long
  LDA.l $7E0010 : CMP.b #$07 : BNE .done
  LDA.l $7E0011 : BNE .done
  LDA.l $7E0000+SprAction, X : CMP.b #$02 : BNE .check_vuln
  LDA.l $7E0000+SprTimerA, X : AND.b #$04 : BNE .done
  REP #$20
  LDA.w #$229B : STA.l $7EC6C6
  SEP #$20
.done
  RTL
.check_vuln
  CMP.b #$07 : BCC .done
  CMP.b #$08 : BCC .pulse_armor
  CMP.b #$09 : BNE .check_close
  LDA.l $7E0000+SprTimerA, X : CMP.b #$68 : BCS .flash_check
.check_close
  LDA.l $7E0000+SprTimerA, X : CMP.b #$0D : BCS .pulse_armor
.flash_check
  AND.b #$02 : BNE .pulse_armor
  PHX
  REP #$20
  LDA.w #$5BBE
  LDX.b #$0A
.flash
  STA.l $7EC6A4, X
  STA.l $7EC6C4, X
  DEX : DEX : BPL .flash
  SEP #$20
  PLX
  RTL
.pulse_armor
  LDA.l $7E0000+SprTimerA, X : AND.b #$04 : BNE .done
  REP #$20
  LDA.w #$229B : STA.l $7EC6AE
  SEP #$20
  RTL
}

; ---------------------------------------------------------
; DiveGate_Room45_Tick
; Room $0045 Aqueduct Overhead Bridge across x=29..32, y=14..29.
; Map B (x=29..32, y=14..29) stays solid $02 on surface.
; Map A underpass (x=29..32, y=19..25) stays $02 when surfaced, $00 when Zora Diving.
; Also hides diver ($4B=$0C) when Map B cell under Link is $02.
; Entry from D4Water_Tick: any M/X/D, preserves P, A, X, Y, D, DBR.
; ---------------------------------------------------------
DiveGate_Room45_Tick:
{
  PHB : PHP : PHD
  REP #$30
  PHX : PHY : PHA
  LDA.w #$0000 : TCD
  SEP #$20
  PEA.w $7F7F : PLB : PLB
  LDX.w #$339D                  ; Map B x=29 y=14 (14*64+29 = $039D)
  LDY.w #$0010                  ; 16 rows: y=14..29
.row_b
  LDA.b #$02
  STA.w $0000,X : STA.w $0001,X : STA.w $0002,X : STA.w $0003,X
  REP #$21
  TXA : ADC.w #$0040 : TAX
  SEP #$20
  DEY : BNE .row_b

  LDA.l !D4LW_ZoraDiving : BEQ +
    LDA.b #$00 : BRA ++
  +
    LDA.b #$02
  ++
  LDX.w #$24DD                  ; Map A x=29 y=19 (19*64+29 = $04DD)
  LDY.w #$0007                  ; 7 rows: y=19..25
.row_a
  STA.w $0000,X : STA.w $0001,X : STA.w $0002,X : STA.w $0003,X
  PHA
  REP #$21
  TXA : ADC.w #$0040 : TAX
  SEP #$20
  PLA
  DEY : BNE .row_a

  LDA.l !D4LW_ZoraDiving : BEQ .show
  REP #$20
  LDA.b $22 : CLC : ADC.w #$0008 : AND.w #$01FF : LSR #3 : PHA
  LDA.b $20 : CLC : ADC.w #$000C : AND.w #$01F8 : ASL #3
  CLC : ADC $01,S : TAY
  PLA
  SEP #$20
  LDA.w $3000,Y : CMP.b #$02 : BNE .show
    LDA.b #$0C : STA.b $4B
    BRA .exit
.show
  LDA.b $4B : CMP.b #$0C : BNE .exit
    STZ.b $4B
.exit
  ; Map A at (37,50) is the solid floor at the foot of the new stair.
  ; The original room has shallow water ($09) here. Keep its own collision.
  LDA.w $2CA5 : BNE .restore
  JSR D4Sluice_Tick
.restore
  REP #$30
  PLA : PLY : PLX
  PLD : PLP : PLB
  RTL
}

; ------------------------------------------------------------------------------
; SeaUrchin_D4_* Bank $6F helpers (keeps Bank $30 headroom intact)
; All routines use 24-bit WRAM accesses (Bank $6F does NOT mirror LowRAM).
; ------------------------------------------------------------------------------
SeaUrchin_D4_RequestVram_Long:
{
  LDA.l $7E001B : BEQ .skip
  LDA.l $7E040C : CMP.b #$16 : BNE .skip
  LDA.l $7E00A0 : STA.l SeaUrchin_LastRoom
  LDA.b #$80 : STA.l SeaUrchin_VramState
.skip
  RTL
}

SeaUrchin_D4_EnsureVram_Long:
{
  LDA.l $7E001B : BEQ .skip
  LDA.l $7E040C : CMP.b #$16 : BNE .skip
  LDA.l SeaUrchin_VramState : BEQ .need
  LDA.l $7E00A0 : CMP.l SeaUrchin_LastRoom : BNE .need
.skip
  RTL
.need
  JMP SeaUrchin_D4_RequestVram_Long
}

; Entry: M=8, X=8, Y = frame index (0..7). Preserves X, Y, DBR.
; Exit : C=0 -> $06 = CHR ($CC/$CE in D4, $EA/$EC elsewhere); C=1 -> D4 DMA pending (skip draw).
SeaUrchin_D4_ResolveChr_Long:
{
  LDA.l $7E001B : BEQ .ow
  LDA.l $7E040C : CMP.b #$16 : BNE .ow
    LDA.l SeaUrchin_VramState : CMP.b #$01 : BEQ .d4
      SEC
      RTL
  .d4
    TYA : AND.b #$01 : ASL A : CLC : ADC.b #$CC : STA.b $06
    CLC
    RTL
  .ow
  TYA : AND.b #$01 : ASL A : CLC : ADC.b #$EA : STA.b $06
  CLC
  RTL
}

; ------------------------------------------------------------------------------
; SeaUrchin_D4_NmiUpload: 1-frame 256B NMI VRAM streamer -> $5CC0/$5DC0 ($CC)
; and $5CE0/$5DE0 ($CE) in D4 Zora Temple ($0034/$0035, spriteset $11, Slot 3 $C6).
; Eliminates both the missing SeaUrchin sheet in $11 and the $EA collision with
; CheepCheep_Blooper ($AB: $C8/$CA/$E8/$EA), leaving CrystalSwitch ($E4) and
; SpikeBlock ($E6) untouched. Tail-called from Garo_NmiUpload before NmiArbiter_RunSlot1.
; Entry: M=8, X=16, DBR=$00; DMA0=$1801, VMAIN=$80. Bank $6F does NOT mirror LowRAM.
; Exit : A, X, Y, P, DBR preserved; $4304=$7E, $4302=$0ADC restored cleanly.
; ------------------------------------------------------------------------------
SeaUrchin_D4_NmiUpload:
{
  PHP : PHA
  LDA.l SeaUrchin_VramState : BPL .fast_exit

  ; Upload only during active indoor gameplay ($11 == 0, $10 == $07, $1B != 0)
  LDA.b $1B : BEQ .fast_exit
  LDA.b $11 : BNE .fast_exit
  LDA.b $10 : CMP.b #$07 : BEQ .mod_ok
.fast_exit
  PLA : PLP
  if defined("NMI_ARBITER_DEFINED")
    JML NmiArbiter_RunSlot1
  else
    RTL
  endif

.mod_ok
if defined("NMI_ARBITER_DEFINED")
  REP #$20
  LDA.w #256
  JSL NmiArbiter_TrySpend|$800000
  SEP #$20
  BCS .fast_exit
endif
  PHX : PHY
  LDA.b #SeaUrchin_D4_GfxStart>>16 : STA.w $4304

  LDX.w #$5CC0 : LDY.w #SeaUrchin_D4_F0Top : JSR .dma_row
  LDX.w #$5DC0 : LDY.w #SeaUrchin_D4_F0Bot : JSR .dma_row
  LDX.w #$5CE0 : LDY.w #SeaUrchin_D4_F1Top : JSR .dma_row
  LDX.w #$5DE0 : LDY.w #SeaUrchin_D4_F1Bot : JSR .dma_row
  LDA.b #$01 : STA.l SeaUrchin_VramState

if defined("NMI_CUSTOM_DMA_WRAM_DEFINED")
  LDA.b #$01 : STA.l Nmi_CustomDmaUsed
endif
  LDA.b #$7E : STA.w $4304
  REP #$20
  LDA.w $0ADC : STA.w $4302
  SEP #$20
  PLY : PLX : PLA : PLP
  if defined("NMI_ARBITER_DEFINED")
    JML NmiArbiter_RunSlot1
  else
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
}

; Verbatim 1:1 Sheet 0x8C SeaUrchin tiles ($EA/$EB/$FA/$FB & $EC/$ED/$FC/$FD), 3bpp->4bpp (bp3=0).
SeaUrchin_D4_GfxStart:
SeaUrchin_D4_F0Top:
  db $00,$00,$61,$00,$59,$00,$2F,$08,$17,$00,$1F,$00,$7E,$02,$8D,$04
  db $00,$00,$61,$00,$79,$00,$3F,$00,$1F,$00,$1F,$00,$7F,$00,$FF,$00
  db $80,$00,$43,$00,$4D,$00,$FA,$08,$F4,$00,$F8,$00,$D8,$D0,$2E,$08
  db $80,$00,$C3,$00,$CF,$00,$FE,$00,$FC,$00,$F8,$00,$F8,$00,$FE,$00
SeaUrchin_D4_F0Bot:
  db $7D,$04,$1D,$04,$1E,$02,$37,$10,$4F,$00,$B2,$00,$C2,$00,$01,$00
  db $7F,$00,$1F,$00,$1F,$00,$3F,$00,$7F,$00,$F3,$00,$C3,$00,$01,$00
  db $2D,$08,$2E,$08,$D8,$D0,$F8,$00,$F4,$00,$8A,$00,$86,$00,$00,$00
  db $FF,$00,$FE,$00,$F8,$00,$F8,$00,$FC,$00,$8E,$00,$86,$00,$00,$00
SeaUrchin_D4_F1Top:
  db $01,$00,$C2,$00,$B2,$00,$4F,$00,$37,$10,$1E,$02,$1D,$04,$7D,$04
  db $01,$00,$C3,$00,$F3,$00,$7F,$00,$3F,$00,$1F,$00,$1F,$00,$7F,$00
  db $00,$00,$86,$00,$8A,$00,$F4,$00,$F8,$00,$D8,$D0,$2E,$08,$2D,$08
  db $00,$00,$86,$00,$8E,$00,$FC,$00,$F8,$00,$F8,$00,$FE,$00,$FF,$00
SeaUrchin_D4_F1Bot:
  db $8D,$04,$7E,$02,$1F,$00,$17,$00,$2F,$08,$59,$00,$61,$00,$00,$00
  db $FF,$00,$7F,$00,$1F,$00,$1F,$00,$3F,$00,$79,$00,$61,$00,$00,$00
  db $2E,$08,$D8,$D0,$F8,$00,$F4,$00,$FA,$08,$4D,$00,$43,$00,$80,$00
  db $FE,$00,$F8,$00,$F8,$00,$FC,$00,$FE,$00,$CF,$00,$C3,$00,$80,$00
SeaUrchin_D4_GfxEnd:
assert SeaUrchin_D4_GfxEnd-SeaUrchin_D4_GfxStart == $0100, "SeaUrchin D4 GFX must be 256 bytes (2 x 16x16)"
assert (SeaUrchin_D4_GfxStart>>16) == ((SeaUrchin_D4_GfxEnd-1)>>16), "SeaUrchin D4 DMA source crossed bank"

; Called inside the active $37 current zone (local X >= $0030), on layer 1.
; The stair climbs at (97,296) and returns to the water at (104,302).
; C=1 suppresses this tick's push. Keep the existing wall probes everywhere else.
D4LivingWater_SpillwaySheltered:
{
  REP #$20
  LDA.b $00 : CMP.w #$0070 : BCS .check_wall
  LDA.b $02 : CMP.w #$0120 : BCC .check_wall
              CMP.w #$0138 : BCS .check_wall
  SEP #$20
  SEC : RTS
.check_wall
  ; Swimmers coast past the northwest corner of the southern rock as they turn.
  ; Keep a body-width of shelter here, then let the current take over again.
  LDA.b $00 : CMP.w #$0098 : BCC .ordinary_banks
              CMP.w #$00B9 : BCS .ordinary_banks
  LDA.b $02 : CMP.w #$0180 : BCC .ordinary_banks
              CMP.w #$01B1 : BCS .ordinary_banks
  SEP #$20
  LDA.b $F0 : BIT.b #$09 : BEQ .ordinary_16
  SEC : RTS
.ordinary_16
  REP #$20
.ordinary_banks
  LDA.b $02 : CMP.w #$0190 : BCC .normal_wall
  SEP #$20
  ; The same southern masonry is present with the inlet open or closed.
  ; Link may swim east along the shore, or press into the bank diagonally.
  LDA.b $F0 : AND.b #$0F : CMP.b #$01 : BEQ .south_bank
  BIT.b #$04 : BNE .south_bank     ; Down or Down-diagonal
  AND.b #$08 : BEQ .west_wall                   ; Up or Up-diagonal

  PHX
  REP #$20
  LDA.b $00 : CLC : ADC.w #$0010 : LSR #3 : STA.b $04
  LDA.b $02 : CLC : ADC.w #$0010 : JSR .east_probe
  BCS .finish_probe
  LDA.b $02 : CLC : ADC.w #$0018 : JSR .east_probe
  BRA .finish_probe

.south_bank
  PHX
  REP #$20
  LDA.b $02 : CLC : ADC.w #$0018 : AND.w #$01F8 : ASL #3 : STA.b $04
  LDA.b $00 : SEC : SBC.w #$0002 : LSR #3 : ORA.b $04 : TAX
  JSR .solid
  BCS .finish_probe
  LDA.b $00 : CLC : ADC.w #$0010 : LSR #3 : ORA.b $04 : TAX
  JSR .solid

.finish_probe
  PLX
  SEP #$20
  BCC .west_wall
  RTS

.normal_wall
  SEP #$20
.west_wall
  JMP D4LivingWater_SpillwayWallAhead

.east_probe
  AND.w #$01F8 : ASL #3 : ORA.b $04 : TAX
.solid
  SEP #$20
  LDA.l $7F3000,X
  CMP.b #$01 : BEQ .found
  CMP.b #$02 : BEQ .found
  REP #$20 : CLC : RTS
.found
  REP #$20 : SEC : RTS
}

; Room $045 only, from DiveGate_Room45_Tick.exit. DB=$7F, D=0, X/Y 16.
; P, A, X and Y already saved by that caller. Preserve the two scratch words.
D4Sluice_Tick:
{
  REP #$30
  LDA.b $00 : PHA
  LDA.b $02 : PHA
  SEP #$20
  JSR D4Sluice_AdjustWaterHop
  LDA.l $7E0AAB : BNE .diving
  LDA.l $7E0345 : BNE .swimming
  LDX.w #$0000
  LDA.b #$02 : BRA .check
.swimming
  LDX.w #D4Sluice_Swim-D4Sluice_Dry
  LDA.b #$08 : BRA .check
.diving
  LDX.w #D4Sluice_Dive-D4Sluice_Dry
  LDA.b #$00
.check
  ; Fixed stair cheek is $02 dry, $08 for swimmers, $00 for divers.
  CMP.w $2BE7 : BEQ .done
  STX.b $00
  LDA.l $7E0AAB : BEQ +
    LDA.b #$02
  +
  STA.w $2AA7 : STA.w $2AA8 ; north face of the Fairy alcove (39..40,42)
  LDX.w #$0000
  LDY.w #$0B23 ; x35, y44
.next_row
  LDA.b #$0E : STA.b $02
.cell
  REP #$21
  LDA.l D4Sluice_CellClasses,X : AND.w #$00FF
  ADC.b $00
  PHX : TAX
  LDA.l D4Sluice_Dry,X
  PLX
  SEP #$20
  CMP.b #$FF : BEQ + ; native lift owns the Fairy pot before and after pickup
    STA.w $2000,Y
  +
  XBA : STA.w $3000,Y
  INX : INY
  DEC.b $02 : BNE .cell
  CPX.w #$0054 : BEQ .done
  REP #$21 : TYA : ADC.w #$0032 : TAY : SEP #$20
  BRA .next_row
.done
  REP #$20
  PLA : STA.b $02
  PLA : STA.b $00
  SEP #$20
  RTS
}

D4Sluice_AdjustWaterHop:
{
  ; Native recoil has just started. Never retune a running recoil or grapple.
  LDA.b $5D : CMP.b #$06 : BNE .done
  LDA.b $46 : CMP.b #$10 : BNE .done
  LDA.b $4D : CMP.b #$01 : BNE .done
  LDA.l $7E044A : CMP.b #$02 : BNE .done
  LDA.l $7E0AAB : ORA.b $24 : BNE .done
  LDA.b $29 : CMP.b #$24 : BEQ .vertical
  CMP.b #$20 : BNE .done
  LDA.l $7E037B : BEQ .done ; horizontal native entry only
  REP #$20
  LDA.b $22 : AND.w #$01FF : CMP.w #$0118 : BCC .done16
  CMP.w #$0179 : BCS .done16
  LDA.b $20 : AND.w #$01FF : CMP.w #$0158 : BCC .done16
  CMP.w #$0179 : BCS .done16
  SEP #$20
  LDA.b $28 : CMP.b #$1C : BEQ .east
  CMP.b #$E4 : BNE .done
  LDA.b #$E8 : BRA .horizontal
.east
  LDA.b #$18
.horizontal
  STA.b $28
  BRA .set_wet
.done16
  SEP #$20
.done
  RTS
.vertical
  ; Link must straddle the existing four-cell south stair (x36..39/y46..49).
  REP #$20
  LDA.b $22 : AND.w #$01FF : CMP.w #$0120 : BCC .done16
  CMP.w #$0131 : BCS .done16
  LDA.b $20 : AND.w #$01FF : CMP.w #$016C : BCC .done16
  CMP.w #$017C : BCS .done16
  SEP #$20
  LDA.b $27 : CMP.b #$18 : BEQ .leave
  CMP.b #$E8 : BNE .done
  LDA.l $7E037B : BEQ .done
  LDA.b #$F0 : STA.b $27
.set_wet
  LDA.b #$01 : STA.l $7E0345
  BRA .short_arc
.leave
  LDA.l $7E0345 : BNE .done ; native dry exit cleared its own water state
  LDA.b #$10 : STA.b $27
.short_arc
  LDA.b #$18 : STA.b $29 : STA.l $7E02C7
  RTS
}

D4Sluice_CellClasses:
  db $00,$02,$04,$04,$06,$06,$04,$04,$02,$02,$04,$04,$02,$00
  db $04,$04,$08,$08,$0A,$0A,$08,$08,$04,$04,$08,$08,$04,$04
  db $04,$0C,$0E,$0E,$10,$0A,$08,$08,$04,$04,$08,$08,$04,$04
  db $02,$0C,$08,$08,$12,$08,$08,$08,$08,$08,$08,$08,$08,$02
  db $02,$08,$08,$08,$08,$08,$08,$08,$08,$08,$08,$08,$08,$02
  db $00,$14,$16,$16,$14,$02,$02,$02,$02,$02,$02,$02,$02,$00
D4Sluice_Dry:
  db $09,$1C
  db $09,$1C
  db $27,$1C
  db $FF,$1C
  db $08,$1C
  db $27,$1C
  db $02,$1C
  db $00,$1C
  db $02,$1C
  db $02,$1C
  db $03,$03
  db $00,$0A
D4Sluice_Swim:
  db $09,$1C
  db $02,$02
  db $27,$02
  db $FF,$02
  db $08,$08
  db $27,$02
  db $02,$08
  db $00,$08
  db $02,$02
  db $08,$08
  db $03,$03
  db $00,$0A
D4Sluice_Dive:
  db $09,$1C
  db $02,$1C
  db $27,$1C
  db $FF,$1C
  db $00,$1C
  db $00,$1C
  db $02,$1C
  db $00,$1C
  db $00,$1C
  db $00,$1C
  db $02,$1C
  db $02,$1C

D4LivingWater_Bank6FEnd:
assert pc() <= $6FD000, "Dungeons/d4_living_water.asm exceeded Bank $6F WSR3 reservation ($6FD000)"
pullpc

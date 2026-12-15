; =========================================================
; Eon Abyss GBC Boss Skins & Mini-Boss Variants
;
; Resides strictly in Bank $71 (code/tables) & Bank $72 (4BPP/LZ2 incbins).
; Zero bytes in Bank $2B/$2C/$30-$32.
;
; Literal Sprite Art Credits:
;   - Mister Mike (tloz_bosses_gb_mistermike.png: Dodongo, Manhandla, Gleeok)
;   - Deathbringer (Arrghus Game Boy-Style, Kholdstare Zelda Game Boy-Style)
;   - DragonDePlatino & Thunder Wool (included via generated data pack)
;
; 1. Abyss-Only GBC Boss Skins (strictly $7EF3CA == #$40 — 100% LW preserved):
;   - Arrghus ($8C/$8D): Sheet $AC cols 0-9 -> Deathbringer GB Arrghus + Arrghi
;     (cols 10-15 Emerald Great Fairy preserved bit-exact from base ROM).
;   - Manhandla ($88, Room $05D + any Abyss room): Mister Mike GBC Manhandla
;     4BPP Slots 2-3 pack ($5800..$5FFF, 4,096 B) + SP-6 palette + 4-bud cross
;     & Phase 2 SP-6 BigChuchu remap. Light World Room $05A stays 100% untouched.
;   - KingDodongo ($92): Sheet $AD -> high-contrast GBC re-indexed sheet in
;     Abyss ($7EF3CA == #$40); Light World Room $0C8 stays 100% untouched.
;   - Kydreeok ($7A, Room $002): Audited & preserved for Fortress Finale +
;     Ganondorf transition; playable GBC Gleeok variant exposed as $BE sub $03.
;
; 2. Runnable Abyss Mini-Boss Variants ($BE Subtypes $01..$03):
;   - $BE sub $01: GBC Dodongo (Mister Mike 4-dir + bloat stun punish)
;   - $BE sub $02: GBC Kholdstare (Deathbringer ice shell -> rotating eye puff)
;   - $BE sub $03: GBC Gleeok (Mister Mike winged body + 2 heads + orb phase)
; =========================================================

incsrc "Sprites/Bosses/Generated/abyss_miniboss_data.asm"

; Hooks from Sprites/Bosses/manhandla.asm (Bank $30, gated on !ABYSS_MINIBOSS_HOOKS,
; 0 net bytes in Bank $30): Sprite_Manhandla_Prep, Manhandla_StopIfOutOfBounds,
; Sprite_Manhandla_Draw, Sprite_BigChuchu_Draw.

; =========================================================
; Graphics_Transfer Hook (Underworld Scroll Transition $02BE5E)
; Strictly gated on $7EF3CA == #$40. Resets mini-boss cache & loads
; GBC Manhandla art in Room $05D (Fortress of Secrets Abyss Manhandla).
; =========================================================

AbyssGbc_GraphicsTransfer:
{
  PHP
  SEP #$30
  LDA.l $7EF3CA : CMP.b #$40 : BEQ .abyss
    PLP
    RTL
  .abyss
  ; Invalidate mini-boss VRAM cache across room scroll transitions
  LDA.b #$00 : STA.l AbyssBoss_NmiState

  ; Room $005D: Eon Abyss Manhandla ($88)
  ; Apply SP-6 palette now; leave AbyssBoss_NmiState = 0 so active frame ($11 == 0)
  ; streams GbcManhandla_Vram4bpp after Underworld_LoadRoom finishes uploading room spritesets.
  LDA.b $A1 : BNE .done
  LDA.b $A0 : CMP.b #$5D : BNE .done
    LDA.b #!AbyssKind_Manhandla : JSR AbyssBoss_ApplyPaletteForKind
  .done
  PLP
  RTL
}

; Upload GbcManhandla_Vram4bpp ($1000 B -> VRAM Slots 2-3 $5800..$5FFF) under forced blank.
; Never overwrites Slot 0 or Slot 1 ($5000..$57FF / Core/nmi_arbiter.asm $5400-$56FF).
AbyssGbc_LoadManhandlaGfxNow:
{
  PHP
  SEP #$10
  PHX
  LDA.b #$80 : STA.w $2100
  STA.w $2115
  REP #$20
  LDA.w #$5800 : STA.w $2116
  LDA.w #$1801 : STA.w $4300
  LDA.w #GbcManhandla_Vram4bpp : STA.w $4302
  LDA.w #$1000 : STA.w $4305
  SEP #$20
  LDA.b #GbcManhandla_Vram4bpp>>16 : STA.w $4304
  LDA.b #$01 : STA.w $420B
  LDA.b $13 : STA.w $2100
  LDA.b #!AbyssKind_Manhandla : STA.l AbyssBoss_LoadedKind
  ; Only lock NmiState = 1 once Submodule ($11) == 0 so transition LoadTransGfx
  ; cannot silently overwrite $5800..$5FFF without re-streaming on active frame 0.
  LDA.b $11 : BNE .stay_unloaded
    LDA.b #$01 : BRA .store_nmi
  .stay_unloaded
    LDA.b #$00
  .store_nmi
  STA.l AbyssBoss_NmiState
  REP #$20
  LDA.b $A0 : STA.l AbyssBoss_LastRoom
  SEP #$20
  PLX
  PLP
  RTS
}

; Clears stale Offspring1..3_Id on main body Prep so room transitions / boss refight
; ($05A -> $05D) never skip Phase 1 before Manhandla_Intro spawns its 3 heads.
AbyssGbc_ManhandlaPrep_Hook:
{
  LDA.w SprSubtype, X : BNE .done_offspring
    TXA
    STA.w Offspring1_Id
    STA.w Offspring2_Id
    STA.w Offspring3_Id
  .done_offspring
  LDA.b #$80 : STA.w SprDefl, X
  RTL
}

; In Room $05D (Eon Abyss), clamp Phase 1/2 Manhandla to Quadrant 1's arena instead
; of Room $05A's Quadrant 3 coordinates ($153A..$15C8, $0B3A..$0BA6).
AbyssGbc_ManhandlaBounds_Entry:
{
  LDA.l $7EF3CA : CMP.b #$40 : BNE .lw_bounds
  REP #$20
  LDA.b $A0 : CMP.w #$005D : BEQ .room_05d
  SEP #$20
  .lw_bounds
  REP #$20
  LDA.w SprCachedX
  JML Manhandla_StopIfOutOfBounds_bounds_cont

  .room_05d
  LDA.w SprCachedX : CMP.w #$1B40 : BCS .ok_left
    SEP #$20
    LDA.w SprXSpeed, X : BPL .ok_left
      LDA.b #$08 : STA.w SprXSpeed, X : STZ.w SprXRound, X
  .ok_left
  SEP #$20 : REP #$20
  LDA.w SprCachedX : CMP.w #$1BC8 : BCC .ok_right
    SEP #$20
    LDA.w SprXSpeed, X : BMI .ok_right
      LDA.b #-08 : STA.w SprXSpeed, X : STZ.w SprXRound, X
  .ok_right
  SEP #$20 : REP #$20
  LDA.w SprCachedY : CMP.w #$0A48 : BCS .ok_up
    SEP #$20
    LDA.w SprYSpeed, X : BPL .ok_up
      LDA.b #$08 : STA.w SprYSpeed, X : STZ.w SprYRound, X
  .ok_up
  SEP #$20 : REP #$20
  LDA.w SprCachedY : CMP.w #$0AA8 : BCC .ok_down
    SEP #$20
    LDA.w SprYSpeed, X : BMI .ok_down
      LDA.b #-08 : STA.w SprYSpeed, X : STZ.w SprYRound, X
  .ok_down
  JML Manhandla_StopIfOutOfBounds_not_out_of_bounds_Down
}

; Shared helper: ensure SP-6 GBC Manhandla palette & Slots 2-3 VRAM ($5800..$5FFF) loaded.
AbyssGbc_EnsureManhandlaAssets:
{
  LDA.l AbyssBoss_PalKind : CMP.b #!AbyssKind_Manhandla : BEQ .pal_ok
    LDA.b #!AbyssKind_Manhandla : JSR AbyssBoss_ApplyPaletteForKind
    BRA .pal_done
  .pal_ok
    JSR AbyssBoss_SyncPaletteSentinel
  .pal_done
  LDA.l AbyssBoss_LoadedKind : CMP.b #!AbyssKind_Manhandla : BNE .need_vram
  LDA.l AbyssBoss_NmiState : BEQ .need_vram
  REP #$20
  LDA.b $A0 : CMP.l AbyssBoss_LastRoom
  SEP #$20
  BEQ .vram_ok
  .need_vram
    LDA.b $13 : BPL .arm_nmi_manh
      JSR AbyssGbc_LoadManhandlaGfxNow
      BRA .vram_ok
    .arm_nmi_manh
      LDA.b $11 : BNE .vram_ok ; Wait until Underworld transition ($11 != 0) completes
      LDA.b #!AbyssKind_Manhandla : STA.l AbyssBoss_LoadedKind
      REP #$20
      LDA.b $A0 : STA.l AbyssBoss_LastRoom
      SEP #$20
      LDA.b #$80 : STA.l AbyssBoss_NmiState
  .vram_ok
  RTS
}

; Shared helper: compute flash XOR bits into $08.
; Keep Phase 1 normal & volley-telegraph silhouettes in crisp black-outlined SP-6 ($3D)
; (never XOR into SP-7 GBC Link palette during telegraph, which turns color 1 white);
; flash SP-6 <-> SP-4 ($02? no, $02 turns SP-6->$3F=SP-7, whereas $04 turns SP-6->$39=SP-4).
AbyssGbc_ComputeManhandlaFlash:
{
  LDA.b #$00 : STA.b $08
  LDA.w SprDeath, X : BEQ .done
    AND.b #$02 : ASL A : STA.b $08 ; damage flash: $00 or $04 (never during Phase 1/emerge)
  .done
  RTS
}

; =========================================================
; Eon Abyss Manhandla Draw Hook ($88, Abyss $7EF3CA == #$40)
; Draws Mister Mike GBC 48x48 cross around center core using Slots 2-3 ($AD/$8B/$A6/$CB/$EB):
;   - Body (SprSubtype=0, SprAction=6): Center Core $EB @ (0,0) + Up Bud $AD/$8B @ (0,-16)
;   - Front/CenterHead (frames 0..1):    Down Bud $AD/$8B V-flip @ (0,+16)
;   - RightHead (frames 2..3 @ X+$16):   Right Bud $A6/$CB H-flip @ (-6,+15) -> (CoreX+16,CoreY)
;   - LeftHead (frames 4..5 @ X-$16):    Left Bud $A6/$CB @ (+6,+15) -> (CoreX-16,CoreY)
;   - Flower/Emerge (frame >=6, non-body or non-action6): Center Core $EB @ (0,0)
; =========================================================

AbyssGbc_ManhandlaDraw_Entry:
{
  LDA.l $7EF3CA : CMP.b #$40 : BEQ .abyss_manhandla
    JSL Sprite_PrepOamCoord
    JML Sprite_Manhandla_Draw_lw

  .abyss_manhandla
  JSR AbyssGbc_EnsureManhandlaAssets
  JSL Sprite_PrepOamCoord
  JSL Sprite_OAM_AllocateDeferToPlayer
  JSR AbyssGbc_ComputeManhandlaFlash

  LDA.w $0DC0, X : CLC : ADC.w $0D90, X
  CMP.b #$06 : BCS .draw_core_and_top
  ; Buds 0..5:
  PHX
  TAX
  LDA.l .bud_chr, X : STA.b $06
  LDA.l .bud_prop, X : EOR.b $08 : STA.b $07
  TXA : ASL A : TAX
  REP #$20
  LDA.l .bud_dx, X : STA.b $0A
  LDA.l .bud_dy, X : STA.b $0C
  SEP #$20
  PLX
  LDY.b #$00
  JSR .emit_16x16_slot
  JML Sprite_Manhandla_Draw_ret

  .draw_core_and_top
  ; Center Core ($EB) at (0, 0)
  LDA.b #$EB : STA.b $06
  LDA.b #$3D : EOR.b $08 : STA.b $07
  REP #$20
  STZ.b $0A
  STZ.b $0C
  SEP #$20
  LDY.b #$00
  JSR .emit_16x16_slot

  ; Draw 4th Top/Up Cardinal Bud at (0, -16) strictly during Phase 1 body (SprSubtype==0 && SprMiscD==0)
  LDA.w SprSubtype, X : BNE .done_body
  LDA.w SprMiscD, X : BNE .done_body
    LDA.b $1A : AND.b #$08 : BEQ .top_open
      LDA.b #$8B
      BRA .top_chr_ok
    .top_open
    LDA.b #$AD
    .top_chr_ok
    STA.b $06
    LDA.b #$3D : EOR.b $08 : STA.b $07
    REP #$20
    STZ.b $0A
    LDA.w #$FFF0 : STA.b $0C
    SEP #$20
    JSR .emit_16x16_slot
  .done_body
  JML Sprite_Manhandla_Draw_ret

  .emit_16x16_slot
  REP #$20
  LDA.b $00 : CLC : ADC.b $0A : STA.b ($90), Y
  AND.w #$0100 : STA.b $0E
  INY
  LDA.b $02 : CLC : ADC.b $0C : STA.b ($90), Y
  CLC : ADC.w #$0010 : CMP.w #$0100
  SEP #$20
  BCC .on_y
    LDA.b #$F0 : STA.b ($90), Y
  .on_y
  INY
  LDA.b $06 : STA.b ($90), Y
  INY
  LDA.b $07 : STA.b ($90), Y
  PHY
  TYA : LSR #2 : TAY
  LDA.b #$02 : ORA.b $0F : STA.b ($92), Y
  PLY : INY
  RTS

  .bud_chr
  db $AD, $8B, $A6, $CB, $A6, $CB
  .bud_prop
  db $BD, $BD, $7D, $7D, $3D, $3D ; $3D=SP6 prio3 NT1, $7D=H-flip, $BD=V-flip
  .bud_dx
  dw $0000, $0000, $FFFA, $FFFA, $0006, $0006
  .bud_dy
  dw $0010, $0010, $000F, $000F, $000F, $000F
}

; =========================================================
; Eon Abyss Phase 2 BigChuchu Draw Hook ($88, Abyss $7EF3CA == #$40)
; Renders BigChuchu (tiles $80..$D9 inside Slots 2-3) with SP-6 ($3D/$3C)
; instead of SP-1 ($33/$32) so Phase 2 matches GbcManhandla_Vram4bpp cleanly.
; =========================================================

AbyssGbc_BigChuchuDraw_Entry:
{
  LDA.l $7EF3CA : CMP.b #$40 : BEQ .abyss_chuchu
    JSL Sprite_PrepOamCoord
    JML Sprite_BigChuchu_Draw_lw

  .abyss_chuchu
  JSR AbyssGbc_EnsureManhandlaAssets
  JSL Sprite_PrepOamCoord
  JSL Sprite_OAM_AllocateDeferToPlayer

  ; The BigChuchu tables hold 5 frames (0-2 body, 3-4 orb), but the phase-2 core
  ; animates on Manhandla frames 6-12. Fold body frames into 0-2 and clamp orbs.
  LDA.w $0DC0, X : CLC : ADC.w $0D90, X
  CMP.b #$03 : BCC .frame_ok
    LDY.w $0E30, X : CPY.b #$0A : BEQ .orb_frame
    - SEC : SBC.b #$03 : CMP.b #$03 : BCS -
    BRA .frame_ok
  .orb_frame
    CMP.b #$05 : BCC .frame_ok
    LDA.b #$03
  .frame_ok
  TAY
  LDA.w Sprite_BigChuchu_Draw_start_index, Y : STA.b $06
  JSR AbyssGbc_ComputeManhandlaFlash

  PHX
  LDA.w Sprite_BigChuchu_Draw_nbr_of_tiles, Y : TAX
  LDY.b #$00
  .nextTile
    PHX
    TXA : CLC : ADC.b $06
    PHA
    ASL A : TAX

    REP #$20
    LDA.b $00 : CLC : ADC.w Sprite_BigChuchu_Draw_x_offsets, X : STA.b ($90), Y
    AND.w #$0100 : STA.b $0E
    INY
    LDA.b $02 : CLC : ADC.w Sprite_BigChuchu_Draw_y_offsets, X : STA.b ($90), Y
    CLC : ADC.w #$0010 : CMP.w #$0100
    SEP #$20
    BCC .on_screen_y
      LDA.b #$F0 : STA.b ($90), Y
    .on_screen_y

    PLX
    INY
    LDA.w Sprite_BigChuchu_Draw_chr, X : STA.b ($90), Y
    INY
    ; Map SP-1 ($33/$32) -> SP-6 ($3D/$3C) preserving v/h/prio/NT1 bits
    LDA.w Sprite_BigChuchu_Draw_properties, X
    AND.b #$F1 : ORA.b #$0C : EOR.b $08 : STA.b ($90), Y

    PHY
    TYA : LSR #2 : TAY
    LDA.w Sprite_BigChuchu_Draw_sizes, X : ORA.b $0F : STA.b ($92), Y
    PLY : INY

    PLX : DEX : BPL .nextTile
  PLX
  JML Sprite_BigChuchu_Draw_ret
}

; =========================================================
; Shared Mini-Boss Hit / Wall / Death Helper (Bank $71)
; =========================================================

; Shared wall bounce + Sprite_MoveLong. Preserves X.
AbyssMiniBoss_MoveAndBounce:
{
  JSL Sprite_CheckTileCollision : BEQ .no_hit
    LDA.w SprCollision, X : AND.b #$03 : BEQ +
      LDA.w SprXSpeed, X : EOR.b #$FF : INC A : STA.w SprXSpeed, X
    +
    LDA.w SprCollision, X : AND.b #$0C : BEQ .no_hit
      LDA.w SprYSpeed, X : EOR.b #$FF : INC A : STA.w SprYSpeed, X
  .no_hit
  JSL Sprite_MoveLong
  RTS
}

; Shared multi-explosion defeat sequence
AbyssMiniBoss_FinishDeath:
{
  LDA.b #$04 : STA.w SprState, X
  STZ.w SprFrame, X
  LDA.b #$FF : STA.w SprTimerA, X : STA.w SprDeath, X
  STZ.w $012F
  %SetBossDefeated()
  LDA.b #$22 : JSL SpriteSFX_QueueSFX3WithPan
  RTS
}

; =========================================================
; 1. GBC DODONGO MINI-BOSS ($BE Subtype $01, Mister Mike)
; Actions: 0=Patrol, 1=Lunge, 2=BloatedStun (vulnerable), 3=Dying
; SprMiscA = facing dir (0=D, 1=U, 2=L, 3=R), SprMiscB = tink counter
; =========================================================

!Dod_Pose_Down0      = 0
!Dod_Pose_Down1      = 1
!Dod_Pose_Up0        = 2
!Dod_Pose_Up1        = 3
!Dod_Pose_Left0      = 4
!Dod_Pose_Left1      = 5
!Dod_Pose_Right0     = 6
!Dod_Pose_Right1     = 7
!Dod_Pose_BloatLeft  = 8
!Dod_Pose_BloatRight = 9

GbcDodongo_Prep:
{
  LDA.b #!AbyssKind_Dodongo : JSR AbyssBoss_EnsureVram
  LDA.b #$18 : STA.w SprHealth, X
  LDA.b #$40 : STA.w SprTimerA, X
  LDA.b #$00 : STA.w SprAction, X : STA.w SprMiscA, X : STA.w SprMiscB, X
  LDA.w SprDefl, X : ORA.b #$04 : STA.w SprDefl, X ; Carapace armored initially
  RTL
}

GbcDodongo_Long:
{
  LDA.b #!AbyssKind_Dodongo : JSR AbyssBoss_EnsureVram
  JSR GbcDodongo_Draw
  JSL Sprite_CheckActive : BCC .inactive
    JSR GbcDodongo_Main
  .inactive
  RTL
}

GbcDodongo_Main:
{
  LDA.w SprAction, X : CMP.b #$03 : BEQ .skip_combat
    JSL Sprite_CheckDamageToPlayer
    LDA.w SprHealth, X : PHA ; 2,S = prev_hp (Sprite_CheckDamageFromPlayer clobbers $0D)
    LDA.w SprDefl, X : PHA   ; 1,S = prev_defl
    JSL Sprite_CheckDamageFromPlayer
    PLA : AND.b #$04 : BNE .armored_hit ; preserves C
      ; Bloated stun phase: sword deals full damage!
      LDA.w SprHealth, X : BEQ .die : BMI .die
      CMP.b 1, S : BEQ .pop_skip_combat
        LDA.b #$14 : STA.w SprDeath, X
        LDA.b #$21 : JSL SpriteSFX_QueueSFX2WithPan
      .pop_skip_combat
      PLA
      BRA .skip_combat

    .armored_hit
    PLA : STA.w SprHealth, X ; restores prev_hp while preserving C from Sprite_CheckDamageFromPlayer
    BCC .skip_combat
      ; 3 armored hits stagger/bloat Dodongo open for punish!
      LDA.w SprMiscB, X : INC A : STA.w SprMiscB, X
      CMP.b #$03 : BCC .skip_combat
        STZ.w SprMiscB, X
        LDA.b #$02 : STA.w SprAction, X
        LDA.b #$58 : STA.w SprTimerA, X
        STZ.w SprXSpeed, X : STZ.w SprYSpeed, X
        LDA.w SprDefl, X : AND.b #$FB : STA.w SprDefl, X
        LDA.b #$22 : JSL SpriteSFX_QueueSFX3WithPan
        RTS
  .die
    PLA
    STZ.w SprHealth, X
    LDA.b #$03 : STA.w SprAction, X
    LDA.b #$20 : STA.w SprTimerA, X
    RTS
  .skip_combat

  LDA.w SprAction, X
  BEQ .act_patrol
  CMP.b #$01 : BEQ .act_lunge
  CMP.b #$02 : BEQ .act_bloat
    ; Action 3: Dying
    LDA.w SprTimerA, X : BEQ .done_die
      AND.b #$06 : STA.w SprDeath, X
      RTS
    .done_die
    JMP AbyssMiniBoss_FinishDeath

  .act_patrol
    LDA.w SprDefl, X : ORA.b #$04 : STA.w SprDefl, X
    LDA.w SprTimerA, X : BNE .walk
      ; Pick direction toward Link & trigger brief lunge or next patrol segment
      JSL Sprite_DirectionToFacePlayer ; Y = 0(R),1(L),2(D),3(U)
      PHX
      TYX
      LDA.l .dir_from_player, X : STA.b $00
      TAX
      LDA.l .patrol_vx, X : STA.b $01
      LDA.l .patrol_vy, X : STA.b $02
      PLX
      LDA.b $00 : STA.w SprMiscA, X
      LDA.b $01 : STA.w SprXSpeed, X
      LDA.b $02 : STA.w SprYSpeed, X
      LDA.b #$38 : STA.w SprTimerA, X
      LDA.b #$01 : STA.w SprAction, X
    .walk
    JSR AbyssMiniBoss_MoveAndBounce
    BRA .set_walk_frame

  .act_lunge
    JSR AbyssMiniBoss_MoveAndBounce
    LDA.w SprTimerA, X : BNE .set_walk_frame
      STZ.w SprAction, X
      LDA.b #$28 : STA.w SprTimerA, X
    .set_walk_frame
    LDA.w SprMiscA, X : ASL A : STA.b $00
    LDA.w SprTimerA, X : LSR #3 : AND.b #$01 : ORA.b $00
    STA.w SprFrame, X
    RTS

  .act_bloat
    LDA.w SprMiscA, X : CMP.b #$02 : BEQ .bloat_l
      LDA.b #!Dod_Pose_BloatRight : STA.w SprFrame, X
      BRA .chk_bloat_end
    .bloat_l
      LDA.b #!Dod_Pose_BloatLeft : STA.w SprFrame, X
    .chk_bloat_end
    LDA.w SprTimerA, X : BNE .stay_bloat
      LDA.w SprDefl, X : ORA.b #$04 : STA.w SprDefl, X
      STZ.w SprAction, X
      LDA.b #$30 : STA.w SprTimerA, X
    .stay_bloat
    RTS

  .dir_from_player
  db 3, 2, 0, 1 ; map 0(R)->3, 1(L)->2, 2(D)->0, 3(U)->1
  .patrol_vx
  db 0, 0, -20, 20
  .patrol_vy
  db 20, -20, 0, 0
}

GbcDodongo_Draw:
{
  JSL Sprite_PrepOamCoord
  JSL Sprite_OAM_AllocateDeferToPlayer
  LDA.b #$00 : STA.b $08
  LDA.w SprDeath, X : BEQ +
    AND.b #$02 : STA.b $08
  +
  LDA.w SprFrame, X
  PHX
  REP #$30
  AND.w #$00FF : TAX
  LDA.l GbcDodongo_PoseCount, X : AND.w #$00FF : STA.b $0A
  TXA : ASL A : TAX
  LDA.l GbcDodongo_PoseStart, X : STA.b $06
  LDY.w #$0000
  .next
    REP #$20
    LDA.b $0A : CLC : ADC.b $06 : TAX
    LDA.l GbcDodongo_OamDx, X : AND.w #$00FF : CMP.w #$0080 : BCC +
      ORA.w #$FF00
    +
    CLC : ADC.b $00 : STA.b ($90), Y
    AND.w #$0100 : STA.b $0E
    INY
    LDA.l GbcDodongo_OamDy, X : AND.w #$00FF : CMP.w #$0080 : BCC +
      ORA.w #$FF00
    +
    CLC : ADC.b $02 : STA.b ($90), Y
    CLC : ADC.w #$0010 : CMP.w #$0100
    SEP #$20
    BCC +
      LDA.b #$F0 : STA.b ($90), Y
    +
    INY
    LDA.l GbcDodongo_OamChr, X : STA.b ($90), Y
    INY
    LDA.l GbcDodongo_OamProp, X : EOR.b $08 : STA.b ($90), Y
    PHY
    REP #$20
    TYA : LSR #2 : TAY
    SEP #$20
    LDA.l GbcDodongo_OamSize, X : ORA.b $0F : STA.b ($92), Y
    PLY : INY
    DEC.b $0A
  BPL .next
  SEP #$30
  PLX
  RTS
}

; =========================================================
; 2. GBC KHOLDSTARE MINI-BOSS ($BE Subtype $02, Deathbringer)
; Actions: 0=IceShell (3 cracks open it), 1=EyeballPuff (vulnerable drift), 2=Dying
; =========================================================

GbcKholdstare_Prep:
{
  LDA.b #!AbyssKind_Khold : JSR AbyssBoss_EnsureVram
  LDA.b #$14 : STA.w SprHealth, X
  LDA.b #$00 : STA.w SprAction, X : STA.w SprFrame, X : STA.w SprMiscB, X
  LDA.b #$0C : STA.w SprXSpeed, X : STA.w SprYSpeed, X
  LDA.w SprDefl, X : ORA.b #$04 : STA.w SprDefl, X
  RTL
}

GbcKholdstare_Long:
{
  LDA.b #!AbyssKind_Khold : JSR AbyssBoss_EnsureVram
  JSR GbcKholdstare_Draw
  JSL Sprite_CheckActive : BCC .inactive
    JSR GbcKholdstare_Main
  .inactive
  RTL
}

GbcKholdstare_Main:
{
  LDA.w SprAction, X : CMP.b #$02 : BNE +
    JMP .skip_combat
  +
    JSL Sprite_CheckDamageToPlayer
    LDA.w SprHealth, X : PHA ; 2,S = prev_hp (Sprite_CheckDamageFromPlayer clobbers $0D)
    LDA.w SprDefl, X : PHA   ; 1,S = prev_defl
    JSL Sprite_CheckDamageFromPlayer
    PLA : AND.b #$04 : BNE .shell_hit ; preserves C
      ; Vulnerable puff: check HP
      LDA.w SprHealth, X : BEQ .die : BMI .die
      CMP.b 1, S : BEQ .pop_skip_combat
        LDA.b #$14 : STA.w SprDeath, X
        LDA.b #$21 : JSL SpriteSFX_QueueSFX2WithPan
      .pop_skip_combat
      PLA
      BRA .skip_combat

    .shell_hit
    PLA : STA.w SprHealth, X ; restores prev_hp while preserving C from Sprite_CheckDamageFromPlayer
    BCC .skip_combat
      LDA.w SprMiscB, X : INC A : STA.w SprMiscB, X
      CMP.b #$02 : BNE +
        LDA.b #$01 : STA.w SprFrame, X ; Cracked shell!
        RTS
      +
      CMP.b #$04 : BCC .skip_combat
        ; Shatter ice shell -> Eyeball puff!
        LDA.b #$01 : STA.w SprAction, X
        LDA.b #$03 : STA.w SprFrame, X
        LDA.b #$14 : STA.w SprXSpeed, X : LDA.b #-14 : STA.w SprYSpeed, X
        LDA.w SprDefl, X : AND.b #$FB : STA.w SprDefl, X
        LDA.b #$22 : JSL SpriteSFX_QueueSFX3WithPan
        RTS
  .die
    PLA
    STZ.w SprHealth, X
    LDA.b #$02 : STA.w SprAction, X
    LDA.b #$24 : STA.w SprTimerA, X
    LDA.b #$07 : STA.w SprFrame, X ; Ice rubble debris frame
    RTS
  .skip_combat

  LDA.w SprAction, X
  BEQ .act_shell
  CMP.b #$01 : BEQ .act_puff
    LDA.w SprTimerA, X : BEQ .done_die
      AND.b #$06 : STA.w SprDeath, X
      RTS
    .done_die
    JMP AbyssMiniBoss_FinishDeath

  .act_shell
    ; Slow drift / tremble inside shell
    LDA.b $1A : AND.b #$07 : BNE +
      JSR AbyssMiniBoss_MoveAndBounce
    +
    RTS

  .act_puff
    JSR AbyssMiniBoss_MoveAndBounce
    ; Rotate eye direction based on Link angle (frames 3..6)
    JSL Sprite_DirectionToFacePlayer ; Y = 0(R),1(L),2(D),3(U)
    PHX
    TYX
    LDA.l .eye_frames, X
    PLX
    STA.w SprFrame, X
    RTS
  .eye_frames
  db 5, 4, 3, 6 ; right, left, center, up
}

GbcKholdstare_Draw:
{
  JSL Sprite_PrepOamCoord
  JSL Sprite_OAM_AllocateDeferToPlayer
  LDA.b #$00 : STA.b $08
  LDA.w SprDeath, X : BEQ +
    AND.b #$02 : STA.b $08
  +
  LDA.w SprFrame, X : ASL #2 : STA.b $06
  STZ.b $0A
  LDY.b #$00
  .q_loop
    LDA.b $0A : ASL A : TAX
    REP #$20
    LDA.l .ox, X : CLC : ADC.b $00 : STA.b ($90), Y
    AND.w #$0100 : STA.b $0E
    INY
    LDA.l .oy, X : CLC : ADC.b $02 : STA.b ($90), Y
    CLC : ADC.w #$0010 : CMP.w #$0100
    SEP #$20
    BCC +
      LDA.b #$F0 : STA.b ($90), Y
    +
    INY
    LDA.b $06 : CLC : ADC.b $0A : TAX
    LDA.l GbcKholdstare_FrameChrs, X : STA.b ($90), Y
    INY
    LDA.b #$3D : EOR.b $08 : STA.b ($90), Y
    PHY
    TYA : LSR #2 : TAY
    LDA.b #$02 : ORA.b $0F : STA.b ($92), Y
    PLY : INY
    INC.b $0A : LDA.b $0A : CMP.b #$04 : BCC .q_loop
  LDX.w SprSlot
  RTS

  .ox
  dw -16, 0, -16, 0
  .oy
  dw -24, -24, -8, -8
}

; =========================================================
; 3. GBC GLEEOK MINI-BOSS ($BE Subtype $03, Mister Mike)
; Winged 32x32 dragon body + 2 articulated 8x16 snapping heads + orb phase
; =========================================================

GbcGleeok_Prep:
{
  LDA.b #!AbyssKind_Gleeok : JSR AbyssBoss_EnsureVram
  LDA.b #$18 : STA.w SprHealth, X
  LDA.b #$00 : STA.w SprAction, X : STA.w SprMiscA, X
  LDA.b #$40 : STA.w SprTimerA, X
  LDA.w SprDefl, X : AND.b #$FB : STA.w SprDefl, X
  RTL
}

GbcGleeok_Long:
{
  LDA.b #!AbyssKind_Gleeok : JSR AbyssBoss_EnsureVram
  JSR GbcGleeok_Draw
  JSL Sprite_CheckActive : BCC .inactive
    JSR GbcGleeok_Main
  .inactive
  RTL
}

GbcGleeok_Main:
{
  LDA.w SprAction, X : BNE .dying
    JSL Sprite_CheckDamageToPlayer
    LDA.w SprHealth, X : PHA ; 1,S = prev_hp (Sprite_CheckDamageFromPlayer clobbers $0D)
    JSL Sprite_CheckDamageFromPlayer
    LDA.w SprHealth, X : BEQ .go_die : BMI .go_die
    CMP.b 1, S : BEQ .pop_no_hit
      LDA.b #$14 : STA.w SprDeath, X
      LDA.b #$21 : JSL SpriteSFX_QueueSFX2WithPan
    .pop_no_hit
    PLA
    ; Sway left/right & periodically breathe fireballs toward Link
    LDA.b $1A : AND.b #$3F : BNE .no_fire
      LDA.b #$1C : JSL Sprite_ProjectSpeedTowardsPlayer
      ; Spawn vanilla harmless/boss fireball or dust spark using SprTimerA
    .no_fire
    LDA.w SprTimerA, X : BNE .sway
      LDA.w SprMiscA, X : EOR.b #$01 : STA.w SprMiscA, X
      LDA.b #$30 : STA.w SprTimerA, X
    .sway
    LDA.w SprMiscA, X : BEQ .sway_r
      LDA.b #-8 : STA.w SprXSpeed, X : BRA .do_mv
    .sway_r
      LDA.b #8 : STA.w SprXSpeed, X
    .do_mv
    STZ.w SprYSpeed, X
    JMP AbyssMiniBoss_MoveAndBounce

  .go_die
    PLA
    STZ.w SprHealth, X
    LDA.b #$01 : STA.w SprAction, X
    LDA.b #$24 : STA.w SprTimerA, X
    RTS

  .dying
    LDA.w SprTimerA, X : BEQ .done_die
      AND.b #$06 : STA.w SprDeath, X
      RTS
    .done_die
    JMP AbyssMiniBoss_FinishDeath
}

; Draw 32x32 Gleeok body (4 x 16x16 tiles) + 2 snapping 8x16 heads (4 x 8x8 tiles)
GbcGleeok_Draw:
{
  JSL Sprite_PrepOamCoord
  JSL Sprite_OAM_AllocateDeferToPlayer
  LDA.b #$00 : STA.b $08
  LDA.w SprDeath, X : BEQ +
    AND.b #$02 : STA.b $08
  +
  ; Draw 4 x 16x16 body quarters
  STZ.b $0A
  LDY.b #$00
  .body_loop
    LDA.b $0A : ASL A : TAX
    REP #$20
    LDA.l .b_ox, X : CLC : ADC.b $00 : STA.b ($90), Y
    AND.w #$0100 : STA.b $0E
    INY
    LDA.l .b_oy, X : CLC : ADC.b $02 : STA.b ($90), Y
    CLC : ADC.w #$0010 : CMP.w #$0100
    SEP #$20
    BCC +
      LDA.b #$F0 : STA.b ($90), Y
    +
    INY
    LDX.b $0A
    LDA.l .b_chr, X : STA.b ($90), Y
    INY
    LDA.b #$3D : EOR.b $08 : STA.b ($90), Y
    PHY : TYA : LSR #2 : TAY
    LDA.b #$02 : ORA.b $0F : STA.b ($92), Y
    PLY : INY
    INC.b $0A : LDA.b $0A : CMP.b #$04 : BCC .body_loop

  ; Animate 2 snapping 8x16 heads (2 tiles x 2 heads = 4 OAM entries)
  ; Head 2 turns into floating orb ($84/$94) when Health <= 12!
  LDX.w SprSlot
  LDA.b $1A : AND.b #$0F : TAX
  LDA.l .bob_y, X : STA.b $0B ; vertical bob
  STZ.b $0A
  .head_loop
    LDA.b $0A : ASL A : TAX
    REP #$20
    LDA.l .h_ox, X : CLC : ADC.b $00 : STA.b ($90), Y
    AND.w #$0100 : STA.b $0E
    INY
    LDA.b $0B : AND.w #$00FF : CMP.w #$0080 : BCC +
      ORA.w #$FF00
    +
    CLC : ADC.l .h_oy, X : CLC : ADC.b $02 : STA.b ($90), Y
    CLC : ADC.w #$0010 : CMP.w #$0100
    SEP #$20
    BCC +
      LDA.b #$F0 : STA.b ($90), Y
    +
    INY
    ; Pick chr: orb ($84/$94) if index >= 2 and SprHealth <= 12, else toggle closed/open ($85/$95 vs $86/$96)
    LDX.w SprSlot
    LDA.b $0A : CMP.b #$02 : BCC .head1_chr
    LDA.w SprHealth, X : CMP.b #$0D : BCS .head1_chr
      LDA.b $0A : AND.b #$01 : TAX
      LDA.l .orb_chr, X : BRA .put_hchr
    .head1_chr
    LDA.b $1A : AND.b #$10 : BNE .roar
      LDA.b $0A : AND.b #$01 : TAX
      LDA.l .closed_chr, X : BRA .put_hchr
    .roar
      LDA.b $0A : AND.b #$01 : TAX
      LDA.l .open_chr, X
    .put_hchr
    STA.b ($90), Y
    INY
    LDA.b #$3D : EOR.b $08 : STA.b ($90), Y
    PHY : TYA : LSR #2 : TAY
    LDA.b #$00 : ORA.b $0F : STA.b ($92), Y
    PLY : INY
    INC.b $0A : LDA.b $0A : CMP.b #$04 : BCS +
      JMP .head_loop
    +

  LDX.w SprSlot
  RTS

  .b_ox
  dw -16, 0, -16, 0
  .b_oy
  dw -24, -24, -8, -8
  .b_chr
  db $80, $82, $A0, $A2
  .h_ox
  dw -12, -12, 8, 8
  .h_oy
  dw -32, -24, -32, -24
  .closed_chr
  db $85, $95
  .open_chr
  db $86, $96
  .orb_chr
  db $84, $94
  .bob_y
  db -2, -2, -1, 0, 1, 2, 2, 1, 0, -1, -2, -2, -1, 0, 1, 2
}

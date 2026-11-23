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
;     4BPP sheet pack ($5000..$5FFF) + SP-6 palette + 16x16 cardinal bud draw.
;     Light World Room $05A stays 100% bit-exact untouched.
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
  LDA.b $A1 : BNE .done
  LDA.b $A0 : CMP.b #$5D : BNE .done
    JSR AbyssGbc_LoadManhandlaGfxNow
    LDA.b #!AbyssKind_Manhandla : JSR AbyssBoss_ApplyPaletteForKind
  .done
  PLP
  RTL
}

; Upload GbcManhandla_Vram4bpp ($2000 B -> VRAM $5000..$5FFF) under forced blank.
AbyssGbc_LoadManhandlaGfxNow:
{
  PHP
  SEP #$10
  PHX
  LDA.b #$80 : STA.w $2100
  STA.w $2115
  REP #$20
  LDA.w #$5000 : STA.w $2116
  LDA.w #$1801 : STA.w $4300
  LDA.w #GbcManhandla_Vram4bpp : STA.w $4302
  LDA.w #$2000 : STA.w $4305
  SEP #$20
  LDA.b #GbcManhandla_Vram4bpp>>16 : STA.w $4304
  LDA.b #$01 : STA.w $420B
  LDA.b $13 : STA.w $2100
  LDA.b #!AbyssKind_Manhandla : STA.l AbyssBoss_LoadedKind
  LDA.b #$01 : STA.l AbyssBoss_NmiState
  REP #$20
  LDA.b $A0 : STA.l AbyssBoss_LastRoom
  SEP #$20
  PLX
  PLP
  RTS
}

; =========================================================
; Eon Abyss Manhandla Draw Hook ($88, Room $05D + $7EF3CA == #$40)
; Dispatched from 4-byte JML at Sprite_Manhandla_Draw (Sprites/Bosses/manhandla.asm).
; Non-Abyss ($7EF3CA != #$40) replays JSL Sprite_PrepOamCoord and resumes LW code.
; =========================================================

AbyssGbc_ManhandlaDraw_Entry:
{
  LDA.l $7EF3CA : CMP.b #$40 : BEQ .abyss_manhandla
    JSL Sprite_PrepOamCoord
    JML Sprite_Manhandla_Draw_lw

  .abyss_manhandla
  ; Keep SP-6 GBC Manhandla palette synced & ensure VRAM uploaded (even via stair/warp entry)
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
      LDA.b #!AbyssKind_Manhandla : STA.l AbyssBoss_LoadedKind
      REP #$20
      LDA.b $A0 : STA.l AbyssBoss_LastRoom
      SEP #$20
      LDA.b #$80 : STA.l AbyssBoss_NmiState
  .vram_ok

  JSL Sprite_PrepOamCoord
  JSL Sprite_OAM_AllocateDeferToPlayer

  ; Determine flash XOR bit ($08) matching Manhandla_FlashBits
  LDA.b #$00 : STA.b $08
  LDA.w SprAction, X : CMP.b #$05 : BEQ .glow
  LDA.w SprSubtype, X : BNE .check_hurt
  LDA.w SprMiscE, X : CMP.b #$01 : BNE .check_hurt
  .glow
    LDA.b $1A : AND.b #$06 : STA.b $08
    BRA .pick_frame
  .check_hurt
  LDA.w SprDeath, X : BEQ .pick_frame
    AND.b #$02 : STA.b $08

  .pick_frame
  LDA.w $0DC0, X : CLC : ADC.w $0D90, X
  CMP.b #$06 : BCS .draw_core
  ; Buds 0..5:
  ;   0 = Front open ($00, V-flip), 1 = Front closed ($02, V-flip)
  ;   2 = Right open ($04, normal), 3 = Right closed ($06, normal)
  ;   4 = Left open  ($04, H-flip), 5 = Left closed  ($06, H-flip)
  PHX
  TAX
  LDA.l .bud_chr, X : STA.b $06
  LDA.l .bud_prop, X : EOR.b $08 : STA.b $07
  PLX
  BRA .emit_single_16x16

  .draw_core
  LDA.b #$08 : STA.b $06 ; $08 = Mister Mike Manhandla center core
  LDA.b #$3D : EOR.b $08 : STA.b $07

  .emit_single_16x16
  LDY.b #$00
  REP #$20
  LDA.b $00 : STA.b ($90), Y
  AND.w #$0100 : STA.b $0E
  INY
  LDA.b $02 : STA.b ($90), Y
  CLC : ADC.w #$0010 : CMP.w #$0100
  SEP #$20
  BCC .on_y
    LDA.b #$F0 : STA.b ($90), Y
  .on_y
  INY
  LDA.b $06 : STA.b ($90), Y
  INY
  LDA.b $07 : STA.b ($90), Y
  LDY.b #$00
  LDA.b #$02 : ORA.b $0F : STA.b ($92), Y
  JML Sprite_Manhandla_Draw_ret

  .bud_chr
  db $00, $02, $04, $06, $04, $06
  .bud_prop
  db $BD, $BD, $3D, $3D, $7D, $7D ; $3D=SP6 prio3 NT1, $7D=H-flip, $BD=V-flip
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
    LDA.w SprDefl, X : PHA
    LDA.w SprHealth, X : STA.b $0D
    JSL Sprite_CheckDamageFromPlayer
    PLA : AND.b #$04 : BNE .armored_hit
      ; Bloated stun phase: sword deals full damage!
      LDA.w SprHealth, X : BEQ .die : BMI .die
      CMP.b $0D : BEQ .skip_combat
        LDA.b #$14 : STA.w SprDeath, X
        LDA.b #$21 : JSL SpriteSFX_QueueSFX2WithPan
        BRA .skip_combat

    .armored_hit
    LDA.b $0D : STA.w SprHealth, X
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
    LDA.w SprDefl, X : PHA
    LDA.w SprHealth, X : STA.b $0D
    JSL Sprite_CheckDamageFromPlayer
    PLA : AND.b #$04 : BNE .shell_hit
      ; Vulnerable puff: check HP
      LDA.w SprHealth, X : BEQ .die : BMI .die
      CMP.b $0D : BEQ .skip_combat
        LDA.b #$14 : STA.w SprDeath, X
        LDA.b #$21 : JSL SpriteSFX_QueueSFX2WithPan
        BRA .skip_combat

    .shell_hit
    LDA.b $0D : STA.w SprHealth, X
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
    LDA.w SprHealth, X : STA.b $0D
    JSL Sprite_CheckDamageFromPlayer
    LDA.w SprHealth, X : BEQ .go_die : BMI .go_die
    CMP.b $0D : BEQ +
      LDA.b #$14 : STA.w SprDeath, X
      LDA.b #$21 : JSL SpriteSFX_QueueSFX2WithPan
    +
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

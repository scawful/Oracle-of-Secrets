; ==============================================================================
; Sprites/NPCs/garo.asm — Desert Garo Watchman ($57 OW $36) & Garo Mask Sequence
; ==============================================================================
; Replaces the placeholder vanilla $57 Desert Statue in LW OW $36 (Goron Desert
; SE Ruined Desert Dojo Terrace) with a true cloaked Desert Garo sprite (Herowho
; Garo Master Palette 4 remapped cleanly onto Light World Universal SP-4, attr
; $29 / $69 H-flip, 0 CGRAM writes, auto Day/Night tinted) and an interactive
; blink -> challenge -> 3-hit sparring duel -> kneel -> Song of Healing sequence
; granting GaroMaskOwned ($7EF3AF).
;
; Hardware & Bank Ownership Contract:
;   - Bank $35 tail ($35F800+, Sprites/all_sprites.asm): thin entry gateways only
;               (Garo_Prep, Garo_Healing, Garo_DrawHook).
;   - Bank $6B: exclusive slice $6B9000..$6B9FFF (code + 1,024 B 4BPP art);
;               0 bytes in Bank $2B, Bank $63, Bank $31, or Bank $32.
;   - VRAM    : 1,024 B (8 x 16x16 blocks) streamed in 4 x 256 B NMI stages
;               into OBJ Page 1 Slot 0 bottom ($5200-$53FF, CHR $20-$3F) via
;               NmiArbiter_TrySpend. Zero clash with Epona ($5000-$51FF),
;               GoronCast (Slot 1 $5400-$57FF + SP-6), KalyxoGoron/Vulture/
;               Geldman (Slot 2 $5800-$5BFF), or Goriya/PunchGoron/NightPoe
;               (Slot 3 $5C00-$5FFF + SP-5).
;   - Palette : Light World Universal OAM Palette 4 (LW SP-4, $1BD272).
;   - Vanilla : Every sprite $57 outside LW OW $36 keeps 100% original prep,
;               draw, and collision behavior untouched.
; ==============================================================================

if !DISABLE_MASKS == 0

!GARO_NMI_UPLOAD = 1

pushpc
; @hook Garo_Healing kind=jsl target=Garo_Healing
; @source usdasm/bank_05.asm:Sprite_57_DesertStatue ($059573)
; Drawing and Sprite_CheckIfActive_Bank05 have already run.
assert read4($059573) == $06F12922, "Garo contact hook moved"
org $059573
  JSL Garo_Healing
assert pc() == $059577, "Garo contact hook exceeds four bytes"

; @hook Garo_DrawHook kind=jml target=Garo_DrawHook
; @source usdasm/bank_05.asm:Sprite_57_DesertStatue_Draw ($059626-$05962A)
; Intercepts drawing ONLY for the OW $36 Garo; other $57 statues draw normally.
assert read4($059626) == $C90DF0BD && read1($05962A) == $01, "Garo draw entry moved"
assert read1($059594) == $60, "Garo Bank $05 RTS trampoline moved"
org $059626
  JML Garo_DrawHook
  NOP
assert pc() == $05962B, "Garo draw hook exceeds five bytes"

; @hook Garo_Prep kind=jsl target=Garo_Prep
; @source usdasm/bank_06.asm:SpritePrep_DesertStatue ($068F4D)
; Hide completed Garo before its first draw after loading the area.
assert read3($068F4D) == $0B6AAD, "Garo prep load moved"
assert read3($068F50) == $0D909D, "Garo prep store moved"
org $068F4D
  JSL Garo_Prep
  NOP #2
assert pc() == $068F53, "Garo prep hook exceeds six bytes"
pullpc

Garo_Prep:
{
  PHB : PHK : PLB
  JSR Garo_IsMinesNPC : BCC .original
  JSL GaroDuel_Prep
  .original
  PLB
  ; Reproduce both overwritten instructions for all sprite $57 instances.
  LDA.w $0B6A : STA.w $0D90, X
  RTL
}

Garo_DrawHook:
{
  PHB : PHK : PLB
  JSR Garo_IsMinesNPC : BCS .garo
    PLB
    LDA.w $0DF0, X : CMP.b #$01
    JML $05962B
  .garo
  JSL GaroDuel_Draw
  PLB
  JML $059594 ; Bank $05 RTS -> returns cleanly to $059570
}

Garo_Healing:
{
  PHB : PHK : PLB
  JSR Garo_IsMinesNPC : BCS .garo
    PLB
    JML Sprite_CheckDamageToPlayerSameLayer

  .garo
  ; Prevent vanilla $02F0 Book of Mudora statue chase on OW $36.
  LDA.b #$80 : STA.w SprAction, X
  JSL GaroDuel_Tick
  PLB
  CLC
  RTL
}

; C=1 for the Garo Watchman's two homes: the original OW $36 dojo, and the
; Garo valley on the lower physical page ($BA) of tall special parent $B2
; (decisions.org 2026-12-05; world Y >= $0E00). Other $57 statues stay vanilla.
Garo_IsMinesNPC:
{
  LDA.b $1B : BNE .no
  LDA.b $8B : BNE .no
  LDA.b $8A : CMP.b #$36 : BEQ .yes
  CMP.b #$B2 : BNE .no
  LDA.w SprYH, X : CMP.b #$0E : BCC .no
.yes
  SEC
  RTS
  .no
  CLC
  RTS
}

; ------------------------------------------------------------------------------
; Bank $6B Desert Garo Watchman: NMI Streamer, Multi-Pose Renderer, 3-Hit Duel
; State Machine & 1,024 B 4BPP Art ($6B9000..$6B9FFF, after Ferryman <= $6B9000;
; zero Bank $2B, $31, $32, or $63 bytes).
;
; LoROM Bank $6B does NOT mirror LowRAM/IO: all code runs with DBR = $00 and
; accesses Bank $6B ROM tables with 24-bit LDA.l addressing.
; ------------------------------------------------------------------------------
pushpc
assert Ferryman_Bank6B_End <= $6B9000, "Ferryman overran Garo Bank $6B slice ($6B9000)"
org $6B9000 ; @manifest-org-bank=$6B

!GaroDuel_MaxHits         = 3
!GaroDuel_BlinkFrames     = $10
!GaroDuel_HitIFrames      = $18

; Duel rhythm timings (frames)
!GaroDuel_StalkFrames     = 44
!GaroDuel_TelegraphFrames = 16
!GaroDuel_LungeFrames     = 14
!GaroDuel_RecoverFrames   = 18

; Ruined Desert Dojo Terrace bounds on OW $36 (aligned with @goron-overworld
; walkable plateau x=43..52, y=41..47; Spot 0/1/2 match native EF8/EE8 suite).
!Garo_Spot0X              = $0EF8
!Garo_Spot0Y              = $0EE8
!Garo_Spot1X              = $0ED8
!Garo_Spot1Y              = $0EC8
!Garo_Spot2X              = $0F18
!Garo_Spot2Y              = $0EC8
!Garo_Hit1X               = $0EE0
!Garo_Hit1Y               = $0ED8
!Garo_Hit2X               = $0F10
!Garo_Hit2Y               = $0EC8
!Garo_ArenaMinX           = $0EC0
!Garo_ArenaMaxX           = $0F38
!Garo_ArenaMinY           = $0EB0
!Garo_ArenaMaxY           = $0EF0

; Garo valley (lower $B2 page): the same arena shape, translated so its corner
; ($0EC0,$0EB0) lands at world ($0550,$0F38) = parent-local (336,824), on the
; flat court east of the Spiked Roll gate. Native valley placement goes at
; world ($0580,$0F48) = parent-local (384,840), tile (24,52).
!GaroValley_DX            = (($10000+$0550-$0EC0)&$FFFF) ; -$0970
!GaroValley_DY            = ($0F38-$0EB0)                 ; +$0088
!GaroSpot_0               = 0
!GaroSpot_1               = 1
!GaroSpot_2               = 2
!GaroSpot_Hit1            = 3
!GaroSpot_Hit2            = 4

; Valley roles (decisions.org 2026-12-05, Garo A). The $57 within 16 px of the
; native Watchman spot is the Watchman; every other valley $57 is a cloaked
; scout, A west of the Watchman and B east. SprSubtype holds the role
; (0 Watchman, 1 scout A, 2 scout B), so the scout's RedRock bit is subtype << 2.
; The Watchman stays hidden until both scouts are down.
!GaroValley_WatchX        = $0580
!GaroValley_WatchY        = $0F48
!GaroScout_MaxHits        = 2
!GaroScout_AmbushRange    = 40
!GaroScout_LensRange      = 80 ; Lens shows a scout from here (ambush stays 40)

; Garo 4BPP tile IDs in OBJ Page 1 Slot 0 bottom ($5200-$53FF, LW Global SP-4)
!GaroChr_HeadDown         = $20
!GaroChr_HeadSide         = $22
!GaroChr_HeadUp           = $24
!GaroChr_BodyDown         = $26
!GaroChr_BodySide         = $28
!GaroChr_BodyUp           = $2A
!GaroChr_BodyLunge        = $2C
!GaroChr_FlameVanish      = $2E
!GaroProp_Base            = $21 ; prio=2 ($20) | OBJ page 1 ($01); pal ORed in
!GaroPal_Sp4              = $08 ; LW Global SP-4 (pal 4 << 1)

; Message IDs. Challenge, Defeated and ScoutAmbush carry the Act II story batch
; v2 text (scawful 2026-12-06, decisions.org). NeedDuel and Healed stay on the
; safe placeholder $0165 (no approved text yet).
!GaroMsg_ScoutAmbush      = $0277 ; GARO1: first scout to show itself this visit
!GaroMsg_Challenge        = $0278 ; GARO2: Watchman appears
!GaroMsg_NeedDuel         = $0165
!GaroMsg_Defeated         = $0279 ; GARO3: Watchman beaten
!GaroMsg_Healed           = $0165

; ------------------------------------------------------------------------------
; GaroDuel_IsCompleted: Carry set if Garo Mask is owned or completion latched.
; ------------------------------------------------------------------------------
GaroDuel_IsCompleted:
{
  LDA.l GaroMaskOwned : BNE .yes
  LDA.l GaroQuestFlags : AND.b #!GaroQuest_Complete : BNE .yes
  CLC
  RTL
.yes
  SEC
  RTL
}

; ------------------------------------------------------------------------------
; GaroDuel_EnsureVram: Arm 4-stage 256 B NMI upload into VRAM $5200-$53FF once
; per OW $36 load. Requires DBR=$00, M=8, X=8. Preserves X.
; ------------------------------------------------------------------------------
GaroDuel_EnsureVram:
{
  LDA.l Garo_VramState : BEQ .need
  LDA.b $8A : CMP.l Garo_LastArea : BNE .need
  LDA.b $1B : CMP.l Garo_LastInd : BNE .need
  RTS
.need
  LDA.b $8A : STA.l Garo_LastArea
  LDA.b $1B : STA.l Garo_LastInd
  LDA.b #$80 : STA.l Garo_VramState
  RTS
}

; ------------------------------------------------------------------------------
; Garo_NmiUpload: 4-stage 256 B/f NMI VRAM streamer -> $5200-$53FF (CHR $20-$3F).
; Chained from DekuBaba_NmiUpload right before NmiArbiter_RunSlot1.
; Entry: M=8, X=16, DBR=$00; DMA0=$1801, VMAIN=$80. Peak DMA <= 256 B/frame.
; Exit : A, X, Y, P, DBR preserved; $4304=$7E, $4302=$0ADC restored cleanly.
; ------------------------------------------------------------------------------
Garo_NmiUpload:
{
  PHP : PHA
  LDA.l Garo_VramState : BPL .fast_exit

  ; Upload only during active gameplay modules ($07 Indoors, $09 OW, $0B Special OW).
  LDA.b $10 : CMP.b #$07 : BEQ .mod_ok
  CMP.b #$09 : BEQ .mod_ok
  CMP.b #$0B : BEQ .mod_ok
.fast_exit
  PLA : PLP
  if defined("SEA_URCHIN_D4_NMI_UPLOAD")
    JML SeaUrchin_D4_NmiUpload
  elseif defined("NMI_ARBITER_DEFINED")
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
  REP #$20
  LDA.l Garo_VramState : AND.w #$0003
  XBA                                    ; s << 8 ($0000, $0100, $0200, $0300)
  PHA
  LSR A                                  ; s << 7 ($0000, $0080, $0100, $0180)
  CLC : ADC.w #$5200 : STA.w $2116       ; VRAM word addr $5200..$5380
  PLA : CLC : ADC.w #GaroNpc_GfxStart&$FFFF : STA.w $4302
  LDA.w #$0100 : STA.w $4305             ; 256 bytes
  SEP #$20
  LDA.b #GaroNpc_GfxStart>>16 : STA.w $4304
  LDA.b #$01 : STA.w $420B

  LDA.l Garo_VramState : INC A
  CMP.b #$84 : BCC +
    LDA.b #$01                           ; Stage 3 complete -> live!
  +
  STA.l Garo_VramState

if defined("NMI_CUSTOM_DMA_WRAM_DEFINED")
  LDA.b #$01 : STA.l Nmi_CustomDmaUsed
endif
  LDA.b #$7E : STA.w $4304
  REP #$20
  LDA.w $0ADC : STA.w $4302
  SEP #$20
  PLA : PLP
  if defined("SEA_URCHIN_D4_NMI_UPLOAD")
    JML SeaUrchin_D4_NmiUpload
  elseif defined("NMI_ARBITER_DEFINED")
    JML NmiArbiter_RunSlot1
  else
    RTL
  endif
}

; ------------------------------------------------------------------------------
; GaroDuel_Prep: Called from Garo_Prep on LW OW $36 (M=8, X=8, X=slot).
; ------------------------------------------------------------------------------
GaroDuel_Prep:
{
  PHP : PHB
  LDA.b #$00 : PHA : PLB
  SEP #$30

  JSR GaroValley_AssignRole
  LDA.w SprSubtype, X : BEQ .watchman
    JSR GaroScout_Prep
    PLB : PLP : RTL

.watchman
  JSL GaroDuel_IsCompleted : BCC .active
    STZ.w SprState, X
    PLB : PLP : RTL

.active
  LDA.b #$00
  STA.l GaroDuel_Hits
  STA.l GaroDuel_Timer
  STA.l GaroDuel_IFrames
  STA.l GaroDuel_AnimTick
  STA.l GaroDuel_SubPhase
  STA.l GaroDuel_Facing
  STA.w SprTimerE, X
  STA.w SprMiscE, X
  LDA.b $8A : STA.l GaroDuel_AreaStamp
  LDA.b #$40 : STA.w SprHealth, X
  LDA.b #$01 : STA.w SprBump, X          ; lunge contact: class 1 = 1/2 heart in every mail

  ; Allocate 6 OAM slots ($05 + 1 = 6: head, body, optional flame, shadow)
  ; while keeping bit 7 Harmless NPC set so ShowSolicitedMessage ($05E1A7) works.
  ; Enable shadow bit $10 and default impervious bit $40 until duel starts.
  LDA.b #$85 : STA.w SprNbrOAM, X
  LDA.w SprGfxProps, X : ORA.b #$50 : STA.w SprGfxProps, X
  LDA.w SprDefl, X : AND.b #$7F : STA.w SprDefl, X

  JSR GaroDuel_EnsureVram

  ; Resume from persistent milestone if returning to OW $36
  LDA.l GaroQuestFlags
  BIT.b #!GaroQuest_DuelWon : BNE .prep_defeated
  BIT.b #!GaroQuest_Talked  : BNE .prep_spot2
  AND.b #!GaroQuest_BlinkMask
  CMP.b #$02 : BEQ .prep_spot2
  CMP.b #$01 : BEQ .prep_spot1

  ; Blink 0 -> Spot 0 (keep native placement EF8/EE8)
  LDA.b #$00 : STA.l GaroDuel_State
  BRA .done

.prep_spot1
  LDA.b #!GaroSpot_1 : JSR GaroDuel_PlaceSpot
  LDA.b #$02 : STA.l GaroDuel_State
  BRA .done

.prep_spot2
  LDA.b #!GaroSpot_2 : JSR GaroDuel_PlaceSpot
  LDA.b #$04 : STA.l GaroDuel_State
  BRA .done

.prep_defeated
  LDA.b #!GaroSpot_0 : JSR GaroDuel_PlaceSpot
  LDA.b #$06 : STA.l GaroDuel_State

.done
  PLB : PLP
  RTL
}

; ------------------------------------------------------------------------------
; GaroDuel_Emit16x16: Emit one 16x16 OAM sprite with true 9-bit X & Y clipping.
; In:  DBR=$00, M=8, X=8; DP $00..$01=screen X, $02..$03=screen Y;
;      $0A=signed X offset, $0B=signed Y offset, $0C=CHR, $0D=attr, Y=OAM off.
; Out: Y += 4; preserves X and DP $00..$05.
; ------------------------------------------------------------------------------
GaroDuel_Emit16x16:
{
  ; Sign-extend $0A (X offset) into 16-bit $06..$07
  LDA.b $0A : STA.b $06
  ASL A : LDA.b #$00 : BCC + : DEC A : +
  STA.b $07
  REP #$20
  LDA.b $00 : CLC : ADC.b $06
  STA.b ($90), Y                         ; low X
  AND.w #$0100 : STA.b $0E               ; $0F = X MSB (0 or 1)
  SEP #$20

  ; Sign-extend $0B (Y offset) into 16-bit $06..$07
  LDA.b $0B : STA.b $06
  ASL A : LDA.b #$00 : BCC + : DEC A : +
  STA.b $07
  INY
  REP #$20
  LDA.b $02 : CLC : ADC.b $06
  STA.b ($90), Y                         ; low Y
  CLC : ADC.w #$0010 : CMP.w #$0100
  SEP #$20
  BCC .y_ok
    LDA.b #$F0 : STA.b ($90), Y          ; clip offscreen vertically
    STZ.b $0F
.y_ok
  INY
  LDA.b $0C : STA.b ($90), Y             ; CHR
  INY
  LDA.b $0D : STA.b ($90), Y             ; properties

  PHY
  TYA : LSR #2 : TAY
  LDA.b #$02 : ORA.b $0F : STA.b ($92), Y ; 16x16 size | X-MSB
  PLY
  INY
  RTS
}

; ------------------------------------------------------------------------------
; GaroDuel_Draw: Multi-pose cloaked Desert Garo renderer (LW Global SP-4).
; Entry: M=8, X=8, X=sprite slot. Preserves X, P, caller DBR.
; ------------------------------------------------------------------------------
GaroDuel_Draw:
{
  PHP : PHB
  LDA.b #$00 : PHA : PLB
  SEP #$30

  LDA.w SprSubtype, X : BEQ .watchman
    JSR GaroScout_Draw
    JMP .exit
.watchman
  JSR GaroValley_WatchmanHidden : BCC .not_hidden
    JMP .exit
.not_hidden
  JSL GaroDuel_IsCompleted : BCC .alive
    JMP .exit
.alive
  JSR GaroDuel_EnsureVram
  LDA.l Garo_VramState : CMP.b #$01 : BEQ .vram_live
    JMP .exit
.vram_live
  ; Clip offscreen BEFORE allocating OAM!
  JSL Sprite_PrepOamCoord : BCC .on_screen
    JMP .exit
.on_screen
  JSL Sprite_OAM_AllocateDeferToPlayer

  ; Compute palette byte ($08) = LW SP-4 ($08), cycling cleanly on duel hit flash
  LDA.l GaroDuel_IFrames : BEQ .no_flash
    AND.b #$06 : EOR.b #!GaroPal_Sp4 : BRA .pal_ok
.no_flash
  LDA.b #!GaroPal_Sp4
.pal_ok
  ORA.b #!GaroProp_Base : STA.b $08      ; $08 = base attr ($29 normal, flash safe)

  LDY.b #$00

  ; States 1 & 3: Blink vanish/materialize -> blazing H-flipping Flame Burst!
  LDA.l GaroDuel_State
  CMP.b #$01 : BEQ .draw_flame_blink
  CMP.b #$03 : BEQ .draw_flame_blink
  CMP.b #$06 : BNE .draw_standing
    JMP .draw_kneel

.draw_flame_blink
  ; Show emerging head on final 5 frames of materialize
  LDA.l GaroDuel_Timer : CMP.b #$05 : BCS .flame_only
    LDA.b #$00 : STA.b $0A
    LDA.b #$F9 : STA.b $0B               ; Y - 7
    LDA.b #!GaroChr_HeadDown : STA.b $0C
    LDA.b $08 : STA.b $0D
    JSR GaroDuel_Emit16x16
.flame_only
  LDA.b #$00 : STA.b $0A
  LDA.b #$FE : STA.b $0B                 ; Y - 2 centered flame
  LDA.b #!GaroChr_FlameVanish : STA.b $0C
  LDA.l GaroDuel_AnimTick : AND.b #$02 : BEQ .fl_noflip
    LDA.b $08 : ORA.b #$40 : BRA .fl_attr
.fl_noflip
  LDA.b $08
.fl_attr
  STA.b $0D
  JSR GaroDuel_Emit16x16
  JMP .exit                              ; no solid shadow while pure flame

.draw_kneel
  ; State 6: Humble warrior kneel — Head lowered +4px over Front Cloak ($26)
  LDA.b #$00 : STA.b $0A
  LDA.b #$FD : STA.b $0B                 ; Y - 3 (head lowered +4px)
  LDA.b #!GaroChr_HeadDown : STA.b $0C
  LDA.b $08 : STA.b $0D
  JSR GaroDuel_Emit16x16

  LDA.b #$00 : STA.b $0A
  LDA.b #$01 : STA.b $0B                 ; Y + 1 (body grounded)
  LDA.b #!GaroChr_BodyDown : STA.b $0C
  LDA.b $08 : STA.b $0D
  JSR GaroDuel_Emit16x16
  JSL Sprite_DrawShadow
  JMP .exit

.draw_standing
  ; Optional trailing flame burst right after taking a hit in the duel
  LDA.l GaroDuel_IFrames : CMP.b #$10 : BCC .no_hit_flame
    LDA.b #$00 : STA.b $0A
    LDA.b #$FC : STA.b $0B
    LDA.b #!GaroChr_FlameVanish : STA.b $0C
    LDA.l GaroDuel_AnimTick : AND.b #$02 : BEQ +
      LDA.b $08 : ORA.b #$40 : BRA ++
    +
    LDA.b $08
    ++
    STA.b $0D
    JSR GaroDuel_Emit16x16
.no_hit_flame

  ; Select head/body CHR + H-flip from GaroDuel_Facing (0=D, 1=U, 2=L, 3=R)
  PHX
  LDA.l GaroDuel_Facing : AND.b #$03 : TAX
  LDA.l GaroDuel_HeadChrTable, X : STA.b $0C
  LDA.l GaroDuel_FlipTable, X : ORA.b $08 : STA.b $0D
  PLX

  ; Subtle vertical bob: crouch -2px during Duel Telegraph (SubPhase=1),
  ; else 1px idle breathe every 32 frames.
  LDA.l GaroDuel_State : CMP.b #$05 : BNE .idle_bob
    LDA.l GaroDuel_SubPhase : CMP.b #$01 : BNE .duel_stride_bob
      LDA.b #$FB : BRA .head_y_ok        ; Telegraph crouch: Head Y = -5 (+2px lower)
.duel_stride_bob
    LDA.l GaroDuel_AnimTick : AND.b #$04 : BEQ .base_head_y
      LDA.b #$F8 : BRA .head_y_ok        ; active stride bob
.idle_bob
  LDA.l GaroDuel_AnimTick : AND.b #$20 : BEQ .base_head_y
    LDA.b #$FA : BRA .head_y_ok          ; slow calm breathing (-6)
.base_head_y
  LDA.b #$F9
.head_y_ok
  STA.b $0B
  LDA.b #$00 : STA.b $0A
  JSR GaroDuel_Emit16x16                 ; OAM 0: Head (draws on top of body!)

  ; Body piece: flared battle cloak ($2C) during Duel Telegraph/Lunge (SubPhase 1/2),
  ; else directional cloak ($26/$2A/$28) with H-flip walk toggle for Down/Up.
  PHX
  LDA.l GaroDuel_Facing : AND.b #$03 : TAX
  LDA.l GaroDuel_BodyChrTable, X : STA.b $0C
  LDA.l GaroDuel_FlipTable, X : ORA.b $08 : STA.b $0D
  LDA.l GaroDuel_State : CMP.b #$05 : BNE .body_ready
    LDA.l GaroDuel_SubPhase : BEQ .body_walk_flip
    CMP.b #$03 : BEQ .body_ready
      ; SubPhase 1 (Telegraph) or 2 (Lunge): flared battle cloak when vertical,
      ; side lunge stays dynamic side cloak ($28)
      CPX.b #$02 : BCS .body_ready
      LDA.b #!GaroChr_BodyLunge : STA.b $0C
      BRA .body_ready
.body_walk_flip
    ; Alternate H-flip on Down/Up stride every 8 frames
    CPX.b #$02 : BCS .body_ready
    LDA.l GaroDuel_AnimTick : AND.b #$08 : BEQ .body_ready
      LDA.b $0D : EOR.b #$40 : STA.b $0D
.body_ready
  PLX
  LDA.b #$00 : STA.b $0A
  LDA.b #$01 : STA.b $0B                 ; Body Y = +1 (tucks cleanly under hood)
  JSR GaroDuel_Emit16x16                 ; OAM 1: Body

  JSL Sprite_DrawShadow

.exit
  PLB : PLP
  RTL
}

GaroDuel_HeadChrTable:
  db !GaroChr_HeadDown, !GaroChr_HeadUp, !GaroChr_HeadSide, !GaroChr_HeadSide
GaroDuel_BodyChrTable:
  db !GaroChr_BodyDown, !GaroChr_BodyUp, !GaroChr_BodySide, !GaroChr_BodySide
GaroDuel_FlipTable:
  db $00, $00, $40, $00                  ; 0=D, 1=U, 2=L (H-flip), 3=R

; ------------------------------------------------------------------------------
; Writes sprite 16-bit X -> $00..$01, Y -> $02..$03; returns abs(dX) in $04..$05,
; abs(dY) in $06..$07, and max(|dX|,|dY|) in 16-bit $08..$09. Requires DBR=$00, M/X=8.
; ------------------------------------------------------------------------------
GaroDuel_CalcDistances:
{
  LDA.w SprX, X  : STA.b $00
  LDA.w SprXH, X : STA.b $01
  LDA.w SprY, X  : STA.b $02
  LDA.w SprYH, X : STA.b $03
  REP #$20
  LDA.b $22 : SEC : SBC.b $00 : BPL + : EOR.w #$FFFF : INC : +
  STA.b $04
  LDA.b $20 : SEC : SBC.b $02 : BPL + : EOR.w #$FFFF : INC : +
  STA.b $06
  CMP.b $04 : BCS + : LDA.b $04 : +
  STA.b $08
  SEP #$20
  RTS
}

; ------------------------------------------------------------------------------
; GaroDuel_UpdateFacing: Face toward Link (0=Down, 1=Up, 2=Left, 3=Right).
; Requires DBR=$00, M/X=8. Preserves X.
; ------------------------------------------------------------------------------
GaroDuel_UpdateFacing:
{
  JSR GaroDuel_FacingToLink
  STA.l GaroDuel_Facing
  RTS
}

; A = facing toward Link (0=Down, 1=Up, 2=Left, 3=Right). Clobbers $00-$09.
GaroDuel_FacingToLink:
{
  JSR GaroDuel_CalcDistances
  REP #$20
  LDA.b $04 : CMP.b $06 : BCC .vertical
    ; Horizontal dominant: Right if LinkX >= GaroX else Left
    LDA.b $22 : CMP.b $00 : BCC .face_left
      SEP #$20 : LDA.b #$03 : RTS
.face_left
    SEP #$20 : LDA.b #$02 : RTS
.vertical
  LDA.b $20 : CMP.b $02 : BCC .face_up
    SEP #$20 : LDA.b #$00 : RTS
.face_up
  SEP #$20 : LDA.b #$01 : RTS
}

; ------------------------------------------------------------------------------
; Returns C=1 when Link casts fresh Song of Healing within 48px on floor $EE.
; Preserves existing garo.asm / garo_acquisition.py exact Ocarina contract.
; ------------------------------------------------------------------------------
GaroDuel_CheckHealingSong:
{
  LDA.b $10 : CMP.b #$09 : BNE .no
  LDA.w SprFloor, X : CMP.b $EE : BNE .no
  LDA.w $02B2 : CMP.b #$03 : BEQ .no      ; Wolf cannot perform Healing
if !DISABLE_ITEMS == 0
  JSL ItemBindings_EffectiveItem        ; item driving this cast on X or Y
else
  LDA.w $0202
endif
  CMP.b #$0D : BNE .no
  LDA.w $0304 : CMP.b #$08 : BNE .no      ; effective flute action
  LDA.w CurrentSong : CMP.b #$01 : BNE .no
  LDA.b SongFlag : CMP.b #$01 : BNE .no
  LDA.b $3A : AND.b #$40 : BEQ .no        ; active flute pose
  LDA.w $03F0 : CMP.b #$80 : BNE .no      ; fresh cast frame

  JSR GaroDuel_CalcDistances
  REP #$20
  LDA.b $08 : CMP.w #$0030                ; <= 47px (matches +/-$30 box)
  SEP #$20
  BCC .yes
.no
  CLC
  RTS
.yes
  SEC
  RTS
}

GaroDuel_SpawnPoof:
{
  PHX
  JSL Sprite_SpawnPoofGarnish
  PLX
  LDA.b #$21 : STA.w $012E                ; brief flame-vanish sound
  RTS
}

; ------------------------------------------------------------------------------
; GaroDuel_StepTowardLink: Move Garo 1px toward Link clamped to dojo plateau.
; Requires DBR=$00, M/X=8. Preserves X.
; ------------------------------------------------------------------------------
GaroDuel_StepTowardLink:
{
  JSR GaroDuel_CalcDistances
  REP #$20
  LDA.b $22 : CMP.b $00 : BEQ .step_y : BCC .move_left
    JSR GaroDuel_LocalX : CMP.w #!Garo_ArenaMaxX : BCS .step_y
    INC.b $00 : BRA .step_y
.move_left
  JSR GaroDuel_LocalX : CMP.w #!Garo_ArenaMinX : BCC .step_y
  BEQ .step_y
    DEC.b $00
.step_y
  LDA.b $20 : CMP.b $02 : BEQ .commit_pos : BCC .move_up
    JSR GaroDuel_LocalY : CMP.w #!Garo_ArenaMaxY : BCS .commit_pos
    INC.b $02 : BRA .commit_pos
.move_up
  JSR GaroDuel_LocalY : CMP.w #!Garo_ArenaMinY : BCC .commit_pos
  BEQ .commit_pos
    DEC.b $02
.commit_pos
  SEP #$20
  LDA.b $00 : STA.w SprX, X : LDA.b $01 : STA.w SprXH, X
  LDA.b $02 : STA.w SprY, X : LDA.b $03 : STA.w SprYH, X
  RTS
}

; ------------------------------------------------------------------------------
; Area translation. The duel is authored in OW $36 dojo coordinates; in the Garo
; valley ($8A = $B2) every position is shifted by (!GaroValley_DX, !GaroValley_DY).
; GaroDuel_LocalX/Y: M=16 in/out; return $00 / $02 mapped back to $36 space.
; ------------------------------------------------------------------------------
GaroDuel_LocalX:
{
  LDA.b $8A : AND.w #$00FF : CMP.w #$00B2 : BNE .same
    LDA.b $00 : SEC : SBC.w #!GaroValley_DX
    RTS
.same
  LDA.b $00
  RTS
}

GaroDuel_LocalY:
{
  LDA.b $8A : AND.w #$00FF : CMP.w #$00B2 : BNE .same
    LDA.b $02 : SEC : SBC.w #!GaroValley_DY
    RTS
.same
  LDA.b $02
  RTS
}

; A = !GaroSpot_* index (0..4), X = sprite slot. M=8, X=8, DBR=$00.
; Moves the Garo to that spot in the current area. Clobbers $00-$03. Preserves X.
GaroDuel_PlaceSpot:
{
  PHX
  ASL #2 : TAX
  REP #$20
  LDA.l GaroDuel_SpotTable+0, X : STA.b $00
  LDA.l GaroDuel_SpotTable+2, X : STA.b $02
  LDA.b $8A : AND.w #$00FF : CMP.w #$00B2 : BNE .same
    LDA.b $00 : CLC : ADC.w #!GaroValley_DX : STA.b $00
    LDA.b $02 : CLC : ADC.w #!GaroValley_DY : STA.b $02
.same
  SEP #$20
  PLX
  LDA.b $00 : STA.w SprX, X : LDA.b $01 : STA.w SprXH, X
  LDA.b $02 : STA.w SprY, X : LDA.b $03 : STA.w SprYH, X
  RTS
}

GaroDuel_SpotTable:
  dw !Garo_Spot0X, !Garo_Spot0Y
  dw !Garo_Spot1X, !Garo_Spot1Y
  dw !Garo_Spot2X, !Garo_Spot2Y
  dw !Garo_Hit1X,  !Garo_Hit1Y
  dw !Garo_Hit2X,  !Garo_Hit2Y

; Lunge contact: 1/2 heart (SprBump class 1) when the lunging Garo overlaps
; Link's body and Link is not already recoiling or invulnerable.
; Expects $00/$02 = Garo position (GaroDuel_StepTowardLink output). M=8, X=8.
GaroDuel_LungeContact:
{
  LDA.b $46 : ORA.w $037B : BNE .done
  LDA.b $4D : BNE .done                  ; Link already in a recoil/aux state
  REP #$20
  LDA.b $22 : SEC : SBC.b $00 : CLC : ADC.w #12 : CMP.w #24 : BCS .miss
  LDA.b $20 : SEC : SBC.b $02 : CLC : ADC.w #12 : CMP.w #24
.miss
  SEP #$20
  BCS .done
  JSL Sprite_AttemptDamageToPlayerPlusRecoil
.done
  RTS
}

; ------------------------------------------------------------------------------
; Garo valley roles and scouts (all M=8, X=8, DBR=$00, X = slot; preserve X).
; ------------------------------------------------------------------------------
; C=1 in the Garo valley. Garo_IsMinesNPC already limits $B2 to the lower page.
GaroValley_IsHere:
{
  LDA.b $8A : CMP.b #$B2 : BNE .no
  SEC
  RTS
.no
  CLC
  RTS
}

; C=1 while the valley Watchman waits for both scouts to fall.
GaroValley_WatchmanHidden:
{
  JSR GaroValley_IsHere : BCC .done
  LDA.l RedRockQuestFlags
  AND.b #(!RedRock_ScoutA|!RedRock_ScoutB)
  CMP.b #(!RedRock_ScoutA|!RedRock_ScoutB) : BEQ .shown
  SEC
  RTS
.shown
  CLC
.done
  RTS
}

; SprSubtype = 0 outside the valley and for the Watchman; 1/2 for scouts A/B.
GaroValley_AssignRole:
{
  STZ.w SprSubtype, X
  JSR GaroValley_IsHere : BCC .done
  JSR GaroDuel_CalcDistances             ; $00/$02 = sprite position
  REP #$20
  LDA.b $00 : SEC : SBC.w #!GaroValley_WatchX : CLC : ADC.w #16 : CMP.w #32 : BCS .scout
  LDA.b $02 : SEC : SBC.w #!GaroValley_WatchY : CLC : ADC.w #16 : CMP.w #32 : BCS .scout
  SEP #$20
  RTS
.scout
  LDA.b $00 : CMP.w #!GaroValley_WatchX
  SEP #$20
  LDA.b #$01 : BCC .store                ; west of the Watchman = scout A
    INC A                                ; east = scout B
.store
  STA.w SprSubtype, X
.done
  RTS
}

GaroScout_Prep:
{
  LDA.w SprSubtype, X : ASL #2 : AND.l RedRockQuestFlags : BEQ .alive
    STZ.w SprState, X                    ; this scout is already down
    RTS
.alive
  STZ.w SprMiscB, X                      ; hits taken
  STZ.w SprMiscD, X                      ; pause / i-frame counter
  STZ.w SprMiscG, X                      ; 0 = cloaked, 1 = attacking
  STZ.w SprMiscE, X                      ; facing
  LDA.b #$40 : STA.w SprHealth, X
  LDA.b #$01 : STA.w SprBump, X          ; class 1 = 1/2 heart in every mail
  LDA.b #$85 : STA.w SprNbrOAM, X
  LDA.w SprGfxProps, X : ORA.b #$50 : STA.w SprGfxProps, X ; impervious while cloaked
  LDA.w SprDefl, X : AND.b #$7F : STA.w SprDefl, X
  JSR GaroDuel_EnsureVram
  RTS
}

; Cloaked until Link comes within !GaroScout_AmbushRange or the Lens finds it;
; then stalks Link, hits for 1/2 heart on contact, and falls after two hits.
GaroScout_Tick:
{
  LDA.b $10 : CMP.b #$09 : BNE .rts
  LDA.w SprFloor, X : CMP.b $EE : BNE .rts
  JSR GaroDuel_FacingToLink : STA.w SprMiscE, X
  LDA.w SprMiscG, X : BNE .active

  JSR GaroDuel_CalcDistances
if defined("LENS_TRUESIGHT_API")
  ; The Lens reaches twice the ambush range (decisions.org 2026-12-05).
  LDA.l Lens_Active : BEQ .no_lens
  REP #$20
  LDA.b $08 : CMP.w #!GaroScout_LensRange
  SEP #$20
  BCC .reveal
  RTS
.no_lens
endif
  REP #$20
  LDA.b $08 : CMP.w #!GaroScout_AmbushRange
  SEP #$20
  BCS .rts
.reveal
  LDA.b #$01 : STA.w SprMiscG, X
  LDA.b #$10 : STA.w SprMiscD, X         ; materialize before moving
  LDA.w SprGfxProps, X : AND.b #$BF : STA.w SprGfxProps, X
  JSR GaroDuel_SpawnPoof
  JSR GaroScout_AmbushLine
.rts
  RTS

.active
  LDA.b #$40 : STA.w SprHealth, X
  LDA.w SprMiscD, X : BEQ .ready
    DEC A : STA.w SprMiscD, X            ; hold still while flaring / recoiling
    RTS
.ready
  JSR GaroScout_CheckHit : BCS .hit
  LDA.b $1A : AND.b #$01 : BNE .rts      ; step every 2nd frame
  JSR GaroDuel_StepTowardLink
  JMP GaroDuel_LungeContact

.hit
  LDA.b #$40 : STA.w SprHealth, X
  LDA.b #$08 : STA.w $012E               ; sword strike sfx
  PHX : JSL Sprite_SpawnPoofGarnish : PLX
  LDA.w SprMiscB, X : INC A : STA.w SprMiscB, X
  CMP.b #!GaroScout_MaxHits : BCS .down
  LDA.b #!GaroDuel_HitIFrames : STA.w SprMiscD, X
  RTS
.down
  LDA.w SprSubtype, X : ASL #2
  ORA.l RedRockQuestFlags : STA.l RedRockQuestFlags
  LDA.b #$21 : STA.w $012E               ; flame-vanish
  STZ.w SprState, X
  RTS
}

; GARO1 ambush line: only the first scout to show itself on a visit speaks
; (none down yet, and no other live scout already active). M=8, X=8,
; DBR=$00, X = slot; preserves X. Uses $00.
GaroScout_AmbushLine:
{
  LDA.l RedRockQuestFlags : AND.b #(!RedRock_ScoutA|!RedRock_ScoutB) : BNE .rts
  STX.b $00
  LDY.b #$0F
.scan
  CPY.b $00 : BEQ .next
  LDA.w SprState, Y : BEQ .next
  LDA.w SprType, Y : CMP.b #$57 : BNE .next
  LDA.w SprSubtype, Y : BEQ .next
  LDA.w SprMiscG, Y : BNE .rts           ; the other scout already spoke
.next
  DEY : BPL .scan
  PHX
  LDA.b #!GaroMsg_ScoutAmbush&$FF : LDY.b #!GaroMsg_ScoutAmbush>>8
  JSL $05E219                            ; Sprite_ShowMessageUnconditional
  PLX
.rts
  RTS
}

; Same hit rules as the duel: engine damage, or a fresh sword swing in reach.
GaroScout_CheckHit:
{
  JSL Sprite_CheckDamageFromPlayer : BCS .yes
  LDA.w SprHealth, X : CMP.b #$40 : BCC .yes
  LDA.l $7EF359 : BEQ .no
  LDA.b $3C : BEQ .no
  CMP.b #$09 : BCS .no
  JSR GaroDuel_CalcDistances
  REP #$20
  LDA.b $08 : CMP.w #$001C
  SEP #$20
  BCC .yes
.no
  CLC
  RTS
.yes
  SEC
  RTS
}

GaroScout_Draw:
{
  LDA.w SprMiscG, X : BNE .visible
if defined("LENS_TRUESIGHT_API")
  JSL Lens_IsSpriteRevealed : BCS .visible
endif
  RTS
.visible
  JSR GaroDuel_EnsureVram
  LDA.l Garo_VramState : CMP.b #$01 : BNE .rts
  JSL Sprite_PrepOamCoord : BCS .rts
  JSL Sprite_OAM_AllocateDeferToPlayer
  LDA.w SprMiscD, X : AND.b #$06 : EOR.b #!GaroPal_Sp4
  ORA.b #!GaroProp_Base : STA.b $08
  LDY.b #$00

  LDA.w SprMiscE, X : AND.b #$03 : PHX : TAX
  LDA.l GaroDuel_HeadChrTable, X : STA.b $0C
  LDA.l GaroDuel_FlipTable, X : ORA.b $08 : STA.b $0D
  PLX
  STZ.b $0A
  LDA.b #$F9 : STA.b $0B
  JSR GaroDuel_Emit16x16                 ; head

  LDA.w SprMiscE, X : AND.b #$03 : PHX : TAX
  LDA.l GaroDuel_BodyChrTable, X : STA.b $0C
  LDA.l GaroDuel_FlipTable, X : ORA.b $08 : STA.b $0D
  CPX.b #$02 : BCS .body_ready           ; stride flip on Down/Up only
    LDA.b $1A : AND.b #$08 : BEQ .body_ready
    LDA.b $0D : EOR.b #$40 : STA.b $0D
.body_ready
  PLX
  STZ.b $0A
  LDA.b #$01 : STA.b $0B
  JSR GaroDuel_Emit16x16                 ; body
  JSL Sprite_DrawShadow
.rts
  RTS
}

; ------------------------------------------------------------------------------
; GaroDuel_Tick: Main state machine for OW $36 Garo Watchman encounter.
; ------------------------------------------------------------------------------
GaroDuel_Tick:
{
  PHB : LDA.b #$00 : PHA : PLB
  SEP #$30

  LDA.w SprSubtype, X : BEQ .watchman
    JSR GaroScout_Tick
    JMP .exit
.watchman
  JSR GaroValley_WatchmanHidden : BCC .not_hidden
    JMP .exit
.not_hidden
  JSL GaroDuel_IsCompleted : BCC .not_done
    STZ.w SprState, X
    JMP .exit

.not_done
  ; First frame the valley Watchman is visible: latch the reveal and flare in.
  JSR GaroValley_IsHere : BCC .reveal_done
  LDA.l RedRockQuestFlags : AND.b #!RedRock_WatchmanShown : BNE .reveal_done
    LDA.l RedRockQuestFlags : ORA.b #!RedRock_WatchmanShown : STA.l RedRockQuestFlags
    JSR GaroDuel_SpawnPoof
.reveal_done
  LDA.l GaroDuel_AnimTick : INC A : STA.l GaroDuel_AnimTick

  ; Keep alive only in OW gameplay $09 on same floor
  JSL Sprite_PlayerCantPassThrough
  LDA.b $10 : CMP.b #$09 : BEQ .ow_active
    JMP .exit
.ow_active
  LDA.w SprFloor, X : CMP.b $EE : BEQ .same_floor
    JMP .exit
.same_floor

  LDA.l GaroDuel_State
  BEQ .state_spot0
  CMP.b #$01 : BEQ .state_blink1_settle
  CMP.b #$02 : BNE + : JMP .state_spot1 : +
  CMP.b #$03 : BNE + : JMP .state_blink2_settle : +
  CMP.b #$04 : BNE + : JMP .state_spot2_talk : +
  CMP.b #$05 : BNE + : JMP .state_duel : +
  CMP.b #$06 : BNE + : JMP .state_defeated : +
  JMP .exit

; --- State 0: Spot 0 -> Blink 1 ---
.state_spot0
  JSR GaroDuel_UpdateFacing
  JSR GaroDuel_CheckHealingSong : BCC .s0_no_heal
    STZ.b SongFlag
    LDA.b #$3C : STA.w $012E             ; refuse early Song of Healing
.s0_no_heal
  JSR GaroDuel_CalcDistances
  REP #$20
  LDA.b $08 : CMP.w #$0024               ; within 36px triggers blink 1
  SEP #$20
  BCS .s0_wait
    JSR GaroDuel_SpawnPoof
    LDA.b #!GaroSpot_1 : JSR GaroDuel_PlaceSpot
    LDA.l GaroQuestFlags : AND.b #($FF^!GaroQuest_BlinkMask)
    ORA.b #$01 : STA.l GaroQuestFlags
    LDA.b #!GaroDuel_BlinkFrames : STA.l GaroDuel_Timer
    LDA.b #$01 : STA.l GaroDuel_State
.s0_wait
  JMP .exit

; --- State 1: Blink 1 settle (blazing flame materialize) ---
.state_blink1_settle
  LDA.l GaroDuel_Timer : BEQ .s1_done
    DEC : STA.l GaroDuel_Timer
    JMP .exit
.s1_done
  JSL Sprite_SpawnPoofGarnish
  LDA.b #$02 : STA.l GaroDuel_State
  JMP .exit

; --- State 2: Spot 1 -> Blink 2 ---
.state_spot1
  JSR GaroDuel_UpdateFacing
  JSR GaroDuel_CheckHealingSong : BCC .s2_no_heal
    STZ.b SongFlag
    LDA.b #$3C : STA.w $012E
.s2_no_heal
  JSR GaroDuel_CalcDistances
  REP #$20
  LDA.b $08 : CMP.w #$0024               ; within 36px triggers blink 2
  SEP #$20
  BCS .s2_wait
    JSR GaroDuel_SpawnPoof
    LDA.b #!GaroSpot_2 : JSR GaroDuel_PlaceSpot
    LDA.l GaroQuestFlags : AND.b #($FF^!GaroQuest_BlinkMask)
    ORA.b #$02 : STA.l GaroQuestFlags
    LDA.b #!GaroDuel_BlinkFrames : STA.l GaroDuel_Timer
    LDA.b #$03 : STA.l GaroDuel_State
.s2_wait
  JMP .exit

; --- State 3: Blink 2 settle (blazing flame materialize) ---
.state_blink2_settle
  LDA.l GaroDuel_Timer : BEQ .s3_done
    DEC : STA.l GaroDuel_Timer
    JMP .exit
.s3_done
  JSL Sprite_SpawnPoofGarnish
  LDA.b #$04 : STA.l GaroDuel_State
  JMP .exit

; --- State 4: Spot 2 -> Talk -> Start 3-Hit Sparring Duel ---
.state_spot2_talk
  JSR GaroDuel_UpdateFacing
  JSR GaroDuel_CheckHealingSong : BCC .s4_no_heal
    STZ.b SongFlag
    LDA.b #$3C : STA.w $012E             ; refuse Song of Healing before duel victory
    JMP .exit
.s4_no_heal
  LDA.w SprMiscE, X : BNE .s4_wait_dialog_close
    LDA.b #!GaroMsg_Challenge&$FF : LDY.b #!GaroMsg_Challenge>>8
    JSL $05E1A7                          ; Sprite_ShowSolicitedMessage
    BCC .s4_idle
      LDA.b #$01 : STA.w SprMiscE, X
      BRA .s4_idle
.s4_wait_dialog_close
  LDA.b $10 : CMP.b #$0E : BEQ .s4_idle  ; wait until text box closes
    LDA.b #$00 : STA.w SprMiscE, X
    LDA.l GaroQuestFlags : ORA.b #!GaroQuest_Talked : STA.l GaroQuestFlags
    ; Transition into 3-hit sparring duel
    LDA.w SprGfxProps, X : AND.b #$BF : STA.w SprGfxProps, X
    LDA.b #$40 : STA.w SprHealth, X
    LDA.b #$00
    STA.l GaroDuel_Hits
    STA.l GaroDuel_SubPhase
    STA.l GaroDuel_Timer
    LDA.b #$08 : STA.l GaroDuel_IFrames
    LDA.b #$05 : STA.l GaroDuel_State
.s4_idle
  JMP .exit

; --- State 5: 3-Hit Sparring Duel (Stalk -> Telegraph -> Lunge -> Recover) ---
.state_duel
  JSR GaroDuel_UpdateFacing
  JSR GaroDuel_CheckHealingSong : BCC .s5_combat
    STZ.b SongFlag
    LDA.b #$3C : STA.w $012E             ; refuse Song of Healing mid-duel
.s5_combat
  LDA.w SprGfxProps, X : AND.b #$BF : STA.w SprGfxProps, X
  LDA.l GaroDuel_IFrames : BEQ .check_hit
    DEC : STA.l GaroDuel_IFrames
    LDA.b #$40 : STA.w SprHealth, X
    JMP .duel_motion

.check_hit
  LDA.b #$40 : STA.w SprHealth, X
  JSL Sprite_CheckDamageFromPlayer : BCS .hit_landed
  LDA.w SprHealth, X : CMP.b #$40 : BCC .hit_landed
  ; Fallback melee swing check (handles vanilla $57 sword-clink table cleanly)
  LDA.l $7EF359 : BNE + : JMP .duel_motion : +
  LDA.b $3C : BNE + : JMP .duel_motion : +
  CMP.b #$09 : BCC + : JMP .duel_motion : +
  JSR GaroDuel_CalcDistances
  REP #$20
  LDA.b $08 : CMP.w #$001C               ; within 28px melee slash reach
  SEP #$20
  BCC .hit_landed
    JMP .duel_motion

.hit_landed
  LDA.b #$40 : STA.w SprHealth, X
  LDA.b #!GaroDuel_HitIFrames : STA.l GaroDuel_IFrames
  LDA.b #$00 : STA.l GaroDuel_SubPhase : STA.l GaroDuel_Timer
  LDA.b #$08 : STA.w $012E               ; sword strike sfx
  PHX : JSL Sprite_SpawnPoofGarnish : PLX
  LDA.l GaroDuel_Hits : INC : STA.l GaroDuel_Hits
  CMP.b #!GaroDuel_MaxHits : BCS .duel_won

  ; Counter-blink position on hits 1 and 2, clamped to Ruined Desert Dojo plateau
  CMP.b #$01 : BNE .hit2_pos
    LDA.b #!GaroSpot_Hit1 : JSR GaroDuel_PlaceSpot
    JMP .duel_motion
.hit2_pos
  LDA.b #!GaroSpot_Hit2 : JSR GaroDuel_PlaceSpot
  JMP .duel_motion

.duel_won
  LDA.l GaroQuestFlags : ORA.b #!GaroQuest_DuelWon : STA.l GaroQuestFlags
  LDA.b #$06 : STA.l GaroDuel_State
  LDA.b #$00 : STA.l GaroDuel_Facing : STA.l GaroDuel_SubPhase : STA.l GaroDuel_IFrames
  LDA.w SprGfxProps, X : ORA.b #$40 : STA.w SprGfxProps, X
  LDA.b #!GaroSpot_0 : JSR GaroDuel_PlaceSpot
  PHX
  JSL Sprite_SpawnPoofGarnish
  LDA.b #!GaroMsg_Defeated&$FF : LDY.b #!GaroMsg_Defeated>>8
  JSL $05E219
  PLX
  JMP .exit

.duel_motion
  LDA.l GaroDuel_Timer : INC A : STA.l GaroDuel_Timer
  LDA.l GaroDuel_SubPhase
  BEQ .phase_stalk
  CMP.b #$01 : BEQ .phase_telegraph
  CMP.b #$02 : BEQ .phase_lunge

  ; SubPhase 3: Brief recovery opening after lunge
  LDA.l GaroDuel_Timer : CMP.b #!GaroDuel_RecoverFrames : BCC .dm_done
    LDA.b #$00 : STA.l GaroDuel_SubPhase : STA.l GaroDuel_Timer
.dm_done
  JMP .exit

.phase_stalk
  LDA.l GaroDuel_Timer : CMP.b #!GaroDuel_StalkFrames : BCC .stalk_step
    LDA.b #$01 : STA.l GaroDuel_SubPhase
    LDA.b #$00 : STA.l GaroDuel_Timer
    LDA.b #$05 : STA.w $012E             ; sharp guard-clink telegraph cue
    JMP .exit
.stalk_step
  AND.b #$01 : BNE .dm_done              ; step every 2nd frame (~30px/s)
    JSR GaroDuel_StepTowardLink
    JMP .exit

.phase_telegraph
  ; Hold crouched battle stance for 16f before lunging
  LDA.l GaroDuel_Timer : CMP.b #!GaroDuel_TelegraphFrames : BCC .dm_done
    LDA.b #$02 : STA.l GaroDuel_SubPhase
    LDA.b #$00 : STA.l GaroDuel_Timer
    LDA.b #$23 : STA.w $012E             ; swift dash/lunge whoosh cue
    JMP .exit

.phase_lunge
  ; Burst 2px/frame toward Link inside arena plateau
  JSR GaroDuel_StepTowardLink
  JSR GaroDuel_StepTowardLink
  JSR GaroDuel_LungeContact              ; 1/2 heart on contact (decisions.org 2026-12-05)
  LDA.l GaroDuel_Timer : CMP.b #!GaroDuel_LungeFrames : BCC .dm_done
    LDA.b #$03 : STA.l GaroDuel_SubPhase
    LDA.b #$00 : STA.l GaroDuel_Timer
    JMP .exit

; --- State 6: Kneeling / Defeated -> Song of Healing -> GaroMaskOwned + Latch ---
.state_defeated
  LDA.b #$00 : STA.l GaroDuel_Facing
  LDA.w SprGfxProps, X : ORA.b #$40 : STA.w SprGfxProps, X
  JSR GaroDuel_CheckHealingSong : BCS .grant_mask
    LDA.b #!GaroMsg_Defeated&$FF : LDY.b #!GaroMsg_Defeated>>8
    JSL $05E1A7                          ; warrior code reminder if talked to
    BRA .exit

.grant_mask
  LDA.b #$01 : STA.l GaroMaskOwned
  LDA.l GaroQuestFlags : ORA.b #!GaroQuest_Complete : STA.l GaroQuestFlags
  LDA.b #$07 : STA.l GaroDuel_State
  STZ.b SongFlag
if !ENABLE_OCARINA_SONG_TINT == 1
  PHX : LDA.b #!SongTint_Healing : JSL SongTint_Start : PLX
endif
  PHX : JSL Sprite_SpawnPoofGarnish : PLX
  LDA.b #$21 : STA.w $012E               ; flame-vanish departure sound
  LDA.b #$2D : STA.w $012F               ; milestone jingle
  STZ.w SprState, X

.exit
  PLB
  RTL
}

; ------------------------------------------------------------------------------
; 1,024 B Desert Garo 4BPP Sheet (8 x 16x16 blocks, LW Global SP-4).
; Generated & verified by Scripts/Generate/build_garo_npc_art.py.
; ------------------------------------------------------------------------------
GaroNpc_GfxStart:
  incbin "Data/graphics/npcs/garo_npc.4bpp"
GaroNpc_GfxEnd:

assert GaroNpc_GfxEnd-GaroNpc_GfxStart == $0400, "Garo NPC GFX must be exactly 1,024 bytes (8 x 16x16)"
assert (GaroNpc_GfxStart>>16) == ((GaroNpc_GfxEnd-1)>>16), "Garo NPC DMA source crossed bank boundary"

Garo_Bank6B_End:
assert pc() <= $6BA000, "Garo overran CrescentThieves Bank $6B slice ($6BA000)"
print "Bank6B Garo Watchman End:         ", pc, " (", dec($6BA000-pc()), " B free in $6B9000..$6B9FFF)"
pullpc

else
  Garo_Bank6B_End = Ferryman_Bank6B_End
endif

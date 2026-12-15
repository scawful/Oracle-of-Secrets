; =========================================================
; Centralized VBlank Byte-Budget & Unified Slot-1 NMI Arbiter (Option 1A)
;
; Resides in ROM Bank $68 ($688000..$68EFFF, 28 KB slice; $68F000-$68FFFF
; reserved for ColorSubEffect_Full64KLUT dispatcher in Overworld/colorsub_lut.asm).
;
; Coordinates VBlank DMA under a hard <= 3,072 B ($0C00 B) NTSC ceiling:
;   Priority 1 (Mandatory, pre-reserved at $0089E0):
;     OAM (544 B) + native Link ($0710==0 -> 1,280 B + bird 128 B + GustJar 256 B)
;     + CGRAM $15 (512 B) + HUD $16 (330/356 B) + Stripes $14 (256 B)
;     + Arb $18 (512 B) + Inc $19 (512 B) + Mode $17 lookup table.
;   Priority 2 (Active player/item/enemy): sets Nmi_CustomDmaUsed = 1 (or Horse/KORL
;     prefix saves +832 B vs 1,280 B native Link via NmiArbiter_CreditLinkSavings).
;   Priority 3 (Slot-1 shared VRAM $5400-$56FF): 6-owner unified dispatcher
;     (1=HylianGuard, 2=WaywardNpc, 3=GoronCast, 4=MmDeku, 5=SeaZoraCast, 6=MmHms),
;     each streaming 256 B/frame only if Nmi_CustomDmaUsed == 0 and BudgetRem >= 256.
;   Priority 4 (Opportunistic background/parked): KORL docked boat (516/512 B) and
;     AnimBG ($0ADC->$0134, 1,024 B); yielding AnimBG clears Horse_AnimCacheValid
;     so the next uncrowded frame retries cleanly.
;
; IMPORTANT Hardware Constraint (SNES LoROM Bank $68):
;   Banks $40-$7D do NOT mirror LowRAM ($0000-$1FFF) or IO ($21xx/$42xx/$43xx).
;   Never use PHK : PLB here; always keep DBR = $00 for short LowRAM/IO accesses
;   and use 24-bit `.l` addressing for Bank $68 ROM tables and $7E/$7F WRAM.
; =========================================================
if not(defined("NMI_ARBITER_DEFINED"))
  !NMI_ARBITER_DEFINED = 1
endif
!NMI_MODE17_COUNT    = 25

pushpc

; Hook MainGameLoop frame-ready handoff ($00805D..$008060, 4 B: STZ $12 : BRA $008034).
; Defers/stages gameplay HUD ($16) and scroll-colliding CGRAM ($15) across clean VBlanks.
org $00805D ; @hook module=Core name=HudTransfer_FrameReadyHook kind=jml target=HudTransfer_FrameReady expected_m=8 expected_x=8 protected_size=4
  assert read4($00805D) == $D3801264, "Main loop frame-ready handoff moved"
  JML HudTransfer_FrameReady|$800000
assert pc() == $008061

; Hook NMI_DoUpdates header ($0089E0..$0089E6, 7 B: REP #$10 : LDA #$80 : STA $2115).
; Returns Carry=1 to branch to $0089EC (JMP .skip_sprite_updates) on single-frame
; heavy non-sprite transfers ($14 Stripes14, $15+$16, unstaged full HUD, heavy $17)
; without mutating $0710, saving ~24 scanlines of Link+idle-chain VBlank time.
org $0089E0 ; @hook module=Core name=NmiArbiter_BeginVBlankHook kind=jsl target=NmiArbiter_BeginVBlank expected_m=8 expected_x=8 expected_exit_m=8 expected_exit_x=16 protected_size=7
  assert read4($0089E0) == $80A910C2 && read3($0089E4) == $21158D, "Vanilla NMI_DoUpdates header moved"
  assert read3($0089EC) == $8B674C, "Vanilla NMI_DoUpdates skip-sprite jump moved"
  JSL NmiArbiter_BeginVBlank|$800000
  db $B0, $06 ; BCS $0089EC (JMP .skip_sprite_updates)
  NOP
assert pc() == $0089E7

; Hook Module0E_0B_SaveMenu tail ($00:FA06..$00:FA0A, 5 B: STZ $16 : STZ $0710).
; Keeps $0710 != 0 across RenderText ($17 != 0) and opening Stripes14 ($B0 < 3)
; frames so NMI skips Link/AnimBG DMA and avoids blowing VBlank during SELECT.
org $00FA06 ; @hook module=Core name=SaveMenu_PreserveSkipOamHook kind=jsl target=SaveMenu_PostRenderText expected_m=8 expected_x=8 expected_exit_m=8 expected_exit_x=8 protected_size=5
  assert read2($00FA06) == $1664 && read3($00FA08) == $07109C, "Module0E_0B_SaveMenu STZ $16 / STZ $0710 moved"
  JSL SaveMenu_PostRenderText|$800000
  NOP
assert pc() == $00FA0B

org $688000 ; @manifest-org-bank=$68

NmiArbiter_CodeStart:

; ---------------------------------------------------------
; BeginVBlank: Replay displaced $0089E0 VMAIN setup, compute the frame's
; remaining VBlank DMA budget, and return Carry=1 when a single-frame heavy
; non-sprite transfer ($14 Stripes14, $15+$16, unstaged full HUD, heavy $17)
; should skip Link/custom sprite updates for this VBlank without touching $0710.
; In:  M=8, X=8, DBR=$00 (from $0089E0).
; Out: M=8, X=16, DBR=$00, preserves Y; C=1 skip sprites, C=0 normal.
; ---------------------------------------------------------
NmiArbiter_BeginVBlank:
{
  REP #$10
  LDA.b #$80 : STA.w $2115

  PHB : PHY
  LDA.b #$00 : PHA : PLB                ; DBR = $00 for LowRAM & IO

  LDA.b #$01 : STA.w Slot1_ArbiterActive&$FFFF
  STZ.w VBlank_YieldMask&$FFFF
  STZ.w VBlank_LinkAdjusted&$FFFF
  LDA.b #$00 : STA.l Nmi_CustomDmaUsed

  ; Fast path when all six non-sprite NMI queues ($14..$19) are idle.
  LDA.b $14 : ORA.b $15 : ORA.b $16 : ORA.b $17 : ORA.b $18 : ORA.b $19
  BEQ + : BRL .crowded_frame : +
    ; When a Slot-1 4bpp NPC/guard sheet is mid-stream ($80..$87) on a steady
    ; frame ($0710==0, $11==0, $0AF4==0, $0273==0, $10 in $07/$09/$0B), dispatch
    ; its single 256 B stage here and skip Link+idle-chain for this frame so
    ; area-entry streaming finishes at ~vpos 244 instead of 262-263.
    LDA.l Slot1_Stage : BPL .fast_normal
    LDA.w $0710 : ORA.b $11 : ORA.w $0AF4 : ORA.w $0273 : BNE .fast_normal
    LDA.b $10 : CMP.b #$07 : BEQ .fast_s1_mod
    CMP.b #$09 : BEQ .fast_s1_mod
    CMP.b #$0B : BNE .fast_normal
    .fast_s1_mod
    LDA.l Slot1_ActiveOwner : BEQ .fast_normal
    CMP.b #!Slot1Owner_Count : BCS .fast_normal
      REP #$20
      AND.w #$00FF : ASL : TAX
      LDA.l Slot1_LegacyWram7FAddr, X : BEQ .fast_s1_go
        TAX
        SEP #$20
        LDA.l $7F0000, X : BPL .fast_normal
        REP #$20
      .fast_s1_go
      LDA.w #544
      STA.w VBlank_MandatoryBytes&$FFFF
      STA.w VBlank_FrameSpent&$FFFF
      LDA.w #(!NMI_VBLANK_BUDGET-544)
      STA.w VBlank_BudgetRem&$FFFF
      SEP #$20
      LDA.b #$80 : STA.w VBlank_LinkAdjusted&$FFFF
      JSL NmiArbiter_RunSlot1|$800000
      PLY : PLB
      SEC : RTL

    .fast_normal
    REP #$20
    LDY.w #544                          ; Mandatory OAM DMA ($008BC2)
    LDA.w $0710 : AND.w #$00FF : BNE .fast_store
      LDY.w #(544+1280)
      LDA.w $0AF4 : AND.w #$00FF : BEQ .fast_no_bird
        TYA : CLC : ADC.w #128 : TAY
      .fast_no_bird
      LDA.w $0273 : AND.w #$00FF : BEQ .fast_store
        TYA : CLC : ADC.w #256 : TAY    ; Gust Jar active Priority-2 DMA
    .fast_store
    STY.w VBlank_MandatoryBytes&$FFFF
    STY.w VBlank_FrameSpent&$FFFF
    LDA.w #!NMI_VBLANK_BUDGET
    SEC : SBC.w VBlank_MandatoryBytes&$FFFF
    BCS + : LDA.w #$0000 : +
    STA.w VBlank_BudgetRem&$FFFF
    SEP #$20
    PLY : PLB
    CLC : RTL

.crowded_frame
  ; Decide if this single crowded VBlank should skip Link + idle custom chain
  ; (records bit 7 in VBlank_LinkAdjusted; never modifies $0710).
  ; Any non-zero $14 (Stripes14), $16 (HUD staged/unstaged), $17 (OW scroll /
  ; BG2 / CHR), $18 (Arb DMA), or $19 (Inc VRAM) skips Link+sprite-chain for
  ; this single frame (~17 scanlines saved), preventing 2-3 black lines on
  ; dialogue open, menu close HUD bursts, and OW scroll strips.
  ; Pure $15 CGRAM-only frames (hourly palette rollover) keep Link running and
  ; fit cleanly <= 261 vpos.
  ; Never skip Link DMA on Title/FileSelect/Copy/Erase ($10 < $04):
  ; FileSelect/Copy/Erase set $14=1 every frame and rely on NMI_UpdateChr_Link
  ; ($008A0C) to upload Link's standing tiles into VRAM $4000. Name Entry ($04)
  ; does not render file-slot Link sprites and uploads 2.4 KB via Stripes14
  ; ($04/$03), so allowing Link-skip on $04 eliminates its 38-scanline overrun.
  LDA.b $10 : CMP.b #$04 : BCC .calc_budget
  LDA.w $0710 : BNE .calc_budget
  LDA.b $14 : ORA.b $16 : ORA.b $17 : ORA.b $18 : ORA.b $19 : BEQ .calc_budget
  LDA.b #$80 : STA.w VBlank_LinkAdjusted&$FFFF

.calc_budget
  REP #$20
  LDY.w #544                            ; Mandatory OAM DMA ($008BC2)

  ; Native Link DMA ($008A0C..$008B4D) only runs when $0710 == 0 and not skipped
  LDA.w $0710 : AND.w #$00FF : BNE .after_link
  LDA.w VBlank_LinkAdjusted&$FFFF : AND.w #$0080 : BNE .after_link
    TYA : CLC : ADC.w #1280 : TAY
    LDA.w $0AF4 : AND.w #$00FF : BEQ .no_bird
      TYA : CLC : ADC.w #128 : TAY
    .no_bird
    LDA.w $0273 : AND.w #$00FF : BEQ .after_link
      TYA : CLC : ADC.w #256 : TAY      ; Gust Jar active Priority-2 DMA
  .after_link

  ; CGRAM $15 (512 B)
  LDA.b $15 : AND.w #$00FF : BEQ .no_cgram
    TYA : CLC : ADC.w #512 : TAY
  .no_cgram

  ; HUD BG3 $16: reserve 512 B (leaves < 256 B when Link runs so optional
  ; 256 B sprite/AnimBG streamers never stack onto HUD frames and blow VBlank).
  LDA.b $16 : AND.w #$00FF : BEQ .no_hud
    TYA : CLC : ADC.w #512 : TAY
  .no_hud

  ; Stripes $14 (512 B)
  LDA.b $14 : AND.w #$00FF : BEQ .no_stripes
    TYA : CLC : ADC.w #512 : TAY
  .no_stripes

  ; Arb DMA queue $18 (512 B)
  LDA.b $18 : AND.w #$00FF : BEQ .no_arb
    TYA : CLC : ADC.w #512 : TAY
  .no_arb

  ; Incremental VRAM $19 (512 B)
  LDA.b $19 : AND.w #$00FF : BEQ .no_inc
    TYA : CLC : ADC.w #512 : TAY
  .no_inc

  ; Mode $17 dispatch reservation
  LDA.b $17 : AND.w #$00FF : BEQ .after_m17
    CMP.w #!NMI_MODE17_COUNT : BCC .m17_lookup
      TYA : CLC : ADC.w #1024 : TAY
      BRA .after_m17
    .m17_lookup
      ASL : TAX
      TYA : CLC : ADC.l NmiArbiter_Mode17Bytes, X : TAY
  .after_m17

  STY.w VBlank_MandatoryBytes&$FFFF
  STY.w VBlank_FrameSpent&$FFFF
  LDA.w #!NMI_VBLANK_BUDGET
  SEC : SBC.w VBlank_MandatoryBytes&$FFFF
  BCS +
    LDA.w #$0000
  +
  STA.w VBlank_BudgetRem&$FFFF

  SEP #$20
  LDA.w VBlank_LinkAdjusted&$FFFF
  PLY : PLB
  ASL A                                 ; Carry = bit 7 (1=skip sprites, 0=normal)
  RTL
}

; Mandatory byte estimate for NMI_DoUpdates $17 modes $00..$18 ($008C7E).
NmiArbiter_Mode17Bytes:
  dw 0                                  ; $00 NMI_NoTileUpdates
  dw 2048                               ; $01 NMI_UploadTilemap
  dw 2016                               ; $02 NMI_UploadBG3Text ($07E0)
  dw 512                                ; $03 NMI_UpdateOWScroll (header/strip + tiles)
  dw 2048                               ; $04 NMI_UpdateSubscreenOverlay
  dw 1024                               ; $05 NMI_UpdateBG1Wall
  dw 2048                               ; $06 ZSCustomOverworld NMI_UpdateChr_Bg2HalfAndAnimated
  dw 2048                               ; $07 NMI_UpdateLoadLightWorldMap
  dw 1024                               ; $08 NMI_UpdateBG2Left
  dw 4096, 4096, 1024, 4096, 4096       ; $09..$0D BGChar3&4/5&6 (4096 B), BGCharHalf (1024 B), Subscreen (4096 B)
  dw 4096, 4096, 4096, 4096             ; $0E..$11 BGChar0..3 (MirrorWarp 4096 B each)
  dw 2048, 2048, 2048                   ; $12..$14 ObjChar0/2/3 (2048 B each)
  dw 2048                               ; $15 NMI_UploadDarkWorldMap
  dw 512                                ; $16 NMI_UploadGameOverText
  dw 512, 512                           ; $17..$18 PegTiles / StarTiles
assert pc()-NmiArbiter_Mode17Bytes == !NMI_MODE17_COUNT*2

; ---------------------------------------------------------
; CreditLinkSavings: Add +832 B ($0340) once per frame when Horse_LinkDmaPrefix
; or KORL_LinkDmaPrefix replaces 896 B of native Link DMA with 64 B.
; Preserves P, A, X, Y, DBR.
; ---------------------------------------------------------
NmiArbiter_CreditLinkSavings:
{
  PHP : SEP #$20 : PHA
  LDA.l Slot1_ArbiterActive : BEQ .done
  LDA.l VBlank_LinkAdjusted : AND.b #$01 : BNE .done
    LDA.l VBlank_LinkAdjusted : ORA.b #$01 : STA.l VBlank_LinkAdjusted
    REP #$20
    LDA.l VBlank_BudgetRem : CLC : ADC.w #832 : STA.l VBlank_BudgetRem
    LDA.l VBlank_FrameSpent : SEC : SBC.w #832
    BCS + : LDA.w #0 : +
    STA.l VBlank_FrameSpent
    SEP #$20
  .done
  PLA : PLP
  RTL
}

; ---------------------------------------------------------
; TrySpend: Request A (16-bit) DMA bytes from current VBlank budget.
; In:  A = byte count (16-bit when called in M=16; pass REP #$20 beforehand).
; Out: C=0 -> GRANTED (VBlank_BudgetRem -= A, VBlank_FrameSpent += A);
;      C=1 -> DENIED  (insufficient budget; caller must yield).
; Preserves A, X, Y, DBR, caller M/X widths (Carry set after PLP).
; ---------------------------------------------------------
NmiArbiter_TrySpend:
{
  PHP : REP #$20 : PHA                  ; 1,S = requested byte count
  LDA.l Slot1_ArbiterActive : AND.w #$00FF : BEQ .grant
  ; Defer optional sprite/BG DMAs during incremental VRAM reload ($19 != 0)
  ; or active gameplay transitions ($10 in $07/$09/$0B and $11 != 0).
  SEP #$20
  LDA.l $7E0019 : BNE .deny_m8
  LDA.l $7E0015 : BNE .deny_m8          ; defer optional DMAs on hourly/palette CGRAM rollover frames
  LDA.l $7E0011 : BEQ .chk_custom
    LDA.l $7E0010
    CMP.b #$07 : BEQ .deny_m8
    CMP.b #$09 : BEQ .deny_m8
    CMP.b #$0B : BEQ .deny_m8
.chk_custom
  ; Never stack a second >=256 B optional DMA after Nmi_CustomDmaUsed != 0.
  LDA.l Nmi_CustomDmaUsed : BEQ .chk_budget
    REP #$20
    LDA 1, S : CMP.w #256 : BCS .deny
    BRA .chk_budget_m16
.chk_budget
  REP #$20
.chk_budget_m16
  LDA.l VBlank_BudgetRem
  BMI .deny                             ; already over budget
  SEC : SBC 1, S
  BMI .deny                             ; would cross VBlank ceiling
    STA.l VBlank_BudgetRem
    LDA.l VBlank_FrameSpent : CLC : ADC 1, S : STA.l VBlank_FrameSpent
  .grant
  PLA : PLP
  CLC : RTL
  .deny_m8
  REP #$20
  .deny
  PLA : PLP
  SEC : RTL
}

; ---------------------------------------------------------
; ForceSpend: Account A (16-bit) Priority-1/2 non-yieldable DMA bytes into
; VBlank_BudgetRem / VBlank_FrameSpent. Preserves A, X, Y, DBR, P.
; ---------------------------------------------------------
NmiArbiter_ForceSpend:
{
  PHP : REP #$20 : PHA
  LDA.l Slot1_ArbiterActive : AND.w #$00FF : BEQ .done
    LDA.l VBlank_BudgetRem : SEC : SBC 1, S : STA.l VBlank_BudgetRem
    LDA.l VBlank_FrameSpent : CLC : ADC 1, S : STA.l VBlank_FrameSpent
  .done
  PLA : PLP
  RTL
}

; ---------------------------------------------------------
; TrySpendAnimBg: Gate the 1,024 B ($0400) AnimBG ($0ADC->$0134) DMA.
; When yielded, clears Horse_AnimCacheValid so the next uncrowded NMI uploads
; the pending tile frame instead of treating it as cached.
; Out: C=0 -> run 1,024 B AnimBG DMA; C=1 -> yielded (skip DMA).
; Preserves X, Y, DBR, M/X widths.
; ---------------------------------------------------------
NmiArbiter_TrySpendAnimBg:
{
  PHP : REP #$20 : PHA
  LDA.l Slot1_ArbiterActive : AND.w #$00FF : BEQ .grant
  LDA.l Nmi_CustomDmaUsed : AND.w #$00FF : BNE .yield
  LDA.w #$0080                          ; 8 x 128 B staged AnimBG (fits cleanly <= 261 vpos)
  JSL NmiArbiter_TrySpend|$800000 : BCS .yield
  SEP #$20
  LDA.b #$01 : STA.l Nmi_CustomDmaUsed
  REP #$20
  .grant
  PLA : PLP
  CLC : RTL

  .yield
  SEP #$20
  LDA.l Horse_AnimCacheValid : CMP.b #$5B : BEQ +
    LDA.b #$00 : STA.l Horse_AnimCacheValid
    STA.l Slot1_ArbiterSpare
  +
  LDA.l VBlank_YieldMask : ORA.b #$01 : STA.l VBlank_YieldMask
  REP #$20
  LDA.l NmiArbiter_AnimYieldCnt : INC : STA.l NmiArbiter_AnimYieldCnt
  PLA : PLP
  SEC : RTL
}

; ---------------------------------------------------------
; TrySpendKorlDock: Budget gate helper for KORL docked boat 516 B save /
; 512 B hull upload / 512 B VRAM restore. Sets VBlank_YieldMask bit 2 on yield.
; Out: C=0 -> granted; C=1 -> yielded. Preserves A, X, Y, DBR, M/X widths.
; ---------------------------------------------------------
NmiArbiter_TrySpend516:
{
  PHP : REP #$20 : PHA
  LDA.w #516
  BRA NmiArbiter_TrySpendKorlShared
}

NmiArbiter_TrySpend512:
{
  PHP : REP #$20 : PHA
  LDA.w #512
NmiArbiter_TrySpendKorlShared:
  JSL NmiArbiter_TrySpend|$800000 : BCS .yield
  PLA : PLP
  CLC : RTL
  .yield
  SEP #$20
  LDA.l VBlank_YieldMask : ORA.b #$04 : STA.l VBlank_YieldMask
  REP #$20
  PLA : PLP
  SEC : RTL
}

; =========================================================
; Unified Slot-1 Mutual Exclusion & Stage Arbiter (VRAM $5400-$56FF)
; =========================================================

; 16-bit offsets in WRAM Bank $7F for each owner's legacy *_VramState byte
; (0 = lane not linked in this build). Allows uniform sibling invalidation &
; legacy fallback detection with zero Bank $7F collision on master.
Slot1_LegacyWram7FAddr:
  dw $0000                              ; 0 = None
  if defined("HYLIAN_GUARD_WRAM_DEFINED")
    assert (HylianGuard_VramState>>16) == $7F
    dw HylianGuard_VramState&$FFFF      ; 1 = HylianGuard ($7F57D8)
  else
    dw $0000
  endif
  if defined("WAYWARD_WRAM_DEFINED")
    assert (WaywardNpc_VramState>>16) == $7F
    dw WaywardNpc_VramState&$FFFF       ; 2 = WaywardNpc ($7F57EA)
  else
    dw $0000
  endif
  if defined("GORON_CAST_WRAM_DEFINED")
    assert (GoronCast_VramState>>16) == $7F
    dw GoronCast_VramState&$FFFF        ; 3 = GoronCast ($7F57B1)
  else
    dw $0000
  endif
  if defined("MM_DEKU_WRAM_DEFINED")
    assert (MmDeku_VramState>>16) == $7F
    dw MmDeku_VramState&$FFFF           ; 4 = MmDeku ($7F57B7)
  else
    dw $0000
  endif
  if defined("SEA_ZORA_CAST_WRAM_DEFINED")
    assert (SeaZoraCast_VramState>>16) == $7F
    dw SeaZoraCast_VramState&$FFFF      ; 5 = SeaZoraCast ($7F57BE)
  else
    dw $0000
  endif
  if defined("MM_HMS_WRAM_DEFINED")
    assert (MmHms_VramState>>16) == $7F
    dw MmHms_VramState&$FFFF            ; 6 = MmHms ($7F57C4)
  else
    dw $0000
  endif
  if defined("MAPLE_EVENT_WRAM_DEFINED")
    assert (MapleEvent_VramState>>16) == $7F
    dw MapleEvent_VramState&$FFFF       ; 7 = MapleEvent ($7F5A58)
  else
    dw $0000
  endif
  if defined("ABYSS_GBC_ENEMIES_WRAM_DEFINED")
    assert (AbyssGbcEnm_VariantsVramState>>16) == $7F
    dw AbyssGbcEnm_VariantsVramState&$FFFF ; 8 = AbyssGbcEnm ($7F5AA0)
  else
    dw $0000
  endif
  if defined("SKY_LOOMI_WRAM_DEFINED")
    assert (SkyLoomi_VramState>>16) == $7F
    dw SkyLoomi_VramState&$FFFF         ; 9 = SkyLoomi ($7F5AD8)
  else
    dw $0000
  endif
  if defined("FROG_CHOIR_WRAM_DEFINED")
    assert (FrogChoir_VramState>>16) == $7F
    dw FrogChoir_VramState&$FFFF        ; 10 = FrogChoir ($7F5ADE)
  else
    dw $0000
  endif
  if defined("CRESCENT_THIEVES_NMI_UPLOAD")
    assert (CrescentThieves_VramState>>16) == $7F
    dw CrescentThieves_VramState&$FFFF  ; 11 = CrescentThieves ($7F5F0D)
  else
    dw $0000
  endif
assert pc()-Slot1_LegacyWram7FAddr == !Slot1Owner_Count*2

Slot1_ChunkBytes:
  dw 0, 256, 256, 256, 256, 256, 256, 256, 256, 256, 256, 256
assert pc()-Slot1_ChunkBytes == !Slot1Owner_Count*2

; ---------------------------------------------------------
; Slot1_InvalidateAll: Clear Slot-1 ownership & sibling legacy caches.
; In:  A (low 8 bits) = keep_owner ($00 clears all 6 lanes; 1..6 preserves only that lane).
; Preserves A, X, Y, DBR, caller M/X widths.
; ---------------------------------------------------------
Slot1_InvalidateAll:
{
  PHP : REP #$30 : PHA : PHX : PHY
  ; Stack: 1,S=Y, 3,S=X, 5,S=A (5,S lo = keep_owner), 7,S=P
  LDA 5, S : AND.w #$00FF : TAY         ; Y = keep_owner (0..6)

  LDX.w #(!Slot1Owner_Count-1)          ; X = 6 down to 1
  .loop
    PHY
    TYA : SEP #$20
    CMP.b #$00 : BEQ .clear_lane
    REP #$20
    TXA : CMP 1, S : BEQ .next_lane     ; skip keep_owner
    .clear_lane
    SEP #$20
    LDA.b #$00 : STA.l Slot1_LaneVramMirror, X
    REP #$20
    TXA : ASL : TAX
    LDA.l Slot1_LegacyWram7FAddr, X : BEQ .next_pop
      PHX
      TAX
      SEP #$20
      LDA.b #$00 : STA.l $7F0000, X     ; zero sibling legacy *_VramState
      REP #$20
      PLX
    .next_pop
    TXA : LSR : TAX
    .next_lane
    PLY
    DEX : BNE .loop

  ; Reset active Slot-1 header if keep_owner == 0 or keep_owner != Slot1_ActiveOwner
  SEP #$20
  TYA : BEQ .clear_all_global
  CMP.l Slot1_ActiveOwner : BEQ .done
  BRA .clear_header
  .clear_all_global
    if defined("STRETCH_MUSHROOM_WRAM_DEFINED")
      LDA.b #$00 : STA.l StretchMushroom_VramState
    endif
    if defined("PUFFSTOOL_WRAM_DEFINED")
      LDA.b #$00 : STA.l Puffstool_VramState
    endif
  .clear_header
    LDA.b #$00
    STA.l Slot1_ActiveOwner
    STA.l Slot1_Stage
    STA.l Slot1_SubState
  .done
  REP #$30
  PLY : PLX : PLA : PLP
  RTL
}

; ---------------------------------------------------------
; Slot1_Acquire: Register or verify a Slot-1 owner for the current room/area.
; Invalidates all 5 sibling owners cleanly on any miss/preemption!
; In:  A (low 8b) = owner_id (1..6)
;      X (16-bit) = (ind_flag << 8) | area_key
;      Y (16-bit) = substate (low byte, e.g. Wayward pack 0/1)
; Out: C=0 -> Cache HIT (already active & matching; no streaming needed)
;      C=1 -> Cache MISS (siblings cleared, Slot1_Stage = #$80 armed)
; Preserves A, X, Y, DBR, caller M/X widths (Carry set after PLP).
; ---------------------------------------------------------
Slot1_Acquire:
{
  PHP : REP #$30 : PHA : PHX : PHY
  ; Stack: 1,S=substate(Y), 3,S=area|ind(X), 5,S=owner(A), 7,S=P
  LDA 5, S : AND.w #$00FF
  BEQ .invalid
  CMP.w #!Slot1Owner_Count : BCS .invalid
  TAX                                   ; X = owner_id (1..6)

  ; Cache HIT check: owner, substate, mirror, legacy byte, area, ind must all agree
  SEP #$20
  CMP.l Slot1_ActiveOwner : BNE .miss
  LDA 1, S : CMP.l Slot1_SubState : BNE .miss
  LDA.l Slot1_LaneVramMirror, X : BEQ .miss
  LDA 3, S : CMP.l Slot1_LaneAreaCache, X : BNE .miss
  LDA 4, S : CMP.l Slot1_LaneIndCache, X : BNE .miss

  ; Verify legacy *_VramState wasn't externally zeroed (e.g. ZSCustomOverworld OW reset)
  REP #$20
  TXA : ASL : TAX
  LDA.l Slot1_LegacyWram7FAddr, X : BEQ .hit
  TAX
  SEP #$20
  LDA.l $7F0000, X : BEQ .miss

.hit
  REP #$30
  PLY : PLX : PLA : PLP
  CLC : RTL

.invalid
  REP #$30
  PLY : PLX : PLA : PLP
  CLC : RTL

.miss
  ; Invalidate all 5 sibling Slot-1 lanes first, keeping only our owner slot
  SEP #$20
  LDA 5, S
  JSL Slot1_InvalidateAll|$800000

  REP #$20
  LDA 5, S : AND.w #$00FF : TAX         ; X = owner_id
  SEP #$20
  TXA : STA.l Slot1_ActiveOwner
  LDA.b #$80
  STA.l Slot1_Stage
  STA.l Slot1_LaneVramMirror, X
  LDA 1, S : STA.l Slot1_SubState
  LDA 3, S : STA.l Slot1_LaneAreaCache, X
  LDA 4, S : STA.l Slot1_LaneIndCache, X

  ; Sync legacy *_VramState = #$80 for compatibility with existing draw/cleanup paths
  REP #$20
  TXA : ASL : TAX
  LDA.l Slot1_LegacyWram7FAddr, X : BEQ .done_miss
    TAX
    SEP #$20
    LDA.b #$80 : STA.l $7F0000, X
.done_miss
  REP #$30
  PLY : PLX : PLA : PLP
  SEC : RTL
}

; ---------------------------------------------------------
; NmiArbiter_RunSlot1: Unified Priority-3 Slot-1 NMI Arbiter (JML target).
; Handles all 6 Slot-1 lanes uniformly, checks ZSCustomOverworld external resets,
; honors Nmi_CustomDmaUsed (Priority-2 mutex) & <= 3,072 B VBlank budget,
; and chains Korok_NmiUpload cleanly when Slot 1 has no active/budgeted work.
; Preserves P, A, X, Y, DBR.
; ---------------------------------------------------------
NmiArbiter_RunSlot1:
  JML .fast_entry|$800000
.fast_entry
{
  PHP : PHB : REP #$30 : PHA : PHX : PHY
  SEP #$20
  LDA.b #$00 : PHA : PLB                ; DBR = $00 for LowRAM & DMA IO

  ; Restrict Slot-1 & chained Korok VRAM streaming to active gameplay ($07/$09/$0B).
  ; Prevents stale Slot-1 / Korok_VramState ($80..$97) from firing on Boot/Title/FileSelect.
  LDA.b $10 : CMP.b #$07 : BEQ .mod_gate_ok
  CMP.b #$09 : BEQ .mod_gate_ok
  CMP.b #$0B : BEQ .mod_gate_ok
    BRL .exit_rtl
.mod_gate_ok

  ; Fast verify Slot1_Stage/ActiveOwner against legacy *_VramState (handles external
  ; resets such as ZSCustomOverworld OW transitions zeroing HylianGuard/WaywardNpc_VramState).
  LDA.l Slot1_Stage : BPL .scan_legacy
  LDA.l Slot1_ActiveOwner : BEQ .clear_stale
  CMP.b #!Slot1Owner_Count : BCS .clear_stale
    REP #$20
    AND.w #$00FF : ASL : TAX
    LDA.l Slot1_LegacyWram7FAddr, X : BEQ .owner_ready
      TAX
      SEP #$20
      LDA.l $7F0000, X : BMI .owner_ready
      ; External reset cleared legacy state -> clear arbiter header
    .clear_stale
    SEP #$20
    LDA.b #$00
    STA.l Slot1_ActiveOwner
    STA.l Slot1_Stage
    BRA .scan_legacy

.owner_ready
  SEP #$20
  BRL .have_owner

.scan_legacy
  ; Fallback: unrolled 6-lane legacy *_VramState check in FastROM $E8 (M=8, X=16)
  ; matching Slot1Owner 1..6 priority order with zero table/pointer loop overhead.
  if defined("HYLIAN_GUARD_WRAM_DEFINED")
    LDA.l HylianGuard_VramState : BPL +
      LDX.w #1 : BRL .adopt_legacy
    +
  endif
  if defined("WAYWARD_WRAM_DEFINED")
    LDA.l WaywardNpc_VramState : BPL +
      LDX.w #2 : BRL .adopt_legacy
    +
  endif
  if defined("GORON_CAST_WRAM_DEFINED")
    LDA.l GoronCast_VramState : BPL +
      LDX.w #3 : BRL .adopt_legacy
    +
  endif
  if defined("MM_DEKU_WRAM_DEFINED")
    LDA.l MmDeku_VramState : BPL +
      LDX.w #4 : BRL .adopt_legacy
    +
  endif
  if defined("SEA_ZORA_CAST_WRAM_DEFINED")
    LDA.l SeaZoraCast_VramState : BPL +
      LDX.w #5 : BRL .adopt_legacy
    +
  endif
  if defined("MM_HMS_WRAM_DEFINED")
    LDA.l MmHms_VramState : BPL +
      LDX.w #6 : BRL .adopt_legacy
    +
  endif
  if defined("MAPLE_EVENT_WRAM_DEFINED")
    LDA.l MapleEvent_VramState : BPL +
      LDX.w #7 : BRL .adopt_legacy
    +
  endif
  if defined("ABYSS_GBC_ENEMIES_WRAM_DEFINED")
    LDA.l AbyssGbcEnm_VariantsVramState : BPL +
      LDX.w #8 : BRL .adopt_legacy
    +
  endif
  if defined("SKY_LOOMI_WRAM_DEFINED")
    LDA.l SkyLoomi_VramState : BPL +
      LDX.w #9 : BRL .adopt_legacy
    +
  endif
  if defined("FROG_CHOIR_WRAM_DEFINED")
    LDA.l FrogChoir_VramState : BPL +
      LDX.w #10 : BRL .adopt_legacy
    +
  endif
  BRL .idle_chain_korok

.adopt_legacy
  ; X = owner (1..8), A = legacy VramState ($80..$87)
  PHA                                   ; 1,S = state
  TXA
  JSL Slot1_InvalidateAll|$800000
  STA.l Slot1_ActiveOwner
  PLA                                   ; A = legacy state
  STA.l Slot1_Stage
  STA.l Slot1_LaneVramMirror, X

.have_owner
  ; Module gate ($07/$09/$0B) already verified at NmiArbiter_RunSlot1 entry.
.mod_ok
  LDA.b $11 : ORA.b $19 : BNE .yield
  ; Respect Priority-2 mutual exclusion & VBlank budget.
  LDA.l Nmi_CustomDmaUsed : BNE .yield
  LDA.l Slot1_ActiveOwner : AND.b #$0F
  REP #$20
  AND.w #$00FF : ASL : TAX
  LDA.l Slot1_ChunkBytes, X : BEQ .idle_chain_korok
  JSL NmiArbiter_TrySpend|$800000 : BCS .yield

  ; Dispatch 1 stage (256 B) to the active owner's Bank-local stage DMA handler.
  ; Handler contract: Entry M=8, X=16, DBR=$00; returns new legacy state in 8-bit A.
  SEP #$20
  LDA.l Slot1_ActiveOwner : AND.b #$0F
  REP #$20 : AND.w #$00FF : ASL : TAX
  SEP #$20
  LDA.b #$80 : STA.w $2115
  LDY.w #$1801 : STY.w $4300
  JMP (.stage_dispatch, X)

.after_stage
  ; A = updated legacy VramState ($81..$87 or $01 when complete)
  PHA
  LDA.b #$01 : STA.l Nmi_CustomDmaUsed
  LDA.l Slot1_ActiveOwner : AND.b #$0F
  REP #$20 : AND.w #$00FF : TAX
  SEP #$20
  PLA
  STA.l Slot1_LaneVramMirror, X
  BPL .stage_complete
    STA.l Slot1_Stage
    BRA .bump_stat
  .stage_complete
    LDA.b #$00 : STA.l Slot1_Stage
  .bump_stat
  REP #$20
  LDA.l NmiArbiter_Slot1XferCnt : INC : STA.l NmiArbiter_Slot1XferCnt
  SEP #$20
  BRA .exit_rtl

.yield
  SEP #$20
  LDA.l VBlank_YieldMask : ORA.b #$02 : STA.l VBlank_YieldMask
  REP #$20
  LDA.l NmiArbiter_YieldCount : INC : STA.l NmiArbiter_YieldCount
  BRA .exit_rtl

.idle_chain_korok
if defined("KOROK_NMI_DEFINED")
  SEP #$20
  LDA.l Nmi_CustomDmaUsed : ORA.b $11 : ORA.b $19 : BNE .exit_rtl
  LDA.l Korok_VramState
  BPL .do_chain_korok
  CMP.b #$98 : BCS .do_chain_korok
    ; Active Korok 256 B DMA needed: verify VBlank budget before chaining!
    REP #$20
    LDA.w #256
    JSL NmiArbiter_TrySpend|$800000 : BCS .korok_yield
  .do_chain_korok
  REP #$30
  PLY : PLX : PLA : PLB : PLP
  JML Korok_NmiUpload
  .korok_yield
  SEP #$20
  LDA.l VBlank_YieldMask : ORA.b #$02 : STA.l VBlank_YieldMask
endif

.exit_rtl
  REP #$30
  PLY : PLX : PLA : PLB : PLP
  RTL

; --- Per-Owner Stage Dispatch Trampolines (M=8, X=16, DBR=$00) ---
.stage_dispatch
  dw .call_none
  dw .call_guard
  dw .call_wayward
  dw .call_goron
  dw .call_mmdeku
  dw .call_seazora
  dw .call_mmhms
  dw .call_mapleevent
  dw .call_abyss_enm
  dw .call_sky_loomi
  dw .call_frog_choir
  dw .call_crescent_thieves
  dw .call_none, .call_none, .call_none, .call_none

.call_guard
if defined("HYLIAN_GUARD_NMI_UPLOAD")
  JSL HylianGuard_ArbiterStage
  JMP .after_stage
else
  BRA .call_none
endif

.call_wayward
if defined("WAYWARD_NPC_NMI_UPLOAD")
  JSL WaywardNpc_ArbiterStage
  JMP .after_stage
else
  BRA .call_none
endif

.call_goron
if defined("GORON_CAST_NMI_DEFINED")
  JSL GoronCast_ArbiterStage
  JMP .after_stage
else
  BRA .call_none
endif

.call_mmdeku
if defined("MM_DEKU_NMI_DEFINED")
  JSL MmDeku_ArbiterStage
  JMP .after_stage
else
  BRA .call_none
endif

.call_seazora
if defined("SEA_ZORA_CAST_NMI_DEFINED")
  JSL SeaZoraCast_ArbiterStage
  JMP .after_stage
else
  BRA .call_none
endif

.call_mmhms
if defined("MM_HMS_NMI_DEFINED")
  JSL MmHms_ArbiterStage
  JMP .after_stage
else
  BRA .call_none
endif

.call_mapleevent
if defined("MAPLE_EVENT_NMI_DEFINED")
  JSL MapleEvent_ArbiterStage
  JMP .after_stage
else
  BRA .call_none
endif

.call_abyss_enm
if defined("ABYSS_GBC_ENEMIES_NMI_DEFINED")
  JSL AbyssGbcEnm_ArbiterStage
  JMP .after_stage
else
  BRA .call_none
endif

.call_sky_loomi
if defined("SKY_LOOMI_NMI_UPLOAD")
  if !SKY_LOOMI_NMI_UPLOAD == 1
    JSL SkyLoomi_ArbiterStage
    JMP .after_stage
  endif
endif

.call_frog_choir
if defined("FROG_CHOIR_NMI_UPLOAD")
  if !FROG_CHOIR_NMI_UPLOAD == 1
    JSL FrogChoir_ArbiterStage|$800000
    JMP .after_stage
  endif
endif
  BRA .call_none

.call_crescent_thieves
if defined("CRESCENT_THIEVES_NMI_UPLOAD")
  if !CRESCENT_THIEVES_NMI_UPLOAD == 1
    JSL CrescentThieves_ArbiterStage|$800000
    JMP .after_stage
  endif
endif
  BRA .call_none

.call_none
  LDA.b #$00
  JMP .after_stage
}

; ---------------------------------------------------------
; SaveMenu_PostRenderText: Preserve SkipOAM ($0710) while Save Menu uploads text/stripes.
; Vanilla $00:FA06..FA0A cleared $0710 immediately after RenderText set $17/$0710, and on
; opening Stripes14 ($14 != 0, $B0 < 3), causing Link/AnimBG DMA to blow VBlank.
; In:  M=8, X=8; Out: preserves X, Y, M=8, X=8.
; ---------------------------------------------------------
SaveMenu_PostRenderText:
{
  STZ.b $16
  LDA.b $11 : BEQ .allow_sprites
  LDA.b $17 : BNE .skip_sprites
  LDA.b $14 : BEQ .allow_sprites
  LDA.b $B0 : CMP.b #$03 : BCS .allow_sprites
.skip_sprites:
  LDA.b #$01 : STA.l $7E0710
  RTL
.allow_sprites:
  LDA.b #$00 : STA.l $7E0710
  RTL
}

; (Horse_AnimBgEmitStaged_Long & Horse_NpcDmaStaged_Long moved to Bank $6C slice
; below so Bank $68 retains ample headroom before FastRom_BootInit at $688800.)

; Pure clock-minute HUD request (called from DrawClockToHud .upload in Bank $34).
; Sets $16 = #$02 only when no full HUD ($01) is already pending, keeping Bank $34 +0 B.
HUD_RequestClockOnly_Long:
{
  LDA.b $16 : BNE .already
    LDA.b #$02 : STA.b $16
  .already
  RTL
}

; NMI $008B82 dispatcher (M=8, X=16, DBR=$00).
; 1. When HudTransfer_Stage >= $10 (visible gameplay staged pass): tail-call
;    HUD_NMIUpload_Staged in Bank $6C ($6CB800..$6CBFFF, FastROM $EC).
; 2. When HudTransfer_Stage == 0 and $16 == $02 (pure clock-minute tick, clean):
;    stream ONLY the 12-byte HudClockBuffer ($7EC858 -> VRAM $634D).
; 3. Otherwise (fades/overlays/unit tests): tail-call native HUD_NMIUpload.
; DMA0 mode: vanilla sets DMA0MODE=$1801 only in the sprite-update block
; ($0089EF). NmiArbiter_BeginVBlank skips that block on every $16 frame and
; $0710!=0 skips it too, leaving $4300=$0400 (OAM) from the previous NMI's OAM
; DMA ($008BB3). Re-arm VRAM mode here so all three paths write $2118, not
; $2104 (HUD key digit / rupees / clock / rows 2-4 stayed stale in VRAM).
; X is free here: every path below reloads X/Y, and vanilla $008B87.. does too.
HUD_NMIUpload_Dispatch:
{
  LDX.w #$1801 : STX.w $4300
  LDA.l HudTransfer_Stage : CMP.b #$10 : BCC .unstaged
    JML HUD_NMIUpload_Staged|$800000
.unstaged
  LDA.b $16 : CMP.b #$02 : BNE .full
  LDA.b $10 : CMP.b #$06 : BCC .full
if defined("HUD_DIRTY_WRAM_DEFINED")
  LDA.l HudBufferDirty : BNE .full
  LDA.b $10 : CMP.l HudNmiLastMode : BNE .full
  LDA.b $11 : CMP.l HudNmiLastSub  : BNE .full
  LDA.l $7EC73A : CMP.l HudNmiLastHide : BNE .full
endif
  LDA.l HudChrCache : BEQ .full
  LDA.l TimeState.Minutes : BEQ .full
  LDA.b $10 : CMP.b #$0E : BEQ .full
              CMP.b #$15 : BEQ .full
  LDA.b $17 : CMP.b #$0C : BCS .full
  LDA.l $7EC73A : CMP.b #$7F : BEQ .full
    LDX.w #HudClockBuffer&$FFFF : STX.w $4302
    LDA.b #$7E : STA.w $4304
    LDY.w #$634D : STY.w $2116
    LDY.w #$000C : STY.w $4305
    LDA.b #$01 : STA.w $420B
    RTL
  .full
  ; Dungeon map GFX recovery ($0AEF19, $10=$0E/$11=$03) calls EraseTilemaps_normal
  ; (filling VRAM $6000..$67FF with $007F) then RebuildHUD_long2 ($16=1) at $13=0.
  ; HUD_NMIUpload skips row 26 for all $10==$0E, leaving left-page row 26 blank
  ; across menu reopen and the first 5-6 gameplay frames after Menu_ScrollUp
  ; resets $E4=0. Stream the 26-byte row 26 right after HUD_NMIUpload on
  ; $10==$0E && $11==$03 && $17<$0C (keeps CHR caches 0, +26 B DMA at brightness 0,
  ; 0 B in Bank $34).
  LDA.b $10 : CMP.b #$0E : BNE .native
  LDA.b $11 : CMP.b #$03 : BNE .native
  LDA.b $17 : CMP.b #$0C : BCS .native
    JSL HUD_NMIUpload|$800000
    assert HudClockBuffer == HudCornerBufferEnd
    LDX.w #HudCornerBuffer&$FFFF
    LDA.l $7EC73A : CMP.b #$7F : BNE .map_r26_shown
      LDX.w #$C700
  .map_r26_shown
    STX.w $4302
    LDA.b #$7E : STA.w $4304
    LDY.w #$6342 : STY.w $2116                  ; BG3 row 26, cols 2-6 (rupees)
    LDY.w #$000A : STY.w $4305
    LDA.b #$01 : STA.w $420B
    LDY.w #$635C : STY.w $2116                  ; BG3 row 26, cols 28-29 (keys)
    LDY.w #$0004 : STY.w $4305
    STA.w $420B
    LDY.w #$634D : STY.w $2116                  ; BG3 row 26, cols 13-18 (clock)
    LDY.w #$000C : STY.w $4305
    STA.w $420B
    RTL
  .native
  JML HUD_NMIUpload|$800000
}

!NMI_ARBITER_CODE_END_DEFINED = 1
NmiArbiter_Bank68End:
assert pc() <= $688800, "NmiArbiter Bank $68 code overlapped FastRom_BootInit ($688800)"
print "Bank68 NmiArbiter End:            ", pc, " (", dec($688800-pc()), " B free before $688800)"

; =========================================================
; Staged HUD & CGRAM Transfer Scheduler (Bank $6C: $6CB800..$6CBFFF, FastROM $EC)
; Strictly clear of Dungeons/jabu_water_control.asm (JabuWater_Bank6C_End) and Wardrobe ($6CC000).
; Bank $6C does NOT mirror LowRAM/IO; always keep DBR=$00 or use .b/.l addressing.
; =========================================================
org $6CB800 ; @manifest-org-bank=$6C
if defined("JABU_WATER_DEFINED")
  assert JabuWater_Bank6C_End <= $6CB800, "JabuWater Bank $6C overlapped HudTransfer ($6CB800)"
endif

HudTransfer_Bank6CStart:

; ---------------------------------------------------------
; HudTransfer_FrameReady (hooked at $00805D before STZ $12 unlocks NMI).
; Entry/Exit: M=8, X=8, any DBR. Returns to MainGameLoop ($008034) with $12=0.
; Keeps visible gameplay VBlanks strictly inside VBlank by:
;   1. Deferring CGRAM ($15) by 1 frame if $17 ($01..$0B, e.g. OW scroll) is active
;      during steady gameplay ($11==0, $0710==0).
;   2. Deferring HUD ($16) off any frame with $15/$14/$17/$18/$19 active.
;   3. Staging full gameplay HUD refreshes across clean VBlanks (<= 170 B/frame:
;      Stage $10 CHR <=64B/f -> $11 prefix 112B -> $12 icons 170B -> $13 tail + row26).
; Idle frames exit in 4 instructions. Forced blank / fades / overlays / $0710!=0
; flush immediately via native HUD_NMIUpload.
; ---------------------------------------------------------
HudTransfer_FrameReady:
{
  LDA.b $16 : ORA.l HudTransfer_Stage : ORA.l HudTransfer_CgramPending : BNE .active
  LDA.b $15 : BEQ .ready
  LDA.b $17 : BNE .active
.ready
  STZ.b $12
  JML $008034

.active
  ; Immediate native path on forced blank / fade / heavy $17 (>=$0C) / skipped sprites / non-gameplay.
  LDA.b $13 : BEQ .immediate : BMI .immediate
  LDA.b $17 : CMP.b #$0C : BCS .immediate
  ; ZSCustomOverworld transition GFX ($17==$06, up to 4 KB) sets $0710=$06 on visible
  ; OW scrolls; hold CGRAM ($15) & HUD ($16) off that frame instead of flushing!
  CMP.b #$06 : BNE + : BRL .defer_m17_06 : +
  LDA.l $7E0710 : BNE .immediate
  LDA.b $10 : CMP.b #$07 : BEQ .gameplay
  CMP.b #$09 : BEQ .gameplay
  CMP.b #$0B : BEQ .gameplay

.immediate
  LDA.l HudTransfer_CgramPending : BEQ .imm_hud
    LDA.b #$00 : STA.l HudTransfer_CgramPending
    LDA.b #$01 : STA.b $15
.imm_hud
  LDA.l HudTransfer_Stage : BEQ .ready
  CMP.b #$05 : BEQ .imm_clock
    LDA.b #$00 : STA.l HudTransfer_Stage : STA.l HudTransfer_Repeat
if defined("HUD_DIRTY_WRAM_DEFINED")
    LDA.b #$01 : STA.l HudBufferDirty
endif
    LDA.b $10 : CMP.b #$0E : BEQ .imm_inval_clock
      LDA.b #$01 : STA.b $16
      BRA .ready
.imm_clock
  LDA.b #$00 : STA.l HudTransfer_Stage
  LDA.b $10 : CMP.b #$0E : BEQ .imm_inval_clock
    LDA.b $16 : BNE .ready
    LDA.b #$02 : STA.b $16
    BRA .ready
.imm_inval_clock
  LDA.b #$FF : STA.l HudClockLastMinutes
  BRL .ready

.gameplay
  ; Step A: Keep CGRAM ($15, 512 B) off $17 ($01..$0B) frames in steady play ($11==0).
  LDA.b $11 : BNE .flush_cgram
    LDA.l HudTransfer_CgramPending : BEQ .chk_new_cgram
      LDA.b $17 : BNE .hold_cgram
        LDA.b #$00 : STA.l HudTransfer_CgramPending
        LDA.b #$01 : STA.b $15
        BRA .after_cgram
    .hold_cgram
      STZ.b $15
      BRA .after_cgram
    .chk_new_cgram
      LDA.b $15 : BEQ .after_cgram
      LDA.b $17 : BEQ .after_cgram
        LDA.b #$01 : STA.l HudTransfer_CgramPending
        STZ.b $15
        BRA .after_cgram
.flush_cgram
  LDA.l HudTransfer_CgramPending : BEQ .after_cgram
    LDA.b #$00 : STA.l HudTransfer_CgramPending
    LDA.b #$01 : STA.b $15
.after_cgram

  ; Step B: Pure clock-only ($16 == $02) or resuming deferred clock ($05).
  LDA.l HudTransfer_Stage : BEQ .no_active_stage
  CMP.b #$05 : BEQ .is_def_clock
    BRL .full_hud
.is_def_clock
    ; Resuming deferred clock-only ($05): upgrade if full $16==1 arrived.
    LDA.b $16 : CMP.b #$01 : BNE .resume_clock
      LDA.b #$00 : STA.l HudTransfer_Stage
      BRA .full_hud
  .resume_clock
    LDA.b $15 : ORA.b $14 : ORA.b $17 : ORA.b $18 : ORA.b $19 : BEQ .fire_clock
      STZ.b $16
      BRL .ready
  .fire_clock
    LDA.b #$00 : STA.l HudTransfer_Stage
    LDA.b #$02 : STA.b $16
    BRL .ready

.no_active_stage
  LDA.b $16 : BNE + : BRL .ready : +
  CMP.b #$02 : BNE .full_hud
if defined("HUD_DIRTY_WRAM_DEFINED")
  LDA.l HudBufferDirty : BNE .full_hud
  LDA.b $10 : CMP.l HudNmiLastMode : BNE .full_hud
  LDA.b $11 : CMP.l HudNmiLastSub  : BNE .full_hud
  LDA.l $7EC73A : CMP.l HudNmiLastHide : BNE .full_hud
endif
  LDA.l HudChrCache : BEQ .full_hud
  LDA.l TimeState.Minutes : BEQ .full_hud
  LDA.l $7EC73A : CMP.b #$7F : BEQ .full_hud
  ; Eligible for 12-byte clock-only: defer 1 frame if crowded, else let $16=2 run.
  LDA.b $15 : ORA.b $14 : ORA.b $17 : ORA.b $18 : ORA.b $19 : BNE +
    BRL .ready
  +
  LDA.b #$05 : STA.l HudTransfer_Stage
  STZ.b $16
  BRL .ready

  ; Step C: Full HUD staged pass ($10..$13). Defer off crowded frames; coalesce repeats.
.full_hud
  LDA.l HudTransfer_Stage : BNE .already_staged
    LDA.b #$10 : STA.l HudTransfer_Stage
    BRA .chk_crowded
.already_staged
  LDA.b $16 : BEQ .chk_crowded
    LDA.b #$01 : STA.l HudTransfer_Repeat
.chk_crowded
  LDA.b $15 : ORA.b $14 : ORA.b $17 : ORA.b $18 : ORA.b $19 : BEQ .arm_stage
    STZ.b $16
    BRL .ready
.arm_stage
  LDA.b #$01 : STA.b $16
  BRL .ready

.defer_m17_06
  ; Hold CGRAM ($15) & HUD ($16) for 1 frame off visible $17==$06 (4 KB ZSOW sheet pair).
  LDA.b $15 : BEQ .m06_chk_hud
    LDA.b #$01 : STA.l HudTransfer_CgramPending
    STZ.b $15
.m06_chk_hud
  LDA.b $16 : BEQ .m06_done
    LDA.l HudTransfer_Stage : BNE .m06_clr_hud
      LDA.b #$10 : STA.l HudTransfer_Stage
  .m06_clr_hud
    STZ.b $16
.m06_done
  BRL .ready
}

; ---------------------------------------------------------
; HUD_NMIUpload_Staged (tail-called from HUD_NMIUpload_Dispatch when Stage >= $10)
; Entry: M=8, X=16, DBR=$00, VMAIN=$80, DMA0=$1801, A=HudTransfer_Stage.
; Out:   A=$01, M=8, X=16, DBR=$00, $4304=#$7E.
; ---------------------------------------------------------
HUD_NMIUpload_Staged:
{
  CMP.b #$11 : BNE + : BRL .stage_upper1 : +
  CMP.b #$12 : BNE + : BRL .stage_upper2 : +
  CMP.b #$13 : BNE + : BRL .stage_row26  : +

  ; --- Stage $10: Sync at most ONE dirty CHR group (<= 64 B) per VBlank ---
  ; Invalidate CHR caches once on module ($10) or submodule ($11) change.
  LDA.b $10 : CMP.l HudChrContext : BNE .inv_chr
if defined("HUD_DIRTY_WRAM_DEFINED")
  LDA.b $11 : CMP.l HudNmiLastSub : BEQ .chr_ctx_ok
else
  LDA.b $11 : BEQ .chr_ctx_ok
endif
.inv_chr
  LDA.b #$00 : STA.l HudChrCache
if defined("TRADING_QUEST_CHR_CACHE_DEFINED")
  STA.l HudTradeChrCache
endif
if defined("FORM_HUD_CHR_CACHE_DEFINED")
  STA.l HudActionChrCache
endif
  LDA.b $10 : STA.l HudChrContext
if defined("HUD_DIRTY_WRAM_DEFINED")
  LDA.b $11 : STA.l HudNmiLastSub
endif
.chr_ctx_ok

  ; Hidden HUD ($7EC73A == #$7F): force CHR reload on unhide, skip CHR DMA.
  LDA.l $7EC73A : CMP.b #$7F : BNE .chr_visible
    LDA.b #$00 : STA.l HudChrCache
if defined("TRADING_QUEST_CHR_CACHE_DEFINED")
    STA.l HudTradeChrCache
endif
if defined("FORM_HUD_CHR_CACHE_DEFINED")
    STA.l HudActionChrCache
endif
    BRL .stage_upper1

.chr_visible
  ; 1. Sun/Moon 32 B CHR ($70A0)
  LDY.w #HUD_StripAndMoonTiles&$FFFF
  LDX.w #$0002
  LDA.l TimeState.Hours
  CMP.b #$06 : BCC .chk_sunmoon
  CMP.b #$12 : BCS .chk_sunmoon
    LDY.w #HUD_StripAndSunTiles&$FFFF
    LDX.w #$0001
.chk_sunmoon
  TXA
  EOR.l HudChrCache : AND.b #$03 : BEQ .sunmoon_ok
    LDA.l HudChrCache : AND.b #$FC : STA.l HudChrCache
    TXA : ORA.l HudChrCache : STA.l HudChrCache
    LDX.w #$70A0 : STX.w $2116
    STY.w $4302
    LDA.b #HUD_StripAndSunTiles>>16 : STA.w $4304
    LDY.w #$0020 : STY.w $4305
    LDA.b #$01 : STA.w $420B
    REP #$20 : LDA.w #32 : JSL NmiArbiter_ForceSpend|$800000 : SEP #$20
    LDA.b #$7E : STA.w $4304
    LDA.b #$01 : RTL
.sunmoon_ok

  ; 2. FormHud CHR Step (Headers 32 B OR X-icon 64 B OR Y-icon 64 B)
if defined("FORM_HUD_ICONS_DEFINED")
  JSL FormHud_NmiUploadStep_Long|$800000
  BCC .form_ok
    LDA.b #$01 : RTL
.form_ok
endif

  ; 3. Trading Quest HUD CHR (64 B)
if defined("TRADING_QUEST_NMI_DEFINED")
  LDA.l TradingQuestStep : BEQ .trade_clr
    LDA.l HudTradeChrCache : PHA
    JSL TradingQuest_NmiHudChr_Long
    PLA : CMP.l HudTradeChrCache : BEQ .trade_ok
      LDA.b #$7E : STA.w $4304
      LDA.b #$01 : RTL
.trade_clr
  LDA.b #$00 : STA.l HudTradeChrCache
.trade_ok
endif

  ; 4. Roc's Cape HUD CHR (64 B)
if defined("ROCS_CAPE_DEFINED")
  LDA.l HudChrCache : PHA
  JSL RocsCape_HudIconNmiUpload|$800000
  PLA : EOR.l HudChrCache : BIT.b #$08 : BEQ .cape_ok
    LDA.b #$01 : RTL
.cape_ok
endif

  ; All CHR clean -> run Stage $11 immediately in this same VBlank!
.stage_upper1
  LDA.b #$80 : STA.w $2115
  LDX.w #$1801 : STX.w $4300
  LDA.b #$7E : STA.w $4304
  LDX.w $0219 : STX.w $2116
  LDX.w #$C700 : STX.w $4302
  ; End immediately before the X icon's top row. Stage $12 publishes both
  ; rows of both 2x2 icons together, even if another bind queues a repeat.
  LDX.w #$0070 : STX.w $4305
  LDA.b #$01 : STA.w $420B
  LDA.b #$12 : STA.l HudTransfer_Stage
  LDA.b #$01 : RTL

.stage_upper2
  REP #$20
  LDA.w $0219 : CLC : ADC.w #$0038 : STA.w $2116
  SEP #$20
  LDA.b #$7E : STA.w $4304
  LDX.w #$C770 : STX.w $4302
  LDX.w #$00AA : STX.w $4305
  LDA.b #$01 : STA.w $420B
  LDA.b #$13 : STA.l HudTransfer_Stage
  LDA.b #$01 : RTL

.stage_row26
  ; Last 48 bytes of the $014A-byte upper tilemap. Even a cold mounted
  ; refresh totals only 158 bytes here (48 + 26 + 20 + 64).
  REP #$20
  LDA.w $0219 : CLC : ADC.w #$008D : STA.w $2116
  SEP #$20
  LDA.b #$7E : STA.w $4304
  LDX.w #$C81A : STX.w $4302
  LDY.w #$0030 : STY.w $4305
  LDA.b #$01 : STA.w $420B
  assert HudClockBuffer == HudCornerBufferEnd
  LDX.w #HudCornerBuffer&$FFFF
  LDA.l $7EC73A : CMP.b #$7F : BNE .r26_shown
    LDX.w #$C700
.r26_shown
  STX.w $4302
  LDY.w #$6342 : STY.w $2116                    ; BG3 row 26, cols 2-6 (rupees)
  LDY.w #$000A : STY.w $4305
  LDA.b #$01 : STA.w $420B
  LDY.w #$635C : STY.w $2116                    ; BG3 row 26, cols 28-29 (keys)
  LDY.w #$0004 : STY.w $4305
  STA.w $420B
  LDY.w #$634D : STY.w $2116                    ; BG3 row 26, cols 13-18 (clock)
  LDY.w #$000C : STY.w $4305
  STA.w $420B

if defined("ENABLE_HORSE_FORM") && defined("HORSE_CARROT_CHR_DEFINED")
if !ENABLE_HORSE_FORM == 1
  CPX.w #$C700 : BNE + : BRL .r26_carrots_hidden : +
  LDA.l Horse_HudState : BNE + : BRL .r26_done : +
  BMI + : BRL .r26_carrots_blank : +
  LDA.l $7E02B2 : CMP.b #$09 : BEQ + : BRL .r26_carrots_blank : +
    LDA.b #$7E : STA.w $4304
    LDY.w #HudCarrotTopBuffer&$FFFF : STY.w $4302
    LDY.w #$630E : STY.w $2116
    LDY.w #$000A : STY.w $4305
    LDA.b #$01 : STA.w $420B
    LDY.w #$632E : STY.w $2116
    LDY.w #$000A : STY.w $4305
    STA.w $420B
    REP #$20 : LDA.w #20 : JSL NmiArbiter_ForceSpend|$800000 : SEP #$20
    LDA.l HudChrCache : BPL + : BRL .r26_done : +
      ORA.b #$80 : STA.l HudChrCache
      LDA.b #Horse_CarrotFullChr>>16 : STA.w $4304
      LDY.w #Horse_CarrotFullChr&$FFFF : STY.w $4302
      LDY.w #$7A48 : STY.w $2116
      LDY.w #$0020 : STY.w $4305
      LDA.b #$01 : STA.w $420B
      LDY.w #Horse_CarrotEmptyChr&$FFFF : STY.w $4302
      LDY.w #$7A10 : STY.w $2116
      LDY.w #$0020 : STY.w $4305
      STA.w $420B
      REP #$20 : LDA.w #64 : JSL NmiArbiter_ForceSpend|$800000 : SEP #$20
      LDA.b #$7E : STA.w $4304
    BRL .r26_done

.r26_carrots_hidden
  LDA.l Horse_HudState : BEQ .r26_done
  BPL .r26_carrots_blank
    LDA.b #$8F : STA.l Horse_HudState
  BRA .r26_carrots_blank_keep

.r26_carrots_blank
  LDA.b #$00 : STA.l Horse_HudState
.r26_carrots_blank_keep
  LDA.b #$7E : STA.w $4304
  LDY.w #$C700 : STY.w $4302
  LDY.w #$630E : STY.w $2116
  LDY.w #$000A : STY.w $4305
  LDA.b #$01 : STA.w $420B
  LDY.w #$C700 : STY.w $4302
  LDY.w #$632E : STY.w $2116
  LDY.w #$000A : STY.w $4305
  STA.w $420B
  REP #$20 : LDA.w #20 : JSL NmiArbiter_ForceSpend|$800000 : SEP #$20
endif
endif

.r26_done
if defined("HUD_DIRTY_WRAM_DEFINED")
  LDA.b $10 : STA.l HudNmiLastMode
  LDA.b $11 : STA.l HudNmiLastSub
  LDA.l $7EC73A : STA.l HudNmiLastHide
  LDA.b $1B : BNE .r26_timer_off
  LDA.w $04B4 : BMI .r26_timer_off
    LDA.b #$01 : BRA .r26_store_dirty
.r26_timer_off
  LDA.b #$00
.r26_store_dirty
  STA.l HudBufferDirty
endif
  LDA.l HudTransfer_Repeat : BEQ .r26_finish
    LDA.b #$00 : STA.l HudTransfer_Repeat
    LDA.b #$10 : STA.l HudTransfer_Stage
    LDA.b #$01 : RTL
.r26_finish
  LDA.b #$00 : STA.l HudTransfer_Stage
  LDA.b #$01 : RTL
}

; ---------------------------------------------------------
; Horse_AnimBgEmitStaged_Long (Bank $6C, FastROM $EC):
; Entry: M=8, X=16, DBR=$00, $4304=#$7E, $4302=$0ADC.
; Emits animated-tile replay ($0ADC->$0134, 1,024 B) across EIGHT 128 B VBlank
; stages using Slot1_ArbiterSpare ($7E023D) while keeping Horse_AnimCacheValid=#$5B
; (100% compatible with Horse_AnimBgShouldSkip). Finishes in 8 frames (matching
; ALTTP's 8-frame tile-animation cadence) and stays <= 261 vpos on Ranch $00.
; ---------------------------------------------------------
Horse_AnimBgEmitStaged_Long:
{
  LDA.l Horse_AnimCacheValid : CMP.b #$5B : BEQ .anim_cont
    ; Stage 0: +$0000 (128 B) -> $0134+$0000
    LDX.w $0134 : STX.w $2116
    LDX.w #$0080 : STX.w $4305
    LDA.b #1 : STA.w $420B
    LDA.b #$5B : STA.l Horse_AnimCacheValid
    LDA.b #$01 : STA.l Slot1_ArbiterSpare
    RTL

.anim_cont
  LDA.l Slot1_ArbiterSpare
  BEQ .s1
  CMP.b #$08 : BCS .s1
  BRA .have_s
.s1
  LDA.b #$01
.have_s
  PHA                                   ; 1,S = sub-stage s (1..7)
  REP #$20
  AND.w #$0007
  XBA : LSR                             ; s * $0080 (byte offset)
  PHA                                   ; 1,S = s*$0080, 3,S = s
  CLC : ADC.w $0ADC : STA.w $4302
  PLA : LSR                             ; s * $0040 (VRAM word offset)
  CLC : ADC.w $0134 : STA.w $2116
  SEP #$20
  LDX.w #$0080 : STX.w $4305
  LDA.b #1 : STA.w $420B
  LDX.w $0ADC : STX.w $4302
  PLA : INC A                           ; next sub-stage (2..8)
  CMP.b #$08 : BCS .anim_done
    STA.l Slot1_ArbiterSpare
    RTL
.anim_done
  LDA.b #$00 : STA.l Slot1_ArbiterSpare
  LDA.b $11 : BNE .tr_reset
    LDA.b #$5A
    BRA .store_valid
.tr_reset
  LDA.b #$00
.store_valid
  STA.l Horse_AnimCacheValid
  RTL
}

if defined("HORSE_NPC_NS_TAILS") && defined("Horse_NpcHeadOffset")
; ---------------------------------------------------------
; Horse_NpcDmaStaged_Long (Bank $6C, FastROM $EC):
; Entry: M=8, X=16, DBR=$00. Preserves M=8, X=16, DBR=$00.
; Uploads parked Ranch NPC cells ($5000..$51FF, 1,024 B) across EIGHT 128 B
; single-channel CH0 VBlank stages using Slot1_ArbiterSpare+1 ($7E023E),
; cutting peak Ranch NPC DMA from 512 B -> 128 B so every frame fits <= 261.
; ---------------------------------------------------------
Horse_NpcStageSrcOff:
  dw $0000, $0080, $0000, $0080, $0100, $0180, $0100, $0180

Horse_NpcDmaStaged_Long:
{
  LDA.l Nmi_CustomDmaUsed : BEQ + : RTL : +
  REP #$20 : LDA.w #128 : JSL NmiArbiter_TrySpend|$800000 : SEP #$20
  BCC + : RTL : +
  LDA.b #$01 : STA.l Nmi_CustomDmaUsed
  LDA.b #HorseGraphics>>16 : STA.w $4304
  LDA.l Horse_NpcFrame
  CMP.b #12 : BEQ .npc_north
  CMP.b #13 : BEQ .npc_south
    LDX.w #HorseGraphics+!Horse_NpcHeadOffset
    LDY.w #HorseNpcTail
    BRA .npc_dma
.npc_north
    LDX.w #HorseGraphics+$0A80
    LDY.w #HorseNpcNorthTail
    BRA .npc_dma
.npc_south
    LDX.w #HorseGraphics
    LDY.w #HorseNpcSouthTail
.npc_dma
  ; X = head src, Y = tail src
  LDA.l Horse_NpcFrame : ORA.b #$80
  CMP.l Horse_NpcUploadedFrame : BEQ .npc_cont
    ; Stage 0: head+$0000 (128 B) -> $5000
    STX.w $4302
    LDY.w #$5000 : STY.w $2116
    LDX.w #$0080 : STX.w $4305
    LDA.b #$01 : STA.w $420B
    LDA.l Horse_NpcFrame : ORA.b #$80 : STA.l Horse_NpcUploadedFrame
    LDA.b #$01 : STA.l Slot1_ArbiterSpare+1
    BRA .npc_done
.npc_cont
  LDA.l Slot1_ArbiterSpare+1
  BEQ .npc_s1
  CMP.b #$08 : BCS .npc_s1
  BRA .npc_have_s
.npc_s1
  LDA.b #$01
.npc_have_s
  PHA                                   ; 1,S = stage s (1..7)
  BIT.b #$02 : REP #$20 : BEQ .base_x
    TYA : BRA .add_off
.base_x
    TXA
.add_off
  PHA                                   ; 1,S = 16-bit base, 3,S = s
  LDA 3, S : AND.w #$0007 : ASL : TAX
  PLA : CLC : ADC.l Horse_NpcStageSrcOff, X : STA.w $4302
  ; Compute VRAM addr = $5000 + s * $0040
  LDA 1, S : AND.w #$0007 : XBA : LSR : LSR : CLC : ADC.w #$5000 : STA.w $2116
  SEP #$20
  LDX.w #$0080 : STX.w $4305
  LDA.b #$01 : STA.w $420B
  PLA : INC A
  CMP.b #$08 : BCS .npc_finish
    STA.l Slot1_ArbiterSpare+1
    BRA .npc_done
.npc_finish
  LDA.b #$00 : STA.l Slot1_ArbiterSpare+1
  LDA.l Horse_NpcFrame : STA.l Horse_NpcUploadedFrame
.npc_done
  LDA.b #$7E : STA.w $4304
  RTL
}
endif

HudTransfer_Bank6CEnd:
assert pc() <= $6CC000, "HudTransfer Bank $6C slice overlapped Wardrobe ($6CC000)"
print "Bank6C HudTransfer End:           ", pc, " (", dec($6CC000-pc()), " B free before $6CC000)"

pullpc

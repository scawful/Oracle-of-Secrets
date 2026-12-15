; ============================================================================
; Eon Abyss GBC NPCs & Village/Trading Props (Lane 9: abyss-gbc-npcs)
; ============================================================================
; Credits:
;   - DragonDePlatino : Goron, Anouki, Kokiri, Picori, Skull Kid, Rito,
;                       Guard, Happy Mask Salesman, Deku Scrub, Keaton, Moblin
;   - Mister Mike     : Guru-Guru & Windmill Blades, Syrup, Dr. Left, Ingo,
;                       Cats, Cuccos, Portals, Trading Props, Fairies, Zelda, Saria
;   - Darth RPG       : Lynna City NPCs
;   - MoonSuccubus    : Saria (Link's Awakening-style edits)
;   - Thunder Wool    : Ravio's Shop & props
;
; Architecture & Isolation Invariants:
;   - Code lives strictly in Bank $73 ($73:8000..$73:FFFF).
;   - Compressed 3bpp runtime sheets & palettes live strictly in Bank $74
;     ($74:8000..$74:FFFF).
;   - Zero delta in Bank $2B / Bank $2C. Zero edits to Core/nmi_arbiter.asm.
;     Zero Slot1Owner_* claims (never collides with Maple on Slot 1).
;   - Strictly gated on WORLDFLAG ($7EF3CA) == #$40 (Eon Abyss).
;     Light World ($00) and Special Overworld ($80) execute 100% original paths.
;   - Co-resident VRAM / palette safety:
;       * Pack 4/5 (OW $51/$55/$57/$5B/$5E/$76) use slot_mode=1 ($C0..$DF only)
;         so Darknut ($E0..$FF) is untouched.
;       * Pack 6 in Room $123 (slot_mode=2) and Room $102 (Vasu $D7 uses $3B/SP5)
;         preserve SP5 so Puffstool/PolsVoice ($123) and Vasu ($102) keep native colors.
;       * Only C1..C7 of SP5/SP6 are written ($7EC4A2..AE / $7EC4C2..CE),
;         preserving Sword/Shield (C9..C15 of SP5) and Gloves (C9..C15 of SP6).
; ============================================================================

!AbyssNpc_WorldFlag      = $7EF3CA
!AbyssNpc_LastSprSet3    = $7EC2FF
!AbyssNpc_PalB5          = $7EC4A0
!AbyssNpc_Pal5           = $7EC6A0
!AbyssNpc_PalB6          = $7EC4C0
!AbyssNpc_Pal6           = $7EC6C0

!AbyssNpc_Bank00RTL      = $00E33A
!AbyssNpc_Do3To4Low16    = $00DFB8
!AbyssNpc_IncVramUpload  = $00DEFF
!AbyssNpc_OamAlloc       = $06F864
!AbyssNpc_DrawShadow     = $06DC54

!AbyssNpc_PackWindmill   = $00
!AbyssNpc_PackSyrup      = $01
!AbyssNpc_PackFairies    = $02
!AbyssNpc_PackArgueBros  = $03
!AbyssNpc_PackOwDragon   = $04
!AbyssNpc_PackOwAnimals  = $05
!AbyssNpc_PackIndoorTown = $06
!AbyssNpc_PackShowcase   = $07

!AbyssNpc_SlotFull       = $00 ; Upload $0C..$0F ($C0..$FF)
!AbyssNpc_SlotLowOnly    = $01 ; Upload $0C..$0D ($C0..$DF) only
!AbyssNpc_SlotHighOnly   = $02 ; Upload $0E..$0F ($E0..$FF) only

pushpc

; ----------------------------------------------------------------------------
; Vanilla Bank $05 / $06 / $0D / $1E Hooks (Fixed-place, 0 expansion in $2B/$2C)
; ----------------------------------------------------------------------------
; ArgueBros ($32): replace JSL SpriteDraw_ArguingBros ($05DCA2) = exact 4 bytes
assert read4($05E019) == $05DCA222, "Unexpected $05:E019 hook bytes"
org $05E019 ; @hook module=Sprites name=AbyssGbcNpc_ArgueBros_Draw kind=jsl target=AbyssGbcNpc_ArgueBros_Draw expected_m=8 expected_x=8 expected_exit_m=8 expected_exit_x=8 protected_size=4
  JSL AbyssGbcNpc_ArgueBros_Draw

; FortuneTeller ($31): replace first 5 bytes of SpriteDraw_FortuneTeller ($0DD49F)
assert read4($0DD49F) == $C90DD0BD, "Unexpected $0D:D49F hook bytes"
assert read1($0DD4A3) == $09, "Unexpected $0D:D4A3 CMP operand"
org $0DD49F ; @hook module=Sprites name=AbyssGbcNpc_Fortune_Draw kind=jml target=AbyssGbcNpc_Syrup_Draw expected_m=8 expected_x=8 expected_exit_m=8 expected_exit_x=8 protected_size=5
  JML AbyssGbcNpc_Syrup_Draw
  NOP

; Shopkeeper ($BB): replace JSL $06DBF0 in Shopkeeper state 0 ($1E:EF1B) & state 1 ($1E:EF94)
; (Leaves Sprite $87 at $1E:C279 and Sprite $86 at $1E:C103 100% untouched!)
assert read4($1EEF1B) == $06DBF022, "Unexpected $1E:EF1B Shopkeeper state 0 draw bytes"
org $1EEF1B ; @hook module=Sprites name=AbyssGbcNpc_Shopkeeper_Draw0 kind=jsl target=AbyssGbcNpc_Shopkeeper_Draw expected_m=8 expected_x=8 expected_exit_m=8 expected_exit_x=8 protected_size=4
  JSL AbyssGbcNpc_Shopkeeper_Draw

assert read4($1EEF94) == $06DBF022, "Unexpected $1E:EF94 Shopkeeper state 1 draw bytes"
org $1EEF94 ; @hook module=Sprites name=AbyssGbcNpc_Shopkeeper_Draw1 kind=jsl target=AbyssGbcNpc_Shopkeeper_Draw expected_m=8 expected_x=8 expected_exit_m=8 expected_exit_x=8 protected_size=4
  JSL AbyssGbcNpc_Shopkeeper_Draw

; BombShopGuy ($B5): replace first 6 bytes of $1E:E2C6 (`LDA #$01 : STA $06 : STZ $07`)
assert read4($1EE2C6) == $068501A9, "Unexpected $1E:E2C6 BombShop draw bytes"
assert read2($1EE2CA) == $0764, "Unexpected $1E:E2CA BombShop draw bytes"
assert read4($1EE2E4) == $06DC5422, "Unexpected $1E:E2E4 BombShop shadow bytes"
org $1EE2C6 ; @hook module=Sprites name=AbyssGbcNpc_BombShop_Draw kind=jml target=AbyssGbcNpc_BombShop_Draw expected_m=8 expected_x=8 expected_exit_m=8 expected_exit_x=8 protected_size=6
  JML AbyssGbcNpc_BombShop_Draw
  NOP
  NOP

; Smithy/Dwarf ($1A): replace first 6 bytes of $06:B308 (`LDA #$01 : STA $06 : STZ $07`)
assert read4($06B308) == $068501A9, "Unexpected $06:B308 Smithy draw bytes"
assert read2($06B30C) == $0764, "Unexpected $06:B30C Smithy draw bytes"
org $06B308 ; @hook module=Sprites name=AbyssGbcNpc_Smithy_Draw kind=jml target=AbyssGbcNpc_Smithy_Draw expected_m=8 expected_x=8 expected_exit_m=8 expected_exit_x=8 protected_size=6
  JML AbyssGbcNpc_Smithy_Draw
  NOP
  NOP

; Vanilla Bank $06 Sprite Main pointer routing ($0B, $1F, $28, $E3 -> $FFF8 SpriteActiveExp_MainLong)
assert read1($06DC5B) == $6B, "Expected Bank $06 RTL at $06:DC5B"
org $069283+($0B*2) : dw $FFF8
org $069283+($1F*2) : dw $FFF8
org $069283+($28*2) : dw $FFF8
org $069283+($E3*2) : dw $FFF8

; Bank $30 NewSprRoutinesLong dispatch overrides:
;   - $0B/$1F/$28/$E3 are vanilla ALTTP NPC slots in sprite_new_table.asm
; Custom Oracle NPCs ($25 EonDog, $A0 DekuScrub, $B2 WindmillGuy, $C8 GreatFairy,
; $D7 Vasu, $E8 MaskSalesman, $F2 Goron) are intentionally left unhooked so
; their existing custom art & logic stay 100% intact across all worlds.
org NewSprRoutinesLong+($0B*3) : dl AbyssGbcNpc_Cucco_Main ; @manifest-org-bank=$30
org NewSprRoutinesLong+($1F*3) : dl AbyssGbcNpc_SickKid_Main ; @manifest-org-bank=$30
org NewSprRoutinesLong+($28*3) : dl AbyssGbcNpc_HintNpc_Main ; @manifest-org-bank=$30
org NewSprRoutinesLong+($E3*3) : dl AbyssGbcNpc_SmallFairy_Main ; @manifest-org-bank=$30

; ============================================================================
; Bank $73: Code & Draw Handlers ($73:8000..$73:FFFF)
; ============================================================================
org $738000 ; @manifest-org-bank=$73
AbyssGbcNpc_CodeStart:

; ----------------------------------------------------------------------------
; AbyssGbcNpc_IsAbyss: Carry set iff WORLDFLAG ($7EF3CA) == #$40 (M=8)
; ----------------------------------------------------------------------------
AbyssGbcNpc_IsAbyss:
  LDA.l !AbyssNpc_WorldFlag
  CMP.b #$40
  BEQ .yes
  CLC
  RTL
.yes:
  SEC
  RTL

; ----------------------------------------------------------------------------
; AbyssGbcNpc_DecompressLZ2 (M=8, X=8/16 on entry, DBR=$00)
; Input: A = pack_id (0..7)
; Output: $7F4000..$7F45FF decompressed 3bpp sheet
; Preserves nothing except DBR=$00 and processor flags.
; ----------------------------------------------------------------------------
AbyssGbcNpc_DecompressLZ2:
  PHP
  PHB
  REP #$30
  AND.w #$00FF
  STA.b $00
  ASL A
  CLC
  ADC.b $00
  TAX
  LDA.l AbyssGbcNpc_PackPtrs, X
  STA.b $00
  LDA.l AbyssGbcNpc_PackPtrs+1, X
  STA.b $01
  SEP #$20
  PEA.w $7F7F
  PLB
  PLB                  ; DBR = $7F for fast $4000,X / $4000,Y writes & reads
  LDY.w #$0000
  LDX.w #$0000

.next_cmd:
  LDA.b [$00], Y
  INY
  CMP.b #$FF
  BNE .not_done
  JMP .done
.not_done:
  PHA
  AND.b #$E0
  CMP.b #$E0
  BNE .short_hdr
  PLA
  PHA
  AND.b #$1C
  LSR
  LSR
  STA.b $03            ; cmd (0..4)
  PLA
  AND.b #$03
  XBA
  LDA.b [$00], Y
  INY
  REP #$20
  INC A
  STA.b $04            ; 16-bit length (1..1024)
  SEP #$20
  BRA .dispatch

.short_hdr:
  PLA
  PHA
  LSR #5
  STA.b $03            ; cmd (0..4)
  PLA
  AND.b #$1F
  INC A
  STA.b $04
  STZ.b $05

.dispatch:
  LDA.b $03
  BEQ .cmd0
  DEC A
  BEQ .cmd1
  DEC A
  BEQ .cmd2
  DEC A
  BEQ .cmd3
  BRA .cmd4

.cmd0:
  LDA.b [$00], Y
  INY
  STA.w $4000, X
  INX
  REP #$20
  DEC.b $04
  SEP #$20
  BNE .cmd0
  BRA .next_cmd

.cmd1:
  LDA.b [$00], Y
  INY
  STA.b $06
.c1_lp:
  LDA.b $06
  STA.w $4000, X
  INX
  REP #$20
  DEC.b $04
  SEP #$20
  BNE .c1_lp
  BRA .next_cmd

.cmd2:
  LDA.b [$00], Y
  INY
  STA.b $06
  LDA.b [$00], Y
  INY
  STA.b $07
.c2_lp:
  LDA.b $06
  STA.w $4000, X
  INX
  REP #$20
  DEC.b $04
  SEP #$20
  BNE +
  JMP .next_cmd
+
  LDA.b $07
  STA.w $4000, X
  INX
  REP #$20
  DEC.b $04
  SEP #$20
  BNE .c2_lp
  JMP .next_cmd

.cmd3:
  LDA.b [$00], Y
  INY
  STA.b $06
.c3_lp:
  LDA.b $06
  STA.w $4000, X
  INX
  INC.b $06
  REP #$20
  DEC.b $04
  SEP #$20
  BNE .c3_lp
  JMP .next_cmd

.cmd4:
  REP #$20
  LDA.b [$00], Y
  INY
  INY
  STA.b $06
  SEP #$20
  PHY
  LDY.b $06
.c4_lp:
  LDA.w $4000, Y
  INY
  STA.w $4000, X
  INX
  REP #$20
  DEC.b $04
  SEP #$20
  BNE .c4_lp
  PLY
  JMP .next_cmd

.done:
  PLB                  ; restore DBR=$00
  PLP
  RTL

; Helper that calls Bank $00 Do3To4Low16Bit and returns via Bank $00 RTL
AbyssGbcNpc_CallDo3To4:
  SEP #$20
  LDA.b #$7F
  STA.b $02
  STA.b $05
  REP #$30
  LDA.w #$4000
  LDX.w #$1800
  LDY.w #$0040
  PEA.w !AbyssNpc_Bank00RTL-1
  JML !AbyssNpc_Do3To4Low16

; ----------------------------------------------------------------------------
; AbyssGbcNpc_SyncPalettes (DBR=$00, M=8, X=8/16 on entry)
; Input: $00 = pack_id (0..7), $01 = slot_mode (0..2)
; Syncs C1..C7 of SP5/SP6 (preserving Sword/Shield C9..C15 of SP5 and Gloves of SP6).
; In Room $123 (slot_mode=2 / $A0=$23 & $A1=1), leaves SP5 intact for PolsVoice!
; ----------------------------------------------------------------------------
AbyssGbcNpc_SyncPalettes:
  PHP
  PHB
  PEA.w $7E7E
  PLB
  PLB                  ; DBR = $7E for 16-bit $C4A0+2,Y / $C6A0+2,Y addressing
  SEP #$30
  LDX.b $00
  LDA.b $01
  CMP.b #!AbyssNpc_SlotHighOnly
  BEQ .skip_pal5       ; Preserve SP5 in Room $123 (PolsVoice uses $3B / pal 5)
  LDA.b $1B
  BEQ .sync_pal5
  REP #$20
  LDA.b $A0
  CMP.w #$0102
  SEP #$20
  BEQ .skip_pal5       ; Preserve SP5 in Room $0102 (Vasu uses $3B / aux[03]; Saria uses SP6 $2D)
.sync_pal5:

  ; --- Sync SP5 C1..C7 ---
  LDA.l AbyssGbcNpc_PackPal5Id, X
  JSR .calc_pal_off    ; -> X = pal_id * 14 (word byte offset in Pal7Tables)
  PHX
  REP #$20
  LDY.b #$00
.cmp5:
  LDA.l AbyssGbcNpc_Pal7Tables, X
  if defined("COLORSUB_LUT_DEFINED")
    JSR .expected_color
  endif
  CMP.w $C6A0+2, Y
  BNE .write_pal5_pop
  INX
  INX
  INY
  INY
  CPY.b #$0E
  BNE .cmp5
  PLX
  BRA .check_pal6

.write_pal5_pop:
  PLX
  LDY.b #$00
.p5_lp:
  LDA.l AbyssGbcNpc_Pal7Tables, X
  if defined("COLORSUB_LUT_DEFINED")
    JSR .expected_color
  endif
  STA.w $C4A0+2, Y
  STA.w $C6A0+2, Y
  INX
  INX
  INY
  INY
  CPY.b #$0E
  BNE .p5_lp
  SEP #$20
  LDA.b #$01
  STA.b $15

.check_pal6:
  SEP #$30
.skip_pal5:
if !ENABLE_D8_FARORE_GRAPHICS == 1
  ; D8 Farore draws with OBJ6 C1..C7 in her rooms; the fairy pack there
  ; draws only with SP5, so its SP6 sync would just repaint her.
  JSL D8Farore_IsMember : BCS .pal_done
endif
  LDX.b $00
  LDA.l AbyssGbcNpc_PackPal6Id, X
  JSR .calc_pal_off
  PHX
  REP #$20
  LDY.b #$00
.cmp6:
  LDA.l AbyssGbcNpc_Pal7Tables, X
  if defined("COLORSUB_LUT_DEFINED")
    JSR .expected_color
  endif
  CMP.w $C6C0+2, Y
  BNE .write_pal6_pop
  INX
  INX
  INY
  INY
  CPY.b #$0E
  BNE .cmp6
  PLX
  BRA .pal_done

.write_pal6_pop:
  PLX
  LDY.b #$00
.p6_lp:
  LDA.l AbyssGbcNpc_Pal7Tables, X
  if defined("COLORSUB_LUT_DEFINED")
    JSR .expected_color
  endif
  STA.w $C4C0+2, Y
  STA.w $C6C0+2, Y
  INX
  INX
  INY
  INY
  CPY.b #$0E
  BNE .p6_lp
  SEP #$20
  LDA.b #$01
  STA.b $15

.pal_done:
  PLB
  PLP
  RTL

if defined("COLORSUB_LUT_DEFINED")
; M=16, X=8: Input A = raw BGR555 -> Output A = outdoor Day/Night-tinted BGR555
; (matching LoadDayNightPaletteEffect outdoors in modules $05..$11). Preserves X, Y.
.expected_color:
  STA.l TimeState.SubColor
  LDA.b $1B : AND.w #$00FF : BNE .exp_raw
  LDA.b $10 : AND.w #$00FF
  SEC : SBC.w #$0005
  CMP.w #$000D : BCS .exp_raw
    PHX
    JSL ColorSubEffect_Full64KLUT|$800000
    PLX
    RTS
.exp_raw:
  LDA.l TimeState.SubColor
  RTS
endif

; M=8, X=8: Input A = pal_id (0..4) -> returns X = A * 14
.calc_pal_off:
  STA.b $02
  ASL A                ; 2
  STA.b $03
  ASL A                ; 4
  ASL A                ; 8
  CLC
  ADC.b $03            ; 10
  CLC
  ADC.b $03            ; 12
  CLC
  ADC.b $03            ; 14
  TAX
  RTS

; ----------------------------------------------------------------------------
; AbyssGbcNpc_EnsurePack (M=8, X=8 on entry; preserves sprite slot X in caller)
; Input: $06 = pack_id (0..7), $07 = slot_mode (0=full, 1=low $C0..$DF, 2=high $E0..$FF)
; Output: Carry set (SEC) when VRAM & palettes are ready to emit OAM;
;         Carry clear (CLC) while staging or when not in Eon Abyss ($40).
; ----------------------------------------------------------------------------
AbyssGbcNpc_EnsurePack:
  PHB
  PEA.w $0000
  PLB
  PLB
  SEP #$30
  PHX
  ; D8 boss room $0096 owns SP-5/SP-6 and the sprite sheet upload. The $00A6
  ; Fairy keeps drawing through the door scroll into it; resyncing its pack
  ; there repainted the boss rows every frame until the scroll ended.
  LDA.b $1B : BEQ .not_boss_room
  LDA.b $A1 : BNE .not_boss_room
  LDA.b $A0 : CMP.b #$96 : BEQ .not_ready
.not_boss_room:
  LDA.l !AbyssNpc_WorldFlag
  CMP.b #$40
  BEQ .in_abyss
.not_ready:
  PLX
  PLB
  CLC
  RTL

.in_abyss:
  ; Build current area key in $02 (lo) and $03 (hi)
  LDA.b $1B
  BNE .indoors
  LDA.b $8A
  STA.b $02
  LDA.b #$80
  STA.b $03
  BRA .check_cache
.indoors:
  LDA.b $A0
  STA.b $02
  LDA.b $A1
  STA.b $03

.check_cache:
  LDA.b $06
  ORA.b #$90
  CMP.l !AbyssNpc_LastSprSet3
  BNE .reload
  LDA.b $06
  CMP.l AbyssNpc_LoadedPack
  BNE .reload
  LDA.b $02
  CMP.l AbyssNpc_AreaKeyLo
  BNE .reload
  LDA.b $03
  CMP.l AbyssNpc_AreaKeyHi
  BNE .reload
  LDA.b $07
  CMP.l AbyssNpc_VramMode
  BEQ .cache_hit

.reload:
  LDA.b $06
  STA.l AbyssNpc_LoadedPack
  ORA.b #$90
  STA.l !AbyssNpc_LastSprSet3
  LDA.b $02
  STA.l AbyssNpc_AreaKeyLo
  LDA.b $03
  STA.l AbyssNpc_AreaKeyHi
  LDA.b $07
  STA.l AbyssNpc_VramMode

  LDA.b $06
  PHA
  LDA.b $07
  PHA
  LDA.b $06
  JSL AbyssGbcNpc_DecompressLZ2
  JSL AbyssGbcNpc_CallDo3To4
  SEP #$30
  PLA
  STA.b $07
  PLA
  STA.b $06

  LDA.b $07
  CMP.b #!AbyssNpc_SlotHighOnly
  BEQ .start_high
  LDA.b #$0C
  STA.w $0412
  BRA .step_vram
.start_high:
  LDA.b #$0E
  STA.w $0412
  BRA .step_vram

.cache_hit:
  ; Enforce low-half stop at $0E before stepping
  LDA.b $07
  CMP.b #!AbyssNpc_SlotLowOnly
  BNE .chk_done
  LDA.w $0412
  CMP.b #$0E
  BNE .chk_done
  LDA.b #$10
  STA.w $0412

.chk_done:
  LDA.w $0412
  CMP.b #$10
  BCS .vram_ready

.step_vram:
  LDA.b $19
  BNE .wait_vram
  PHX
  PHY
  JSL !AbyssNpc_IncVramUpload
  PLY
  PLX
  ; If low-half mode just queued $0D -> $0E, promote to $10 and wait 1 NMI for DMA
  LDA.b $07
  CMP.b #!AbyssNpc_SlotLowOnly
  BNE .wait_vram
  LDA.w $0412
  CMP.b #$0E
  BCC .wait_vram
  LDA.b #$10
  STA.w $0412
  BRA .wait_vram

.wait_vram:
  ; Sync palettes early even while staging
  LDA.b $06
  STA.b $00
  LDA.b $07
  STA.b $01
  JSL AbyssGbcNpc_SyncPalettes
  PLX
  PLB
  CLC
  RTL

.vram_ready:
  LDA.b $06
  STA.b $00
  LDA.b $07
  STA.b $01
  JSL AbyssGbcNpc_SyncPalettes
  PLX
  PLB
  SEC
  RTL

; ----------------------------------------------------------------------------
; AbyssGbcNpc_PrepOam: (DBR=$00, M=8, X=SprSlot)
; Input: A = desired OAM slot count (1..8)
; Output:
;   $00..$01 = Sprite screen X (16-bit)
;   $02..$03 = Sprite screen Y - altitude $0F70,X (16-bit)
;   ($90), ($92) allocated via Sprite_OAM_AllocateDeferToPlayer
;   Y = #$00 (first OAM slot offset)
; ----------------------------------------------------------------------------
AbyssGbcNpc_PrepOam:
  DEC A
  AND.b #$1F
  STA.b $04
  LDA.w $0E40, X
  PHA
  AND.b #$E0
  ORA.b $04
  STA.w $0E40, X
  JSL !AbyssNpc_OamAlloc
  PLA
  STA.w $0E40, X
  BRA AbyssGbcNpc_PrepCoords

; Allocate (A + 1) OAM slots and keep ($0E40,X & $1F) == A so a trailing
; Sprite_DrawShadow writes its shadow to slot A instead of overwriting slot < A!
AbyssGbcNpc_PrepOamShadow:
  AND.b #$1F
  STA.b $04
  LDA.w $0E40, X
  AND.b #$E0
  ORA.b $04
  STA.w $0E40, X
  JSL !AbyssNpc_OamAlloc

AbyssGbcNpc_PrepCoords:
  STZ.w $0F00, X
  LDA.w $0D10, X
  STA.b $00
  LDA.w $0D30, X
  STA.b $01
  LDA.w $0F70, X
  STA.b $04
  STZ.b $05
  REP #$20
  LDA.b $00
  SEC
  SBC.b $E2
  STA.b $00
  SEP #$20
  ; Read sprite world Y (0D00,X low, 0D20,X high) cleanly
  LDA.w $0D00, X
  STA.b $02
  LDA.w $0D20, X
  STA.b $03
  REP #$20
  LDA.b $02
  SEC
  SBC.b $E8
  SEC
  SBC.b $04            ; subtract altitude $0F70,X (jumps/bobs)
  STA.b $02
  SEP #$20
  LDY.b #$00
  RTS

; ----------------------------------------------------------------------------
; AbyssGbcNpc_EmitOam: (DBR=$00, M=8, X=SprSlot, Y=OAM offset 0,4,8...)
; Matches WorkspaceNpc_EmitOam 9-bit X + Y clipping exactly; leaves Y += 4.
; Inputs:
;   $08..$09 : 16-bit screen X
;   $0A..$0B : 16-bit screen Y
;   $0C      : size ($00 = 8x8, $02 = 16x16)
;   $0D      : OAM props (palette/prio/page/flip)
;   $0E      : OAM char index ($C0..$FF)
; ----------------------------------------------------------------------------
AbyssGbcNpc_EmitOam:
  LDA.b $09
  BEQ .x_zero_hi
  CMP.b #$FF
  BNE .hide_tile
  LDA.b $0C
  BNE .clip16
  LDA.b $08
  CMP.b #$F9
  BCC .hide_tile
  BRA .x_neg_ok
.clip16:
  LDA.b $08
  CMP.b #$F1
  BCC .hide_tile
.x_neg_ok:
  STA.b ($90), Y
  LDA.b $0C
  ORA.b #$01
  STA.b $0F
  BRA .check_y

.x_zero_hi:
  LDA.b $08
  STA.b ($90), Y
  LDA.b $0C
  STA.b $0F

.check_y:
  INY
  LDA.b $0B
  BNE .hide_y
  LDA.b $0A
  CMP.b #$E0
  BCS .hide_y
  STA.b ($90), Y
  BRA .write_chr

.hide_tile:
  LDA.b #$00
  STA.b ($90), Y
  INY
.hide_y:
  LDA.b #$F0
  STA.b ($90), Y
  STZ.b $0F

.write_chr:
  INY
  LDA.b $0E
  STA.b ($90), Y
  INY
  LDA.b $0D
  STA.b ($90), Y
  PHY
  TYA
  LSR #2
  TAY
  LDA.b $0F
  STA.b ($92), Y
  PLY
  INY
  RTS

; Helper: Emit single sprite at ($00 + dx, $02 + dy)
; Inputs: A = tile, $04 = s8 dx, $05 = s8 dy, $0C = size (0/2), $0D = props
AbyssGbcNpc_EmitRel:
  STA.b $0E
  LDA.b $04
  BPL .dx_pos
  REP #$20
  AND.w #$00FF
  ORA.w #$FF00
  BRA .add_x
.dx_pos:
  REP #$20
  AND.w #$00FF
.add_x:
  CLC
  ADC.b $00
  STA.b $08
  SEP #$20
  LDA.b $05
  BPL .dy_pos
  REP #$20
  AND.w #$00FF
  ORA.w #$FF00
  BRA .add_y
.dy_pos:
  REP #$20
  AND.w #$00FF
.add_y:
  CLC
  ADC.b $02
  STA.b $0A
  SEP #$20
  JMP AbyssGbcNpc_EmitOam

; Emit single 16x16 centered sprite at ($00, $02): A=tile, $0D=props
AbyssGbcNpc_EmitSingle16:
  STZ.b $04
  STZ.b $05
  LDY.b #$02
  STY.b $0C
  LDY.b #$00
  JMP AbyssGbcNpc_EmitRel

; ============================================================================
; World-Aware Eon Abyss NPC Draw Handlers (All gated on WORLDFLAG == #$40)
; ============================================================================

; ----------------------------------------------------------------------------
; 1. Windmill Guy ($B2): Guru-Guru + 3-Frame Animated GBC Windmill Sails
; ----------------------------------------------------------------------------
AbyssGbcNpc_Windmill_Draw:
  PHB
  PEA.w $0000
  PLB
  PLB
  SEP #$30
  LDA.l !AbyssNpc_WorldFlag
  CMP.b #$40
  BEQ .abyss
.not_abyss:
  PLB
  CLC
  RTL
.abyss:
  LDA.b #!AbyssNpc_PackWindmill
  STA.b $06
  LDA.b #!AbyssNpc_SlotFull
  STA.b $07
  JSL AbyssGbcNpc_EnsurePack
  BCS +
  JMP .ready_skip
+

  ; Allocate 5 sprite tiles + 1 shadow slot (Guru-Guru 1 + Windmill Sails 4 + Shadow)
  LDA.b #$05
  JSR AbyssGbcNpc_PrepOamShadow

  ; Slot 0: Guru-Guru ($CC/$CE cranking, $EC/$EE music box) with SP5 ($2B)
  LDA.w $0D10, X
  SEC
  SBC.b $22
  LDA.w $0D30, X
  SBC.b $23
  BMI .face_right
  LDA.b #$6B           ; H-flip toward player on left
  BRA .guru_prop_ok
.face_right:
  LDA.b #$2B
.guru_prop_ok:
  STA.b $0D
  LDA.b $1A
  AND.b #$10
  BEQ .guru_f0
  LDA.b #$CE
  BRA .emit_guru
.guru_f0:
  LDA.b #$CC
.emit_guru:
  STZ.b $04
  STZ.b $05
  LDY.b #$02
  STY.b $0C
  LDY.b #$00
  JSR AbyssGbcNpc_EmitRel

  ; Slots 1..4: Animated 3-frame Windmill Sails (32x32) above Guru-Guru (SP6 = $2D)
  ; Frame base = (($1A >> 3) % 3) * 4 + $C0 -> $C0, $C4, $C8
  LDA.b $1A
  LSR #3
.mod3:
  CMP.b #$03
  BCC .mod_ok
  SEC
  SBC.b #$03
  BRA .mod3
.mod_ok:
  ASL A
  ASL A
  CLC
  ADC.b #$C0
  PHA                  ; save TL tile

  LDA.b #$2D           ; prio 2, SP6 (windmill7), page 1
  STA.b $0D
  LDA.b #$02
  STA.b $0C

  ; TL: dx=-8, dy=-34, tile = base
  LDA.b #$F8
  STA.b $04
  LDA.b #$DE
  STA.b $05
  LDA.b 1, S
  JSR AbyssGbcNpc_EmitRel

  ; TR: dx=+8, dy=-34, tile = base+2
  LDA.b #$08
  STA.b $04
  LDA.b #$DE
  STA.b $05
  LDA.b 1, S
  CLC
  ADC.b #$02
  JSR AbyssGbcNpc_EmitRel

  ; BL: dx=-8, dy=-18, tile = base+$20
  LDA.b #$F8
  STA.b $04
  LDA.b #$EE
  STA.b $05
  LDA.b 1, S
  CLC
  ADC.b #$20
  JSR AbyssGbcNpc_EmitRel

  ; BR: dx=+8, dy=-18, tile = base+$22
  LDA.b #$08
  STA.b $04
  LDA.b #$EE
  STA.b $05
  PLA
  CLC
  ADC.b #$22
  JSR AbyssGbcNpc_EmitRel

.ready_skip:
  PLB
  SEC
  RTL

; ----------------------------------------------------------------------------
; 2. Happy Mask Salesman ($E8) when WORLDFLAG == #$40 (LW MmHms untouched)
; ----------------------------------------------------------------------------
AbyssGbcNpc_MaskSalesman_Draw:
  PHB
  PEA.w $0000
  PLB
  PLB
  SEP #$30
  LDA.l !AbyssNpc_WorldFlag
  CMP.b #$40
  BEQ .abyss
  PLB
  CLC
  RTL
.abyss:
  LDA.b $1B
  BNE .indoor_hms
  LDA.b #!AbyssNpc_PackOwDragon
  STA.b $06
  LDA.b #!AbyssNpc_SlotFull
  STA.b $07
  JSL AbyssGbcNpc_EnsurePack
  BCC .done
  LDA.b #$01
  JSR AbyssGbcNpc_PrepOam
  LDA.b #$2D           ; SP6 (dragon7)
  STA.b $0D
  LDA.b #$CC           ; DragonDePlatino HMS front
  JSR AbyssGbcNpc_EmitSingle16
  BRA .done
.indoor_hms:
  LDA.b #!AbyssNpc_PackIndoorTown
  STA.b $06
  LDA.b #!AbyssNpc_SlotFull
  STA.b $07
  JSL AbyssGbcNpc_EnsurePack
  BCC .done
  LDA.b #$01
  JSR AbyssGbcNpc_PrepOam
  LDA.b #$2D           ; SP6 (ravio7, co-resident safe in Room $11F)
  STA.b $0D
  LDA.b #$CA           ; DragonDePlatino HMS front in Pack 6
  JSR AbyssGbcNpc_EmitSingle16
.done:
  PLB
  SEC
  RTL

; ----------------------------------------------------------------------------
; 3. Great Fairy ($C8) — Mister Mike Red/Blue Great Fairy (24x32 + Sparkle)
; ----------------------------------------------------------------------------
AbyssGbcNpc_GreatFairy_Draw:
  PHB
  PEA.w $0000
  PLB
  PLB
  SEP #$30
  LDA.l !AbyssNpc_WorldFlag
  CMP.b #$40
  BEQ .abyss
  PLB
  CLC
  RTL
.abyss:
  LDA.b #!AbyssNpc_PackFairies
  STA.b $06
  LDA.b #!AbyssNpc_SlotFull
  STA.b $07
  JSL AbyssGbcNpc_EnsurePack
  BCS +
  JMP .done
+

  LDA.b #$06           ; 2x16x16 left + 4x8x8 right = 6 OAM slots
  JSR AbyssGbcNpc_PrepOam

  ; Determine Red (base=$C0/$C3) vs Blue (base=$C6/$C9) via subtype bit 0
  LDA.w $0E30, X
  AND.b #$01
  BEQ .red_gf
  LDA.b #$C6
  BRA .chk_wing
.red_gf:
  LDA.b #$C0
.chk_wing:
  STA.b $04            ; store base
  LDA.b $1A
  AND.b #$08
  BEQ .wing_ok
  LDA.b $04
  CLC
  ADC.b #$03
  STA.b $04
.wing_ok:
  LDA.b $04
  PHA                  ; save col base (C0, C3, C6, or C9)

  LDA.b #$2B           ; SP5 (mistermike7)
  STA.b $0D

  ; Top-left 16x16 (dx=-4, dy=-16)
  LDA.b #$02
  STA.b $0C
  LDA.b #$FC
  STA.b $04
  LDA.b #$F0
  STA.b $05
  LDA.b 1, S
  JSR AbyssGbcNpc_EmitRel

  ; Bottom-left 16x16 (dx=-4, dy=0)
  LDA.b #$FC
  STA.b $04
  STZ.b $05
  LDA.b 1, S
  CLC
  ADC.b #$20
  JSR AbyssGbcNpc_EmitRel

  ; Right column 8x8 strips (col+2, rows $00, $10, $20, $30 at dx=+12)
  STZ.b $0C            ; 8x8
  LDA.b #$0C
  STA.b $04
  LDA.b #$F0
  STA.b $05
  LDA.b 1, S
  CLC
  ADC.b #$02
  JSR AbyssGbcNpc_EmitRel

  LDA.b #$0C
  STA.b $04
  LDA.b #$F8
  STA.b $05
  LDA.b 1, S
  CLC
  ADC.b #$12
  JSR AbyssGbcNpc_EmitRel

  LDA.b #$0C
  STA.b $04
  STZ.b $05
  LDA.b 1, S
  CLC
  ADC.b #$22
  JSR AbyssGbcNpc_EmitRel

  LDA.b #$0C
  STA.b $04
  LDA.b #$08
  STA.b $05
  PLA
  CLC
  ADC.b #$32
  JSR AbyssGbcNpc_EmitRel

.done:
  PLB
  SEC
  RTL

; ----------------------------------------------------------------------------
; 4. Small Fairy ($E3) — NewSprRoutinesLong[$E3]
; ----------------------------------------------------------------------------
AbyssGbcNpc_SmallFairy_Main:
  PHB
  PEA.w $0000
  PLB
  PLB
  SEP #$30
  LDA.l !AbyssNpc_WorldFlag
  CMP.b #$40
  BEQ .abyss
.vanilla:
  ; Non-Abyss (or Abyss OW screen where another Abyss NPC pack owns Slot 3)
  ; -> 100% vanilla Bank $06 $06CF94 (Page-0 fairy, zero VRAM/LZ2 conflict)
  PLB
  PEA.w $0606
  PLB
  PLB
  PEA.w $DC5B-1
  JML $06CF94

.abyss:
  ; On the Abyss overworld ($1B == 0), if another Abyss NPC pack (e.g. Pack 5
  ; Cucco on OW $51, or any Pack 4/5 villager/animal) is already loaded for the
  ; current area ($8A), do NOT clobber AbyssNpc_LoadedPack with Pack 2 Fairies
  ; (which thrashes LZ2 decompression + 3bpp->4bpp conversion and causes lag
  ; spikes). Fall back cleanly to vanilla Page-0 Fairy!
  LDA.b $1B
  BNE .not_ow_conflict
  ; The outgoing $62 fairy can tick with $8A already set to Girl Maku's
  ; screen. Her talking pose uses slot 3. Keep the fairy on OBJ page 0.
  LDA.b $8A
  CMP.b #!GirlMakuArea
  BEQ .vanilla
  LDA.l AbyssNpc_AreaKeyHi
  CMP.b #$80
  BNE .not_ow_conflict
  LDA.l AbyssNpc_AreaKeyLo
  CMP.b $8A
  BNE .not_ow_conflict
  LDA.l AbyssNpc_LoadedPack
  CMP.b #!AbyssNpc_PackFairies
  BNE .vanilla
.not_ow_conflict:
  ; Match vanilla $06CF94 shadow/layer setup before drawing
  LDA.b #$01
  STA.w $0BA0, X
  LDA.w $0D80, X
  BNE .skip_layer
  LDA.b $1B
  BNE .skip_layer
  LDA.b #$30
  STA.w $0B89, X
.skip_layer:
  ; Room $11E shares Slot 3 with Shopkeeper -> Pack 6 ($E6/$E8); elsewhere Pack 2 ($CC/$CE/$EC)
  LDA.b $1B
  BEQ .use_pack2
  LDA.b $A1
  CMP.b #$01
  BNE .use_pack2
  LDA.b $A0
  CMP.b #$1E
  BNE .use_pack2
  LDA.b #!AbyssNpc_PackIndoorTown
  STA.b $06
  STZ.b $07
  JSL AbyssGbcNpc_EnsurePack
  BCC .cont_ai
  LDA.b #$01
  JSR AbyssGbcNpc_PrepOam
  LDA.b #$2B
  STA.b $0D
  LDA.b $1A
  AND.b #$08
  BEQ .r11e_0
  LDA.b #$E8
  BRA .emit_f
.r11e_0:
  LDA.b #$E6
  BRA .emit_f

.use_pack2:
  LDA.b #!AbyssNpc_PackFairies
  STA.b $06
  STZ.b $07
  JSL AbyssGbcNpc_EnsurePack
  BCC .cont_ai
  LDA.b #$01
  JSR AbyssGbcNpc_PrepOam
  LDA.b #$2B
  STA.b $0D
  TXA
  AND.b #$01
  BNE .blu_f
  LDA.b $1A
  AND.b #$08
  BEQ .red_f0
  LDA.b #$CE
  BRA .emit_f
.red_f0:
  LDA.b #$CC
  BRA .emit_f
.blu_f:
  LDA.b #$EC
.emit_f:
  JSR AbyssGbcNpc_EmitSingle16

.cont_ai:
  PLB
  PEA.w $0606
  PLB
  PLB
  PEA.w $DC5B-1
  JML $06CFAA

; ----------------------------------------------------------------------------
; 5. Deku Scrub ($A0) when WORLDFLAG == #$40 (LW MMDekuCast untouched)
; ----------------------------------------------------------------------------
AbyssGbcNpc_DekuScrub_Draw:
  PHB
  PEA.w $0000
  PLB
  PLB
  SEP #$30
  LDA.l !AbyssNpc_WorldFlag
  CMP.b #$40
  BEQ .abyss
  PLB
  CLC
  RTL
.abyss:
  LDA.b #!AbyssNpc_PackOwDragon
  STA.b $06
  LDA.b $1B
  BEQ .ow_mode
  LDA.b #!AbyssNpc_SlotFull
  BRA .go_pack
.ow_mode:
  LDA.b #!AbyssNpc_SlotLowOnly
.go_pack:
  STA.b $07
  JSL AbyssGbcNpc_EnsurePack
  BCC .done

  LDA.b #$02
  JSR AbyssGbcNpc_PrepOamShadow
  LDA.b #$2D           ; SP6 (dragon7)
  STA.b $0D
  LDA.b #$02
  STA.b $0C
  STZ.b $04
  STZ.b $05
  LDA.b #$C8           ; Deku body ($C8)
  JSR AbyssGbcNpc_EmitRel

  ; Leaf crown ($E2) indoors where full Slot 3 is loaded
  LDA.b $1B
  BEQ .done
  STZ.b $04
  LDA.b #$F0
  STA.b $05
  LDA.b #$E2
  JSR AbyssGbcNpc_EmitRel
.done:
  PLB
  SEC
  RTL

; ----------------------------------------------------------------------------
; 6. Eon Goron ($F2) — NewSprRoutinesLong[$F2] (0 bytes delta in Bank $2C!)
; ----------------------------------------------------------------------------
AbyssGbcNpc_Goron_Main:
  PHB
  PEA.w $0000
  PLB
  PLB
  SEP #$30
  LDA.l !AbyssNpc_WorldFlag
  CMP.b #$40
  BNE .vanilla_goron
  LDA.w $0E30, X
  CMP.b #$02
  BCC .abyss
.vanilla_goron:
  PLB
  JML $2CE792          ; LW PunchGoron / D6Chu / SpecialOW / subtypes >=2 untouched

.abyss:
  LDA.b #!AbyssNpc_PackOwDragon
  STA.b $06
  LDA.b $1B
  BEQ .ow_safe
  LDA.b #!AbyssNpc_SlotFull
  BRA .ensure
.ow_safe:
  LDA.b #!AbyssNpc_SlotLowOnly ; $C0..$DF only -> Darknut ($E0..$FF) safe on OW $57/$5E!
.ensure:
  STA.b $07
  JSL AbyssGbcNpc_EnsurePack
  BCC .skip_draw

  LDA.b #$01
  JSR AbyssGbcNpc_PrepOamShadow
  LDA.b #$2D           ; SP6 (dragon7)
  STA.b $0D
  LDA.w $0D80, X       ; 0=curled/idle or moving -> pick Goron frame
  BEQ .curled
  LDA.b #$C0           ; Goron front ($C0)
  BRA .emit
.curled:
  LDA.b #$C6           ; Goron curled ($C6)
.emit:
  JSR AbyssGbcNpc_EmitSingle16

.skip_draw:
  ; Run EonGoron shadow + Sprite_CheckActive + AI in Bank $2C ($2CE7CE = JSL $06DC54 -> PLB : RTL)
  PLB                  ; pop our initial PHB
  PHB
  PEA.w $2C2C
  PLB
  PLB
  JML $2CE7CE

; ----------------------------------------------------------------------------
; 7. Cucco ($0B) — NewSprRoutinesLong[$0B] (0 bytes delta in Bank $2B!)
; ----------------------------------------------------------------------------
AbyssGbcNpc_Cucco_Main:
  PHB
  PEA.w $0000
  PLB
  PLB
  SEP #$30
  LDA.l !AbyssNpc_WorldFlag
  CMP.b #$40
  BEQ .abyss
  PLB
  PEA.w $0606
  PLB
  PLB
  PEA.w $DC5B-1
  JML $06A5C2

.abyss:
  ; Update vanilla facing H-flip in $0F50,X ($06:A5C2..A5D5)
  LDA.w $0D50, X
  BEQ .no_dir_upd
  ASL A
  ROL A
  AND.b #$01
  BNE .cucco_flip_right
  LDA.w $0F50, X
  AND.b #$BF
  BRA .cucco_flip_st
.cucco_flip_right:
  LDA.w $0F50, X
  ORA.b #$40
.cucco_flip_st:
  STA.w $0F50, X
.no_dir_upd:
  LDA.b #!AbyssNpc_PackOwAnimals
  STA.b $06
  LDA.b #!AbyssNpc_SlotLowOnly
  STA.b $07
  JSL AbyssGbcNpc_EnsurePack
  BCC .cont_cucco

  LDA.b #$01
  JSR AbyssGbcNpc_PrepOamShadow
  LDA.w $0F50, X
  AND.b #$40
  ORA.b #$2B           ; SP5 (mistermike7), prio 2, page 1
  STA.b $0D
  LDA.w $0F70, X
  BNE .flap
  LDA.b $1A
  AND.b #$10
  BEQ .walk0
  LDA.b #$C2
  BRA .emit
.walk0:
  LDA.b #$C0
  BRA .emit
.flap:
  LDA.b #$C4
.emit:
  JSR AbyssGbcNpc_EmitSingle16

.cont_cucco:
  PLB
  PEA.w $0606
  PLB
  PLB
  PEA.w $DC5B-1
  JML $06A5D7

; ----------------------------------------------------------------------------
; 8. Village Dog / EonDog ($25) when WORLDFLAG == #$40
; ----------------------------------------------------------------------------
AbyssGbcNpc_Dog_Draw:
  PHB
  PEA.w $0000
  PLB
  PLB
  SEP #$30
  LDA.l !AbyssNpc_WorldFlag
  CMP.b #$40
  BEQ .abyss
  PLB
  CLC
  RTL
.abyss:
  LDA.b #!AbyssNpc_PackOwAnimals
  STA.b $06
  LDA.b #!AbyssNpc_SlotLowOnly
  STA.b $07
  JSL AbyssGbcNpc_EnsurePack
  BCC .done
  LDA.b #$01
  JSR AbyssGbcNpc_PrepOamShadow
  LDA.b #$2D           ; SP6 (lynna7)
  STA.b $0D
  LDA.b $1A
  AND.b #$10
  BEQ .d0
  LDA.b #$C8
  BRA .emit
.d0:
  LDA.b #$C6
.emit:
  JSR AbyssGbcNpc_EmitSingle16
.done:
  PLB
  SEC
  RTL

; ----------------------------------------------------------------------------
; 9. Hint NPC / Cat / Library Scholar ($28) — NewSprRoutinesLong[$28] (0 delta in $2B!)
; ----------------------------------------------------------------------------
AbyssGbcNpc_HintNpc_Main:
  PHB
  PEA.w $0000
  PLB
  PLB
  SEP #$30
  LDA.l !AbyssNpc_WorldFlag
  CMP.b #$40
  BEQ .abyss
  PLB
  PEA.w $0606
  PLB
  PLB
  PEA.w $DC5B-1
  JML $06AD6F

.abyss:
  LDA.b #!AbyssNpc_PackIndoorTown
  STA.b $06
  LDA.b #!AbyssNpc_SlotFull
  STA.b $07
  JSL AbyssGbcNpc_EnsurePack
  BCC .cont_hint

  LDA.b #$01
  JSR AbyssGbcNpc_PrepOam
  LDA.b #$2B           ; SP5 (mistermike7)
  STA.b $0D
  ; Room $107 (Library) -> Lynna OldMan/Scholar ($C8), otherwise GBC Cat ($C0/$C2)
  LDA.b $A1
  CMP.b #$01
  BNE .cat
  LDA.b $A0
  CMP.b #$07
  BNE .cat
  LDA.b #$C8
  BRA .emit
.cat:
  LDA.b $1A
  AND.b #$10
  BEQ .cat0
  LDA.b #$C2
  BRA .emit
.cat0:
  LDA.b #$C0
.emit:
  JSR AbyssGbcNpc_EmitSingle16

.cont_hint:
  PLB
  PEA.w $0606
  PLB
  PLB
  PEA.w $DC5B-1
  JML $06AD72

; ----------------------------------------------------------------------------
; 10. Fortune Teller -> Syrup ($31) in Room $122 (hook at $0D:D49F)
; ----------------------------------------------------------------------------
AbyssGbcNpc_Syrup_Draw:
  LDA.l !AbyssNpc_WorldFlag
  CMP.b #$40
  BEQ .abyss
  ; Restore overwritten 5 bytes (`LDA.w $0DD0,X : CMP.b #$09`) & jump to $0D:D4A4
  LDA.w $0DD0, X
  CMP.b #$09
  JML $0DD4A4

.abyss:
  PHB
  PEA.w $0000
  PLB
  PLB
  SEP #$30
  LDA.b #!AbyssNpc_PackSyrup
  STA.b $06
  LDA.b #!AbyssNpc_SlotFull
  STA.b $07
  JSL AbyssGbcNpc_EnsurePack
  BCC .syrup_done

  LDA.b #$03           ; Syrup top (16x16) + Syrup bottom (16x16) + Trading prop
  JSR AbyssGbcNpc_PrepOam
  LDA.b #$2B           ; SP5 (mistermike7)
  STA.b $0D
  LDA.b #$02
  STA.b $0C

  ; Animation stir 0 ($C0/$E0) vs stir 1 ($C2/$E2)
  LDA.b $1A
  AND.b #$10
  BEQ .stir0
  LDA.b #$C2
  BRA .emit_syr
.stir0:
  LDA.b #$C0
.emit_syr:
  PHA
  STZ.b $04
  LDA.b #$F0           ; top dx=0, dy=-16
  STA.b $05
  LDA.b 1, S
  JSR AbyssGbcNpc_EmitRel

  STZ.b $04
  STZ.b $05            ; bottom cauldron dx=0, dy=0
  PLA
  CLC
  ADC.b #$20
  JSR AbyssGbcNpc_EmitRel

  ; Trading sequence prop floating beside cauldron (Mushroom $C6 or Lava Soup $CA)
  LDA.b #$10
  STA.b $04
  LDA.b #$FA
  STA.b $05
  LDA.w $0D10, X
  LSR #4
  AND.b #$01
  BEQ .prop_mush
  LDA.b #$CA
  BRA .emit_prop
.prop_mush:
  LDA.b #$C6
.emit_prop:
  JSR AbyssGbcNpc_EmitRel

.syrup_done:
  PLB
  ; Return cleanly via Bank $0D RTS ($0D:C782)
  JML $0DC782

; ----------------------------------------------------------------------------
; 11. Arguing Twin Brothers ($32) in Rooms $0F4 / $0F5 (hook at $05:E018)
; ----------------------------------------------------------------------------
AbyssGbcNpc_ArgueBros_Draw:
  PHB
  PEA.w $0000
  PLB
  PLB
  SEP #$30
  LDA.l !AbyssNpc_WorldFlag
  CMP.b #$40
  BEQ .abyss
  PLB
  JML $05DCA2          ; 100% vanilla ArguingBros draw

.abyss:
  LDA.b #!AbyssNpc_PackArgueBros
  STA.b $06
  LDA.b #!AbyssNpc_SlotFull
  STA.b $07
  JSL AbyssGbcNpc_EnsurePack
  BCC .done

  LDA.b #$02
  JSR AbyssGbcNpc_PrepOam
  LDA.b #$2B           ; SP5 (mistermike7)
  STA.b $0D
  LDA.b #$02
  STA.b $0C

  LDA.b $A0
  AND.b #$01
  BNE .east_bro
  ; West Brother ($0F4): Ingo animated talking ($C2/$C4)
  LDA.b $1A
  AND.b #$10
  BEQ .ingo0
  LDA.b #$C4
  BRA .emit_west
.ingo0:
  LDA.b #$C2
.emit_west:
  STZ.b $04
  STZ.b $05
  JSR AbyssGbcNpc_EmitRel
  ; Megaphone prop ($CE) at dx=+14, dy=-4
  LDA.b #$0E
  STA.b $04
  LDA.b #$FC
  STA.b $05
  LDA.b #$CE
  JSR AbyssGbcNpc_EmitRel
  BRA .done

.east_bro:
  ; East Brother ($0F5): Dr. Left ($C8 top + $E8 bot)
  STZ.b $04
  LDA.b #$F0
  STA.b $05
  LDA.b #$C8
  JSR AbyssGbcNpc_EmitRel
  STZ.b $04
  STZ.b $05
  LDA.b #$E8
  JSR AbyssGbcNpc_EmitRel

.done:
  PLB
  RTL

; ----------------------------------------------------------------------------
; 12. Shopkeeper ($BB) — Ravio + Majora's Mask Prop (high-half safe in $123!)
; ----------------------------------------------------------------------------
AbyssGbcNpc_Shopkeeper_Draw:
  PHB
  PEA.w $0000
  PLB
  PLB
  SEP #$30
  LDA.l !AbyssNpc_WorldFlag
  CMP.b #$40
  BEQ .abyss
  PLB
  JML $06DBF0          ; 100% vanilla ShopDraw

.abyss:
  LDA.b #!AbyssNpc_PackIndoorTown
  STA.b $06
  ; Room $123 has Puffstool ($C0..$D4) + PolsVoice (SP5) -> high-half only!
  LDA.b $A1
  CMP.b #$01
  BNE .full_slot
  LDA.b $A0
  CMP.b #$23
  BNE .full_slot
  LDA.b #!AbyssNpc_SlotHighOnly
  BRA .ensure
.full_slot:
  LDA.b #!AbyssNpc_SlotFull
.ensure:
  STA.b $07
  JSL AbyssGbcNpc_EnsurePack
  BCC .done

  LDA.b #$02
  JSR AbyssGbcNpc_PrepOam
  LDA.b #$02
  STA.b $0C
  ; Subtype 1 -> Lynna Clerk ($EC, SP5), default -> Ravio ($E0, SP6) + Majora's Mask ($EA)
  LDA.w $0E30, X
  AND.b #$01
  BNE .clerk
  LDA.b #$2D           ; SP6 (ravio7)
  STA.b $0D
  STZ.b $04
  STZ.b $05
  LDA.b #$E0           ; Ravio
  JSR AbyssGbcNpc_EmitRel
  ; Majora's Mask wall trophy beside shopkeeper (dx=+18, dy=-6)
  LDA.b #$12
  STA.b $04
  LDA.b #$FA
  STA.b $05
  LDA.b #$EA
  JSR AbyssGbcNpc_EmitRel
  BRA .done

.clerk:
  LDA.b #$2B           ; SP5 (mistermike7)
  STA.b $0D
  LDA.b #$EC
  JSR AbyssGbcNpc_EmitSingle16

.done:
  PLB
  RTL

; ----------------------------------------------------------------------------
; 13. BombShopGuy ($B5) in Room $11C — Bomber Guard + Bomb Prop
; ----------------------------------------------------------------------------
AbyssGbcNpc_BombShop_Draw:
  LDA.l !AbyssNpc_WorldFlag
  CMP.b #$40
  BEQ .abyss
  LDA.b #$01
  STA.b $06
  STZ.b $07
  JML $1EE2CC

.abyss:
  PHB
  PEA.w $0000
  PLB
  PLB
  SEP #$30
  LDA.b #!AbyssNpc_PackIndoorTown
  STA.b $06
  LDA.b #!AbyssNpc_SlotFull
  STA.b $07
  JSL AbyssGbcNpc_EnsurePack
  BCC .done
  LDA.b #$02
  JSR AbyssGbcNpc_PrepOamShadow
  LDA.b #$2D           ; SP6 (ravio7)
  STA.b $0D
  LDA.b #$02
  STA.b $0C
  STZ.b $04
  STZ.b $05
  LDA.b #$CE           ; Guard
  JSR AbyssGbcNpc_EmitRel
  LDA.b #$10
  STA.b $04
  STZ.b $05
  LDA.b #$EE           ; Bomb prop
  JSR AbyssGbcNpc_EmitRel
.done:
  PLB
  JML $1EE2E4          ; Bank $1E JSL Sprite_DrawShadow : RTS

; ----------------------------------------------------------------------------
; 14. SickKid ($1F) -> GBC Saria in Room $102 — NewSprRoutinesLong[$1F]
; ----------------------------------------------------------------------------
AbyssGbcNpc_SickKid_Main:
  PHB
  PEA.w $0000
  PLB
  PLB
  SEP #$30
  LDA.l !AbyssNpc_WorldFlag
  CMP.b #$40
  BEQ .abyss
  PLB
  PEA.w $0606
  PLB
  PLB
  PEA.w $DC5B-1
  JML $06B94C

.abyss:
  LDA.b #!AbyssNpc_PackIndoorTown
  STA.b $06
  LDA.b #!AbyssNpc_SlotFull
  STA.b $07
  JSL AbyssGbcNpc_EnsurePack
  BCC .cont
  LDA.b #$01
  JSR AbyssGbcNpc_PrepOam
  LDA.b #$2D           ; SP6 (ravio7)
  STA.b $0D
  LDA.b #$C6           ; GBC Saria
  JSR AbyssGbcNpc_EmitSingle16
.cont:
  PLB
  PEA.w $0606
  PLB
  PLB
  PEA.w $DC5B-1
  JML $06B950

; ----------------------------------------------------------------------------
; 15. Vasu ($D7) when WORLDFLAG == #$40 -> Mister Mike Dr. Left
; ----------------------------------------------------------------------------
AbyssGbcNpc_Vasu_Draw:
  PHB
  PEA.w $0000
  PLB
  PLB
  SEP #$30
  LDA.l !AbyssNpc_WorldFlag
  CMP.b #$40
  BEQ .abyss
  PLB
  CLC
  RTL
.abyss:
  LDA.b #!AbyssNpc_PackIndoorTown
  STA.b $06
  LDA.b #!AbyssNpc_SlotFull
  STA.b $07
  JSL AbyssGbcNpc_EnsurePack
  BCC .done
  LDA.b #$02
  JSR AbyssGbcNpc_PrepOamShadow
  LDA.b #$2B           ; SP5 (mistermike7)
  STA.b $0D
  LDA.b #$02
  STA.b $0C
  STZ.b $04
  LDA.b #$F0
  STA.b $05
  LDA.b #$C4           ; Dr. Left top
  JSR AbyssGbcNpc_EmitRel
  STZ.b $04
  STZ.b $05
  LDA.b #$E4           ; Dr. Left bottom
  JSR AbyssGbcNpc_EmitRel
.done:
  PLB
  SEC
  RTL

; ----------------------------------------------------------------------------
; 16. Smithy/Dwarf ($1A) on OW $76 (hook at $06:B308)
; ----------------------------------------------------------------------------
AbyssGbcNpc_Smithy_Draw:
  LDA.l !AbyssNpc_WorldFlag
  CMP.b #$40
  BEQ .abyss
  LDA.b #$01
  STA.b $06
  STZ.b $07
  JML $06B30E

.abyss:
  PHB
  PEA.w $0000
  PLB
  PLB
  SEP #$30
  LDA.b #!AbyssNpc_PackOwAnimals
  STA.b $06
  LDA.b #!AbyssNpc_SlotLowOnly
  STA.b $07
  JSL AbyssGbcNpc_EnsurePack
  BCC .done
  LDA.b #$01
  JSR AbyssGbcNpc_PrepOamShadow
  LDA.b #$2D           ; SP6 (lynna7)
  STA.b $0D
  LDA.b #$CC           ; Lynna craftsman
  JSR AbyssGbcNpc_EmitSingle16
.done:
  PLB
  PEA.w $0606
  PLB
  PLB
  JML $06DC64          ; Vanilla Sprite_DrawShadow_ish -> RTS

; ----------------------------------------------------------------------------
; 17. Showcase Variant Cast Renderer (Pack 7: Zelda, Saria, Syrup, Sheerow,
;     Kokiri, SkullKid, Rito, Moblin, Blue Guard, Picori, Anouki, HMS, Keaton)
;     Callable for variant/test verification (A = variant_id 0..12)
; ----------------------------------------------------------------------------
AbyssGbcNpc_DrawShowcaseVariant:
  PHB
  PEA.w $0000
  PLB
  PLB
  SEP #$30
  PHA
  LDA.b #!AbyssNpc_PackShowcase
  STA.b $06
  LDA.b #!AbyssNpc_SlotFull
  STA.b $07
  JSL AbyssGbcNpc_EnsurePack
  PLA
  BCC .done
  CMP.b #$0D
  BCS .done
  PHA
  LDA.b #$01
  JSR AbyssGbcNpc_PrepOam
  PLA
  PHX
  TAX
  LDA.l .var_props, X
  STA.b $0D
  LDA.l .var_tiles, X
  PLX
  JSR AbyssGbcNpc_EmitSingle16
.done:
  PLB
  RTL

.var_tiles:
  db $C0, $C2, $C4, $C6, $C8, $CA, $CC, $CE, $E0, $E2, $E4, $E6, $E8
.var_props:
  db $2B, $2B, $2B, $2B, $2D, $2D, $2D, $2D, $2D, $2D, $2D, $2D, $2D

; ----------------------------------------------------------------------------
; Zero-delta Single-PC In-Place Hooks (Banks $2B/$2C/$30/$31/$32 = 0 shift)
; ----------------------------------------------------------------------------
AbyssGbcNpc_Windmill_DrawHook:
  SEP #$30
  LDA.l !AbyssNpc_WorldFlag
  CMP.b #$40
  BEQ .abyss
  JSL Sprite_PrepOamCoord
  JML Sprite_WindmillGuy_Draw+4
.abyss:
  JSL AbyssGbcNpc_Windmill_Draw
  CLC
  JML Sprite_WindmillGuy_Draw+7

AbyssGbcNpc_MaskSalesman_Main:
  PHB
  PEA.w $0000
  PLB
  PLB
  SEP #$30
  LDA.l !AbyssNpc_WorldFlag
  CMP.b #$40
  BEQ .abyss
  PLB
  PHB
  PEA.w $3030
  PLB
  PLB
  LDA.b $1B
  JML Sprite_MaskSalesman_Long+5
.abyss:
  JSL AbyssGbcNpc_MaskSalesman_Draw
  LDA.b $1B
  BEQ .peddler
  LDA.w SprSubtype, X
  BNE .peddler
  PLB
  PHB
  PEA.w $3030
  PLB
  PLB
  JML Sprite_MaskSalesman_Long+16
.peddler:
  PLB
  PHB
  PEA.w $3030
  PLB
  PLB
  JML Sprite_MaskSalesman_Long_peddler+3

AbyssGbcNpc_DekuScrub_DrawHook:
  SEP #$30
  LDA.l !AbyssNpc_WorldFlag
  CMP.b #$40
  BNE .vanilla
  LDA.w SprSubtype, X
  CMP.b #$03
  BCC .abyss
.vanilla:
  JSL Sprite_PrepOamCoord
  JML Sprite_DekuScrub_Draw+4
.abyss:
  JSL AbyssGbcNpc_DekuScrub_Draw
  JML Sprite_DekuScrub_Draw+6

AbyssGbcNpc_Vasu_DrawHook:
  SEP #$30
  LDA.l !AbyssNpc_WorldFlag
  CMP.b #$40
  BNE .vanilla
  LDA.w SprSubtype, X
  BEQ .abyss
.vanilla:
  JSL Sprite_PrepOamCoord
  JML Sprite_Vasu_Draw+4
.abyss:
  JSL AbyssGbcNpc_Vasu_Draw
  JML Sprite_Vasu_Draw_start_index-1

AbyssGbcNpc_GreatFairy_DrawHook:
  SEP #$30
  LDA.l !AbyssNpc_WorldFlag
  CMP.b #$40
  BEQ .abyss
  JSL Sprite_PrepOamCoord
  JML GreatFairy_DrawCore+4
.abyss:
  JSL AbyssGbcNpc_GreatFairy_Draw
  JML GreatFairy_DrawCore+6

AbyssGbcNpc_Dog_DrawHook:
  SEP #$30
  LDA.l !AbyssNpc_WorldFlag
  CMP.b #$40
  BEQ .abyss
  JSL Sprite_PrepOamCoord
  JML Sprite_EonDog_Draw+4
.abyss:
  JSL AbyssGbcNpc_Dog_Draw
  CLC
  JML Sprite_EonDog_Draw+7

AbyssGbcNpc_CodeEnd:
assert pc() <= $73D000, "AbyssGbcNpc Bank $73 code overlapped BossFx ($73D000)"

; ============================================================================
; Bank $74: Compressed 3bpp Runtime Sheets & BGR555 Palettes ($74:8000..$74:AFFF)
; ============================================================================
org $748000 ; @manifest-org-bank=$74
AbyssGbcNpc_DataStart:
  incsrc "Core/Generated/abyss_gbc_npcs_data.asm"
AbyssGbcNpc_DataEnd:
assert pc() <= $74B000, "AbyssGbcNpc Bank $74 data overlapped MapleEvent ($74B000)"

pullpc

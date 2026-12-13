; =============================================================================
; Minish World Content & Interactions — Ground Minish NPCs (Option B)
;
; Extends Sprite_Loomi ($2F) with ground Minish subtypes $09..$0D for OOSR v2
; Minish rooms ($014B..$014F), scale-aware burrow/visibility, Abyss GBC Picori
; Slot 3 isolation, and expanded dialogue $02AF..$02B7.
;
; Gated strictly behind !ENABLE_MINISH_WORLD_CONTENT == 1 (default 0).
; Zero bytes consumed in Bank $62 or Bank $2F message body!
;
; Host slices:
;   - Bank $67 ($67BC00..$67BFFF, 1,024 B): runtime helpers & interaction logic
;     (strictly after CourageGate_Bank67End and before OOST World-1 at $67C000).
;   - Bank $68 ($68FA80..$68FFFF, 1,408 B): pointer installer & $02AF..$02B7 text
;     (strictly after WaywardTileTypes_Bank68End at $68FA3F).
;
; Subtypes ($09..$0D on Sprite_Loomi $2F):
;   $09 : Forest Minish      (SP4 $08, Slot 1 OOSG $F7, SelectReactionMessage)
;   $0A : Town Minish        (SP2 $04, Slot 1 OOSG $F7)
;   $0B : Craft Minish       (SP3 $06, Slot 1 OOSG $F7, KalyxoCraftDone check)
;   $0C : Minish Elder       (SP4 $08, Slot 1 OOSG $F7, Elder pose, MetElder)
;   $0D : Abyss GBC Picori   (SP4 $08, Slot 3 tile $E2, 0 Slot 1 / CGRAM writes,
;                             auto-selected when $7EF3CA == #$40)
; =============================================================================

if !ENABLE_MINISH_WORLD_CONTENT == 1

!MinishWorld_CurrentMask    = $7E02B2
!MinishWorld_WorldFlag      = $7EF3CA
!MinishWorld_FirstMsgId     = $02AF
!MinishWorld_MsgCount       = 9

!MinishMsg_ForestDefault    = $02AF
!MinishMsg_ForestMid        = $02B0
!MinishMsg_TownDefault      = $02B1
!MinishMsg_CraftDefault     = $02B2
!MinishMsg_CraftDone        = $02B3
!MinishMsg_ElderIntro       = $02B4
!MinishMsg_ElderRepeat      = $02B5
!MinishMsg_AbyssPicori      = $02B6
!MinishMsg_Peacetime        = $02B7

; -----------------------------------------------------------------------------
; Bank $67 Slice ($67BC00..$67BFFF) — Ground Minish Runtime & Interaction
; -----------------------------------------------------------------------------
pushpc
org $67BC00 ; @manifest-org-bank=$67
; Overworld/courage_island_gate.asm sets !COURAGE_GATE_DEFINED beside CourageGate_Bank67End;
; asar defined() only sees !defines, not labels.
if defined("COURAGE_GATE_DEFINED")
  assert CourageGate_Bank67End <= $67BC00, "CourageGate overlapped MinishWorld Bank $67 slice ($67BC00)"
endif

MinishWorld_Bank67Start:

; -----------------------------------------------------------------------------
; MinishWorld_IsAllowedLocation
; Full allowlist for Sprite_Loomi ($2F) when !ENABLE_MINISH_WORLD_CONTENT == 1:
; Sky OW $84-$87 / $8C-$8F, Wind Tribe $00F7/$0065/$013F, Loomi Homes $0129-$012D,
; and OOSR v2 Minish Rooms $014B-$014F.
; Entry/Exit: M=8, X=8, preserves X, Y, DBR. Returns Carry SET if allowed.
; -----------------------------------------------------------------------------
MinishWorld_IsAllowedLocation:
{
  LDA.b INDOORS : BNE .check_uw
    LDA.b OWSCR
    CMP.b #$84 : BCC .no
    CMP.b #$88 : BCC .yes        ; $84..$87 Upper Sky
    CMP.b #$8C : BCC .no
    CMP.b #$90 : BCC .yes        ; $8C..$8F Lower Sky
    BRA .no
.check_uw
  REP #$20
  LDA.b $A0
  CMP.w #$00F7 : BEQ .yes16      ; Wind Tribe Temple 1F Sanctuary
  CMP.w #$0065 : BEQ .yes16      ; Optional Wind Tribe 2F Observatory
  CMP.w #$013F : BEQ .yes16      ; Wind Tribe 4F Rescue Peak
  CMP.w #$0129 : BCC .no16
  CMP.w #$012E : BCC .yes16      ; OOSR Loomi Homes Interiors ($0129..$012D)
  CMP.w #$014B : BCC .no16
  CMP.w #$0150 : BCC .yes16      ; OOSR v2 Minish Rooms ($014B..$014F)
.no16
  SEP #$20
.no
  CLC : RTL
.yes16
  SEP #$20
.yes
  SEC : RTL
}

; -----------------------------------------------------------------------------
; MinishWorld_EnsureVramIfNotAbyss
; Calls SkyLoomi_EnsureVramLoaded ONLY when outside Eon Abyss ($7EF3CA != #$40)
; and subtype != $0D, guaranteeing 0 Slot 1 claims / CGRAM writes in Abyss.
; Entry/Exit: M=8, X=8, preserves X.
; -----------------------------------------------------------------------------
MinishWorld_EnsureVramIfNotAbyss:
{
  LDA.l !MinishWorld_WorldFlag : CMP.b #$40 : BEQ .skip
  LDA.w SprSubtype, X : CMP.b #$0D : BEQ .skip
  JSL SkyLoomi_EnsureVramLoaded
.skip
  RTL
}

; -----------------------------------------------------------------------------
; MinishWorld_NormalizeSubtype
; Auto-selects Abyss GBC Picori ($0D) when $7EF3CA == #$40, and clamps subtype
; to $00..$0D. Returns normalized subtype in A (M=8, X=8, DBR < $40).
; -----------------------------------------------------------------------------
MinishWorld_NormalizeSubtype:
{
  LDA.l !MinishWorld_WorldFlag : CMP.b #$40 : BNE .chk_range
    LDA.b #$0D : STA.w SprSubtype, X : RTL
.chk_range
  LDA.w SprSubtype, X : CMP.b #$0E : BCC .ok
    LDA.b #$00 : STA.w SprSubtype, X
.ok
  RTL
}

; -----------------------------------------------------------------------------
; MinishWorld_PreDrawGate
; Entry: M=8, X=8, X = sprite slot, DBR=$32.
; Exit:  Carry CLEAR -> caller runs normal Sprite_Loomi_Draw + shadow.
;        Carry SET   -> already handled (burrowed/hidden OR Abyss Slot 3 drawn).
; -----------------------------------------------------------------------------
MinishWorld_PreDrawGate:
{
  LDA.w SprSubtype, X : CMP.b #$09 : BCC .normal
  JSL MinishWorld_IsVisible : BCC .handled
  LDA.w SprSubtype, X : CMP.b #$0D : BNE .normal
    JSL MinishWorld_DrawAbyssPicori
    BCS .handled
    JSL Sprite_DrawShadow
.handled
  SEC : RTL
.normal
  CLC : RTL
}

; -----------------------------------------------------------------------------
; MinishWorld_TryGroundMain
; Entry: M=8, X=8, X = sprite slot, DBR=$32.
; Exit:  Carry CLEAR -> Sky Loomi subtype ($00..$08), caller runs normal Main.
;        Carry SET   -> Ground Minish ($09..$0D) handled (burrowed or active).
; -----------------------------------------------------------------------------
MinishWorld_TryGroundMain:
{
  LDA.w SprSubtype, X : CMP.b #$09 : BCC .not_ground
  JSL MinishWorld_IsVisible : BCC .handled
    JSL Sprite_PlayerCantPassThrough
    INC.w SprMiscC, X
    TXA : EOR.b $1A : AND.b #$03 : BNE .skip_face
      JSL Sprite_DirectionToFacePlayer
      PHX : TYA : TAX : LDA.l MinishWorld_DirMap, X : PLX
      STA.w SprAction, X
  .skip_face
    LDA.w SprMiscC, X : LSR #5 : AND.b #$01 : STA.w SprFrame, X
    JSL MinishWorld_Interact
.handled
  SEC : RTL
.not_ground
  CLC : RTL
}

MinishWorld_DirMap:
  db $02, $03, $00, $01

; -----------------------------------------------------------------------------
; MinishWorld_IsVisible
; Entry/Exit: M=8, X=8; preserves X, Y, DBR.
; Returns Carry SET when Link is Minish (!CurrentMask == #$05) OR inside a
; Tiny Room (MinishTinyRoom_Active != 0). Returns Carry CLEAR otherwise so
; ground Minish NPCs hide/burrow when Link is normal size.
; -----------------------------------------------------------------------------
MinishWorld_IsVisible:
{
  LDA.l MinishTinyRoom_Active : BNE .visible
  LDA.l !MinishWorld_CurrentMask : CMP.b #$05 : BEQ .visible
  CLC : RTL
.visible
  SEC : RTL
}

; -----------------------------------------------------------------------------
; MinishWorld_ResolveIndoorPrep
; Entry: M=8, X=8, $A0/$A1 = room word, X = sprite slot.
; Exit:  M=8, X=8, preserves X, Y, DBR.
;        Carry SET -> A = resolved ground Minish subtype ($09..$0D).
;        Carry CLEAR -> not a Minish OOSR v2 room ($014B..$014F).
; -----------------------------------------------------------------------------
MinishWorld_ResolveIndoorPrep:
{
  REP #$20
  LDA.b $A0
  CMP.w #$014B : BCC .not_minish
  CMP.w #$0150 : BCS .not_minish
  SEP #$20
  ; Eon Abyss ($7EF3CA == #$40) auto-selects Abyss GBC Picori ($0D) on Slot 3
  LDA.l !MinishWorld_WorldFlag : CMP.b #$40 : BNE .kalyxo_room
    LDA.b #$0D
    SEC : RTL

.kalyxo_room
  LDA.b $A0
  SEC : SBC.b #$4B
  PHX : TAX
  LDA.l MinishWorld_RoomSubtypeTable, X
  PLX
  SEC : RTL

.not_minish
  SEP #$20
  CLC : RTL
}

MinishWorld_RoomSubtypeTable:
  ;     $014B  $014C  $014D  $014E  $014F
  ;     Craft  Forest Forest Town   Elder
  db    $0B,   $09,   $09,   $0A,   $0C

; -----------------------------------------------------------------------------
; MinishWorld_DrawAbyssPicori
; Draws subtype $0D (Abyss GBC Picori) strictly from Slot 3 (tile $E2) using
; universal LW SP4 ($29 / $69 H-flip) with ZERO Slot 1 claims and ZERO CGRAM
; writes (Sword/Shield SP5 and Gloves SP6 stay untouched).
; Entry: M=8, X=8, X = sprite slot, DBR < $40 (Bank $32 mirrors low WRAM).
; Exit:  M=8, X=8, Carry CLEAR if drawn, Carry SET if offscreen.
; -----------------------------------------------------------------------------
MinishWorld_DrawAbyssPicori:
{
  JSL Sprite_PrepOamCoord : BCC .on_screen
    SEC : RTL
.on_screen
  JSL Sprite_OAM_AllocateDeferToPlayer
  LDY.b #$00
  LDA.b $00 : STA.b ($90), Y
  INY
  LDA.b $02 : STA.b ($90), Y
  INY
  LDA.b #$E2 : STA.b ($90), Y         ; Slot 3 Abyss GBC Picori tile ($E2)
  INY
  LDA.w SprAction, X : CMP.b #$03 : BNE .no_hflip
    LDA.b #$69 : BRA .write_prop      ; H-flip + pri 2 + NT1 + universal SP4 ($08)
.no_hflip
  LDA.b #$29                          ; pri 2 + NT1 + universal SP4 ($08)
.write_prop
  STA.b ($90), Y
  LDY.b #$00
  LDA.b #$02 : ORA.b $0F : STA.b ($92), Y ; 16x16 OAM tile
  CLC : RTL
}

; -----------------------------------------------------------------------------
; MinishWorld_Interact
; Scale-aware solicited talk handler for ground Minish subtypes $09..$0D.
; Uses SelectReactionMessage (Core/progression.asm) for crystal progression,
; MinishWorldFlags ($7EF48F) for quest/first-meet state, and !MakuTree_GameCleared
; for post-credits Peacetime awareness.
; Entry: M=8, X=8, X = sprite slot, DBR < $40.
; Exit:  M=8, X=8, preserves X, DBR restored.
; -----------------------------------------------------------------------------
MinishWorld_Interact:
{
  PHB : PEA $0000 : PLB : PLB

  ; Peacetime override (!MakuTree_GameCleared) takes precedence for all Minish
  LDA.l MakuTreeQuest : BIT.b #!MakuTree_GameCleared : BEQ .select_by_subtype
    LDA.b #(!MinishMsg_Peacetime&$FF)
    LDY.b #(!MinishMsg_Peacetime>>8)
    BRA .show_msg

.select_by_subtype
  LDA.w SprSubtype, X
  CMP.b #$09 : BEQ .sub_forest
  CMP.b #$0A : BEQ .sub_town
  CMP.b #$0B : BEQ .sub_craft
  CMP.b #$0C : BEQ .sub_elder
  ; Default / $0D Abyss GBC Picori
  LDA.b #(!MinishMsg_AbyssPicori&$FF)
  LDY.b #(!MinishMsg_AbyssPicori>>8)
  BRA .show_msg

.sub_forest
  ; Crystal-aware reaction table via SelectReactionMessage (Core/progression.asm:197)
  REP #$20
  LDA.w #MinishWorld_ForestReactionTable : STA.b $00
  SEP #$20
  LDA.b #(MinishWorld_ForestReactionTable>>16) : STA.b $02
  JSL SelectReactionMessage
  BRA .show_msg

.sub_town
  LDA.b #(!MinishMsg_TownDefault&$FF)
  LDY.b #(!MinishMsg_TownDefault>>8)
  BRA .show_msg

.sub_craft
  LDA.l MinishWorldFlags : BIT.b #!MinishWorld_KalyxoCraftDone : BNE .craft_done
    LDA.b #(!MinishMsg_CraftDefault&$FF)
    LDY.b #(!MinishMsg_CraftDefault>>8)
    BRA .show_msg
.craft_done
  LDA.b #(!MinishMsg_CraftDone&$FF)
  LDY.b #(!MinishMsg_CraftDone>>8)
  BRA .show_msg

.sub_elder
  LDA.l MinishWorldFlags : BIT.b #!MinishWorld_MetElder : BNE .elder_repeat
    LDA.b #(!MinishMsg_ElderIntro&$FF)
    LDY.b #(!MinishMsg_ElderIntro>>8)
    BRA .show_msg
.elder_repeat
  LDA.b #(!MinishMsg_ElderRepeat&$FF)
  LDY.b #(!MinishMsg_ElderRepeat>>8)

.show_msg
  JSL Sprite_ShowSolicitedMessageIfPlayerFacing
  BCC .done

  ; Record MinishWorldFlags ($7EF48F) progression bits on successful talk
  LDA.l MinishWorldFlags : ORA.b #!MinishWorld_FirstShrinkSeen
  STA.l MinishWorldFlags

  ; Canopy Minish House ($014D) discovery bit
  REP #$20
  LDA.b $A0 : CMP.w #$014D
  SEP #$20
  BNE .chk_sub_flags
    LDA.l MinishWorldFlags : ORA.b #!MinishWorld_CanopyHouseFound
    STA.l MinishWorldFlags

.chk_sub_flags
  LDA.w SprSubtype, X
  CMP.b #$0C : BNE .chk_abyss_flag
    LDA.l MinishWorldFlags : ORA.b #!MinishWorld_MetElder
    STA.l MinishWorldFlags
    BRA .done
.chk_abyss_flag
  CMP.b #$0D : BNE .done
    LDA.l MinishWorldFlags : ORA.b #!MinishWorld_AbyssPicoriHelped
    STA.l MinishWorldFlags

.done
  PLB : RTL
}

MinishWorld_ForestReactionTable:
  db 3   : dw !MinishMsg_ForestMid     ; >= 3 crystals: mid-game reaction
  db $00 : dw !MinishMsg_ForestDefault ; default: early-game greeting

MinishWorld_Bank67End:
print "MinishWorld Bank $67 end PC: ", pc, " (", dec(MinishWorld_Bank67End-MinishWorld_Bank67Start), " bytes, free: ", dec($67C000-MinishWorld_Bank67End), " B)"
assert pc() <= $67C000, "MinishWorld exceeded Bank $67 slice ($67BC00..$67BFFF before OOST World-1)"
pullpc

; -----------------------------------------------------------------------------
; Bank $68 Slice ($68FA80..$68FFFF) — Pointer Installer & $02AF..$02B7 Dialogue
; -----------------------------------------------------------------------------
pushpc
org $68FA80 ; @manifest-org-bank=$68
; Overworld/sky_tile_types.asm sets this define beside WaywardTileTypes_Bank68End;
; asar defined() only sees !defines, not labels.
if defined("WAYWARD_TILE_TYPES_BANK68_END_DEFINED")
  assert WaywardTileTypes_Bank68End <= $68FA80, "WaywardTileTypes overlapped MinishWorld Bank $68 slice ($68FA80)"
endif

MinishWorld_Bank68Start:

; Install 24-bit pointers for $02AF..$02B7 into $7F71C0+(id*3).
; Entry: M=16, X=16 (called from MinishTutorialPointers). Preserves A, X, Y, P, DBR.
MinishWorld_InstallMessagePointers:
{
  PHP : PHB : REP #$30 : PHA : PHX : PHY
  SEP #$20
  LDA.b #$7F : PHA : PLB
  REP #$20
  LDX.w #$0000
  LDY.w #$0000
.loop
  LDA.l MinishWorld_MsgPtrTable, X
  STA.w $71C0+(!MinishWorld_FirstMsgId*3), Y
  SEP #$20
  LDA.b #(MinishWorld_Bank68Start>>16)
  STA.w $71C2+(!MinishWorld_FirstMsgId*3), Y
  REP #$20
  INX : INX
  INY : INY : INY
  CPX.w #(!MinishWorld_MsgCount*2)
  BCC .loop
  REP #$30 : PLY : PLX : PLA : PLB : PLP
  RTL
}

MinishWorld_MsgPtrTable:
  dw MinishMsgData_2AF
  dw MinishMsgData_2B0
  dw MinishMsgData_2B1
  dw MinishMsgData_2B2
  dw MinishMsgData_2B3
  dw MinishMsgData_2B4
  dw MinishMsgData_2B5
  dw MinishMsgData_2B6
  dw MinishMsgData_2B7

; $2AF: Forest Minish (default)
MinishMsgData_2AF:
  db $7A, $02, $0E, $21, $3E, $59, $00, $59, $1B, $22, $20, $59, $1F, $28, $25, $24
  db $59, $30, $21, $28, $75, $2C, $21, $2B, $1A, $27, $24, $59, $2D, $28, $59, $28
  db $2E, $2B, $59, $2C, $22, $33, $1E, $3E, $76, $16, $1E, $25, $1C, $28, $26, $1E
  db $42, $59, $25, $22, $2D, $2D, $25, $1E, $59, $21, $1E, $2B, $28, $41, $7E, $73
  db $0B, $28, $28, $24, $59, $1F, $28, $2B, $59, $20, $25, $28, $30, $22, $27, $20
  db $59, $29, $28, $2D, $2C, $73, $1A, $27, $1D, $59, $26, $28, $2C, $2C, $32, $59
  db $2C, $2D, $2E, $26, $29, $2C, $59, $2D, $28, $73, $2C, $25, $22, $29, $59, $22
  db $27, $2D, $28, $59, $2D, $22, $27, $32, $59, $2B, $28, $28, $26, $2C, $41, $7F

; $2B0: Forest Minish (3+ Crystals)
MinishMsgData_2B0:
  db $7A, $02, $13, $21, $1E, $59, $2B, $28, $28, $2D, $2C, $59, $21, $2E, $26, $59
  db $30, $22, $2D, $21, $75, $2D, $21, $1E, $59, $04, $2C, $2C, $1E, $27, $1C, $1E
  db $2C, $59, $32, $28, $2E, $51, $2F, $1E, $76, $20, $1A, $2D, $21, $1E, $2B, $1E
  db $1D, $42, $59, $6A, $3E, $7E, $73, $04, $2F, $1E, $27, $59, $1B, $1E, $27, $1E
  db $1A, $2D, $21, $59, $2D, $21, $1E, $73, $1C, $1A, $27, $28, $29, $32, $42, $59
  db $30, $1E, $59, $0C, $22, $27, $22, $2C, $21, $73, $1F, $1E, $1E, $25, $59, $0A
  db $1A, $25, $32, $31, $28, $59, $30, $1A, $24, $22, $27, $20, $41, $7F

; $2B1: Town Minish (default)
MinishMsgData_2B1:
  db $7A, $02, $12, $21, $21, $3E, $59, $01, $22, $20, $59, $1F, $28, $25, $24, $59
  db $30, $1A, $25, $24, $75, $2B, $22, $20, $21, $2D, $59, $29, $1A, $2C, $2D, $59
  db $28, $2E, $2B, $59, $1D, $28, $28, $2B, $2C, $76, $30, $22, $2D, $21, $28, $2E
  db $2D, $59, $1A, $59, $1C, $25, $2E, $1E, $3E, $7E, $73, $16, $1E, $59, $2D, $22
  db $1D, $32, $59, $2D, $21, $1E, $22, $2B, $59, $26, $22, $25, $25, $2C, $73, $1A
  db $27, $1D, $59, $25, $1E, $1A, $2F, $1E, $59, $2C, $26, $1A, $25, $25, $59, $20
  db $22, $1F, $2D, $2C, $73, $22, $27, $59, $2D, $21, $1E, $59, $2D, $1A, $25, $25
  db $59, $20, $2B, $1A, $2C, $2C, $41, $7F

; $2B2: Craft Minish (default)
MinishMsgData_2B2:
  db $7A, $02, $13, $1A, $29, $42, $59, $2D, $1A, $29, $42, $59, $29, $28, $25, $22
  db $2C, $21, $3E, $75, $0E, $2E, $2B, $59, $2D, $22, $27, $32, $59, $2D, $28, $28
  db $25, $2C, $59, $26, $1E, $27, $1D, $76, $20, $1E, $1A, $2B, $2C, $59, $1B, $22
  db $20, $59, $21, $1A, $27, $1D, $2C, $59, $26, $22, $2C, $2C, $41, $7E, $73, $01
  db $2B, $22, $27, $20, $59, $26, $1E, $59, $1A, $59, $2C, $29, $1A, $2B, $24, $59
  db $28, $1F, $73, $0A, $1A, $25, $32, $31, $28, $59, $28, $2B, $1E, $59, $1A, $27
  db $1D, $59, $08, $51, $25, $25, $73, $2D, $2E, $27, $1E, $59, $32, $28, $2E, $2B
  db $59, $20, $1E, $1A, $2B, $59, $2B, $22, $20, $21, $2D, $3E, $7F

; $2B3: Craft Minish (after KalyxoCraftDone)
MinishMsgData_2B3:
  db $7A, $02, $05, $22, $27, $1E, $59, $30, $28, $2B, $24, $42, $59, $6A, $3E, $75
  db $13, $21, $1A, $2D, $59, $0A, $1A, $25, $32, $31, $28, $59, $2C, $21, $1E, $1E
  db $27, $76, $2C, $21, $22, $27, $1E, $2C, $59, $25, $22, $24, $1E, $59, $27, $1E
  db $30, $41, $7E, $73, $12, $2D, $28, $29, $59, $1B, $32, $59, $28, $2E, $2B, $59
  db $1B, $1E, $27, $1C, $21, $73, $1A, $27, $32, $2D, $22, $26, $1E, $59, $32, $28
  db $2E, $59, $2C, $21, $2B, $22, $27, $24, $73, $1D, $28, $30, $27, $59, $2D, $21
  db $22, $2C, $59, $30, $1A, $32, $41, $7F

; $2B4: Minish Elder (first meeting)
MinishMsgData_2B4:
  db $7A, $02, $16, $1E, $25, $1C, $28, $26, $1E, $42, $59, $6A, $41, $59, $05, $1E
  db $30, $75, $21, $2E, $26, $1A, $27, $2C, $59, $21, $1A, $2F, $1E, $59, $30, $1A
  db $25, $24, $1E, $1D, $76, $28, $2E, $2B, $59, $21, $22, $1D, $1D, $1E, $27, $59
  db $21, $1A, $25, $25, $2C, $41, $7E, $73, $12, $1E, $1E, $24, $59, $2D, $21, $1E
  db $59, $2C, $21, $2B, $22, $27, $1E, $2C, $59, $1A, $27, $1D, $73, $2D, $22, $27
  db $32, $59, $1C, $2B, $1E, $2F, $22, $1C, $1E, $2C, $41, $59, $12, $26, $1A, $25
  db $25, $73, $29, $1A, $2D, $21, $2C, $59, $28, $29, $1E, $27, $59, $1B, $22, $20
  db $59, $1F, $1A, $2D, $1E, $2C, $41, $7F

; $2B5: Minish Elder (repeat)
MinishMsgData_2B5:
  db $7A, $02, $11, $1E, $26, $1E, $26, $1B, $1E, $2B, $42, $59, $2C, $2D, $1A, $32
  db $59, $2C, $26, $1A, $25, $25, $75, $2D, $28, $59, $2C, $29, $1E, $1A, $24, $59
  db $30, $22, $2D, $21, $59, $2E, $2C, $42, $59, $28, $2B, $76, $30, $1E, $51, $25
  db $25, $59, $1D, $2E, $1C, $24, $59, $1F, $2B, $28, $26, $59, $2F, $22, $1E, $30
  db $41, $7E, $73, $0C, $1A, $32, $59, $2D, $21, $1E, $59, $25, $22, $20, $21, $2D
  db $59, $28, $1F, $59, $2D, $21, $1E, $73, $04, $2C, $2C, $1E, $27, $1C, $1E, $2C
  db $59, $20, $2E, $22, $1D, $1E, $59, $32, $28, $2E, $2B, $73, $2C, $2D, $1E, $29
  db $2C, $42, $59, $32, $28, $2E, $27, $20, $59, $21, $1E, $2B, $28, $41, $7F

; $2B6: Abyss GBC Picori
MinishMsgData_2B6:
  db $7A, $02, $04, $1E, $24, $3E, $59, $04, $2F, $1E, $27, $59, $22, $27, $59, $2D
  db $21, $22, $2C, $75, $1D, $1A, $2B, $24, $59, $2B, $1E, $1F, $25, $1E, $1C, $2D
  db $22, $28, $27, $42, $59, $1A, $76, $0F, $22, $1C, $28, $2B, $22, $59, $1F, $22
  db $27, $1D, $2C, $59, $1A, $59, $27, $28, $28, $24, $3E, $7E, $73, $12, $2D, $1E
  db $29, $59, $28, $27, $59, $1A, $59, $26, $1A, $20, $22, $1C, $59, $2C, $2D, $2E
  db $26, $29, $73, $2D, $28, $59, $2C, $21, $2B, $22, $27, $24, $59, $1A, $27, $1D
  db $59, $2C, $25, $22, $29, $73, $29, $1A, $2C, $2D, $59, $00, $1B, $32, $2C, $2C
  db $59, $30, $1A, $25, $25, $2C, $41, $7F

; $2B7: Ground Minish Peacetime
MinishMsgData_2B7:
  db $7A, $02, $07, $2E, $2B, $2B, $1A, $32, $42, $59, $6A, $3E, $59, $13, $21, $1E
  db $75, $1D, $1A, $2B, $24, $27, $1E, $2C, $2C, $59, $25, $22, $1F, $2D, $1E, $1D
  db $59, $1F, $2B, $28, $26, $76, $1E, $2F, $1E, $2B, $32, $59, $2B, $28, $28, $2D
  db $59, $1A, $27, $1D, $59, $2B, $28, $28, $1F, $3E, $7E, $73, $0E, $2E, $2B, $59
  db $21, $22, $1D, $1D, $1E, $27, $59, $2F, $22, $25, $25, $1A, $20, $1E, $2C, $73
  db $1C, $1E, $25, $1E, $1B, $2B, $1A, $2D, $1E, $59, $0A, $1A, $25, $32, $31, $28
  db $51, $2C, $73, $27, $1E, $30, $1B, $28, $2B, $27, $59, $29, $1E, $1A, $1C, $1E
  db $3E, $7F

MinishWorld_Bank68End:
print "MinishWorld Bank $68 end PC: ", pc, " (", dec(MinishWorld_Bank68End-MinishWorld_Bank68Start), " bytes, free: ", dec($690000-MinishWorld_Bank68End), " B)"
assert pc() <= $690000, "MinishWorld exceeded Bank $68 slice ($68FA80..$68FFFF)"
pullpc

endif ; !ENABLE_MINISH_WORLD_CONTENT == 1

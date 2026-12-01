; =========================================================
; Lyra talkers (!ENABLE_LYRA_TALKERS, default off)
;
; Talk-only NPCs on the Lyra crescent island (parent area $B3: screens
; $B3/$B4/$BB/$BC) and the fishing village (parent $A0: screens $A0/$A1). They are vanilla ShopMan ($BB) sprites placed in the
; overworld day list (phase 1). Lyra day sprite set $1B loads sheet $4B, so
; the ShopMan body draws without a sheet swap (scawful picked "ShopMan look",
; 2026-11-15).
;
; Overworld sprites have no subtype byte, so SpritePrep_Shopkeeper is hooked:
; on these screens it sets type !LyraTalkerType in $0E80 instead of scanning
; the shop room table with a stale $A0. The talker index (SprMiscA, $0DA0)
; comes from the sprite's spawn position; an unknown position uses entry 0.
; Sprite_BB_Shopkeeper's Oracle dispatch (Core/early_game_balance.asm) sends
; types >= $0E here; type $0E stays the Banana shop item.
;
; Messages are PLACEHOLDERS (vanilla shop/thief lines) until scawful approves
; the wording. Progression gates and the gear take/return are not built.
; =========================================================


!LyraTalkerType = $0F

; SpritePrep_Shopkeeper: LDA.b $A0 : LDY.b #$00 (4 bytes), before the room scan.
pushpc
org $068C0C ; @hook module=Sprites name=LyraTalker_Prep kind=jml target=LyraTalker_Prep
  JML LyraTalker_Prep
assert pc() == $068C10
pullpc

; In: X = slot, 8-bit A/X/Y. Out: returns through SpritePrep_Shopkeeper's RTS.
LyraTalker_Prep:
{
  LDA.b $1B : BNE .vanilla                 ; overworld only
  LDA.b $8A
  CMP.b #$A0 : BEQ .ours                   ; fishing village (wide $A0/$A1)
  CMP.b #$A1 : BEQ .ours
  CMP.b #$B3 : BEQ .ours
  CMP.b #$B4 : BEQ .ours
  CMP.b #$BB : BEQ .ours
  CMP.b #$BC : BNE .vanilla
  .ours
  LDA.b #!LyraTalkerType : STA.w $0E80,X
  PHB : PHK : PLB
  JSR LyraTalker_FindIndex                 ; Y = index
  TYA : STA.w SprMiscA,X
  LDA.w LyraTalker_Frames,Y : STA.w $0DC0,X
  PLB
  JML $068C71                              ; RTS (SpritePrep_Shopkeeper_SetType)
  .vanilla
  LDA.b $A0 : LDY.b #$00                   ; replaced code
  JML $068C10                              ; .next_room
}

; In: X = slot, DBR = this bank. Out: Y = talker index (0 if no match).
LyraTalker_FindIndex:
{
  REP #$20
  LDA.w SprX,X : AND.w #$00FF : STA.b $00
  LDA.w SprXH,X : AND.w #$00FF : XBA : ORA.b $00 : AND.w #$FFF0 : STA.b $00
  LDA.w SprY,X : AND.w #$00FF : STA.b $02
  LDA.w SprYH,X : AND.w #$00FF : XBA : ORA.b $02 : AND.w #$FFF0 : STA.b $02
  LDY.b #$00
  .next
    LDA.w LyraTalker_PosX,Y : BMI .none    ; $FFFF ends the table
    CMP.b $00 : BNE .skip
    LDA.w LyraTalker_PosY,Y : CMP.b $02 : BEQ .found
    .skip
    INY #2
    BRA .next
  .found
  SEP #$20
  TYA : LSR A : TAY
  RTS
  .none
  SEP #$20
  LDY.b #$00
  RTS
}

; Called from ShopBalance_Dispatch1E for $0E80 >= $0E. DBR = $1E, X = slot.
ShopBalance_OracleType:
{
  LDA.w $0E80,X : CMP.b #!LyraTalkerType : BEQ LyraTalker_Main
  JML ShopBalance_Banana
}

LyraTalker_Main:
{
  ; Light World clerk body (Shopkeeper_StandardClerk .light_world): head +
  ; body 16x16 pair, palette 7. SingleLarge is the Dark World clerk path and
  ; draws a generic class tile instead.
  LDA.w SprMiscA,X : CMP.b #$04 : BCS .villager
  LDA.b #$07 : STA.w $0F50,X
  JSL $05F91B                              ; SpriteDraw_Shopkeeper
  BRA .drawn
  .villager
  JSR LyraTalker_DrawVillager
  .drawn

  ; Sprite_CheckIfActive_Bank1E ($1EFE78), inline.
  LDA.w $0DD0,X : CMP.b #$09 : BNE .exit
  LDA.w $0FC1 : BNE .exit
  LDA.b $11 : BNE .exit
  LDA.w $0CAA,X : BMI .active
  LDA.w $0F00,X : BNE .exit
  .active
  JSL $1EF4F3                              ; Sprite_BehaveAsBarrier

  ; Same idle animation as the Light World clerk: body frame flips every 16 frames.
  LDA.b $1A : LSR #4 : AND.b #$01 : STA.w $0DC0,X

  PHB : PHK : PLB
  LDA.w SprMiscA,X : ASL A : TAY
  LDA.w LyraTalker_Messages,Y : PHA
  LDA.w LyraTalker_Messages+1,Y : TAY
  PLA
  PLB
  JSL $05E1A7                              ; Sprite_ShowSolicitedMessage
  .exit
  RTL
}

; Fishing-village talkers (index 4-8) each get their own head/body from sprite
; sheet $4B (slot 0, already in day set $1B and night set $32) and palette.
; In: X = slot, SprMiscA = 4..8, $0DC0 = idle frame 0/1.
LyraTalker_DrawVillager:
{
  PHB : PHK : PLB
  LDA.w SprMiscA,X : SEC : SBC.b #$04
  TAY
  LDA.w LyraTalker_VillagerProps,Y : STA.w $0F50,X
  TYA : ASL A : ORA.w $0DC0,X              ; look*2 + frame
  REP #$20
  AND.w #$00FF : ASL #4                    ; 16 bytes per frame
  CLC : ADC.w #LyraTalker_VillagerOam : STA.b $08
  SEP #$20
  LDA.b #$02 : STA.b $06 : STZ.b $07
  JSL $05DF75                              ; SpriteDraw_Tabulated_player_deferred
  JSL $06DC54                              ; SpriteDraw_Shadow_long
  PLB
  RTS
}

; One row per talker. Position = spawn X/Y (low nibble ignored). Parent $B3
; is the 2x2 area at X $0600-$09FF, Y $0C00-$0FFF; tile (tx,ty) in the
; 64x64 area -> X = $0600 + tx*16, Y = $0C00 + ty*16. asar has no
; operator precedence (left to right), so keep the parentheses. Tiles from the roster
; board (ROSTER.md, AFS scratch); provisional until the crescent terrain pass.
LyraTalker_PosX:
  dw $0600+(49*16)                           ; 0 T1 wreck robber leader (49,44)
  dw $0600+(40*16)                           ; 1 T2 camp trader (40,46)
  dw $0600+(15*16)                           ; 2 T3 shell-game thief (15,38)
  dw $0600+(30*16)                           ; 3 T4 brawler (30,16)
  ; Fishing village: parent $A0 (2x1) at X $0000, Y $0800. Tiles rechecked
  ; against the 3-hut layout (Q2 A, 2026-12-01); each spawn is a phase-1 $BB
  ; in the $A0 sprite list at the same tile. The south pier is scenery.
  dw $0000+(32*16)                           ; 4 V1 old boatman, lake beach (32,25)
  dw $0000+(36*16)                           ; 5 V2 cartographer, village path (36,20)
  dw $0000+(40*16)                           ; 6 V3 net-mender, lake shore (40,22)
  dw $0000+(45*16)                           ; 7 V4 (unused: (45,19) is now a Sea Zora citizen $B8, Q villagers B)
  dw $0000+(34*16)                           ; 8 V5 kid, west of the hut (34,17)
  dw $FFFF
LyraTalker_PosY:
  dw $0C00+(44*16)
  dw $0C00+(46*16)
  dw $0C00+(38*16)
  dw $0C00+(16*16)
  dw $0800+(25*16)                           ; 4 V1
  dw $0800+(20*16)                           ; 5 V2
  dw $0800+(22*16)                           ; 6 V3
  dw $0800+(19*16)                           ; 7 V4
  dw $0800+(17*16)                           ; 8 V5
  dw $FFFF

; Initial $0DC0 frame (0/1 = SpriteDraw_Shopkeeper body pose); the idle
; animation overwrites it every frame.
LyraTalker_Frames:
  db $01, $00, $01, $00
  db $01, $00, $01, $00, $00                ; V1-V5

; PLACEHOLDER messages (vanilla) until approved Oracle text gets IDs.
LyraTalker_Messages:
  dw $0176                                 ; T1 (vanilla nice-thief line)
  dw $0165                                 ; T2 (vanilla shop clerk line)
  dw $0160                                 ; T3 (vanilla chest-game offer)
  dw $017E                                 ; T4 (vanilla thief line)
  ; V1-V5: vanilla placeholders; drafts await review (IDs $241-$246 claimed
  ; in AFS handoffs IDS.md).
  dw $0165                                 ; V1 ferry boatman
  dw $0165                                 ; V2 cartographer
  dw $0165                                 ; V3 net-mender
  dw $0165                                 ; V4 storyteller
  dw $0165                                 ; V5 kid


; One look per villager V1-V5 (sheet $4B heads: $00 hood, $04 bald,
; $06 long hair, $0A/$0C cap; bodies $10 robe, $24 vest, $26 holding a tool).
; $0F50 = palette*2 | OBJ page 1. Bare faces (bald, cap) keep natural skin
; only in $07/$09/$0B; the hood shades the face, so it takes light blue.
LyraTalker_VillagerProps:
  db $0B                                   ; V1 old boatman: bald, green
  db $05                                   ; V2 cartographer: hood, light blue
  db $07                                   ; V3 net-mender: long hair + tool, red
  db $09                                   ; V4 storyteller: cap + tool, purple
  db $0D                                   ; V5 kid: cap, yellow

; Two frames per look (body still / body H-flipped), 16 bytes each.
LyraTalker_VillagerOam:
  dw 0, -8 : db $04, $00, $00, $02 : dw 0, 0 : db $24, $00, $00, $02
  dw 0, -8 : db $04, $00, $00, $02 : dw 0, 0 : db $24, $40, $00, $02
  dw 0, -8 : db $00, $00, $00, $02 : dw 0, 0 : db $10, $00, $00, $02
  dw 0, -8 : db $00, $00, $00, $02 : dw 0, 0 : db $10, $40, $00, $02
  dw 0, -8 : db $06, $00, $00, $02 : dw 0, 0 : db $26, $00, $00, $02
  dw 0, -8 : db $06, $00, $00, $02 : dw 0, 0 : db $26, $40, $00, $02
  dw 0, -8 : db $0C, $00, $00, $02 : dw 0, 0 : db $26, $00, $00, $02
  dw 0, -8 : db $0C, $00, $00, $02 : dw 0, 0 : db $26, $40, $00, $02
  dw 0, -8 : db $0A, $00, $00, $02 : dw 0, 0 : db $10, $00, $00, $02
  dw 0, -8 : db $0A, $00, $00, $02 : dw 0, 0 : db $10, $40, $00, $02

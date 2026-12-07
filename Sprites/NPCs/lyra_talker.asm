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
; the wording. Crescent talkers 0-3 dispatch to Bank $6B Items/crescent_thieves.asm.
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
  ; Crescent Island Thieves (index 0-3): authentic Minish Cap 4BPP cast in Slot 1
  ; ($40..$6E, SP7 $0F) streamed via CrescentThieves_EnsureVram.
  ; Fishing-village talkers (index 4-8) draw from sheet $4B via LyraTalker_DrawVillager.
  LDA.w SprMiscA,X : CMP.b #$04 : BCS .villager
if defined("CRESCENT_THIEVES_NMI_UPLOAD")
  if !CRESCENT_THIEVES_NMI_UPLOAD == 1
    JSL CrescentThieves_EnsureVram|$800000
    JSR LyraTalker_DrawThief
    BRA .drawn
  endif
endif
  LDA.b #$07 : STA.w $0F50,X
  JSL $05F91B                              ; SpriteDraw_Shopkeeper fallback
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

  LDA.w SprMiscA,X : CMP.b #$04 : BCS .villager_msg
  JSL CrescentThieves_SelectTalkerMessage
  BRA .show_msg
  .villager_msg
  PHB : PHK : PLB
  ASL A : TAY
  LDA.w LyraTalker_Messages,Y : PHA
  LDA.w LyraTalker_Messages+1,Y : TAY
  PLA
  PLB
  .show_msg
  JSL $05E1A7                              ; Sprite_ShowSolicitedMessage (C=1 if talked)
  BCC .check_duel_hit
  LDA.w SprMiscA,X : CMP.b #$04 : BCS .exit
  JSL LyraTalker_DispatchCrescent
  BRA .exit

  .check_duel_hit
  LDA.w SprMiscA,X : CMP.b #$03 : BNE .exit
  JSL LyraTalker_TickBrawlerDuel
  .exit
  RTL
}

; Dispatch Crescent Island Thieves quest step when Link talks to T0..T3.
; In: X = slot, A = SprMiscA,X (0..3), M=8, X=8, DBR=$1E.
LyraTalker_DispatchCrescent:
{
  CMP.b #$00 : BEQ .t0_ambush
  CMP.b #$01 : BEQ .t1_trade
  CMP.b #$02 : BEQ .t2_camp
  CMP.b #$03 : BEQ .t3_duel
  RTL

  .t0_ambush
  JSL CrescentThieves_CaptureAndStrip
  BCC .done
  LDA.b #$04 : STA.l $7E012F               ; SFX3.$04 Angry soldier / ambush alert
  RTL

  .t1_trade
  JSL CrescentThieves_ReturnByTrade
  BCC .done
  LDA.b #$1B : STA.l $7E012F               ; SFX3 puzzle/item return chime
  RTL

  .t2_camp
  JSL CrescentThieves_ReturnByCampGame
  BCC .done
  LDA.b #$1B : STA.l $7E012F               ; SFX3 puzzle/item return chime
  RTL

  .t3_duel
  JSL CrescentThieves_StartFistDuel
  BCC .done
  LDA.b #$2D : STA.l $7E012E               ; SFX2 duel bell/start cue
  .done
  RTL
}

; Detect unarmed fist-punch hits on T3 (Brawler) while Crescent_DuelState == 1.
; Edge-triggered via Crescent_TempScratch so 1 punch swing = 1 hit (3 hits win).
; In: X = slot, M=8, X=8, DBR=$1E.
LyraTalker_TickBrawlerDuel:
{
  LDA.l Crescent_DuelState : CMP.b #$01 : BNE .clear_latch
  LDA.l $7EF359 : BNE .clear_latch             ; must fight unarmed (SRAM Sword == 0)
  LDA.b $3C : BEQ .clear_latch                 ; Link swing/punch timer == 0 -> reset latch
  LDA.l Crescent_TempScratch : BNE .done       ; already counted this swing

  ; Check proximity |LinkX - SprX| < 28 && |LinkY - SprY| < 28
  REP #$20
  LDA.w SprX,X : AND.w #$00FF : STA.b $00
  LDA.w SprXH,X : AND.w #$00FF : XBA : ORA.b $00
  SEC : SBC.b $22
  BPL .dx_pos : EOR.w #$FFFF : INC A
  .dx_pos
  CMP.w #$001C : BCS .too_far

  LDA.w SprY,X : AND.w #$00FF : STA.b $00
  LDA.w SprYH,X : AND.w #$00FF : XBA : ORA.b $00
  SEC : SBC.b $20
  BPL .dy_pos : EOR.w #$FFFF : INC A
  .dy_pos
  CMP.w #$001C : BCS .too_far
  SEP #$20

  LDA.b #$01 : STA.l Crescent_TempScratch
  LDA.b #$05 : STA.l $7E012E                   ; SFX2 unarmed punch impact
  JSL CrescentThieves_HitFistDuel
  BCC .done
  LDA.b #$1B : STA.l $7E012F                   ; SFX3 victory chime (Sword restored!)
  LDA.b #$94                                   ; !CrescentMsg_DuelVictory ($0294) lo
  LDY.b #$02                                   ; !CrescentMsg_DuelVictory ($0294) hi
  JSL $05E219                                  ; Sprite_ShowMessageUnconditional
  RTL

  .too_far
  SEP #$20
  RTL

  .clear_latch
  LDA.b #$00 : STA.l Crescent_TempScratch
  .done
  RTL
}

; Crescent Island Thieves (index 0-3) draw from the 2,048 B authentic Minish Cap
; 4BPP sheet streamed into Slot 1 ($40..$7F) using live SP7 ($0E | OBJ page 1 = $0F).
; In: X = slot, SprMiscA = 0..3, $0DC0 = idle frame 0/1.
LyraTalker_DrawThief:
{
  PHB : PHK : PLB
  LDA.b #$0F : STA.w $0F50,X               ; SP7 ($0E) | OBJ page 1 ($01)
  LDA.w SprMiscA,X : ASL A : ORA.w $0DC0,X ; thief*2 + frame (0..7)
  REP #$20
  AND.w #$00FF : ASL #4                    ; 16 bytes per frame
  CLC : ADC.w #LyraTalker_ThiefOam : STA.b $08
  SEP #$20
  LDA.b #$02 : STA.b $06 : STZ.b $07
  JSL $05DF75                              ; SpriteDraw_Tabulated_player_deferred
  JSL $06DC54                              ; SpriteDraw_Shadow_long
  PLB
  RTS
}

; Two 16x16 OAM tiles per frame (TOP at y-8, BOT at y+8) in Slot 1 ($40..$6E).
LyraTalker_ThiefOam:
  ; T0 Chief (F0, F1)
  dw 0, -8 : db $40, $00, $00, $02 : dw 0, 8 : db $42, $00, $00, $02
  dw 0, -8 : db $44, $00, $00, $02 : dw 0, 8 : db $46, $00, $00, $02
  ; T1 Trader (F0, F1)
  dw 0, -8 : db $48, $00, $00, $02 : dw 0, 8 : db $4A, $00, $00, $02
  dw 0, -8 : db $4C, $00, $00, $02 : dw 0, 8 : db $4E, $00, $00, $02
  ; T2 Trickster (F0, F1)
  dw 0, -8 : db $60, $00, $00, $02 : dw 0, 8 : db $62, $00, $00, $02
  dw 0, -8 : db $64, $00, $00, $02 : dw 0, 8 : db $66, $00, $00, $02
  ; T3 Brawler (F0, F1)
  dw 0, -8 : db $68, $00, $00, $02 : dw 0, 8 : db $6A, $00, $00, $02
  dw 0, -8 : db $6C, $00, $00, $02 : dw 0, 8 : db $6E, $00, $00, $02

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
  dw $0600+(31*16)                           ; 0 T1 Crescent Thieves chief/ambush (31,49) by camp hut door
  dw $0600+(36*16)                           ; 1 T2 camp shield trader (36,48) by campfire
  dw $0600+(39*16)                           ; 2 T3 camp-game thief (39,46) east camp clearing
  dw $0600+(32*16)                           ; 3 T4 North Horn fist-duel brawler (32,17)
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
  dw $0C00+(49*16)
  dw $0C00+(48*16)
  dw $0C00+(46*16)
  dw $0C00+(17*16)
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
  ; V1-V5 await dialogue approval. Allocate IDs in Data/dialogue/message_registry.json.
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

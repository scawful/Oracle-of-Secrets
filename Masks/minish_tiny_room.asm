; =============================================================================
; Minish "tiny room": Minish Cap scale trick (decisions.org 2026-11-30, D1 Giant
; Helmet ChuChu "B Minish Cap trick").
;
; Inside a listed room box, Minish Link grows back to full size with the normal
; transform poof: the room is drawn at Minish scale (giant props), so Link looks
; normal and the Giant Helmet ChuChu fight (Gust Jar) works unchanged. Leaving
; the box shrinks him back to Minish.
;
; MinishTinyRoom_Table format (7 B per entry, $FFFF-terminated):
;   +0 room   (2B: UW room $0000..$014F)
;   +2 x_min  (1B: room-local Tile8 X, 0..63, inclusive)
;   +3 x_max  (1B)
;   +4 y_min  (1B: room-local Tile8 Y, 0..63, inclusive)
;   +5 y_max  (1B)
;   +6 flags  (1B: reserved, 0)
; Tile8 position matches MinishWarp_CheckAndTrigger (.src_uw): X = ($22+8)/8,
; Y = ($20+16)/8, minus the room's quadrant origin.
;
; WRAM: MinishTinyRoom_Active ($7ED23E, 1B): 1 while Link was grown by a box.
; Zeroed by StartupMasks (MinishReturn block), Game Over and Save & Quit, and on
; the first settled overworld frame. Light World rooms only: in the Dark World
; ResetToLinkGraphics grows Link into GBC Link ($06), which is shrunk back too.
;
; Minish Link never grows while any part of him is on a $65 root tile
; (MinishTinyRoom_LinkOnMinishTile): full-size Link cannot stand on $65.
; =============================================================================

; -----------------------------------------------------------------------------
; MinishTinyRoom_Tick (called from MinishWarp_Tick, once per Link frame)
; Entry: any M/X, any DBR. Exit: A/X/Y/P/DBR/D preserved.
; -----------------------------------------------------------------------------
MinishTinyRoom_Tick:
{
  ; Exact 0-side-effect fast-exit when not grown by a tiny room and not Minish ($05).
  PHP
  REP #$20
  PHA
  SEP #$20
  LDA.l MinishTinyRoom_Active : BNE .full
  LDA.l $7E02B2 : CMP.b #$05 : BEQ .full
    REP #$20
    PLA
    PLP
    RTL
.full
  REP #$30
  PHX : PHY : PHD
  PHB : PEA.w $0000 : PLB : PLB
  LDA.w #$0000 : TCD
  SEP #$30
  ; Left the underworld while grown (exit door, mirror, song, warp out): drop
  ; the flag on the first settled overworld frame; Link stays full size.
  LDA.l MinishTinyRoom_Active : BEQ .uw_only
  LDA.b $10 : CMP.b #$09 : BEQ .ow_frame
  CMP.b #$0B : BNE .uw_only ; special overworld areas too
.ow_frame
  LDA.b $11 : BNE .done
    LDA.b #$00 : STA.l MinishTinyRoom_Active
    BRA .done
.uw_only
  LDA.b $10 : CMP.b #$07 : BNE .done
  ; Same guard as the Minish portal: no freeze, item, hop, menu or transition.
  JSL MinishPortal_CanAct_Long : BCC .done
  LDA.l MinishHop_State : BNE .done
  REP #$10
  JSR MinishTinyRoom_LinkInBox : BCC .outside
    ; Inside a box: grow Minish Link once.
    LDA.l MinishTinyRoom_Active : BNE .done
    LDA.w $02B2 : CMP.b #$05 : BNE .done
    ; Never grow on Minish-only $65 tiles (roots): full-size Link would be stuck.
    JSR MinishTinyRoom_LinkOnMinishTile : BCS .done
    LDA.b #$01 : STA.l MinishTinyRoom_Active
    BRA .toggle
.outside
  LDA.l MinishTinyRoom_Active : BEQ .done
    LDA.b #$00 : STA.l MinishTinyRoom_Active
    ; Shrink back plain or GBC Link; a mask put on inside keeps its form.
    LDA.w $02B2 : BEQ .toggle
    CMP.b #$06 : BNE .done
.toggle
  SEP #$30
  JSL MinishPortal_Toggle_Long
.done
  PLB
  REP #$30
  PLD : PLY : PLX : PLA
  PLP
  RTL
}

; C=1 when Link's room-local Tile8 position sits inside a table box for $A0.
; Entry: M=8, X=16, D=$0000, DBR=$00. Clobbers A/X, $00-$07 restored. Exit M=8.
MinishTinyRoom_LinkInBox:
{
  REP #$20
  LDA.b $00 : PHA : LDA.b $02 : PHA : LDA.b $04 : PHA : LDA.b $06 : PHA
  LDA.b $A0 : AND.w #$000F : ASL #6 : STA.b $04
  LDA.b $22 : CLC : ADC.w #$0008 : LSR #3
  SEC : SBC.b $04 : STA.b $04          ; local X
  CMP.w #$0040 : BCS .no
  LDA.b $A0 : AND.w #$0FF0 : ASL #2 : STA.b $06
  LDA.b $20 : CLC : ADC.w #$0010 : LSR #3
  SEC : SBC.b $06 : STA.b $06          ; local Y
  CMP.w #$0040 : BCS .no
  LDX.w #$0000
.scan
  LDA.l MinishTinyRoom_Table, X : CMP.w #$FFFF : BEQ .no
  CMP.b $A0 : BNE .next
  SEP #$20
  LDA.b $04
  CMP.l MinishTinyRoom_Table+2, X : BCC .next8
  LDA.l MinishTinyRoom_Table+3, X : CMP.b $04 : BCC .next8
  LDA.b $06
  CMP.l MinishTinyRoom_Table+4, X : BCC .next8
  LDA.l MinishTinyRoom_Table+5, X : CMP.b $06 : BCC .next8
    REP #$20
    PLA : STA.b $06 : PLA : STA.b $04 : PLA : STA.b $02 : PLA : STA.b $00
    SEP #$20
    SEC : RTS
.next8
  REP #$20
.next
  TXA : CLC : ADC.w #$0007 : TAX
  BRA .scan
.no
  REP #$20
  PLA : STA.b $06 : PLA : STA.b $04 : PLA : STA.b $02 : PLA : STA.b $00
  SEP #$20
  CLC : RTS
}

; C=1 when any Tile8 under Link's body is tile type $65 on either layer
; (COLMAPA $7F2000 and COLMAPB $7F3000; both, since double-layer rooms test both).
; Probes match vanilla UW movement collision (bank_07 TileDetect): X $22+0/8/15,
; Y $20+8/16/23/24 (moving down tests Y+24).
; Entry: M=8, X=16, D=$0000. Clobbers A/X, $00-$01 restored. Exit M=8.
MinishTinyRoom_LinkOnMinishTile:
{
  REP #$20
  LDA.b $00 : PHA
  LDX.w #$0016                          ; 12 probes, 2 B each
.probe
  LDA.b $20 : CLC : ADC.l MinishTinyRoom_ProbeDY, X
  AND.w #$01F8 : ASL #3 : STA.b $00     ; row * 64
  LDA.b $22 : CLC : ADC.l MinishTinyRoom_ProbeDX, X
  AND.w #$01F8 : LSR #3 : ORA.b $00
  PHX : TAX
  LDA.l $7F2000, X : AND.w #$00FF : CMP.w #$0065 : BEQ .yes_x
  LDA.l $7F3000, X : AND.w #$00FF : CMP.w #$0065 : BEQ .yes_x
  PLX
  DEX : DEX : BPL .probe
  PLA : STA.b $00
  SEP #$20
  CLC : RTS
.yes_x
  PLX
  PLA : STA.b $00
  SEP #$20
  SEC : RTS
}

MinishTinyRoom_ProbeDX: dw 0, 8, 15, 0, 8, 15, 0, 8, 15, 0, 8, 15
MinishTinyRoom_ProbeDY: dw 8, 8, 8, 16, 16, 16, 23, 23, 23, 24, 24, 24

; Boxes are D1 design data (grotto-design lane).
; Box floors only: start below the wall rows so Link never grows inside a hole.
; Enter/leave a box through MinishDoor_WarpTable entries, not walk-through $65
; tiles (full-size Link cannot cross $65).
MinishTinyRoom_Table:
  ; D1 $5B east hall: Giant Helmet ChuChu arena, its own room behind the Minish warp
  ; from $3B NE (scawful 2026-11-30 black-out idea, D1 v4). Whole east half.
  dw $005B : db 32, 63, 0, 63, $00
  ; D1 $4B SE Magic Mushroom chamber: "show the trick early" (D1 v4, scawful "Build v4").
  dw $004B : db 37, 58, 37, 62, $00
  ; Canopy Minish House ($014D): full interior giant-prop room (Minish Cap scale trick).
  dw $014D : db 6, 57, 8, 56, $00
  ; No D1 $09 row: $09 is drawn at normal scale, so a box there would poof Link with no
  ; in-world reason. F-PIT9 (Minish Link dropped into the $09 pocket) is fixed with room
  ; data instead: a Minish jar on the $09 platform (Data/dungeons/landing/d1_09_minish_jar_cmds.sh).
  dw $FFFF

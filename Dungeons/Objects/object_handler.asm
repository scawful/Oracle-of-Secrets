; Dungeon Object Handler

; Tile types
TileBehavior_Nothing = $07DC54
TileBehavior_Pit = $07DC8B
TileBehavior_Door = $07DD0A

org $018262 ; Object ID 0x31 ; @hook module=Dungeons
  dw ExpandedObject

org $018264 ; Object ID 0x32 ; @hook module=Dungeons
  dw ExpandedObject2

; Object 0x6E -> ExpandedObject3 (D3 prison table / Minish wall hole)
org $0182DC ; Object ID 0x6E ; @hook module=Dungeons name=ExpandedObject3_TableEntry kind=data protected_size=2
  assert read2($0182DC) == $90F8, "Object 0x6E pointer preimage changed"
  dw ExpandedObject3

org $0182A8 ; Object ID 0x54 ; @hook module=Dungeons
  dw SpriteBodyObjects

assert read4($0182AE) == $971A971A && read4($0182B2) == $971A971A, "Type-1 object slots 0x57-0x5A already occupied"
org $0182AE ; Object ID 0x57 ; @hook module=Dungeons name=MinecartTrack_LR_Pit kind=data
  dw TrackObject_Dispatch
org $0182B0 ; Object ID 0x58 ; @hook module=Dungeons name=MinecartTrack_UD_Pit kind=data
  dw TrackObject_Dispatch
org $0182B2 ; Object ID 0x59 ; @hook module=Dungeons name=MinecartTrack_LR_Floor kind=data
  dw TrackObject_Dispatch
org $0182B4 ; Object ID 0x5A ; @hook module=Dungeons name=MinecartTrack_UD_Floor kind=data
  dw TrackObject_Dispatch

; RoomDraw_WeirdUglyPot
org $018650 ; Object ID 230 ; @hook module=Dungeons
  dw HeavyPot

; Full vanilla entry owns PHX/PLX, buffer allocation, and layer/underlay capture.
DrawBigGraySegment = $01B33A

; Bank01 Free Space
org $01B53C ; @hook module=Dungeons
  ExpandedObject:
    JSL CustomObjectHandler
    RTS

  ExpandedObject2:
    JSL CustomObjectHandler2
    RTS

  SpriteBodyObjects:
    JSL SpriteObjectsDraw
    RTS

  HeavyPot:
    ; Object dispatcher: M/X=16, X=graphics offset, Y=tilemap byte offset.
    ; Tail entry preserves X/DBR/D and widths, advances Y by 4, returns via RTS.
    ; Preserve Oracle's $1111 pot attribute; graphics still use object $230.
    LDA.w #$1111
    JMP.w DrawBigGraySegment

  TrackObject_Dispatch:
    JSL MinecartTrack_Draw
    RTS

assert pc() <= $01B558

  ; Orphaned 5B RoomDraw_WeirdUglyPot slot (replaced at $018650 by HeavyPot).
  assert read4($01B30B) == $801212A9 && read1($01B30F) == $2A, "RoomDraw_WeirdUglyPot preimage changed"
  org $01B30B ; @hook module=Dungeons name=ExpandedObject3 kind=rtl target=CustomObjectHandler3
  ExpandedObject3:
    JSL CustomObjectHandler3
    RTS
  assert pc() == $01B310

; The removed InitHeavyPot occupied $2C8000-$2C8016. Keep all following
; custom object routines/data at their existing addresses.
org $2C8017
CustomObjectHandler:
{
  PHB : PHK : PLB
  PHX

  STZ $03 ; 03 will be used to store the object ID for custom config
  LDA $00 : PHA
  LDA $02 : PHA
  ; $00 Will be used for tile count and tile to skip
  LDA $B2 : ASL #2 : ORA $B4

  ;get the offset for the object data based on the object height
  ASL : TAX
  LDA .ObjOffset, X
  TAX

  .lineLoop
    LDA .ObjData, X : BNE .continue
      ;break
      BRA .Done
    .continue
    PHY ; Keep current position in the buffer

    STA $00 ; we save the tile count + tile to skip

    -- ;Tiles Loop
      INX : INX
      ;  Vhopppcc cccccccc
      LDA .ObjData, X : BEQ +
        STA [$BF], Y
      +

      INY : INY
      LDA $00 : DEC : STA $00 : AND #$001F : BNE +
        LDA $00 : XBA : AND #$00FF : STA $00
        PLA                                  ;Pull back position
        CLC : ADC $00 : TAY
        INX : INX
        BRA .lineLoop
      +

    BRA --

  .Done
  ; Fixed suspended straights share their graphics with real junctions.
  ; Arm the same post-draw collision pass as $57/$58 for these two forms.
  LDA.b $B2 : BNE .restore
  LDA.b $B4 : CMP.w #$0002 : BCS .restore
  LDA.w #$5452 : STA.l MinecartTrack_Magic
  LDA.b $A0 : STA.l MinecartTrack_RoomTag
.restore

  PLA : STA $02
  PLA : STA $00 ;Not sure if needed

  PLX
  PLB
  RTL

  .ObjOffset
    dw .LeftRight-.ObjData        ; 00
    dw .UpDown-.ObjData           ; 01
    dw .TopLeft-.ObjData          ; 02
    dw .TopRight-.ObjData         ; 03
    dw .Bottomleft-.ObjData       ; 04
    dw .BottomRight-.ObjData      ; 05
    dw .UpDownFloor-.ObjData      ; 06
    dw .LeftRightFloor-.ObjData   ; 07
    dw .TopLeftFloor-.ObjData     ; 08
    dw .TopRightFloor-.ObjData    ; 09
    dw .BottomleftFloor-.ObjData  ; 10
    dw .BottomRightFloor-.ObjData ; 11
    dw .FloorAny-.ObjData         ; 12
    dw .WallSwordHouse-.ObjData   ; 13
    dw .TrackAny-.ObjData         ; 14
    dw .SmallStatue-.ObjData      ; 15

  .ObjData
    .LeftRight
      incbin Data/track_LR.bin
    .UpDown
      incbin Data/track_UD.bin
    .TopLeft
      incbin Data/track_corner_TL.bin
    .TopRight
      incbin Data/track_corner_TR.bin
    .Bottomleft
      incbin Data/track_corner_BL.bin
    .BottomRight
      incbin Data/track_corner_BR.bin
    .UpDownFloor
      incbin Data/track_floor_UD.bin
    .LeftRightFloor
      incbin Data/track_floor_LR.bin
    .TopLeftFloor
      incbin Data/track_floor_corner_TL.bin
    .TopRightFloor
      incbin Data/track_floor_corner_TR.bin
    .BottomleftFloor
      incbin Data/track_floor_corner_BL.bin
    .BottomRightFloor
      incbin Data/track_floor_corner_BR.bin
    .FloorAny
      incbin Data/track_floor_any.bin
    .WallSwordHouse
      incbin Data/wall_sword_house.bin
    .TrackAny
      incbin Data/track_any.bin
    .SmallStatue
      incbin Data/small_statue.bin
}

SpriteObjectsDraw:
{
  PHB : PHK : PLB
  PHX

  STZ $03 ; 03 will be used to store the object ID for custom config
  LDA $00 : PHA
  LDA $02 : PHA
  ; $00 Will be used for tile count and tile to skip
  LDA $B2 : ASL #2 : ORA $B4

  ;get the offset for the object data based on the object height
  ASL : TAX
  LDA .ObjOffset, X
  TAX

  .lineLoop
      LDA .ObjData, X : BNE .continue
          ;break
          BRA .Done
      .continue
      PHY ; Keep current position in the buffer

      STA $00 ; we save the tile count + tile to skip

      -- ;Tiles Loop
          INX : INX
          ;  Vhopppcc cccccccc
          LDA .ObjData, X : BEQ +
              ORA.w #$0300
              STA [$BF], Y
          +

          INY : INY
          LDA $00 : DEC : STA $00 : AND #$001F : BNE +
              LDA $00 : XBA : AND #$00FF : STA $00
              PLA                                  ;Pull back position
              CLC : ADC $00 : TAY
              INX : INX
              BRA .lineLoop
          +

      BRA --

  .Done

  PLA : STA $02
  PLA : STA $00 ;Not sure if needed

  PLX
  PLB
  RTL

.ObjOffset
  dw .KydreeokBody-.ObjData     ; 00
  dw .ManhandlaBody1-.ObjData   ; 01

.ObjData
  .KydreeokBody
    incbin Data/kydreeok_body.bin
  .ManhandlaBody1
    incbin Data/manhandla_body_1a.bin
}


CustomObjectHandler2:
{
  PHB : PHK : PLB
  PHX

  STZ $03 ; 03 will be used to store the object ID for custom config
  LDA $00 : PHA
  LDA $02 : PHA
  ; $00 Will be used for tile count and tile to skip
  LDA $B2 : ASL #2 : ORA $B4

  ;get the offset for the object data based on the object height
  ASL : TAX
  LDA .ObjOffset, X
  TAX

  .lineLoop
    LDA .ObjData, X : BNE .continue
      ;break
      BRA .Done
    .continue
    PHY ; Keep current position in the buffer

    STA $00 ; we save the tile count + tile to skip

    -- ;Tiles Loop
      INX : INX
      ;  Vhopppcc cccccccc
      LDA .ObjData, X : BEQ +
        STA [$BF], Y
      +

      INY : INY
      LDA $00 : DEC : STA $00 : AND #$001F : BNE +
        LDA $00 : XBA : AND #$00FF : STA $00
        PLA                                  ;Pull back position
        CLC : ADC $00 : TAY
        INX : INX
        BRA .lineLoop
      +

    BRA --

  .Done

  PLA : STA $02
  PLA : STA $00 ;Not sure if needed

  PLX
  PLB
  RTL

  .ObjOffset
    dw .IceFurnace-.ObjData       ; 00
    dw .Firewood-.ObjData         ; 01
    dw .IceChair-.ObjData         ; 02
    dw .FloorTN-.ObjData ; 03
    dw .FloorTS-.ObjData ; 04
    dw .FloorTE-.ObjData ; 05
    dw .FloorTW-.ObjData ; 06
    dw .PitTN-.ObjData ; 07
    dw .PitTS-.ObjData ; 08
    dw .PitTE-.ObjData ; 09
    dw .PitTW-.ObjData ; 0A
    dw .TimberKettle-.ObjData ; 0B
    dw .SkyCrackHairline-.ObjData ; 0C
    dw .SkyCrackVent-.ObjData ; 0D
    dw .SkyCrackFissure-.ObjData ; 0E
    dw .SkyCrackDiag-.ObjData ; 0F

  .ObjData
    .IceFurnace
      incbin Data/furnace.bin
    .Firewood
      incbin Data/firewood.bin
    .IceChair
      incbin Data/ice_chair.bin
    .FloorTN
      incbin Data/track_floor_T_N.bin
    .FloorTS
      incbin Data/track_floor_T_S.bin
    .FloorTE
      incbin Data/track_floor_T_E.bin
    .FloorTW
      incbin Data/track_floor_T_W.bin
    .PitTN
      incbin Data/track_T_N.bin
    .PitTS
      incbin Data/track_T_S.bin
    .PitTE
      incbin Data/track_T_E.bin
    .PitTW
      incbin Data/track_T_W.bin
    .TimberKettle
      incbin Data/timber_kettle.bin
    .SkyCrackHairline
      incbin Data/sky_crack_hairline.bin
    .SkyCrackVent
      incbin Data/sky_crack_vent.bin
    .SkyCrackFissure
      incbin Data/sky_crack_fissure.bin
    .SkyCrackDiag
      incbin Data/sky_crack_diag.bin
}

; Bank $2C cursor after the object handler. together_warp_tag.asm orgs here.
ObjectHandler_CodeResume = pc()

; Resizable straight minecart track objects ($57-$5A, Bank $6C + Bank $01 hook, pushpc/pullpc isolated)
incsrc "Dungeons/Objects/minecart_track_objects.asm"

; First-class expanded objects ($F7, OOSO @ $73:9000 + Bank $01 hook, pushpc/pullpc isolated)
incsrc "Dungeons/Objects/expanded_objects.asm"

; Item ID 22B
org $00A9AC
  dw $0D28, $0D38, $4D28, $4D38

; org $01B306 ; RoomDraw_WeirdGloveRequiredPot
;   LDA.w #$1010

; Normal Door
; #obj2716:
;   dw $2888, $0808, $0818, $2889
;   dw $09EF, $0878, $6889, $09EF
;   dw $4878, $6888, $4808, $4818

; Unused door 3A
; #obj2866:
org $00C3B8
  dw $2888, $0808, $0818, $2889
;             09
  dw $282C, $082D, $6889, $682C
;      10
  dw $482D, $6888, $4808, $4818

; 282D
; 682D
; $682C

; #obj2866:
;   dw $282C, $0808, $080D, $282D
;   dw $09EF, $0878, $682D, $09EF
;   dw $4878, $682C, $4808, $480D

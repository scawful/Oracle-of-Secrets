; Current native cached-exit contract used by GoronCheckpoint/SpecialSoaring.
; NOT historical STV2 keys0186/0187. No exit/entrance allocation is emitted.
; Bound in QUEUE225 / Harbor Option 2: Kalyxo Docks $30 West Pier (10, 21) <-> Sea Zora Quay $99 (23, 19).
; Live rev5 parent $30 West Pier tile (10, 21) is $0FC0; $99 tile (23, 19) is still $085E.
; ENABLE_KALYXO_DOCKS_PROFILE: evaluated for MECH-02 — already shipped & retired
; (master a9554af5 deleted the flag; docks sheets are ordinary, not gated).
!KALYXO_BOAT_ENDPOINTS_BOUND = 1
!Boat_StopCount = 2
!Boat_EndpointWords = !Boat_StopCount*2
!Boat_DocksFacing = $0006
!Boat_IslandFacing = $0004
!Boat_DocksOpenTile = $0FC0
!Boat_IslandOpenTile = $085E
!Boat_DocksWaterTile = $02CD
!Boat_IslandWaterTile = $02C3

; Emit the native $32-byte payload already consumed at02E5D4. Bounds are
; the eight0600/0610 words; gfx0/gfx1 are AA0..AA3. No custom record format.
macro BoatNativeCache(area, sy, sx, y, x, origin, ty, tx, b0, b1, b2, b3, b4, b5, b6, b7, gfx0, gfx1)
if !KALYXO_BOAT_ENDPOINTS_BOUND == 1
  assert <area> < $C0 && <area> != $FFFF
  assert <sy> != $FFFF && <sx> != $FFFF && <y> != $FFFF && <x> != $FFFF
  assert <origin> != $FFFF && <ty> != $FFFF && <tx> != $FFFF
  assert <b0> != $FFFF && <b1> != $FFFF && <b2> != $FFFF && <b3> != $FFFF
  assert <b4> != $FFFF && <b5> != $FFFF && <b6> != $FFFF && <b7> != $FFFF
  assert <gfx0> != $FFFF && <gfx1> != $FFFF
endif
  dw <area>, $0016, <sy>, <sx>, <y>, <x>, <area>, <origin>
  dw <ty>, <tx>, <b0>, <b1>, <b2>, <b3>, <b4>, <b5>, <b6>, <b7>
  dw <gfx0>, <gfx1>, $0000, $0000, $0000, $0000, $0000
endmacro

macro BoatNativePlacements()
  assert !KALYXO_BOAT_ENDPOINTS_BOUND == 0 || !KALYXO_BOAT_ENDPOINTS_BOUND == 1
if !KALYXO_BOAT_ENDPOINTS_BOUND == 1
  assert !Boat_DocksFacing < 8 && (!Boat_DocksFacing&1) == 0
  assert !Boat_IslandFacing < 8 && (!Boat_IslandFacing&1) == 0
  assert !Boat_DocksOpenTile < $1000 && !Boat_IslandOpenTile < $1000
  assert !Boat_DocksWaterTile < $1000 && !Boat_IslandWaterTile < $1000
  assert !Boat_DocksOpenTile != !Boat_DocksWaterTile
  assert !Boat_IslandOpenTile != !Boat_IslandWaterTile
  assert !Boat_StopCount == 2 && !Boat_EndpointWords == 4
  ; Verify live base-ROM map properties mirrored by Boat_Caches so Yaze edits
  ; fail the build instead of silently desyncing the ferry. (Overworld Map32
  ; tiles are LZ2-compressed; Scripts/Build/check_yaze_owned_writes.py also
  ; asserts the live Map16 tiles at $30 (10,21) and $99 (23,19).)
  assert read1($02F88D+$30) == $02, "Docks $30 area size is no longer Wide ($02) in base ROM; update Boat_DocksCache"
  assert read1($288998+$30) == $30, "Docks $30 parent changed in base ROM; update Boat_DocksCache"
  assert (read1($00FC9C+$30)|$20) == $38, "Docks $30 area GFX ($0AA2) changed from $38 in base ROM; update Boat_DocksCache"
  assert read1($02F88D+$99) == $00, "Quay $99 area size is no longer Small ($00) in base ROM; update Boat_IslandCache"
  assert read1($288998+$99) == $99, "Quay $99 parent changed in base ROM; update Boat_IslandCache"
  assert (read1($00FC9C+$99)|$20) == $2B, "Quay $99 area GFX ($0AA2) changed from $2B in base ROM; update Boat_IslandCache"
  assert read1($05FD28) != $0F, "Expanded Tile16 table ($3D:8000) not active in base ROM"
  assert read2($3D8000+(!Boat_DocksOpenTile*8)) != $0000 || read2($3D8000+(!Boat_DocksOpenTile*8)+2) != $0000, "Boat_DocksOpenTile ($0FC0) is empty in base ROM Tile16 table"
  if read4($0FFF10) == $54534F4F && (read2($0FFF16)&$000C) == $000C && !Boat_IslandOpenTile >= $0800
    assert read2($24C000+((!Boat_IslandOpenTile-$0800)*8)) != $0000 || read2($24C000+((!Boat_IslandOpenTile-$0800)*8)+2) != $0000, "Boat_IslandOpenTile ($085E) is empty in World-2 high Tile16 bank ($24:C000)"
  else
    assert read2($3D8000+(!Boat_IslandOpenTile*8)) != $0000 || read2($3D8000+(!Boat_IslandOpenTile*8)+2) != $0000, "Boat_IslandOpenTile ($085E) is empty in base ROM Tile16 table"
  endif
endif
Boat_Caches:
Boat_DocksCache:
  ; Docks $30 West Pier area tile (10, 21): Y=$0D50, X=$00A0
  %BoatNativeCache($0030,$0D00,$0028,$0D50,$00A0,$0804,$0D6F,$00A7,$0C00,$0D1E,$0000,$0300,$0B20,$0E00,$FF00,$0400,$2000,$1C38)
Boat_IslandCache:
  ; Sea Zora Quay $99 tile (23, 19): Y=$0730, X=$0370
  %BoatNativeCache($0099,$06E0,$02F8,$0730,$0370,$071E,$074F,$0377,$0600,$071E,$0200,$0300,$0520,$0800,$0100,$0400,$2000,$2F2B)
Boat_CachesEnd:
  assert Boat_IslandCache-Boat_DocksCache == $32
  assert Boat_CachesEnd-Boat_Caches == $64
Boat_ArrivalFaces: dw !Boat_DocksFacing, !Boat_IslandFacing
Boat_OpenTiles: dw !Boat_DocksOpenTile, !Boat_IslandOpenTile
Boat_ClosedTiles: dw !Boat_DocksWaterTile, !Boat_IslandWaterTile
endmacro

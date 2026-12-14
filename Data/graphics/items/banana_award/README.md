# Banana harvest award

The silhouette is the existing Oracle menu BananaGFX: tile words 341E, 341F,
342E, 342F. No new pixels or room/sheet placements are authored. `menu-donor.png`
was exported with the native z3ed `gfx-tilemap-render` from private cartridge
`af1ee36f63387539821d89a02e33c2f4c919a556d5072251df6c425634cf08a4`, using
matching `oos168x.sym`, `Oracle_Menu_Palette`, and a 32x32 preview tilemap with
those four words in its upper-left 2x2 cells. CLI: local Yaze `16d227dd0`.

`recipe.json` samples exactly that 16x16 region. Original menu indices 21/22
become resident OBJ1 orange/gold 7/6, and menu background 23 becomes transparent
0. It writes no CGRAM. Rebuild the literal asset with the existing indexed codec:

    python3 /Users/scawful/src/hobby/yaze/scripts/pixel_art/pixel_art.py build Data/graphics/items/banana_award/recipe.json --out Data/graphics/items/banana_award/compiled

`compiled/tiles.4bpp` is four tiles in TL, TR, BL, BR order (128 bytes), copied to
native held-item WRAM $7EBD40..$7EBDBF. Ordinary NMI uploads to OBJ chars
$24/$25/$34/$35. The post-Ancilla renderer displays one 16x16 banana for 48 live
frames and does not change Link's state or movement. Item receipts and Lens
have priority; area/interior changes cancel the award. No shared graphics sheet
or VRAM upload hook is changed.

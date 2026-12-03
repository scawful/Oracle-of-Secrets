# Swiftblade and Waveblade

The two indexed PNGs are the editable masters. Each has ten consecutive 64 × 32 poses, followed by an eight-pixel swatch strip for each OBJ row. Frames 0–1 are the idle. Frames 2–9 draw the sword and open its sweep. Pixel zero is transparent. Each brother uses his own row from the Minish Cap Blade Brothers sheet ripped by **Some One** (SHA-256 `4bb9d0a24b3e9e0416ead58c9f0a819ae5790f58a50f955f52fe7135608ada65`). Swiftblade uses Oracle’s stock OBJ4 for his body and OBJ1 for the outer sword tiles. Waveblade uses Fishing Village OBJ6 on the top 16 pixels and OBJ5 below. His two 16-color strips record the village palettes in that order. The packer maps both strips to native 4bpp indices. The actor selects the stock rows in OAM and never writes CGRAM.

To repack an edited PNG, build the packer against the Yaze source tree and libpng. Run from the Oracle checkout.

```sh
c++ -std=c++17 -I "$HOME/src/hobby/yaze/src" $(pkg-config --cflags libpng) \
  Scripts/Graphics/pack_blade_brother.cc $(pkg-config --libs libpng) -o /tmp/pack-blade
/tmp/pack-blade Data/graphics/npcs/blade_brothers/swiftblade.png
/tmp/pack-blade Data/graphics/npcs/blade_brothers/waveblade.png
```

The packer emits the unique planar 8 × 8 characters and their pose indices, including the four fixed outer cells of the widest sweep in each .rim file. Those cells let the complete visible pose change in one VBlank. The assembler checks the end of each ROM allocation. Place sprite `$87` in a private overworld roster on Wayward parent `$23` or Fishing Village parent `$A0`. Approach and press **A** to see the demonstration.

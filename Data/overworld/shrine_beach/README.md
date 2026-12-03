# Shrine of Wisdom beach

The cracked, overturned pot on the southeast sand is the Minish portal. The upright open pot is solid. The west-bank root opening admits Minish Link to the shorebird nest. The two eggs are scenery. The original mosaic stair leads to entrance $81, room $0CA.

`editable.bps` carries the two native map grids ($91 and $99), their page-local Tile16 definitions, the entrance coordinate and the return from the Shrine. It converts the saved December 3 current-wall editable ROM (SHA-256 `6a03bce45f22fec92c84a72429f788d540beae4cbad5f1c452adfd9eec34c9d3`) into the accepted editable (SHA-256 `968861c396a829647ea6a8b9fdfd8be8207acaaae65b5875cc593e77a6e47211`).

From the repository root, materialize a separate editable with Floating IPS:

```sh
flips --apply Data/overworld/shrine_beach/editable.bps current-wall.sfc shrine-beach.sfc
shasum -a 256 shrine-beach.sfc
```

Use the resulting editable in the native Yaze project with page-local Tile16 enabled. Save, Build and Run use the normal project controls. The resident compiler binds the two page-specific art packs under `Data/graphics/sea_zora_domain/buildings`. Subsequent layout changes belong in the saved editable. Keep the cracked-pot center and west opening definitions when moving those stamps.

# Shrine of Wisdom beach

The cracked, overturned pot on the southeast sand is the Minish portal. The upright open pot is solid. The west-bank root opening admits Minish Link to the shorebird nest. The two eggs are scenery. The original mosaic stair leads to entrance $81, room $0CA.

`editable.bps` carries the two native map grids ($91 and $99), their page-local Tile16 definitions, the entrance coordinate and the return from the Shrine. It converts the saved December 3 Snowpeak hallway editable ROM (SHA-256 `bffc2a7dd97ac9f0280aaa1578c82568112b17a56c977130f26208667ef0ae12`) into the editable with both the approved beach and the hallway collision (SHA-256 `cd9071038a372bfa8cd0e8708e177e66dfce4798b74f242a3a4ce216f9edeb3a`).

From the repository root, materialize a separate editable with Floating IPS:

```sh
flips --apply Data/overworld/shrine_beach/editable.bps snowpeak-hall.sfc shrine-beach.sfc
shasum -a 256 shrine-beach.sfc
```

Use the resulting editable in the native Yaze project with page-local Tile16 enabled. Save, Build and Run use the normal project controls. The resident compiler binds the two page-specific art packs under `Data/graphics/sea_zora_domain/buildings`. Subsequent layout changes belong in the saved editable. Keep the cracked-pot center and west opening definitions when moving those stamps.

## Solid masonry and sand-covered descent

Apply `ruins.bps` to the shared editable that contains the two Blade Brothers and the relocated Fishing Village house (SHA-256 `419db3ae3e71077956ce1b0fbdcbcdc6be02d503b5f0ef95821488fc1d96006e`). The result is the editable with those changes and the repaired Shrine beach (SHA-256 `ed30ca0976082dfa392a2615c485db0b1409faa36ec7ef9663ca000d6c630e6e`).

```sh
flips --apply Data/overworld/shrine_beach/ruins.bps blade-brothers.sfc shrine-ruins.sfc
```

On the repaired beach the masonry stops Link at the exposed faces. The original treads remain open and lead under the sand lintel to room $0CA. The regional compiler recognizes the solid mosaic in the saved layout and loads `wisdom-ruins` for that revision. Earlier beach layouts keep their original artwork and stair depth.

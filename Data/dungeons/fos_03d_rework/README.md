# Fortress of Secrets Finale Ascent Rework ($03D / $02D / $01D)

Native `z3ed` guarded object plans, header fixes, and sprite roster cleanup for
Fortress of Secrets (D9) rooms **`$03D`** (Silver Arrows Big Chest Sanctuary,
Eon Abyss GBC `fire`), **`$02D`** (Pit Connector, Eon Abyss GBC `fire`), and
**`$01D`** (Final Hallway before `$00D` Dark Link, Eon Abyss GBC `rites`).

Pinned sequentially onto live ROM:
- **Live baseline SHA-256:** `2daa4b9fd4d8ffb424aa6858d4411f5493c59dfa7a44694e79f6b5a88153e673` (`SHA-1: cce5b80eae7efbf105875fdb8b2a9878de51e8ff`)
- **Rehearsed scratch replay ROM SHA-256:** `97a7f537a088532371c9207aab6ab4f6198c7a0419cf4187854063e63543b204` (`SHA-1: 3b3a2779fb7d8e6b5186f3e1b29c1e6b31644333`)

## What Changes & Why

1. **`$03D` — Silver Arrows Big Chest Sanctuary (`01_room_03d_silver_sanctuary.plan.json` + `tag1=0x00` + 5 valid sprites):**
   - **Real Portal Rod Big Chest Vault:** Encloses the NE `0x0DC` Dais + `0xFB1` Big Chest (`0x3B` Silver Arrows) on dark volcanic basalt (`0x0C5`) behind a `48px` (`8×6` tile) `0x0DE` Spike-Block Moat (`type 0x44`, Cape-proof, Portal-Rod-passable) flanked by `48px` solid `0x05D` shoulders (`type 0x27`) and west `0x088` wall (`x=36..37`). Casting Balcony (`x=44..51, y=26..29`) and Receiver Carpet (`x=44..51, y=14..19`) share the exact same Portal Rod page `(SprXH=1, SprYH=0)` (`80px` vertical cast `< $00F1`), guaranteeing bidirectional return with 0 softlocks.
   - **Architecture & Framing:** Replaces the bare open box with a symmetrical Fire Temple processional loop around a purple basalt Central Fire Shrine (`0x0C5` + `0x11C` brazier aligned with North & South spine braziers), tall pedestal torch colonnades (`0x087`/`0x03D`), seamless crimson carpets, and a `0x001 (14,4) sz=2` host wall before `0x138 (14,4)` (eliminates the two `0x005` black boxes & `spiral_stair_anchor_mismatch` error).
   - **Header & Sprites:** Clears dead `tag1=0x33` (Light Torches with 0 lightable torches) -> `0x00`. Replaces the 4 broken-GFX sprites (`2× 0x1D Darknut`, `2× 0x2C Goriya`, which lacked `0x8E`/`0xAB` in `ss=0x35`) and removes 2 unbacked `0x095` pots (`pot_item_parity_drift` -> 0) with **5 100%-sheet-compatible Act III enemies** on open `0x00` floor: `2× 0x9B Wizzrobe` `(9,20), (12,11)`, `2× 0xCD Thunder Ghost` `(15,22), (6,13)`, `1× 0x4D They/Ghost` `(23,21)`.
2. **`$02D` — Pit Connector (`02_room_02d_pit_connector.plan.json` + `stair1=0x1D`, `stair2=0x3D`):**
   - **Header Stair Fix:** Swaps `stair1 $3D->$1D` and `stair2 $1D->$3D` (holewarp stays `$3D`) so all 4 `$03D <-> $02D <-> $01D` spiral transitions pair at identical X/Y coordinates (`SpiralStairs_FindLandingSpot $07:F391`).
   - **Anti-Bypass & 2-Floor Vertical Safety:** Adds `0x001` host walls on both stairs; removes broken north wall stubs; adds a solid north-central bulkhead (`x=28..35, y=7..13`) so players must traverse the lower S-bridge / basalt Deku Flower Island (`0x77` at `(26,36)`); replaces the NE pit with a guard-railed NE Elevated Terrace so **0 Link-fallable pit cells overlap `$03D`'s NE Silver Arrows Vault**.
3. **`$01D` — Final Hallway Before `$00D` Dark Link (`03_room_01d_final_hallway.plan.json`):**
   - Adds `0x001 (46,4) sz=2` host wall before `0x139 (46,4)`.
   - Removes `#22 0x005 (12,4)` (revealing the full Rites Boss-Door Gargoyle Frame `0xFF4` around Big Key Door `(14,4)`) and stray bypassable `#47 0xF98 (16,12)` key block.
   - Relocates the 2 torch-clipping spike blocks (`#02` & `#46`) cleanly clear of tall torches. Lower ceremonial chamber & Small Key chest `0xF99` untouched.

## Exact Native `z3ed` Replay Commands (Gated on Live-ROM Approval)

Run sequentially against a verified copy (or approved live ROM with `Scripts/Agents/promote_live_rom.py preflight` + backup + `reconcile --rebuild --apply`):

```bash
M="Roms/hack_manifest.json"
# 1. Object plans (sequential SHA-guarded chain)
z3ed dungeon-apply-object-plan --rom "$ROM" --room 0x3D --object-plan Data/dungeons/fos_03d_rework/01_room_03d_silver_sanctuary.plan.json --manifest "$M" --write --format json
z3ed dungeon-apply-object-plan --rom "$ROM" --room 0x2D --object-plan Data/dungeons/fos_03d_rework/02_room_02d_pit_connector.plan.json --manifest "$M" --write --format json
z3ed dungeon-apply-object-plan --rom "$ROM" --room 0x1D --object-plan Data/dungeons/fos_03d_rework/03_room_01d_final_hallway.plan.json --manifest "$M" --write --format json

# 2. Room headers ($02D stair pairing + $03D dead tag clear)
z3ed dungeon-set-room-property --rom "$ROM" --room 0x2D --property stair1 --value 0x1D --manifest "$M" --format json
z3ed dungeon-set-room-property --rom "$ROM" --room 0x2D --property stair2 --value 0x3D --manifest "$M" --format json
z3ed dungeon-set-room-property --rom "$ROM" --room 0x3D --property tag1   --value 0x00 --manifest "$M" --format json

# 3. $03D sprite roster (removes 4 broken-GFX mismatches -> 5 valid ss=0x35 Act III enemies)
for idx in 6 5 4 3 2 1 0; do
  z3ed dungeon-remove-sprite --rom "$ROM" --room 0x3D --index "$idx" --manifest "$M" --write --format json
done
z3ed dungeon-place-sprite --rom "$ROM" --room 0x3D --id 0x9B --x 9  --y 20 --manifest "$M" --write --format json
z3ed dungeon-place-sprite --rom "$ROM" --room 0x3D --id 0x9B --x 12 --y 11 --manifest "$M" --write --format json
z3ed dungeon-place-sprite --rom "$ROM" --room 0x3D --id 0xCD --x 15 --y 22 --manifest "$M" --write --format json
z3ed dungeon-place-sprite --rom "$ROM" --room 0x3D --id 0xCD --x 6  --y 13 --manifest "$M" --write --format json
z3ed dungeon-place-sprite --rom "$ROM" --room 0x3D --id 0x4D --x 23 --y 21 --manifest "$M" --write --format json
```

## Verification Summary (Scratch Replay `97a7f537...`)
- `dungeon-room-diff --all` (336 rooms): ONLY `["0x1D", "0x2D", "0x3D"]`.
- `dungeon-design-audit --rooms 0x1D,0x2D,0x3D`: **0 errors** (was 5), **2 warnings** (was 8; only intentional vanilla `$01D/$00D` & `$03D/$04D` boss/miniboss shutter asymmetries).
- `dungeon-doctor --all`: `307 valid / 19 warning / 10 error` (`39` findings, identical to live).
- `dungeon-object-validate`: `0` mismatches on `$03D`, `$02D`, `$01D`.
- `check_sprite_sheet_compat.py`: **0** mismatches on `$03D`, `$02D`, `$01D` (was 4).
- BFS & 2-Floor Pit Projection: `$03D` NE Vault strictly sealed from walking (`48px` `0x44` Spike Moat + `48px` `0x27` shoulders), Casting Balcony -> Receiver Carpet same page `(1,0)` `80px`, `$02D` north bypass blocked, `0` Link-fallable `$02D` pit cells overlap `$03D` NE Vault, all 5 `$03D` sprites on 2×2 open `0x00` floor.
- **Gates:** Live-ROM write gated on Justin's approval; earned blank-SRAM playtest owed by sole operator `140ebd6d`.

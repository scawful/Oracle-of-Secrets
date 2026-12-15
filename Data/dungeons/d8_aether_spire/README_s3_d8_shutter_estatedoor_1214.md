# D8 Sky Tower — Stage S3 Fixes (`$91` E Shutter + `EstateDoor_RestoreTerrain`)

## Summary
1. **Bug 2B (`Dungeons/estate_door_frames.asm`):** `EstateDoor_Finish` previously called `EstateDoor_ClearSolidLip` during `Underworld_LoadRoom` (`$01:873A`), *before* `Underworld_LoadCustomTileTypes` (`$0E942A`) loaded the room's `$7EFE00` tile-type table. On `Module05_LoadFile` (first room after file load / Continue), `$7EFE00` still held vanilla default types, leaving D8 tile `$1443` uncleared so `EstateDoor_RestoreTerrain` restored solid `$01` wall cells at row 26 / row 58 / row 39 (`$90/$92/$A0/$A6`).
   - **Fix:** Initialize unused 2-byte record header word `!EstateDoor_Records+6,X = $FFFF` in `EstateDoor_FindTerrain`, record `face & 3` in `EstateDoor_Finish`, and invoke `EstateDoor_ClearSolidLip` inside `EstateDoor_RestoreTerrain` (during `Underworld_LoadAttributeTable`, *after* `Underworld_LoadCustomTileTypes`).
   - **Zero new WRAM**, preserves `GrandExit`/`CaveExit`/`SpiralStair` (`$FFFF` sentinel) and explicit-cell negative controls `$0E`/`$28`.
2. **Bug 2A (`room_091_e_shutter_slot3_1214.json`):** `$91` East Double-Sided Shutter (`0x18` at `(58,47)`) sits at door index 4 on live ROM `5fb5617d...`; vanilla `$01:B6DF` sets `$068C |= $0F00`, starting door slots 4–7 open on room entry.
   - **Fix (gated live ROM write — requires Justin's OK):** Native `z3ed` two-step reorder (remove N8 Normal Door at slot 0, re-place N8 Normal Door at slot 4) moves East Shutter to slot 3.
   - **Delta:** 7 bytes in-place (`0x14A1D1..0x14A1DA`), `0` semantic diffs across all 336 rooms (`dungeon-room-diff --all`), identical `dungeon-doctor --all` (`307/19/10`), `0 px` visual diff on `$91`.

## Guarded Live Replay Commands (after Justin approves live `.yazeproj/rom` write)
```bash
LIVE_ROM="/Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/rom"
MANIFEST="Roms/hack_manifest.json"
# 0. Preflight + SHA guard + backup
python3 Scripts/Tools/promote_live_rom.py preflight
shasum -a 256 "$LIVE_ROM"  # must match 5fb5617ddd0ed7d6be3886092b2e8d952271faed7714ebaf835cf9588f46be4b
cp -p "$LIVE_ROM" "/tmp/rom.before_91_slot3.$(date +%s).bak"

# 1. Dry-run verify
z3ed dungeon-remove-door --rom "$LIVE_ROM" --room=0x91 --x=46 --y=36 --expect-type=0x00 --manifest="$MANIFEST" --format json

# 2. Apply native z3ed reorder
z3ed dungeon-remove-door --rom "$LIVE_ROM" --room=0x91 --x=46 --y=36 --expect-type=0x00 --manifest="$MANIFEST" --write --format json
z3ed dungeon-place-door  --rom "$LIVE_ROM" --room=0x91 --dir north --pos 8 --type 0x00 --manifest="$MANIFEST" --write --format json

# 3. Verify readback (slot 3 = East pos 8 0x18) + reconcile
z3ed dungeon-list-doors --rom "$LIVE_ROM" --room=0x91 --format json
python3 Scripts/Tools/promote_live_rom.py reconcile --rebuild --apply
```

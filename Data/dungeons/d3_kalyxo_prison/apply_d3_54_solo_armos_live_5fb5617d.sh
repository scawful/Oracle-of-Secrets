#!/bin/bash
# Guarded native z3ed script: D3 Kalyxo Castle $54 Solo Armos Boss Room -> Bow Big Chest Vault
# Pinned to live ROM SHA-256: 5fb5617ddd0ed7d6be3886092b2e8d952271faed7714ebaf835cf9588f46be4b
# Dry-run by default; pass --write to mutate a private scratch copy (refuses live .yazeproj/rom unless --allow-live).
set -euo pipefail
Z=${Z:-$(oracle-render which 2>/dev/null || echo "$HOME/.local/bin/z3ed")}
DIR="$(cd "$(dirname "$0")" && pwd)"
PLAN="$DIR/plan_54_solo_armos_live_5fb5617d.json"
ROM="${1:?usage: $0 <rom.sfc> <hack_manifest.json> [--write] [--allow-live]}"
MANI="${2:?usage: $0 <rom.sfc> <hack_manifest.json> [--write] [--allow-live]}"
WRITE=0; ALLOW_LIVE=0
for arg in "${@:3}"; do
  [ "$arg" = "--write" ] && WRITE=1
  [ "$arg" = "--allow-live" ] && ALLOW_LIVE=1
done
ROMABS="$(cd "$(dirname "$ROM")" && pwd)/$(basename "$ROM")"
LIVE="$HOME/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/rom"
if [ "$ROMABS" = "$LIVE" ] && [ "$ALLOW_LIVE" != "1" ]; then
  echo "GUARD FAIL: refusing live .yazeproj/rom without explicit --allow-live after Justin approval" >&2; exit 1
fi
EXPECT="5fb5617ddd0ed7d6be3886092b2e8d952271faed7714ebaf835cf9588f46be4b"
GOT=$(shasum -a 256 "$ROMABS" | awk '{print $1}')
[ "$GOT" = "$EXPECT" ] || { echo "GUARD FAIL: ROM SHA $GOT != $EXPECT" >&2; exit 1; }

if [ "$WRITE" != "1" ]; then
  echo "[DRY-RUN] Validating $54 object plan (move 0xFB1 -> (46,9), remove 0x129 @ (14,15))..."
  "$Z" dungeon-apply-object-plan --rom="$ROMABS" --manifest="$MANI" --room=0x54 --object-plan="$PLAN" --format=json
  echo "[DRY-RUN] OK. Pass --write on a private copy to execute all native z3ed steps."
  exit 0
fi

"$Z" dungeon-apply-object-plan --rom="$ROMABS" --manifest="$MANI" --room=0x54 --object-plan="$PLAN" --write --format=json >/dev/null
# Rotate East pos 6 & West pos 6 so West pos 6 (0x18 Shutter) lands in slot 3 (< 4, closed on entry!)
"$Z" dungeon-remove-door --rom="$ROMABS" --room=0x54 --x=58 --y=15 --expect-type=0x00 --manifest="$MANI" --write --format=json >/dev/null
"$Z" dungeon-remove-door --rom="$ROMABS" --room=0x54 --x=34 --y=15 --expect-type=0x00 --manifest="$MANI" --write --format=json >/dev/null
"$Z" dungeon-place-door  --rom="$ROMABS" --room=0x54 --dir=west --pos=6 --type=0x18 --manifest="$MANI" --write --format=json >/dev/null
"$Z" dungeon-place-door  --rom="$ROMABS" --room=0x54 --dir=east --pos=6 --type=0x00 --manifest="$MANI" --write --format=json >/dev/null
# Clear filler sprites and place 3 Armos Knights triangle (8,6),(6,10),(10,10) + Overlord 0x19 (8,8) sub=7
"$Z" dungeon-remove-sprite --rom="$ROMABS" --room=0x54 --x=6  --y=22 --manifest="$MANI" --write --format=json >/dev/null
"$Z" dungeon-remove-sprite --rom="$ROMABS" --room=0x54 --x=5  --y=11 --manifest="$MANI" --write --format=json >/dev/null
"$Z" dungeon-remove-sprite --rom="$ROMABS" --room=0x54 --x=20 --y=18 --manifest="$MANI" --write --format=json >/dev/null
"$Z" dungeon-remove-sprite --rom="$ROMABS" --room=0x54 --x=27 --y=18 --manifest="$MANI" --write --format=json >/dev/null
"$Z" dungeon-remove-sprite --rom="$ROMABS" --room=0x54 --x=10 --y=6  --manifest="$MANI" --write --format=json >/dev/null
"$Z" dungeon-remove-sprite --rom="$ROMABS" --room=0x54 --x=10 --y=25 --manifest="$MANI" --write --format=json >/dev/null
"$Z" dungeon-place-sprite --rom="$ROMABS" --room=0x54 --id=0x53 --x=8  --y=6  --manifest="$MANI" --write --format=json >/dev/null
"$Z" dungeon-place-sprite --rom="$ROMABS" --room=0x54 --id=0x53 --x=6  --y=10 --manifest="$MANI" --write --format=json >/dev/null
"$Z" dungeon-place-sprite --rom="$ROMABS" --room=0x54 --id=0x53 --x=10 --y=10 --manifest="$MANI" --write --format=json >/dev/null
"$Z" dungeon-place-sprite --rom="$ROMABS" --room=0x54 --id=0x19 --x=8  --y=8  --subtype=7 --manifest="$MANI" --write --format=json >/dev/null
"$Z" dungeon-set-room-property --rom="$ROMABS" --room=0x54 --property=spriteset --value=0x09 --manifest="$MANI" --format=json >/dev/null
"$Z" dungeon-set-room-property --rom="$ROMABS" --room=0x54 --property=tag1 --value=1 --manifest="$MANI" --format=json >/dev/null
echo "APPLIED D3 0x54 Solo Armos Boss Room + Bow Vault. New SHA: $(shasum -a 256 "$ROMABS" | awk '{print $1}')"

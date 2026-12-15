#!/bin/bash
# Guarded native z3ed script: D7 Dragon Ship $C7 + $B7 Fun-First Paired Fix (0 softlocks at peg=0 & peg=1)
# Pinned to live ROM SHA-256: 5fb5617ddd0ed7d6be3886092b2e8d952271faed7714ebaf835cf9588f46be4b
# Dry-run by default; pass --write to mutate a private scratch copy (refuses live .yazeproj/rom unless --allow-live).
set -euo pipefail
Z=${Z:-$(oracle-render which 2>/dev/null || echo "$HOME/.local/bin/z3ed")}
DIR="$(cd "$(dirname "$0")" && pwd)"
PLAN="$DIR/plan_b7_pegs_live_5fb5617d.json"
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
  echo "[DRY-RUN] Validating $B7 peg swap plan (y=51 Blue->Orange, y=24 Orange->Blue)..."
  "$Z" dungeon-apply-object-plan --rom="$ROMABS" --manifest="$MANI" --room=0xB7 --object-plan="$PLAN" --format=json
  echo "[DRY-RUN] OK. Pass --write on a private copy to execute all 4 native z3ed steps."
  exit 0
fi

# 1. B7 peg swap (y=51 Orange lowered at peg=0, y=24 Blue lowered on PegSwitch (8,42))
"$Z" dungeon-apply-object-plan --rom="$ROMABS" --manifest="$MANI" --room=0xB7 --object-plan="$PLAN" --write --format=json >/dev/null
# 2. C7 tag1 0x33 -> 0x01 (NW Stalfos opens N Shutter -> B7)
"$Z" dungeon-set-room-property --rom="$ROMABS" --room=0xC7 --property=tag1 --value=1 --manifest="$MANI" --format=json >/dev/null
# 3. B7 tag1 0x16 -> 0x01 (NW StalfosKnight opens W Shutter slot 0 -> B6 Fairy Sanctuary)
"$Z" dungeon-set-room-property --rom="$ROMABS" --room=0xB7 --property=tag1 --value=1 --manifest="$MANI" --format=json >/dev/null
# 4. B7 South pos 6 (14,58) 0x18 Shutter -> 0x00 Normal Door (0 softlock at peg=1; W Shutter shifts to slot 0)
"$Z" dungeon-remove-door --rom="$ROMABS" --room=0xB7 --x=14 --y=58 --expect-type=0x18 --manifest="$MANI" --write --format=json >/dev/null
"$Z" dungeon-place-door  --rom="$ROMABS" --room=0xB7 --dir=south --pos=6 --type=0x00 --manifest="$MANI" --write --format=json >/dev/null
echo "APPLIED D7 C7+B7 Fun-First Paired Fix. New SHA: $(shasum -a 256 "$ROMABS" | awk '{print $1}')"

#!/bin/bash
# D1 $09 F-PIT9 fix (claude-d1-minish-1214b, 2026-12-14): one Minish jar (object 0x11C, the
# same jar D1 already uses in $4A/$2A/$6A/$2B) on the $09 platform, SW corner, Tile8 (27,17),
# footprint x27-30 y17-20. A Minish Link who lands in the walkway pocket (red turnstile drop,
# or the $09 pit respawn) climbs the stairs, hops in and comes out full size, then fights the
# Bari, opens the key chest and makes the Gust launch like anyone else. The stair lane
# (x31-32), the chest lane and row 21 stay clear. No other room is touched.
# Independent of Data/dungeons/landing/d1_minish_jars_cmds.sh ($2A/$6A only).
# Usage: d1_09_minish_jar_cmds.sh <rom> [--write]   (dry run unless --write)
set -euo pipefail
Z="${Z3ED:-$HOME/.local/yaze/dev/current/z3ed}"
M="${OOS_MANIFEST:-$HOME/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/source-native/Roms/hack_manifest.json}"
R="${1:?rom}"
W="${2:-}"
objs() { "$Z" dungeon-list-objects --rom="$R" --room=0x09 --format=json 2>/dev/null; }
# Guards: $09 as on live 615d94b6 (96 objects, no jar yet). Anything else: stop.
n="$(objs | jq '."Dungeon Room Objects".total_objects')"
jars="$(objs | jq '[."Dungeon Room Objects".objects[] | select(.id == 284)] | length')"
if [ "$n" != "96" ] || [ "$jars" != "0" ]; then
  echo "guard: room 0x09 has $n objects, $jars jars (expected 96, 0); not applying" >&2
  exit 1
fi
"$Z" dungeon-place-object --rom="$R" --room=0x09 --id=0x11C --size=0 --x=27 --y=17 --layer=0 --manifest="$M" ${W:+"$W"}
if [ "$W" = "--write" ]; then
  got="$(objs | jq -c '[."Dungeon Room Objects".objects[] | select(.id == 284) | [.x, .y, .size, .layer]]')"
  [ "$got" = "[[27,17,0,0]]" ] || { echo "readback: room 0x09 jars $got" >&2; exit 1; }
  echo "room 0x09 jar at (27,17): ok"
fi

#!/bin/bash
# Data/dungeons/landing/d1_minish_jars_cmds.sh: D1 Minish jar moves in $6A and $2A (claude-d1-minish-1214).
# Apply AFTER the D1 combined landing batch ($4A/$3A door types, $6A pot item), because the $6A/$2A
# object indexes below are read on a ROM that has it. That batch is not in the repo yet:
# /Users/scawful/src/hobby/oracle-of-secrets-scratch/d1-combined-1214/landing/cmds.sh (live 615d94b6 lacks it).
# Every removal is guarded by index + id + x/y/size/layer; set -e stops before a place if one fails.
# Usage: d1_minish_jars_cmds.sh <rom> [--write]   (dry run unless --write)
set -euo pipefail
Z="${Z3ED:-$HOME/.local/yaze/dev/current/z3ed}"
M="${OOS_MANIFEST:-$HOME/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/source-native/Roms/hack_manifest.json}"
R="${1:?rom}"
W="${2:-}"
# $6A: centre jar (14,47) sat between the arrival, the N6 door and the E door -> west wall alcove.
"$Z" dungeon-remove-object --rom="$R" --room=0x6A --index=64 --expect-id=0x11C --expect-x=14 --expect-y=47 --expect-size=0 --expect-layer=0 --manifest="$M" ${W:+"$W"}
"$Z" dungeon-place-object --rom="$R" --room=0x6A --id=0x11C --size=0 --x=6 --y=48 --layer=0 --manifest="$M" ${W:+"$W"}
# $2A: east jar (42,23) and west jar (17,23) straddled the 3-tile top lane -> NE/NW lane corners.
"$Z" dungeon-remove-object --rom="$R" --room=0x2A --index=66 --expect-id=0x11C --expect-x=42 --expect-y=23 --expect-size=0 --expect-layer=0 --manifest="$M" ${W:+"$W"}
"$Z" dungeon-place-object --rom="$R" --room=0x2A --id=0x11C --size=0 --x=54 --y=20 --layer=0 --manifest="$M" ${W:+"$W"}
"$Z" dungeon-remove-object --rom="$R" --room=0x2A --index=64 --expect-id=0x11C --expect-x=17 --expect-y=23 --expect-size=0 --expect-layer=0 --manifest="$M" ${W:+"$W"}
"$Z" dungeon-place-object --rom="$R" --room=0x2A --id=0x11C --size=0 --x=6 --y=20 --layer=0 --manifest="$M" ${W:+"$W"}
# $2A: the two jars also hid 4-tile gaps in the structure's top rail (tiles 18-21 and 42-45, y=26).
# Fill them with the same rail object the rest of the row uses (0x022), so nothing opens up once the jars leave.
"$Z" dungeon-place-object --rom="$R" --room=0x2A --id=0x22 --size=1 --x=17 --y=26 --layer=0 --manifest="$M" ${W:+"$W"}
"$Z" dungeon-place-object --rom="$R" --room=0x2A --id=0x22 --size=1 --x=42 --y=26 --layer=0 --manifest="$M" ${W:+"$W"}

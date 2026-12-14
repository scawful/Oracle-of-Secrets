#!/bin/zsh
# Guarded D8 floor restore chain (Justin 2026-12-14T20:53Z "put it back"). usage: chain_floor_restore.sh BASE.sfc OUT.sfc. BASE = live c1ae5a8d (or any ROM with identical $90 $92 $94 $95 $A7). Re-adds Floor 4 (0xC7/0xE1) + trim, order-preserving (tail removed and re-appended); keeps $90 loop doors/nave alt and $A7 bridge/rim.
Z=~/.local/yaze/dev/current/z3ed
M=~/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/source-native/Roms/hack_manifest.json
T=${T:-~/src/hobby/oracle-of-secrets-scratch/d8-floor-restore-1214}
D=$(cd "$(dirname "$0")" && pwd)
sha(){ shasum -a 256 "$1" | cut -d' ' -f1 }
cp "$1" "$2"; OUT=$2; CH=$T/chain_run.txt; echo "0 base $(sha $OUT)" > $CH
plan(){ local room=$1 pf=$2 lab=$3 cur=$(sha $OUT) out=$T/plans/$3.plan.json
  sed -E "s/\"rom_sha256\": *\"[0-9a-f]{64}\"/\"rom_sha256\":\"$cur\"/" $pf > $out
  # DRY-RUN form
  $Z dungeon-apply-object-plan --rom=$OUT --room=$room --object-plan=$out --manifest=$M --experimental-page-tile16 --format=json > $T/logs/$lab.dry.json 2>&1 || { echo "DRY FAIL $lab"; return 1; }
  [[ $(sha $OUT) == $cur ]] || { echo "dry changed rom"; return 1; }
  # WRITE form
  $Z dungeon-apply-object-plan --rom=$OUT --room=$room --object-plan=$out --manifest=$M --experimental-page-tile16 --write --format=json > $T/logs/$lab.write.json 2>&1 || { echo "WRITE FAIL $lab"; return 1; }
  echo "$lab room=$room pre=$cur post=$(sha $OUT)" | tee -a $CH; }
plan 144 $D/room_090.floor_restore_1214.plan.json r01_090_restore
plan 146 $D/room_092.floor_restore_1214.plan.json r02_092_restore
plan 148 $D/room_094.floor_restore_1214.plan.json r03_094_restore
plan 149 $D/room_095.floor_restore_1214.plan.json r04_095_restore
plan 167 $D/room_0A7.floor_restore_1214.plan.json r05_0A7_restore

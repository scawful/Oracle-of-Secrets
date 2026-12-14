#!/bin/zsh
# Guarded D8 loop chain. usage: chain.sh BASE.sfc OUT.sfc  (BASE must be the sha the chain was verified on, 3b12f893..., or any ROM with identical D8 rooms; rom_sha256 text is rebound per step)
Z=~/.local/yaze/dev/current/z3ed
M=~/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/source-native/Roms/hack_manifest.json
T=${T:-~/src/hobby/oracle-of-secrets-scratch/d8-loop-1214}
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
door(){ local room=$1 dir=$2 pos=$3 cur=$(sha $OUT)
  $Z dungeon-place-door --rom=$OUT --room=$room --dir=$dir --pos=$pos --type=0x00 --manifest=$M --experimental-page-tile16 --format=json > $T/logs/door_$pos.dry.json 2>&1 || { echo DOORDRY FAIL; return 1; }
  [[ $(sha $OUT) == $cur ]] || { echo "door dry changed"; return 1; }
  $Z dungeon-place-door --rom=$OUT --room=$room --dir=$dir --pos=$pos --type=0x00 --manifest=$M --experimental-page-tile16 --write --format=json > $T/logs/door_$pos.write.json 2>&1 || { echo DOOR FAIL; return 1; }
  echo "door $room $dir pos$pos pre=$cur post=$(sha $OUT)" | tee -a $CH; }
plan 144 $D/room_090.floor_1214.plan.json s01_090_floor
plan 146 $D/room_092.floor_1214.plan.json s02_092_floor
plan 148 $D/room_094.floor_1214.plan.json s03_094_floor
plan 149 $D/room_095.floor_1214.plan.json s04_095_floor
plan 167 $D/room_0A7.floor_1214.plan.json s05_0A7_floor
plan 144 $D/room_090.orphan_trim_1214.plan.json s06_090_trim
plan 146 $D/room_092.orphan_trim_1214.plan.json s07_092_trim
plan 148 $D/room_094.orphan_trim_1214.plan.json s08_094_trim
plan 149 $D/room_095.orphan_trim_1214.plan.json s09_095_trim
plan 167 $D/room_0A7.fairy_bridge_1214.plan.json s10_0A7_bridge_rim
plan 144 $D/room_090.nave_threshold_1214.alt_se_niche_removed.plan.json s11_090_nave_alt
door 0x90 west 8
door 0x90 west 6

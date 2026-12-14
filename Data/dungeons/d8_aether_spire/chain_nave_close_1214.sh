#!/bin/zsh
# D8 nave CLOSE chain (option b). usage: chain_nave_close_1214.sh BASE.sfc OUT.sfc  (BASE = live c1ae5a8d or any ROM with the two $90 W doors + niches removed)
# Each step: dry-run (rom unchanged, asserted) -> --write -> sha logged. Native z3ed only.
Z=${Z3ED:-~/.local/yaze/dev/current/z3ed}
M=~/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/source-native/Roms/hack_manifest.json
T=${T:-~/src/hobby/oracle-of-secrets-scratch/d8-nave-job-1214}
D=$(cd $(dirname $0) && pwd)
sha(){ shasum -a 256 "$1" | cut -d' ' -f1 }
cp "$1" "$2"; OUT=$2; CH=$T/chain_run.txt; mkdir -p $T/logs $T/plans; echo "0 base $(sha $OUT)" > $CH
rdoor(){ local x=$1 y=$2 cur=$(sha $OUT)
  $Z dungeon-remove-door --rom=$OUT --room=0x90 --x=$x --y=$y --expect-type=0x00 --manifest=$M --experimental-page-tile16 --format=json > $T/logs/rm_${x}_${y}.dry.json 2>&1 || { echo "DOORDRY FAIL $x,$y"; return 1; }
  [[ $(sha $OUT) == $cur ]] || { echo "dry changed rom"; return 1; }
  $Z dungeon-remove-door --rom=$OUT --room=0x90 --x=$x --y=$y --expect-type=0x00 --manifest=$M --experimental-page-tile16 --write --format=json > $T/logs/rm_${x}_${y}.write.json 2>&1 || { echo "DOOR WRITE FAIL"; return 1; }
  echo "remove-door 0x90 ($x,$y) pre=$cur post=$(sha $OUT)" | tee -a $CH; }
plan(){ local room=$1 pf=$2 lab=$3 cur=$(sha $OUT) out=$T/plans/$3.plan.json
  sed -E "s/\"rom_sha256\": *\"[0-9a-f]{64}\"/\"rom_sha256\":\"$cur\"/" $pf > $out
  $Z dungeon-apply-object-plan --rom=$OUT --room=$room --object-plan=$out --manifest=$M --experimental-page-tile16 --format=json > $T/logs/$lab.dry.json 2>&1 || { echo "DRY FAIL $lab"; return 1; }
  [[ $(sha $OUT) == $cur ]] || { echo "dry changed rom"; return 1; }
  $Z dungeon-apply-object-plan --rom=$OUT --room=$room --object-plan=$out --manifest=$M --experimental-page-tile16 --write --format=json > $T/logs/$lab.write.json 2>&1 || { echo "WRITE FAIL $lab"; return 1; }
  echo "$lab room=$room pre=$cur post=$(sha $OUT)" | tee -a $CH; }
rdoor 34 15 || exit 1
rdoor 34 47 || exit 1
plan 144 $D/room_090.nave_close_1214.plan.json c3_090_niches_back || exit 1

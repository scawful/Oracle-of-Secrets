#!/bin/zsh
# usage: gen_plan.sh ROOMID(dec) CURJSON CUR_START CUR_END PREJSON PRE_START PRE_END OUT [EXTRA_CUR_START EXTRA_CUR_END]
# Emits a z3ed object plan (remove cur tail, append pre tail) from describe-room readbacks. Writes no ROM.
room=$1; cur=$2; cs=$3; ce=$4; pre=$5; ps=$6; pe=$7; out=$8; xs=$9; xe=${10}
obj(){ jq -r --argjson a $2 --argjson b $3 '.objects[]|select(.stream_index>=$a and .stream_index<=$b)|"\(.stream_index) \(.object_id) \(.x) \(.y) \(.size)"' $1; }
{
echo "{\"version\":1,\"room\":$room,\"rom_sha256\":\"0000000000000000000000000000000000000000000000000000000000000000\",\"edits\":["
first=1
obj $cur $cs $ce | while read i id x y s; do
  [[ $first == 1 ]] && first=0 || echo ","
  printf '{"op":"remove","index":%d,"before":{"id":%d,"x":%d,"y":%d,"size":%d,"list":0}}' $i $((16#${id#0x})) $x $y $s; done
obj $pre $ps $pe | while read i id x y s; do
  echo ","
  printf '{"op":"append","object":{"id":%d,"x":%d,"y":%d,"size":%d,"list":0}}' $((16#${id#0x})) $x $y $s; done
if [[ -n $xs ]]; then obj $cur $xs $xe | while read i id x y s; do
  echo ","
  printf '{"op":"append","object":{"id":%d,"x":%d,"y":%d,"size":%d,"list":0}}' $((16#${id#0x})) $x $y $s; done; fi
echo; echo "]}"
} > $out

#!/usr/bin/env bash
# Port the approved day/night lists to a new private copy of the editable ROM.
set -euo pipefail
if [[ $# != 2 || ! -f $1 || -e $2 || -L $2 ]]; then
  echo "Usage: $0 INPUT.sfc NEW_OUTPUT.sfc" >&2
  exit 2
fi
cli=${Z3ED:-z3ed}
out=$2
tmp=$(mktemp -d "$(dirname "$out")/.syrup.XXXXXX")
trap 'rm -rf -- "$tmp"' EXIT
rom=$tmp/editable.sfc
cp "$1" "$rom"
list() {
  "$cli" overworld-list-sprites --rom="$rom" --format=json |
    jq '[."Overworld Sprites".sprites[] | [.map_id, .phase, .tile, .sprite_id]]'
}
list > "$tmp/before"
for phase in 1 2; do
  jq --argjson p "$phase" '
    def entries($area): [.[] | select(.[0] == $area and .[1] == $p) | .[2:]];
    def at($tile; $id): map(select(. == [$tile, $id])) | length;
    entries("0x0D") as $old | entries("0x22") as $hut |
    if ($old | at("(18,11)"; "0x36")) == 0 and
       ($hut | at("(12,10)"; "0x36")) == 1 and
       ($hut | at("(12,7)"; "0xB1")) == 0 then []
    elif ($old | at("(18,11)"; "0x36")) == 1 and
         ($hut | at("(12,7)"; "0xB1")) == 1 and
         ($hut | any(.[]; .[0] == "(12,10)" or .[1] == "0x36") | not)
    then [($old | index([["(18,11)", "0x36"]])), ($hut | index([["(12,7)", "0xB1"]]))]
    else error("Unexpected Syrup hut roster in phase " + ($p | tostring)) end
  ' "$tmp/before" > "$tmp/indices"
  if [[ $(jq length "$tmp/indices") == 0 ]]; then continue; fi
  opts=(--rom="$rom" --phase="$phase" --write --format=json)
  "$cli" overworld-remove-sprite --screen=0x0D --index="$(jq '.[0]' "$tmp/indices")" --expect-id=0x36 "${opts[@]}" >/dev/null
  "$cli" overworld-remove-sprite --screen=0x22 --index="$(jq '.[1]' "$tmp/indices")" --expect-id=0xB1 "${opts[@]}" >/dev/null
  "$cli" overworld-add-sprite --screen=0x22 --id=0x36 --x=12 --y=10 "${opts[@]}" >/dev/null
done
list > "$tmp/after"
# Compare every other sprite in its original order across the entire map.
jq -en --slurpfile before "$tmp/before" --slurpfile after "$tmp/after" '
  def original: .[0] == "0x0D" and .[2:] == ["(18,11)", "0x36"];
  def puff: .[0] == "0x22" and .[2:] == ["(12,7)", "0xB1"];
  def syrup: .[0] == "0x22" and .[2:] == ["(12,10)", "0x36"];
  def active: .[1] == 1 or .[1] == 2;
  def others: map(select((active and (original or puff or syrup)) | not));
  ($before[0] | others) == ($after[0] | others) and
  ($after[0] | any(.[]; active and (original or puff)) | not) and
  ([$after[0][] | select(active and syrup) | .[1]] | sort) == [1,2]
' >/dev/null
ln "$rom" "$out"
shasum -a 256 "$1" "$out"

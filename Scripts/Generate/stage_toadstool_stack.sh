#!/usr/bin/env bash
# Toadstool corridor overworld stack (agy/ow-toadstool-corridor-20261127).
# Applies the committed stagers in their required order to a COPY of the
# editable base ROM. Never point --out at the live project ROM or Roms/; each
# stager also refuses those paths.
#
#   Scripts/Generate/stage_toadstool_stack.sh <base.sfc> <out.sfc>
#
# Order (later stagers assert the cells earlier ones wrote):
#   1. stage_toadstool_corridor.py  OW $2A original tree doorway, NE lane + telegraph, $22 lane
#   2. stage_toadstool_east.py      OW $22 Toadstool East glade + burrow, Smithy lodge on $03, $29 check
#   3. stage_grotto_mushroom.py     OW $10 Minish Cap mushroom house (entrance 0x26 / D1 exit)
#   4. stage_grotto_mushroom_dress.py  OW $10 mushroom dressing
# Then build privately (build_rom.sh --private-rom ... --experimental-page-tile16).
# The Root Nexus Ent $87 / Exit $49 data is staged on agy/maku-mouth-impa-20261127.
set -euo pipefail
base=${1:?base rom}
out=${2:?out rom}
here="$(cd "$(dirname "$0")" && pwd)"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
python3 "$here/stage_toadstool_corridor.py" --base "$base" --out "$tmp/s1.sfc" --sections telegraph2a,ne2a
python3 "$here/stage_toadstool_east.py" --base "$tmp/s1.sfc" --out "$tmp/s2.sfc"
python3 "$here/stage_grotto_mushroom.py" --base "$tmp/s2.sfc" --out "$tmp/s3.sfc"
python3 "$here/stage_grotto_mushroom_dress.py" --base "$tmp/s3.sfc" --out "$out"
shasum -a 256 "$out"

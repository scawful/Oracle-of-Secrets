# render_review_sheet.py

Read-only review sheet for a dungeon room proposal. It renders the room with the
graphics of the entrance the player actually uses, so wall and floor art match the
game, and puts before/after, contact crops, plane views and a self-check on one PNG.

## Scale gate and setup

- Output is **>=2x**: `--scale` (default 2, minimum 2) zooms 512px room panels by integer nearest-neighbor, contact crops are 12x (64px of room -> 768px), labels are 24px. A panel or sheet under **768px wide** aborts with a non-zero exit and no `sheet.png`; `manifest.json` carries `scale_gate` (status, panel widths, panel count vs the 4-panel limit). Repo rule: AGENTS.md rule 4.
- `--native` takes the path of an existing native 256x224 frame PNG. Omit the flag when there is no capture (`--native true` is an error).
- The script imports `oracle_render` from `Scripts/Tools`. Copy both `Scripts/Rooms` and `Scripts/Tools` when staging a copy (`git archive <rev> Scripts/Rooms Scripts/Tools | tar -x`).
- A native ROM needs `--project-context` of a `project.yaze` whose `[rom] expected_hash` is that ROM's SHA-1. For a scratch or variant ROM build one with `python3 Scripts/Rooms/proposal_context.py --rom variant.sfc --out ctx_variant.yazeproj` (prints the `project.yaze` path; symlinks the live bundle read-only; rebuild after every ROM write). Pass `--before-project-context` for `--before-rom`.
- Run z3ed from `~/.local/bin/z3ed` (daily channel), never a bare `z3ed`: an old `~/src/hobby/yaze/build/bin/z3ed` can come first on PATH and rejects OOSG v2 world key `4`.

The sheet uses the channel selected by `oracle-render which`. A bundle ROM uses its adjacent project. Supply the matching `--project-context` for a scratch copy. A compiled Build/Test ROM uses the build’s project and `--compiled-build-receipt <output.build.json>`. The manifest records the actual z3ed and inputs.

## Outputs (in `--out`)

- `sheet.png`: title + graphics provenance, BEFORE and AFTER at 2x with callouts
  (lower floor, upper floor, mouth, arrival; `change` marks any other edited object), a 12x (768px) crop per `--contact`, derived
  BG1/BG2 plane views when `.tiles.json` is given, a native panel when `--native`
  is given, the auto metric, and the reviewer's self-check sentence.
- `manifest.json`: sha256 of every input (ROM, z3ed, PNGs, tiles), render mode,
  graphics entrance (room, blockset, camera), rendered main blockset and sheets,
  binding status, callouts, native offsets and match scores, auto metric, self-check.

## Graphics modes

| `--graphics-entrance` | Entrance leads into `--room`? | z3ed flag | manifest mode |
|---|---|---|---|
| not given | - | none (header default) | `header_default` |
| given | yes | `--entrance` | `direct_entrance` |
| given | no | `--graphics-entrance` | `inherited_entrance` |

Header default is only wrong where z3ed's entrance inference misses (on oos168x:
room 0x011 via 0x81 and room 0x056 via 0x79). Always pass the entrance the route uses.

## Binding pre-rendered previews

Private RAM-edit previews (for example `render-memory` output) arrive as PNG plus
`.tiles.json`. Pass them with `--before-png/--after-png` and `--bind before` plus
`--rom <preview base>`: the script re-renders that image's room from the ROM with
the chosen entrance and records `BOUND` only on a 0-pixel difference. A
pre-rendered sheet without a successful bind says `UNBOUND`.

## Limits

- BG1/BG2 views are derived from tile words and per-layer collision in
  `.tiles.json`, not per-layer pixel renders. z3ed has no per-layer output.
- The auto metric is a luminance step between the `lower` and `upper` callouts
  (threshold 20, fixed before any control). It is a hint; the self-check sentence,
  written after a person or agent looks at the sheet, is the verdict.
- A CPU render is not proof of native planes or runtime selectors. Native match
  needs `--native` with a captured frame (HUD rows skipped, offset searched +/-24 px).

## Controls (2026-11-08)

1. Wrong graphics: room 0x011, `--graphics-entrance 0x81 --before-header --native
   <frame>`. Entrance render matches native 99.6%; header default 71.4%.
2. Readability: Glacia CD preview 03 bound to entrance 0x34 (0 px); auto metric
   `LUMA_STEP_ABSENT`, self-check "No" (flat basin).

## Example

```bash
python3 Scripts/Rooms/render_review_sheet.py --room 0xCD --rom <base.sfc> --project-context <matched.yaze> \
  --graphics-entrance 0x34 --before-png CD-control.png --before-tiles CD-control.tiles.json \
  --after-png CD-preview03.png --after-tiles CD-preview03.tiles.json --bind before \
  --callout lower:13,47 --callout upper:10,24:basin --callout mouth:12,37:stair \
  --callout arrival:9,4:spiral --contact stair:12,37 --out review-cd03
```

Callout and contact coordinates are 8x8 tile units (0-63) in the 512x512 room image.
Run the sheet once, look at it, then rerun with `--self-check "<one sentence>"`.

Tests: `python3 -m unittest Tests.test_render_review_sheet Tests.test_proposal_context`.

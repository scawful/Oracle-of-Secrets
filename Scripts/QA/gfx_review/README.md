# Dungeon graphics object review

Builds a review page of every dungeon graphics set: each object and door is cut from its real
z3ed room render, with magenta on 8×8 cells whose shape matches vanilla ALTTP art (recolors count)
and the Minish Cap donor crops beside it. The reviewer marks objects Wrong/OK, adds notes, and
pins spots on rooms. Verdicts land in one `flags.json` that agents read directly.

Needs Python 3.11+ with Pillow, a z3ed build, and a vanilla US ALTTP image
(SHA-1 `6d4f10a8b10e10dbe624cb23cf03b88bb8252973`). The tool never writes a ROM: it hashes
`--rom` and the project file before and after a build and fails if either changed.

## Commands

Build the site (all rooms $000–$14F, about 2 minutes at 8 jobs):

```sh
python3 Scripts/QA/gfx_review/gfx_review.py build --out ~/.context/projects/oracle-of-secrets/scratchpad/gfx_review \
  --work-dir ~/src/hobby/oracle-of-secrets-scratch/gfx-review-work --jobs 8
```

Serve it and open the page:

```sh
python3 Scripts/QA/gfx_review/gfx_review.py serve --out ~/.context/projects/oracle-of-secrets/scratchpad/gfx_review
# open http://127.0.0.1:55275/  (the command prints the URL; it picks a free port if 55275 is busy)
```

Defaults: `--project ~/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/project.yaze`,
`--rom` = that project's `rom_filename` (read only), `--vanilla-rom
~/src/hobby/roms/Legend of Zelda, The - A Link to the Past (USA).sfc`, z3ed from `--z3ed`, `$Z3ED`,
`~/src/hobby/yaze/build/bin/z3ed`, or `PATH`. Agents: copy ROMs to scratch and pass `--rom` /
`--vanilla-rom` explicitly.

Useful options:

| Option | Effect |
|---|---|
| `--rooms 029 030 0x39 000-01F` | Hex room ids or ranges instead of all rooms (`--rooms-file` reads a list). |
| `--code-folder DIR` | Render another source tree's kits (e.g. a worktree). Builds `<out>/work/project/<name>.yazeproj` whose `compiler-source` links to `DIR` and whose other entries link to the real project. `z3ed dungeon-render --kit-source-root` does not change the render; the project's code folder does. |
| `--label TEXT` | Source label in the page header (default: project name + ROM SHA-256 prefix). |
| `--seed-flags FILE...` | Merge flag JSON into `<out>/flags.json` (newer `ts` wins). |
| `--work-dir DIR` | Raw z3ed output, about 120 MB for all rooms (default `<out>/work`). Point it at scratch when `--out` is in AFS. |
| `--skip-render` | Reuse `<work-dir>/rooms` and only re-run the analysis. |
| `--cache-dir DIR` | Vanilla shape library cache (default `~/.cache/oos-gfx-review`). |

`merge-flags --out DIR FILE...` merges exported flag files (page Export, a `{"flags": [...]}`
object, or a claude.ai `db_list` dump) into `<out>/flags.json`.

## Output (`--out`, keep it out of git)

```
<out>/site/        index.html, data.json, donors.json, atlas/*.png, donors/*.png
<out>/flags.json   the verdicts: a JSON array of flag docs
<out>/build.json   receipt: inputs and hashes, room counts, rooms with a nonzero z3ed exit
<out>/work/rooms/  raw z3ed output per room (describe, render, trace, sheets); --work-dir moves it
```

## Flags

`<out>/flags.json` is a JSON array sorted by `id`. Each doc:
`id, kit, kind (obj|door|pin), label, verdict (wrong|ok), note, set, ts`, plus `room, x, y`
for pins (room pixels at 1×). `id` is `<kit>:<kind>:<key>`. Read it directly; write through the
server or `merge-flags` (writes are atomic).

The page picks its store in this order:
1. `window.claude.use('db')`, collection `flags` (the claude.ai artifact copy keeps working).
2. The local server's `/api/flags` (`GET`/`PUT` the whole array, `PUT`/`DELETE /api/flags/<id>`).
3. `localStorage` key `oosgfx-flags` (a file opened without the server).

Export downloads every flag as JSON; Import merges a JSON file (newer `ts` wins). The server
binds 127.0.0.1 only and rejects API calls whose `Host` is not loopback.

## Method and caveats

See the module docstrings (`analyze.py`, `vsig.py`, `donor_manifest.py`). Static z3ed renders show
default room state without runtime hooks. Trace tile ids ignore wall-kit `class_word_overrides`, so
only trace positions are used. Floors and shared props often match vanilla by design: an auto
flag is a pointer, not a verdict.

**A card can differ from the game.** The 2026-12-06 triage found z3ed cards that the game never
draws: the Glacia estate palette, Glacia cave sheet overrides, Zora diagonals, Tail Palace doors
and D1 0xFF4 (AFS `handoffs/dungeon_gfx_style_audit_2026-12-06/flag_triage/TRIAGE.md`). A card can
also show an instance hidden under another layer, or a neighbour. Before fixing art for a flag,
capture the room in the game and compare:

```sh
python3 Scripts/QA/gfx_review/native_frame.py --rom <compiled.sfc> --room 0x09E --quadrant 0 0 \
  --out /tmp/n_09E.png --site <out>/site --kit glacia_cave_b2_red
```

It boots the compiled ROM in headless LakeSnes (read only), warps into the room quadrant, hides
the HUD and writes the frame plus `<out>-pair.png` (page quadrant | game frame). Run
`python3 Scripts/Agents/rom_guard.py check --rom <compiled.sfc>` first, as for any agent run.

## Tests

```sh
python3 -m unittest discover -s Scripts/QA/gfx_review/tests -v
```

# Dungeon data sources

`custom_collision.json` is the canonical, tracked source for Oracle's
editor-authored dungeon custom collision. The unpatched base ROM remains the
edit target; `oos168x.sfc` is disposable build output and must never be edited.

The build validates both the JSON format and every explicit collision record
in the selected base ROM before generating tables or invoking Asar. An encoded
`$00` is a floor override, distinct from an absent record. A mismatch fails
closed with the affected room. The build does not import or regenerate this
JSON. Collision editing/export tools must preserve explicit floor records;
older nonzero-only tools do not satisfy this contract.

## Current provenance

The December 10 Wind Tribe Tower restore adds vent collision in rooms
`$12E`, `$13B`, and `$13F`. A full native export from the matched editable
ROM retains the 44 previous collision maps.

- source: 47 rooms, 5,942 explicit tiles
- source SHA-256: `7c57a72b7d8c45f655348bf7f29008296e42d692d07a008beb8a958f14c0951f`
- matching private editable ROM SHA-256: `11404275060a560c3affcc36b6cc446491cfe2fa46c069151c801d820c7ab991`

## Earlier revisions

The December 5 D4 Zora Temple Layout A adds the room `$45` shelf: seven
explicit floor cells at x51–57, y49 (tiles 3187–3193). The other 42 rooms keep
their previous collision maps. The matching editable is a private copy. The
live project ROM has not been written yet.

- source: 43 rooms, 5,600 explicit tiles
- source SHA-256: `91ff001d7107cbdb0612b79f86b88d21c07a318343c2f9aa7311b9983d3c7bd9`
- matching private editable ROM SHA-256: `3b64d13dd5c084a7bac62ac69e0b4dc9026727d27e58ad4cb5d04333868f4f20`

The December 3 Snowpeak repair adds 259 floor and slope cells in the Old Man’s
hallway (`$E5`).

- source: 42 rooms, 5,593 explicit tiles
- source SHA-256: `ee1c5df5cb56070c286a84fcef6c66538e468233d089405972e5b2855cc195a6`
- matching editable ROM SHA-256: `bffc2a7dd97ac9f0280aaa1578c82568112b17a56c977130f26208667ef0ae12`

The 2026-11-24 Batch 1 consolidation adds D7 Dragon Ship Room `$C4` stepped-hold
timber-rail custom collision (16 cells: `$B0`/`$B6` along `[3484..3499]`) over
the paired 2026-11-24 live project ROM base (`c3a3de2f` / `8a61f996`, `22 rooms, 3,526 tiles`
baseline from Red Rock v7 + `db3373dc` updates).

- source: 23 rooms, 3,542 explicit tiles (3,381 nonzero and 161 floor tiles)
- source SHA-256:
  `9cbd5f19c241c7b46f87692b453a9fb0d56bafbaaf3f8a1608825012fddaa41d`
- matching batch1 authoring-base ROM SHA-256:
  `0a068ce69c501c8b9c34cc478eb57a3b7f5d850dbf2972c534c388fb042f3b78`

The 2026-11-22 Pass 4 Shrine of Power (`$73-$76, $83-$86`) + Mt. Crenel v1
staging clears two stray DeepWater (`$08`) custom collision tiles (`461`, `784`)
on Room `$84` (`$25:8090+$84*3`: `$A5857F -> $000000`) while keeping Room `$83`
(`$A58502`) and Room `$74` (`$A584A0`) intact. The paired project ROM carries
this state.

- source: 22 rooms, 3,510 explicit tiles (3,349 nonzero and 161 floor tiles)
- source SHA-256:
  `17e1f1e9143214462d119108b94a96c77f10574345396026ee5ca9859e5ec797`
- matching project ROM SHA-256:
  `e2f844658057822d8fab4ba293934b7611951a6fbbefd1e7726cf995b5d3e661`

The 2026-11-18 Zora Temple (`QUEUE253 v2`) Room `$27` Option 2 compact basin
updates custom collision (`0xF5` flood markers on `rows 29..31 cols 5..54`,
`192` tiles + `4` `0x1D` ladder rails = `196` tiles in `$27`) together with
`QUEUE289` pause maps and `QUEUE199R` Windmill `$C9` in the project ROM below.
The shared base has not been synchronized to it.

- source: 23 rooms, 3,512 explicit tiles (3,351 nonzero and 161 floor tiles)
- source SHA-256:
  `625ab8996747b8c01379b2d22b3117cfc544c3ef848a9283b4ae92fb69bb4ee0`
- matching project ROM SHA-256:
  `f1002d439b6d5b3a6b11d1d09c45a7c5fb62c5529128a7ba0606f222c7c15f7c`

The 2026-11-09 Goron Mines cart loop adds custom collision for rooms `$79`
and `$99` (scawful: "Write Goron loop", "Push Goron files"). The project ROM
below carries the matching room data; the shared base has not been
synchronized to it.

- source: 22 rooms, 3,453 explicit tiles (3,292 nonzero and 161 floor tiles)
- source SHA-256:
  `949a3c43fc38689d67324faa29da76ff32dc6f47c3068cd895bda09cc909e521`
- matching project ROM SHA-256:
  `2d977eeca2f11acb30a408465b465c3990d72c6a49fff2f12fc111b5b5cde788`

The 2026-11-05 private Goron B2 composition changes only rooms `$D7`, `$D8`
and `$D9`. A normal bound-project Save and fresh reopen preserved every other
room's collision, including explicit floor overrides. The paired private edit
base below contains the selected objects, doors, actors and graphics bindings;
the shared base has not been synchronized to this candidate.

- source: 20 rooms, 3,338 explicit tiles (3,192 nonzero and 146 floor tiles)
- source SHA-256:
  `f7c0c35a797186a884d1188ea08d655d42bd59406bfa2406491b01bc584afd8a`
- matching private edit-base SHA-256:
  `837bd18c988b43476df0b79c856f345d6a7e7080d3ad6d0f12868b0f560b785b`

The 2026-10-18 Goron Mines safe-rails fix is retained as history (scawful: "Safe rails first: fix the 313 derail
tiles in the 7 rooms, no layout change.") gives every lane tile of a plain straight rail
piece in rooms `$77`, `$89`, `$97`, `$98`, `$B9`, `$D7` and `$D8` an explicit straight:
`$B0` on horizontal pieces and `$B1` on vertical ones (313 cells). There the drawn rail's
default `$BB`/`$BC` T-junction collision could turn a cart off the rail. Existing cells,
objects and sprites are unchanged (AFS recipe
`handoffs/goron_mines_redesign_2026-10-18/safe_rails/recipe/apply_safe_rails.py`).

- source: 20 rooms, 3,191 explicit tiles (3,095 nonzero and 96 floor tiles)
- source SHA-256:
  `13342cd4fc8f719e6c502ada53225dd55df8dcd73f299db02fd42b1288c85514`
- matching edit base SHA-256 (base `aea93a28` plus the safe-rails recipe):
  `c602022261d4d93e7d18f9abbd1f80f3ab2705b55a35dd57e7f2bdc6f7aeea6c`

The 2026-10-18 Goron Mines `$87`/`$77` redesign is retained as history (scawful's picks:
"2. Lever steers (Recommended)", "A. Wall + main deck chest (Recommended)", "Piece of
Heart (Recommended)"). It lets the cart ride from room `$87` north into room `$77`. Room `$87`'s (44,6) stop becomes a
`$B1` rail. Room `$77` gains the switch tile `$D0` at (44,38), under its lever-set switch track,
and 69 straight-rail cells on the cart's paths. The same change edits `$77`'s objects, sprites
and chest record and two other small-key sources in the base ROM (AFS recipe
`handoffs/cart_087_077_2026-10-18/recipe_v2/apply_087_077_v2.py`).

- source: 20 rooms, 2,878 explicit tiles (2,782 nonzero and 96 floor tiles)
- source SHA-256:
  `f8692c1f7fb7ccd31b79394685030fa896d57c485599647f5733c25a0c50799e`
- matching edit base SHA-256 (base `4505fe0a` plus the v2 recipe):
  `aea93a2823d982eeff366c4e8c00d5a16254880e272200075872e8af1ba565f8`

The 2026-10-12 approved Shrine of Power restore is retained as history. It kept
all prior room entries and restored rooms `$83` and `$84` from their surviving
original streams.
Room `$83` has 74 explicit floor cells and 12 `$FF` cells; room `$84` has two
`$08` cells. Room `$74`'s 22 floor cells were already present in the ROM and
are now represented in the source without changing that room's ROM data.

- source: 20 rooms, 2,808 explicit tiles (2,712 nonzero and 96 floor tiles)
- source SHA-256:
  `a7715d48f4bc86664bfa2145f78c18bd019c6d499121a2416db231e4d72ed7e8`
- matching restored beta edit-base SHA-256:
  `6f2d0a42af02388d8d3d5f0f9cf20fc83c3eb3a541732b8da482da1fb09497ec`

The prior nonzero-only September synchronization is retained as history:

- source: 17 rooms, 2,698 nonzero tiles
- source SHA-256:
  `04f5370953be0d299bc8d2fb589e9253eb811994596665d818936cbf46eebf99`
- matching base ROM SHA-256:
  `41fa52b81d63b7e6d0405a8df5a80882e1d9eb26bda4e038148ddc27dee3a096`

The original 2026-07-31 recovery evidence is retained for history:

- pre-recovery base ROM SHA-256:
  `d289b2408c3ccc312abeadf274f04f475106034fcab8ebff3f307fd229db4799`
- recovered patched ROM SHA-256:
  `fc234d88edeaed676a9cca14f319847dccc172caa11b45894c95953dd9ff9b0f`
- the effective base/patched drift was limited to rooms `0x27`, `0xA8`, and
  `0xB8`; the other 15 tracked room maps already matched
- importing this source into a copy of that base produced SHA-256
  `b13ef69ede313756dcf560bf0f993663d68d0365609f2c20dcdec2c17f31f7b9`

These ROM hashes are recovery evidence, not permanent build requirements. The
tracked JSON and validator are the durable contract.

## Safe base-ROM synchronization

The commands and capacity figures below record the October recovery procedure.
They are historical. Current authoring uses the paired project Save/reopen
contract and its selected edit base. Follow the current agent storage policy
for durable work paths and obtain the named approval before a canonical-base write.

First check whether synchronization is needed:

```bash
python3 Scripts/Generate/validate_custom_collision_source.py \
  --root . --rom Roms/oos168.sfc
```

If that succeeds, **stop**. Do not import an already-matching source. The
current yaze writer appends freshly encoded blobs for every listed room instead
of reclaiming the previous blobs. This source encodes 7,545 bytes per write;
the proven recovered base has 14,112 bytes free after its first import, so
unnecessary repeated imports can exhaust the collision bank.

If validation reports expected source drift, use a freshly built `z3ed` from a
yaze worktree that contains transactional persistence commit `39c4b5a08` or a
descendant. Set `YAZE_ROOT` explicitly; do not rely on whichever binary a
different checkout's wrapper happens to select.

```bash
YAZE_ROOT=/absolute/path/to/current/yaze-worktree
git -C "$YAZE_ROOT" merge-base --is-ancestor 39c4b5a08 HEAD || {
  echo "ERROR: selected yaze source predates transactional collision saves" >&2
  exit 1
}
(cd "$YAZE_ROOT" && cmake --preset mac-ai && \
  cmake --build --preset mac-ai --target z3ed -j 8)

Z3ED="$YAZE_ROOT/build/presets/mac-ai/bin/Debug/z3ed"
test -x "$Z3ED"
```

Run the no-write preflight and inspect its machine-readable result:

```bash
"$Z3ED" dungeon-import-custom-collision-json \
  --rom Roms/oos168.sfc \
  --in Data/dungeons/custom_collision.json \
  --dry-run \
  --report /tmp/oos-custom-collision-import.json \
  --format json
jq -e '.status == "success" and .mode == "dry-run"' \
  /tmp/oos-custom-collision-import.json
```

Before touching the canonical base, prove the selected binary's persistence,
required-backup, and readback behavior on a disposable copy:

```bash
rehearsal_dir="$(mktemp -d /tmp/oos-collision-sync.XXXXXX)"
cp -p Roms/oos168.sfc "$rehearsal_dir/oos168.sfc"
before="$(shasum -a 256 "$rehearsal_dir/oos168.sfc" | awk '{print $1}')"
"$Z3ED" dungeon-import-custom-collision-json \
  --rom "$rehearsal_dir/oos168.sfc" \
  --in Data/dungeons/custom_collision.json \
  --format json
after="$(shasum -a 256 "$rehearsal_dir/oos168.sfc" | awk '{print $1}')"
test "$before" != "$after"
find "$rehearsal_dir" -maxdepth 1 \
  -name 'oos168.sfc_backup_*' -print -quit | grep -q .
python3 Scripts/Generate/validate_custom_collision_source.py \
  --root . --rom "$rehearsal_dir/oos168.sfc"
"$Z3ED" dungeon-export-custom-collision-json \
  --rom "$rehearsal_dir/oos168.sfc" \
  --all \
  --out "$rehearsal_dir/readback.json" \
  --format json
cmp Data/dungeons/custom_collision.json "$rehearsal_dir/readback.json"
```

Only after every rehearsal check succeeds, perform the one required write to
the unpatched base. Write mode is the default when `--dry-run` is absent; the
transaction creates a required backup and atomically saves the ROM.

```bash
"$Z3ED" dungeon-import-custom-collision-json \
  --rom Roms/oos168.sfc \
  --in Data/dungeons/custom_collision.json \
  --format json

# Reopen/read back and prove exact source parity before doing anything else.
"$Z3ED" dungeon-export-custom-collision-json \
  --rom Roms/oos168.sfc \
  --all \
  --out /tmp/oos-custom-collision-readback.json \
  --format json
cmp Data/dungeons/custom_collision.json \
  /tmp/oos-custom-collision-readback.json
python3 Scripts/Generate/validate_custom_collision_source.py \
  --root . --rom Roms/oos168.sfc
```

The pre-sync `oos168x.sfc` is stale disposable output whose raw collision-bank
packing no longer matches the synchronized base. GM-005 intentionally compares
those raw bytes, so archive the old output by moving it out of the canonical
name before the first rebuild. Do not edit it and do not use
`OOS_ALLOW_EDIT_OVERWRITE=1` to bypass this recovery step.

```bash
if [[ -f Roms/oos168x.sfc ]]; then
  archive_dir="$HOME/Documents/OracleOfSecrets/Roms"
  mkdir -p "$archive_dir"
  stamp="$(date +%Y%m%d-%H%M%S)"
  mv Roms/oos168x.sfc \
    "$archive_dir/oos168x_pre-collision-source-sync_${stamp}.sfc"
fi
Scripts/Build/build_rom.sh 168
```

Never add `--replace-all --force` to the normal synchronization flow. That mode
clears unlisted rooms and is reserved for an explicitly reviewed destructive
replacement.

## Updating the source

After deliberate collision edits to the unpatched base, export to a temporary
file first, inspect the diff, and only then replace the tracked source:

```bash
"$Z3ED" dungeon-export-custom-collision-json \
  --rom Roms/oos168.sfc \
  --all \
  --out /tmp/custom_collision.json \
  --format json
diff -u Data/dungeons/custom_collision.json /tmp/custom_collision.json
cp /tmp/custom_collision.json Data/dungeons/custom_collision.json
python3 Scripts/Generate/validate_custom_collision_source.py \
  --root . --rom Roms/oos168.sfc
```

## Object labels

`object_labels.json` names vanilla dungeon object ids that Oracle repurposes,
for example `0x11C` (vanilla "Large brazier") is a Minish pot in every
underworld room. z3ed `dungeon-list-objects`, `dungeon-describe-room
--include-objects` and `dungeon-room-diff` find this file next to the
manifest's expanded object catalog, under the project code folder, or through
`--object-labels <path>`. They print the Oracle name and keep the vanilla name
in `vanilla_name`. Cite the ASM that repurposes an id in each entry's `source`.

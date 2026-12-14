# Deku Village (`SW $A8/$A9`) Native `z3ed` Polish Plans

Guarded (`"before"`-verified) native `z3ed overworld-set-tiles` plans for Justin's promo review item `J-02` (`SW $A8/$A9` Deku Village terrain cleanliness).

- **Source baseline:** Live `.yazeproj/rom` (`SHA-256: 3b12f89364d8d63c1a054c2aa0d7be582608f8e5c6a37b7191884c5cb87d8c78`, `SHA-1: 1b1c3e6d65260d9298ec2782701b9f68c8c0db7c`; also verified cleanly against prior `da26d55d...` and `3001f8e3...`).
- **Tile palette & foreign-map safety:** Uses **100% existing `SW $A8` Tile16 IDs** (`0x0034`, `0x0152`, `0x01C2`, `0x0A40`, `0x0A45`, `0x0A48`). Zero new Tile16 definitions, zero Tile8/palette edits, zero sprite/entrance/exit/overlay edits, and **0 px diff across all 190 foreign maps** (`overworld-map-diff --all` reports ONLY `0xA8` and `0xA9`).

## Plans (Modular Split: Defect Fixes vs Optional Grammar Cleanup)

1. **`01_cliff_border_bridge_and_court_fixes.json` (36 tiles — concrete terrain/structural defects):**
   - Closes broken south cliff ladder cutout `(44..45, 24..25)` (`0x0CEE/0x0034 -> 0x0A40/0x0A48`) that led straight into deep swamp water.
   - Cleans unfinished SW temple strip `(19..26, 27)` (`0x0525/0x0A18/0x0A21 -> 0x0034`) and restores continuous south dark-green border `(19..26, 29)` (`0x0303 -> 0x01C2`).
   - Removes doubled west bridge pillar `(47, 7..8)` (`0x0AA3/0x0A34 -> 0x0034`) on the NE canopy bridge so both ends (`(48,7..8)` and `(57,7..8)`) are symmetrical with clearance next to the Minish Stump.
   - Cleans east mountain cliff wall stray rock-top bushes `(59..60, 6)` and jagged wall notches `(59, 11..12)`, `(59..60, 20)` (also resolves `PROP-001` `0x036@(28,20)`), and `(59, 24..25)`.
   - Squares off Royal Court paving by removing stray roof-side tile `(45, 17)` and cliff-bleed overhangs `(38, 18..20)` and `(47, 19..20)` into a clean `8x4` plaza (`x=39..46, y=18..21`).
2. **`02_grammar_props_and_water_reeds.json` (8 tiles — optional prop/reed grammar cleanup; apply independently after `01` if desired):**
   - Removes lonely west-lane bush `PROP-001` `(5, 10)` (`0x0036 -> 0x0034`).
   - Removes all 7 isolated single-tile `PROP-002` water reeds (`(14,3), (14,9), (24,9), (25,13), (25,20), (14,23), (48,4)`) (`0x0A74 -> 0x0A45`), keeping all multi-tile reed clusters intact.

## Exact Guarded Live-ROM Command Sequence (Gated on Justin OK)

```bash
set -euo pipefail
Z3ED=/Users/scawful/.local/yaze/dev/current/z3ed
ROM=/Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/rom
PLANS=Data/overworld/deku_village_a8_polish
BACKUP=/Users/scawful/src/hobby/oracle-of-secrets-scratch/deku-oam-lag-1214/backup_pre_deku_a8.sfc

# 1. Preflight & live ROM SHA-256 pin + rollback copy
python3 Scripts/Tools/promote_live_rom.py preflight
test "$(shasum -a 256 "$ROM" | awk '{print $1}')" = "3b12f89364d8d63c1a054c2aa0d7be582608f8e5c6a37b7191884c5cb87d8c78"
cp "$ROM" "$BACKUP"

# 2. Read-only dry-run first (01 only, or 01 + 02)
for p in 01_cliff_border_bridge_and_court_fixes.json 02_grammar_props_and_water_reeds.json; do
  "$Z3ED" overworld-set-tiles --rom="$ROM" --changes="$PLANS/$p" --check-placements --fail-on-placement-error --summary-only --experimental-page-tile16 --allow-project-rom --format=json
done

# 3. Apply after Justin OK
for p in 01_cliff_border_bridge_and_court_fixes.json 02_grammar_props_and_water_reeds.json; do
  "$Z3ED" overworld-set-tiles --rom="$ROM" --changes="$PLANS/$p" --check-placements --fail-on-placement-error --summary-only --experimental-page-tile16 --allow-project-rom --write --format=json
done

# 4. Post-write verification (ONLY 0xA8/0xA9 changed, 0 seam errors, 192/192 valid)
"$Z3ED" overworld-map-diff --rom="$ROM" --baseline="$BACKUP" --all --format=json
"$Z3ED" overworld-validate --rom="$ROM" --include-tail --check-tile16 --format=text
python3 Scripts/Build/check_overworld_seams.py --rom "$ROM" --maps A8,A9

# 5. Reconcile Yaze project + compiled ROM
python3 Scripts/Tools/promote_live_rom.py reconcile --rebuild --apply
```

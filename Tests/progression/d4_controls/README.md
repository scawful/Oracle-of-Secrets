# D4 native replay controls

Run from the Oracle checkout with the matching cartridge SHA-256.

```sh
python3 Scripts/QA/d4_route_regression.py pre_mask_surface --rom-sha256 8f95fdce17d25688fa6c2407c1991c5423b7d131f20cade7cdc2d439e1b1fd22 --receipt Tests/progression/d4_controls/baseline-surface.json
python3 Scripts/QA/d4_route_regression.py pre_mask_w0 --rom-sha256 8184e18789c827fb1e37e472909eea89290007b1aec95a9865e02436c54124a4 --receipt Tests/progression/d4_controls/layout-a-v1.json
python3 Scripts/QA/d4_route_regression.py pre_mask_w0 --rom-sha256 d546d0d33fcb9baeeea1ad5e428cb3e71b5b3cffdf1fc865a3e9faac0879da62 --receipt Tests/progression/d4_controls/layout-a-v2.json
```

The exit statuses are 0, 1 and 1. A missing route, mismatched cartridge, assisted new run or incomplete observation exits 2.

- The baseline is the Act II cold controller tape from the game-written post-Dream 1 battery. A separate queued LakeSnes run checked the loaded ROM and shim bytes, blocked further state loads and memory writes, replayed 13,466 frames and matched the complete saved endpoint. The receipt records the confirmed item ID, original inputs and exact before/after contact observations. The original tape, seed and checkpoint hashes are in the receipt. AFS holds the input manifest under `scratchpad/handoffs/act2_codex_review_2026-12-02/d4/swim-interaction.json` and the new receipt and runtime input log in `scratchpad/handoffs/d4_key_origin_2026-12-02/pilot/surface-item-run/`.
- Both candidate JSON files are unchanged copies of `walkthrough_results.json` from `oracle-of-secrets-scratch/beta3-seazora-baseline-20261202/d4_verify/` and `d4_verify_v2/`. Each directory contains its independently built and hashed `d4_reverify_built.sfc`, runtime log and verifier driver. The fixture seeds human Link with Flippers and zero Glove/Mask. It enters $25, walks the Rotunda east door to W0, faces the pot at local (88,264), presses A to lift/throw it and walks onto its key. The independent v1 forward tape also records zero before and one after the pot. See AFS `scratchpad/handoffs/gemini_group2_independent_review_2026-12-02/forward.log`, its input tape, and `scratchpad/handoffs/d4_key_origin_2026-12-02/room-comparison.json` for all six cartridge readbacks.
- In v2 the exact (92,178) off-door Left hold stayed in $38 at (64,178). That observation has its own scope. Neither fixture proves arrival at the Warden or the underwater return.

## Recording another build

Use the normal dungeon-mode `Scripts/QA/paired_replay.py` scenario on the candidate and provide its exact earned battery or checkpoint ancestry. Pass the resulting `paired_replay.json` to the command above. The evaluator uses the matched target's observed controller operations, ROM pot-item byte and live D4 observer. It ignores scenario predicate labels and their green/red result.

For a surface probe, face the intact pot, press A and sample at least 24 frames of settled contact. Use W0's actual Rotunda-to-$38 room transition for the W0 check. For the post-Mask check, capture the Y dive, A lift with the new E4 Small Key visible, and the distinct pickup with the key counter increment on the same approach. For the rescue start at or before the $28 entrance. Capture arrival at $46 with the Warden present, then his defeat, the Protector's Healing action and the Mask award. Approach samples must have zero Small Keys. Sample the actual key and lock interactions, since endpoint samples alone cannot show a change and reversal inside a long input. The November order of the five key pickups is documented in the reviewed intent.

The independent `post_warden_pot` probe can start from an earned post-rescue checkpoint with the Warden gone, the clear flag set, Mask and Protector owned, and zero Small Keys. Face the intact upper pot at (45,54), capture the A lift and E4 spawn, then walk onto the key and capture 0 to 1. This probe and the zero-key rescue each have their own verdict, so the reference pickup order imposes no requirement on the other route checks.

# Vision & Hardware-Invariant QA Triage Rubric (`lakesnes_gauntlet`)

This rubric defines how both automated checks (`Scripts/QA/scenarios.py`) and human/AI visual reviews (`read_file` on `256x224` keyframes and labeled contact sheets) triage renders from `Scripts/QA/lakesnes_gauntlet.py`.

---

## 1. Non-Negotiable Hardware Invariants (Every Playable Frame)

| Signal | Source | Pass Criterion | Failure Meaning |
|---|---|---|---|
| Display Brightness | PPU `$2100` (`inidisp`) | `forced_blank == 0` and `brightness == 15` (`$0F`) | Stuck fade-out, dark screen, or mid-frame blank left active |
| Top/Mid-Frame Black Bars | PPU scanlines `1..224` | `midframe_forced_blank_lines == 0` and `leading_black_scanlines == 0` | NMI VBlank overrun past scanline `261->0` or mid-frame `$2100 = #$80` write |
| Frame Pacing (`$12`, indicative*) | WRAM `$7E0012` at NMI entry | `lag_frame == 0` (`$12 == 0` at NMI) | Main loop exceeded active frame budget (`active_mc` overrun); NMI bulk updates skipped |
| VBlank Margin (indicative*) | `vblank_end_vpos` | `<= 261` (ideally `<= 258` NTSC) | NMI DMA / upload routines risking visible black scanlines at top of screen |
| VBlank DMA Budget (indicative*) | `$420B` / `NmiArbiter` | `<= 3,072 B` steady; `Slot1`/`AnimBG` yield during `$17 == $02` (`2,016 B` text) | DMA bloat or missing `NmiArbiter` yield overflowing VBlank |
| Sprite Limits | PPU `$213E` flags | `range_over == 0` and `time_over == 0` (soft warn if transient) | `>32` sprites or `>34` tiles on a scanline causing sprite dropout |

> **\*Timing Note (`timing_status`):** Because LakeSNES is WIP for cycle-exact SNES bus timing, all lag, VBlank, and OAM-budget timing metrics in `lakesnes_gauntlet.py` and `gauntlet_report.json` carry `"timing_status": "unconfirmed_lakesnes_pending_mesen"`. Logic, WRAM state, VRAM, OAM attribute, CGADSUB, palette, and pixel render assertions are confirmed.

---

## 2. Visual Triage Checklist (Inspecting PNGs via `read_file`)

When inspecting any `256x224` keyframe or contact sheet panel, check the following five visual axes from top to bottom:

### A. Scanline Cleanliness & Raster Alignment
- **Pass:** Crisp tile rows from `y=0` down to the HUD at `y=176..223` (`BG3` hearts, rupees, Sun/Moon clock, keys). Zero solid black horizontal band across the top `2..32` scanlines.
- **Fail:** Any solid black band at the top of the frame (NMI VBlank overrun), black flicker bars mid-screen (mid-frame forced blank via `EnableForceBlank`), or horizontal split/offset between `BG1` overlay (`rain`/`clouds`) and `BG2` terrain (e.g. `BG1H != BG2H` drift).

### B. Subscreen Weather & Color Math (`$2131` CGADSUB)
- **Hardware Rule:** SNES `CGADSUB` bit 4 (`$10`) applies color math **only** to OBJ palettes `4..7` (`OAM attr` bits `1..3 >= 4`). OBJ palettes `0..3` bypass subscreen blending completely.
- **Pass:** Under Part 0 storm rain (`overlay=$9F`, `CGADSUB=$72`), Link (OBJ 7) and nearby NPCs/followers (Impa `$01` / `$76`) visibly dim and cool/tint uniformly with the terrain beneath rain streaks.
- **Fail:** An outdoor NPC or follower stands out unnaturally bright/saturated against the storm-dimmed ground -> check OAM entry palette bits (`palette < 4`).

### C. Sprite Sheet & VRAM Slot Integrity (`$5000-$5FFF`)
- **Pass:** Silhouettes match the intended character (Stalfos pirate = bone skull, ribs, purple shield; Farore = green-haired Oracle cloak/ponytail, NOT a hammering Carpenter; Eon Scrub = bush-hat scrub; Milk Cart = horse + wooden cart + wheels; Epona = chestnut mare + rider).
- **Fail Modes to Call Out Immediately:**
  1. **Tile Scramble / Checkerboard Noise:** Wrong spriteset (`$0AA3`), wrong sheet pointer, or missing sheet decompression -> OAM references blank or unrelated VRAM blocks.
  2. **Wrong Actor / Slot-1 Clobber:** Dynamic NMI streamer (`WaywardNpc_NmiUpload`, `HylianGuard_NmiUpload`, `GoronCast`, etc.) overwrote VRAM `$5400-$57FF` (CHR `$40-$7F`) during an incompatible scene (e.g., Intro `GameState < 2`), mutating Stalfos patrols or spawning Wayward villagers into cutscenes.
  3. **Palette Mismatch:** Sprite renders using another sheet's CGRAM row (e.g., wrong `SprOamProp` or missing SP3/SP4/SP5 sync).

### D. Shadow Tile Integrity (`$46C0` / CHR `$6C` and `$47C0` / CHR `$7C`)
- **Pass:** Oval dark-blue/black ground shadow tiles (`CHR $6C`, palette `4` / attr `$28`) sit cleanly centered beneath the Milk Cart horse/cart and beneath airborne/jumping Epona (`Horse_State != 0` or `Z > 0`), without floating above, wrapping to `x > 248` on screen edges, or showing garbage pixels.
- **Fail:** Missing shadow, blocky/corrupted tile at VRAM `$46C0` (`$8D80` byte) / `$47C0` (`$8F80` byte), clipped shadow (bad 16-bit packed X/Y math / missing MSB high-OAM bit), or shadow rendering *on top* of horse hooves/body (wrong OAM order/priority).

### E. Overworld BG Tilesets & Indoor Lighting
- **Overworld (`OW $30/$31`, `OW $23`, `OW $40..$63`):** Verify water, piers, docks, roofs, and cliff edges align cleanly with zero 8x8 or 16x16 scrambled garbage tiles (e.g., Kalyxo Docks `area_gfx=$38` slots 3-6 intact across clear, rain, and `$30 <-> $31` scroll).
- **Indoors (`Rm $0109` Potion Shop, `Rm $0102` Vasu's Ring Shop):** Lit interiors (`is_dark == 0` in room header byte 0 / WRAM `DARKLAMP`) must show clear floor, walls, shelves, and NPCs (`mean_luma > 12`, `non_black_ratio > 0.25`) — never a pitch-black lantern circle caused by stale `is_dark` room header flags. In `Rm $0102` (entered via Abyss `Ent $7C` on `SavedWorld=$40`), confirm both Vasu (`$D7 sub=0`, Slot-0 `$C4` `CHR $20/$00`) and Error (`$D7 sub=1`, Slot-2 `$B5` `CHR $80`) render crisply under `ss=$0D` (`cur_spr_gfx=$4D`), and track stray Light-World `Ent $40 -> Rm $0102` cross-world warp leaks (`#51`).
- **Dialogue NMI Yield (`wayward_talk_dialogue_nmi`):** During `$17 == $02` (`2,016 B` BG3 text transfer), `NmiArbiter` yields Slot 1 & `AnimBG` so `VBlank_FrameSpent` never adds optional DMA over the VBlank budget.

---

## 3. Severity & Triage Classification

- **`critical`**: Softlock (`module == 0` or stuck transition), crash/freeze, pitch-black lit room (`mean_luma <= 4`), or `> 0` mid-frame forced blank / VBlank overrun causing black bars.
- **`error`**: Failed hardware invariant (`lag_frame > 0` during target sweep, Impa OAM `palette < 4` under rain, wrong sprite / Carpenter replacing Farore, Slot-1 VRAM clobber on Intro Stalfos, corrupted Docks BG/sprite slots, corrupted `$46C0/$47C0` shadow tiles, Epona `OW $11` crossing stall).
- **`warning`**: Transient single-frame `range_over` / `time_over` sprite scanline limit hit, or elevated `active_mc` approaching NTSC active ceiling (`> 155,000 mc`) without lagging.

---

## 4. Artifact Layout

Each gauntlet run emits into `--out-dir`:
- `contact_sheet_<label>.png` — Labeled multi-panel overview (`2x` nearest-neighbor, green `PASS` / red `FAIL` borders, summary subtitle).
- `<scenario_id>/<keyframe>.png` — Exact native `256x224` RGBA PNGs for pixel-accurate inspection.
- `gauntlet_report.json` (and `gauntlet_report_<label>.json`) — Machine-readable timings (`active_mc`, `nmi_mc`, `vblank_end_vpos`, `nmi_dma_bytes`), DMA source/PC traces, PPU register snapshots, OAM decodes, and findings.

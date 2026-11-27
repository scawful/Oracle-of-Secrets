# Shrine of Origins (Moon Pearl Relocated -> `OOSR $014C`)

> **Canon Update (`decisions.org` 2026-11-26 — Option 1):**
> - **Moon Pearl (`$1F`)** moves from `$00F7` / `$0005` into **Girl Maku's Dream-Root (`OW $5A <-> OOSR $014C`)** so `ShrinePearl_Receipt` (`$09:8642`) now triggers only in **`RoomIndex == #$014C`**.
> - **`Room $00F7` (`Ent $71`)** returns cleanly to **`0x28: Wind Tribe Temple`** (`Masks/shrine_origins.asm` room-tag/hop-gap captures and `Sprites/NPCs/shrine_caretaker.asm` `$00F7` intercept retired; Graveyard Church `$011A` Secrets Seal trade preserved).
> - **`Room $0005` (`Ent $76`)** stays available as an optional **Temporal Pyramid vault** (`stage_shrine_origins.py` kept only as a historical prototype reference; active chest relocation replaces `05 00 1F` -> `4C 01 1F` or optional `$0005` reward in ROM staging).

**Type:** Shrine / Sanctuary
**Active Pearl Room:** `OOSR $014C` (Girl Maku Dream-Root, via `OW $5A`)
**Retired Room Handback:** `$00F7` -> `0x28: Wind Tribe Temple`
**Optional Vault:** `$0005` (`Ent $76`, Temporal Pyramid vault)
**Reward:** Moon Pearl (item `$1F`, via Dream-Root chest `4C 01 1F` in `$014C`)
**Boss:** None

---

## Overview

The legacy two-room flow (`$05 <-> $F7`) is retired. Current runtime state:

- **`Masks/shrine_origins.asm` (`$098642`)**: `ShrinePearl_Receipt` clears the bunny flag (`$02E0`) and restores Link graphics when item `$1F` is received in `RoomIndex == $014C` only. The `$0287C5` room-tag hook (`Origins_TinyHole`, `Origins_TinyReturn`, `Origins_NorthReturn`) are removed; `$0287C5` is vanilla `JSL $01C2FD`. `Origins_PlatformFrame` is a bare `RTL` kept because `Masks/mask_routines.asm` still calls it; the `$6C` hop-gap logic and its `Origins_HopBand`/`Origins_HopEnd` tables are gone.
- **`Masks/minish_form.asm` (`$07D8B0`)**: `LinkState_CheckOriginsHopGap` is removed; tile `$6C` is vanilla solid (`$DC50`) everywhere.
- **`Masks/minish_portal_engine.asm`**: `MinishPot_Contact` still handles `$11C` pot-rim hops in Room `$05` and every other room (Minish lane owns this file).
- **`Sprites/NPCs/shrine_caretaker.asm` (`$05F0DB`)**: The Elder in `$00F7` falls through to vanilla dialogue (no `$1F` grant). Only the Graveyard Church `$011A` Secrets Seal -> Bottle `$16` trade runs custom code.
- **`Core/patches.asm`**: Dynamic room-ID chest table scan stays, so compacting Room `$05`'s legacy Pearl chest out of the table does not shift other chests.

Open layout steps (private ROM only, Minish/layout lane): build OOSR `$014C`, add chest `4C 01 1F`, wire the `$5A <-> $014C` entrance, and decide the `$0005` vault reward that replaces chest `05 00 1F`.

---

## Staging Data & Variants

Base-ROM, room, collision, and sheet edits are staged deterministically by `Scripts/Proposals/stage_shrine_origins.py` (using `--dry-run` or `--stage-dir`; never writes to `Roms/` or tracked `Data/`):

- Removes `(0x0005, False, 0x1F)` from the chest table and compacts `$01:E96E` / `$01:EBF6`.
- Removes legacy Pearl pedestal/chest objects (`3d 42 f9`, `bf d0 f9`) from Room `$05` and inserts the `$ec,$40,$35` portal hole object while adjusting the Room `$05` door pointer by `-3`.
- Updates Room `$F7` header (`00 07 06 13` -> `00 05 01 10`), Caretaker Elder sprite (`00 05 17 d6 ff` -> `00 15 1c 16 ff`), custom collision (`$25:D400`, `700` explicit tiles across rows `34..58`, cols `34..61`, using `$6C` across the two hop gaps), and relocated Room `$F7` object/door stream (`two-room` default or `west-vestibule` study).
- Optional `--include-side-door-art` compresses the 5 Palace side-door characters (`0A:09`, `0A:0A`, `01:39`, `15:0A`, `15:0B`) into `$62:9800` (`$E2:9800`, PC `0x311800`). The 4,096-byte slot ends immediately before the Minish warp code at `$62:A800`.

---

## Room `$05` Follow-Up Notes

- **Two stock `0x038` room statues:** Layer 1 of Room `$05` still contains two vanilla statue objects (`0x038`, raw bytes `b0 1c 38` at Tile8 `(44, 7)` and `c8 1c 38` at Tile8 `(50, 7)`). Both are preserved untouched by `stage_shrine_origins.py`; evaluate during follow-up visual/editor work whether to retain, shift, or revise them once Room `$05`'s final layout and west-vestibule / side-door art treatment are approved.

---

## Generation Notes

**Generated with:** `location_mapper.py --location shrine_of_origins` (updated during Shrine of Origins runtime port)

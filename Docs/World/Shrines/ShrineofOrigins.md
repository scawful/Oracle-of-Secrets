# Shrine of Origins

**Type:** Shrine
**Room ID(s):** `$05` (Main Gallery), `$F7` (Pearl Chamber)
**Entrance ID(s):** TBD
**Overworld Location:** TBD
**Reward:** Moon Pearl (item `$1F`, via Caretaker Elder `$16` in Room `$F7`)
**Boss:** None

---

## Overview

The Shrine of Origins uses a two-room flow (`$05 <-> $F7`) in the SE quadrant of Room `$F7`.
Runtime hooks and handlers live in Bank `$62` low half (`$628000..$62BFFF`):

- **`Masks/minish_shrine_pots.asm` (`$07D826`, `$07D8A0`)**: Detects contact on the three `$11C` pot rims (`MinishPot_ProbeStarts`) in any D-pad direction (`$F0 & $0F`), queues next-frame takeoff (`MinishPortalTimer` `$40/$42/$44` -> `$50/$52/$54`), launches and steers toward pot mouth center, toggles Minish form (`$05`), and rearms via rim overlap (`MinishPot_StillOnPot`).
- **`Masks/shrine_origins.asm` (`$0287C5`, `$098642`, `LinkMain_FrameHook`)**:
  - `Origins_TinyHole` warps Minish Link from Room `$05` into Room `$F7` SE quadrant.
  - `Origins_PlatformFrame` handles `$6C` water-gap hops across rows `47..51`, cols `43..44` & `51..52` (`MinishPortalTimer` `$60..$66`).
  - `ShrinePearl_Receipt` (`$098642`) clears the bunny flag (`$02E0`) and transforms Link upon receiving item `$1F` while in Room `$F7`.
  - `Origins_TinyReturn` (Minish pre-Pearl return) and `Origins_NorthReturn` (post-Pearl north corridor return into Room `$05` NW gallery) warp back to Room `$05`.
- **`Sprites/NPCs/shrine_caretaker.asm` (`$05F0DB`)**: Repurposes the vanilla Elder sprite (`$16`) inside Room `$F7` to grant item `$1F` when Link faces and presses A before `MoonPearl` is set.
- **`Core/patches.asm`**: Dynamic room-ID chest table scan replacing hardcoded indices affected when Room `$05`'s legacy Moon Pearl chest entry is compacted out.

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

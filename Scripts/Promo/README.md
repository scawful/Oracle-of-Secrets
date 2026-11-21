# Oracle of Secrets Beta 1 Promo Capture & Combat Engine

Upgraded deterministic controller-driven promo capture framework for Beta 1 (`v0.9.0-b68`).

## Audit Summary (Why Legacy Drivers Needed Upgrading)

1. **Combat driver (`capture_ow1b_combat` / `Scene 4`)**:
   - **Legacy defect**: Blind timed `Right,B` / `A`-tap roll loops without scanning enemy slots, causing Link to tap-roll back and forth across empty grass without blocking, charging spin attacks, or equipping Bow/Bombs.
   - **Fix ([combat_director.py](combat_director.py))**: `CombatDirector` inspects active WRAM sprite slots (`$7E0DD0+i`, `$7E0E20+i`, XY, HP, i-frames), ignores non-combat NPCs/drops, targets enemies dynamically, and runs a complete heroic arsenal:
     - Enemy-targeted multi-hit sword combos (`SWORD_STATE` sync + knockback tracking)
     - Front-facing Hylian/Mirror Shield guard blocks vs projectiles & charging soldiers
     - Full-charge Spin Attacks (`SPINTIME >= 0x30` / spark ancilla `0x0D`) released in range
     - Genuine Start-menu item selection (`Start` -> `Right` wrap -> `Start`) for Bombs (`0x04`) & Bow (`0x01`/`0x02`)
     - Strictly capped tactical evade rolls (`<= 2`, `assert_heroic_variety()` fails any blind roll spam)
2. **KORL Harbor Departure (`capture_sw99_harbor` / `clip05`)**:
   - **Legacy defect**: Walked Link straight off boardwalk planks into deep water and summoned KORL with `R`.
   - **Fix ([beta1_recipes.py](beta1_recipes.py))**: `korl_harbor_departure` seeds KORL visibly moored at `OW $30` west pier `tx=14, ty=20` (`world 228, 3392`), pre-settles `>= 6f` so `KORL_DockClear >= 2` and `KORL_DockState == 0xA2` before Frame 1, walks Link strictly along dry planks (`LINK_STATE == 0`, stopping `<= x=212`), presses `A` cleanly within `+/-28 px` to board, hoists Wind Waker Sail Boost, and sails the `OW $30` deep-water channel.
3. **Epona Ranch Ride & Jump (`run_horse_site_clip.py`)**:
   - **Legacy defect**: Stale hardcoded worktree/ROM paths (`d4-actor-integration-20261106`) and 1-byte `BG1H` writes risking `x=512` wrap bugs.
   - **Fix ([beta1_recipes.py](beta1_recipes.py))**: Preserved `run_horse_site_clip.py` untouched while adding `epona_ranch_ride_jump` on `OW $00` Toto Ranch (`17:00` dusk, full 16-bit `BG1H` camera centering check, `x < 512`, spur-dash gallop + fence vault over `Tile16 0x002C` at `tx=26, ty=43` verifying `HORSE_STATE == 1` & `HORSE_JUMP_Z > 0`).
4. **Wayward Villagers Beta 1 Scope**:
   - `wayward_malon_cart` showcases active Beta 1 duo **Lon Lon Milk Cart (`Sub $00`)** and **Malon (`Sub $01`)** on `OW $23` Wayward Plaza midday (`12:00`, `SideQuest2 |= 0x01`), excluding disabled Pack Peddler (`$02`) & Master Carpenter (`$04`).
5. **Beta 2 Holds**:
   - `deku_flight` is explicitly held under `HELD_RECIPES` (`held_for_beta2`) for Beta 2 Deku Village.

## CLI Usage

Offline checks (never touch emulator, ROMs, or `/tmp/oos-heavy.lock/`):

```bash
python3 -m Scripts.Promo.run_beta1_promo --list
python3 -m Scripts.Promo.run_beta1_promo --check
python3 -m Scripts.Promo.run_beta1_promo --plan all
```

Post-`b68` live capture (against an isolated ROM copy only):

```bash
python3 -m Scripts.Promo.run_beta1_promo --execute \
  --rom /tmp/isolated/oos168x_b68.sfc \
  --out-dir /tmp/beta1_promo_renders \
  --recipe all
```

Offline test suite:

```bash
python3 -m unittest discover -s Scripts/Promo/tests -v
```

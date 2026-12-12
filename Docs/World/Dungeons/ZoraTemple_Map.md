# Zora Temple - Dungeon Map & Design Assessment

**Dungeon ID:** D4  
**Entrance IDs:** `0x25` (main), `0x4E` (waterfall cave / Falls)  
**OW Screen:** `0x1E`  
**Entrance Room:** `0x28`  
**ALTTP Equivalent:** Thieves' Town (topology spirit)  
**Essence:** Luminous Mirage (Reflection, truth beneath surfaces)  
**Blockset / Palette:** water-themed / palette 9 (`d4_zora_dark`)  
**Boss / climax:** **Pressure Warden** at `$046` + River **Protector** Mask ritual (not Arrghus on critical path)  
**Dungeon items:** Hookshot (`$036` big chest); **Zora Mask** (Protector @ `$046`); **Blue Mail** (Main Drain `$12B`, post-mask)

> **Doc status (2026-12-09):** Layout A + Protector path. Older Arrghus-at-`$006` / Princess-mid-dungeon-mask prose is retired. Wave-5 private: `$036` drained bin + RoomStateTable + SelectObjects hook + `$037` closed regen landed in worktree/proto (`ENABLE_D4_LIVING_WATER_ROOMS` still **0**). **SelectObjects drain swap is flag-independent** (reachable via `$12B` Rotunda valve once ASM is in a cart); flag 0 only holds System A currents / dive ticks. Cold `.srm` proof on proto: `$037` closed + `$036` drained frames captured (`scratch/.../cold/COLD_PROOF.md`; `$037` has no west door — canal assist). Next: private `$038` sluice + `$044`/`$045` dive (design survey in `plans/038_044_045_DESIGN.md`). Flag/live still need scawful OK + images. Story brief: AFS `scratchpad/handoffs/d4_cohesion_maxq_2026-12-09/D4_MAIDEN_BRIEF_FOR_RIDOYIE.md`. Review: `REVIEW_FINDINGS.md` (Fix-first).

---

## Narrative Design

### Theme
Deception, manufactured conflict, reconciliation. The temple shows that Sea vs River hatred was **engineered** so the Zora would not unite against Kydrog’s portal / prison schemes.

**First major lore-revelation dungeon** — maiden `$0135` (Ridoyie) delivers the schism; refuge `$0211–$0219` and `$1A6` homecoming support it.

### Story Beats (current Layout A)

1. Outside: Sea Zora `$1A4` blames River for taking the princess (the lie).
2. Enter `$028`; recruit **Zora Baby** follower; first water valves (`$027` / `$025`).
3. Reach `$046` with **zero small keys**; defeat **Pressure Warden**.
4. **River Protector** — Song of Healing → **Zora Mask**; Living Princess (`$0C5`) is alive.
5. Dive / revisit: submerged keys (`$038`, `$044`, …); Hookshot vault as needed.
6. Rotunda `$12A` chute → Main Drain `$12B` valve → **Blue Mail**.
7. Essence; **maiden `$0135`** schism reveal; exit.
8. Sea Zora `$1A6` homecoming (both home); Song of Storms → Falls extras.

### Key NPCs

| NPC | Role | Room(s) |
|-----|------|---------|
| Zora Baby | Follower; water switches; emotional spine | `$028`, valves, `$046` |
| Pressure Warden | Midboss gate | `$046` |
| River Protector | Mask donor after Healing | `$046` |
| Living Princess | Lives; reunion; no mask grant | `$046` |
| Refuge cast | River witness / Sea caretaker / water keeper | `$0105` |
| D4 Crystal Maiden | Schism + Storms tip | Post-essence |

---

## Layout A Grid

```
                Col4    Col5    Col6    Col7    Col8
Row 0:                          0x06   (legacy Arrghus arena — not crit-path)
Row 1:                          0x16            0x18
Row 2:                  0x25    0x26    0x27    0x28*
Row 3:          0x34    0x35    0x36    0x37    0x38
Row 4:          0x44    0x45    0x46

Expanded:  0x12A Rotunda  (stair from 0x28)  ↔  0x38 W0
           0x12B Main Drain (chute from 0x12A; Blue Mail)
```

`* = Entrance`. Kit set also includes `$10B` Falls cave (rupees after Layout A; Blue Mail moved to `$12B`).

### Critical path (keys)

Contract: `Tests/progression/d4_key_intent.json` (`d4_key_origin`).

```
$028 → $12A → $038 (see submerged key; cannot take without Mask)
     → … → $046 (0 keys) → Mask → $046 pot key
     → dive keys ($038 / $044 / …) → $12A chute → $12B Blue Mail
```

Reference pickup order (not exclusive): `$046` pot → `$037` chest → `$044` dive → `$038` dive → `$045` shelf.

---

## Signature mechanics

| System | Status |
|--------|--------|
| Baby water valves (`$025`/`$027`) | Shipped |
| Dive gates / submerged pots | Shipped + contracted |
| Rotunda / Main Drain (`D4Rotunda_Tick`) | Layout A; **flag-independent** (valve toggles Plug36 `$20`) |
| Living water System A currents `$038→$037→$036` | ASM ready; gated by **flag 0** until cold proof + OK |
| `$036` plug / drained stream | Private Wave-5: `36-drained.bin` + RoomStateTable + SelectObjects **wired** (flag-independent load path); cold proof pending; flag/live gated |
| `$037` inlet closed/open bins | Private Wave-5 Layout A regen; allowlist = L2 `0x5D` rails only |
| `$0034` Deep Drain | **Ruled out** (keep walkable water floor) |

---

## Room roles (Layout A jobs)

| Room | Job |
|------|-----|
| `$028` | Entrance; Baby recruit |
| `$12A` | Rotunda hub; post-mask chute |
| `$12B` | Main Drain; Blue Mail |
| `$038` | Moat; Mask-gated dive key; sluice (Wave 5) |
| `$037` | Spillway / map / peg combat; inlet states |
| `$036` | Hookshot big chest; currents / plug (Wave 5); path to `$046` |
| `$046` | Warden + Protector + Princess + first key pot |
| `$044`/`$045` | Under-deck dive / shelf key |
| `$025`/`$027` | Valve teaching rooms |
| `$026` | Statue / cistern connector |
| `$034`/`$035` | Pre–big-key / stair gauntlet |
| `$016`/`$018` | Upper gallery / stairwell |
| `$006` | Legacy boss shell — crystal path TBD; not Protector climax |
| `$0105` | Refuge / reconciliation NPCs |

---

## Open build work (max-quality push)

1. [x] Cold `.srm` proof on proto `$036` drained / `$037` closed → next `$038` sluice + `$044`/`$045` dive zones → flag=1 only with OK + images.  
2. Ridoyie `$0135` + `$1A6` / Baby lines.  
3. `$037` FireBlade PoD pacing.  
4. Expand Baby switches on critical path once water states play.  
5. Optional kit-first conspiracy props only after readable NPC reveal lands.

## Related

- `Docs/World/Dungeons/Dungeons.md`  
- `Tests/progression/d4_key_intent.json`  
- `Dungeons/d4_living_water.asm` / `d4_water_control.asm`  
- AFS `scratchpad/handoffs/d4_cohesion_maxq_2026-12-09/`

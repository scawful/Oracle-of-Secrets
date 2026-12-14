#!/usr/bin/env python3
"""Spawn every sprite ID next to Link and record OAM allocation tripwires (read-only).

For each (sprite ID, subtype) the sweep restores one settled overworld state,
clears the sprite table, loads the vanilla property bytes the game loads at
spawn (SpritePrep_LoadProperties $0DB818 / LoadPalette $0DB85C), puts COPIES
copies in init state ($08) around Link, and runs FRAMES frames with a fresh
tripwire monitor. The gauntlet shim's `oam_alloc_overrun` (a STA ($90/$92),Y
past the bytes $0DBB0A allocated at that base) and `oam_alloc_overlap` (two
allocations in one sprite frame overlapping) and the older `oam_overflow`
(past slot 127) are the checks; other tripwire names are recorded too.

    python3 Scripts/QA/oam_alloc_sweep.py --rom ROM --out sweep.json [--ids 00-F2] [--subtypes 0-7]

The ROM must pass rom_guard (LakeSnesRuntime checks it). Run shards in
parallel with --ids ranges and merge the JSON files.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

QA = Path(__file__).resolve().parent
sys.path.insert(0, str(QA))
import lakesnes_gauntlet as g  # noqa: E402
import scenarios as s  # noqa: E402
import tripwires as tw  # noqa: E402

# Vanilla property tables (bank $0D), indexed by sprite ID.
PROP_TABLES = {
    0x0E40: 0x0DB080,  # SpriteData_OAMHarm (low 5 bits: OAM slots - 1)
    0x0E50: 0x0DB173,  # SpriteData_Health
    0x0CD2: 0x0DB266,  # SpriteData_Bump
    0x0F60: 0x0DB44C,  # SpriteData_HitBox
    0x0BE0: 0x0DB632,  # SpriteData_PrizePack
    0x0CAA: 0x0DB725,  # SpriteData_Deflection
    0x0B6B: 0x0DB53F,  # SpriteData_TileInteraction (SprTileDie)
}
OAMPROP_TABLE = 0x0DB359  # SpriteData_OAMProp -> $0E60, low nibble -> $0F50
# SpritePrep_ResetProperties ($0DB871) clears these per-slot arrays.
RESET_ARRAYS = (
    0x0F00, 0x0E90, 0x0D50, 0x0D40, 0x0F80, 0x0D70, 0x0D60, 0x0F90, 0x0D80, 0x0DC0,
    0x0DE0, 0x0DF0, 0x0E00, 0x0E10, 0x0F10, 0x0EB0, 0x0EC0, 0x0ED0, 0x0EF0, 0x0E70,
    0x0F70, 0x0E50, 0x0EA0, 0x0F40, 0x0F30, 0x0D90, 0x0DA0, 0x0DB0, 0x0BB0, 0x0E80,
    0x0BA0, 0x0B89,
)
OFFSETS = ((24, 0), (-24, 8), (0, -32), (40, -24))
OAM_NAMES = (tw.TRIPWIRE_OAM_OVERFLOW, tw.TRIPWIRE_OAM_ALLOC_OVERRUN, tw.TRIPWIRE_OAM_ALLOC_OVERLAP)


def lorom_pc(snes: int) -> int:
    return ((snes & 0x7F0000) >> 1) | (snes & 0x7FFF)


def parse_range(text: str) -> list[int]:
    out: list[int] = []
    for part in text.split(","):
        if "-" in part:
            lo, hi = part.split("-")
            out.extend(range(int(lo, 16), int(hi, 16) + 1))
        elif part:
            out.append(int(part, 16))
    return out


def settle_state(rt: g.LakeSnesRuntime, hour: int) -> bytes:
    rt.boot_to_playable()
    rt.apply_writes([*s.DEFAULT_POST_INTRO_KALYXO, {"addr": g.WRAM_TIME_HOURS, "value": hour}])
    rt.load_overworld(0x00FE, 0x23)
    rt.step(30)
    return rt.save_state()


def spawn(rt: g.LakeSnesRuntime, rom: bytes, sprite_id: int, subtype: int, copies: int) -> None:
    for slot in range(16):
        rt.w8(g.WRAM_SPR_STATE + slot, 0)
    lx, ly = rt.u16(g.WRAM_LINK_X), rt.u16(g.WRAM_LINK_Y)
    floor = rt.u8(0x7E00EE)
    for slot in range(copies):
        dx, dy = OFFSETS[slot % len(OFFSETS)]
        for arr in RESET_ARRAYS:
            rt.w8(0x7E0000 + arr + slot, 0)
        for arr, table in PROP_TABLES.items():
            if table:
                rt.w8(0x7E0000 + arr + slot, rom[lorom_pc(table) + sprite_id])
        prop = rom[lorom_pc(OAMPROP_TABLE) + sprite_id]
        rt.w8(0x7E0E60 + slot, prop)
        rt.w8(0x7E0F50 + slot, prop & 0x0F)
        x, y = (lx + dx) & 0xFFFF, (ly + dy) & 0xFFFF
        rt.w8(g.WRAM_SPR_X + slot, x & 0xFF)
        rt.w8(g.WRAM_SPR_XH + slot, x >> 8)
        rt.w8(g.WRAM_SPR_Y + slot, y & 0xFF)
        rt.w8(g.WRAM_SPR_YH + slot, y >> 8)
        rt.w8(g.WRAM_SPR_TYPE + slot, sprite_id)
        rt.w8(g.WRAM_SPR_SUBTYPE + slot, subtype)
        rt.w8(0x7E0F20 + slot, floor)
        rt.w8(g.WRAM_SPR_STATE + slot, 0x08)


def run(rom_path: Path, ids: list[int], subtypes: list[int], frames: int, copies: int, hour: int) -> list[dict]:
    rom = rom_path.read_bytes()
    results: list[dict] = []
    with g.LakeSnesRuntime(rom, symbols=None, artifacts_dir=None, tripwires=None) as rt:
        base = settle_state(rt, hour)
        for sprite_id in ids:
            for sub in subtypes:
                rt.load_state(base)
                mon = tw.make_monitor(True, dump_dir=None)
                mon.config.save_screenshot = False
                mon.config.enable_oam_alloc_overrun = True
                rt.attach_tripwires(mon)
                spawn(rt, rom, sprite_id, sub, copies)
                # Link stands still (walking from the stand enters a door); the
                # copies sit inside SpriteDraw_AllocateOAMDeferToPlayer's range.
                live_frames = 0
                for _ in range(frames // 15):
                    if not rt.step(15):
                        break
                    if any(rt.u8(g.WRAM_SPR_STATE + sl) and rt.u8(g.WRAM_SPR_TYPE + sl) == sprite_id
                           for sl in range(16)):
                        live_frames += 15
                hit = mon.first_hit
                results.append({
                    "id": sprite_id, "subtype": sub, "live_frames": live_frames,
                    "e40": rom[lorom_pc(0x0DB080) + sprite_id],
                    "hit": hit.name if hit else None,
                    "reason": hit.reason if hit else None,
                    "details": hit.details if hit else None,
                    "kill_frame_overruns": mon.oam_kill_frame_count,
                    "absorb_shadow_overruns": mon.oam_absorb_shadow_count,
                })
                rt.attach_tripwires(None)
    return results


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--rom", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--ids", default="00-F2")
    ap.add_argument("--subtypes", default="0-7")
    ap.add_argument("--frames", type=int, default=150)
    ap.add_argument("--copies", type=int, default=3)
    ap.add_argument("--hour", type=int, default=12)
    args = ap.parse_args()
    t0 = time.time()
    results = run(args.rom, parse_range(args.ids), parse_range(args.subtypes), args.frames, args.copies, args.hour)
    args.out.write_text(json.dumps({"rom": str(args.rom), "results": results}, indent=1) + "\n")
    oam = [r for r in results if r["hit"] in OAM_NAMES]
    print(f"{len(results)} spawns in {time.time() - t0:.0f}s; OAM hits {len(oam)}; other hits "
          f"{sum(1 for r in results if r['hit'] and r['hit'] not in OAM_NAMES)}; vanilla kill-frame "
          f"writes counted {sum(r['kill_frame_overruns'] for r in results)}")
    for r in oam:
        print(f"  ${r['id']:02X}/{r['subtype']}: {r['reason']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

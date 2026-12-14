#!/usr/bin/env python3
"""Compiled 65816 LakeSNES tests for Korok, Wayward Villager, Twinrova & Dark Link
FastROM ($B0/$B1/$B2/$B4/$EB) dispatch, offscreen OAM wrap fixes, and hot-loop guards.

Environment variables:
  OOS_PERF_ROM / OOS_PERF_SYM   Candidate compiled ROM + WLA .sym
                                (defaults to Roms/oos168x.{sfc,sym}).
  OOS_CTRL_ROM / OOS_CTRL_SYM   Optional unmodified master control ROM + .sym
                                for apples-to-apples master-cycle speedup and
                                bit-exact onscreen OAM parity checks.
"""
from __future__ import annotations

import os
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_sprite_perf_audit import (  # noqa: E402
    CycleSnesHarness,
    get_lakesnes_lib,
    parse_wla_symbols,
    read_oam_slots,
)

ROOT = Path(__file__).resolve().parents[1]

SPR_STATE  = 0x0DD0
SPR_ACTION = 0x0D80
SPR_FRAME  = 0x0D90
SPR_GFX    = 0x0DC0
SPR_SUB    = 0x0E30
SPR_X      = 0x0D10
SPR_XH     = 0x0D30
SPR_Y      = 0x0D00
SPR_YH     = 0x0D20
SPR_TIMERA = 0x0DF0
SPR_TIMERD = 0x0EE0
SPR_MISCA  = 0x0DA0
SPR_MISCB  = 0x0DB0
SPR_MISCC  = 0x0DE0
SPR_MISCD  = 0x0E90
SPR_PROPS0 = 0x0E40
SPR_PROPS1 = 0x0F50
SPR_HEALTH = 0x0E50
SPR_HEIGHT = 0x0F70
SPR_ID     = 0x0E20


class FastRomCycleSnesHarness(CycleSnesHarness):
    """CycleSnesHarness with SNES MEMSEL FastROM ($420D=$01, Core/fastrom_boot.asm:18)
    and optional PC-hit counting for hot-call regression checks."""

    def __init__(self, lib, rom: bytes, labels: dict[str, int], watch_addrs: set[int] | None = None):
        super().__init__(lib, rom, labels)
        self.watch_addrs = watch_addrs or set()
        self.watch_hits: dict[int, int] = {a: 0 for a in self.watch_addrs}

    @staticmethod
    def _access_mc(a: int) -> int:
        bank = (a >> 16) & 0xFF
        lo = a & 0xFFFF
        if (bank < 0x40 or (0x80 <= bank < 0xC0)) and lo < 0x8000:
            if lo < 0x2000 or lo >= 0x6000:
                return 8
            if lo < 0x4000 or lo >= 0x4200:
                return 6
            return 12
        # MEMSEL ($420D = $01): upper half of $80-$BF and all of $C0-$FF run at 6 mc (3.58 MHz).
        if (0x80 <= bank < 0xC0 and lo >= 0x8000) or bank >= 0xC0:
            return 6
        return 8

    def _read_bus(self, a: int) -> int:
        if self.watch_addrs and a in self.watch_hits:
            self.watch_hits[a] += 1
        return super()._read_bus(a)


def _lorom_pc(addr: int) -> int:
    return ((addr >> 16) & 0x7F) * 0x8000 + (addr & 0x7FFF)


def _load_rom_and_syms(env_rom: str, env_sym: str, default_rom: Path | None) -> tuple[bytes, dict[str, int]] | None:
    rom_str = os.environ.get(env_rom)
    if rom_str:
        rom_path = Path(rom_str)
    elif default_rom is not None:
        rom_path = default_rom
    else:
        return None
    sym_str = os.environ.get(env_sym)
    sym_path = Path(sym_str) if sym_str else rom_path.with_suffix(".sym")
    if not rom_path.is_file() or not sym_path.is_file():
        return None
    return rom_path.read_bytes(), parse_wla_symbols(sym_path)


def _make_fx(
    lib,
    rom: bytes,
    syms: dict[str, int],
    *,
    indoor: bool = False,
    watch_addrs: set[int] | None = None,
) -> FastRomCycleSnesHarness:
    fx = FastRomCycleSnesHarness(lib, rom, syms, watch_addrs=watch_addrs)
    fx.put(0x0010, 0x07 if indoor else 0x09)
    fx.put(0x0011, 0x00)
    fx.put(0x001B, 0x01 if indoor else 0x00)
    fx.put(0x001A, 0x10)
    fx.put16(0x00E2, 0x0400)
    fx.put16(0x00E8, 0x0400)
    fx.put16(0x0022, 0x0478)
    fx.put16(0x0020, 0x0478)
    fx.put16(0x0090, 0x0800)
    fx.put16(0x0092, 0x0A20)
    fx.put(0x0B89, 0x00)
    return fx


def _init_sprite(
    fx: CycleSnesHarness,
    slot: int,
    *,
    spr_id: int,
    x: int,
    y: int,
    subtype: int = 0,
    action: int = 0,
    frame: int = 0,
    health: int = 0x5A,
    props0: int = 0x10,
    props1: int = 0x00,
    timer_a: int = 0x40,
    misc_a: int = 0,
) -> None:
    fx.put(0x0FA0, slot)
    fx.put(SPR_STATE + slot, 0x09)
    fx.put(SPR_ID + slot, spr_id)
    fx.put(SPR_SUB + slot, subtype)
    fx.put(SPR_ACTION + slot, action)
    fx.put(SPR_FRAME + slot, frame)
    fx.put(SPR_GFX + slot, 0x00)
    fx.put(SPR_X + slot, x & 0xFF)
    fx.put(SPR_XH + slot, (x >> 8) & 0xFF)
    fx.put(SPR_Y + slot, y & 0xFF)
    fx.put(SPR_YH + slot, (y >> 8) & 0xFF)
    fx.put(SPR_HEALTH + slot, health)
    fx.put(SPR_HEIGHT + slot, 0x00)
    fx.put(SPR_PROPS0 + slot, props0)
    fx.put(SPR_PROPS1 + slot, props1)
    fx.put(SPR_TIMERA + slot, timer_a)
    fx.put(SPR_MISCA + slot, misc_a)
    fx.put(SPR_MISCC + slot, 0x00)
    fx.put(SPR_MISCD + slot, 0x00)
    fx.put16(0x0FD8, x)
    fx.put16(0x0FDA, y)


class BossNpcFastRomPerfTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.lib = get_lakesnes_lib()
        loaded = _load_rom_and_syms("OOS_PERF_ROM", "OOS_PERF_SYM", ROOT / "Roms" / "oos168x.sfc")
        if loaded is None:
            raise unittest.SkipTest("OOS_PERF_ROM / Roms/oos168x.sfc unavailable")
        cls.rom, cls.syms = loaded
        ctrl = _load_rom_and_syms("OOS_CTRL_ROM", "OOS_CTRL_SYM", None)
        cls.ctrl_rom, cls.ctrl_syms = ctrl if ctrl is not None else (None, None)

    def test_01_fastrom_entry_trampolines(self) -> None:
        """All 7 hot entrypoints jump directly into their FastROM mirror ($B0/$B1/$B2/$B4/$EB)."""
        cases = (
            ("Sprite_Korok_Long", 0, 0xB0),
            ("Sprite_WaywardVillager_Long", 0, 0xB4),
            ("WaywardNpc_EnsureAndDrawMalon", 0, 0xB4),
            ("WaywardNpc_EnsureAndDrawElder", 0, 0xB4),
            ("Sprite_WaywardVillager_Main_Long", 0, 0xEB),
            ("Sprite_Twinrova_Long", 0, 0xB2),
        )
        for name, offset, expected_bank in cases:
            addr = self.syms[name]
            pc = _lorom_pc(addr) + offset
            self.assertEqual(
                self.rom[pc], 0x5C,
                f"{name} at ${addr:06X}+{offset} must emit JML ($5C) to FastROM",
            )
            target_bank = self.rom[pc + 3]
            self.assertEqual(
                target_bank, expected_bank,
                f"{name} FastROM target bank ${target_bank:02X} != ${expected_bank:02X}",
            )

        # Sprite_DarkLink_Long begins with %BossLong_DefeatedRemnant() before JML .fast_entry|$800000.
        dl_pc = _lorom_pc(self.syms["Sprite_DarkLink_Long"])
        window = self.rom[dl_pc:dl_pc + 32]
        found_b1 = any(
            window[i] == 0x5C and window[i + 3] == 0xB1
            for i in range(len(window) - 3)
        )
        self.assertTrue(found_b1, "Sprite_DarkLink_Long must JML into FastROM Bank $B1")

    def test_02_twinrova_offscreen_oam_cull(self) -> None:
        """Offscreen Twinrova (Main, Mirror Mirage, Fire/Ice Prisms) must leave OAM untouched."""
        for subtype in (0x00, 0x01, 0x02, 0x03):
            fx = _make_fx(self.lib, self.rom, self.syms, indoor=True)
            for off in range(64):
                fx.put(0x0800 + off, 0xF0)
            _init_sprite(
                fx, slot=2, spr_id=0xA3, x=0x05A0, y=0x0478,
                subtype=subtype, action=0x01, frame=0x00, props0=0x18,
            )
            fx.run_jsl(self.syms["Sprite_Twinrova_Long"], a=0, x=2, y=0, db=0x00, mf=True, xf=True)
            self.assertEqual(
                bytes(fx.ram[0x0800:0x0840]), b"\xF0" * 64,
                f"Offscreen Twinrova sub={subtype:#04x} emitted OAM or phantom shadow",
            )

    def test_03_dark_link_offscreen_oam_cull(self) -> None:
        """Offscreen Dark Link (normal draw & sword-attack draw) must leave OAM untouched."""
        for action in (0x00, 0x01, 0x09):
            fx = _make_fx(self.lib, self.rom, self.syms, indoor=True)
            for off in range(64):
                fx.put(0x0800 + off, 0xF0)
            _init_sprite(
                fx, slot=3, spr_id=0xD1, x=0x05A0, y=0x0478,
                subtype=0x00, action=action, frame=0x00, health=0x50, props0=0x18,
            )
            fx.run_jsl(self.syms["Sprite_DarkLink_Long"], a=0, x=3, y=0, db=0x00, mf=True, xf=True)
            self.assertEqual(
                bytes(fx.ram[0x0800:0x0840]), b"\xF0" * 64,
                f"Offscreen Dark Link action={action:#04x} emitted OAM or phantom shadow",
            )

    def test_04_korok_idle_proximity_behavior_parity(self) -> None:
        """Unmasked Makar/Hollo skip GetDistance8bit_Long while running idle flavor; Rown & Deku radar preserved."""
        dist_addr = self.syms["GetDistance8bit_Long"]
        # 1. Unmasked Makar (sub=0) near Link -> skips GetDistance8bit_Long (0 hits), SprMiscD=0, idle flavor sets frame 1 on $1A=$10.
        fx = _make_fx(self.lib, self.rom, self.syms, indoor=False, watch_addrs={dist_addr})
        fx.put(0x008A, 0x81)
        fx.put(0x0AA5, 0x01)
        fx.put(0x02B2, 0x00)
        fx.put(0x001A, 0x10)
        _init_sprite(fx, slot=1, spr_id=0xF1, x=0x0480, y=0x0478, subtype=0x00, misc_a=0xB0)
        fx.run_jsl(self.syms["Sprite_Korok_Long"], a=0, x=1, y=0, db=0x00, mf=True, xf=True)
        self.assertEqual(fx.watch_hits[dist_addr], 0, "Unmasked Makar must skip GetDistance8bit_Long")
        self.assertEqual(fx.ram[SPR_MISCD + 1], 0x00)
        self.assertEqual(fx.ram[SPR_FRAME + 1], 0x01)

        # 2. Unmasked Shy Rown (sub=2) within $30px right of Link -> calls GetDistance8bit_Long, turns left (frame $06).
        fx2 = _make_fx(self.lib, self.rom, self.syms, indoor=False, watch_addrs={dist_addr})
        fx2.put(0x008A, 0x81)
        fx2.put(0x0AA5, 0x01)
        fx2.put(0x02B2, 0x00)
        _init_sprite(fx2, slot=2, spr_id=0xF1, x=0x0490, y=0x0478, subtype=0x02, misc_a=0x70)
        fx2.run_jsl(self.syms["Sprite_Korok_Long"], a=0, x=2, y=0, db=0x00, mf=True, xf=True)
        self.assertEqual(fx2.watch_hits[dist_addr], 1, "Shy Rown must still measure proximity")
        self.assertEqual(fx2.ram[SPR_MISCD + 2], 0x00)
        self.assertEqual(fx2.ram[SPR_FRAME + 2], 0x06)

        # 3. Deku-Masked Link ($02B2=1) within $60px of unfound SW $81 Cove Korok -> calls distance, SprMiscD=1 excited!
        fx3 = _make_fx(self.lib, self.rom, self.syms, indoor=False, watch_addrs={dist_addr})
        fx3.put(0x008A, 0x81)
        fx3.put(0x0AA5, 0x01)
        fx3.put(0x02B2, 0x01)
        fx3.put(0x7EF43C, 0x00)  # unfound
        _init_sprite(fx3, slot=3, spr_id=0xF1, x=0x04B0, y=0x0478, subtype=0x00, misc_a=0xB0)
        fx3.run_jsl(self.syms["Sprite_Korok_Long"], a=0, x=3, y=0, db=0x00, mf=True, xf=True)
        self.assertEqual(fx3.watch_hits[dist_addr], 1, "Deku-Masked radar must still measure proximity")
        self.assertEqual(fx3.ram[SPR_MISCD + 3], 0x01)

    def test_05_master_cycle_speedup_and_onscreen_oam_parity(self) -> None:
        """Compare candidate vs unmodified master control (OOS_CTRL_ROM) for speedup & OAM parity."""
        if self.ctrl_rom is None or self.ctrl_syms is None:
            self.skipTest("OOS_CTRL_ROM not set (control comparison optional)")

        def bench_korok_5x(rom: bytes, syms: dict[str, int]) -> tuple[int, list]:
            total_mc = 0
            oams = []
            # Exact SW $81 5-Korok mix: 2 Makar, 2 Hollo, 1 Rown
            subs = [(0, 0xB0), (1, 0x10), (2, 0x70), (1, 0x80), (0, 0x30)]
            for idx, (sub, xlow) in enumerate(subs):
                fx = _make_fx(self.lib, rom, syms, indoor=False)
                fx.put(0x008A, 0x81)
                fx.put(0x0AA5, 0x01)
                fx.put(0x02B2, 0x00)
                _init_sprite(fx, slot=idx, spr_id=0xF1, x=0x0460 + idx * 16, y=0x0478, subtype=sub, misc_a=xlow, props0=0x0C)
                total_mc += fx.run_jsl(syms["Sprite_Korok_Long"], a=0, x=idx, y=0, db=0x00, mf=True, xf=True)
                oams.append(read_oam_slots(fx, 3))
            return total_mc, oams

        def bench_wayward(rom: bytes, syms: dict[str, int]) -> tuple[int, list]:
            total_mc = 0
            oams = []
            # Subtypes: MilkCart(0), MalonMarket(1), PackPeddler(2), Wave2Villager(6)
            for idx, (sub, pack, slots) in enumerate([(0, 0, 10), (1, 0, 4), (2, 0, 4), (6, 1, 4)]):
                fx = _make_fx(self.lib, rom, syms, indoor=False)
                fx.put(0x7F57EA, 0x01)
                fx.put(0x7F57F1, pack)
                _init_sprite(fx, slot=idx, spr_id=0x30, x=0x0470, y=0x0478, subtype=sub, props0=slots * 4)
                total_mc += fx.run_jsl(syms["Sprite_WaywardVillager_Long"], a=0, x=idx, y=0, db=0x00, mf=True, xf=True)
                oams.append(read_oam_slots(fx, slots))
            return total_mc, oams

        def bench_twinrova(rom: bytes, syms: dict[str, int]) -> tuple[int, list]:
            total_mc = 0
            oams = []
            for idx, (sub, frame, slots) in enumerate([(0, 7, 6), (1, 0, 4), (2, 0, 1), (3, 0, 1)]):
                fx = _make_fx(self.lib, rom, syms, indoor=True)
                _init_sprite(fx, slot=idx, spr_id=0xA3, x=0x0478, y=0x0478, subtype=sub, action=0x01, frame=frame, props0=slots * 4)
                total_mc += fx.run_jsl(syms["Sprite_Twinrova_Long"], a=0, x=idx, y=0, db=0x00, mf=True, xf=True)
                oams.append(read_oam_slots(fx, slots))
            return total_mc, oams

        def bench_dark_link(rom: bytes, syms: dict[str, int]) -> tuple[int, list]:
            total_mc = 0
            oams = []
            for idx, action in enumerate((0x00, 0x01)):
                fx = _make_fx(self.lib, rom, syms, indoor=True)
                _init_sprite(fx, slot=idx, spr_id=0xD1, x=0x0478, y=0x0478, subtype=0x00, action=action, frame=0x00, health=0x50, props0=0x10)
                total_mc += fx.run_jsl(syms["Sprite_DarkLink_Long"], a=0, x=idx, y=0, db=0x00, mf=True, xf=True)
                oams.append(read_oam_slots(fx, 4))
            return total_mc, oams

        results = []
        for label, fn in (
            ("Korok 5x (SW $81)", bench_korok_5x),
            ("Wayward 4x Hub", bench_wayward),
            ("Twinrova+Mirage+Prisms", bench_twinrova),
            ("DarkLink Norm+Sword", bench_dark_link),
        ):
            ctrl_mc, ctrl_oam = fn(self.ctrl_rom, self.ctrl_syms)
            cand_mc, cand_oam = fn(self.rom, self.syms)
            self.assertEqual(cand_oam, ctrl_oam, f"{label} onscreen OAM must be bit-identical!")
            self.assertLess(cand_mc, ctrl_mc, f"{label} expected speedup: {ctrl_mc} -> {cand_mc} mc")
            saved = ctrl_mc - cand_mc
            pct = 100.0 * saved / ctrl_mc
            results.append(f"{label}: {ctrl_mc} -> {cand_mc} mc (-{saved} mc / -{pct:.1f}%)")

        print("\n[BENCHMARKS vs master control]\n  " + "\n  ".join(results))


if __name__ == "__main__":
    unittest.main(verbosity=2)

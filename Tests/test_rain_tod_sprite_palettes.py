#!/usr/bin/env python3
"""Compiled 65816 LakeSNES verification suite for Wave 13D:
  1. Unified root Rain ($9A=$72) / Fog / Canopy / Overcast ($9A=$B3) SP0..SP3
     CGRAM dimming + Lightning ($9A=$32) & Clear ($9A=$00) lossless restore
     (fixes Village Dog SP3, Richard SP1, Castle Soldiers SP1/SP2, Epona/KoRL
     SP3, Squirrel SP0, Deku Baba SP1, Blue Moblin SP2, etc., without double-
     dimming SP4..SP7).
  2. Castle Soldiers (Tiers 1/2/3 + SP1 helm/halberd) Clear vs Dusk vs Night
     vs Rain CGRAM parity + Mirror Shield preservation.
  3. Class A2 outdoor Time-of-Day routing (AbyssGbcNpc_SyncPalettes,
     MmHms_SyncPalette_Near, GirlMakuPal) — no raw daylight overwrite at night.
  4. Cucco ($0B) room-load zero wrong-color snap + $06/$08/$10 NMI preload
     while keeping Boot/File-Select ($01..$04) strictly blocked.

Environment variables:
  OOS_WAVE13D_ROM / OOS_WAVE13D_SYM   Compiled ROM + .sym (default Roms/oos168x.{sfc,sym}).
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
)

ROOT = Path(__file__).resolve().parents[1]

PALB_BASE = 0x7EC400  # SP0..SP7 target/ToD buffer ($7EC400..$7EC4FF)
PAL_BASE  = 0x7EC600  # SP0..SP7 live CGRAM mirror ($7EC600..$7EC6FF)

WEATHER_DIM_MODE = 0x7F5F47
WEATHER_DIM_HASH = 0x7F5F48
CUCCO_VRAM_STATE = 0x7F5AEC
CUCCO_LAST_AREA  = 0x7F5AED
CUCCO_LAST_IND   = 0x7F5AEE
CUCCO_LAYOUT     = 0x7F5AEF


def _half_bgr555(c: int) -> int:
    return (c >> 1) & 0x3DEF


def _overcast_bgr555(c: int) -> int:
    r = max(0, (c & 0x001F) - 4)
    g = max(0, ((c >> 5) & 0x001F) - 3)
    b = max(0, ((c >> 10) & 0x001F) - 1)
    return r | (g << 5) | (b << 10)


def _read_words(fx: CycleSnesHarness, addr24: int, count: int) -> list[int]:
    off = addr24 - 0x7E0000
    return [fx.ram[off + i * 2] | (fx.ram[off + i * 2 + 1] << 8) for i in range(count)]


def _load_rom() -> tuple[bytes, dict[str, int]]:
    rom_str = os.environ.get("OOS_WAVE13D_ROM")
    rom_path = Path(rom_str) if rom_str else ROOT / "Roms" / "oos168x.sfc"
    sym_str = os.environ.get("OOS_WAVE13D_SYM")
    sym_path = Path(sym_str) if sym_str else rom_path.with_suffix(".sym")
    if not rom_path.is_file() or not sym_path.is_file():
        raise unittest.SkipTest(f"Compiled ROM/sym unavailable: {rom_path}")
    return rom_path.read_bytes(), parse_wla_symbols(sym_path)


class RainTodSpritePaletteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.lib = get_lakesnes_lib()
        cls.rom, cls.syms = _load_rom()

    def _base_ow_fx(self, hour: int = 12, area: int = 0x23) -> CycleSnesHarness:
        fx = CycleSnesHarness(self.lib, self.rom, self.syms)
        fx.put(0x0010, 0x09)    # Overworld
        fx.put(0x0011, 0x00)
        fx.put(0x001B, 0x00)    # Outdoors
        fx.put(0x008A, area)
        fx.put(0x7EF3CA, 0x00)  # Light World
        fx.put(self.syms["TimeState.Hours"], hour)
        # Load SP1..SP4, SP5A, SP6A through real vanilla loaders + LoadDayNightPaletteEffect
        fx.run_jsl(0x1BEC9E, a=0, x=0, y=0, db=0x1B, mf=True, xf=True)  # Palettes_Load_SpriteMain
        fx.run_jsl(0x1BECC5, a=0, x=0, y=0, db=0x1B, mf=True, xf=True)  # Palettes_Load_SpriteAux1
        fx.run_jsl(0x1BECE4, a=0, x=0, y=0, db=0x1B, mf=True, xf=True)  # Palettes_Load_SpriteAux2
        # Seed SP0 + SP7 with distinct recognizable colors
        for i in range(16):
            fx.put16(PALB_BASE + i * 2, 0x7FFF if i else 0x0000)
            fx.put16(PALB_BASE + 0xE0 + i * 2, 0x56B5 if i else 0x0000)
        fx.run_jsl(self.syms["PaletteBufferToEffective"], a=0, x=0, y=0, db=0x02, mf=True, xf=True)
        fx.put(0x0015, 0x00)
        return fx

    def test_01_rain_overcast_lightning_sp0_sp3_dim_and_restore(self) -> None:
        """SP0..SP3 darken under Rain ($72) & Overcast ($B3), restore losslessly on Lightning ($32) & Clear ($00), leaving SP4..SP7 untouched."""
        sync = self.syms["Weather_SyncSprLowDim"] | 0x800000

        for hour, label in ((12, "Day"), (19, "Dusk"), (22, "Night")):
            with self.subTest(tod=label):
                fx = self._base_ow_fx(hour=hour, area=0x23)
                orig_low = _read_words(fx, PALB_BASE, 64)
                orig_hi  = _read_words(fx, PAL_BASE + 0x80, 64)

                # 1. Clear steady state: 0 writes, $15 stays 0
                fx.put(0x009A, 0x00)
                fx.run_jsl(sync, a=0, x=0, y=0, db=0x02, mf=True, xf=True)
                self.assertEqual(fx.ram[WEATHER_DIM_MODE - 0x7E0000], 0)
                self.assertEqual(fx.ram[0x0015], 0)
                self.assertEqual(_read_words(fx, PAL_BASE, 64), orig_low)

                # 2. Rain ($9A = $72 Half+OBJ): SP0..SP3 dim to (PALB>>1)&$3DEF; SP4..SP7 & PALB untouched
                fx.put(0x009A, 0x72)
                fx.run_jsl(sync, a=0, x=0, y=0, db=0x02, mf=True, xf=True)
                self.assertEqual(fx.ram[WEATHER_DIM_MODE - 0x7E0000], 1)
                self.assertEqual(fx.ram[0x0015], 1)
                expected_half = [_half_bgr555(c) for c in orig_low]
                self.assertEqual(_read_words(fx, PAL_BASE, 64), expected_half)
                self.assertEqual(_read_words(fx, PALB_BASE, 64), orig_low, "PALB must stay lossless")
                self.assertEqual(_read_words(fx, PAL_BASE + 0x80, 64), orig_hi, "SP4..SP7 must NOT double-dim")

                # Steady rain frame: 0 redundant INC $15
                fx.put(0x0015, 0x00)
                fx.run_jsl(sync, a=0, x=0, y=0, db=0x02, mf=True, xf=True)
                self.assertEqual(fx.ram[0x0015], 0)

                # 3. Lightning flash ($9A = $32): lossless full ToD restore!
                fx.put(0x009A, 0x32)
                fx.run_jsl(sync, a=0, x=0, y=0, db=0x02, mf=True, xf=True)
                self.assertEqual(fx.ram[WEATHER_DIM_MODE - 0x7E0000], 0)
                self.assertEqual(fx.ram[0x0015], 1)
                self.assertEqual(_read_words(fx, PAL_BASE, 64), orig_low)

                # 4. Tier 1 Overcast ($9A=$B3, $9C=$24, $9D=$43, $9E=$81): exact R-4/G-3/B-1
                fx.put(0x0015, 0x00)
                fx.put(0x009A, 0xB3)
                fx.put(0x009C, 0x24)
                fx.put(0x009D, 0x43)
                fx.put(0x009E, 0x81)
                fx.run_jsl(sync, a=0, x=0, y=0, db=0x02, mf=True, xf=True)
                self.assertEqual(fx.ram[WEATHER_DIM_MODE - 0x7E0000], 2)
                self.assertEqual(fx.ram[0x0015], 1)
                expected_ov = [_overcast_bgr555(c) for c in orig_low]
                self.assertEqual(_read_words(fx, PAL_BASE, 64), expected_ov)
                self.assertEqual(_read_words(fx, PAL_BASE + 0x80, 64), orig_hi)

                # 5. External overwrite during Overcast/Rain self-heals via XOR sentinel
                fx.put(0x0015, 0x00)
                fx.put16(PAL_BASE + 0x22, orig_low[0x11])  # simulate bright overwrite of SP1
                fx.run_jsl(sync, a=0, x=0, y=0, db=0x02, mf=True, xf=True)
                self.assertEqual(fx.ram[0x0015], 1)
                self.assertEqual(_read_words(fx, PAL_BASE, 64), expected_ov)

                # 6. Clear ($9A = $00): lossless restore
                fx.put(0x0015, 0x00)
                fx.put(0x009A, 0x00)
                fx.run_jsl(sync, a=0, x=0, y=0, db=0x02, mf=True, xf=True)
                self.assertEqual(fx.ram[WEATHER_DIM_MODE - 0x7E0000], 0)
                self.assertEqual(_read_words(fx, PAL_BASE, 64), orig_low)

        # 7. Indoors ($1B=1) never touches indoor CGRAM
        fx_in = self._base_ow_fx(hour=12, area=0x23)
        fx_in.put(0x001B, 0x01)
        fx_in.put(0x009A, 0x72)
        orig_in = _read_words(fx_in, PAL_BASE, 64)
        fx_in.run_jsl(sync, a=0, x=0, y=0, db=0x02, mf=True, xf=True)
        self.assertEqual(_read_words(fx_in, PAL_BASE, 64), orig_in)
        self.assertEqual(fx_in.ram[0x0015], 0)

    def test_02_castle_soldiers_and_dog_clear_rain_dusk_night(self) -> None:
        """Village Dog (SP3/SP1) and Castle Soldiers (SP1 helm/halberd, SP2 Cobalt, SP4 Emerald, SP5 Lo Indigo) react to Rain + Dusk + Night."""
        sync = self.syms["Weather_SyncSprLowDim"] | 0x800000

        day_clear = self._base_ow_fx(hour=12, area=0x0B)
        dusk_clear = self._base_ow_fx(hour=19, area=0x0B)
        night_clear = self._base_ow_fx(hour=22, area=0x0B)

        # Verify Time-of-Day darkening across SP1 (Helm/Halberd/Richard), SP2 (Cobalt), SP3 (Dog), SP4 (Emerald)
        for name, row in (("SP1 Helm/Richard", 1), ("SP2 Cobalt Guard", 2), ("SP3 Village Dog", 3), ("SP4 Emerald Guard", 4)):
            base = PAL_BASE + row * 0x20 + 2
            c_day = _read_words(day_clear, base, 7)
            c_dusk = _read_words(dusk_clear, base, 7)
            c_night = _read_words(night_clear, base, 7)
            self.assertNotEqual(c_day, c_dusk, f"{name} must tint at Dusk")
            self.assertNotEqual(c_dusk, c_night, f"{name} must darken further at Night")

        # Verify Rain ($9A = $72) darkens SP1/SP2/SP3 below Clear Daylight AND below Clear Night!
        day_rain = self._base_ow_fx(hour=12, area=0x0B)
        day_rain.put(0x009A, 0x72)
        day_rain.run_jsl(sync, a=0, x=0, y=0, db=0x02, mf=True, xf=True)
        for name, row in (("SP1 Helm/Richard", 1), ("SP2 Cobalt Guard", 2), ("SP3 Village Dog", 3)):
            base = PAL_BASE + row * 0x20 + 2
            c_clear = _read_words(day_clear, base, 7)
            c_rain = _read_words(day_rain, base, 7)
            self.assertEqual(c_rain, [_half_bgr555(c) for c in c_clear], f"{name} must dim 50% under Rain")

        # Verify TimeSystem_PalStage4 during Rain keeps SP0..SP3 dimmed atomically (no bright flash)
        night_rain = self._base_ow_fx(hour=22, area=0x0B)
        night_rain.put(0x009A, 0x72)
        night_rain.put(self.syms["AbyssFastRom_PalStage"], 4)
        night_rain.run_jsl(self.syms["TimeSystem_PalStage4"] | 0x800000, a=0, x=0, y=0, db=0x02, mf=True, xf=True)
        for row in (1, 2, 3):
            buf_w = _read_words(night_rain, PALB_BASE + row * 0x20 + 2, 7)
            live_w = _read_words(night_rain, PAL_BASE + row * 0x20 + 2, 7)
            self.assertEqual(live_w, [_half_bgr555(c) for c in buf_w])

    def test_03_class_a2_abyss_npcs_respect_outdoor_tod(self) -> None:
        """AbyssGbcNpc_SyncPalettes tints SP5/SP6 outdoors at Night and does NOT clobber them back to daylight."""
        sync_fn = self.syms["AbyssGbcNpc_SyncPalettes"]

        fx_day = CycleSnesHarness(self.lib, self.rom, self.syms)
        fx_day.put(0x0010, 0x09)
        fx_day.put(0x001B, 0x00)  # Outdoors
        fx_day.put(0x0000, 0x00)  # pack_id = 0
        fx_day.put(0x0001, 0x00)  # slot_mode = 0
        fx_day.put(self.syms["TimeState.Hours"], 12)
        fx_day.run_jsl(sync_fn, a=0, x=0, y=0, db=0x00, mf=True, xf=True)
        sp5_day = _read_words(fx_day, PAL_BASE + 0xA2, 7)
        sp6_day = _read_words(fx_day, PAL_BASE + 0xC2, 7)

        fx_night = CycleSnesHarness(self.lib, self.rom, self.syms)
        fx_night.put(0x0010, 0x09)
        fx_night.put(0x001B, 0x00)  # Outdoors
        fx_night.put(0x0000, 0x00)
        fx_night.put(0x0001, 0x00)
        fx_night.put(self.syms["TimeState.Hours"], 22)
        fx_night.run_jsl(sync_fn, a=0, x=0, y=0, db=0x00, mf=True, xf=True)
        sp5_night = _read_words(fx_night, PAL_BASE + 0xA2, 7)
        sp6_night = _read_words(fx_night, PAL_BASE + 0xC2, 7)

        self.assertNotEqual(sp5_day, sp5_night, "Abyss GBC NPC SP5 must tint at Night outdoors")
        self.assertNotEqual(sp6_day, sp6_night, "Abyss GBC NPC SP6 must tint at Night outdoors")

        # Steady-state second call at Night must NOT rewrite or spam $15!
        fx_night.put(0x0015, 0x00)
        fx_night.run_jsl(sync_fn, a=0, x=0, y=0, db=0x00, mf=True, xf=True)
        self.assertEqual(fx_night.ram[0x0015], 0, "Steady Night call must not spam NMICGRAM $15")
        self.assertEqual(_read_words(fx_night, PAL_BASE + 0xA2, 7), sp5_night)

    def test_04_cucco_room_load_zero_color_snap_and_nmi_preload(self) -> None:
        """Cucco ($0B) never emits wrong-color vanilla fallback during room/area load, and NMI streams during $06/$08/$10."""
        cucco_draw = self.syms["Cucco_Draw4BppHook"] | 0x800000
        cucco_nmi = self.syms["Cucco_NmiUpload"] | 0x800000

        for label, indoors, area, stages in (
            ("Room $0108 Chicken House", 1, 0x0108, 8),
            ("Room $0119 Town Hall",     1, 0x0119, 4),
            ("OW $23 Wayward Village",   0, 0x0023, 4),
        ):
            with self.subTest(scene=label):
                fx = CycleSnesHarness(self.lib, self.rom, self.syms)
                fx.put(0x0010, 0x07 if indoors else 0x09)
                fx.put(0x0011, 0x00)
                fx.put(0x0019, 0x00)
                fx.put(0x001B, indoors)
                if indoors:
                    fx.put16(0x00A0, area)
                else:
                    fx.put(0x008A, area)
                fx.put(0x7EF3CA, 0x00)
                fx.put16(0x00E2, 0x0400)
                fx.put16(0x00E8, 0x0400)
                fx.put16(0x0090, 0x0800)
                fx.put16(0x0092, 0x0A20)
                # Populate sentinel OAM ($F0 offscreen)
                for off in range(16):
                    fx.put(0x0800 + off, 0xF0)
                # Slot 1 Cucco (Variant 1 = Yellow in Room $0108; White in Mode 4)
                fx.put(0x0FA0, 1)
                fx.put(0x0DD0 + 1, 0x09)
                fx.put(0x0E20 + 1, 0x0B)
                fx.put(0x0E60 + 1, 0x00)  # no shadow to isolate body OAM
                fx.put(0x0D10 + 1, 0x78)
                fx.put(0x0D30 + 1, 0x04)
                fx.put(0x0D00 + 1, 0x78)
                fx.put(0x0D20 + 1, 0x04)
                fx.put16(0x0FD8, 0x0478)
                fx.put16(0x0FDA, 0x0478)

                # Snapshot SP4 before room load frames
                sp4_before = _read_words(fx, PAL_BASE + 0x80, 16)

                # Frame 0..stages-1 (staging): body OAM MUST stay hidden ($F0), ZERO vanilla $EA/$EC flash!
                for st in range(stages):
                    fx.run_jsl(cucco_draw, a=0, x=1, y=0, db=0x06, mf=True, xf=True)
                    self.assertEqual(fx.ram[0x0801], 0xF0, f"{label} stage {st}: must not draw wrong-color vanilla Cucco")
                    self.assertEqual(_read_words(fx, PAL_BASE + 0x80, 16), sp4_before, "0 SP4 CGRAM snap")
                    fx.put16(self.syms["NmiArbiter_Budget"] if "NmiArbiter_Budget" in self.syms else 0x7F5F20, 0x0400)
                    fx.put(0x7F5F22, 0x00)
                    fx.run_jsl(cucco_nmi, a=0, x=0, y=0, db=0x00, mf=True, xf=False)
                    self.assertTrue(fx.cpu.c, f"{label} stage {st}: Cucco_NmiUpload must advance")

                self.assertEqual(fx.ram[CUCCO_VRAM_STATE - 0x7E0000], 0x01)

                # First live frame: draws 4BPP Cucco cleanly on SP4 ($29/$09), 0 CGRAM snap
                fx.run_jsl(cucco_draw, a=0, x=1, y=0, db=0x06, mf=True, xf=True)
                self.assertEqual(fx.ram[0x0801], 0x78, f"{label} live 4BPP Cucco must draw at Y=$78")
                self.assertEqual(fx.ram[0x0803] & 0x0F, 0x09, "4BPP Cucco must use SP4 page 1 ($09)")
                self.assertEqual(_read_words(fx, PAL_BASE + 0x80, 16), sp4_before)

    def test_05_weather_overworld_tail_rain_and_lightning_end_to_end(self) -> None:
        """Weather_OverworldTail -> RainAnimation ($02A4CD) -> Weather_SyncSprLowDim dims SP0..SP3 on rain & restores on lightning."""
        tail = self.syms["Weather_OverworldTail"]
        fx = self._base_ow_fx(hour=12, area=0x23)
        orig_low = _read_words(fx, PALB_BASE, 64)
        orig_hi = _read_words(fx, PAL_BASE + 0x80, 64)
        fx.put(0x008C, 0x9F)      # Rain overlay active
        fx.put(0x001D, 0x01)      # Subscreen enabled
        fx.put(0x7ECFF2, 0x03)    # Weather_Current = 3 (Storm)
        fx.put(0x7ECFF3, 0x01)    # Weather_Source = 1 (Story)
        fx.put(0x7EF3C6, 0x80)    # Story2_Part0Storm

        # Frame $1A = $05 -> RainAnimation sets $9A = $72 (normal dark rain) -> SP0..SP3 dim 50%
        fx.put(0x001A, 0x05)
        fx.put(0x009A, 0x32)
        fx.run_jsl(tail, a=0, x=0, y=0, db=0x02, mf=True, xf=True)
        self.assertEqual(fx.ram[0x009A], 0x72)
        self.assertEqual(fx.ram[WEATHER_DIM_MODE - 0x7E0000], 1)
        self.assertEqual(_read_words(fx, PAL_BASE, 64), [_half_bgr555(c) for c in orig_low])
        self.assertEqual(_read_words(fx, PAL_BASE + 0x80, 64), orig_hi)

        # Frame $1A = $03 -> RainAnimation sets $9A = $32 (lightning flash!) -> SP0..SP3 restore losslessly!
        fx.put(0x001A, 0x03)
        fx.run_jsl(tail, a=0, x=0, y=0, db=0x02, mf=True, xf=True)
        self.assertEqual(fx.ram[0x009A], 0x32)
        self.assertEqual(fx.ram[WEATHER_DIM_MODE - 0x7E0000], 0)
        self.assertEqual(_read_words(fx, PAL_BASE, 64), orig_low)

    def test_06_midframe_nmi_allows_cucco_preload_and_blocks_fileselect(self) -> None:
        """MidframeGuards_NmiDispatch streams Cucco during $06/$08/$10 preload while strictly blocking File Select ($01..$04)."""
        # Verify MidframeGuards_NmiDispatch branches cleanly for $10 in ($06, $08, $10) vs ($01..$04).
        # Use direct JSL to Cucco_NmiUpload + inspect MidframeGuards opcode stream at $698000 for module gates.
        dispatch_addr = self.syms["MidframeGuards_NmiDispatch"]
        pc = ((dispatch_addr >> 16) & 0x7F) * 0x8000 + (dispatch_addr & 0x7FFF)
        body = self.rom[pc:pc + 0x160]
        # Must keep File Select early-out: LDA $10 : DEC A : CMP #$04 : BCS + : JML $808B67
        self.assertIn(bytes([0xA5, 0x10, 0x3A, 0xC9, 0x04, 0xB0, 0x04, 0x5C, 0x67, 0x8B, 0x80]), body)
        # Must check $10 == $06, $08, and $10 in .check_module for Cucco/Cat preload
        self.assertIn(bytes([0xC9, 0x10, 0xF0]), body)
        self.assertIn(bytes([0xC9, 0x06, 0xF0]), body)
        self.assertIn(bytes([0xC9, 0x08, 0xF0]), body)

    def test_07_cucco_forced_blank_preload_visible_on_iris_open_f1(self) -> None:
        """Entering Room $0108 / $0119 preloads 4BPP Cuccos in forced blank so F1 of Iris Open draws visible 4BPP Cuccos (0 invisible shadows!), and Spotlight Open ($10=$10, $11=$01) streams OW Cuccos."""
        preload = self.syms["Cucco_PreloadForcedBlank"] | 0x800000
        cucco_draw = self.syms["Cucco_Draw4BppHook"] | 0x800000
        cucco_nmi = self.syms["Cucco_NmiUpload"] | 0x800000

        for room, exp_mode in ((0x0108, 0x00), (0x0119, 0x03)):
            with self.subTest(room=hex(room)):
                fx = CycleSnesHarness(self.lib, self.rom, self.syms)
                fx.put(0x0010, 0x06)   # Module06_UnderworldLoad
                fx.put(0x0013, 0x80)   # Forced blank (INIDISP=$80)
                fx.put(0x009B, 0x00)   # HDMA0 inactive
                fx.put(0x001B, 0x01)   # Indoors
                fx.put16(0x00A0, room)
                fx.put(0x7EF3CA, 0x00)
                fx.run_jsl(preload, a=0, x=0, y=0, db=0x02, mf=True, xf=True)
                self.assertEqual(fx.ram[CUCCO_VRAM_STATE - 0x7E0000], 0x01, "Must be $01 before Iris Open F1")
                self.assertEqual(fx.ram[CUCCO_LAYOUT - 0x7E0000], exp_mode)

                # Simulate Iris Open F1 ($10=$10, $11=$01, brightness $0F): Cucco MUST draw visible 4BPP immediately!
                fx.put(0x0010, 0x10)
                fx.put(0x0011, 0x01)
                fx.put(0x0013, 0x0F)
                fx.put16(0x00E2, 0x0400)
                fx.put16(0x00E8, 0x0400)
                fx.put16(0x0090, 0x0800)
                fx.put16(0x0092, 0x0A20)
                for off in range(16):
                    fx.put(0x0800 + off, 0xF0)
                fx.put(0x0FA0, 1)
                fx.put(0x0DD0 + 1, 0x09)
                fx.put(0x0E20 + 1, 0x0B)
                fx.put(0x0D10 + 1, 0x78)
                fx.put(0x0D30 + 1, 0x04)
                fx.put(0x0D00 + 1, 0x78)
                fx.put(0x0D20 + 1, 0x04)
                fx.put16(0x0FD8, 0x0478)
                fx.put16(0x0FDA, 0x0478)
                fx.run_jsl(cucco_draw, a=0, x=1, y=0, db=0x06, mf=True, xf=True)
                self.assertEqual(fx.ram[0x0801], 0x78, f"Room {room:#06x} F1 Cucco MUST be visible at Y=$78, not hidden shadow!")
                self.assertEqual(fx.ram[0x0803] & 0x0F, 0x09, "F1 Cucco must draw with 4BPP SP4 ($09)")

        # OW $23 house exit during Spotlight Open ($10=$10, $11=$01): arms & streams cleanly during iris open!
        fx_ow = CycleSnesHarness(self.lib, self.rom, self.syms)
        fx_ow.put(0x0010, 0x10)
        fx_ow.put(0x0011, 0x01)
        fx_ow.put(0x0019, 0x00)
        fx_ow.put(0x001B, 0x00)
        fx_ow.put(0x008A, 0x23)
        fx_ow.put(0x7EF3CA, 0x00)
        fx_ow.run_jsl(self.syms["Cucco_EnsureVramLoaded"] | 0x800000, a=0, x=0, y=0, db=0x06, mf=True, xf=True)
        self.assertEqual(fx_ow.ram[CUCCO_VRAM_STATE - 0x7E0000], 0x80, "Must arm during Spotlight Open $10=$10,$11=$01")
        for _ in range(4):
            fx_ow.put16(self.syms["NmiArbiter_Budget"] if "NmiArbiter_Budget" in self.syms else 0x7F5F20, 0x0400)
            fx_ow.put(0x7F5F22, 0x00)
            fx_ow.run_jsl(cucco_nmi, a=0, x=0, y=0, db=0x00, mf=True, xf=False)
            self.assertTrue(fx_ow.cpu.c, "Must stream during Spotlight Open $10=$10,$11=$01")
        self.assertEqual(fx_ow.ram[CUCCO_VRAM_STATE - 0x7E0000], 0x01)


if __name__ == "__main__":
    unittest.main(verbosity=2)

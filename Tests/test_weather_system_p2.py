#!/usr/bin/env python3
"""Compiled 65816 tests for Phase 2 dynamic weather (Overworld/weather_dynamic.asm).

Assembles the real Overworld/weather_dynamic.asm, the real
OcarinaEffect_SummonStorms (Items/ocarina.asm) and the real
TimeSystem_IncrementTime (Overworld/time_system.asm) with stubs for
Part0Storm_CarryClearIfStorm, GetRandomInt and the overlay reload, then runs
them in LakeSnes:

  1. Weather_Validate resets power-on garbage to Clear with a 4-hour roll.
  2. Weather_HourTick: LastHour gating, HoursLeft countdown, weighted roll
     (Clear/Overcast/Rain/Storm) with per-tier durations, Story/Song pause.
  3. TimeSystem_IncrementTime ticks the weather once per new hour, including
     the 23 -> 0 rollover and hours that the COLORSUB_LUT_DEFINED palette
     path skips (static check that IncrementTime runs before the skip).
  4. Priority resolver via Weather_CarryClearIfRain: story (Part 0 storm,
     pre-clear Mire) > Song of Storms > ambient; intro/indoor guards; biome
     clamps (arid/sheltered cap at Overcast, alpine keeps the tier without
     rain visuals, NONE = Clear); X/Y/M/X preserved.
  5. Weather_IsRainSfxActive for the ZSCustomOverworld SFX/RainAnimation sites.
  6. Bidirectional Song of Storms: summon (biome rules, $40+ unchanged,
     Magic Bean watering), dismiss Song rain, dismiss ambient rain (4-hour
     grace), story-locked storm not dismissable, Zora waterfall trigger.
  7. Weather_SwapSpriteID: swap only in ambient rain with the required sheet
     in the active SpriteBlockset; negative rejects for missing sheet, clear
     weather and non-matching sprites; Y and the grid key in X preserved.
  8. Static wiring of the ZSCustomOverworld, ocarina and time-system hooks.
"""
from __future__ import annotations

from pathlib import Path
import re
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Tests"))

from _lakesnes_cache import load_lakesnes_lib  # noqa: E402
from test_glade_ambush_intro import TraceFixture, _run_asar, _snes_to_pc  # noqa: E402

RND = 0x7E1F81      # GetRandomInt stub queue (3 bytes, shifts on each call)
P0STORM = 0x7E1F80  # Part0Storm_CarryClearIfStorm stub: nonzero = storm here
MIRE = 0x7E1F90     # Pool_EnableRainMireEvent stand-in
RELOADS = 0x7E1F91  # Overworld_ReloadSubscreenOverlayAndAdvance_long calls
ERRBEEP = 0x7E1F92  # Ocarina_Sfx2AndRestoreDuck A value (error beep)
BEANS = 0x7E1F93    # MagicBean_WaterCurrentSpot_Long calls
DAILY = 0x7E1F94    # CheckForDailyQuests calls

W_CUR, W_TGT, W_SRC, W_LEFT, W_LAST, W_TAG = range(0x7ECFF1, 0x7ECFF7)
SOS = 0x7EE00E
HOURS, MINUTES, SPEED = 0x7EE000, 0x7EE001, 0x7EE002
GAMESTATE, STORY2 = 0x7EF3C5, 0x7EF3C6

SPRSET_RAIN = 0x10     # spriteset with sheet $7F in slot 2
SPRSET_NOSHEET = 0x11  # spriteset without $7F/$8B


def _extract(src: str, label: str) -> str:
    m = re.search(rf"({re.escape(label)}:\s*\{{.*?\n\}})", src, re.S)
    assert m is not None, f"{label} not found"
    return m.group(1)


def _assemble(folder: Path) -> tuple[bytes, dict[str, int]]:
    folder.mkdir(parents=True, exist_ok=True)
    image = bytearray(b"\xFF" * 0x400000)
    # Overworld_LoadSprites preimage asserted by the $09C54F hook.
    image[_snes_to_pc(0x09C54F):_snes_to_pc(0x09C54F) + 4] = bytes([0xB1, 0x00, 0xA6, 0x05])
    # SpriteBlockset ($00DB57, 4 bytes per set, byte + $73 = global sheet).
    base = _snes_to_pc(0x00DB57)
    image[base + SPRSET_RAIN * 4:base + SPRSET_RAIN * 4 + 4] = bytes([0x49, 0x43, 0x7F - 0x73, 0x42])
    image[base + SPRSET_NOSHEET * 4:base + SPRSET_NOSHEET * 4 + 4] = bytes([0x49, 0x43, 0x55, 0x42])
    rom_path = folder / "weather_p2.sfc"
    rom_path.write_bytes(image)

    ocarina = _extract((ROOT / "Items/ocarina.asm").read_text(encoding="utf-8"), "OcarinaEffect_SummonStorms")
    inc_time = _extract((ROOT / "Overworld/time_system.asm").read_text(encoding="utf-8"), "TimeSystem_IncrementTime")

    asm = folder / "weather_p2_harness.asm"
    asm.write_text(
        "lorom\n"
        'incsrc "Util/macros.asm"\n'
        'incsrc "Core/structs.asm"\n'
        'incsrc "Core/ram.asm"\n'
        "namespace Oracle\n"
        "{\n"
        'incsrc "Core/link.asm"\n'
        'incsrc "Core/sram.asm"\n'
        'incsrc "Core/symbols.asm"\n'
        "!SPECIAL_OVERWORLD_NATIVE = 0\n"
        f"Pool_EnableRainMireEvent = ${MIRE:06X}\n"
        "Overworld_ReloadSubscreenOverlayAndAdvance_long = $02B1F4\n"
        f"org $02B1F4 : PHP : SEP #$20 : LDA.l ${RELOADS:06X} : INC A : STA.l ${RELOADS:06X} : PLP : RTL\n"
        "org $05E219 : RTL\n"  # Sprite_ShowMessageUnconditional
        "org $0DBA71\n"        # GetRandomInt: pop the 3-byte queue
        f"  LDA.l ${RND:06X} : PHA\n"
        f"  LDA.l ${RND + 1:06X} : STA.l ${RND:06X}\n"
        f"  LDA.l ${RND + 2:06X} : STA.l ${RND + 1:06X}\n"
        "  PLA : RTL\n"
        "org $368000\n"
        "Part0Storm_CarryClearIfStorm:\n"
        f"  PHP : SEP #$20 : LDA.l ${P0STORM:06X} : BEQ +\n"
        "    PLP : CLC : RTL\n"
        "  +\n"
        "  PLP : SEC : RTL\n"
        "MagicBean_WaterCurrentSpot_Long:\n"
        f"  PHP : SEP #$20 : LDA.l ${BEANS:06X} : INC A : STA.l ${BEANS:06X} : PLP : RTL\n"
        "Ocarina_Sfx2AndRestoreDuck:\n"
        f"  STA.l ${ERRBEEP:06X} : RTL\n"
        "org $378000\n"
        "CheckForDailyQuests:\n"
        f"  PHP : SEP #$20 : LDA.l ${DAILY:06X} : INC A : STA.l ${DAILY:06X} : PLP : RTS\n"
        + inc_time + "\n"
        "Call_IncrementTime:\n"
        "  JSR TimeSystem_IncrementTime : RTL\n"
        "org $2B8000\n"
        + ocarina + "\n"
        "org $6DD400\n"
        'incsrc "Overworld/weather_dynamic.asm"\n'
        "assert pc() <= $6DD800\n"
        "}\n"
        "namespace off\n",
        encoding="utf-8",
    )
    return _run_asar(asm, rom_path)


class WeatherSystemP2Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._lib = load_lakesnes_lib()
        if cls._lib is None:
            raise unittest.SkipTest("LakeSnes unavailable")
        cls._td = tempfile.TemporaryDirectory(prefix="oos-weather-p2-")
        cls._rom, cls._labels = _assemble(Path(cls._td.name))

    @classmethod
    def tearDownClass(cls) -> None:
        cls._td.cleanup()

    # -- helpers -------------------------------------------------------------
    def fx(self) -> TraceFixture:
        return TraceFixture(self._lib, self._rom, self._labels)

    def L(self, name: str) -> int:
        return self._labels[name]

    def outdoors(self, fx: TraceFixture, area: int, *, target: int = 0, gamestate: int = 2) -> None:
        fx.put(GAMESTATE, gamestate)
        fx.put(STORY2, 0x14)       # KydrogEncounter + legacy bits, storm bit clear
        fx.put(SOS, 0)
        fx.put(P0STORM, 0)
        fx.put(MIRE, 0)
        fx.ram[0x1B] = 0
        fx.ram[0x8A] = area
        fx.put(W_TGT, target)
        fx.put(W_CUR, 0)
        fx.put(W_SRC, 0)
        fx.put(W_LEFT, 3)

    def resolve(self, fx: TraceFixture, **kw) -> bool:
        """Weather_CarryClearIfRain; returns True when it rains (C=0)."""
        fx.call_jsl(self.L("Weather_CarryClearIfRain"), **kw)
        return not fx.cpu.c

    # -- 1. validate ---------------------------------------------------------
    def test_validate_resets_garbage_to_clear(self) -> None:
        fx = self.fx()
        try:
            self.outdoors(fx, 0x01)
            for addr, val in ((W_TGT, 0x77), (W_CUR, 0x09), (W_SRC, 0x55), (W_LEFT, 0x30)):
                fx.put(W_TGT, 0); fx.put(W_CUR, 0); fx.put(W_SRC, 0); fx.put(W_LEFT, 2)
                fx.put(addr, val)
                fx.put(HOURS, 7); fx.put(W_LAST, 7)
                fx.call_jsl(self.L("Weather_HourTick"))
                self.assertEqual((fx.get(W_TGT), fx.get(W_CUR), fx.get(W_SRC)), (0, 0, 0), hex(addr))
                # Reset sets HoursLeft=4 and LastHour=$FF, so this hour then
                # counts once: 4 -> 3, LastHour -> 7.
                self.assertEqual((fx.get(W_LEFT), fx.get(W_LAST)), (3, 7))
        finally:
            fx.close()

    # -- 2. hour tick --------------------------------------------------------
    def test_hour_tick_gating_countdown_and_weighted_roll(self) -> None:
        fx = self.fx()
        try:
            self.outdoors(fx, 0x01, target=0)
            tick = self.L("Weather_HourTick")
            # Same hour twice -> one countdown step only.
            fx.put(W_LEFT, 3); fx.put(HOURS, 9); fx.put(W_LAST, 8)
            fx.call_jsl(tick)
            self.assertEqual(fx.get(W_LEFT), 2)
            self.assertEqual(fx.get(W_LAST), 9)
            fx.call_jsl(tick)
            self.assertEqual(fx.get(W_LEFT), 2, "same hour must not tick again")

            # Countdown reaching 0 rolls. (roll value, spread value) -> tier, hours
            cases = (
                (0x00, 0x00, 0, 3), (0x12, 0x03, 0, 6),   # Clear 3-6
                (0x13, 0x00, 1, 2), (0x18, 0x03, 1, 4),   # Overcast 2-4
                (0x19, 0x00, 2, 1), (0x1D, 0x03, 2, 3),   # Rain 1-3
                (0x1E, 0x00, 3, 1), (0x1F, 0x03, 3, 2),   # Storm 1-2
                (0xE0, 0x00, 0, 3),                       # only low 5 bits used
            )
            hour = 10
            for roll, spread, tier, hours in cases:
                fx.put(W_SRC, 0); fx.put(W_LEFT, 1)
                fx.put(HOURS, hour); fx.put(W_LAST, (hour - 1) & 0xFF)
                fx.put(RND, roll); fx.put(RND + 1, spread); fx.put(RND + 2, 0)
                fx.call_jsl(tick, x=0x1234, y=0x5678, x16=True)
                self.assertEqual(fx.get(W_TGT), tier, f"roll {roll:#x}")
                self.assertEqual(fx.get(W_LEFT), hours, f"roll {roll:#x} spread {spread}")
                self.assertEqual((fx.cpu.x, fx.cpu.y), (0x1234, 0x5678))
                self.assertFalse(fx.cpu.xf)
                hour = (hour + 1) % 24

            # Story / Song of Storms ownership pauses the ambient cycle.
            for src in (1, 2):
                fx.put(W_SRC, src); fx.put(W_LEFT, 1); fx.put(W_TGT, 0)
                fx.put(HOURS, 3); fx.put(W_LAST, 2)
                fx.put(RND, 0x1F)
                fx.call_jsl(tick)
                self.assertEqual((fx.get(W_LEFT), fx.get(W_TGT)), (1, 0), f"source {src}")
        finally:
            fx.close()

    # -- 3. time system ------------------------------------------------------
    def test_increment_time_ticks_weather_on_every_new_hour(self) -> None:
        fx = self.fx()
        try:
            self.outdoors(fx, 0x01)
            call = self.L("Call_IncrementTime")
            fx.put(SPEED, 0x3F)
            fx.ram[0x1A] = 0x40  # 0x40 & 0x3F == 0 -> minute step
            for hours_in, hours_out, daily in ((23, 0, 1), (9, 10, 0), (16, 17, 0), (4, 5, 0)):
                fx.put(DAILY, 0)
                fx.put(HOURS, hours_in); fx.put(MINUTES, 59)
                fx.put(W_LAST, hours_in); fx.put(W_LEFT, 3); fx.put(W_SRC, 0)
                fx.call_jsl(call)
                self.assertTrue(fx.cpu.c, "new hour returns C=1")
                self.assertEqual(fx.get(HOURS), hours_out)
                self.assertEqual(fx.get(MINUTES), 0)
                self.assertEqual(fx.get(DAILY), daily)
                self.assertEqual(fx.get(W_LAST), hours_out, "Weather_HourTick ran for the new hour")
                self.assertEqual(fx.get(W_LEFT), 2)
            # Minute step without a new hour leaves weather alone.
            fx.put(HOURS, 12); fx.put(MINUTES, 10); fx.put(W_LAST, 12); fx.put(W_LEFT, 3)
            fx.call_jsl(call)
            self.assertFalse(fx.cpu.c)
            self.assertEqual((fx.get(MINUTES), fx.get(W_LEFT)), (11, 3))
        finally:
            fx.close()

    def test_colorsub_path_calls_increment_time_before_hour_skip(self) -> None:
        src = (ROOT / "Overworld/time_system.asm").read_text(encoding="utf-8")
        body = src.split('if defined("COLORSUB_LUT_DEFINED")', 1)[1].split("else", 1)[0]
        call = body.index("JSR TimeSystem_IncrementTime : BCC .return")
        skip = body.index("LDA.l TimeState.Hours")
        self.assertLess(call, skip)
        inc = _extract(src, "TimeSystem_IncrementTime")
        self.assertEqual(inc.count("JSL Weather_HourTick"), 1)

    # -- 4. resolver / biome clamps -----------------------------------------
    def test_priority_resolver_and_biome_clamps(self) -> None:
        fx = self.fx()
        try:
            # Ambient rain in a temperate area.
            self.outdoors(fx, 0x01, target=2)
            self.assertTrue(self.resolve(fx, x=0xBEEF, y=0xCAFE, x16=True))
            self.assertEqual((fx.get(W_SRC), fx.get(W_CUR)), (0, 2))
            self.assertEqual((fx.cpu.x, fx.cpu.y), (0xBEEF, 0xCAFE))
            self.assertFalse(fx.cpu.xf)
            self.assertTrue(fx.cpu.mf)
            self.assertEqual(fx.get(W_TAG), 0x02)
            # Coastal storm.
            self.outdoors(fx, 0x30, target=3)
            self.assertTrue(self.resolve(fx))
            self.assertEqual(fx.get(W_CUR), 3)
            # Biome clamps: (area, target) -> (current, raining)
            for area, target, cur, rain in (
                (0x18, 3, 1, False),  # arid caps at Overcast
                (0x10, 2, 1, False),
                (0x29, 3, 1, False),  # sheltered (Lost Woods) caps at Overcast
                (0x05, 2, 2, False),  # alpine keeps the tier (snow-ready), no rain
                (0x2E, 3, 0, False),  # Zora permanent rain area: NONE
                (0x40, 3, 0, False),  # Abyss: NONE
                (0x80, 3, 0, False),  # special OW: NONE
                (0xA4, 3, 0, False),  # Lyra tail: NONE in Phase 2
                (0x01, 1, 1, False),  # Overcast never rains
            ):
                self.outdoors(fx, area, target=target)
                self.assertEqual(self.resolve(fx), rain, f"area {area:#x}")
                self.assertEqual(fx.get(W_CUR), cur, f"area {area:#x}")
            # Intro and indoor guards.
            self.outdoors(fx, 0x01, target=3, gamestate=1)
            self.assertFalse(self.resolve(fx))
            self.assertEqual(fx.get(W_CUR), 0)
            self.outdoors(fx, 0x01, target=3)
            fx.put(STORY2, 0x80)  # Part 0 storm bit set (but no storm here)
            self.assertFalse(self.resolve(fx))
            self.outdoors(fx, 0x01, target=3)
            fx.ram[0x1B] = 1
            self.assertFalse(self.resolve(fx))
            # Story beats everything: Part 0 storm here.
            self.outdoors(fx, 0x18, target=0)
            fx.put(P0STORM, 1)
            self.assertTrue(self.resolve(fx))
            self.assertEqual((fx.get(W_SRC), fx.get(W_CUR)), (1, 3))
            # Pre-clear Misery Mire.
            self.outdoors(fx, 0x70, target=0)
            fx.put(MIRE, 1); fx.put(0x7EF2F0, 0x00)
            self.assertTrue(self.resolve(fx))
            self.assertEqual(fx.get(W_SRC), 1)
            fx.put(0x7EF2F0, 0x20)  # opened
            self.assertFalse(self.resolve(fx))
            # Song of Storms beats ambient.
            self.outdoors(fx, 0x05, target=0)
            fx.put(SOS, 1)
            self.assertTrue(self.resolve(fx))
            self.assertEqual((fx.get(W_SRC), fx.get(W_CUR)), (2, 3))
        finally:
            fx.close()

    def test_rain_sfx_predicate(self) -> None:
        fx = self.fx()
        try:
            fn = self.L("Weather_IsRainSfxActive")
            self.outdoors(fx, 0x01, target=2)
            self.resolve(fx)
            fx.call_jsl(fn, x=0x1111, x16=True)
            self.assertTrue(fx.cpu.c)
            self.assertEqual(fx.cpu.x, 0x1111)
            self.outdoors(fx, 0x01, target=0)
            self.resolve(fx)
            fx.call_jsl(fn)
            self.assertFalse(fx.cpu.c)
            fx.put(SOS, 1)
            fx.call_jsl(fn)
            self.assertTrue(fx.cpu.c)
            # Target changed mid-area (hour tick) does not rain until resolve.
            self.outdoors(fx, 0x01, target=0)
            self.resolve(fx)
            fx.put(W_TGT, 3)
            fx.call_jsl(fn)
            self.assertFalse(fx.cpu.c, "new tier waits for the next area load")
        finally:
            fx.close()

    # -- 6. Song of Storms -----------------------------------------------
    def song(self, fx: TraceFixture) -> None:
        fx.put(RELOADS, 0); fx.put(ERRBEEP, 0); fx.put(BEANS, 0)
        fx.call_jsl(self.L("OcarinaEffect_SummonStorms"), db=0x7E)

    def test_song_of_storms_summon_rules(self) -> None:
        fx = self.fx()
        try:
            for area in (0x01, 0x30, 0x40, 0x80):  # temperate, coastal, Abyss, special
                self.outdoors(fx, area)
                self.resolve(fx)
                self.song(fx)
                self.assertEqual(fx.get(SOS), 1, f"summon in {area:#x}")
                self.assertEqual((fx.get(W_SRC), fx.get(W_CUR)), (2, 3))
                self.assertEqual(fx.get(RELOADS), 1)
                self.assertEqual(fx.ram[0x8C], 0x9F)
            for area in (0x05, 0x06, 0x07, 0x10, 0x18, 0x28, 0x29, 0x2E, 0x2F):
                self.outdoors(fx, area)
                self.resolve(fx)
                self.song(fx)
                self.assertEqual(fx.get(SOS), 0, f"refuse in {area:#x}")
                self.assertEqual(fx.get(ERRBEEP), 0x3C)
            # Magic Bean spot ($00) waters the bean, then summons.
            self.outdoors(fx, 0x00)
            self.resolve(fx)
            self.song(fx)
            self.assertEqual((fx.get(BEANS), fx.get(SOS)), (1, 1))
        finally:
            fx.close()

    def test_song_of_storms_dismisses_song_and_ambient_rain(self) -> None:
        fx = self.fx()
        try:
            # Dismiss Song rain.
            self.outdoors(fx, 0x01)
            fx.put(SOS, 1)
            self.resolve(fx)
            self.song(fx)
            self.assertEqual(fx.get(SOS), 0)
            self.assertEqual((fx.get(W_TGT), fx.get(W_LEFT), fx.get(W_SRC)), (0, 4, 0))
            self.assertEqual(fx.get(RELOADS), 1)
            self.assertEqual(fx.ram[0x8C], 0xFF)
            # Dismiss ambient rain: 4 hours of guaranteed sun, no Song flag.
            self.outdoors(fx, 0x01, target=3)
            self.assertTrue(self.resolve(fx))
            self.song(fx)
            self.assertEqual(fx.get(SOS), 0)
            self.assertEqual((fx.get(W_TGT), fx.get(W_CUR), fx.get(W_LEFT)), (0, 0, 4))
            self.assertFalse(self.resolve(fx), "ambient rain gone after dismissal")
            # Grace window: the next 3 hours keep the sky clear without a roll.
            for h in range(3):
                fx.put(HOURS, 20 + h); fx.put(W_LAST, 19 + h); fx.put(RND, 0x1F)
                fx.call_jsl(self.L("Weather_HourTick"))
                self.assertEqual(fx.get(W_TGT), 0)
            # Story-locked Part 0 storm: Song does not dismiss it (summons as before).
            self.outdoors(fx, 0x01)
            fx.put(P0STORM, 1)
            self.resolve(fx)
            self.song(fx)
            self.assertEqual(fx.get(SOS), 1)
            # Zora Temple waterfall trigger still fires on dismissal.
            self.outdoors(fx, 0x1E, target=3)
            fx.put(SOS, 1)
            self.resolve(fx)
            fx.write_w(0x20, 0x06A8); fx.write_w(0x22, 0x0CB7)
            fx.put(0x7EF305, 1)  # waterfall hint already shown
            fx.ram[0x11] = 0
            self.song(fx)
            self.assertEqual(fx.ram[0x11], 0x16)
            self.assertEqual(fx.get(SOS), 0)
            self.assertEqual((fx.get(W_TGT), fx.get(W_LEFT)), (0, 4))
        finally:
            fx.close()

    # -- 7. sprite swap ------------------------------------------------------
    def swap(self, fx: TraceFixture, sprite: int, sprset: int) -> int:
        fx.put(0x7E0AA3, sprset)
        fx.write_w(0x00, 0x2000)          # list pointer -> $7E:2000 (DBR = $7E)
        fx.write(0x7E2002, sprite)        # [y, x, id] record, Y points at the id
        fx.write_w(0x05, 0x1A2B)          # load-grid key
        fx.call_jsl(self.L("Weather_SwapSpriteID"), y=0x0002, x16=True, db=0x7E)
        self.assertEqual(fx.cpu.y, 0x0002, "Y preserved")
        self.assertEqual(fx.cpu.x, 0x1A2B, "X = LDX.b $05 (16-bit key)")
        self.assertFalse(fx.cpu.xf)
        self.assertTrue(fx.cpu.mf)
        return fx.cpu.a & 0xFF

    def test_sprite_swap_needs_rain_and_loaded_sheet(self) -> None:
        fx = self.fx()
        try:
            self.outdoors(fx, 0x01, target=2)
            self.assertEqual(self.swap(fx, 0x08, SPRSET_RAIN), 0x0F, "Octorok -> Octoballoon in rain")
            self.assertEqual(self.swap(fx, 0x09, SPRSET_RAIN), 0x09, "non-matching sprite untouched")
            self.assertEqual(self.swap(fx, 0x08, SPRSET_NOSHEET), 0x08, "sheet $7F/$8B missing -> no swap")
            self.outdoors(fx, 0x01, target=0)
            self.assertEqual(self.swap(fx, 0x08, SPRSET_RAIN), 0x08, "clear weather -> no swap")
            self.outdoors(fx, 0x18, target=3)
            self.assertEqual(self.swap(fx, 0x08, SPRSET_RAIN), 0x08, "arid biome never rains")
            self.outdoors(fx, 0x01, target=2)
            fx.put(SOS, 1)
            self.assertEqual(self.swap(fx, 0x08, SPRSET_RAIN), 0x08, "Song of Storms keeps vanilla rosters")
            fx.put(SOS, 0)
            fx.put(0x7E0AA3, 0x95)
            self.outdoors(fx, 0x01, target=2)
            self.assertEqual(self.swap(fx, 0x08, 0x95), 0x08, "out-of-range spriteset -> no swap")
        finally:
            fx.close()

    # -- 8. static wiring ----------------------------------------------------
    def test_static_hook_wiring(self) -> None:
        zs = (ROOT / "Overworld/ZSCustomOverworld.asm").read_text(encoding="utf-8")
        self.assertNotIn("JSL Oracle_Part0Storm_CarryClearIfStorm", zs)
        self.assertEqual(zs.count("JSL Oracle_Weather_CarryClearIfRain"), 3)
        self.assertEqual(zs.count("JSL Oracle_Weather_IsRainSfxActive"), 2)
        self.assertNotIn("LDA.l $7EE00E : BNE .rainOverlaySet", zs)
        oc = (ROOT / "Items/ocarina.asm").read_text(encoding="utf-8")
        for call in ("JSL Weather_IsAmbientRainHere_Long", "JSL Weather_CanSummonHere",
                     "JSL Weather_OnSongDismiss", "JSL Weather_OnSongSummon"):
            self.assertEqual(oc.count(call), 1, call)
        ow = (ROOT / "Overworld/overworld.asm").read_text(encoding="utf-8")
        self.assertIn('org $6DD400 ; @manifest-org-bank=$6D\nincsrc "Overworld/weather_dynamic.asm"', ow.replace("\r\n", "\n"))
        dyn = (ROOT / "Overworld/weather_dynamic.asm").read_text(encoding="utf-8")
        self.assertIn("org $09C54F", dyn)
        sym = (ROOT / "Core/symbols.asm").read_text(encoding="utf-8")
        for name, addr in (("Weather_Current", "$7ECFF1"), ("Weather_OverlaySubState", "$7ECFF6")):
            self.assertRegex(sym, rf"{name}\s+= \{addr}")


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""Compiled 65816 tests for Glacia Wave 1 G3:
  1. Alpine Falling-Snow Overlay ($9D on !WB_ALPINE tiers 2-3 via Weather_CarryClearIfRain).
  2. Frigid Snowpeak Water Hazard (Snowpeak $03-$07 swimming cold damage + recoil even with Flippers).

Assembles the real Overworld/weather_dynamic.asm and Snowpeak_FrigidWaterCheck
from Overworld/overlays.asm with asar, then runs them in LakeSnes.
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

P0STORM = 0x7E1F80
MIRE = 0x7E1F90
W_CUR, W_TGT, W_SRC, W_LEFT, W_LAST, W_TAG = range(0x7ECFF1, 0x7ECFF7)
SOS = 0x7EE00E
GAMESTATE, STORY2 = 0x7EF3C5, 0x7EF3C6
FLIPPERS = 0x7EF356
ARMOR = 0x7EF35B


def _extract_frigid_block(src: str) -> str:
    m = re.search(
        r"(Snowpeak_FrigidWaterCheck:\s*\{.*?\n\}\s*\nSnowpeak_FrigidWaterBank34End:)",
        src,
        re.S,
    )
    assert m is not None, "Snowpeak_FrigidWaterCheck block not found in Overworld/overlays.asm"
    return m.group(1)


def _assemble(folder: Path) -> tuple[bytes, dict[str, int]]:
    folder.mkdir(parents=True, exist_ok=True)
    image = bytearray(b"\xFF" * 0x400000)
    # Preimage bytes asserted by hooks:
    # $09C54F: LDA ($00),Y : LDX.b $05
    image[_snes_to_pc(0x09C54F):_snes_to_pc(0x09C54F) + 4] = bytes([0xB1, 0x00, 0xA6, 0x05])
    # $079657: STZ.b $3A : STZ.b $3C
    image[_snes_to_pc(0x079657):_snes_to_pc(0x079657) + 4] = bytes([0x64, 0x3A, 0x64, 0x3C])

    rom_path = folder / "glacia_g3.sfc"
    rom_path.write_bytes(image)

    overlays_src = (ROOT / "Overworld/overlays.asm").read_text(encoding="utf-8")
    frigid_block = _extract_frigid_block(overlays_src)

    asm = folder / "glacia_g3_harness.asm"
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
        "org $0DBA71 : LDA.b #$00 : RTL\n"
        "org $368000\n"
        "Part0Storm_CarryClearIfStorm:\n"
        f"  PHP : SEP #$20 : LDA.l ${P0STORM:06X} : BEQ +\n"
        "    PLP : CLC : RTL\n"
        "  +\n"
        "  PLP : SEC : RTL\n"
        "org $6DD400\n"
        'incsrc "Overworld/weather_dynamic.asm"\n'
        "assert pc() <= $6DD780\n"
        "org $34EEEF\n"
        + frigid_block + "\n"
        "assert pc() <= $34F000\n"
        "org $079657\n"
        "  JSL Snowpeak_FrigidWaterCheck\n"
        "assert pc() == $07965B\n"
        "}\n"
        "namespace off\n",
        encoding="utf-8",
    )
    return _run_asar(asm, rom_path)


class GlaciaWeatherAndWaterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._lib = load_lakesnes_lib()
        if cls._lib is None:
            raise unittest.SkipTest("LakeSnes unavailable")
        cls._td = tempfile.TemporaryDirectory(prefix="oos-glacia-g3-")
        cls._rom, cls._labels = _assemble(Path(cls._td.name))

    @classmethod
    def tearDownClass(cls) -> None:
        cls._td.cleanup()

    def fx(self) -> TraceFixture:
        return TraceFixture(self._lib, self._rom, self._labels)

    def L(self, name: str) -> int:
        return self._labels[name]

    def setup_outdoors(self, fx: TraceFixture, area: int, *, target: int = 0, gamestate: int = 2) -> None:
        fx.put(GAMESTATE, gamestate)
        fx.put(STORY2, 0x14)
        fx.put(SOS, 0)
        fx.put(P0STORM, 0)
        fx.put(MIRE, 0)
        fx.ram[0x10] = 0x09
        fx.ram[0x11] = 0x00
        fx.ram[0x1B] = 0x00
        fx.ram[0x8A] = area
        fx.put(W_TGT, target)
        fx.put(W_CUR, 0)
        fx.put(W_SRC, 0)
        fx.put(W_LEFT, 3)

    # -- 1. Alpine Falling-Snow Overlay ($9D) --------------------------------
    def test_alpine_snow_selects_9d_without_rain_sfx(self) -> None:
        fx = self.fx()
        try:
            carry_fn = self.L("Weather_CarryClearIfRain")
            sfx_fn = self.L("Weather_IsRainSfxActive")
            for area in (0x05, 0x06, 0x07):
                for tier in (2, 3):
                    self.setup_outdoors(fx, area, target=tier)
                    fx.call_jsl(carry_fn, x=0x0095, y=0x1234, m16=True, x16=True)
                    self.assertTrue(fx.cpu.c, f"area {area:#x} tier {tier} must return C=1 (not rain)")
                    self.assertEqual(fx.cpu.x, 0x009D, f"area {area:#x} tier {tier} must select $009D snow")
                    self.assertEqual(fx.cpu.y, 0x1234, "Y preserved")
                    self.assertFalse(fx.cpu.mf, "M=16 preserved")
                    self.assertFalse(fx.cpu.xf, "X=16 preserved")
                    self.assertEqual(fx.get(W_CUR), tier)
                    self.assertEqual(fx.get(W_SRC), 0)
                    # Rain SFX must remain off for Alpine snow.
                    fx.call_jsl(sfx_fn)
                    self.assertFalse(fx.cpu.c, f"area {area:#x} tier {tier} must not activate rain SFX")

                # Clear (0) and Overcast (1) preserve the Tree-Snow backdrop ($0095).
                for tier in (0, 1):
                    self.setup_outdoors(fx, area, target=tier)
                    fx.call_jsl(carry_fn, x=0x0095, y=0x5678, m16=True, x16=True)
                    self.assertTrue(fx.cpu.c)
                    self.assertEqual(fx.cpu.x, 0x0095, f"area {area:#x} tier {tier} must keep $0095")
                    self.assertEqual(fx.cpu.y, 0x5678)
        finally:
            fx.close()

    def test_alpine_snow_respects_guards_and_non_alpine_untouched(self) -> None:
        fx = self.fx()
        try:
            carry_fn = self.L("Weather_CarryClearIfRain")
            # Intro (GameState < 2), Part0Storm bit, and indoors keep $0095.
            self.setup_outdoors(fx, 0x05, target=3, gamestate=1)
            fx.call_jsl(carry_fn, x=0x0095, m16=True, x16=True)
            self.assertTrue(fx.cpu.c)
            self.assertEqual(fx.cpu.x, 0x0095)

            self.setup_outdoors(fx, 0x06, target=3)
            fx.put(STORY2, 0x80)
            fx.call_jsl(carry_fn, x=0x0095, m16=True, x16=True)
            self.assertTrue(fx.cpu.c)
            self.assertEqual(fx.cpu.x, 0x0095)

            self.setup_outdoors(fx, 0x07, target=3)
            fx.ram[0x1B] = 1
            fx.call_jsl(carry_fn, x=0x0095, m16=True, x16=True)
            self.assertTrue(fx.cpu.c)
            self.assertEqual(fx.cpu.x, 0x0095)

            # Story storm / Song of Storms still return C=0 and preserve X.
            self.setup_outdoors(fx, 0x05, target=3)
            fx.put(SOS, 1)
            fx.call_jsl(carry_fn, x=0x0095, m16=True, x16=True)
            self.assertFalse(fx.cpu.c)
            self.assertEqual(fx.cpu.x, 0x0095)

            # Non-alpine areas never get $009D in X.
            for area, expect_rain in ((0x01, True), (0x30, True), (0x18, False), (0x29, False)):
                self.setup_outdoors(fx, area, target=3)
                fx.call_jsl(carry_fn, x=0x00FF, m16=True, x16=True)
                self.assertEqual(not fx.cpu.c, expect_rain, f"area {area:#x}")
                self.assertEqual(fx.cpu.x, 0x00FF, f"area {area:#x} X must stay untouched")
        finally:
            fx.close()

    # -- 2. Frigid Snowpeak Water ($03-$07) ----------------------------------
    def setup_swim(self, fx: TraceFixture, area: int, *, flippers: int = 1, armor: int = 0, facing: int = 0) -> None:
        self.setup_outdoors(fx, area)
        fx.put(FLIPPERS, flippers)
        fx.put(ARMOR, armor)
        fx.ram[0x2F] = facing
        fx.ram[0x3A] = 0x55
        fx.ram[0x3C] = 0xAA
        fx.ram[0x4D] = 0x00
        fx.ram[0x46] = 0x00
        fx.ram[0x24] = 0x00
        fx.ram[0x25] = 0x77
        fx.ram[0x29] = 0x00
        fx.ram[0x27] = 0x00
        fx.ram[0x28] = 0x00
        fx.put(0x7E031F, 0x00)
        fx.put(0x7E037B, 0x00)
        fx.put(0x7E0373, 0x00)
        fx.put(0x7E0AAB, 0x01)  # ZoraDiving active

    def test_snowpeak_frigid_water_damages_and_recoils_with_flippers(self) -> None:
        fx = self.fx()
        try:
            fn = self.L("Snowpeak_FrigidWaterCheck")
            # All Snowpeak areas $03-$07 trigger cold damage + recoil opposite facing.
            expected_recoil = {
                0x00: (0x14, 0x00),  # facing Up -> push Down
                0x02: (0xEC, 0x00),  # facing Down -> push Up
                0x04: (0x00, 0x14),  # facing Left -> push Right
                0x06: (0x00, 0xEC),  # facing Right -> push Left
            }
            for idx, area in enumerate((0x03, 0x04, 0x05, 0x06, 0x07)):
                facing = (idx % 4) * 2
                armor = 0 if idx < 2 else (1 if idx < 4 else 2)
                self.setup_swim(fx, area, flippers=1, armor=armor, facing=facing)
                fx.call_jsl(fn, x=0x33, y=0x77, db=0x07)
                self.assertEqual((fx.ram[0x3A], fx.ram[0x3C]), (0, 0), "replayed STZ $3A/$3C")
                self.assertEqual((fx.cpu.x, fx.cpu.y), (0x33, 0x77), "X/Y preserved")
                self.assertTrue(fx.cpu.mf and fx.cpu.xf, "M=8, X=8 preserved")
                self.assertEqual(fx.get(0x7E0373), 0x08 if armor == 0 else 0x04, f"area {area:#x} dmg")
                self.assertEqual(fx.get(0x7E0AAB), 0x00, "ZoraDiving cleared")
                self.assertEqual(fx.ram[0x4D], 0x01, "recoil state set")
                self.assertEqual(fx.ram[0x46], 0x0A, "recoil timer set")
                self.assertEqual((fx.ram[0x24], fx.ram[0x25], fx.ram[0x29]), (0x04, 0x00, 0x10))
                self.assertEqual((fx.ram[0x27], fx.ram[0x28]), expected_recoil[facing])
        finally:
            fx.close()

    def test_snowpeak_frigid_water_guards(self) -> None:
        fx = self.fx()
        try:
            fn = self.L("Snowpeak_FrigidWaterCheck")
            # Non-Snowpeak areas untouched.
            for area in (0x00, 0x02, 0x08, 0x1E, 0x30, 0x40):
                self.setup_swim(fx, area, flippers=1)
                fx.call_jsl(fn, db=0x07)
                self.assertEqual((fx.ram[0x3A], fx.ram[0x3C]), (0, 0))
                self.assertEqual(fx.get(0x7E0373), 0, f"area {area:#x} must not deal cold dmg")
                self.assertEqual(fx.ram[0x4D], 0)

            # Indoors, non-OW module, submode != 0, no Flippers, blink/invuln/pending dmg all guard.
            guard_cases = [
                ("indoors", lambda f: f.ram.__setitem__(0x1B, 1)),
                ("module", lambda f: f.ram.__setitem__(0x10, 0x07)),
                ("submode", lambda f: f.ram.__setitem__(0x11, 0x06)),
                ("no_flippers", lambda f: f.put(FLIPPERS, 0)),
                ("blink_timer", lambda f: f.put(0x7E031F, 0x20)),
                ("invuln", lambda f: f.put(0x7E037B, 0x01)),
                ("queued_dmg", lambda f: f.put(0x7E0373, 0x02)),
            ]
            for label, mutate in guard_cases:
                self.setup_swim(fx, 0x05, flippers=1)
                mutate(fx)
                expected_dmg = 0x02 if label == "queued_dmg" else 0x00
                fx.call_jsl(fn, db=0x07)
                self.assertEqual((fx.ram[0x3A], fx.ram[0x3C]), (0, 0), label)
                self.assertEqual(fx.get(0x7E0373), expected_dmg, label)
                self.assertEqual(fx.ram[0x4D], 0x00, label)
        finally:
            fx.close()

    # -- 3. Static headroom & integration checks -----------------------------
    def test_bank_headroom_and_static_integration(self) -> None:
        self.assertLessEqual(self.L("Weather_Bank6DDynamicEnd"), 0x6DD780)
        self.assertLessEqual(self.L("Snowpeak_FrigidWaterBank34End"), 0x34F000)

        zs = (ROOT / "Overworld/ZSCustomOverworld.asm").read_text(encoding="utf-8")
        self.assertIn("CPX.b #$9D : BEQ .loadOverlay", zs)
        self.assertIn("CPY.b #$9D : BEQ .panRelative", zs)
        self.assertIn("OverlayDrift_FogOrSnow:", zs)

        ice = (ROOT / "Items/ice_rod.asm").read_text(encoding="utf-8")
        self.assertIn("LDA.w #$00B7", ice)
        self.assertIn("JSL Overworld_DrawMap16_Persist", ice)

        ov = (ROOT / "Overworld/overlays.asm").read_text(encoding="utf-8")
        self.assertIn("org $079657", ov)
        self.assertIn("JSL Snowpeak_FrigidWaterCheck", ov)


if __name__ == "__main__":
    unittest.main()

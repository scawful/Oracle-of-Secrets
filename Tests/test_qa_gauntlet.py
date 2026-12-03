#!/usr/bin/env python3
"""Unit and integration tests for Scripts/QA/{lakesnes_gauntlet,scenarios,gauntlet_shim.c}."""
from __future__ import annotations

import os
import json
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Scripts" / "QA"))

import lakesnes_gauntlet as lg  # noqa: E402
import scenarios as sc  # noqa: E402

if __package__:
    from .gameplay_negative_control import negative_control
else:
    from gameplay_negative_control import negative_control

PROJECT_BUNDLE_ROM = Path("/Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/rom")
# Same base selection as test_savemenu_vblank (eb623894): Roms/oos168.sfc predates the
# installed special-overworld format the Lyra seal requires.
RO_BASE_ROM = Path(
    os.environ.get("OOS_BASE_ROM")
    or (str(PROJECT_BUNDLE_ROM) if PROJECT_BUNDLE_ROM.is_file()
        else "/Users/scawful/src/hobby/oracle-of-secrets/Roms/oos168.sfc")
)


class TestQaGauntlet(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        if not RO_BASE_ROM.is_file():
            raise unittest.SkipTest(f"RO base ROM absent: {RO_BASE_ROM}")
        cls.lib = lg.compile_shim()
        cls._rom_tmp = tempfile.TemporaryDirectory(prefix="oos-test-qa-rom-")
        built = lg.assemble_isolated_rom(RO_BASE_ROM, Path(cls._rom_tmp.name))
        cls.rom_bytes = built.rom_bytes
        cls.symbols = built.symbols
        cls.rom_path = Path(cls._rom_tmp.name) / "built.sfc"
        cls.rom_path.write_bytes(cls.rom_bytes)
        (Path(cls._rom_tmp.name) / "built.sym").write_text("", encoding="utf-8")

    @classmethod
    def tearDownClass(cls) -> None:
        cls._rom_tmp.cleanup()

    def test_01_shim_compiles_boots_and_writes_nonblank_256x224_png(self) -> None:
        self.assertIsNotNone(self.lib)
        with lg.LakeSnesRuntime(self.rom_bytes, symbols=self.symbols) as rt:
            boot = rt.boot_to_playable()
            self.assertIn(boot["module"], lg.PLAYABLE_MODULES)
            rt.apply_writes(sc.DEFAULT_POST_INTRO_KALYXO)
            p23 = rt.load_overworld(0x00FE, 0x23)
            self.assertEqual(p23["area"], 0x23)
            self.assertEqual(p23["bright_q"], 0x0F)

            stats = rt.hold_with_stats("LEFT", 12)
            self.assertEqual(stats["timing_status"], lg.TIMING_STATUS_UNCONFIRMED)
            self.assertEqual(stats["midframe_forced_blank_lines_total"], 0)

            rgba = rt.screenshot_rgba()
            self.assertEqual(len(rgba), 256 * 224 * 4)
            px = lg.analyze_rgba_frame(rgba)
            self.assertGreater(px["mean_luma"], 10.0)
            self.assertGreater(px["non_black_ratio"], 0.25)
            self.assertEqual(px["leading_black_scanlines"], 0)

            # Verify non-grayscale RGB channels (confirms RGBA byte extraction isn't collapsed or all black)
            r_vals = rgba[0::4]
            g_vals = rgba[1::4]
            b_vals = rgba[2::4]
            self.assertTrue(any(abs(r - g) > 8 or abs(g - b) > 8 for r, g, b in zip(r_vals[::16], g_vals[::16], b_vals[::16])))

            with tempfile.TemporaryDirectory(prefix="oos-test-qa-png-") as td:
                out_png = Path(td) / "frame.png"
                lg.save_png(rgba, out_png)
                self.assertEqual(out_png.read_bytes()[:8], b"\x89PNG\r\n\x1a\n")
                with Image.open(out_png) as img:
                    self.assertEqual(img.size, (256, 224))

    def test_02_run_gauntlet_emits_report_keyframes_and_contact_sheet(self) -> None:
        with tempfile.TemporaryDirectory(prefix="oos-test-qa-run-") as td:
            out_dir = Path(td) / "captures"
            report = lg.run_gauntlet(
                rom_path=self.rom_path,
                scenario_filter=["wayward_day_night", "potion_shop_rm0109"],
                out_dir=out_dir,
                label="unit",
            )
            self.assertEqual(report["timing_status"], lg.TIMING_STATUS_UNCONFIRMED)
            self.assertEqual(report["performance"]["timing_status"], lg.TIMING_STATUS_UNCONFIRMED)
            self.assertEqual(report["total_scenarios"], 2)
            self.assertTrue((out_dir / "gauntlet_report.json").is_file())
            self.assertTrue((out_dir / "gauntlet_report_unit.json").is_file())

            parsed = json.loads((out_dir / "gauntlet_report.json").read_text(encoding="utf-8"))
            self.assertEqual(parsed["timing_status"], lg.TIMING_STATUS_UNCONFIRMED)
            self.assertEqual(len(parsed["contact_sheets"]), 1)
            sheet_path = Path(parsed["contact_sheets"][0])
            self.assertTrue(sheet_path.is_file())
            with Image.open(sheet_path) as sheet_img:
                self.assertGreaterEqual(sheet_img.width, 512)
                self.assertGreaterEqual(sheet_img.height, 448)

            for sc_res in parsed["scenarios"]:
                self.assertGreaterEqual(len(sc_res["keyframes"]), 1)
                for kf in sc_res["keyframes"]:
                    kf_path = Path(kf)
                    self.assertTrue(kf_path.is_file())
                    with Image.open(kf_path) as im:
                        self.assertEqual(im.size, (256, 224))

    def test_03_detects_injected_invariant_failures(self) -> None:
        with lg.LakeSnesRuntime(self.rom_bytes, symbols=self.symbols) as rt:
            rt.boot_to_playable()
            rt.apply_writes(sc.DEFAULT_POST_INTRO_KALYXO)
            rt.load_overworld(0x00FE, 0x23)

            # A. Injected forced blank ($7E0013 = $80 + PPU forced blank via frame)
            ctx_blank = sc.ScenarioCtx("inj_blank", rt, None, "inj")
            rt.w8(lg.WRAM_BRIGHT, 0x80)
            ctx_blank.check_lit_playable("blank_check", expected_modules=(0x09,))
            self.assertTrue(
                any(f["code"] == "blank_check_forced_blank" for f in ctx_blank.findings),
                f"Failed to catch forced blank: {ctx_blank.findings}",
            )
            rt.w8(lg.WRAM_BRIGHT, 0x0F)

            # B. Injected lag frame ($7E0012 = 1 before NMI runs -> lag_frame == 1 tagged unconfirmed)
            ctx_lag = sc.ScenarioCtx("inj_lag", rt, None, "inj")
            rt.w8(lg.WRAM_LAG, 0x01)
            stats = ctx_lag.sweep("lag_probe", "", 1, fail_on_lag=True)
            self.assertEqual(stats["lag_frames"], 1)
            self.assertEqual(stats["timing_status"], lg.TIMING_STATUS_UNCONFIRMED)
            lag_findings = [f for f in ctx_lag.findings if f["code"] == "lag_probe_lag_frames"]
            self.assertEqual(len(lag_findings), 1)
            self.assertEqual(lag_findings[0]["timing_status"], lg.TIMING_STATUS_UNCONFIRMED)
            self.assertFalse(lag_findings[0]["confirmed"])

            # C. Detect Impa palette < 4 regression on baseline 9846d8ac
            impa_res = sc.run_intro_rain_impa(rt, None, "inj_impa")
            if not impa_res["passed"]:
                self.assertTrue(
                    any("impa" in f["code"] for f in impa_res["findings"]),
                    f"Expected impa failure finding, got {impa_res['findings']}",
                )

        # D. Inject the Potion Shop Rm $0109 dark bit (hdr0 |= 0x01) into a ROM copy.
        # The old oos168 baseline shipped this bug; the project bundle base has it fixed.
        hdr_pc, hdr0 = sc._read_room_hdr0_from_rom(self.rom_bytes, 0x0109)
        with (negative_control(lg, self.rom_bytes, hdr_pc, bytes([hdr0 | 0x01])) as dark_rom,
              lg.LakeSnesRuntime(dark_rom, symbols=self.symbols) as rt):
            rt.boot_to_playable()
            rt.apply_writes(sc.DEFAULT_POST_INTRO_KALYXO)
            rt.load_overworld(0x00FE, 0x23)
            pot_res = sc.run_potion_shop_rm0109(rt, None, "inj_pot")
            self.assertFalse(pot_res["passed"], "Rm $0109 with injected hdr0 dark bit should fail is_dark check")
            self.assertTrue(
                any(f["code"] in ("rm0109_is_dark_flag_set", "rm0109_dark_render") for f in pot_res["findings"]),
                f"Unexpected potion shop findings: {pot_res['findings']}",
            )


if __name__ == "__main__":
    unittest.main()

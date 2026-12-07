#!/usr/bin/env python3
"""Unit tests for VBlank black-line, mid-frame band, and active-display PPU DMA guards."""
from __future__ import annotations

import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Scripts/QA"))
sys.path.insert(0, str(ROOT / "Scripts/Agents"))

import lakesnes_gauntlet as lg  # noqa: E402
import scenarios as sc  # noqa: E402
import verify_claim_receipt as vcr  # noqa: E402
from scene_director import detectors as sd_detectors  # noqa: E402


def _make_rgba_frame(
    *,
    fill: tuple[int, int, int, int] = (40, 120, 60, 255),
    black_rows: range | list[int] = (),
) -> bytes:
    buf = bytearray(256 * 224 * 4)
    r, g, b, a = fill
    row_lit = bytes([r, g, b, a]) * 256
    row_blk = bytes([0, 0, 0, 255]) * 256
    blk_set = set(black_rows)
    for y in range(224):
        off = y * 256 * 4
        buf[off : off + 256 * 4] = row_blk if y in blk_set else row_lit
    return bytes(buf)


def _rgba_to_png(rgba: bytes) -> bytes:
    im = Image.frombytes("RGBA", (256, 224), rgba)
    bio = io.BytesIO()
    im.save(bio, format="PNG")
    return bio.getvalue()


class _FakeRuntime:
    def __init__(self, *, stats: dict, probe: dict, indoors: int = 0) -> None:
        self._stats = stats
        self._probe = probe
        self._indoors = indoors

    def hold_with_stats(self, _buttons: str, _frames: int) -> dict:
        return dict(self._stats)

    def u8(self, addr: int) -> int:
        if addr == sc.WRAM_INDOORS:
            return self._indoors
        return 0x23 if addr == sc.WRAM_AREA else 0

    def u16(self, _addr: int) -> int:
        return 0x0012

    def probe(self, with_pixels: bool = False) -> dict:
        return dict(self._probe)


class TestVblankAndTransferGuards(unittest.TestCase):
    def test_01_gauntlet_shim_compiles_with_active_display_ppu_dma_fields(self) -> None:
        lib = lg.compile_shim()
        self.assertIsNotNone(lib)
        st = lg.GauntletFrameStats()
        self.assertTrue(hasattr(st, "active_display_ppu_dma_bytes"))
        self.assertTrue(hasattr(st, "active_display_ppu_dma_pc"))
        self.assertTrue(hasattr(st, "active_display_ppu_dma_vpos"))
        self.assertTrue(hasattr(st, "active_display_ppu_dma_count"))

    def test_02_analyze_rgba_frame_detects_interior_midframe_black_band(self) -> None:
        clean = lg.analyze_rgba_frame(_make_rgba_frame())
        self.assertEqual(clean["leading_black_scanlines"], 0)
        self.assertEqual(clean["midframe_black_band_max_rows"], 0)
        self.assertEqual(clean["midframe_black_band_y"], -1)

        # Interior 4-line black band at y=40..43 (lit above and below)
        mid = lg.analyze_rgba_frame(_make_rgba_frame(black_rows=range(40, 44)))
        self.assertEqual(mid["leading_black_scanlines"], 0)
        self.assertEqual(mid["midframe_black_band_max_rows"], 4)
        self.assertEqual(mid["midframe_black_band_y"], 40)
        self.assertEqual(mid["midframe_black_rows_total"], 4)

        # Bottom border only (y=212..223) must NOT false-positive as an interior band
        bottom = lg.analyze_rgba_frame(_make_rgba_frame(black_rows=range(212, 224)))
        self.assertEqual(bottom["leading_black_scanlines"], 0)
        self.assertEqual(bottom["midframe_black_band_max_rows"], 0)

    def test_03_scene_director_black_bar_detector_catches_midframe_band(self) -> None:
        clean_res = sd_detectors.black_bar_detector(_rgba_to_png(_make_rgba_frame()))
        self.assertTrue(clean_res["passed"], clean_res)

        mid_res = sd_detectors.black_bar_detector(_rgba_to_png(_make_rgba_frame(black_rows=range(60, 65))))
        self.assertFalse(mid_res["passed"])
        self.assertEqual(mid_res["details"]["midframe_black_band_max_rows"], 5)
        self.assertEqual(mid_res["details"]["midframe_black_band_y"], 60)

    def test_04_scenarios_sweep_fails_on_active_ppu_dma_and_vblank_overrun(self) -> None:
        base_stats = {
            "frames": 10,
            "lag_frames": 0,
            "active_mc_avg": 50000.0,
            "active_mc_max": 60000,
            "vblank_end_vpos_max": 250,
            "midframe_forced_blank_lines_total": 0,
            "midframe_forced_blank_lines_max": 0,
            "forced_blank_pcs": [],
            "active_display_ppu_dma_count": 0,
            "active_display_ppu_dma_bytes_total": 0,
            "active_display_ppu_dma_pcs": [],
            "active_display_ppu_dma_vpos_min": 0,
        }
        # Active-display PPU DMA -> critical failure
        s_dma = dict(
            base_stats,
            active_display_ppu_dma_count=2,
            active_display_ppu_dma_bytes_total=512,
            active_display_ppu_dma_pcs=["$5EE400"],
            active_display_ppu_dma_vpos_min=4,
        )
        ctx_dma = sc.ScenarioCtx("t_dma", _FakeRuntime(stats=s_dma, probe={}), None, "unit")
        ctx_dma.sweep("walk", "R", 10)
        self.assertTrue(ctx_dma.has_failures())
        self.assertTrue(any(f["code"] == "walk_active_display_ppu_dma" and f["severity"] == "critical" for f in ctx_dma.findings))

        # VBlank overrun > 261 -> error failure (was warning!)
        s_vb = dict(base_stats, vblank_end_vpos_max=265)
        ctx_vb = sc.ScenarioCtx("t_vb", _FakeRuntime(stats=s_vb, probe={}), None, "unit")
        ctx_vb.sweep("walk", "R", 10)
        self.assertTrue(ctx_vb.has_failures())
        self.assertTrue(any(f["code"] == "walk_vblank_overrun" and f["severity"] == "error" for f in ctx_vb.findings))

    def test_05_check_lit_playable_catches_indoor_20_black_lines_and_midframe_band(self) -> None:
        # Indoors with 20 leading black lines (previously ignored below 48!)
        probe_ind = {
            "module": 0x07,
            "area": 0x23,
            "room": 0x0012,
            "bright_q": 0x0F,
            "ppu": {"forced_blank": 0},
            "pixels": lg.analyze_rgba_frame(_make_rgba_frame(black_rows=range(0, 20))),
        }
        ctx_ind = sc.ScenarioCtx("t_ind", _FakeRuntime(stats={}, probe=probe_ind, indoors=1), None, "unit")
        ctx_ind.check_lit_playable("room12")
        self.assertTrue(ctx_ind.has_failures())
        self.assertTrue(any(f["code"] == "room12_leading_black" for f in ctx_ind.findings))

        # Mid-frame black band of 3 scanlines at y=80..82
        probe_mid = {
            "module": 0x09,
            "area": 0x23,
            "room": 0x0000,
            "bright_q": 0x0F,
            "ppu": {"forced_blank": 0},
            "pixels": lg.analyze_rgba_frame(_make_rgba_frame(black_rows=range(80, 83))),
        }
        ctx_mid = sc.ScenarioCtx("t_mid", _FakeRuntime(stats={}, probe=probe_mid, indoors=0), None, "unit")
        ctx_mid.check_lit_playable("ow23")
        self.assertTrue(ctx_mid.has_failures())
        self.assertTrue(any(f["code"] == "ow23_midframe_black_band" for f in ctx_mid.findings))

    def test_06_verify_claim_receipt_rejects_new_live_transfer_keys(self) -> None:
        for bad_key in (
            "active_display_ppu_dma_count",
            "active_display_ppu_dma_bytes",
            "active_display_vram_writes",
            "midframe_forced_blank_events",
            "midframe_black_band_max_rows",
            "vblank_nmi_overrun_frames",
        ):
            with self.subTest(key=bad_key), tempfile.TemporaryDirectory() as td:
                rpath = Path(td) / "receipt.json"
                rpath.write_text(json.dumps({"passed": True, bad_key: 1}), encoding="utf-8")
                rep = vcr.verify_receipt(rpath)
                self.assertFalse(rep.passed, f"verify_claim_receipt must fail when {bad_key} == 1")

    def test_07_mesen_ppu_watchdog_lua_contract(self) -> None:
        lua_path = ROOT / "Scripts/Lua/ppu_transfer_watchdog.lua"
        self.assertTrue(lua_path.is_file())
        src = lua_path.read_text(encoding="utf-8")
        for needle in (
            "0x002100",
            "0x00420B",
            "0x002104",
            "0x002118",
            "0x002122",
            "midframe_forced_blank_events",
            "active_display_ppu_dma_count",
            "active_display_ppu_dma_bytes",
            "active_display_vram_writes",
            "vblank_nmi_overrun_frames",
        ):
            self.assertIn(needle, src)

    def test_08_default_tripwires_catch_ppu_transfer_and_midframe_blank_violations(self) -> None:
        import shutil
        import subprocess

        lua_bin = shutil.which("lua")
        if not lua_bin:
            self.skipTest("lua binary not installed")
        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td)
            driver = out_dir / "driver.lua"
            driver.write_text(
                f"""
local mem = {{
  [0x7E0010] = 0x09, -- Overworld
  [0x7E0011] = 0x00, -- Settled
  [0x7E0013] = 0x0F, -- Lit
  [0x7E001A] = 0x01,
  [0x7E001B] = 0x00,
  [0x7E008A] = 0x23,
  [0x7E00A0] = 0x00,
  [0x7E00A1] = 0x00,
  [0x004300] = 0x01, -- CPU->PPU DMA ch0
  [0x004301] = 0x18, -- $2118 VMDATAL
  [0x004302] = 0x00,
  [0x004303] = 0x80,
  [0x004304] = 0x5E,
  [0x004305] = 0x00,
  [0x004306] = 0x01, -- 256 bytes
}}
local ppu_state = {{ ["ppu.scanline"] = 230, ["ppu.cycle"] = 100, ["cpu.k"] = 0x5E, ["cpu.pc"] = 0xE410, ["ppu.forcedBlank"] = false, ["ppu.brightness"] = 15 }}
emu = {{
  memType = {{ snesMemory = 1, snesSpriteRam = 2 }},
  eventType = {{ nmi = 1, endFrame = 2, reset = 3, scriptEnded = 4 }},
  callbackType = {{ write = 1, exec = 2 }},
  cpuType = {{ snes = 1 }},
  read = function(addr, mtype)
    if mtype == 2 then return 0xF0 end
    return mem[addr] or 0
  end,
  getState = function() return ppu_state end,
  getRomInfo = function() return {{ name = "test.sfc" }} end,
  addEventCallback = function() end,
  addMemoryCallback = function() end,
  log = function() end,
}}
_G.OOS_TRIPWIRE_CONFIG = {{
  out_dir = {json.dumps(str(out_dir))},
  instance_id = "unit-ppu",
  warmup_frames = 1,
  rule_cooldown_frames = 0,
}}
local tw = dofile({json.dumps(str(ROOT / "Scripts/Lua/tripwires.lua"))})
-- Frame 1: arm playable & unblanked; VBlank DMA at sl=230 must NOT trigger
tw.on_inidisp_write(0x002100, 0x0F)
ppu_state["ppu.scanline"] = 230
tw.on_mdmaen_write(0x00420B, 0x01)
tw.on_nmi()
tw.on_end_frame()

-- Frame 2: active-display VRAM DMA at sl=6, CPU CGDATA write at sl=12, midframe blank at sl=18
mem[0x7E001A] = 0x02
ppu_state["ppu.scanline"] = 6
tw.on_mdmaen_write(0x00420B, 0x01)
ppu_state["ppu.scanline"] = 12
tw.on_direct_ppu_write(0x002122, 0x7F)
ppu_state["ppu.scanline"] = 18
tw.on_inidisp_write(0x002100, 0x80)
-- Blanked DMA at sl=30 must NOT trigger another active_display_ppu_dma
ppu_state["ppu.scanline"] = 30
tw.on_mdmaen_write(0x00420B, 0x01)
tw.on_nmi()
tw.on_end_frame()
""",
                encoding="utf-8",
            )
            proc = subprocess.run([lua_bin, str(driver)], capture_output=True, text=True, check=False)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            jsonl = out_dir / "tripwires.jsonl"
            self.assertTrue(jsonl.is_file(), "Expected tripwires.jsonl to be written")
            rows = [json.loads(line) for line in jsonl.read_text(encoding="utf-8").splitlines() if line.strip()]
            rules = [r["rule"] for r in rows]
            self.assertEqual(
                rules,
                ["active_display_ppu_dma", "active_display_ppu_write", "midframe_forced_blank"],
            )
            self.assertEqual(rows[0]["detail"]["scanline"], 6)
            self.assertEqual(rows[0]["detail"]["size"], 256)
            self.assertEqual(rows[0]["detail"]["reg"], "$2118")
            self.assertEqual(rows[0]["detail"]["pc"], "$5EE410")
            self.assertEqual(rows[1]["detail"]["scanline"], 12)
            self.assertEqual(rows[1]["detail"]["reg"], "$2122")
            self.assertEqual(rows[2]["detail"]["scanline"], 18)
            self.assertEqual(rows[2]["detail"]["reg"], "$2100")

    def test_09_native_session_exits_4_on_ppu_transfer_tripwire(self) -> None:
        import importlib.util
        import os

        ns_path = ROOT / "Scripts/Agents/native_session.py"
        spec = importlib.util.spec_from_file_location("native_session_under_test", ns_path)
        ns = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(ns)

        with tempfile.TemporaryDirectory() as td:
            run_dir = Path(td) / "run_ppu_fail"
            tw_dir = run_dir / "tripwires"
            tw_dir.mkdir(parents=True)
            (tw_dir / "tripwires.jsonl").write_text(
                json.dumps({"kind": "hit", "rule": "active_display_ppu_dma", "frame": 12, "reason": "test"}) + "\n",
                encoding="utf-8",
            )
            lock_dir = Path(td) / "locks"
            lock_dir.mkdir()
            rec_dir = Path(td) / "records"
            rec_dir.mkdir()
            old_env = dict(os.environ)
            try:
                os.environ["OOS_HEAVY_LOCK"] = str(lock_dir / "heavy.lock")
                os.environ["OOS_MESEN_LOCK"] = str(lock_dir / "mesen.lock")
                os.environ["OOS_NATIVE_SESSION_RECORDS_DIR"] = str(rec_dir)
                os.environ["OOS_NATIVE_RECORD"] = "0"
                os.environ["OOS_NATIVE_SPECTATE"] = "0"
                os.environ["OOS_FARM_HINT"] = "0"
                # Default: exit 4 when PPU transfer tripwire hit exists
                rc = ns.main([
                    "run", "--owner", "qa", "--purpose", "ppu-fail",
                    "--run-dir", str(run_dir), "--local",
                    "--", sys.executable, "-c", "pass",
                ])
                self.assertEqual(rc, ns.PPU_TRANSFER_EXIT_CODE)
                # Opt-out flag: preserves child exit 0
                rc_allow = ns.main([
                    "run", "--owner", "qa", "--purpose", "ppu-allow",
                    "--run-dir", str(run_dir), "--local",
                    "--allow-ppu-transfer-violations",
                    "--", sys.executable, "-c", "pass",
                ])
                self.assertEqual(rc_allow, 0)
            finally:
                os.environ.clear()
                os.environ.update(old_env)


if __name__ == "__main__":
    unittest.main()

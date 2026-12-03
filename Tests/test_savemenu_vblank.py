#!/usr/bin/env python3
"""Compiled 65816 + LakeSNES VBlank regression tests for SELECT SaveMenu ($00:FA06).

All LakeSNES cycle/VBlank/DMA metrics are labeled `unconfirmed_lakesnes_pending_mesen`.
"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
QA_DIR = ROOT / "Scripts" / "QA"
if str(QA_DIR) not in sys.path:
    sys.path.insert(0, str(QA_DIR))

import lakesnes_gauntlet as lg  # noqa: E402
import scenarios as sc  # noqa: E402

if __package__:
    from .gameplay_negative_control import negative_control
else:
    from gameplay_negative_control import negative_control

PROJECT_BUNDLE_ROM = Path(
    "/Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/rom"
)
RO_BASE_ROM = Path(
    os.environ.get("OOS_BASE_ROM")
    or (
        str(PROJECT_BUNDLE_ROM)
        if PROJECT_BUNDLE_ROM.is_file()
        else "/Users/scawful/src/hobby/oracle-of-secrets/Roms/oos168.sfc"
    )
)
WRAM_FRAME_B0 = 0x7E00B0
WRAM_SKIPOAM = 0x7E0710


def _pc_from_lorom(snes_addr: int) -> int:
    return ((snes_addr & 0x7F0000) >> 1) | (snes_addr & 0x7FFF)


class TestSaveMenuVBlank(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        if not RO_BASE_ROM.is_file():
            raise unittest.SkipTest(f"RO base ROM absent: {RO_BASE_ROM}")
        cls.lib = lg.compile_shim()
        cls._tmp = tempfile.TemporaryDirectory(prefix="oos-savemenu-vblank-")
        cls.built = lg.assemble_isolated_rom(RO_BASE_ROM, Path(cls._tmp.name))

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()

    def _boot_ow23(self, rom_bytes: bytes) -> tuple[lg.LakeSnesRuntime, bytes]:
        rt = lg.LakeSnesRuntime(rom_bytes, symbols=self.built.symbols)
        rt.__enter__()
        self.addCleanup(lambda: rt.__exit__(None, None, None))
        rt.boot_to_playable()
        rt.apply_writes(sc.DEFAULT_POST_INTRO_KALYXO)
        rt.load_overworld(0x00FE, 0x23)
        return rt, rt.save_state()

    def _open_savemenu_and_measure(self, rt: lg.LakeSnesRuntime, *, force_dirty: bool) -> list[dict[str, int]]:
        # Two frames of SELECT enter Module $0E/$0B; one additional frame drains the
        # pre-entry Overworld NMI before SaveMenu_PostRenderText executes.
        rt.step(2, "SELECT")
        rt.step(1)
        self.assertEqual(rt.u8(lg.WRAM_MODULE), 0x0E)
        self.assertEqual(rt.u8(lg.WRAM_SUB), 0x0B)

        frames: list[dict[str, int]] = []
        for idx in range(31):
            if force_dirty:
                rt.w8(0x7E0015, 1)  # CGRAM dirty (512 B)
                rt.w8(0x7E0016, 1)  # HUD BG3 dirty (330 B)
            st = rt.step(1)[0]
            frames.append({
                "frame": idx,
                "b0": rt.u8(WRAM_FRAME_B0),
                "skip_oam": rt.u8(WRAM_SKIPOAM),
                "mode14": rt.u8(0x7E0014),
                "mode17": rt.u8(0x7E0017),
                "fb": int(st.midframe_forced_blank_lines),
                "vb": int(st.vblank_end_vpos),
                "dma": int(st.nmi_dma_bytes),
            })
        return frames

    def _continue_to_ow23(self, rt: lg.LakeSnesRuntime) -> None:
        rt.step(12)
        rt.tap("A", 4, 16)
        rt._until(lambda: rt.u8(lg.WRAM_MODULE) == 0x09 and rt.u8(lg.WRAM_SUB) == 0x00, 120, 4)
        self.assertEqual(rt.u8(lg.WRAM_MODULE), 0x09)
        self.assertEqual(rt.u8(lg.WRAM_SUB), 0x00)
        self.assertEqual(rt.u8(WRAM_SKIPOAM), 0)

    def test_01_hook_and_bank68_placement(self) -> None:
        handler = self.built.symbols.get("Oracle_SaveMenu_PostRenderText") or self.built.symbols.get("SaveMenu_PostRenderText")
        self.assertIsNotNone(handler, "SaveMenu_PostRenderText symbol missing")
        assert handler is not None
        self.assertGreaterEqual(handler, 0x688000)
        self.assertLess(handler, 0x68F000)
        pc_hook = _pc_from_lorom(0x00FA06)
        # JSL SaveMenu_PostRenderText|$800000 : NOP
        self.assertEqual(self.built.rom_bytes[pc_hook], 0x22)
        self.assertEqual(self.built.rom_bytes[pc_hook + 4], 0xEA)

    def test_02_select_savemenu_plain_and_forced_dirty_stay_inside_vblank(self) -> None:
        rt, ow23_state = self._boot_ow23(self.built.rom_bytes)

        # A. Plain SELECT across SaveMenu frames 0..30 [unconfirmed_lakesnes_pending_mesen]
        plain = self._open_savemenu_and_measure(rt, force_dirty=False)
        for row in plain:
            self.assertEqual(row["fb"], 0, f"Plain frame {row['frame']} had forced blank: {row}")
            self.assertLessEqual(row["vb"], 253, f"Plain frame {row['frame']} vblank overrun: {row}")
            self.assertLessEqual(row["dma"], 3450, f"Plain frame {row['frame']} DMA exceeded 3450 B: {row}")
        self.assertTrue(
            any(row["skip_oam"] != 0 for row in plain if row["mode17"] != 0 or (row["mode14"] != 0 and row["b0"] < 3)),
            "Expected $7E0710 != 0 during RenderText/opening Stripes14 frames",
        )
        self._continue_to_ow23(rt)

        # B. SELECT with $15=1 (CGRAM) + $16=1 (HUD) forced dirty every frame
        rt.load_state(ow23_state)
        dirty = self._open_savemenu_and_measure(rt, force_dirty=True)
        for row in dirty:
            self.assertEqual(row["fb"], 0, f"Dirty frame {row['frame']} had forced blank: {row}")
            self.assertLessEqual(row["vb"], 253, f"Dirty frame {row['frame']} vblank overrun: {row}")
            self.assertLessEqual(row["dma"], 3450, f"Dirty frame {row['frame']} DMA exceeded 3450 B: {row}")
        self._continue_to_ow23(rt)

    def test_03_unhooked_vanilla_stz_0710_reproduces_vblank_overrun(self) -> None:
        pc_hook = _pc_from_lorom(0x00FA06)
        # STZ $16 : STZ $0710
        with negative_control(lg, self.built.rom_bytes, pc_hook, bytes.fromhex("64169C1007")) as unhooked:
            rt, _ = self._boot_ow23(unhooked)
        rows = self._open_savemenu_and_measure(rt, force_dirty=False)
        self.assertTrue(
            any(row["vb"] > 253 and row["dma"] > 3450 for row in rows),
            f"Expected vanilla unhooked SaveMenu to exceed VBlank/3450B DMA, got max vb={max(r['vb'] for r in rows)} max dma={max(r['dma'] for r in rows)}",
        )


if __name__ == "__main__":
    unittest.main()

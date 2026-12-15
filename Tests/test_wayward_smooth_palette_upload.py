#!/usr/bin/env python3
"""Compiled 65816 LakeSNES regression test for smooth-scroll MainPalette CGRAM upload:
- When smooth-scrolling into Wayward Village ($23, MainPal $0A) from Loom Beach
  ($33, MainPal $00), CheckForChangeGraphicsTransitionLoad calls
  Palette_OverworldBgMain2 (writing $7EC300/$7EC500) and MUST increment $15 so
  NMI uploads the new MainPalette + BGColor to PPU CGRAM on the very next VBlank
  instead of leaving PPU CGRAM on stale MainPal $00 (tan + royal blue) for 6 frames.
- On the .mosaic branch ($11 == $0F), $15 must remain 0 (mosaic reloads overlays
  and fades up later).
"""
from __future__ import annotations

import os
import struct
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_expanded_rooms_and_entrances as er_test  # noqa: E402
import test_oosx_stage_a_expansion as oosx_t  # noqa: E402
import test_post_b1_progression_and_fixes as pb1  # noqa: E402


def _snes2pc(addr: int) -> int:
    return (((addr >> 16) & 0x7F) << 15) | (addr & 0x7FFF)


class WaywardSmoothPaletteUploadTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lib = pb1.get_lakesnes_lib()
        env_rom = os.environ.get("OOS_SMOOTH_PAL_COMPILED_ROM")
        env_sym = os.environ.get("OOS_SMOOTH_PAL_COMPILED_SYM")
        cls._tmp = None
        if env_rom and env_sym and Path(env_rom).is_file() and Path(env_sym).is_file():
            cls.rom_bytes = Path(env_rom).read_bytes()
            cls.labels = pb1.parse_wla_symbols(Path(env_sym))
            return

        asar = er_test.find_asar()
        src_rom = er_test.find_base_rom()
        yaze_proj = er_test.DEFAULT_YAZE_PROJECT if er_test.DEFAULT_YAZE_PROJECT.is_file() else None
        if src_rom is None and yaze_proj is not None and (yaze_proj.parent / "rom").is_file():
            src_rom = yaze_proj.parent / "rom"
        if not asar or not src_rom:
            raise unittest.SkipTest("asar or base ROM missing")
        cls._tmp = tempfile.TemporaryDirectory(prefix="oos-smooth-pal-")
        tdir = Path(cls._tmp.name)
        rom_path, _sym_path, labels, _log = er_test.build_assembled_rom(
            tdir / "asm_build", src_rom, asar, project_yaze=yaze_proj
        )
        cls.rom_bytes = rom_path.read_bytes()
        cls.labels = labels

    @classmethod
    def tearDownClass(cls):
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def _label(self, name: str) -> int:
        return self.labels.get(f"Oracle_{name}") or self.labels[name]

    def _cpu(self) -> oosx_t.SramFullRomCpu:
        if not self.lib:
            self.skipTest("LakeSNES C library unavailable")
        return oosx_t.SramFullRomCpu(self.lib, self.rom_bytes, self.labels)

    def _call_check_transition_load(self, submode: int, *, old_main: int = 0x00, dest_area: int = 0x23) -> tuple[oosx_t.SramFullRomCpu, int]:
        """Run CheckForChangeGraphicsTransitionLoad ($28:xxxx, RTS) via a tiny JSR+RTL trampoline in WRAM."""
        fn = self._label("CheckForChangeGraphicsTransitionLoad")
        bank = (fn >> 16) & 0xFF
        addr16 = fn & 0xFFFF
        cpu = self._cpu()
        # Stub out animation decompression / boat callbacks so we isolate palette + $15 behavior
        for stub_name in (
            "Oracle_SpecialOverworldAnimationDecompress",
            "Oracle_CheckForChangeGraphicsNormalLoadBoat",
            "DecompOwAnimatedTiles",
        ):
            if stub_name in self.labels:
                cpu.add_rtl_stub(self.labels[stub_name], stub_name)
        # Avoid animated-sheet reload by matching AnimatedTileGFXSet ($0AB8/table) to $07
        anim_wram = self.labels.get("Oracle_AnimatedTileGFXSet") or self.labels.get("AnimatedTileGFXSet") or 0x0AB8
        cpu.put(anim_wram, 0x07)
        cpu.put(0x0010, 0x09)
        cpu.put(0x0011, submode)
        cpu.put(0x0015, 0x00)
        cpu.put(0x001B, 0x00)
        cpu.put(0x008A, dest_area)
        cpu.put(0x040A, dest_area)
        cpu.put(0x0AB3, old_main)
        cpu.put(0x0AA8, 0x00)
        cpu.put(0x0AA9, 0x00)
        cpu.put(0x7EE000, 12)  # Clear midday noon (no tint)
        cpu.put(0x7EE001, 0)

        # Place JSR abs / RTL trampoline in WRAM? No, JSR is intra-bank!
        # Instead call NewOverworld_FinishTransGfx? No, just push bank+addr or stub LoadTransMainGFX!
        # Even cleaner: call NewOverworld_FinishTransGfx with TransGFXModuleFrame=0 and LoadTransMainGFX/BlockGFXCheck stubbed?
        # Wait: CheckForChangeGraphicsTransitionLoad is in Bank `bank`, and our SramFullRomCpu.call() runs JSL!
        # Place `PHB : PHK : PLB : JSR CheckForChangeGraphicsTransitionLoad : PLB : RTL`? No, must be in `bank`.
        # Use `NewOverworld_FinishTransGfx` (which IS a JSL entry in `bank`!) with TransGFXModuleFrame=0,
        # OR push a return PC onto stack and run_until!
        # Let's check: NewOverworld_FinishTransGfx ($28) calls CheckForChangeGraphicsTransitionLoad then LoadTransMainGFX.
        # We can use cpu.run_until by setting PC=fn and pushing an RTL-stub return address in bank `bank`!
        # Better: push a 2-byte RTS target pointing to an RTL ($6B) byte in bank `bank`!
        rom_bank_pc = _snes2pc(bank << 16)
        rtl_off = self.rom_bytes.find(b"\x6b", rom_bank_pc, rom_bank_pc + 0x8000)
        assert rtl_off != -1, f"No RTL opcode found in bank ${bank:02X}"
        rtl_snes16 = (rtl_off & 0x7FFF) | 0x8000
        # Push (rtl_snes16 - 1) onto stack? Wait: cpu.call() pushes its own RTL return address;
        # we can just invoke via a small helper? Let's write a 6-byte stub in WRAM $7E1F00:
        #   PHB / LDA #bank / PHA / PLB / PEA #(rtl_snes16 - 1) / JML fn
        # When fn executes RTS -> jumps to rtl_snes16 in `bank` -> executes RTL -> returns to cpu.call()!
        tramp = 0x7E1F00
        code_clean = bytes([
            0xF4, (rtl_snes16 - 1) & 0xFF, ((rtl_snes16 - 1) >> 8) & 0xFF,  # PEA #(rtl-1)
            0x5C, addr16 & 0xFF, (addr16 >> 8) & 0xFF, bank,                # JML fn
        ])
        for i, b in enumerate(code_clean):
            cpu.put(tramp + i, b)
        cpu.call(tramp, db=bank, m8=True, x8=True)
        return cpu, cpu.get(0x0015)

    def test_smooth_scroll_to_wayward_updates_main_pal_and_sets_cgram_upload_flag(self):
        cpu, flag15 = self._call_check_transition_load(submode=0x01, old_main=0x00, dest_area=0x23)
        self.assertEqual(cpu.get(0x0AB3), 0x0A, "Wayward Village ($23) must switch $0AB3 -> $0A")
        self.assertGreater(
            flag15,
            0,
            "Smooth-scroll MainPalette/BGColor update MUST increment $15 so PPU CGRAM uploads immediately",
        )
        # Verify BG3 low (red cottage roof & cream wall palette) in $7EC500 matches Bank $45 MainPal $0A
        src_off = _snes2pc(0x45F400) + (0x0A - 6) * 70 + 14  # row 1 = BG3 low
        expected_bg3 = list(struct.unpack_from("<7H", self.rom_bytes, src_off))
        actual_c5 = [
            cpu.get(0x7EC562 + i * 2) | (cpu.get(0x7EC562 + i * 2 + 1) << 8)
            for i in range(7)
        ]
        actual_c3 = [
            cpu.get(0x7EC362 + i * 2) | (cpu.get(0x7EC362 + i * 2 + 1) << 8)
            for i in range(7)
        ]
        self.assertEqual(actual_c5, expected_bg3, "Live CGRAM mirror $7EC562..$7EC56F must hold MainPal $0A BG3 lo")
        self.assertEqual(actual_c3, expected_bg3, "Palette buffer $7EC362..$7EC36F must hold MainPal $0A BG3 lo")
        self.assertEqual(cpu.cpu.sp, 0x01FF, "Stack must remain balanced")

    def test_mosaic_branch_keeps_cgram_upload_flag_zero(self):
        cpu, flag15 = self._call_check_transition_load(submode=0x0F, old_main=0x00, dest_area=0x23)
        self.assertEqual(cpu.get(0x0AB3), 0x0A)
        self.assertEqual(flag15, 0, "Mosaic branch ($11=$0F) must NOT increment $15 while screen is mosaicked/fading")
        self.assertEqual(cpu.cpu.sp, 0x01FF)


if __name__ == "__main__":
    unittest.main()

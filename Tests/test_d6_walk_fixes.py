"""Regression tests for D6 Goron Mines natural-walk ASM fixes.

Covers:
1. Dungeons/hot_floor.asm: TileBehavior_HotFloor relocated to $07FFD4..$07FFF6
   (35 B, strictly past SkyElev_Bank07Bridges at $07FFC0..$07FFD3 and <= $080000),
   preserving its trailing .safe (REP #$20 : RTS) so $DE hot-floor contact while
   riding a minecart / Goron / Garo / airborne cannot crash into SkyElev bridges.
2. Sprites/Objects/minecart.asm: Minecart_MoveNorth and Minecart_MoveSouth call
   Minecart_DragPlayerVert (Bank $6C) which offsets SprCachedX by +$0002 around
   DragPlayer and restores SprCachedX before camera/stop-position handling,
   preventing Link's left vertical probe from snagging on 16px vertical passages.
"""
from __future__ import annotations

from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
HOT_FLOOR_ASM = ROOT / "Dungeons/hot_floor.asm"
SKY_ELEV_ASM = ROOT / "Dungeons/sky_elevation.asm"
MINECART_ASM = ROOT / "Sprites/Objects/minecart.asm"


class HotFloorBank07LayoutTest(unittest.TestCase):
    def test_hot_floor_clears_sky_elev_bank07_bridges(self):
        hot_src = HOT_FLOOR_ASM.read_text()
        sky_src = SKY_ELEV_ASM.read_text()

        m_sky_org = re.search(r"org\s+\$([0-9A-Fa-f]+)\s*;\s*@hook[^\n]*SkyElev_Bank07Bridges", sky_src)
        m_sky_end = re.search(r"SkyElev_Bridge_ForcedDropPit:[\s\S]*?assert\s+pc\(\)\s*==\s*\$([0-9A-Fa-f]+)", sky_src)
        self.assertIsNotNone(m_sky_org, "SkyElev_Bank07Bridges org missing")
        self.assertIsNotNone(m_sky_end, "SkyElev_Bank07Bridges end assert missing")
        sky_start = int(m_sky_org.group(1), 16)
        sky_end = int(m_sky_end.group(1), 16)

        m_hot_org = re.search(r"org\s+\$([0-9A-Fa-f]+)[^\n]*\n(?:;[^\n]*\n)*TileBehavior_HotFloor:", hot_src)
        self.assertIsNotNone(m_hot_org, "TileBehavior_HotFloor org missing")
        hot_start = int(m_hot_org.group(1), 16)

        asar = shutil.which("asar")
        self.assertIsNotNone(asar, "asar not on PATH")
        stub = (
            "lorom\n"
            "TileDetection_SpikeFloor = $07DDCA\n"
            f'incsrc "{HOT_FLOOR_ASM}"\n'
            "org $07FFD4\n"
            "print \"HOT_END=\", hex(TileBehavior_HotFloor_End)\n"
        )
        # Assemble hot_floor.asm directly and verify its compiled footprint
        src_body = hot_src.replace("TileBehavior_HotFloor:\n{", "TileBehavior_HotFloor:\n{").replace(
            "\n}\nassert pc() <= $080000", "\n}\nTileBehavior_HotFloor_End:\nassert pc() <= $080000"
        )
        with tempfile.TemporaryDirectory() as td:
            asm_path = Path(td) / "hot_floor_test.asm"
            rom_path = Path(td) / "hot_floor_test.sfc"
            asm_path.write_text(
                "lorom\n"
                "TileDetection_SpikeFloor = $07DDCA\n"
                + src_body
                + '\nprint "HOT_START=", hex(TileBehavior_HotFloor)\n'
                + 'print "HOT_END=", hex(TileBehavior_HotFloor_End)\n'
            )
            rom_path.write_bytes(b"\xFF" * 0x100000)
            proc = subprocess.run([asar, "--no-title-check", str(asm_path), str(rom_path)],
                                  capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            m_s = re.search(r"HOT_START=([0-9A-Fa-f]+)", proc.stdout)
            m_e = re.search(r"HOT_END=([0-9A-Fa-f]+)", proc.stdout)
            self.assertIsNotNone(m_s, proc.stdout)
            self.assertIsNotNone(m_e, proc.stdout)
            compiled_start = int(m_s.group(1), 16)
            compiled_end = int(m_e.group(1), 16)
            self.assertEqual(compiled_start, hot_start)
            self.assertGreaterEqual(compiled_start, sky_end,
                                    f"HotFloor ${compiled_start:06X} overlaps SkyElev [${sky_start:06X}, ${sky_end:06X})")
            self.assertLessEqual(compiled_end, 0x080000)
            # Verify .safe ends with REP #$20 (C2 20) : RTS (60) intact in compiled ROM
            rom_bytes = rom_path.read_bytes()
            pc_end = 0x038000 + (compiled_end - 0x078000)
            self.assertEqual(rom_bytes[pc_end - 3 : pc_end], bytes([0xC2, 0x20, 0x60]))


class MinecartDragPlayerVertTest(unittest.TestCase):
    def test_north_and_south_call_drag_player_vert(self):
        src = MINECART_ASM.read_text()
        for fn in ("Minecart_MoveNorth", "Minecart_MoveSouth"):
            start = src.index(f"{fn}:\n  {{")
            end = src.index("\n  }", start)
            body = src[start:end]
            self.assertIn("JSL Minecart_DragPlayerVert", body, f"{fn} must call Minecart_DragPlayerVert")
            self.assertNotIn("JSL DragPlayer", body, f"{fn} must not call bare DragPlayer directly")

    def test_drag_player_vert_compiles_with_exact_restore_abi(self):
        src = MINECART_ASM.read_text()
        start = src.index("Minecart_DragPlayerVert:\n{")
        end = src.index("\n}", start) + 2
        body = src[start:end]

        asar = shutil.which("asar")
        self.assertIsNotNone(asar, "asar not on PATH")
        with tempfile.TemporaryDirectory() as td:
            asm_path = Path(td) / "drag_vert.asm"
            rom_path = Path(td) / "drag_vert.sfc"
            asm_path.write_text(
                "lorom\n"
                "SprCachedX = $0FD8\n"
                "DragPlayer = $31820D\n"
                "org $6CCDF4\n"
                + body
                + "\nMinecart_DragPlayerVert_End:\n"
                + 'print "SIZE=", dec(Minecart_DragPlayerVert_End-Minecart_DragPlayerVert)\n'
            )
            rom_path.write_bytes(b"\x00" * 0x400000)
            proc = subprocess.run([asar, "--no-title-check", str(asm_path), str(rom_path)],
                                  capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            rom_bytes = rom_path.read_bytes()
            pc = (0x6C & 0x7F) * 0x8000 + (0xCDF4 - 0x8000)
            # REP #$20 : LDA $0FD8 : PHA : CLC : ADC #$0002 : STA $0FD8 :
            # SEP #$20 : JSL $31820D : REP #$20 : PLA : STA $0FD8 : SEP #$30 : RTL
            expected = bytes([
                0xC2, 0x20, 0xAD, 0xD8, 0x0F, 0x48, 0x18, 0x69, 0x02, 0x00,
                0x8D, 0xD8, 0x0F, 0xE2, 0x20, 0x22, 0x0D, 0x82, 0x31, 0xC2,
                0x20, 0x68, 0x8D, 0xD8, 0x0F, 0xE2, 0x30, 0x6B,
            ])
            self.assertEqual(rom_bytes[pc : pc + len(expected)], expected)


if __name__ == "__main__":
    unittest.main()

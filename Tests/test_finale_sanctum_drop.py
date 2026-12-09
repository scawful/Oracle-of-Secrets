#!/usr/bin/env python3
"""Finale hand-off into Sanctum $0000 (finale proof 2026-12-09, RC 44f26ff6).

1. After the Song of Healing, Kydreeok room $0002 opens a plate pit whose holewarp
   ($00) is the only way into Ganondorf's Sanctum. Room $0002 has $0414 == 3, and
   SkyElev_TryUpperDrop_Near's $0414 == 3 fallback turned the fall into a hop onto
   $EE=1 (Map B there is all $1C, the vanilla BG1 overlay mask). Fix A (decisions.org
   2026-12-09 item 10): soft drops only run with ElevFlag_DualTierSky. No $0414 == 3
   room has a pit over walkable Map B (z3ed dungeon-tile-types scan, RC 6d04f1e5).
2. Ganondorf's collapse pits in $0000 must cost a heart and respawn in $0000
   (like the Keep's $012C), not drop Link to the Fortress shaft via holewarp $10.
   $0002 must stay out of the table, or its plate would never warp.

Optional compiled check: set OOS_FINALE_ROM to a built ROM with its .sym beside it.
"""
from __future__ import annotations

import os
import re
import struct
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


def _try_upper_drop() -> str:
    asm = (REPO / "Dungeons/sky_elevation.asm").read_text()
    m = re.search(r"SkyElev_TryUpperDrop_Near:\n\{(.*?)\n\}", asm, flags=re.S)
    assert m, "SkyElev_TryUpperDrop_Near not found"
    return m.group(1)


def _pit_rooms() -> list[int]:
    asm = (REPO / "Dungeons/sky_pit_damage.asm").read_text()
    m = re.search(r"RoomsWithPitDamage_Ext:(.*?)RoomsWithPitDamage_Ext_end:", asm, flags=re.S)
    assert m, "RoomsWithPitDamage_Ext not found"
    body = re.sub(r";[^\n]*", "", m.group(1))
    body = re.sub(r"Glacia_PitRooms(_end)?:", "", body)
    return [int(w, 16) for w in re.findall(r"\$([0-9A-Fa-f]{4})", body)]


class FinaleSanctumDropTests(unittest.TestCase):
    def test_soft_drop_needs_dual_tier_sky(self) -> None:
        body = _try_upper_drop()
        self.assertNotIn("$7E0414", body, "the $0414 == 3 fallback must stay gone (fix A)")
        self.assertRegex(body, r"BIT\.b #!ElevFlag_DualTierSky : BEQ \.no\n(?:\s*;[^\n]*\n)*\s*JSR SkyElev_ProbeCenter_Near")

    def test_soft_drop_executes_only_in_dual_tier_rooms(self) -> None:
        """Compile sky_elevation.asm into a stub ROM and run the $07:8867 pit hook in LakeSnes."""
        import shutil
        import subprocess
        import sys
        import tempfile

        if str(REPO / "Tests") not in sys.path:
            sys.path.insert(0, str(REPO / "Tests"))
        from d4_compiled_fight_check import Fixture, load_lakesnes_lib

        asar = shutil.which("asar") or str(REPO / "asar/asar")
        if not Path(asar).exists():
            self.skipTest("asar binary not available")
        rom = bytearray(0x400000)

        def write_snes(addr: int, data: bytes) -> None:
            pc = ((addr >> 16) & 0x7F) * 0x8000 + (addr & 0x7FFF)
            rom[pc:pc + len(data)] = data

        pit_src = (REPO / "Dungeons/sky_pit_damage.asm").read_text(encoding="utf-8")
        for m in re.finditer(r"assert read2\(\$([0-9A-F]{6})\)\s*==\s*\$([0-9A-F]{4})", pit_src):
            write_snes(int(m.group(1), 16), struct.pack("<H", int(m.group(2), 16)))
        write_snes(0x0794A5, bytes([0xA2, 0x70, 0x00, 0xA5, 0xA0, 0xDF, 0x0C, 0x99, 0x00, 0xF0, 0x52, 0xCA, 0xCA, 0x10, 0xF6]))
        for addr, data in (  # preimages asserted by d6_hub_gate / sky_elevation (as in test_sky_room_sky_fixes)
            (0x01BEAF, bytes([0x9F, 0x41, 0x20, 0x7F, 0x9F, 0x81, 0x20, 0x7F])),
            (0x01BF47, bytes([0x9F, 0x41, 0x20, 0x7F])),
            (0x02BB7B, bytes([0xC2, 0x20, 0xA5, 0xE2, 0x85, 0xE0, 0xA5, 0xE8, 0x85, 0xE6, 0xE2, 0x20, 0x60])),
            (0x028EC3, bytes([0xC9, 0xA7, 0xF0, 0x11, 0xC6, 0xA4, 0xA9, 0x01, 0x8D, 0xA0, 0x04])),
            (0x078867, bytes([0xA9, 0x01, 0x85, 0x5D, 0xA9, 0x04, 0x85, 0x5E])),
            (0x07886F, bytes([0xDB])),  # STP after the hook returns
            (0x079427, bytes([0x64, 0x50, 0x64, 0x46])),
            (0x079520, bytes([0x8B, 0x4B, 0xAB, 0x22, 0x8E, 0xA1, 0x0D])),
            (0x0987A0, bytes([0x22, 0xED, 0xD4, 0x00])),
            (0x07D998, bytes([0x54, 0xDC, 0x54, 0xDC, 0x54, 0xDC, 0x54, 0xDC])),
        ):
            write_snes(addr, data)
        wrapper = f"""lorom
incsrc "{REPO / 'Config/feature_flags.asm'}"
!DISABLE_ITEMS = 0
!ENABLE_D5_GLACIA_CHUTES = 0
!ROCS_CAPE_BOOST_FRAMES = 52
namespace Oracle
{{
incsrc "{REPO / 'Core/link.asm'}"
incsrc "{REPO / 'Core/sram.asm'}"
incsrc "{REPO / 'Core/symbols.asm'}"
incsrc "{REPO / 'Core/sprite_macros.asm'}"
incsrc "{REPO / 'Sprites/sprite_registry_ids.asm'}"
RocsCape_Bank65End = $65EB00
ItemReceipt_KeepGoldstar = $098650
org $098650 : RTL
org $02B5DC : RTL
org $0DA18E : RTL
org $1E8B11 : RTL
org $33F000
SkyRoom_BlankOrPipe:
  LDA.w #$1D00 : RTL
SkyRoom_CliffRemap:
  dw $0000
SkyRoom_Clouds:
  dw $0000, $0000
SkyRoom_CloudsEnd:
org $6C8000
OOSR2_WriteRoomFlags:
  RTL
org $65E000
RocsCape_ContextEligible_Long:
RocsCape_IsActive:
RocsCape_ApplyUpdraftBoost:
RocsCape_Clear:
  RTL
org $34F000
Sprite_SeaUrchin_Long:
Sprite_SeaUrchin_Prep:
Sprite_RotatingTrack_Long:
Sprite_RotatingTrack_Prep:
Sprite_LeverSwitch_Long:
Sprite_LeverSwitch_Prep:
  RTL
incsrc "{REPO / 'Dungeons/d6_hub_gate.asm'}"
incsrc "{REPO / 'Dungeons/sky_pit_damage.asm'}"
incsrc "{REPO / 'Dungeons/sky_elevation.asm'}"
}}
"""
        with tempfile.TemporaryDirectory(prefix="oos-finale-drop-") as td:
            rom_path, asm_path = Path(td) / "t.sfc", Path(td) / "w.asm"
            rom_path.write_bytes(rom)
            asm_path.write_text(wrapper, encoding="utf-8")
            proc = subprocess.run([asar, "--no-title-check", str(asm_path), str(rom_path)],
                                  cwd=str(REPO), capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, f"asar failed:\n{proc.stdout}\n{proc.stderr}")
            out_rom = rom_path.read_bytes()
        lib = load_lakesnes_lib()
        lx, ly = 0x0170, 0x00A0  # Link's centre cell -> ((ly+16)>>3)*64 + (lx+8)>>3
        cell = ((ly + 16) >> 3) * 64 + ((lx + 8) >> 3)

        def run(elev_flags: int, bg2_mode: int, map_b: int) -> tuple[int, int]:
            fx = Fixture(lib, out_rom, {})
            for addr, val in ((0x7E001B, 1), (0x7E00EE, 0), (0x7E005D, 0), (0x7E0414, bg2_mode),
                              (0x7F5FB3, elev_flags), (0x7F5FB5, 0), (0x7EF34D, 0),
                              (0x7E0022, lx & 0xFF), (0x7E0023, lx >> 8), (0x7E0020, ly & 0xFF), (0x7E0021, ly >> 8),
                              (0x7F2000 + cell, 0x20), (0x7F3000 + cell, map_b)):
                fx.write(addr, val)
            fx.cpu.k, fx.cpu.pc, fx.cpu.db, fx.cpu.dp, fx.cpu.sp = 0x07, 0x8867, 0x07, 0, 0x01FF
            fx.cpu.mf = fx.cpu.xf = True
            fx.cpu.e = fx.cpu.stopped = False
            for _ in range(5000):
                if fx.cpu.stopped:
                    break
                lib.cpu_runOpcode(fx.p)
            self.assertTrue(fx.cpu.stopped, "pit hook did not return")
            return fx.read(0x7E00EE), fx.read(0x7E005D)

        self.assertEqual(run(0x02, 0, 0x00), (1, 2), "DualTierSky room over a walkable deck must still soft-drop")
        self.assertEqual(run(0x02, 0, 0x20), (0, 1), "DualTierSky over open sky is a real pit")
        self.assertEqual(run(0x00, 3, 0x1C), (0, 1), "$0002 plate ($0414=3, Map B $1C) must fall to its holewarp")
        self.assertEqual(run(0x00, 3, 0x00), (0, 1), "no soft drop in non-sky $0414=3 rooms (fix A)")

    def test_sanctum_pits_respawn_and_kydreeok_plate_warps(self) -> None:
        rooms = _pit_rooms()
        self.assertIn(0x0000, rooms, "Sanctum $0000 collapse pits must use pit damage")
        self.assertIn(0x012C, rooms)
        self.assertNotIn(0x0002, rooms, "Kydreeok $0002 plate must keep its holewarp to $0000")
        asm = (REPO / "Dungeons/sky_pit_damage.asm").read_text()
        on = int(re.search(r"!PIT_DAMAGE_EXT_WORDS = (\d+)\n\s*else", asm).group(1))
        off = int(re.search(r"else[^\n]*\n(?:\s*;[^\n]*\n)*\s*!PIT_DAMAGE_EXT_WORDS = (\d+)", asm).group(1))
        # rooms holds both branches: Glacia on (5 rooms) and off (AF/BF only).
        self.assertEqual(on, len(rooms) - 2)
        self.assertEqual(off, len(rooms) - 5)

    @unittest.skipUnless(os.environ.get("OOS_FINALE_ROM"), "OOS_FINALE_ROM not set")
    def test_compiled_table(self) -> None:
        rom_path = Path(os.environ["OOS_FINALE_ROM"])
        rom = rom_path.read_bytes()
        labels = {}
        for line in rom_path.with_suffix(".sym").read_text(errors="replace").splitlines():
            parts = line.split()
            if len(parts) == 2 and re.fullmatch(r"[0-9A-Fa-f]{2}:[0-9A-Fa-f]{4}", parts[0]):
                labels.setdefault(parts[1].removeprefix("Oracle_"), int(parts[0].replace(":", ""), 16))

        def pc(addr: int) -> int:
            return ((addr >> 16) & 0x7F) * 0x8000 + (addr & 0x7FFF)

        start, end = pc(labels["RoomsWithPitDamage_Ext"]), pc(labels["RoomsWithPitDamage_Ext_end"])
        words = [struct.unpack_from("<H", rom, o)[0] for o in range(start, end, 2)]
        self.assertIn(0x0000, words)
        self.assertNotIn(0x0002, words)


if __name__ == "__main__":
    unittest.main()

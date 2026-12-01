#!/usr/bin/env python3
"""D1 $5B giant props: room-only sheet swap + OOSO draw objects $01F/$020.

Source checks run always. Compiled checks need OOS_TEST_ROM / OOS_TEST_SYM:
  - WallSel_RemapBg returns the props stream for sheet $24 in room $5B only.
  - OOSO entries $01F/$020 point at the builder's bytecode and collision grids.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(ROOT / "Scripts/Generate"))
import test_shrine_origins as tso  # noqa: E402

PROPS = ROOT / "Data/graphics/d1_giant_props"
OBJ = ROOT / "Dungeons/Objects/Data"


def _pc(addr: int) -> int:
    return ((addr >> 16) & 0x7F) * 0x8000 + (addr & 0x7FFF)


class GiantPropsSourceTests(unittest.TestCase):
    def test_builder_outputs_current(self) -> None:
        proc = subprocess.run([sys.executable, str(ROOT / "Scripts/Generate/build_d1_giant_props.py"), "--check"],
                              capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

    def test_sheet_keeps_24_tiles_50_51_and_objects_match_layout(self) -> None:
        lay = json.loads((PROPS / "layout.json").read_text())
        used = {c["tile"] for p in lay["props"] for r in p["cells"] for c in r if c}
        self.assertNotIn(50, used)
        self.assertNotIn(51, used)
        self.assertEqual(len(used) + 2, lay["tiles_used"])
        kit = json.loads((ROOT / "Dungeons/Data/kits/d1_giant_arena.kit.json").read_text())
        rs = kit["room_sheets"][0]
        self.assertEqual((rs["room"], rs["slot"], rs["remap_from"], rs["keep_tiles"]), ("05B", 5, "0x24", [50, 51]))
        self.assertEqual(rs["decoded_sha256"], lay["sheet_sha256"])
        for p in lay["props"]:
            data = (OBJ / f"d1_giant_{p['name']}.bin").read_bytes()
            words = struct.unpack(f"<{len(data) // 2}H", data)
            i = 0
            for r in p["cells"]:
                self.assertEqual(words[i], 0x8000 | len(r))
                for k, c in enumerate(r):
                    w = words[i + 1 + k]
                    if c is None:
                        self.assertEqual(w, 0)
                    else:
                        self.assertEqual(w & 0x3FF, 0x140 + c["tile"])
                        self.assertEqual((w >> 10) & 7, p["palette_row"])
                        self.assertEqual((w >> 14) & 1, int(c["hflip"]))
                        self.assertEqual(w & 0xA000, 0)  # no vflip, no priority
                i += 1 + len(r)
            self.assertEqual(words[i:], (0,))
            grid = (OBJ / f"d1_giant_{p['name']}.grid.bin").read_bytes()
            self.assertEqual(grid[:2], bytes([len(p["cells"][0]), len(p["cells"])]))

    def test_catalog_entries(self) -> None:
        doc = json.loads((ROOT / "Data/dungeons/expanded_objects.json").read_text())
        by_id = {o["id"]: o for o in doc["objects"]}
        self.assertEqual(by_id["0x01F"]["slug"], "d1.giant_acorn")
        self.assertEqual(by_id["0x020"]["slug"], "d1.giant_leaf")
        self.assertEqual((by_id["0x01F"]["width_tiles"], by_id["0x01F"]["height_tiles"]), (6, 5))
        self.assertEqual((by_id["0x020"]["width_tiles"], by_id["0x020"]["height_tiles"]), (8, 6))
        self.assertTrue(all(v in ("0x01", "0xFF") for r in by_id["0x01F"]["collision"]["grid"] for v in r))
        self.assertTrue(all(v in ("0x00", "0xFF") for r in by_id["0x020"]["collision"]["grid"] for v in r))


class GiantPropsCompiledTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        rom = os.environ.get("OOS_TEST_ROM")
        sym = os.environ.get("OOS_TEST_SYM")
        if not (rom and sym and Path(rom).is_file() and Path(sym).is_file()):
            raise unittest.SkipTest("set OOS_TEST_ROM / OOS_TEST_SYM to a built ROM")
        cls.lib = tso._get_lakesnes_lib()
        if not cls.lib:
            raise unittest.SkipTest("LakeSNES native library missing")
        cls.rom = Path(rom).read_bytes()
        cls.labels = tso._parse_wla_symbols(Path(sym))

    def _remap(self, room: int, sheet: int, abyss: bool = False) -> int | None:
        """WallSel_RemapBg with X = sheet; returns the $C8-$CA pointer it set, or None."""
        cpu = tso.OriginsCpu(self.lib, bytearray(self.rom), self.labels)
        try:
            cpu.clear_state()
            cpu.put(0x7E001B, 1)                    # indoors
            cpu.word(0x7E00A0, room)
            cpu.put(0x7EF3CA, 0x40 if abyss else 0x00)
            for a in (0xC8, 0xC9, 0xCA):
                cpu.put(0x7E0000 + a, 0xEE)
            cpu.call("WallSel_RemapBg", db=0x00, m8=True, x8=False, x=sheet)
            ptr = cpu.get(0x7E00C8) | cpu.get(0x7E00C9) << 8 | cpu.get(0x7E00CA) << 16
            return None if ptr == 0xEEEEEE else ptr
        finally:
            cpu.close()

    def test_room_5b_sheet_24_loads_props_stream(self) -> None:
        import lz2
        stream = self.labels["WallSel_RoomSheet_d1_giant_arena_05B_24"]
        self.assertEqual(self._remap(0x005B, 0x24), stream)
        raw, _used = lz2.decompress(self.rom[_pc(stream):_pc(stream) + 0x800])
        self.assertEqual(bytes(raw), (PROPS / "sheet.bin").read_bytes())

    def test_other_rooms_and_sheets_untouched(self) -> None:
        stream = self.labels["WallSel_RoomSheet_d1_giant_arena_05B_24"]
        for room, sheet in ((0x003B, 0x24), (0x004B, 0x24), (0x015B, 0x24), (0x005B, 0x19), (0x005B, 0x23)):
            with self.subTest(room=hex(room), sheet=hex(sheet)):
                self.assertNotEqual(self._remap(room, sheet), stream)

    def test_ooso_entries_point_at_builder_data(self) -> None:
        hdr = _pc(0x739000)
        self.assertEqual(self.rom[hdr:hdr + 4], b"OOSO")
        count = struct.unpack_from("<H", self.rom, hdr + 6)[0]
        self.assertGreaterEqual(count, 0x21)
        for oid, name, w, h in ((0x01F, "acorn", 6, 5), (0x020, "leaf", 8, 6)):
            with self.subTest(oid=hex(oid)):
                e = _pc(0x739010) + oid * 16
                kind, flags, ew, eh, ckind = self.rom[e:e + 5]
                self.assertEqual((kind, flags, ew, eh, ckind), (1, 1, w, h, 5))
                payload = int.from_bytes(self.rom[e + 8:e + 11], "little")
                aux = int.from_bytes(self.rom[e + 11:e + 14], "little")
                obj = (OBJ / f"d1_giant_{name}.bin").read_bytes()
                grid = (OBJ / f"d1_giant_{name}.grid.bin").read_bytes()
                self.assertEqual(self.rom[_pc(payload):_pc(payload) + len(obj)], obj)
                self.assertEqual(self.rom[_pc(aux):_pc(aux) + len(grid)], grid)

    def test_vram_style_forces_reload_on_5b_entry_and_exit(self) -> None:
        """AbyssGbc_StyleForVram marks Light World $005B as $FD so Module07_15 reloads BG Slot 5."""
        cpu = tso.OriginsCpu(self.lib, bytearray(self.rom), self.labels)
        try:
            for room, world, style_in, exp in (
                (0x005B, 0x00, 0x99, 0xFD),  # Light World $5B -> distinct $FD
                (0x003B, 0x00, 0x99, 0x99),  # Light World $3B -> parent style (reloads $24 on exit)
                (0x015B, 0x00, 0x99, 0x99),  # High room $015B -> untouched
                (0x005B, 0x40, 0x12, 0x12),  # Dark World $5B -> untouched
            ):
                with self.subTest(room=hex(room), world=hex(world)):
                    cpu.clear_state()
                    cpu.word(0x7E00A0, room)
                    cpu.put(0x7EF3CA, world)
                    cpu.call("AbyssGbc_StyleForVram", a=style_in, db=0x5A, long_call=False, m8=True, x8=True)
                    self.assertEqual(cpu.cpu.a & 0xFF, exp)
        finally:
            cpu.close()


if __name__ == "__main__":
    unittest.main()

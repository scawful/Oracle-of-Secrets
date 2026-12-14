#!/usr/bin/env python3
"""Compiled 65816 check (LakeSnes CPU core): Goriya ($2C) chr slot (Shrine of Courage).

Goriya draws tile numbers of sprite sheet $AB (raw SpriteBlockset id $38) that are Slot-3 values
($C0-$E7). The Courage rooms keep Wolfos in Slots 2+3, so spriteset header $3A holds AB in Slot 1.
This runs the compiled Sprite_Goriya_Draw for synthetic spriteset rows (patched into a copy of the
ROM table at $00:DB57, so the test does not depend on which rows the cart ships) and checks that
every emitted OAM chr number lands on a slot that holds sheet $38 and is the sprite's own tile.

Controls: AB in Slot 3, or no AB at all, must emit the unchanged Slot-3 numbers. The real Courage
spriteset ($3A, effective $7A) is checked too when the cart's table holds AB there.

Environment: OOS_TEST_ROM / OOS_TEST_SYM (as the other compiled checks), and
  OOS_GORIYA_SLOT_EXPECT = "fixed" (default) or "legacy" (a cart without the helper: the
  slot-moved cases must FAIL; used for the fail-before run).
"""
from __future__ import annotations

import ctypes as C
import os
import re
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from _lakesnes_cache import Cpu, load_lakesnes_lib  # noqa: E402
from _test_rom import selected_rom  # noqa: E402

SHEET_AB = 0x38  # raw SpriteBlockset id of sheet $AB
SPRITESET_TABLE = 0x00DB57
# Effective spritesets ($0AA3 = header + $40) $80..$84 are unused by any room (header $40-$44).
SYNTH = {
    0x80: [SHEET_AB, 0x00, 0x00, 0x00],  # AB in Slot 0
    0x81: [0x3D, SHEET_AB, 0x25, 0x52],  # Slot 1 (the Courage layout: B0, AB, 98, C5)
    0x82: [0x3D, 0x0F, SHEET_AB, 0x52],  # Slot 2
    0x83: [0x3D, 0x0F, 0x18, SHEET_AB],  # Slot 3 (control, same as header $37)
    0x84: [0x3D, 0x0F, 0x25, 0x52],  # no AB at all (control, header $35)
}
COURAGE_SS = 0x3A + 0x40

def lorom_pc(addr: int) -> int:
    return ((addr >> 16) & 0x7F) * 0x8000 + (addr & 0x7FFF)


def parse_sym(path: Path) -> dict[str, int]:
    labels: dict[str, int] = {}
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        m = re.match(r"^([0-9A-Fa-f]{2}):([0-9A-Fa-f]{4})\s+(\S+)$", line.strip())
        if m:
            labels[m.group(3)] = (int(m.group(1), 16) << 16) | int(m.group(2), 16)
    return labels


class Machine:
    SENTINEL = 0x007000  # RTS return target (PC only; K stays the callee bank)

    def __init__(self, lib, rom: bytes, labels: dict[str, int]):
        self.lib, self.rom, self.labels = lib, rom, labels
        self.ram = bytearray(0x20000)
        self.stubs: dict[int, str] = {}
        self.rd = C.CFUNCTYPE(C.c_uint8, C.c_void_p, C.c_uint32)(lambda _, a: self.read(a))
        self.wr = C.CFUNCTYPE(None, C.c_void_p, C.c_uint32, C.c_uint8)(lambda _, a, v: self.write(a, v))
        self.idle = C.CFUNCTYPE(None, C.c_void_p, C.c_bool)(lambda *_: None)
        self.p = lib.cpu_init(None, self.rd, self.wr, self.idle)
        self.cpu = self.p.contents
        for name, handler in (
            ("Sprite_PrepOamCoord", self._prep_oam),
            ("Sprite_OAM_AllocateDeferToPlayer", self._alloc),
            ("Sprite_DrawShadow", lambda: None),
        ):
            self.stubs[self.label(name)] = name
        self.handlers = {
            "Sprite_PrepOamCoord": self._prep_oam,
            "Sprite_OAM_AllocateDeferToPlayer": self._alloc,
            "Sprite_DrawShadow": lambda: None,
        }

    def has_label(self, name: str) -> bool:
        return f"Oracle_{name}" in self.labels or name in self.labels

    def label(self, name: str) -> int:
        for cand in (f"Oracle_{name}", name):
            if cand in self.labels:
                return self.labels[cand]
        raise KeyError(name)

    @staticmethod
    def ram_off(addr: int):
        bank, lo = (addr >> 16) & 0xFF, addr & 0xFFFF
        if bank in (0x7E, 0x7F):
            return addr - 0x7E0000
        if (bank & 0x7F) < 0x40 and lo < 0x2000:
            return lo
        return None

    def read(self, addr: int) -> int:
        if addr in self.stubs:
            return 0x6B  # RTL
        off = self.ram_off(addr)
        if off is not None:
            return self.ram[off]
        if addr & 0x8000 and (addr & 0xFF0000) not in (0x7E0000, 0x7F0000):
            pc = lorom_pc(addr)
            return self.rom[pc] if pc < len(self.rom) else 0
        return 0

    def write(self, addr: int, val: int) -> None:
        off = self.ram_off(addr)
        if off is not None:
            self.ram[off] = val & 0xFF

    def _prep_oam(self) -> None:
        # Screen X $80, screen Y $70, no high bits, on screen (carry clear).
        for a, v in ((0x00, 0x80), (0x01, 0), (0x02, 0x70), (0x03, 0)):
            self.ram[a] = v
        self.cpu.c = False

    def _alloc(self) -> None:
        self.ram[0x90], self.ram[0x91] = 0x00, 0x08  # $90 -> OAM $0800
        self.ram[0x92], self.ram[0x93] = 0x20, 0x0A  # $92 -> hi-OAM $0A20

    def reset(self, spriteset: int, sprite_id: int, frame: int, action: int = 0) -> None:
        self.ram[:] = bytes(len(self.ram))
        self._alloc()
        self.ram[0x0AA3] = spriteset
        x = 4  # sprite slot
        self.ram[0x0DD0 + x] = 0x09  # SprState
        self.ram[0x0E20 + x] = sprite_id
        self.ram[0x0D80 + x] = action  # SprAction
        self.ram[0x0D90 + x] = frame  # SprFrame
        self.ram[0x0FD8], self.ram[0x0FDA] = 0x80, 0x70  # world X/Y for the inline prep
        self.ram[0x0FD9] = self.ram[0x0FDB] = 0
        # screen X = $0FD8-$E2, Y = $0FDA-$E8 (camera 0): keep inside the fast interior window
        self.ram[0x0E2 - 0] = 0
        self.ram[0x0E8] = 0
        self.ram[0x0B89 + 0 * 0] = 0
        self.ram[0x0F70 + x] = 0  # SprHeight

    def call(self, label: str, *, rts: bool, x: int = 4, steps: int = 20000) -> None:
        addr = self.label(label)
        c = self.cpu
        c.a = 0
        c.x, c.y = x, 0
        c.db, c.dp = addr >> 16, 0
        c.mf, c.xf, c.e = True, True, False
        c.k, c.pc = addr >> 16, addr & 0xFFFF
        sp = 0x01FF
        ret = self.SENTINEL - 1  # RTS/RTL pop pc+1
        if rts is None:  # plain JSL entry
            self.ram[sp] = 0x00
            self.ram[sp - 1] = (ret >> 8) & 0xFF
            self.ram[sp - 2] = ret & 0xFF
            c.sp = sp - 3
        elif rts:
            self.ram[sp] = (ret >> 8) & 0xFF
            self.ram[sp - 1] = ret & 0xFF
            c.sp = sp - 2
        else:
            # Fast entries hand over with PHB on top of a JSL return (callee ends PLB : RTL).
            self.ram[sp] = 0x00  # return bank
            self.ram[sp - 1] = (ret >> 8) & 0xFF
            self.ram[sp - 2] = ret & 0xFF
            self.ram[sp - 3] = 0x35  # saved DB
            c.sp = sp - 4
        sent_bank = self.SENTINEL >> 16
        for _ in range(steps):
            cur = (c.k << 16) | c.pc
            if c.pc == (self.SENTINEL & 0xFFFF) and c.sp == sp:
                assert c.sp == sp, f"{label}: stack not balanced (SP={c.sp:04X})"
                assert c.mf and c.xf, f"{label}: exit M/X changed"
                return
            if cur in self.stubs:
                self.handlers[self.stubs[cur]]()
            self.lib.cpu_runOpcode(self.p)
        raise AssertionError(f"{label}: step limit")

    def oam_tiles(self):
        """(x, y, chr, prop) of the OAM entries the draw wrote (Y != 0), in order."""
        out = []
        for i in range(32):
            b = self.ram[0x0800 + i * 4 : 0x0800 + i * 4 + 4]
            if b == bytes(4):
                continue
            if b[2] == 0x6C and b[3] == 0x08:
                continue  # inline vanilla shadow tile (sheet-independent), not part of the sprite art
            out.append(tuple(b))
        return out




class GoriyaSlotTests(unittest.TestCase):
    machine: Machine

    @classmethod
    def setUpClass(cls) -> None:
        rom_path = selected_rom()
        if rom_path is None:
            raise unittest.SkipTest("OOS_TEST_ROM is not set")
        sym = Path(os.environ.get("OOS_TEST_SYM") or rom_path.with_suffix(".sym"))
        if not sym.is_file():
            raise unittest.SkipTest(f"symbol file missing: {sym}")
        lib = load_lakesnes_lib(root=REPO_ROOT, cpu_cls=Cpu, optional=True)
        if lib is None:
            raise unittest.SkipTest("LakeSnes CPU sources not found")
        rom = bytearray(rom_path.read_bytes())
        cls.cart_courage = list(rom[lorom_pc(SPRITESET_TABLE + COURAGE_SS * 4) :][:4])
        for ss, row in SYNTH.items():
            pc = lorom_pc(SPRITESET_TABLE + ss * 4)
            rom[pc : pc + 4] = bytes(row)
        cls.machine = Machine(lib, bytes(rom), parse_sym(sym))
        cls.expect_fixed = os.environ.get("OOS_GORIYA_SLOT_EXPECT", "fixed") != "legacy"

    def draw(self, ss: int, gfx_frame: int):
        m = self.machine
        m.reset(ss, 0x2C, gfx_frame)  # SprFrame = gfx_frame, SprGfx = 0
        m.call("Sprite_Goriya_Draw", rts=True)
        return m.oam_tiles()

    def all_frames(self, ss: int):
        return {f: self.draw(ss, f) for f in range(8)}

    def test_controls_keep_slot3_numbers(self) -> None:
        base = self.all_frames(0x83)
        for f, tiles in base.items():
            self.assertEqual(len(tiles), 2, f"frame {f}: head and body")
            for (_, _, c, _) in tiles:
                self.assertTrue(0xC0 <= c <= 0xE7, f"frame {f}: Slot-3 control tile {c:02X}")
        self.assertEqual(self.all_frames(0x84), base, "no AB anywhere must keep the Slot-3 numbers")

    def test_ab_outside_slot3_moves_every_tile(self) -> None:
        base = self.all_frames(0x83)
        failures = []
        for ss, slot in ((0x80, 0), (0x81, 1), (0x82, 2)):
            got = self.all_frames(ss)
            for f, tiles in got.items():
                for (x, y, c, p), (bx, by, bc, bp) in zip(tiles, base[f]):
                    want = bc - 0xC0 + slot * 0x40
                    if (c >> 6) != slot or c != want or (x, y, p) != (bx, by, bp):
                        failures.append(f"ss{ss:02X} frame {f}: chr {c:02X} want {want:02X} (slot {slot}); xyp {(x, y, p)} vs {(bx, by, bp)}")
        if self.expect_fixed:
            self.assertEqual(failures, [], "\n" + "\n".join(failures))
        else:
            self.assertTrue(failures, "legacy cart unexpectedly draws correctly")

    def test_shipped_courage_spriteset_if_present(self) -> None:
        if SHEET_AB not in self.cart_courage:
            self.skipTest(f"cart spriteset $3A row is {self.cart_courage}, no AB")
        slot = self.cart_courage.index(SHEET_AB)
        base = self.all_frames(0x83)
        # the row was overwritten for the synthetic cases only at $80-$84; $7A is the cart's own row
        got = self.all_frames(COURAGE_SS)
        for f, tiles in got.items():
            for (_, _, c, _), (_, _, bc, _) in zip(tiles, base[f]):
                if self.expect_fixed:
                    self.assertEqual(c, bc - 0xC0 + slot * 0x40, f"frame {f}")


if __name__ == "__main__":
    unittest.main()

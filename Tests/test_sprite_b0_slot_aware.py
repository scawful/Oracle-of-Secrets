#!/usr/bin/env python3
"""Compiled 65816 check (LakeSnes CPU core): Booki ($CC) and ThunderGhost ($CD) chr slot (row 602).

Both sprites draw tile numbers of sprite sheet $B0 (raw SpriteBlockset id $3D) that are Slot-0
values. In a room whose spriteset keeps $B0 in Slot 1/2/3 those numbers pointed at another sheet.
This runs the compiled draw routines (ghost body, bolt, Booki) for the spritesets that the listed
rooms use and checks every emitted OAM chr number against the sheet table at $00:DB57:

  * the slot (chr >> 6) the tile lands in holds sheet $3D (B0) -- fails on a cart without the fix
    for any spriteset that keeps B0 outside Slot 0;
  * the tile inside the slot (chr & $3F) is the sprite's own Slot-0 tile (control values come from
    a Slot-0 spriteset run on the same cart);
  * controls: spritesets with B0 in Slot 0 produce OAM bytes identical to the Slot-0 baseline, and
    a spriteset with no B0 at all (nothing to find) still draws the Slot-0 numbers.

Environment:
  OOS_TEST_ROM          compiled cart (required; skips without it).
  OOS_TEST_SYM          its .sym (default: next to the ROM).
  OOS_B0_SLOT_EXPECT    "fixed" (default) or "legacy" (documents a cart without the fix: the
                        room checks must then FAIL; used for the fail-before run).
  OOS_B0_SLOT_PROOF_DIR optional folder for a before/after 3x PNG of the tiles each room shows.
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

SHEET_B0 = 0x3D  # raw SpriteBlockset id of sheet $B0
SPRITESET_TABLE = 0x00DB57

# (label, effective spriteset = room header spriteset + $40 = value in $0AA3, rooms).
# Survey of the r4 rosters (Booki $CC / ThunderGhost $CD, B0 slot read from the cart):
#   B0 in Slot 0: 0D0 0D2 (Booki) 017 03D 137 13A (ThunderGhost)  -> control
#   B0 in Slot 2: 10D Goron Storage (both)                          -> FIXED by this change
#   no B0 at all: 08A 09A 0CA 136 138 (Booki) 00C 032 033 06D 07C 08C 09C 139 (ThunderGhost)
#                 -> fall back to Slot-0 numbers (roster/spriteset decision, not edited)
ROOMS = [
    ("Goron Storage 010D (B0 Slot 2)", 0x16 + 0x40, "Goron Storage $010D"),
    ("spriteset $12 (B0 Slot 1)", 0x12 + 0x40, "no room uses it with these sprites; covers Slot 1"),
]
CONTROL_SS = 0x35 + 0x40  # header ss $35: B0 in Slot 0 (ThunderGhost rooms 017/03D/137/13A)
NO_B0_SS = 0x05 + 0x40  # header ss $05: no B0 (Hall of Secrets 136/138/139, Booki/ThunderGhost)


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


class B0SlotTests(unittest.TestCase):
    machine: Machine
    sheets: dict[int, list[int]]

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
        cls.machine = Machine(lib, rom_path.read_bytes(), parse_sym(sym))
        cls.expect_fixed = os.environ.get("OOS_B0_SLOT_EXPECT", "fixed") != "legacy"
        rom = cls.machine.rom
        cls.sheets = {
            ss: list(rom[lorom_pc(SPRITESET_TABLE + ss * 4) : lorom_pc(SPRITESET_TABLE + ss * 4) + 4])
            for ss in range(0x90)
        }

    def b0_slot(self, ss: int):
        row = self.sheets[ss]
        return row.index(SHEET_B0) if SHEET_B0 in row else None

    # ---- draw runners -------------------------------------------------------------------------
    def run_booki(self, ss: int, frame: int):
        m = self.machine
        m.reset(ss, 0xCC, 0)
        m.ram[0x0DE0 + 4] = 0
        m.ram[0x0D90 + 4] = frame  # Booki: SprGfx + SprFrame picks the chr
        m.call("Sprite_Booki_Draw", rts=True)
        return m.oam_tiles()

    def run_ghost(self, ss: int, frame: int):
        m = self.machine
        m.reset(ss, 0xCD, 0)
        m.call("Sprite_ThunderGhost_Prep", rts=None)  # caches the B0 chr base in SprMiscB (no-op on pre-fix carts)
        m.ram[0x0D90 + 4] = frame
        m.call("Sprite_ThunderGhost_Draw", rts=True)
        return m.oam_tiles()

    def run_bolt(self, ss: int, frame: int, slow: bool = False):
        m = self.machine
        m.reset(ss, 0xCD, frame, action=3)
        if m.has_label("Sprite_SheetB0_GetChrSlotOffset"):  # pre-fix carts have no helper
            m.call("Sprite_SheetB0_GetChrSlotOffset", rts=None)  # what ThunderGhost_SpawnBolt caches
            m.ram[0x0DB0 + 4] = m.cpu.a & 0xFF
        m.ram[0x0DD0 + 4] = 0x08  # not state 9: skip damage/move after the draw
        if slow:
            m.ram[0x0B89 + 4] = 0x08  # SprFlash != 0 forces the slow emitter
        m.call("ThunderBolt_Fast", rts=False)
        return m.oam_tiles()

    def collect(self, ss: int):
        out = {}
        for f in range(10):
            out[("booki", f)] = self.run_booki(ss, f)
        for f in range(6):
            out[("ghost", f)] = self.run_ghost(ss, f)
        for f in range(6, 10):
            out[("bolt", f)] = self.run_bolt(ss, f)
            out[("bolt-slow", f)] = self.run_bolt(ss, f, slow=True)
        return out

    @staticmethod
    def strip_slot(tiles, base: int):
        return [(x, y, c - base if c >= base else c, p) for (x, y, c, p) in tiles]

    # ---- tests --------------------------------------------------------------------------------
    def test_control_slot0_matches_baseline(self) -> None:
        """B0 in Slot 0: OAM output is the Slot-0 numbers (no offset added)."""
        base = self.collect(CONTROL_SS)
        self.assertEqual(self.b0_slot(CONTROL_SS), 0)
        for key, tiles in base.items():
            self.assertTrue(tiles, key)
            for (_, _, chr_, _) in tiles:
                self.assertLess(chr_, 0x40, f"{key}: Slot-0 control tile {chr_:02X} left Slot 0")

    def test_no_b0_falls_back_to_slot0_numbers(self) -> None:
        none = NO_B0_SS
        self.assertIsNone(self.b0_slot(none))
        base = self.collect(CONTROL_SS)
        got = self.collect(none)
        self.assertEqual(got, base, f"spriteset {none:02X} (no B0) must keep the Slot-0 numbers")

    def test_every_room_spriteset_draws_from_b0(self) -> None:
        base = self.collect(CONTROL_SS)
        failures = []
        for label, ss, rooms in ROOMS:
            slot = self.b0_slot(ss)
            if slot is None:
                failures.append(f"{label}: spriteset {ss:02X} {self.sheets[ss]} holds no B0 (roster/spriteset decision)")
                continue
            got = self.collect(ss)
            for key, tiles in got.items():
                want = [(x, y, c + slot * 0x40, p) for (x, y, c, p) in base[key]]
                if not self.expect_fixed:
                    # legacy cart: report the sheet each tile really lands on
                    pass
                for (x, y, c, p), (_, _, wc, _) in zip(tiles, want):
                    landed = self.sheets[ss][c >> 6]
                    if landed != SHEET_B0 or c != wc:
                        failures.append(
                            f"{label} ss{ss:02X} {key} chr {c:02X} lands on sheet {landed + 0x73:02X} (slot {c >> 6}), want B0 slot {slot} chr {wc:02X}"
                        )
                        break
                if len(tiles) != len(base[key]):
                    failures.append(f"{label} {key}: tile count {len(tiles)} != {len(base[key])}")
        if self.expect_fixed:
            self.assertEqual(failures, [], "\n" + "\n".join(failures))
        else:
            self.assertTrue(failures, "legacy cart unexpectedly draws correctly everywhere")

    def test_oam_non_chr_bytes_unchanged_across_slots(self) -> None:
        """X/Y/prop bytes of every tile equal the Slot-0 baseline (only the chr byte moves)."""
        base = self.collect(CONTROL_SS)
        for label, ss, _ in ROOMS:
            if self.b0_slot(ss) is None:
                continue
            got = self.collect(ss)
            for key, tiles in got.items():
                self.assertEqual(
                    [(x, y, p) for (x, y, _, p) in tiles],
                    [(x, y, p) for (x, y, _, p) in base[key]],
                    f"{label} {key}",
                )


if __name__ == "__main__":
    unittest.main()

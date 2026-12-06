"""Wave 2 Fortress of Secrets (D9) Mechanics tests:
1. Oracle-style Color Floor step-toggle puzzle state machine & room-tag solve
   (Dungeons/fortress_d9_mechanics.asm + Dungeons/custom_tag.asm).
2. Fortress D9 GBC Minecart decoupling from D6 Goron circuit & palette tables
   (Sprites/Objects/minecart.asm + Dungeons/fortress_d9_mechanics.asm), with
   explicit negative-control checks proving D6 Goron Mines behavior and held
   Room $04C remain 100% untouched.
"""
from __future__ import annotations

import ctypes as C
import os
from pathlib import Path
import re
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Tests"))
from _lakesnes_cache import load_lakesnes_lib  # noqa: E402
from d4_compiled_fight_check import Cpu  # noqa: E402

ROM_PATH = Path(os.environ.get("OOS_TEST_ROM") or (ROOT / "Roms" / "oos168x.sfc"))
SYM_PATH = Path(os.environ.get("OOS_TEST_SYM") or (ROOT / "Roms" / "oos168x.sym"))

MECHANICS_ASM = ROOT / "Dungeons" / "fortress_d9_mechanics.asm"
DUNGEONS_ASM = ROOT / "Dungeons" / "dungeons.asm"
CUSTOM_TAG_ASM = ROOT / "Dungeons" / "custom_tag.asm"
MINECART_ASM = ROOT / "Sprites" / "Objects" / "minecart.asm"

# Exclusive Wave 2 WRAM ($7ECFF8-$7ECFFB)
D9CF_ROOM_LO = 0x7ECFF8
D9CF_LAST_CELL = 0x7ECFF9
D9CF_STATE = 0x7ECFFA
D9CF_TOGGLE_CT = 0x7ECFFB

TILE_BLUE = 0x0DED
TILE_YELLOW = 0x11EE
TILE_RED = 0x19EE

SAVED_WORLD = 0x7EF3CA
MINECART_TRACK_ROOM = 0x7E0728
MINECART_TRACK_X = 0x7E0768
MINECART_TRACK_Y = 0x7E07A8
MINECART_CURRENT = 0x7E07EA

OWNED_D9_ROOMS = (
    0x00C, 0x01C, 0x06D, 0x05C, 0x05D, 0x04D, 0x03D, 0x06B, 0x02D, 0x01D, 0x00D,
    0x08B, 0x08C, 0x09B, 0x09C, 0x09D,
)
EXCLUDED_ROOMS = (0x04C, 0x000, 0x002, 0x010, 0x005, 0x077, 0x088, 0x098, 0x0D7, 0x0D8, 0x0D9, 0x104, 0x130)


def snes_to_pc(address: int) -> int:
    return (((address >> 16) & 0x7F) << 15) | (address & 0x7FFF)


def load_symbols(sym_path: Path) -> dict[str, int]:
    labels: dict[str, int] = {}
    for m in re.finditer(r"(?m)^([0-9A-Fa-f]{2}):([0-9A-Fa-f]{4})\s+(\S+)$", sym_path.read_text(encoding="utf-8")):
        labels[m.group(3)] = (int(m.group(1), 16) << 16) | int(m.group(2), 16)
    return labels


class Compiled65816Harness:
    """Minimal Lakesnes 65816 harness for Wave 2 Fortress D9 mechanics proofs."""

    @classmethod
    def get_lib(cls):
        return load_lakesnes_lib(root=ROOT, cpu_cls=Cpu, optional=True)

    def __init__(self, lib, rom: bytes, labels: dict[str, int], default_db: int = 0x2A):
        self.lib = lib
        self.rom = rom
        self.labels = labels
        self.ram = bytearray(0x20000)
        self.stubs: dict[int, str] = {}

        self.read_cb = C.CFUNCTYPE(C.c_uint8, C.c_void_p, C.c_uint32)(lambda _, a: self.read(a))
        self.write_cb = C.CFUNCTYPE(None, C.c_void_p, C.c_uint32, C.c_uint8)(lambda _, a, v: self.write(a, v))
        self.idle_cb = C.CFUNCTYPE(None, C.c_void_p, C.c_bool)(lambda *_: None)
        self.p = lib.cpu_init(None, self.read_cb, self.write_cb, self.idle_cb)
        self.cpu = self.p.contents
        for flag in ("c", "z", "v", "n", "i", "d", "e", "waiting", "stopped", "irqWanted", "nmiWanted", "intWanted", "resetWanted"):
            setattr(self.cpu, flag, False)
        self.cpu.mf = True
        self.cpu.xf = True
        self.cpu.dp = 0
        self.cpu.sp = 0x01FF
        self.cpu.a = self.cpu.x = self.cpu.y = 0
        self.cpu.db = default_db

        # Stub unrelated external VRAM/tile helpers cleanly with RTL ($6B)
        for name in (
            "Minecart_EnsureVramLoaded",
            "Minecart_RestoreRubblePosition",
            "GetTileAttr",
            "Sprite_GetTileAttr",
        ):
            addr = self.addr(name)
            if addr is not None:
                self.stubs[addr] = name
                self.stubs[addr | 0x800000] = name

    def addr(self, name: str) -> int | None:
        return self.labels.get(f"Oracle_{name}", self.labels.get(name))

    @staticmethod
    def ram_offset(a: int) -> int | None:
        bank = a >> 16
        lo = a & 0xFFFF
        if bank in (0x7E, 0x7F):
            return a - 0x7E0000
        if (bank & 0x7F) < 0x40 and lo < 0x2000:
            return lo
        return None

    def read(self, a: int) -> int:
        a &= 0xFFFFFF
        if a in self.stubs:
            return 0x6B  # RTL
        off = self.ram_offset(a)
        if off is not None:
            return self.ram[off]
        if (a & 0xFFFF) >= 0x8000:
            pc = snes_to_pc(a)
            if 0 <= pc < len(self.rom):
                return self.rom[pc]
        return 0

    def write(self, a: int, v: int) -> None:
        a &= 0xFFFFFF
        off = self.ram_offset(a)
        if off is not None:
            self.ram[off] = v & 0xFF

    def get(self, a: int) -> int:
        off = self.ram_offset(a)
        assert off is not None
        return self.ram[off]

    def get16(self, a: int) -> int:
        return self.get(a) | (self.get(a + 1) << 8)

    def put(self, a: int, v: int) -> None:
        off = self.ram_offset(a)
        assert off is not None
        self.ram[off] = v & 0xFF

    def put16(self, a: int, v: int) -> None:
        self.put(a, v & 0xFF)
        self.put(a + 1, (v >> 8) & 0xFF)

    def call(
        self,
        name: str,
        *,
        a: int = 0,
        x: int = 0,
        y: int = 0,
        db: int | None = None,
        long_call: bool = False,
        max_steps: int = 120000,
    ) -> int:
        target = self.addr(name)
        assert target is not None, f"Symbol not found: {name}"
        self.cpu.mf = True
        self.cpu.xf = True
        self.cpu.a = a & 0xFF
        self.cpu.x = x & 0xFF
        self.cpu.y = y & 0xFF
        self.cpu.k = target >> 16
        self.cpu.pc = target & 0xFFFF
        self.cpu.db = (target >> 16) if db is None else db
        self.cpu.sp = 0x01FF
        sentinel_pc = 0xFFFE
        if long_call:
            self.ram[0x01FF] = 0x00
            self.ram[0x01FE] = (sentinel_pc >> 8) & 0xFF
            self.ram[0x01FD] = sentinel_pc & 0xFF
            self.cpu.sp = 0x01FC
        else:
            self.ram[0x01FF] = (sentinel_pc >> 8) & 0xFF
            self.ram[0x01FE] = sentinel_pc & 0xFF
            self.cpu.sp = 0x01FD
        for step in range(max_steps):
            if self.cpu.pc == (sentinel_pc + 1) & 0xFFFF and (not long_call or self.cpu.k == 0):
                return step
            self.lib.cpu_runOpcode(self.p)
        raise AssertionError(f"{name} did not return within {max_steps} opcodes (PC=${self.cpu.k:02X}:{self.cpu.pc:04X})")

    def set_bg1_tile16(self, col: int, row: int, word: int) -> int:
        off = (row << 8) | (col << 2)
        self.put16(0x7E2000 + off, word)
        self.put16(0x7E2080 + off, word | 0x8000)
        self.put16(0x7E2002 + off, word | 0x4000)
        self.put16(0x7E2082 + off, word | 0xC000)
        return off

    def set_link_cell(self, col: int, row: int) -> None:
        # Feet math: tx = ($22 + 8) & $1F0, ty = ($20 + 16) & $1F0
        self.put16(0x7E0022, col * 16)
        self.put16(0x7E0020, max(0, row * 16 - 16))

    def close(self) -> None:
        if self.p:
            self.lib.cpu_free(self.p)
            self.p = None


class FortressD9SourceContractTests(unittest.TestCase):
    def test_bank2a_tail_and_wram_budget_contracts(self) -> None:
        dungeons = DUNGEONS_ASM.read_text(encoding="utf-8")
        self.assertIn("org $2AF820 ; @manifest-org-bank=$2A", dungeons)
        self.assertIn('incsrc "Dungeons/fortress_d9_mechanics.asm"', dungeons)
        self.assertIn("assert pc() <= $2AFB00", dungeons)

        mech = MECHANICS_ASM.read_text(encoding="utf-8")
        self.assertIn("D9ColorFloor_RoomLo   = $7ECFF8", mech)
        self.assertIn("D9ColorFloor_LastCell = $7ECFF9", mech)
        self.assertIn("D9ColorFloor_State    = $7ECFFA", mech)
        self.assertIn("D9ColorFloor_ToggleCt = $7ECFFB", mech)
        # Never touch neighbor WRAM ($7ECFF7 owned by siege-ending, $7ECFFC+ free)
        for forbidden in ("$7ECFF7", "$7ECFFC", "$7ECFFD", "$7ECFFE", "$7ECFFF"):
            self.assertNotIn(forbidden, mech)
        # Held room $4C must never appear in FortressD9_RoomTable
        table = mech.split("FortressD9_RoomTable:", 1)[1].split("db $FF", 1)[0]
        self.assertNotIn("$4C", table)

    def test_custom_tag_and_minecart_hooks_guarded(self) -> None:
        ct = CUSTOM_TAG_ASM.read_text(encoding="utf-8")
        self.assertIn("JSL FortressD9_IsRoom", ct)
        self.assertIn("JSL FortressD9_ColorFloor_Main", ct)

        mc = MINECART_ASM.read_text(encoding="utf-8")
        self.assertIn("JSL FortressD9_IsLoadedRoom : BCS .active1", mc)
        self.assertIn("JSL FortressD9_IsRoom : BCS .fortress_release_done", mc)
        self.assertIn("JSL FortressD9_MinecartOamProps", mc)


class FortressD9Compiled65816Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        if not (ROM_PATH.is_file() and SYM_PATH.is_file()):
            raise unittest.SkipTest(f"Compiled ROM/symbols missing ({ROM_PATH}, {SYM_PATH})")
        cls.lib = Compiled65816Harness.get_lib()
        if cls.lib is None:
            raise unittest.SkipTest("Lakesnes CPU library unavailable")
        cls.rom = ROM_PATH.read_bytes()
        cls.labels = load_symbols(SYM_PATH)

    def _new(self, db: int = 0x2A) -> Compiled65816Harness:
        return Compiled65816Harness(self.lib, self.rom, self.labels, default_db=db)

    def test_bank2a_tail_symbol_bounds(self) -> None:
        start = self.labels["Oracle_FortressD9_MechanicsStart"]
        end = self.labels["Oracle_FortressD9_MechanicsEnd"]
        self.assertGreaterEqual(start, 0x2AF820)
        self.assertLessEqual(end, 0x2AFB00)

    def test_room_membership_guards_exclude_04c_and_all_light_world_dungeons(self) -> None:
        h = self._new(db=0x2C)
        try:
            # 1. All 16 owned D9 Fortress + Frost Wing rooms match in Abyss indoors
            h.put(0x7E001B, 1)
            h.put(SAVED_WORLD, 0x40)
            for room in OWNED_D9_ROOMS:
                h.put16(0x7E00A0, room)
                h.call("FortressD9_IsRoom", a=0x5A, x=0x11, y=0x22, db=0x2C, long_call=True)
                self.assertTrue(bool(h.cpu.c), f"Expected C=1 for D9 room ${room:03X}")
                self.assertEqual(h.cpu.a & 0xFF, 0x5A)
                self.assertEqual(h.cpu.x & 0xFF, 0x11)
                self.assertEqual(h.cpu.y & 0xFF, 0x22)
                self.assertEqual(h.cpu.db, 0x2C)

                h.put16(0x7E048E, room)
                h.call("FortressD9_IsLoadedRoom", a=0xA5, x=0x33, y=0x44, db=0x31, long_call=True)
                self.assertTrue(bool(h.cpu.c), f"Expected C=1 for loaded D9 room ${room:03X}")
                self.assertEqual(h.cpu.a & 0xFF, 0xA5)

            # 2. Held $04C, Sanctum ($000/$002/$010), D6 ($077..$0D9), etc. rejected in Abyss
            for room in EXCLUDED_ROOMS:
                h.put16(0x7E00A0, room)
                h.call("FortressD9_IsRoom", db=0x2C, long_call=True)
                self.assertFalse(bool(h.cpu.c), f"Room ${room:03X} must be excluded from D9")
                h.put16(0x7E048E, room)
                h.call("FortressD9_IsLoadedRoom", db=0x31, long_call=True)
                self.assertFalse(bool(h.cpu.c), f"Loaded room ${room:03X} must be excluded from D9")

            # 3. Negative control: Light World (SavedWorld == $00) NEVER matches even on D9 IDs
            h.put(SAVED_WORLD, 0x00)
            for room in (0x00C, 0x01C, 0x08C, 0x098):
                h.put16(0x7E00A0, room)
                h.call("FortressD9_IsRoom", db=0x2C, long_call=True)
                self.assertFalse(bool(h.cpu.c), f"LW room ${room:03X} must never match D9")

            # 4. Outdoors ($1B == 0) NEVER matches
            h.put(SAVED_WORLD, 0x40)
            h.put(0x7E001B, 0)
            h.put16(0x7E00A0, 0x001C)
            h.call("FortressD9_IsRoom", db=0x2C, long_call=True)
            self.assertFalse(bool(h.cpu.c))
        finally:
            h.close()

    def test_color_floor_step_toggle_cycle_solve_and_room_reset(self) -> None:
        h = self._new(db=0x2C)
        try:
            h.put(0x7E001B, 1)
            h.put(SAVED_WORLD, 0x40)
            h.put16(0x7E00A0, 0x001C)  # Fortress D9 room $01C
            h.put(D9CF_ROOM_LO, 0xFF)  # force fresh room-entry reset
            h.put(0x7E000E, 0x77)      # native room-tag slot DP $0E must be preserved!
            h.put(0x7E0468, 0x01)      # shutters initially closed
            h.put(0x7E0466, 0x00)
            h.put(0x7E0011, 0x00)

            off_a = h.set_bg1_tile16(4, 4, TILE_BLUE)
            off_b = h.set_bg1_tile16(5, 4, TILE_YELLOW)
            off_norm = h.set_bg1_tile16(6, 4, 0x0040)

            # Step 1: Link steps onto Tile A (Blue -> Yellow)
            h.set_link_cell(4, 4)
            h.call("FortressD9_ColorFloor_Main", db=0x01, long_call=True)
            self.assertEqual(h.get(D9CF_ROOM_LO), 0x1C)
            self.assertEqual(h.get(0x7E000E), 0x77, "DP $0E must be preserved")
            self.assertEqual(h.get16(0x7E2000 + off_a), TILE_YELLOW)
            self.assertEqual(h.get16(0x7E2080 + off_a), TILE_YELLOW | 0x8000)
            self.assertEqual(h.get16(0x7E2002 + off_a), TILE_YELLOW | 0x4000)
            self.assertEqual(h.get16(0x7E2082 + off_a), TILE_YELLOW | 0xC000)
            self.assertEqual(h.get16(0x7E1000), 0x0018, "Expected 24B NMI BG1 queue entry")
            self.assertEqual(h.get16(0x7E101A), 0xFFFF, "Expected NMI queue terminator")
            self.assertEqual(h.get(0x7E0014), 0x01)
            self.assertEqual(h.get(0x7E012F), 0x0C)
            self.assertEqual(h.get(D9CF_TOGGLE_CT), 1)
            self.assertEqual(h.get(D9CF_STATE), 0)

            # Step 2: Standing still on Tile A does NOT re-toggle
            h.call("FortressD9_ColorFloor_Main", db=0x01, long_call=True)
            self.assertEqual(h.get16(0x7E2000 + off_a), TILE_YELLOW)
            self.assertEqual(h.get(D9CF_TOGGLE_CT), 1)

            # Step 3: Step onto ordinary tile (6, 4) -> updates LastCell, no tile mutation
            h.set_link_cell(6, 4)
            h.call("FortressD9_ColorFloor_Main", db=0x01, long_call=True)
            self.assertEqual(h.get16(0x7E2000 + off_norm), 0x0040)
            self.assertEqual(h.get(D9CF_TOGGLE_CT), 1)

            # Step 4: Return to Tile A (Yellow -> Red); Tile B still Yellow -> not solved
            h.set_link_cell(4, 4)
            h.call("FortressD9_ColorFloor_Main", db=0x01, long_call=True)
            self.assertEqual(h.get16(0x7E2000 + off_a), TILE_RED)
            self.assertEqual(h.get(D9CF_TOGGLE_CT), 2)
            self.assertEqual(h.get(D9CF_STATE), 0)
            self.assertEqual(h.get(0x7E0466), 0)

            # Step 5: Step onto Tile B (Yellow -> Red) -> ALL tiles Red -> SOLVED!
            h.set_link_cell(5, 4)
            h.call("FortressD9_ColorFloor_Main", db=0x01, long_call=True)
            self.assertEqual(h.get16(0x7E2000 + off_b), TILE_RED)
            self.assertEqual(h.get(D9CF_TOGGLE_CT), 3)
            self.assertEqual(h.get(D9CF_STATE), 0x01)
            self.assertEqual(h.get(0x7E0468), 0x00, "Shutter open flag must be cleared")
            self.assertEqual(h.get(0x7E0011), 0x05, "Shutter animation submodule $05 must be queued")
            self.assertEqual(h.get(0x7E0466), 0x01, "Puzzle chest/switch trigger flag must be set")
            self.assertEqual(h.get(0x7E012F), 0x1B, "Puzzle-solved chime $1B must play")
            self.assertTrue(h.get(0x7E0403) & 0x20, "Live room-solved flag $0403 bit 5 must be set")
            self.assertTrue(h.get(0x7EF001 + (0x1C * 2)) & 0x02, "SRAM room flag must persist")

            # Step 6: Once solved, stepping back onto Tile A keeps it locked Red
            h.set_link_cell(4, 4)
            h.call("FortressD9_ColorFloor_Main", db=0x01, long_call=True)
            self.assertEqual(h.get16(0x7E2000 + off_a), TILE_RED)
            self.assertEqual(h.get(D9CF_TOGGLE_CT), 3)

            # Step 6b (P1-4 + P2): Re-enter solved room $001C after visiting a non-Tag-$39 room
            # (simulating room load resetting $0468/$068E/$0690 closed and clearing $0403/$0466/$11,
            # leaving D9CF_ROOM_LO == $1C and SRAM flag set) -> shutters reopen via $11=$05!
            h.put(0x7E0468, 0x01)
            h.put(0x7E068E, 0x01)
            h.put(0x7E0690, 0x01)
            h.put(0x7E0466, 0x00)
            h.put(0x7E0403, 0x00)
            h.put(0x7E0011, 0x00)
            h.call("FortressD9_ColorFloor_Main", db=0x01, long_call=True)
            self.assertEqual((h.get(0x7E0468), h.get(0x7E068E), h.get(0x7E0690)), (0, 0, 0))
            self.assertEqual(h.get(0x7E0011), 0x05, "Closed trap shutters must fire $11=$05 on re-entry")
            self.assertEqual(h.get(0x7E0466), 0x01)
            self.assertTrue(h.get(0x7E0403) & 0x20)
            # Subsequent tick once shutters are open must NOT re-fire $11=$05
            h.put(0x7E0011, 0x00)
            h.call("FortressD9_ColorFloor_Main", db=0x01, long_call=True)
            self.assertEqual(h.get(0x7E0011), 0x00)

            # Step 6c (P1-4): Stale transient State=1 on an UNSOLVED room (no $0403/SRAM flag)
            # resets cleanly instead of softlocking! Also verifies Frost Wing room $008C (>= $80).
            h.ram[0x2000:0x4000] = b"\x00" * 0x2000
            h.put16(0x7E00A0, 0x008C)
            h.put(D9CF_ROOM_LO, 0x8C)
            h.put(D9CF_STATE, 0x01)
            h.put(0x7E0403, 0x00)
            h.put(0x7EF001 + (0x8C * 2), 0x00)
            off_frost = h.set_bg1_tile16(3, 3, TILE_BLUE)
            h.set_link_cell(3, 3)
            h.call("FortressD9_ColorFloor_Main", db=0x01, long_call=True)
            self.assertEqual(h.get16(0x7E2000 + off_frost), TILE_YELLOW, "Stale solved bit must reset on unsolved room")
            self.assertEqual(h.get(D9CF_STATE), 0x00)
            # Finish toggling $008C to Red -> persists at $7EF119 ($7EF001 + $8C*2) bit $02!
            h.set_link_cell(6, 4)
            h.call("FortressD9_ColorFloor_Main", db=0x01, long_call=True)
            h.set_link_cell(3, 3)
            h.call("FortressD9_ColorFloor_Main", db=0x01, long_call=True)
            self.assertEqual(h.get(D9CF_STATE), 0x01)
            self.assertTrue(h.get(0x7EF001 + (0x8C * 2)) & 0x02, "High-bit room $008C SRAM offset must not wrap")

            # Step 7: Clean room-entry reset on entering a different D9 room ($005D, 0 puzzle tiles)
            h.ram[0x2000:0x4000] = b"\x00" * 0x2000
            h.put16(0x7E00A0, 0x005D)
            h.put(0x7E0403, 0x00)
            h.put(0x7EF001 + (0x5D * 2), 0x00)
            h.put(0x7E0466, 0x00)
            h.set_link_cell(4, 4)
            h.call("FortressD9_ColorFloor_Main", db=0x01, long_call=True)
            self.assertEqual(h.get(D9CF_ROOM_LO), 0x5D)
            self.assertEqual(h.get(D9CF_STATE), 0x00, "Room with 0 color tiles must never false-solve")
            self.assertEqual(h.get(D9CF_TOGGLE_CT), 0)
            self.assertEqual(h.get(0x7E0466), 0x00)
        finally:
            h.close()

    def test_minecart_fortress_decoupling_and_d6_negative_control(self) -> None:
        h = self._new(db=0x31)
        try:
            # 1. OAM palette remap: Fortress D9 maps $3D/$7D -> $35/$75; D6 & $04C keep $3D/$7D
            h.put(0x7E001B, 1)
            h.put(SAVED_WORLD, 0x40)
            h.put16(0x7E00A0, 0x001C)
            h.call("FortressD9_MinecartOamProps", a=0x3D, x=5, y=7, db=0x31, long_call=True)
            self.assertEqual(h.cpu.a & 0xFF, 0x35)
            self.assertEqual((h.cpu.x & 0xFF, h.cpu.y & 0xFF), (5, 7))
            h.call("FortressD9_MinecartOamProps", a=0x7D, db=0x31, long_call=True)
            self.assertEqual(h.cpu.a & 0xFF, 0x75)

            # Negative controls: held $04C and D6 $098 (LW) keep $3D/$7D unchanged
            h.put16(0x7E00A0, 0x004C)
            h.call("FortressD9_MinecartOamProps", a=0x3D, db=0x31, long_call=True)
            self.assertEqual(h.cpu.a & 0xFF, 0x3D)

            h.put(SAVED_WORLD, 0x00)
            h.put16(0x7E00A0, 0x0098)
            h.call("FortressD9_MinecartOamProps", a=0x7D, db=0x31, long_call=True)
            self.assertEqual(h.cpu.a & 0xFF, 0x7D)

            # 2. Sprite_Minecart_Prep in Fortress D9 ($001C Abyss): spawns cleanly even with
            #    Subtype=0 while D6 Track 0 is parked in $0098, and NEVER mutates D6 track state!
            slot = 2
            h.put(0x7E001B, 1)
            h.put(SAVED_WORLD, 0x40)
            h.put16(0x7E048E, 0x001C)
            h.put16(0x7E00A0, 0x001C)
            h.put(0x7E0DD0 + slot, 0x09)  # SprState active
            h.put(0x7E0E30 + slot, 0x00)  # SprSubtype = 0 (overlaps D6 Track 0 ID)
            h.put(0x7E0D10 + slot, 0x80)  # SprX
            h.put(0x7E0D30 + slot, 0x1C)  # SprXH
            h.put(0x7E0D00 + slot, 0x60)  # SprY
            h.put(0x7E0D20 + slot, 0x02)  # SprYH
            h.put(0x7E0DE0 + slot, 0x00)  # SprMiscB
            h.put16(MINECART_TRACK_ROOM, 0x0098)
            h.put16(MINECART_TRACK_X, 0x1160)
            h.put16(MINECART_TRACK_Y, 0x1380)
            h.call("Sprite_Minecart_Prep", x=slot, db=0x31, long_call=True)
            self.assertEqual(h.get(0x7E0DD0 + slot), 0x09, "Fortress D9 minecart must survive Prep")
            self.assertEqual(h.get(0x7E0E40 + slot), 0x04, "SprNbrOAM initialized")
            self.assertEqual(h.get(0x7E0F60 + slot), 0xE0, "SprHitbox initialized")
            # D6 Track 0 state completely preserved
            self.assertEqual(h.get16(MINECART_TRACK_ROOM), 0x0098)
            self.assertEqual(h.get16(MINECART_TRACK_X), 0x1160)
            self.assertEqual(h.get16(MINECART_TRACK_Y), 0x1380)

            # Negative control: D6 LW Room $0077 with Track 0 parked in $0098 STILL kills mismatched cart
            h.put(SAVED_WORLD, 0x00)
            h.put16(0x7E048E, 0x0077)
            h.put16(0x7E00A0, 0x0077)
            h.put(0x7E0DD0 + slot, 0x09)
            h.call("Sprite_Minecart_Prep", x=slot, db=0x31, long_call=True)
            self.assertEqual(h.get(0x7E0DD0 + slot), 0x00, "D6 LW room mismatch must still kill cart")

            # 3. Minecart_Release in Fortress D9 ($001C Abyss): clears riding state without
            #    overwriting D6 Track 0 room/coords!
            h.put(SAVED_WORLD, 0x40)
            h.put16(0x7E00A0, 0x001C)
            h.put(0x7E0035, 0x01)          # !LinkInCart = 1
            h.put16(MINECART_CURRENT, slot)
            h.put(0x7E0D50 + slot, 0x20)   # SprXSpeed
            h.put(0x7E0D40 + slot, 0x10)   # SprYSpeed
            h.put(0x7E0D10 + slot, 0x48)
            h.put(0x7E0D30 + slot, 0x1C)
            h.put(0x7E0D00 + slot, 0x88)
            h.put(0x7E0D20 + slot, 0x02)
            h.call("Minecart_Release", x=slot, db=0x31, long_call=False)
            self.assertEqual(h.get(0x7E0035), 0x00, "!LinkInCart cleared on Fortress release")
            self.assertEqual(h.get16(MINECART_CURRENT), 0x0000)
            self.assertEqual(h.get(0x7E0D50 + slot), 0x00)
            self.assertEqual(h.get(0x7E0D40 + slot), 0x00)
            # D6 Track 0 state still 100% untouched!
            self.assertEqual(h.get16(MINECART_TRACK_ROOM), 0x0098)
            self.assertEqual(h.get16(MINECART_TRACK_X), 0x1160)
            self.assertEqual(h.get16(MINECART_TRACK_Y), 0x1380)

            # Negative control: Minecart_Release in D6 LW Room $0097 updates Track 0 normally
            h.put(SAVED_WORLD, 0x00)
            h.put16(0x7E00A0, 0x0097)
            h.put(0x7E0035, 0x01)
            h.put16(MINECART_CURRENT, slot)
            h.call("Minecart_Release", x=slot, db=0x31, long_call=False)
            self.assertEqual(h.get16(MINECART_TRACK_ROOM), 0x0097, "D6 LW release must still record room")
        finally:
            h.close()


if __name__ == "__main__":
    unittest.main()

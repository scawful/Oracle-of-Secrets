#!/usr/bin/env python3
"""Compiled 65816 CPU verification for the D4 Zora Temple Living Water prototype.

Exercises the real assembled Bank $6F / Bank $50 / Bank $2C / Bank $07 bytes
under LakeSnes's 65816 CPU core without writing to any project or scratch files.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import shutil
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Tests"))

from _lakesnes_cache import Cpu, find_lakesnes, load_lakesnes_lib  # noqa: E402
from d4_compiled_fight_check import Fixture  # noqa: E402


def _resolve_proto_artifacts() -> tuple[Path | None, Path | None]:
    rom_env = os.environ.get("OOS_D4_PROTO_ROM")
    sym_env = os.environ.get("OOS_D4_PROTO_SYM")
    if rom_env and sym_env:
        return Path(rom_env), Path(sym_env)
    default_rom = ROOT / "Roms" / "oos168x.sfc"
    default_sym = ROOT / "Roms" / "oos168x.sym"
    if default_rom.is_file() and default_sym.is_file():
        return default_rom, default_sym
    return None, None


def _load_labels(sym_path: Path) -> dict[str, int]:
    labels = {
        m[3]: int(m[1] + m[2], 16)
        for m in re.finditer(r"(?m)^([0-9A-Fa-f]{2}):([0-9A-Fa-f]{4})\s+(\S+)$", sym_path.read_text())
    }
    labels.update(
        {
            name: int(val, 16)
            for name, val in re.findall(r"(?m)^(\w+)\s*=\s*\$([0-9A-Fa-f]+)", (ROOT / "Core/symbols.asm").read_text())
        }
    )
    return labels


class D4LivingWaterProtoCompiledTest(unittest.TestCase):
    lib = None
    rom: bytes = b""
    labels: dict[str, int] = {}

    @classmethod
    def setUpClass(cls) -> None:
        rom_path, sym_path = _resolve_proto_artifacts()
        if rom_path is None or sym_path is None or not rom_path.is_file() or not sym_path.is_file():
            raise unittest.SkipTest("Set OOS_D4_PROTO_ROM and OOS_D4_PROTO_SYM (or build Roms/oos168x.sfc)")
        lakesnes = find_lakesnes(root=ROOT)
        if not lakesnes or not shutil.which("cc"):
            raise unittest.SkipTest("LakeSnes checkout or C compiler unavailable")
        cls.lib = load_lakesnes_lib(lakesnes=lakesnes, root=ROOT, cpu_cls=Cpu)
        cls.rom = rom_path.read_bytes()
        cls.labels = _load_labels(sym_path)

    def _fresh(self) -> Fixture:
        return Fixture(self.lib, self.rom, self.labels)

    def _call_long_mx16(self, f: Fixture, name: str, x: int, limit: int = 2000) -> None:
        cpu = f.cpu
        cpu.mf = False
        cpu.xf = False
        cpu.x = x & 0xFFFF
        address = f.addr(name)
        assert address is not None, name
        cpu.k = address >> 16
        cpu.pc = address & 0xFFFF
        sp = cpu.sp
        f.put(sp, address >> 16)
        f.put(sp - 1, 0x6F)
        f.put(sp - 2, 0xFF)
        cpu.sp -= 3
        sentinel = (address & 0xFF0000) | 0x7000
        for _ in range(limit):
            if (cpu.k << 16 | cpu.pc) == sentinel:
                self.assertFalse(f.bad_writes, f"unexpected writes: {f.bad_writes}")
                self.assertEqual(cpu.sp, sp)
                self.assertFalse(cpu.mf)
                self.assertFalse(cpu.xf)
                return
            f.lib.cpu_runOpcode(f.p)
        raise AssertionError((name, "instruction limit", f"{cpu.k:02X}:{cpu.pc:04X}"))

    def _run_to_targets(
        self,
        f: Fixture,
        entry_name: str,
        targets: set[int],
        *,
        a: int = 0,
        x: int = 0,
        y: int = 0,
        db: int = 0x2C,
        m8: bool = True,
        x8: bool = True,
        sp_delta: int = 0,
        limit: int = 5000,
    ) -> int:
        cpu = f.cpu
        cpu.mf = m8
        cpu.xf = x8
        cpu.a = a & (0xFF if m8 else 0xFFFF)
        cpu.x = x & (0xFF if x8 else 0xFFFF)
        cpu.y = y & (0xFF if x8 else 0xFFFF)
        cpu.db = db
        address = f.addr(entry_name)
        assert address is not None, entry_name
        cpu.k = address >> 16
        cpu.pc = address & 0xFFFF
        sp = cpu.sp
        for _ in range(limit):
            cur = (cpu.k << 16) | cpu.pc
            if cur in targets:
                self.assertFalse(f.bad_writes, f"unexpected writes: {f.bad_writes}")
                self.assertEqual(cpu.sp, sp + sp_delta, f"{entry_name} stack imbalance")
                return cur
            if cur in f.stubs:
                f.stub(f.stubs[cur])
            f.lib.cpu_runOpcode(f.p)
        raise AssertionError((entry_name, "target not reached", f"{cpu.k:02X}:{cpu.pc:04X}"))

    def test_select_room36_flooded_vs_drained(self) -> None:
        p36 = ((0x1F & 0x7F) * 0x8000) + 3 * 0x36
        flooded_ptr = int.from_bytes(self.rom[p36 : p36 + 3], "little")
        # Require the assembled drained stream export. Do not fall back to the
        # flooded pointer — that greenwashed an empty RoomStateTable pre–Wave-5.
        drained_ptr = (
            self.labels.get("Oracle_D4Water36Drained")
            or self.labels.get("D4Water36Drained")
        )
        self.assertIsNotNone(
            drained_ptr,
            "proto sym must export Oracle_D4Water36Drained (or D4Water36Drained)",
        )
        self.assertNotEqual(
            drained_ptr,
            flooded_ptr,
            "drained stream must be distinct from the flooded room-table pointer",
        )

        f = self._fresh()
        try:
            f.word(0x7E00A0, 0x0036)
            f.put(0x7EF411, 0x00)
            self._call_long_mx16(f, "D4LivingWater_SelectRoom36", x=0x36 * 3)
            got_flooded = f.get(0xB7) | (f.get(0xB8) << 8) | (f.get(0xB9) << 16)
            self.assertEqual(got_flooded, flooded_ptr)

            f.word(0x7E00A0, 0x0036)
            f.put(0x7EF411, 0x20)
            self._call_long_mx16(f, "D4LivingWater_SelectRoom36", x=0x36 * 3)
            got_drained = f.get(0xB7) | (f.get(0xB8) << 8) | (f.get(0xB9) << 16)
            self.assertEqual(got_drained, drained_ptr)

            # Unlisted room ($0037) falls back to base table pointer even with Drain bit set
            p37 = ((0x1F & 0x7F) * 0x8000) + 3 * 0x37
            ptr37 = int.from_bytes(self.rom[p37 : p37 + 3], "little")
            f.word(0x7E00A0, 0x0037)
            self._call_long_mx16(f, "D4LivingWater_SelectRoom36", x=0x37 * 3)
            got37 = f.get(0xB7) | (f.get(0xB8) << 8) | (f.get(0xB9) << 16)
            self.assertEqual(got37, ptr37)
        finally:
            f.close()

    def test_is_water_reload_room_contract(self) -> None:
        f = self._fresh()
        try:
            for room in (0x0025, 0x0026, 0x0027, 0x0036, 0x0018):
                f.put(0x7E001B, 1)
                f.word(0x7E00A0, room)
                f.word(0x7E00A2, room)
                f.call("D4LivingWater_IsWaterReloadRoom", long_return=True, m8=True)
                self.assertTrue(f.cpu.c, f"room ${room:04X} should qualify")

            for indoors, a0, a2 in ((1, 0x0037, 0x0037), (1, 0x0044, 0x0044), (1, 0x0036, 0x0026), (0, 0x0036, 0x0036)):
                f.put(0x7E001B, indoors)
                f.word(0x7E00A0, a0)
                f.word(0x7E00A2, a2)
                f.call("D4LivingWater_IsWaterReloadRoom", long_return=True, m8=True)
                self.assertFalse(f.cpu.c, f"case {(indoors, a0, a2)} should not qualify")
        finally:
            f.close()

    def test_tick_currents_still_pool_drain_and_reflood(self) -> None:
        def setup_room36(x_px: int, y_px: int, *, state_5d: int, diving: int, water_flags: int = 0, btn_a: bool = False) -> Fixture:
            f = self._fresh()
            f.put(0x1B, 1)
            f.put(0x10, 7)
            f.put(0x11, 0)
            f.word(0xA0, 0x0036)
            f.word(0x22, x_px)
            f.word(0x20, y_px)
            f.put(0x5D, state_5d)
            f.put(0x0AAB, diving)
            f.put(0x7EF411, water_flags)
            f.put(0xF6, 0x80 if btn_a else 0x00)
            return f

        # 1. East Moving Canal on surface sets southward current $82.
        f = setup_room36(0x0180, 0x00A0, state_5d=4, diving=0)
        try:
            f.call("D4LivingWater_Tick", long_return=True, m8=True)
            self.assertEqual(f.get(0x7E0AB9), 0x82)
        finally:
            f.close()

        # 2. East Moving Canal while Zora Diving bypasses current & clears stale $0AB9 (calm undertow).
        f = setup_room36(0x0180, 0x00A0, state_5d=4, diving=1)
        try:
            f.put(0x7E0AB9, 0x82)
            f.call("D4LivingWater_Tick", long_return=True, m8=True)
            self.assertEqual(f.get(0x7E0AB9), 0x00)
        finally:
            f.close()

        # 2b. Shallow wading ($5D=0, $0114=$09) in $0038 lower pool and $0036 east canal is camera-safe (no $0AB9, no $03F3, no post-scroll $20/$22 mutation).
        for wroom, wx, wy in ((0x0038, 0x0080, 0x0170), (0x0036, 0x01C0, 0x00C0)):
            f = setup_room36(wx, wy, state_5d=0, diving=0)
            try:
                f.word(0xA0, wroom)
                f.put(0x0114, 0x09)
                f.put(0x7E0AB9, 0x83)
                f.put(0x7E03F3, 0x00)
                f.call("D4LivingWater_Tick", long_return=True, m8=True)
                self.assertEqual(f.get(0x7E0AB9), 0x00, f"room ${wroom:04X} wading must clear $0AB9")
                self.assertEqual(f.get(0x7E03F3), 0x00, f"room ${wroom:04X} wading must not write $03F3")
                self.assertEqual(f.get(0x22) | (f.get(0x23) << 8), wx)
                self.assertEqual(f.get(0x20) | (f.get(0x21) << 8), wy)
            finally:
                f.close()

        # 3. Center Still Pool surface swim clears stale $0AB9 to $00.
        for sx, sy in ((0x0100, 0x0100), (0x0100, 0x0120)):
            f = setup_room36(sx, sy, state_5d=4, diving=0)
            try:
                f.put(0x7E0AB9, 0x82)
                f.call("D4LivingWater_Tick", long_return=True, m8=True)
                self.assertEqual(f.get(0x7E0AB9), 0x00)
            finally:
                f.close()

        # 3b. Unrelated room ($0006) does not have $0AB9 overwritten by D4LivingWater_Tick.
        f = setup_room36(0x0100, 0x0100, state_5d=0, diving=0)
        try:
            f.word(0xA0, 0x0006)
            f.put(0x7E0AB9, 0x83)
            f.call("D4LivingWater_Tick", long_return=True, m8=True)
            self.assertEqual(f.get(0x7E0AB9), 0x83)
        finally:
            f.close()

        # 4. Underwater [A]-pull Drain Plug sets $60 ($20 drained | $40 raft weighted), latches $0642=1, resets dive, triggers $11=$15 reload.
        # Raft bit remapped off $10 (Inlet) to $40 — 2026-12-09.
        f = setup_room36(0x00F8, 0x0154, state_5d=4, diving=1, water_flags=0x00, btn_a=True)
        try:
            f.put(0xEE, 1)
            f.put(0x5E, 2)
            f.put(0x4B, 0x0C)
            f.put(0x0642, 0x00)
            f.call("D4LivingWater_Tick", long_return=True, m8=True)
            self.assertEqual(f.get(0x7EF411) & 0x60, 0x60)
            self.assertEqual(f.get(0x0642), 0x01)
            self.assertEqual(f.get(0x7E0AAB), 0x00)
            self.assertEqual(f.get(0x5D), 0x00)
            self.assertEqual(f.get(0xEE), 0x00)
            self.assertEqual(f.get(0x5E), 0x00)
            self.assertEqual(f.get(0x4B), 0x00)
            self.assertEqual(f.get(0x012F), 0x1B)
            self.assertEqual(f.get(0x012E), 0x38)
            self.assertEqual(f.get(0xA2) | (f.get(0xA3) << 8), 0x0036)
            self.assertEqual(f.get(0x11), 0x15)
        finally:
            f.close()

        # 5. Dry rim Re-Flood valve clears $60 ($20 | $40), clears $0642=0, and triggers $11=$15 reload.
        f = setup_room36(0x00B8, 0x00B4, state_5d=0, diving=0, water_flags=0x60, btn_a=True)
        try:
            f.put(0xEE, 0)
            f.put(0x0642, 0x01)
            f.call("D4LivingWater_Tick", long_return=True, m8=True)
            self.assertEqual(f.get(0x7EF411) & 0x60, 0x00)
            self.assertEqual(f.get(0x0642), 0x00)
            self.assertEqual(f.get(0x012F), 0x25)
            self.assertEqual(f.get(0x012E), 0x38)
            self.assertEqual(f.get(0x11), 0x15)
        finally:
            f.close()

        # 5b. Weighted raft latch holds $0642=1 on subsequent active ticks in $0036 while !D4Water_Raft36Weighted is set.
        f = setup_room36(0x0100, 0x0100, state_5d=0, diving=0, water_flags=0x60, btn_a=False)
        try:
            f.put(0x0642, 0x00)
            f.call("D4LivingWater_Tick", long_return=True, m8=True)
            self.assertEqual(f.get(0x0642), 0x01)
        finally:
            f.close()

    def test_spillway_surface_current_releases_at_wall(self) -> None:
        f = self._fresh()
        try:
            f.put(0x1B, 1)
            f.put(0x10, 7)
            f.word(0xA0, 0x0037)
            f.put(0xEE, 1)
            f.put(0x5D, 4)
            map_a = 0x7F2000
            map_b = 0x7F3000
            # Use the measured southwest wall and water beside it. Make map A
            # disagree so an accidental layer-A probe fails the open cases.
            for row in range(52, 58):
                for col in range(33, 37):
                    f.put(map_a + row * 64 + col, 0x02)
                    f.put(map_b + row * 64 + col, 0x02 if col == 33 and row >= 54 else 0x08)

            def tick_at(x: int, y: int, expected: int, flags: int = 0) -> None:
                world_x, world_y = 0x0E00 + x, 0x0600 + y
                f.word(0x22, world_x)
                f.word(0x20, world_y)
                f.put(0x7EF411, flags)
                f.writes.clear()
                f.call("D4LivingWater_Tick", long_return=True)
                self.assertEqual(f.get(0x7E0AB9), expected, (x, y, flags))
                self.assertEqual(f.get(0x7EF411), flags)
                self.assertEqual(f.get(0xEE), 1)
                self.assertEqual(f.get(0x5D), 4)
                self.assertEqual(f.get(0x22) | (f.get(0x23) << 8), world_x)
                self.assertEqual(f.get(0x20) | (f.get(0x21) << 8), world_y)
                self.assertFalse(any(map_a <= address < map_b + 0x1000 for address, _ in f.writes))

            # Repeated ticks at the pin and positions around the north edge.
            # At y420 only the lower probe hits the wall. This tests the latch
            # as steering proceeds, independently of the game's movement loop.
            tick_at(272, 416, 0x83)
            for y in (440, 440, 439, 428, 420, 417):
                tick_at(272, y, 0)
            tick_at(272, 416, 0x83)
            tick_at(273, 440, 0)     # Still hits the wall after a two-pixel push.
            tick_at(274, 440, 0x83)  # Landing on the last open column is safe.

            # Reverse the corner contacts with an ordinary $01 wall so the
            # upper-only probe is tested independently of the lower one.
            f.put(map_b + 53 * 64 + 33, 0x01)
            f.put(map_b + 54 * 64 + 33, 0x08)
            tick_at(272, 420, 0)
            f.put(map_b + 53 * 64 + 33, 0x08)
            tick_at(272, 420, 0, flags=0x80)
            tick_at(272, 420, 0x83, flags=0x10)  # Open inlet, current active.
            tick_at(272, 420, 0, flags=0x90)

            # Call the unmodified pre-scroll hook to verify the strong
            # current still pushes and caps opposing thrust in open water.
            tick_at(280, 416, 0x83)
            f.cpu.db = 0x07
            f.word(0x033A, 1)
            f.word(0x033E, 0x0180)
            f.call("ZoraSwim_ApplySeaCurrent", long_return=True)
            self.assertEqual(f.get(0x22) | (f.get(0x23) << 8), 0x0E00 + 278)
            self.assertEqual(f.get(0x033E) | (f.get(0x033F) << 8), 0x0080)

            tick_at(272, 440, 0)
            f.call("ZoraSwim_ApplySeaCurrent", long_return=True)
            self.assertEqual(f.get(0x22) | (f.get(0x23) << 8), 0x0E00 + 272)
        finally:
            f.close()

    def test_spillway_bank_return(self) -> None:
        f = self._fresh()
        try:
            f.put(0x1B, 1)
            f.put(0x10, 7)
            f.word(0xA0, 0x37)
            f.put(0x5D, 4)
            f.put(0xEE, 1)
            map_b = 0x7F3000

            def check(x, y, pad, latch, *, flags=0):
                f.word(0x22, 0x0E00 + x)
                f.word(0x20, 0x0600 + y)
                f.put(0xF0, pad)
                f.put(0x7EF411, flags)
                f.call("D4LivingWater_Tick", long_return=True)
                self.assertEqual(f.get(0x7E0AB9), latch, (x, y, pad, flags))
                self.assertEqual(f.get(0x7EF411), flags)

            # A swimmer at the south bank can steer Right in either inlet
            # state. One pixel away from it, the main current takes over.
            f.put(map_b + 60 * 64 + 17, 0x02)
            check(120, 456, 0x05, 0)
            check(120, 455, 0x05, 0x83)
            check(120, 456, 0x01, 0)
            check(120, 455, 0x01, 0x83)
            check(120, 456, 0x05, 0, flags=0x10)
            check(120, 456, 0x01, 0, flags=0x10)
            check(120, 456, 0, 0x83, flags=0x10)
            check(120, 456, 0, 0, flags=0x80)
            # Northbound turn alongside the protruding bank and east wall.
            f.put(map_b + 55 * 64 + 22, 0x01)
            check(160, 424, 0x09, 0)
            check(159, 424, 0x09, 0)
            check(160, 424, 0, 0x83)
            f.put(map_b + 55 * 64 + 22, 0x08)
            f.put(0x7F2000 + 55 * 64 + 22, 0x02)
            check(160, 424, 0x09, 0)
            # The corner makes room for swim momentum with either inlet state.
            # Turning late still leaves a way to correct south onto the raised bank.
            for flags in (0, 0x10):
                check(160, 402, 0x01, 0, flags=flags)
                check(180, 392, 0x05, 0, flags=flags)
                check(180, 392, 0, 0x83, flags=flags)
                check(185, 392, 0x01, 0x83, flags=flags)
                check(180, 383, 0x01, 0x83, flags=flags)
            # Beyond the turn, only the native lower plane supplies bank contact.
            f.put(0x7F2000 + 55 * 64 + 52, 0x02)
            check(400, 424, 0x09, 0x83)
            f.put(map_b + 55 * 64 + 52, 0x01)
            check(400, 424, 0x09, 0)
        finally:
            f.close()

    def test_spillway_west_stair_shelter(self) -> None:
        f = self._fresh()
        try:
            f.put(0x1B, 1)
            f.put(0x10, 7)
            f.word(0xA0, 0x0037)
            f.put(0x5D, 4)
            f.put(0xEE, 1)
            # Water under both west probes isolates the shelter from wall contact.
            for row in range(36, 42):
                for col in range(5, 15):
                    f.put(0x7F3000 + row * 64 + col, 0x08)

            def check(x: int, y: int, expected: int) -> None:
                f.word(0x22, 0x0E00 + x)
                f.word(0x20, 0x0600 + y)
                f.put(0x7E0AB9, 0xFF)
                f.call("D4LivingWater_Tick", long_return=True)
                self.assertEqual(f.get(0x7E0AB9), expected, (x, y))

            # Both sides of the pocket, recording positions and open-water edges.
            for x, y in ((48, 288), (50, 296), (97, 296), (104, 302), (111, 311)):
                check(x, y, 0)
            for x, y in ((97, 287), (112, 296), (104, 312)):
                check(x, y, 0x83)
            self.assertEqual(f.get(0x7EF411), 0)
            f.put(0xEE, 0)
            check(97, 296, 0x83)
            f.put(0xEE, 1)
            f.put(0x7EF411, 0x10)  # Opening the inlet does not operate the sluice.
            check(97, 296, 0)
            check(112, 296, 0x83)
            f.put(0x7EF411, 0x80)
            check(112, 296, 0)
            self.assertEqual(f.get(0x7EF411), 0x80)
        finally:
            f.close()

    def test_warden_order_a_and_protector_baby_reunion(self) -> None:
        f = self._fresh()
        try:
            for name, v in (("SprState", 9), ("SprType", 0x11), ("SprSubtype", 3), ("SprHealth", 24), ("SprX", 128), ("SprY", 128), ("SprHitbox", 7)):
                f.spr(name, v)
            f.word(0x22, 128)
            f.word(0x20, 128)

            # Open-air charge timeout returns to .approach, never .vent.
            f.spr("SprAction", 3)
            f.spr("SprXSpeed", 16)
            f.spr("SprYSpeed", 0)
            f.spr("SprTimerA", 0)
            f.blocked = False
            f.step_delta = None
            f.call("D4Warden_Main")
            self.assertEqual((f.spr("SprAction"), f.spr("SprMiscB")), (1, 1))

            # Wall/pillar crash sets 120f ($78) stun and 8px recoil.
            f.spr("SprAction", 3)
            f.spr("SprTimerA", 20)
            f.blocked = True
            f.spr("SprX", 208)
            f.spr("SprXSpeed", 32)
            f.spr("SprYSpeed", 0)
            f.call("D4Warden_Main")
            self.assertEqual((f.spr("SprAction"), f.spr("SprTimerA"), f.spr("SprX")), (9, 0x78, 200))

            # Center relief valve triggers .vent ($78) with SprTimerC=$F0 cooldown.
            f.spr("SprAction", 1)
            f.spr("SprTimerA", 20)
            f.spr("SprTimerC", 0)
            f.word(0x22, 128)
            f.word(0x20, 144)
            f.put(0xF6, 0x80)
            f.call("D4Warden_Main")
            self.assertEqual((f.spr("SprAction"), f.spr("SprTimerA"), f.spr("SprTimerC")), (9, 0x78, 0xF0))

            # Opening 16f stun flash writes bright ivory $5BBE to $7EC6A4.
            f.put(0x10, 7)
            f.put(0x11, 0)
            f.spr("SprMiscG", 1)
            f.spr("SprAction", 9)
            f.spr("SprTimerA", 0x70)
            f.call("D4Warden_UpdatePaletteCue")
            self.assertEqual(f.get(0x7EC6A4) | (f.get(0x7EC6A5) << 8), 0x5BBE)

            # A fresh Healing cast at the Protector completes ZoraMaskQuestDone.
            if f.addr("SongTint_Start"):
                f.stubs[f.addr("SongTint_Start")] = "SongTint_Start"
            f.spr("SprState", 0)
            for name, v in (("SprState", 9), ("SprType", 0xB8), ("SprSubtype", 2), ("SprMiscA", 1)):
                f.spr(name, v, slot=12)
            f.put(0xFE, 1)
            f.put(0x7EF3CC, 9)
            for hold in (0, 0x7F):
                f.put(0x03F0, hold)
                f.call("D4Zora_ProtectorMain", x=12)
                self.assertEqual((f.get(0xFE), f.spr("SprAction", slot=12), f.get(0x7EF3CC)), (1, 0, 9))
            f.put(0x03F0, 0x80)
            f.call("D4Zora_ProtectorMain", x=12)
            self.assertEqual((f.spr("SprAction", slot=12), f.spr("SprTimerD", slot=12)), (1, 96))
            f.spr("SprTimerD", 0, slot=12)
            f.call("D4Zora_ProtectorMain", x=12)
            self.assertEqual(f.get(0x7EF302), 1)
            self.assertEqual(f.get(0x7EF3CC), 0)
            self.assertIn("Link_ReceiveItem", f.calls)
        finally:
            f.close()

    def test_wave5_dive_lift_guard_and_baby_floor_parity(self) -> None:
        f = self._fresh()
        try:
            f.cpu.db = 0x07
            f.put(0x7EF379, 0xFF)
            f.put(0x02E0, 0)
            f.put(0x02B2, 0x02)  # Zora Mask form (not Minish $05)

            f.put(0x0AAB, 0)
            f.call("CheckForMinishLift", a=0x40, long_return=True, m8=True)
            self.assertEqual(f.cpu.a & 0xFF, 0x40)

            f.put(0x0AAB, 1)
            f.put(0x1B, 0)  # Overworld dive keeps Lift off
            f.call("CheckForMinishLift", a=0x40, long_return=True, m8=True)
            self.assertEqual(f.cpu.a & 0xFF, 0x00)

            # Dive-lift v3: indoor diving Zora lifts submerged pots in every room; boots stay off.
            f.put(0x1B, 1)
            for room in (0x37, 0x38, 0x44, 0x12B):
                f.put(0xA0, room & 0xFF)
                f.put(0xA1, room >> 8)
                f.call("CheckForMinishLift", a=0x40, long_return=True, m8=True)
                self.assertEqual(f.cpu.a & 0xFF, 0x40, hex(room))
                f.call("CheckForMinishLift", a=0x04, long_return=True, m8=True)
                self.assertEqual(f.cpu.a & 0xFF, 0x00, hex(room))
            f.put(0x02B2, 0x00)  # diving without the Zora Mask: no lift
            f.call("CheckForMinishLift", a=0x40, long_return=True, m8=True)
            self.assertEqual(f.cpu.a & 0xFF, 0x00)
            f.put(0x02B2, 0x02)

            # Throw completion keeps dive speed $5E=$08 only for indoor diving Zora in state $00.
            for diving, indoors, state, expect in ((1, 1, 0, 0x08), (0, 1, 0, 0x00), (1, 0, 0, 0x00), (1, 1, 4, 0x00)):
                f.put(0x0AAB, diving)
                f.put(0x1B, indoors)
                f.put(0x5D, state)
                f.put(0x5E, 0x0C)
                f.put(0x0308, 0x80)
                f.put(0x48, 0x01)
                f.call("ExtraMasks_ZoraDiveThrowSpeed", long_return=True, m8=True)
                self.assertEqual(f.get(0x5E), expect, (diving, indoors, state))
                self.assertEqual(f.get(0x0308), 0x00)
                self.assertEqual(f.get(0x48), 0x00)
            f.put(0x5D, 0)
            f.put(0x0AAB, 1)

            # Overlapping coordinates on mismatched floors must return C=0.
            f.cpu.db = 0x2C
            f.spr("SprX", 100, slot=6)
            f.spr("SprY", 100, slot=6)
            f.spr("SprX", 100, slot=7)
            f.spr("SprY", 100, slot=7)
            f.spr("SprFloor", 0, slot=6)
            f.spr("SprFloor", 1, slot=7)
            f.cpu.y = 7
            f.call("ZoraBaby_IsOnTopOfSprite", x=6, long_return=False, m8=True)
            self.assertFalse(f.cpu.c)

            f.spr("SprFloor", 1, slot=6)
            f.cpu.y = 7
            f.call("ZoraBaby_IsOnTopOfSprite", x=6, long_return=False, m8=True)
            self.assertTrue(f.cpu.c)
        finally:
            f.close()

    def test_room38_sluice_lever_calms_connected_river(self) -> None:
        f = self._fresh()
        try:
            # 1. Press [A] on $0038 Aqueduct SE dry sluice deck (x=$0190, y=$0178) -> sets $80 & SFX3.1B/SFX2.38 without reload
            f.put(0x1B, 1)
            f.put(0x10, 7)
            f.put(0x11, 0)
            f.word(0xA0, 0x0038)
            f.word(0x22, 0x0190)
            f.word(0x20, 0x0178)
            f.put(0x5D, 0)
            f.put(0xEE, 0)
            f.put(0x0AAB, 0)
            f.put(0x7E0AB9, 0x83)
            f.put(0x7EF411, 0x00)
            f.put(0xF6, 0x80)
            f.call("D4LivingWater_Tick", long_return=True, m8=True)
            self.assertEqual(f.get(0x7EF411) & 0x80, 0x80)
            self.assertEqual(f.get(0x7E0AB9), 0x00)
            self.assertEqual(f.get(0x012F), 0x1B)
            self.assertEqual(f.get(0x012E), 0x38)
            self.assertEqual(f.get(0x11), 0x00)

            # 2. Connected River zones across $0036, $0037, and $0038 East Waterfall calm while $80 set
            for room, x_px, y_px in (
                (0x0036, 0x0180, 0x00A0),
                (0x0037, 0x00F0, 0x0130),
                (0x0038, 0x01A8, 0x0080),
            ):
                f.word(0xA0, room)
                f.word(0x22, x_px)
                f.word(0x20, y_px)
                f.put(0x5D, 4)
                f.put(0xF6, 0x00)
                f.put(0x7E0AB9, 0x82)
                f.call("D4LivingWater_Tick", long_return=True, m8=True)
                self.assertEqual(f.get(0x7E0AB9), 0x00, f"room ${room:04X} surface current should be calmed")

            # Verify $0038 lower shallow wading pool remains static even when $80==0 (both $5D=0 wading and $5D=4 swim)
            # while $0038 East Waterfall sets South $82 when uncalmed ($80==0).
            f.put(0x7EF411, 0x00)
            f.word(0xA0, 0x0038)
            for test_5d in (0, 4):
                f.word(0x22, 0x0080)
                f.word(0x20, 0x0170)
                f.put(0x5D, test_5d)
                f.put(0x0114, 0x09)
                f.put(0xF6, 0x00)
                f.put(0x7E0AB9, 0x83)
                f.put(0x7E03F3, 0x00)
                f.call("D4LivingWater_Tick", long_return=True, m8=True)
                self.assertEqual(f.get(0x7E0AB9), 0x00, f"$0038 lower pool $5D={test_5d} must stay calm")
                self.assertEqual(f.get(0x7E03F3), 0x00)

            f.word(0x22, 0x01A8)
            f.word(0x20, 0x0080)
            f.put(0x5D, 4)
            f.put(0xF6, 0x00)
            f.put(0x7E0AB9, 0x00)
            f.call("D4LivingWater_Tick", long_return=True, m8=True)
            self.assertEqual(f.get(0x7E0AB9), 0x82)
            f.put(0x7EF411, 0x80)

            # 3. Toggling [A] again on $0038 SE sluice (even with Human+Pegasus Boots $5D=$11) clears $80, resets $5D=0, and restores currents
            f.word(0xA0, 0x0038)
            f.word(0x22, 0x0190)
            f.word(0x20, 0x0178)
            f.put(0x5D, 0x11)
            f.put(0x0372, 0x01)
            f.put(0xF6, 0x80)
            f.call("D4LivingWater_Tick", long_return=True, m8=True)
            self.assertEqual(f.get(0x7EF411) & 0x80, 0x00)
            self.assertEqual(f.get(0x5D), 0x00)
            self.assertEqual(f.get(0x0372), 0x00)

            f.word(0xA0, 0x0036)
            f.word(0x22, 0x0180)
            f.word(0x20, 0x00A0)
            f.put(0x5D, 4)
            f.put(0xF6, 0x00)
            f.call("D4LivingWater_Tick", long_return=True, m8=True)
            self.assertEqual(f.get(0x7E0AB9), 0x82)
        finally:
            f.close()

    def test_dive_zone_table_gate_curtain_undercurrent_and_cansurface(self) -> None:
        f = self._fresh()
        try:
            f.put(0x1B, 1)
            f.put(0x10, 7)
            f.put(0x11, 0)
            f.put(0x0AAB, 1)

            # 1. $0036 Sanctum Lip GATE hides diver ($4B=$0C) & blocks resurfacing while flooded; cleared once Plug36Drained ($20) set
            f.word(0xA0, 0x0036)
            f.word(0x22, 0x00F8)  # probe x = 0x0100 in [0x00D0, 0x0128)
            f.word(0x20, 0x0100)  # probe y = 0x010C in [0x0100, 0x0118)
            f.put(0x4B, 0x00)
            f.put(0x7EF411, 0x00)
            f.call("D4LivingWater_Tick", long_return=True, m8=True)
            self.assertEqual(f.get(0x4B), 0x0C)
            f.call("D4DiveZone_CanSurface", long_return=True, m8=True)
            self.assertFalse(f.cpu.c, "flooded $0036 lip should block surfacing")

            f.put(0x7EF411, 0x20)
            f.call("D4LivingWater_Tick", long_return=True, m8=True)
            self.assertEqual(f.get(0x4B), 0x00)
            f.call("D4DiveZone_CanSurface", long_return=True, m8=True)
            self.assertTrue(f.cpu.c, "drained $0036 lip should allow surfacing")

            # 2. $0045 Option B southeast curtain: x=$00F0..$0160, y=$0140..$01A0.
            f.word(0xA0, 0x0045)
            f.word(0x22, 0x0120)  # probe x = 0x0128
            f.word(0x20, 0x0164)  # probe y = 0x0170
            f.put(0x4B, 0x00)
            f.put(0x7E0ABA, 0x00)
            f.put(0x7EF411, 0x00)
            f.call("D4LivingWater_Tick", long_return=True, m8=True)
            self.assertEqual(f.get(0x4B), 0x0C)
            self.assertEqual(f.get(0x7E0ABA), 0x01)
            f.call("D4DiveZone_CanSurface", long_return=True, m8=True)
            self.assertFalse(f.cpu.c, "$0045 SE curtain should block surfacing")

            # Swimming clear west of the SE curtain clears both overhead flags.
            f.word(0x22, 0x00B8)
            f.call("D4LivingWater_Tick", long_return=True, m8=True)
            self.assertEqual(f.get(0x4B), 0x00)
            self.assertEqual(f.get(0x7E0ABA), 0x00)

            # 2b. $0044 Covered Dive Deck CURTAIN ($0148..$0188, $0160..$01CE) sets $4B=$0C, !RootCurtainOverhead=1
            f.word(0xA0, 0x0044)
            f.word(0x22, 0x0160)  # probe x = 0x0168
            f.word(0x20, 0x0180)  # probe y = 0x018C
            f.put(0x4B, 0x00)
            f.put(0x7E0ABA, 0x00)
            f.call("D4LivingWater_Tick", long_return=True, m8=True)
            self.assertEqual(f.get(0x4B), 0x0C)
            self.assertEqual(f.get(0x7E0ABA), 0x01)
            f.call("D4DiveZone_CanSurface", long_return=True, m8=True)
            self.assertFalse(f.cpu.c, "$0044 covered dive deck should block surfacing")

            # 3. $0037 Spillway UNDERCURRENT routes through camera-safe CONVEYOR $03F3=3 while diving ($0AAB=1, $5D=0),
            #    leaves $22 untouched, stops when calm bit $80==1, and preserves DiveGate_Room37_Tick $4B=$0C.
            f.word(0xA0, 0x0037)
            f.word(0x22, 0x00F0)  # probe x = 0x00F8 in [0x0040, 0x0138)
            f.word(0x20, 0x0130)  # probe y = 0x013C in [0x0118, 0x01C8)
            f.put(0x5D, 0x00)     # dungeon dive runs LinkState_Default ($5D=0)
            f.put(0x4B, 0x0C)     # simulated DiveGate_Room37_Tick barrier hide
            f.put(0x7E03F3, 0x00)
            f.put(0x7EF411, 0x00)
            f.call("D4LivingWater_Tick", long_return=True, m8=True)
            self.assertEqual(f.get(0x7E03F3), 0x03)
            self.assertEqual(f.get(0x22) | (f.get(0x23) << 8), 0x00F0)
            self.assertEqual(f.get(0x4B), 0x0C, "$0037 tick must preserve DiveGate $4B=$0C ownership")

            f.put(0x7E03F3, 0x00)
            f.put(0x7EF411, 0x80)
            f.call("D4LivingWater_Tick", long_return=True, m8=True)
            self.assertEqual(f.get(0x7E03F3), 0x00)
            self.assertEqual(f.get(0x22) | (f.get(0x23) << 8), 0x00F0)
        finally:
            f.close()

    def test_save_follower_act1_persistence_and_post_rescue_clear(self) -> None:
        f = self._fresh()
        try:
            keep_addr = 0x09F55E
            clear_addr = 0x09F558
            targets = {keep_addr, clear_addr}

            # Unrescued Zora Baby ($09) indoors in Act 1 D4 rooms keeps $09 across save/death
            for room in (0x0025, 0x0026, 0x0027, 0x0036, 0x0038, 0x0046):
                f.put(0x7EF302, 0x00)
                f.put(0x7E001B, 1)
                f.word(0x7E00A0, room)
                f.word(0x7E048E, 0x0000)
                hit = self._run_to_targets(f, "D4Hub_SaveFollower", targets, a=0x09, db=0x09)
                self.assertEqual(hit, keep_addr, f"room ${room:04X} should retain follower $09")

            # After Princess rescued ($7EF302 & $01), even in $0046 & with ROM D4HubContacts=$02,$01, purge $09
            f.put(0x7EF302, 0x01)
            f.put(0x7E001B, 1)
            f.word(0x7E00A0, 0x0046)
            hit = self._run_to_targets(f, "D4Hub_SaveFollower", targets, a=0x09, db=0x09)
            self.assertEqual(hit, clear_addr, "post-rescue save must purge stale Zora Baby")

            # Non-Baby followers remain preserved regardless of Princess flag
            f.put(0x7EF302, 0x01)
            hit = self._run_to_targets(f, "D4Hub_SaveFollower", targets, a=0x01, db=0x09)
            self.assertEqual(hit, keep_addr)
        finally:
            f.close()

    def test_baby_outdoor_exit_only_clears_in_module09(self) -> None:
        f = self._fresh()
        try:
            f.put(0x7EF3CC, 0x09)
            f.put(0x7E012F, 0x00)
            f.put(0x7E0010, 0x07)  # dungeon module -> ignore
            f.call("D4LivingWater_BabyOutdoorExit", long_return=True, m8=True)
            self.assertEqual(f.get(0x7EF3CC), 0x09)
            self.assertEqual(f.get(0x7E012F), 0x00)

            f.put(0x7E0010, 0x09)  # active overworld -> clear & queue audio cue
            f.call("D4LivingWater_BabyOutdoorExit", long_return=True, m8=True)
            self.assertEqual(f.get(0x7EF3CC), 0x00)
            self.assertEqual(f.get(0x7E012F), 0x25)
        finally:
            f.close()

    def test_diving_baby_bubble_oam_emission(self) -> None:
        f = self._fresh()
        try:
            # Verify FollowerDraw_GateCheck routes $09 diving to D4LivingWater_DrawDivingBaby and emits 2 bubble OAM tiles
            f.word(0x7E0FE2, 0x01D0)  # Region B OAM offset pointer initialized to $09D0
            f.put(0x02F9, 0)
            f.put(0x0AAB, 1)
            f.put(0x7EF3CC, 0x09)
            f.put(0x02CF, 0x02)
            f.put(0x1A, 0x08)         # frame => bob=+2, cycle step=1 => CHR $D9
            f.put(0x1A00 + 2, 0x80)
            f.put(0x1A14 + 2, 0x00)
            f.put(0x1A28 + 2, 0x70)
            f.put(0x1A3C + 2, 0x00)
            f.word(0xE8, 0x0020)      # cam Y => sy = 0x80 - 0x20 + 8 + 2 = 0x6A
            f.word(0xE2, 0x0010)      # cam X => sx = 0x70 - 0x10 = 0x60

            hit = self._run_to_targets(f, "FollowerDraw_GateCheck", {0x09A90C, 0x09A90D}, db=0x09)
            self.assertEqual(hit, 0x09A90C)
            self.assertEqual(f.get(0x7E09D0), 0x60)
            self.assertEqual(f.get(0x7E09D1), 0x6A)
            self.assertEqual(f.get(0x7E09D2), 0xD9)
            self.assertEqual(f.get(0x7E09D3), 0x24)
            self.assertEqual(f.get(0x7E09D4), 0x68)
            self.assertEqual(f.get(0x7E09D5), 0x6A)
            self.assertEqual(f.get(0x7E09D6), 0xD9)
            self.assertEqual(f.get(0x7E09D7), 0x64)
            self.assertEqual(f.get(0x7E0A94), 0x00)
            self.assertEqual(f.get(0x7E0A95), 0x00)

            # Non-Baby follower stays hidden while diving ($09D0 untouched)
            f.put(0x7E09E0, 0xAA)
            f.word(0x7E0FE2, 0x01E0)
            f.put(0x7EF3CC, 0x01)
            hit = self._run_to_targets(f, "FollowerDraw_GateCheck", {0x09A90C, 0x09A90D}, db=0x09)
            self.assertEqual(hit, 0x09A90C)
            self.assertEqual(f.get(0x7E09E0), 0xAA)
        finally:
            f.close()

    def test_zora_quest_progression_dialogue_stages(self) -> None:
        f = self._fresh()
        try:
            # 1. Stage ladder check (!Crystal_D3_KalyxoCastle=$40, !Crystal_D4_ZoraTemple=$20; D5=$04 must NOT count as D3)
            for crystals, mask_done, expected_stage in (
                (0x00, 0x00, 0),
                (0x04, 0x00, 0),  # D5 Glacia Estate alone is NOT D3!
                (0x40, 0x00, 1),  # D3 Kalyxo Castle -> Post-D3 / Pre-D4
                (0x60, 0x00, 2),  # D3 + D4 -> Post-D4 without Zora Mask
                (0x60, 0x01, 3),  # D3 + D4 + Zora Mask
            ):
                f.put(0x7EF37A, crystals)
                f.put(0x7EF302, mask_done)
                f.call("D4Quest_GetZoraStage", long_return=True, m8=True)
                self.assertEqual(f.cpu.a & 0xFF, expected_stage)

            # 2. OW $1E River Zora Scout & SW $90 select placeholder $01A4 -> $01A5 -> $01A6 by progression stage
            msg_addr = f.addr("Sprite_ShowSolicitedMessageIfPlayerFacing")
            assert msg_addr is not None
            for area, crystals, expected_id in (
                (0x1E, 0x00, 0x01A4),
                (0x1E, 0x04, 0x01A4),  # D5 alone must stay pre-D3 ($01A4)
                (0x1E, 0x40, 0x01A5),  # D3 Kalyxo Castle advances to $01A5
                (0x1E, 0x60, 0x01A6),  # D4 Zora Temple advances to $01A6
                (0x90, 0x40, 0x01A5),
            ):
                f.put(0x7E001B, 0x00)
                f.put(0x7E008A, area)
                f.put(0x7EF37A, crystals)
                hit = self._run_to_targets(f, "D4Quest_HandleSeaZoraDialogue", {msg_addr}, x=4, db=0x2C, sp_delta=-3)
                self.assertEqual(hit, msg_addr)
                got_id = ((f.cpu.y & 0xFF) << 8) | (f.cpu.a & 0xFF)
                self.assertEqual(got_id, expected_id)
        finally:
            f.close()

    def test_oosr_stair_override_room44_to_126(self) -> None:
        tbl = self.labels["Oracle_OOSR_StairOverrides"]
        pc = ((tbl >> 16) & 0x7F) * 0x8000 + (tbl & 0x7FFF)
        rows = []
        off = 0
        while off < 70:
            src = int.from_bytes(self.rom[pc + off : pc + off + 2], "little")
            if src == 0xFFFF:
                break
            slot = self.rom[pc + off + 2]
            dst = int.from_bytes(self.rom[pc + off + 3 : pc + off + 5], "little")
            rows.append((src, slot, dst))
            off += 5
        if (0x0044, 0x01, 0x0126) in rows:
            self.assertIn((0x0126, 0x01, 0x0044), rows)
        end_addr = self.labels["Oracle_OOSR_Stairs_Bank6C_End"]
        self.assertLessEqual(end_addr, 0x6CA000)

        # Verify ExpandedRooms_LoadSpiralStair resolves 0x0126 slot 1 -> 0x0044 when override is active,
        # or preserves legacy $0144 when unlanded room 0x126 override is excluded.
        expected_target = 0x0044 if (0x0044, 0x01, 0x0126) in rows else 0x0144
        f = self._fresh()
        try:
            f.word(0x7E00A0, 0x0126)
            f.put(0x7EC001, 0x44)
            f.call("ExpandedRooms_LoadSpiralStair", x=0, long_return=True, m8=True)
            self.assertEqual(f.get(0xA0) | (f.get(0xA1) << 8), expected_target)
        finally:
            f.close()

    def test_dive_gate_room45_bridge_map_a_and_map_b(self) -> None:
        f = self._fresh()
        try:
            f.put(0x1B, 1)
            f.word(0xA0, 0x0045)
            f.word(0x22, 0x00F0)  # probe x=0x00F8 (tile 31)
            f.word(0x20, 0x0090)  # probe y=0x009C (tile 19)

            # Surface ($0AAB=0): seals both Map B (y=12..27) and Map A underpass (y=17..23) as $02
            f.put(0x0AAB, 0)
            f.put(0x4B, 0x0C)
            f.call("DiveGate_Room45_Tick", long_return=True, m8=True)
            self.assertEqual(f.get(0x7F3000 + 19 * 64 + 31), 0x02)
            self.assertEqual(f.get(0x7F2000 + 19 * 64 + 31), 0x02)
            self.assertEqual(f.get(0x4B), 0x00)

            # Zora Diving ($0AAB=1): keeps Map B=$02, opens Map A=$00 underpass, hides diver ($4B=$0C)
            f.put(0x0AAB, 1)
            f.put(0x4B, 0x00)
            f.call("DiveGate_Room45_Tick", long_return=True, m8=True)
            self.assertEqual(f.get(0x7F3000 + 19 * 64 + 31), 0x02)
            self.assertEqual(f.get(0x7F2000 + 19 * 64 + 31), 0x00)
            self.assertEqual(f.get(0x4B), 0x0C)
        finally:
            f.close()

    def test_room45_sluice_guard_matches_restore_plan(self) -> None:
        """The $045 south swim stair runs only with the matched sluice-study room.

        D4Sluice_Tick assumes the 0xFB3 stair at x36..39/y46..49 with a dry
        0xC4 foot at (36,50), so the guard cell Map A (37,50) reads $00. The
        author placement (36,51) leaves (37,50) shallow water ($09) and the
        stair foot on the outer wall: the tick must stay inert there.
        """
        plan = json.loads((ROOT / "Data/dungeons/d4_restore_1214/room_045_sluice_matched.plan.json").read_text())
        appended = [(e["object"]["id"], e["object"]["x"], e["object"]["y"], e["object"]["size"])
                    for e in plan["edits"] if e["op"] == "append"]
        self.assertEqual(plan["room"], 0x45)
        self.assertIn((0xFB3, 36, 46, 12), appended)  # stair rows 46..49, the code's x36..39/y46..49
        self.assertIn((0x0C4, 36, 50, 0), appended)    # dry foot: guard cell (37,50) = $00
        self.assertIn((0x0C9, 36, 45, 8), appended)    # deep basin the class table covers
        basin = appended.index((0x0C9, 36, 45, 8))
        for x in (35, 39, 43, 47):  # blocks stay drawn over the basin
            self.assertGreater(appended.index((0x05E, x, 45, 0)), basin)

        guard = 0x7F2000 + 50 * 64 + 37
        cheek = 0x7F2000 + 47 * 64 + 39
        alcove = 0x7F2000 + 42 * 64 + 39
        for foot, expect_cheek, expect_alcove in ((0x00, 0x08, 0x00), (0x09, 0x02, 0x09)):
            f = self._fresh()
            try:
                f.put(0x1B, 1)
                f.word(0xA0, 0x0045)
                f.word(0x22, 0x0080)  # Link far from the bridge and the stair
                f.word(0x20, 0x0080)
                f.put(0x5D, 0x04)     # swimming, no recoil: AdjustWaterHop idle
                f.put(0x0AAB, 0)
                f.put(0x0345, 1)
                f.put(guard, foot)
                f.put(cheek, 0x02)    # stair cheek as the room loads it (dry)
                f.put(alcove, 0x09)    # swimmers get $00 here, divers $02
                f.call("DiveGate_Room45_Tick", long_return=True, m8=True)
                self.assertEqual(f.get(cheek), expect_cheek, f"foot ${foot:02X}")
                self.assertEqual(f.get(alcove), expect_alcove, f"foot ${foot:02X}")
                self.assertEqual(f.get(guard), foot)
            finally:
                f.close()

    def test_rotunda_room12b_option_b1_shutter_sync(self) -> None:
        f = self._fresh()
        try:
            f.put(0x1B, 1)
            f.put(0x10, 7)
            f.put(0x11, 0)
            f.word(0x02E4, 0)
            f.word(0x0FFC, 0)
            f.word(0xA0, 0x012B)
            f.put(0x0AAB, 1)
            f.word(0x22, 0x00F0)  # probe x=$00F8 in valve bbox
            f.word(0x20, 0x00C0)  # probe y=$00CC in valve bbox

            # 1. Drained bit clear & shutter closed ($068C=0): stays closed ($11=0), sets underwater FX
            f.put(0x7EF411, 0x00)
            f.word(0x068C, 0x0000)
            f.word(0x0468, 0x0001)
            f.put(0xF6, 0x00)
            f.call("D4Rotunda_Tick", long_return=True, m8=True)
            self.assertEqual(f.get(0x11), 0x00)
            self.assertEqual(f.get(0x9A), 0x72)
            self.assertEqual(f.get(0x5E), 0x08)

            # 2. Press [A] at valve -> sets drain bit $20, cues SFX, triggers OperateShutterDoors open ($11=$05, $0468=0)
            f.put(0xF6, 0x80)
            f.call("D4Rotunda_Tick", long_return=True, m8=True)
            self.assertEqual(f.get(0x7EF411) & 0x20, 0x20)
            self.assertEqual(f.get(0x012F), 0x25)
            self.assertEqual(f.get(0x012E), 0x38)
            self.assertEqual(f.get(0x0468) | (f.get(0x0469) << 8), 0x0000)
            self.assertEqual(f.get(0x068E) | (f.get(0x068F) << 8), 0x0000)
            self.assertEqual(f.get(0x0690) | (f.get(0x0691) << 8), 0x0000)
            self.assertEqual(f.get(0x11), 0x05)

            # 3. Re-enter $012B with drain bit $20 set while shutter starts closed ($068C=0) -> auto-opens ($11=$05)
            f.put(0x11, 0x00)
            f.put(0xF6, 0x00)
            f.word(0x22, 0x0080)  # outside valve bbox
            f.word(0x20, 0x0080)
            f.word(0x068C, 0x0000)
            f.word(0x0468, 0x0001)
            f.call("D4Rotunda_Tick", long_return=True, m8=True)
            self.assertEqual(f.get(0x0468) | (f.get(0x0469) << 8), 0x0000)
            self.assertEqual(f.get(0x11), 0x05)

            # 4. Once shutter is already open ($068C=$8000), D4Rotunda_Tick stays idle ($11=0)
            f.put(0x11, 0x00)
            f.word(0x068C, 0x8000)
            f.call("D4Rotunda_Tick", long_return=True, m8=True)
            self.assertEqual(f.get(0x11), 0x00)

            # 5. Press [A] again at valve -> clears drain bit $20 & triggers close ($0468=1, $11=$05)
            f.word(0x22, 0x00F0)
            f.word(0x20, 0x00C0)
            f.put(0xF6, 0x80)
            f.call("D4Rotunda_Tick", long_return=True, m8=True)
            self.assertEqual(f.get(0x7EF411) & 0x20, 0x00)
            self.assertEqual(f.get(0x0468) | (f.get(0x0469) << 8), 0x0001)
            self.assertEqual(f.get(0x11), 0x05)
        finally:
            f.close()

    def test_rotunda_chute_lands_clear_of_valve_statues(self) -> None:
        # $012A chute -> $012B: land on the clear band (y=$78) north of the
        # statues at tile8 rows 19..24; x keeps clear of the feed conduit.
        cases = [
            (0x00E4, 0x00A8, 0x00E4),  # west edge, deep in the window
            (0x00F0, 0x0090, 0x00E2),  # conduit column -> x=$E2
            (0x0118, 0x00AF, 0x0118),  # east edge, bottom row
        ]
        for x, y, want_x in cases:
            f = self._fresh()
            try:
                if f.get(0x228000 + 0x012B * 2 + 1) < 0x80:
                    self.skipTest("$012B not staged in Bank $22 on this build")
                f.put(0x1B, 1)
                f.put(0x10, 7)
                f.put(0x11, 0)
                f.word(0x02E4, 0)
                f.word(0x0FFC, 0)
                f.word(0xA0, 0x012A)
                f.put(0x0AAB, 1)
                f.word(0x22, 0x1400 | x)
                f.word(0x20, 0x0400 | y)
                f.word(0xE8, 0x041F)  # $012A basin camera, past $012B's $x10 bound
                f.call("D4Rotunda_Tick", long_return=True, m8=True)
                self.assertEqual(f.get(0xA0) | (f.get(0xA1) << 8), 0x012B)
                self.assertEqual(f.get(0x11), 0x15)
                lx = f.get(0x22) | (f.get(0x23) << 8)
                ly = f.get(0x20) | (f.get(0x21) << 8)
                self.assertEqual(lx, 0x1400 | want_x, (hex(x), hex(y)))
                self.assertEqual(ly, 0x0400 | 0x0078, (hex(x), hex(y)))
                for a in (0xE8, 0xE6):
                    self.assertEqual(f.get(a) | (f.get(a + 1) << 8), 0x0410)
                self.assertEqual(f.get(0x0618) | (f.get(0x0619) << 8), 0x0087)
                self.assertEqual(f.get(0x061A) | (f.get(0x061B) << 8), 0x0089)
            finally:
                f.close()

    def test_zora_dive_preserves_room12b_shutter_doorway(self) -> None:
        f = self._fresh()
        try:
            keep_addr = f.addr("LinkState_UsingZoraMask_return_default")
            eject_addr = f.addr("LinkState_UsingZoraMask_remove_dive")
            assert keep_addr is not None and eject_addr is not None
            targets = {keep_addr, eject_addr}

            f.put(0x1B, 1)
            f.put(0x0AAB, 1)

            # In $012B, shutter/doorway tile types ($80..$FF) keep Zora dive intact
            f.word(0xA0, 0x012B)
            for tile_type in (0x82, 0x85, 0x90, 0xF0, 0xF8):
                f.put(0x0114, tile_type)
                hit = self._run_to_targets(
                    f, "LinkState_UsingZoraMask_dungeon_resurface", targets, db=0x07
                )
                self.assertEqual(hit, keep_addr, f"$012B $0114=${tile_type:02X} should stay diving")

            # Non-door solid tile ($01) in $012B still ejects to surface
            f.put(0x0114, 0x01)
            hit = self._run_to_targets(
                f, "LinkState_UsingZoraMask_dungeon_resurface", targets, db=0x07
            )
            self.assertEqual(hit, eject_addr)

            # Other rooms (e.g. $012A) do NOT exempt $0114=$F0
            f.word(0xA0, 0x012A)
            f.put(0x0114, 0xF0)
            hit = self._run_to_targets(
                f, "LinkState_UsingZoraMask_dungeon_resurface", targets, db=0x07
            )
            self.assertEqual(hit, eject_addr)
        finally:
            f.close()


if __name__ == "__main__":
    unittest.main()

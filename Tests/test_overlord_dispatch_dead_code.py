#!/usr/bin/env python3
"""Verify vanilla bank $09 overlord dispatch & cooldown preservation (QUEUE592).

Path (b) proof for row 592:
1. Static include-graph check: ``Sprites/overlord.asm`` is never included from
   ``Oracle_main.asm``, no included ASM hooks ``$068398`` or ``$09B773..$09B7DC``,
   and ``Roms/hooks.json`` contains no ``$09B7AE`` / ``$09F253`` overlord hooks.
2. Compiled 65816 CPU checks via LakeSnes over the built ROM:
   - ``Sprite_Main`` (``$068398``) still dispatches ``JSL Overlord_Main`` (``$09B773``)
     and ``$09B7AE`` still points to vanilla ``Overlord04_Unused`` (``$BD9D``).
   - ``Overlord08_BlobSpawner`` (``$08``), ``Overlord0C_FallingTiles_WestToEast``
     (``$0C``, actively used in Oracle boss rooms such as Sanctum ``$0000``), and
     ``Overlord04_Unused`` (``$04``) all preserve their respawn cooldown timers in
     ``$0B30,X`` across two respawns without back-to-back spawning.
   - Control: a room with no overlords (``$0B00..$0B07 == 0``) leaves overlord,
     sprite, and garnish RAM byte-identical across ticks.
"""
from __future__ import annotations

import json
from pathlib import Path
import re
import sys
import unittest

TESTS_DIR = Path(__file__).resolve().parent
ROOT = TESTS_DIR.parent
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))

from _lakesnes_cache import load_lakesnes_lib  # noqa: E402
from _test_rom import selected_rom  # noqa: E402
from test_d3_prison_cpu import CpuMachine, SP, snes_to_pc  # noqa: E402


OVERLORD_MAIN_ADDR = 0x09B773
SPRITE_MAIN_OVERLORD_CALL = 0x068398
OVERLORD04_VECTOR_ADDR = 0x09B7AE
OVERLORD08_VECTOR_ADDR = 0x09B7B6
OVERLORD0C_VECTOR_ADDR = 0x09B7BE

VANILLA_OVERLORD04_HANDLER = 0xBD9D  # Overlord04_Unused ($09BD9D)
VANILLA_OVERLORD08_HANDLER = 0xBCC3  # Overlord08_BlobSpawner ($09BCC3)
VANILLA_OVERLORD0C_HANDLER = 0xBBB2  # Overlord0C_FallingTiles_WestToEast ($09BBB2)
DEAD_OVERLORD04_HOOK = 0xF253        # Overlord_KalyxoCastleGuards (Sprites/overlord.asm)

_INCSRC_RE = re.compile(r'\bincsrc\s+"([^"]+)"', re.IGNORECASE)
_ORG_RE = re.compile(r"\borg\s+\$([0-9A-Fa-f]{6})\b", re.IGNORECASE)


def _strip_asm_comment(line: str) -> str:
    return line.split(";", 1)[0]


def _collect_included_asm_files(entry: Path) -> set[Path]:
    visited: set[Path] = set()
    stack = [entry.resolve()]
    while stack:
        cur = stack.pop()
        if cur in visited or not cur.is_file():
            continue
        visited.add(cur)
        for raw_line in cur.read_text(encoding="utf-8", errors="ignore").splitlines():
            code = _strip_asm_comment(raw_line)
            for match in _INCSRC_RE.finditer(code):
                rel = match.group(1)
                for cand in (cur.parent / rel, ROOT / rel):
                    if cand.is_file():
                        stack.append(cand.resolve())
                        break
    return visited


class OverlordDeadCodeStaticTests(unittest.TestCase):
    """Static proof that Sprites/overlord.asm is unincluded dead code on master."""

    def test_overlord_asm_not_included_from_oracle_main(self) -> None:
        oracle_main = (ROOT / "Oracle_main.asm").resolve()
        all_sprites = (ROOT / "Sprites" / "all_sprites.asm").resolve()
        dead_overlord = (ROOT / "Sprites" / "overlord.asm").resolve()

        included = _collect_included_asm_files(oracle_main)
        self.assertIn(oracle_main, included)
        self.assertIn(all_sprites, included)
        self.assertNotIn(
            dead_overlord,
            included,
            "Sprites/overlord.asm became transitively included; update row 592 audit",
        )

    def test_included_asm_does_not_hook_overlord_dispatch(self) -> None:
        included = _collect_included_asm_files(ROOT / "Oracle_main.asm")
        hits: list[str] = []
        for path in sorted(included):
            rel = path.relative_to(ROOT)
            for lineno, raw_line in enumerate(
                path.read_text(encoding="utf-8", errors="ignore").splitlines(), 1
            ):
                code = _strip_asm_comment(raw_line)
                for match in _ORG_RE.finditer(code):
                    addr = int(match.group(1), 16)
                    if addr == SPRITE_MAIN_OVERLORD_CALL or (
                        OVERLORD_MAIN_ADDR <= addr <= 0x09B7DC
                    ):
                        hits.append(f"{rel}:{lineno}: org ${addr:06X}")
        self.assertEqual(
            hits,
            [],
            f"Unexpected ASM hooks in vanilla overlord dispatch: {hits}",
        )

    def test_hooks_json_has_no_dead_overlord_hooks(self) -> None:
        hooks_path = ROOT / "Roms" / "hooks.json"
        if not hooks_path.is_file():
            self.skipTest("Roms/hooks.json not present")
        data = json.loads(hooks_path.read_text(encoding="utf-8"))
        entries = data.get("hooks", []) if isinstance(data, dict) else data
        forbidden_addrs = {OVERLORD04_VECTOR_ADDR, 0x09F253}
        bad: list[str] = []
        for entry in entries:
            raw_addr = str(entry.get("address", "")).strip().lstrip("$")
            addr = int(raw_addr, 16) if raw_addr else -1
            source = str(entry.get("source", ""))
            if addr in forbidden_addrs or source.startswith("Sprites/overlord.asm"):
                bad.append(f"{entry.get('name')} @ {entry.get('address')} ({source})")
        self.assertEqual(bad, [], f"Dead overlord hooks present in hooks.json: {bad}")


class OverlordCompiledDispatchTests(unittest.TestCase):
    """Compiled 65816 CPU checks over the built ROM's bank $09 overlord engine."""

    @classmethod
    def setUpClass(cls) -> None:
        rom_path = selected_rom(ROOT / "Roms" / "oos168x.sfc", ROOT / "Roms" / "oos168.sfc")
        if rom_path is None:
            raise unittest.SkipTest("No compiled Oracle ROM available (set OOS_TEST_ROM)")
        cls.rom = rom_path.read_bytes()
        cls.lib = load_lakesnes_lib()

    def _read_u16(self, snes_addr: int) -> int:
        pc = snes_to_pc(snes_addr)
        return self.rom[pc] | (self.rom[pc + 1] << 8)

    def _make_indoor_cpu(self) -> CpuMachine:
        cpu = CpuMachine(self.lib, self.rom, {})
        cpu.put(0x1B, 0x01)    # Indoors (Underworld)
        cpu.put(0x11, 0x00)    # Active gameplay submodule
        cpu.put(0x0FC1, 0x00)  # Not frozen/transitioning
        return cpu

    @staticmethod
    def _tick_overlord_main(cpu: CpuMachine, frame: int) -> None:
        cpu.put(0x1A, frame & 0xFF)
        cpu.run(OVERLORD_MAIN_ADDR, p=0x30, db=0x7E)
        if cpu.bad_writes:
            raise AssertionError(f"Unexpected bad writes on frame {frame}: {cpu.bad_writes}")
        if cpu.cpu.sp != SP:
            raise AssertionError(f"Stack imbalance on frame {frame}: SP=${cpu.cpu.sp:04X}")

    @staticmethod
    def _count_active_sprites(cpu: CpuMachine, sprite_id: int) -> int:
        return sum(
            1
            for slot in range(0x10)
            if cpu.get(0x0DD0 + slot) != 0 and cpu.get(0x0E20 + slot) == sprite_id
        )

    @staticmethod
    def _count_falling_tile_garnishes(cpu: CpuMachine) -> int:
        return sum(1 for slot in range(0x1E) if cpu.get(0x7FF800 + slot) == 0x03)

    def test_rom_dispatches_vanilla_bank09_overlords(self) -> None:
        call_pc = snes_to_pc(SPRITE_MAIN_OVERLORD_CALL)
        self.assertEqual(
            self.rom[call_pc : call_pc + 4],
            bytes([0x22, 0x73, 0xB7, 0x09]),  # JSL $09B773 (Overlord_Main)
        )
        overlord04_vec = self._read_u16(OVERLORD04_VECTOR_ADDR)
        self.assertEqual(overlord04_vec, VANILLA_OVERLORD04_HANDLER)
        self.assertNotEqual(overlord04_vec, DEAD_OVERLORD04_HOOK)
        self.assertEqual(self._read_u16(OVERLORD08_VECTOR_ADDR), VANILLA_OVERLORD08_HANDLER)
        self.assertEqual(self._read_u16(OVERLORD0C_VECTOR_ADDR), VANILLA_OVERLORD0C_HANDLER)

    def test_overlord08_blob_spawner_preserves_cooldown_across_two_respawns(self) -> None:
        cpu = self._make_indoor_cpu()
        try:
            slot = 7  # Underworld_LoadSingleOverlord allocates downward from slot 7
            cpu.put(0x0B00 + slot, 0x08)  # Overlord08_BlobSpawner
            cpu.put(0x0B30 + slot, 0x00)  # Ready to spawn on tick 0

            # First respawn
            self._tick_overlord_main(cpu, frame=0)
            self.assertEqual(self._count_active_sprites(cpu, 0x8F), 1)
            self.assertEqual(cpu.get(0x0B30 + slot), 0xA0)  # 160-frame cooldown loaded

            # Immediate next tick must decrement cooldown and NOT respawn
            self._tick_overlord_main(cpu, frame=1)
            self.assertEqual(self._count_active_sprites(cpu, 0x8F), 1)
            self.assertEqual(cpu.get(0x0B30 + slot), 0x9F)

            # Remaining 159 cooldown frames: zero extra spawns, timer reaches 0
            for frame in range(2, 161):
                self._tick_overlord_main(cpu, frame=frame)
                self.assertEqual(self._count_active_sprites(cpu, 0x8F), 1)
            self.assertEqual(cpu.get(0x0B30 + slot), 0x00)

            # Second respawn reloads cooldown and next frame holds it
            self._tick_overlord_main(cpu, frame=161)
            self.assertEqual(self._count_active_sprites(cpu, 0x8F), 2)
            self.assertEqual(cpu.get(0x0B30 + slot), 0xA0)

            self._tick_overlord_main(cpu, frame=162)
            self.assertEqual(self._count_active_sprites(cpu, 0x8F), 2)
            self.assertEqual(cpu.get(0x0B30 + slot), 0x9F)
        finally:
            cpu.close()

    def test_overlord0c_falling_tiles_preserves_cooldown_across_two_drops(self) -> None:
        """Oracle boss rooms (Sanctum $0000 Ganondorf, Twinrova, Dark Link) spawn $0C."""
        cpu = self._make_indoor_cpu()
        try:
            slot = 7
            cpu.put(0x0B00 + slot, 0x0C)  # Overlord0C_FallingTiles_WestToEast
            cpu.put(0x0B08 + slot, 0x40)
            cpu.put(0x0B18 + slot, 0x40)
            cpu.put(0x0B28 + slot, 0x00)
            cpu.put(0x0B30 + slot, 0x00)
            cpu.put(0x0B38 + slot, 0x01)  # Activated

            # First falling tile drop reloads 16-frame cooldown ($10)
            self._tick_overlord_main(cpu, frame=0)
            self.assertEqual(self._count_falling_tile_garnishes(cpu), 1)
            self.assertEqual(cpu.get(0x0B28 + slot), 1)
            self.assertEqual(cpu.get(0x0B30 + slot), 0x10)

            # 16 cooldown frames: count down $10 -> $00 without extra drops
            for frame in range(1, 17):
                self._tick_overlord_main(cpu, frame=frame)
                self.assertEqual(self._count_falling_tile_garnishes(cpu), 1)
            self.assertEqual(cpu.get(0x0B30 + slot), 0x00)

            # Second drop reloads $10, next frame decrements to $0F with no 3rd drop
            self._tick_overlord_main(cpu, frame=17)
            self.assertEqual(self._count_falling_tile_garnishes(cpu), 2)
            self.assertEqual(cpu.get(0x0B28 + slot), 2)
            self.assertEqual(cpu.get(0x0B30 + slot), 0x10)

            self._tick_overlord_main(cpu, frame=18)
            self.assertEqual(self._count_falling_tile_garnishes(cpu), 2)
            self.assertEqual(cpu.get(0x0B30 + slot), 0x0F)
        finally:
            cpu.close()

    def test_overlord04_runs_vanilla_stalfos_with_cooldown_not_dead_guard_code(self) -> None:
        cpu = self._make_indoor_cpu()
        try:
            slot = 7
            cpu.put(0x0B00 + slot, 0x04)  # Overlord04_Unused (vanilla slot targeted by dead file)
            cpu.put(0x0B28 + slot, 0x00)
            cpu.put(0x0B30 + slot, 0x00)
            cpu.put(0x7EF359, 0x02)       # Master Sword (would trigger dead SummonGuards if wired)

            # First respawn: vanilla spawns $85 Stalfos (never $41 Blue Soldier), loads $30
            self._tick_overlord_main(cpu, frame=0)
            self.assertEqual(self._count_active_sprites(cpu, 0x85), 1)
            self.assertEqual(self._count_active_sprites(cpu, 0x41), 0)
            self.assertEqual(cpu.get(0x0B30 + slot), 0x30)

            # Half-rate decrement across 96 frames (48 even frames): zero extra spawns
            for frame in range(1, 97):
                self._tick_overlord_main(cpu, frame=frame)
                self.assertEqual(self._count_active_sprites(cpu, 0x85), 1)
            self.assertEqual(cpu.get(0x0B30 + slot), 0x00)

            # Second respawn reloads $30; next even frame decrements to $2F
            self._tick_overlord_main(cpu, frame=97)
            self.assertEqual(self._count_active_sprites(cpu, 0x85), 2)
            self.assertEqual(cpu.get(0x0B30 + slot), 0x30)

            self._tick_overlord_main(cpu, frame=98)
            self.assertEqual(self._count_active_sprites(cpu, 0x85), 2)
            self.assertEqual(cpu.get(0x0B30 + slot), 0x2F)
        finally:
            cpu.close()

    def test_control_room_with_no_overlords_is_byte_identical(self) -> None:
        cpu = self._make_indoor_cpu()
        try:
            regions = (
                (0x7E0B08, 0x38),  # Overlord aux/coord/timer tables ($0B08..$0B3F)
                (0x7E0D00, 0x2A0), # Sprite tables ($0D00..$0F9F)
                (0x7FF800, 0x120), # Garnish tables ($7FF800..$7FF91F)
            )
            cpu.seed_pattern(regions)
            before = cpu.snapshot(regions)

            for frame in range(4):
                self._tick_overlord_main(cpu, frame=frame)

            self.assertEqual(bytes(cpu.ram[0x0B00:0x0B08]), b"\x00" * 8)
            self.assertEqual(cpu.snapshot(regions), before)
        finally:
            cpu.close()


if __name__ == "__main__":
    unittest.main()

"""Compiled 65816 tests for Credits End -> Clear-File Save -> File Select Badge -> Peacetime Reopen.

Covers:
1. Hook byte and Bank $6A slice placement contracts ($0EBCD9, $0EC41A, $0CCEC0; $6A9160..$6A97FF).
2. OracleCredits_SaveGameCleared: sets !MakuTree_GameCleared ($7EF3D4 |= $04), forces
   SavedWorld = $00 (Light World), clears FinaleContinueCheckpoint ($7EC139) / vortex / GBC form,
   resets Old Man SpawnPoint ($05 -> $00), sets morning hour 08:00, and tail-calls SaveGameFile.
3. OracleCredits_WaitExit: 16-frame settle debounce, ignores non-Start/A input, and on
   Start ($F4 & $10) or A ($F6 & $80) disables credits IRQ/HDMA, restores BG1SC/BG2SC,
   reloads Overworld SPC song bank ($008913), and transitions cleanly to Module01_FileSelect.
4. OracleFS_HandleInputWithBadges & OracleFS_LoadBadgeGfx: renders 16x16 Golden Triforce
   clear badge (OAM slots 25-27, X=$E0, Y=$48/$68/$88, chr=$EC, props=$3C) exclusively for
   valid ($55AA) save slots with !MakuTree_GameCleared set, and loads gold OBJ Pal 6 colors 12-15.
5. Overworld/time_system.asm peacetime reopen: CheckIfNight keeps peaceful daytime phase ($02)
   at night once cleared, LoadPeacetimeSprites honors !MakuTree_GameCleared on $2E/$2F/$1E,
   and FixSaveAndQuit clears FinaleContinueCheckpoint ($7EC139).
"""
from __future__ import annotations

import os
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Tests"))

from _lakesnes_cache import load_lakesnes_lib  # noqa: E402
from test_finale_ganon_credits import (  # noqa: E402
    Compiled65816Harness,
    ROM_PATH as _DEFAULT_ROM_PATH,
    SYM_PATH as _DEFAULT_SYM_PATH,
    load_symbols,
    snes_to_pc,
)

ROM_PATH = Path(os.environ.get("OOS_TEST_ROM") or _DEFAULT_ROM_PATH)
SYM_PATH = Path(os.environ.get("OOS_TEST_SYM") or _DEFAULT_SYM_PATH)

MAKU_TREE_QUEST = 0x7EF3D4
MAKU_GAME_CLEARED = 0x04
SAVED_WORLD = 0x7EF3CA
SPAWN_POINT = 0x7EF3C8
GAME_STATE = 0x7EF3C5
CRYSTALS = 0x7EF37A
KYDROG_FARORE_REMOVED = 0x7EF300
FINALE_CHECKPOINT = 0x7EC139
CREDITS_EXIT_DELAY = 0x7ECFF7

SAVE_GAME_FILE = 0x00894A
ENABLE_FORCE_BLANK = 0x00893D
LOAD_OVERWORLD_SONGS = 0x008913
FADE_RESET_SRAM_MIRROR = 0x0CC2F0
FILESELECT_HANDLE_INPUT = 0x0CCEDC


class CreditsReopenHarness(Compiled65816Harness):
    """Extends Compiled65816Harness with SRAM ($70xxxx), PPU/APU traps, and Credits/FileSelect stubs."""

    def __init__(self, lib, rom: bytes, labels: dict[str, int], default_db: int = 0x0E):
        super().__init__(lib, rom, labels, default_db=default_db)
        self.sram = bytearray(0x2000)
        self.io_writes: list[tuple[int, int]] = []
        self.file_select_next_module: int | None = None

        self.stubs[SAVE_GAME_FILE] = "SaveGameFile"
        self.stubs[ENABLE_FORCE_BLANK] = "EnableForceBlank"
        self.stubs[LOAD_OVERWORLD_SONGS] = "LoadOverworldSongs"
        self.stubs[FADE_RESET_SRAM_MIRROR] = "FadeMusicAndResetSRAMMirror"
        self.stubs[FILESELECT_HANDLE_INPUT] = "FileSelect_HandleInput"

    def read(self, addr: int) -> int:
        if 0x700000 <= addr < 0x702000:
            return self.sram[addr - 0x700000]
        return super().read(addr)

    def write(self, addr: int, val: int) -> None:
        if 0x700000 <= addr < 0x702000:
            self.sram[addr - 0x700000] = val & 0xFF
            return
        bank = (addr >> 16) & 0xFF
        low = addr & 0xFFFF
        if bank < 0x40 and (0x2100 <= low <= 0x21FF or 0x4200 <= low <= 0x437F):
            self.io_writes.append((low, val & 0xFF))
            return
        super().write(addr, val)

    def put_sram(self, offset: int, val: int) -> None:
        self.sram[offset] = val & 0xFF

    def put_sram16(self, offset: int, val: int) -> None:
        self.sram[offset] = val & 0xFF
        self.sram[offset + 1] = (val >> 8) & 0xFF

    def handle_stub(self, name: str) -> None:
        self.calls.append((name, self.cpu.a & 0xFF))
        if name == "SaveGameFile":
            return
        if name == "EnableForceBlank":
            self.put(0x13, 0x80)
            return
        if name == "LoadOverworldSongs":
            return
        if name == "FadeMusicAndResetSRAMMirror":
            self.put(0x0128, 0xFF)
            self.put(0x1C, 0x15)
            self.put(0x1D, 0x00)
            self.put(0x1B, 0x00)
            self.put(0x10, 0x01)
            self.put(0x04AA, 0x01)
            self.put(0x11, 0x00)
            self.cpu.mf = True
            self.cpu.xf = True
            return
        if name == "FileSelect_HandleInput":
            if self.file_select_next_module is not None:
                self.put(0x10, self.file_select_next_module)
            self.cpu.mf = True
            self.cpu.xf = True
            return
        super().handle_stub(name)


class CreditsReopenPeacetimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        if not (ROM_PATH.is_file() and SYM_PATH.is_file()):
            raise unittest.SkipTest(f"Compiled ROM/symbols not present ({ROM_PATH})")
        cls.rom = ROM_PATH.read_bytes()
        cls.labels = load_symbols(SYM_PATH)
        cls.lib = load_lakesnes_lib()

    def sym(self, name: str) -> int:
        for candidate in (name, f"Oracle_{name}"):
            if candidate in self.labels:
                return self.labels[candidate]
        raise KeyError(f"Missing symbol {name}")

    def make_harness(self, db: int = 0x0E) -> CreditsReopenHarness:
        return CreditsReopenHarness(self.lib, self.rom, self.labels, default_db=db)

    def test_hooks_and_bank6a_partition_bounds(self) -> None:
        save_fn = self.sym("OracleCredits_SaveGameCleared")
        wait_fn = self.sym("OracleCredits_WaitExit")
        badge_gfx = self.sym("OracleFS_LoadBadgeGfx")
        badge_draw = self.sym("OracleFS_HandleInputWithBadges")

        for addr in (save_fn, wait_fn):
            self.assertGreaterEqual(addr, 0x6A9160)
            self.assertLess(addr, 0x6A9240)
        for addr in (badge_gfx, badge_draw):
            self.assertGreaterEqual(addr, 0x6A9240)
            self.assertLess(addr, 0x6A9320)

        def jsl(target: int) -> bytes:
            return bytes([0x22, target & 0xFF, (target >> 8) & 0xFF, (target >> 16) & 0xFF])

        # $0EBCD9: JSL OracleCredits_SaveGameCleared
        pc_save = snes_to_pc(0x0EBCD9)
        self.assertEqual(self.rom[pc_save:pc_save + 4], jsl(save_fn))

        # $0EC41A: JSR $C3FA : JSL OracleCredits_WaitExit : RTS
        pc_wait = snes_to_pc(0x0EC41A)
        self.assertEqual(
            self.rom[pc_wait:pc_wait + 8],
            bytes([0x20, 0xFA, 0xC3]) + jsl(wait_fn) + bytes([0x60]),
        )

        # $0CCEC0: JSL OracleFS_HandleInputWithBadges
        pc_fs = snes_to_pc(0x0CCEC0)
        self.assertEqual(self.rom[pc_fs:pc_fs + 4], jsl(badge_draw))

    def test_credits_save_sets_cleared_bit_forces_lw_and_clears_checkpoint(self) -> None:
        h = self.make_harness(db=0x0E)
        try:
            vortex_world = self.sym("SpecialOverworld_VortexWorld")
            time_hours = self.sym("TimeState_Hours") if "TimeState_Hours" in self.labels or "Oracle_TimeState_Hours" in self.labels else self.sym("TimeState.Hours")
            time_dirty = self.sym("TimeState_GfxDirty") if "TimeState_GfxDirty" in self.labels or "Oracle_TimeState_GfxDirty" in self.labels else self.sym("TimeState.GfxDirty")

            h.put(MAKU_TREE_QUEST, 0x0B)       # Met + HasSeed + SiegeActive
            h.put(SAVED_WORLD, 0x40)           # Vanilla $0EBCD3 wrote Dark World
            h.put(FINALE_CHECKPOINT, 0xA5)     # Armed Sanctum boss checkpoint
            h.put(vortex_world, 0x40)
            h.put(0x7E02B2, 0x06)              # GBC Link form
            h.put(0x7E00BC, 0x3B)              # GBC sheet
            h.put(CREDITS_EXIT_DELAY, 0x10)
            h.put(SPAWN_POINT, 0x05)           # Old Man DW-forcing spawn
            h.put(time_hours, 22)              # Night

            h.call("OracleCredits_SaveGameCleared", long_return=True, db=0x0E)

            self.assertEqual(h.get(MAKU_TREE_QUEST), 0x07, "Must set !MakuTree_GameCleared while keeping bits 0-1")
            self.assertEqual(h.get(SAVED_WORLD), 0x00, "Must force Light World reopen (SavedWorld=$00)")
            self.assertEqual(h.get(FINALE_CHECKPOINT), 0x00, "Must clear FinaleContinueCheckpoint ($7EC139)")
            self.assertEqual(h.get(vortex_world), 0x00, "Must clear SpecialOverworld_VortexWorld")
            self.assertEqual(h.get(0x7E02B2), 0x00, "Must clear GBC/mask form")
            self.assertEqual(h.get(0x7E00BC), 0x10, "Must restore 16-bit Link sprite sheet")
            self.assertEqual(h.get(CREDITS_EXIT_DELAY), 0x00, "Must reset The End settle counter")
            self.assertEqual(h.get(SPAWN_POINT), 0x00, "Old Man SpawnPoint=$05 must reset to Link's House ($00)")
            self.assertEqual(h.get(time_hours), 0x08, "Must reset reopen clock to peaceful morning 08:00")
            self.assertEqual(h.get(time_dirty), 0x01)
            self.assertIn("SaveGameFile", [c[0] for c in h.calls])

            # Non-$05 spawn point (Hall of Secrets = $01) must be preserved
            h.calls.clear()
            h.put(SPAWN_POINT, 0x01)
            h.call("OracleCredits_SaveGameCleared", long_return=True, db=0x0E)
            self.assertEqual(h.get(SPAWN_POINT), 0x01)
        finally:
            h.close()

    def test_credits_wait_exit_settles_and_returns_to_file_select_on_start_or_a(self) -> None:
        for button_name, f4_val, f6_val in (("Start", 0x10, 0x00), ("A", 0x00, 0x80)):
            h = self.make_harness(db=0x0E)
            try:
                h.put(0x10, 0x1A)              # Module1A_Credits
                h.put(0x11, 0x26)              # Credits_HangForever
                h.put(0x012A, 0x01)            # IRQTHREAD active
                h.put(0x9B, 0xC0)              # HDMAEN mirror active
                h.put(FINALE_CHECKPOINT, 0xA5)
                h.put(CREDITS_EXIT_DELAY, 0x00)
                h.put(0xC8, 0x02)
                h.put(0xB0, 0x03)

                # During 16-frame settle window, pressing Start/A must NOT exit yet.
                h.put(0xF4, f4_val)
                h.put(0xF6, f6_val)
                for frame in range(16):
                    h.call("OracleCredits_WaitExit", long_return=True, db=0x0E)
                    self.assertEqual(h.get(0x10), 0x1A, f"{button_name}: exited prematurely on settle frame {frame}")
                    self.assertEqual(h.get(CREDITS_EXIT_DELAY), frame + 1)

                # Once settled, unrelated buttons (B/Select/D-pad) must keep waiting.
                h.put(0xF4, 0xEF)              # everything except Start ($10)
                h.put(0xF6, 0x7F)              # everything except A ($80)
                h.call("OracleCredits_WaitExit", long_return=True, db=0x0E)
                self.assertEqual(h.get(0x10), 0x1A)
                self.assertEqual(h.calls, [])

                # Pressing Start or A transitions cleanly to Module01_FileSelect.
                h.put(0xF4, f4_val)
                h.put(0xF6, f6_val)
                h.call("OracleCredits_WaitExit", long_return=True, db=0x0E)

                self.assertEqual(h.get(0x10), 0x01, f"{button_name}: must enter Module01_FileSelect")
                self.assertEqual(h.get(0x11), 0x00)
                self.assertEqual(h.get(0xB0), 0x00)
                self.assertEqual(h.get(0xC8), 0x00, "Cursor must reset to File 1")
                self.assertEqual(h.get(0xC9), 0x00)
                self.assertEqual(h.get(0x012A), 0x00, "IRQTHREAD must be cleared")
                self.assertEqual(h.get(0x9B), 0x00, "HDMAEN mirror must be cleared")
                self.assertEqual(h.get(FINALE_CHECKPOINT), 0x00)
                self.assertEqual(h.get(CREDITS_EXIT_DELAY), 0x00)

                call_names = [c[0] for c in h.calls]
                self.assertEqual(
                    call_names,
                    ["EnableForceBlank", "LoadOverworldSongs", "FadeMusicAndResetSRAMMirror"],
                )
                self.assertIn((0x2107, 0x10), h.io_writes, "BG1SC must restore to $10")
                self.assertIn((0x2108, 0x00), h.io_writes, "BG2SC must restore to $00")
                self.assertIn((0x4200, 0x00), h.io_writes, "NMITIMEN must be disabled during APU transfer")
                self.assertIn((0x2140, 0xFF), h.io_writes, "APUIO0 must receive $FF transfer command")
                self.assertIn((0x4200, 0x81), h.io_writes, "NMITIMEN must be re-enabled after APU transfer")
            finally:
                h.close()

    def test_file_select_clear_badge_draws_only_for_valid_cleared_slots(self) -> None:
        h = self.make_harness(db=0x0C)
        try:
            # Slot 0 ($0000): valid + cleared
            h.put_sram16(0x0000 + 0x03E5, 0x55AA)
            h.put_sram(0x0000 + 0x03D4, 0x07)
            # Slot 1 ($0500): valid + NOT cleared
            h.put_sram16(0x0500 + 0x03E5, 0x55AA)
            h.put_sram(0x0500 + 0x03D4, 0x03)
            # Slot 2 ($0A00): invalid/empty with stale bit 2 set -> must NOT draw
            h.put_sram16(0x0A00 + 0x03E5, 0x0000)
            h.put_sram(0x0A00 + 0x03D4, 0x04)

            h.ram[0x0800:0x0A00] = b"\xF0" * 0x200
            h.ram[0x0A20:0x0AA0] = b"\x00" * 0x80
            h.put(0x10, 0x01)

            h.call("OracleFS_HandleInputWithBadges", long_return=True, db=0x0C)
            self.assertEqual([c[0] for c in h.calls], ["FileSelect_HandleInput"])

            # Slot 0 -> OAM slot 25 ($0864, high $0A39 = 0x00 for 8x8)
            self.assertEqual(list(h.ram[0x0864:0x0868]), [0xE0, 0x48, 0xEC, 0x3C])
            self.assertEqual(h.get(0x0A39), 0x00)
            # Slot 1 (uncleared) & Slot 2 (invalid) remain hidden ($F0)
            self.assertEqual(h.get(0x0869), 0xF0)
            self.assertEqual(h.get(0x086D), 0xF0)

            # Now make Slot 2 valid + cleared and verify OAM slot 27 ($086C, high $0A3B = 0x00)
            h.put_sram16(0x0A00 + 0x03E5, 0x55AA)
            h.ram[0x0800:0x0A00] = b"\xF0" * 0x200
            h.ram[0x0A39:0x0A3C] = b"\x02\x02\x02"
            h.call("OracleFS_HandleInputWithBadges", long_return=True, db=0x0C)
            self.assertEqual(list(h.ram[0x0864:0x0868]), [0xE0, 0x48, 0xEC, 0x3C])
            self.assertEqual(h.get(0x0A39), 0x00)
            self.assertEqual(h.get(0x0869), 0xF0)
            self.assertEqual(list(h.ram[0x086C:0x0870]), [0xE0, 0x88, 0xEC, 0x3C])
            self.assertEqual(h.get(0x0A3B), 0x00)

            # If FileSelect_HandleInput transitions out of Module $01, badges must NOT draw
            h.ram[0x0800:0x0A00] = b"\xF0" * 0x200
            h.file_select_next_module = 0x05
            h.call("OracleFS_HandleInputWithBadges", long_return=True, db=0x0C)
            self.assertEqual(h.get(0x0865), 0xF0)
            self.assertEqual(h.get(0x086D), 0xF0)
        finally:
            h.close()

    def test_file_select_load_badge_gfx_uploads_gold_palette_and_vram_dmas(self) -> None:
        h = self.make_harness(db=0x00)
        try:
            # OracleFS_LoadBadgeGfx is called with M=16, X=8, DB=$00.
            addr = self.sym("OracleFS_LoadBadgeGfx")
            cpu = h.cpu
            cpu.mf = False
            cpu.xf = True
            cpu.k = addr >> 16
            cpu.pc = addr & 0xFFFF
            cpu.db = 0x00
            sp0 = cpu.sp
            h.put(sp0, addr >> 16)
            h.put(sp0 - 1, 0x6F)
            h.put(sp0 - 2, 0xFF)
            cpu.sp -= 3
            sentinel = (addr & 0xFF0000) | 0x7000
            for _ in range(5000):
                if ((cpu.k << 16) | cpu.pc) == sentinel:
                    break
                h.lib.cpu_runOpcode(cpu)
            self.assertEqual((cpu.k << 16) | cpu.pc, sentinel)
            self.assertFalse(cpu.mf, "Must return with M=16 preserved")
            self.assertTrue(cpu.xf, "Must return with X=8 preserved")

            expected_pal = [0x08A7, 0x0DD2, 0x173E, 0x4BFF]
            for i, word in enumerate(expected_pal):
                self.assertEqual(h.get16(0x7EC4C2 + i * 2), word)
                self.assertEqual(h.get16(0x7EC6C2 + i * 2), word)

            # Verify single 32B VRAM DMA targeted $4EC0 (char $EC)
            vm_writes = [(lo, val) for (lo, val) in h.io_writes if lo in (0x2116, 0x2117, 0x420B)]
            self.assertEqual(vm_writes.count((0x420B, 0x01)), 1, "Must trigger one 32B channel-0 DMA")
            self.assertIn((0x2116, 0xC0), vm_writes)
            self.assertIn((0x2117, 0x4E), vm_writes)
        finally:
            h.close()

    def test_peacetime_check_if_night_and_save_quit_behavior(self) -> None:
        h = self.make_harness(db=0x34)
        try:
            time_hours = self.sym("TimeState_Hours") if "TimeState_Hours" in self.labels or "Oracle_TimeState_Hours" in self.labels else self.sym("TimeState.Hours")
            vortex_world = self.sym("SpecialOverworld_VortexWorld")

            # Wayward Village ($23) at night (22:00), GameState=3, uncleared -> night phase 3
            h.put(0x8A, 0x23)
            h.put(GAME_STATE, 0x03)
            h.put(KYDROG_FARORE_REMOVED, 0x01)
            h.put(CRYSTALS, 0xFF)
            h.put(MAKU_TREE_QUEST, 0x03)
            h.put(time_hours, 22)
            h.call("CheckIfNight", long_return=True, db=0x34)
            self.assertEqual(h.cpu.a & 0xFF, 0x03, "Uncleared night must still return phase 3")

            # Same area/hour with !MakuTree_GameCleared set -> peaceful daytime phase 2
            h.put(MAKU_TREE_QUEST, 0x07)
            h.call("CheckIfNight", long_return=True, db=0x34)
            self.assertEqual(h.cpu.a & 0xFF, 0x02, "Cleared file must stay in peaceful daytime phase 2 at night")

            # Tail Palace ($2E) & Zora Sanctuary ($1E): peacetime phase 1 when cleared even if Crystals=0
            h.put(CRYSTALS, 0x00)
            for area in (0x2E, 0x2F, 0x1E):
                h.put(0x8A, area)
                h.call("CheckIfNight", long_return=True, db=0x34)
                self.assertEqual(h.cpu.a & 0xFF, 0x01, f"Area ${area:02X} must use peacetime phase 1 when cleared")

            # FixSaveAndQuit clears FinaleContinueCheckpoint ($7EC139) alongside vortex world
            h.put(FINALE_CHECKPOINT, 0xA5)
            h.put(vortex_world, 0x40)
            h.call("FixSaveAndQuit", long_return=True, db=0x34)
            self.assertEqual(h.get(FINALE_CHECKPOINT), 0x00)
            self.assertEqual(h.get(vortex_world), 0x00)
        finally:
            h.close()


if __name__ == "__main__":
    unittest.main()

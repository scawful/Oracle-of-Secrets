#!/usr/bin/env python3
"""Compiled 65816 LakeSNES verification for GBC Dungeon Mechanics & Indoor Jabu Mermaid Form.

Covers:
  1. Static & overlap gates (`bank_headroom`, `check_zscream_overlap`, `check_bank_overlap`,
     `check_org_overlap`, `gen_wall_profiles verify-rom`) + Bank $62 bounds (`$629800..$62A7FF`)
     + `Config/allocation_ownership.json` claims.
  2. GBC Mermaid Swimming Form (`$0E`) indoors in Jabu-Jabu (`$0130..$0134` / `$0140..$0144`)
     when deep-swimming (`$5D == $04`), non-hijack of Zora (`$02`), clean GBC (`$06`) restore
     on dry Jabu ledges (`SavedWorld=$40`), and `LinkState_GameboyInDungeonEntrance` preservation.
  3. Mechanic 1 — GBC Water Currents (`$0130` W, `$0131` S, `$0132` N, `$0133` E/W):
     `!SeaCurrentDir` ($7E0AB9) latching + `ZoraSwim_ApplySeaCurrent` coordinate push,
     Zora Dive ($0AAB) undercurrent bypass, dry-bridge calm guard, non-table isolation (D4/$141).
  4. Mechanic 2 — GBC Crystal/Floor Switch-Bridge (`$0131` x=28..35 y=34..37 nametable split,
     `$0132` x=38..45 y=34..37): `$7EC172` edge trigger, puzzle chime `$012F=$1B`,
     SRAM persistence (`$7EF487`), `$7E2000` tilemap + `$7F2000/$7F3000` COLMAPA/B updates,
     `GbcMech_OnRoomLoad` / `GbcMech_AfterColLoad` reload restoration, and hardware-accurate
     `GbcMech_BridgeNmiUpload` DMA verification with `NmiArbiter_TrySpend` budget yield/grant
     and SW/SE nametable boundary splitting.
  5. Mechanic 3 — Expanded-Room (`$0128..$014F`) RoomState persistence (`$7EF488..$7EF48C`),
     shutter persistence across `SaveGameFile` ($00894A) -> cold WRAM wipe -> reload,
     `$048E` 16-bit truncation repair, and 1F-only `JabuWater_SyncBasins` static-water guard.
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
TESTS_DIR = REPO_ROOT / "Tests"
SCRIPTS_BUILD = REPO_ROOT / "Scripts" / "Build"
SCRIPTS_GEN = REPO_ROOT / "Scripts" / "Generate"
for _p in (TESTS_DIR, SCRIPTS_BUILD, SCRIPTS_GEN):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from _lakesnes_cache import find_lakesnes as find_lakesnes_lib_path, load_lakesnes_lib  # noqa: E402
from d4_compiled_fight_check import Cpu, Fixture  # noqa: E402
import test_expanded_rooms_and_entrances as er_test  # noqa: E402

GBC_BRIDGE_SRAM = 0x7EF487
GBC_SOLVED_SRAM = 0x7EF488

GBC_LAST_ROOM_LO = 0x7EDD80
GBC_LAST_ROOM_HI = 0x7EDD81
GBC_PREV_CRYSTAL = 0x7EDD82
GBC_NMI_PENDING = 0x7EDD83
GBC_NMI_BRIDGE_IDX = 0x7EDD84
GBC_FLASH_TIMER = 0x7EDD85
GBC_PREV_SHUTTER = 0x7EDD86
GBC_CURRENT_RIPPLE = 0x7EDD87

PEG_COLOR = 0x7EC172
SEA_CURRENT_DIR = 0x7E0AB9
ZORA_DIVING = 0x7E0AAB


def _col_off(tx: int, ty: int) -> int:
    return (ty << 6) | tx


def _tmap_off(tx: int, ty: int) -> int:
    return (ty << 7) | (tx << 1)


class BridgeNmiHardwareFixture(Fixture):
    """Direct 65816 + PPU DMA0 mock for hardware-accurate GbcMech_BridgeNmiUpload checks."""

    def __init__(self, lib, rom: bytes, labels: dict[str, int]):
        super().__init__(lib, rom, labels)
        self.hw_regs: dict[int, int] = {
            0x2115: 0x80,
            0x2116: 0,
            0x2117: 0,
            0x4300: 0x01,
            0x4301: 0x18,
            0x4302: 0,
            0x4303: 0,
            0x4304: 0x7E,
            0x4305: 0,
            0x4306: 0,
        }
        self.vram = bytearray(0x10000)
        self.dma_transfers: list[tuple[int, int, int, bytes]] = []
        self.cpu.db = 0x00

    def put16(self, addr: int, val: int) -> None:
        self.put(addr, val & 0xFF)
        self.put(addr + 1, (val >> 8) & 0xFF)

    def get16(self, addr: int) -> int:
        return self.get(addr) | (self.get(addr + 1) << 8)

    def write(self, addr: int, val: int) -> None:
        bank = (addr >> 16) & 0xFF
        off = addr & 0xFFFF
        if bank in (0x00, 0x7E) or (bank < 0x40 and off < 0x6000):
            if off in self.hw_regs:
                self.hw_regs[off] = val & 0xFF
                return
            if off == 0x420B:
                if val & 0x01:
                    vm = self.hw_regs[0x2116] | (self.hw_regs[0x2117] << 8)
                    src_lo = self.hw_regs[0x4302] | (self.hw_regs[0x4303] << 8)
                    src_bank = self.hw_regs[0x4304]
                    size = self.hw_regs[0x4305] | (self.hw_regs[0x4306] << 8)
                    if size == 0:
                        size = 0x10000
                    payload = bytes(
                        self.read((src_bank << 16) | ((src_lo + i) & 0xFFFF))
                        for i in range(size)
                    )
                    vbyte = (vm * 2) & 0xFFFF
                    self.vram[vbyte : vbyte + size] = payload
                    self.dma_transfers.append((vm, (src_bank << 16) | src_lo, size, payload))
                    self.hw_regs[0x4305] = 0
                    self.hw_regs[0x4306] = 0
                return
        super().write(addr, val)

    def run_jsl(
        self,
        label: str,
        *,
        db: int = 0x00,
        m16: bool = False,
        x16: bool = True,
        a: int = 0,
        x: int = 0x0040,
        y: int = 0,
        limit: int = 50000,
    ) -> Cpu:
        c = self.cpu
        c.db = db
        c.dp = 0
        c.mf = not m16
        c.xf = not x16
        c.a = a & (0xFFFF if m16 else 0xFF)
        c.x = x & (0xFFFF if x16 else 0xFF)
        c.y = y & (0xFFFF if x16 else 0xFF)
        c.c = False
        target = self.labels[label]
        c.k, c.pc = target >> 16, target & 0xFFFF
        sp = c.sp
        self.put(sp, c.k)
        self.put(sp - 1, 0x6F)
        self.put(sp - 2, 0xFF)
        c.sp -= 3
        sentinel = (target & 0xFF0000) | 0x7000
        for _ in range(limit):
            pc = (c.k << 16) | c.pc
            if pc == sentinel:
                assert c.sp == sp, f"{label}: stack imbalance {c.sp:#x} != {sp:#x}"
                assert not self.bad_writes, f"{label}: bad writes {self.bad_writes}"
                return c
            self.lib.cpu_runOpcode(self.p)
        raise AssertionError(f"{label}: exceeded {limit} opcodes at {pc:#08x}")


class GbcDungeonMechanicsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.asar = er_test.find_asar()
        cls.lakesnes = er_test.find_lakesnes()
        cls.base_rom = er_test.find_base_rom()
        cls.yaze_proj = er_test.DEFAULT_YAZE_PROJECT if er_test.DEFAULT_YAZE_PROJECT.is_file() else None
        cls.tmpdir_obj = tempfile.TemporaryDirectory(prefix="oos-gbc-mech-")
        cls.tmpdir = Path(cls.tmpdir_obj.name)

        cls.asm_rom: Path | None = None
        cls.asm_sym: Path | None = None
        cls.asm_labels: dict[str, int] | None = None
        cls.asm_log: str | None = None
        cls.harness_bin: Path | None = None
        cls.lakesnes_lib = None

        src_rom = cls.base_rom
        # Prefer the integration base ROM if present; otherwise fallback to Roms/oos168.sfc
        integ_rom = Path(
            "/Users/scawful/src/hobby/oracle-of-secrets-scratch/act2-integration-editable-20261205/Integration.yazeproj/rom"
        )
        integ_proj = integ_rom.parent / "project.yaze"
        if integ_rom.is_file() and integ_proj.is_file():
            src_rom = integ_rom
            cls.yaze_proj = integ_proj

        if src_rom is not None and cls.asar is not None:
            cls.asm_rom, cls.asm_sym, cls.asm_labels, cls.asm_log = er_test.build_assembled_rom(
                cls.tmpdir / "asm_build",
                src_rom,
                cls.asar,
                project_yaze=cls.yaze_proj,
            )
            if cls.lakesnes is not None:
                cls.harness_bin = er_test.compile_harness(cls.tmpdir, cls.lakesnes)
            lib_path = find_lakesnes_lib_path(root=REPO_ROOT)
            if lib_path is not None:
                cls.lakesnes_lib = load_lakesnes_lib(lakesnes=lib_path, root=REPO_ROOT, cpu_cls=Cpu)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.tmpdir_obj.cleanup()

    def test_01_allocation_claims_and_overlap_validators(self) -> None:
        alloc = json.loads((REPO_ROOT / "Config/allocation_ownership.json").read_text())
        by_id = {c["id"]: c for c in alloc["claims"]}
        for cid, space, base, size in (
            ("gbc_dungeon_mechanics_bank62", "snes_rom", 0x629800, 0x1000),
            ("gbc_dungeon_mechanics_sram_7ef487", "save_buffer", 0x7EF487, 6),
            ("gbc_dungeon_mechanics_wram_7edd80", "wram", 0x7EDD80, 8),
        ):
            self.assertIn(cid, by_id, f"Missing allocation claim {cid}")
            c = by_id[cid]
            self.assertEqual((c["space"], c["base"], c["size"]), (space, base, size))

        if not (self.asm_rom and self.asm_sym and self.asm_labels):
            self.skipTest("Asar or base ROM unavailable")

        self.assertEqual(self.asm_labels["GbcMech_Bank62Start"], 0x629800)
        self.assertLessEqual(self.asm_labels["GbcMech_Bank62End"], 0x62A800)

        log_p = self.tmpdir / "asm_build" / "assembled.log"
        log_p.write_text(self.asm_log or "", encoding="utf-8")
        src_root = (self.asm_sym.parent / "src").resolve()
        for script, args in (
            (SCRIPTS_BUILD / "bank_headroom.py", ["--log", str(log_p)]),
            (SCRIPTS_BUILD / "check_zscream_overlap.py", ["--symbols", str(self.asm_sym)]),
            (SCRIPTS_BUILD / "check_bank_overlap.py", ["--symbols", str(self.asm_sym)]),
            (SCRIPTS_BUILD / "check_org_overlap.py", ["--symbols", str(self.asm_sym), "--root", str(src_root)]),
            (SCRIPTS_GEN / "gen_wall_profiles.py", ["verify-rom", "--rom", str(self.asm_rom)]),
        ):
            proc = subprocess.run([sys.executable, "-B", str(script), *args], capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, f"{script.name} failed:\n{proc.stdout}\n{proc.stderr}")

    def test_02_indoor_jabu_mermaid_form_activation_and_restore(self) -> None:
        if not (self.asm_rom and self.asm_labels and self.harness_bin):
            self.skipTest("LakeSNES harness unavailable")
        lbl = self.asm_labels
        c = er_test.HarnessClient(self.harness_bin, self.asm_rom)
        try:
            fn_is_uw = lbl["Mermaid_IsUnderwaterArea"]
            fn_maint = lbl["Mermaid_Maintain"]

            # 1. Mermaid_IsUnderwaterArea indoors in Jabu ($0130..$0134, $0140..$0144) iff $5D == $04
            for room in (0x0130, 0x0131, 0x0132, 0x0133, 0x0134, 0x0140, 0x0144):
                c.wb(0x7E001B, 0x01)
                c.ww(0x7E00A0, room)
                c.wb(0x7E005D, 0x04)
                r = c.jsl(fn_is_uw, a=0x1234, x=0x5678, y=0x9ABC, m8=False, x8=False, db=0x07)
                self.assertEqual((r["C"], r["A"], r["X"], r["Y"]), (1, 0x1234, 0x5678, 0x9ABC))

                # Dry floor ($5D == 0) in Jabu must return C=0
                c.wb(0x7E005D, 0x00)
                r_dry = c.jsl(fn_is_uw, a=0x1234, m8=False, x8=False, db=0x07)
                self.assertEqual((r_dry["C"], r_dry["A"]), (0, 0x1234))

            # Non-Jabu indoor rooms must return C=0 even when swimming
            for room in (0x0044, 0x012F, 0x0135, 0x013F, 0x0145):
                c.wb(0x7E001B, 0x01)
                c.ww(0x7E00A0, room)
                c.wb(0x7E005D, 0x04)
                self.assertEqual(c.jsl(fn_is_uw, m8=True, x8=True, db=0x07)["C"], 0)

            # 2. Mermaid_Maintain: GBC $06 -> Mermaid $0E in Jabu water, restores GBC $06 on dry Abyss dais
            c.reset_all()
            c.wb(0x7E001B, 0x01)
            c.ww(0x7E00A0, 0x0130)
            c.wb(0x7EF3CA, 0x40)  # Eon Abyss SavedWorld
            c.wb(0x7E02B2, 0x06)  # GBC Link
            c.wb(0x7E00BC, 0x3B)
            c.wb(0x7E005D, 0x04)  # deep swimming
            c.jsl(fn_maint, m8=True, x8=True, db=0x07)
            self.assertEqual(c.rb(0x7E02B2), 0x0E)
            self.assertEqual(c.rb(0x7E00BC), 0x3B)

            # Explicit Zora Mask ($02) must NOT be hijacked into Mermaid ($0E)
            c.wb(0x7E02B2, 0x02)
            c.jsl(fn_maint, m8=True, x8=True, db=0x07)
            self.assertEqual(c.rb(0x7E02B2), 0x02)

            # Climbing out onto dry dais ($5D=0) in Abyss Jabu restores GBC ($06), NOT Human ($00)
            c.wb(0x7E02B2, 0x0E)
            c.wb(0x7E005D, 0x00)
            c.jsl(fn_maint, m8=True, x8=True, db=0x07)
            self.assertEqual(c.rb(0x7E02B2), 0x06)
            self.assertEqual(c.rb(0x7E00BC), 0x3B)

            # Light World interior ($7EF3CA=0) restores Human ($00 / $BC=$10)
            c.wb(0x7E02B2, 0x0E)
            c.wb(0x7EF3CA, 0x00)
            c.jsl(fn_maint, m8=True, x8=True, db=0x07)
            self.assertEqual(c.rb(0x7E02B2), 0x00)
            self.assertEqual(c.rb(0x7E00BC), 0x10)

            # 3. Jabu dry/shallow swim exit in GbcMech_Tick: swimming out of $08 onto
            #    $09 (shallow 0x0C8), $00 (dry floor/bridge), or $24 (floor switch)
            #    clears $5D/$0345/$0351/$033C/$0AB9 and immediately restores GBC ($06)!
            fn_tick = lbl["GbcMech_Tick"]
            for exit_col in (0x09, 0x00, 0x24):
                c.reset_all()
                c.wb(0x7E001B, 0x01)
                c.wb(0x7E0010, 0x07)
                c.wb(0x7E0011, 0x00)
                c.ww(0x7E00A0, 0x0130)
                c.ww(0x7E048E, 0x0130)
                c.wb(0x7EF3CA, 0x40)  # Eon Abyss
                c.wb(0x7E02B2, 0x0E)  # Mermaid form
                c.wb(0x7E00BC, 0x3B)
                c.wb(0x7E005D, 0x04)  # swimming
                c.wb(0x7E0345, 0x01)
                c.wb(0x7E0351, 0x01)
                c.ww(0x7E033C, 0x0010)
                c.wb(SEA_CURRENT_DIR, 0x83)
                c.ww(0x7E0022, 24 * 8 - 8)
                c.ww(0x7E0020, 16 * 8 - 12)
                c.wb(0x7F2000 + _col_off(24, 16), exit_col)
                c.jsl(fn_tick, m8=True, x8=True, db=0x07)
                self.assertEqual(c.rb(0x7E005D), 0x00, f"col=${exit_col:02X} stuck in $5D=4")
                self.assertEqual(c.rb(0x7E0345), 0x00, f"col=${exit_col:02X} stuck in $0345=1")
                self.assertEqual(c.rw(0x7E033C), 0x0000, f"col=${exit_col:02X} stale swim accel")
                self.assertEqual(c.rb(SEA_CURRENT_DIR), 0x00, f"col=${exit_col:02X} stale current")
                self.assertEqual(c.rb(0x7E02B2), 0x06, f"col=${exit_col:02X} did not restore GBC $06")
        finally:
            c.close()

    def test_03_mechanic1_water_currents_push_and_bypass(self) -> None:
        if not (self.asm_rom and self.asm_labels and self.harness_bin):
            self.skipTest("LakeSNES harness unavailable")
        lbl = self.asm_labels
        fn_tick = lbl["GbcMech_Tick"]
        fn_apply = lbl["ZoraSwim_ApplySeaCurrent"]
        c = er_test.HarnessClient(self.harness_bin, self.asm_rom)
        try:
            # Verify all 5 directional current boxes across $0130..$0133
            boxes = (
                (0x0130, 30, 15, 0x83, "X", -1),  # WEST
                (0x0131, 31, 30, 0x82, "Y", +1),  # SOUTH
                (0x0132, 41, 32, 0x81, "Y", -1),  # NORTH
                (0x0133, 31, 25, 0x84, "X", +1),  # Upper EAST
                (0x0133, 30, 40, 0x83, "X", -1),  # Lower WEST
            )
            for room, tx, ty, exp_dir, axis, sign in boxes:
                c.reset_all()
                c.wb(0x7E001B, 0x01)
                c.wb(0x7E0010, 0x07)
                c.wb(0x7E0011, 0x00)
                c.ww(0x7E00A0, room)
                c.ww(0x7E048E, room)
                c.wb(0x7E02B2, 0x0E)  # Mermaid swimming form
                c.wb(0x7E005D, 0x04)  # deep swimming
                # LinkX = tx*8 - 8, LinkY = ty*8 - 12 so probe point hits (tx, ty)
                lx = tx * 8 - 8
                ly = ty * 8 - 12
                c.ww(0x7E0022, lx)
                c.ww(0x7E0020, ly)
                c.wb(0x7F2000 + _col_off(tx, ty), 0x08)  # deep water

                c.jsl(fn_tick, m8=True, x8=True, db=0x07)
                self.assertEqual(c.rb(SEA_CURRENT_DIR), exp_dir, f"Rm ${room:03X} ({tx},{ty}) dir")
                self.assertEqual(c.rb(GBC_CURRENT_RIPPLE), 1)

                # Verify ZoraSwim_ApplySeaCurrent actually pushes Mermaid Link (!SeaCurrent_PushPx = 2)
                c.jsl(fn_apply, m8=True, x8=True, db=0x07)
                nx, ny = c.rw(0x7E0022), c.rw(0x7E0020)
                if axis == "X":
                    self.assertEqual(nx - lx, sign * 2, f"Rm ${room:03X} X push")
                    self.assertEqual(ny, ly)
                else:
                    self.assertEqual(ny - ly, sign * 2, f"Rm ${room:03X} Y push")
                    self.assertEqual(nx, lx)

                # Zora Dive ($0AAB=1) bypasses surface current
                c.wb(ZORA_DIVING, 0x01)
                c.jsl(fn_tick, m8=True, x8=True, db=0x07)
                self.assertEqual(c.rb(SEA_CURRENT_DIR), 0x00, f"Rm ${room:03X} dive bypass")

                # Dry bridge tile ($00) inside canal box stays calm
                c.wb(ZORA_DIVING, 0x00)
                c.wb(0x7F2000 + _col_off(tx, ty), 0x00)
                c.wb(SEA_CURRENT_DIR, exp_dir)
                c.jsl(fn_tick, m8=True, x8=True, db=0x07)
                self.assertEqual(c.rb(SEA_CURRENT_DIR), 0x00, f"Rm ${room:03X} dry bridge calm")

            # Non-table room ($0141 or $0036) must NEVER have $0AB9 clobbered by GbcMech_Tick
            for ext_room in (0x0141, 0x0036):
                c.reset_all()
                c.wb(0x7E001B, 0x01)
                c.wb(0x7E0010, 0x07)
                c.ww(0x7E00A0, ext_room)
                c.wb(SEA_CURRENT_DIR, 0x83)
                c.jsl(fn_tick, m8=True, x8=True, db=0x07)
                self.assertEqual(c.rb(SEA_CURRENT_DIR), 0x83)
        finally:
            c.close()

    def test_04_mechanic2_switch_bridges_colmap_reload_and_nmi_dma(self) -> None:
        if not (self.asm_rom and self.asm_labels and self.harness_bin and self.lakesnes_lib):
            self.skipTest("LakeSNES harness or shared library unavailable")
        lbl = self.asm_labels
        fn_tick = lbl["GbcMech_Tick"]
        fn_load = lbl["GbcMech_OnRoomLoad"]
        fn_after = lbl["GbcMech_AfterColLoad"]
        c = er_test.HarnessClient(self.harness_bin, self.asm_rom)
        try:
            for room, bit, idx, x0, y0, w, h in (
                (0x0131, 0x01, 0x00, 28, 34, 8, 4),
                (0x0132, 0x02, 0x10, 38, 34, 8, 4),
            ):
                c.reset_all()
                c.wb(0x7E001B, 0x01)
                c.wb(0x7E0010, 0x07)
                c.wb(0x7E0011, 0x00)
                c.ww(0x7E00A0, room)
                c.ww(0x7E048E, room)
                c.wb(PEG_COLOR, 0x00)

                # Fill bridge & border with deep water $08 + placeholder water tile $0A54
                for ty in range(y0 - 1, y0 + h + 1):
                    for tx in range(x0 - 1, x0 + w + 1):
                        c.wb(0x7F2000 + _col_off(tx, ty), 0x08)
                        c.wb(0x7F3000 + _col_off(tx, ty), 0x08)
                        c.ww(0x7E2000 + _tmap_off(tx, ty), 0x0A54)

                # Initial room-entry tick caches PrevCrystal=0; does NOT materialize
                c.jsl(fn_tick, m8=True, x8=True, db=0x07)
                self.assertEqual(c.rb(GBC_BRIDGE_SRAM), 0x00)
                self.assertEqual(c.rb(GBC_NMI_PENDING), 0x00)
                self.assertEqual(c.rb(0x7F2000 + _col_off(x0, y0)), 0x08)

                # Hitting Sprite $1E PegSwitch toggles $7EC172 (0 -> 1) -> materializes bridge!
                c.wb(PEG_COLOR, 0x01)
                c.jsl(fn_tick, m8=True, x8=True, db=0x07)
                self.assertEqual(c.rb(GBC_BRIDGE_SRAM), bit)
                self.assertEqual(c.rb(0x7E012F), 0x1B)
                self.assertEqual(c.rb(GBC_NMI_PENDING), 0x80)
                self.assertEqual(c.rb(GBC_NMI_BRIDGE_IDX), idx)
                self.assertEqual(c.rb(GBC_FLASH_TIMER), 0x0C)

                # Every bridge cell is now walkable $00 in COLMAPA/B and $08D0 in $7E2000;
                # border cells remain $08 / $0A54
                for ty in range(y0, y0 + h):
                    for tx in range(x0, x0 + w):
                        self.assertEqual(c.rb(0x7F2000 + _col_off(tx, ty)), 0x00)
                        self.assertEqual(c.rb(0x7F3000 + _col_off(tx, ty)), 0x00)
                        self.assertEqual(c.rw(0x7E2000 + _tmap_off(tx, ty)), 0x08D0)
                self.assertEqual(c.rb(0x7F2000 + _col_off(x0 - 1, y0)), 0x08)
                self.assertEqual(c.rw(0x7E2000 + _tmap_off(x0 - 1, y0)), 0x0A54)

                # Simulate room exit + reload (wipe tilemap/collision, keep SRAM bit)
                for ty in range(y0, y0 + h):
                    for tx in range(x0, x0 + w):
                        c.wb(0x7F2000 + _col_off(tx, ty), 0x08)
                        c.wb(0x7F3000 + _col_off(tx, ty), 0x08)
                        c.ww(0x7E2000 + _tmap_off(tx, ty), 0x0A54)
                c.jsl(fn_load, m8=False, x8=False, db=0x00)
                c.jsl(fn_after, m8=False, x8=False, db=0x00)
                self.assertEqual(c.rb(GBC_NMI_PENDING), 0x00)
                for ty in range(y0, y0 + h):
                    for tx in range(x0, x0 + w):
                        self.assertEqual(c.rw(0x7E2000 + _tmap_off(tx, ty)), 0x08D0)
                        self.assertEqual(c.rb(0x7F2000 + _col_off(tx, ty)), 0x00)
                        self.assertEqual(c.rb(0x7F3000 + _col_off(tx, ty)), 0x00)
        finally:
            c.close()

        # Direct PPU DMA + NmiArbiter verification via BridgeNmiHardwareFixture
        rom_bytes = self.asm_rom.read_bytes()
        arb_active = lbl["Slot1_ArbiterActive"]
        arb_rem = lbl["VBlank_BudgetRem"]
        arb_spent = lbl["VBlank_FrameSpent"]

        for room, idx, x0, y0, w, h, expected_dmas in (
            # $0131 x=28..35 crosses x=32 nametable boundary -> 4 rows x 2 chunks = 8 DMAs!
            (
                0x0131,
                0x00,
                28,
                34,
                8,
                4,
                [
                    (0x085C, 8), (0x0C40, 8),
                    (0x087C, 8), (0x0C60, 8),
                    (0x089C, 8), (0x0C80, 8),
                    (0x08BC, 8), (0x0CA0, 8),
                ],
            ),
            # $0132 x=38..45 stays in SE nametable -> 4 rows x 16 B = 4 DMAs!
            (
                0x0132,
                0x10,
                38,
                34,
                8,
                4,
                [
                    (0x0C46, 16),
                    (0x0C66, 16),
                    (0x0C86, 16),
                    (0x0CA6, 16),
                ],
            ),
        ):
            fx = BridgeNmiHardwareFixture(self.lakesnes_lib, rom_bytes, lbl)
            fx.put(0x7E001B, 0x01)
            fx.put(0x7E0010, 0x07)
            fx.put16(0x7E00A0, room)
            fx.put(GBC_NMI_PENDING, 0x80)
            fx.put(GBC_NMI_BRIDGE_IDX, idx)
            # Populate $7E2000 bridge tiles with $08D0
            for ty in range(y0, y0 + h):
                for tx in range(x0, x0 + w):
                    fx.put16(0x7E2000 + _tmap_off(tx, ty), 0x08D0)

            # 1. NmiArbiter budget denial (< 64 B remaining) -> yields cleanly (C=0, 0 DMAs, keeps $80)
            fx.put(arb_active, 0x01)
            fx.put16(arb_rem, 32)
            fx.put16(arb_spent, 3040)
            cpu_yield = fx.run_jsl("GbcMech_BridgeNmiUpload", db=0x00, m16=False, x16=True, x=0x0040)
            self.assertFalse(cpu_yield.c)
            self.assertEqual(fx.dma_transfers, [])
            self.assertEqual(fx.get(GBC_NMI_PENDING), 0x80)
            self.assertEqual(cpu_yield.x, 0x0040)

            # 2. NmiArbiter budget granted (512 B remaining) -> spends 64 B, runs exact DMAs, clears $80
            fx.put16(arb_rem, 512)
            fx.put16(arb_spent, 1000)
            cpu_ok = fx.run_jsl("GbcMech_BridgeNmiUpload", db=0x00, m16=False, x16=True, x=0x0040)
            self.assertTrue(cpu_ok.c)
            self.assertEqual(fx.get(GBC_NMI_PENDING), 0x00)
            self.assertEqual(fx.get16(arb_rem), 512 - 64)
            self.assertEqual(fx.get16(arb_spent), 1000 + 64)
            self.assertEqual(cpu_ok.x, 0x0040)
            self.assertEqual(fx.hw_regs[0x4304], 0x7E)
            got = [(vm, sz) for vm, _src, sz, _data in fx.dma_transfers]
            self.assertEqual(got, expected_dmas, f"Rm ${room:03X} VRAM DMA layout mismatch")
            for vm, _src, sz, payload in fx.dma_transfers:
                self.assertEqual(payload, b"\xD0\x08" * (sz // 2))

    def test_05_mechanic3_expanded_room_state_save_and_048e_guard(self) -> None:
        if not (self.asm_rom and self.asm_labels and self.harness_bin):
            self.skipTest("LakeSNES harness unavailable")
        lbl = self.asm_labels
        fn_init_sh = lbl["RoomState_InitShutters"]
        fn_on_open = lbl["RoomState_OnShuttersOpened"]
        fn_is_sol = lbl["RoomState_IsSolved"]
        fn_tick = lbl["GbcMech_Tick"]
        fn_jabu_sync = lbl["JabuWater_SyncBasins"]
        c = er_test.HarnessClient(self.harness_bin, self.asm_rom)
        try:
            # 1. Expanded room $0133 (mode 2) starts unsolved ($0468=1), marks solved on open, persists
            c.reset_all()
            c.ww(0x7E00A0, 0x0133)
            c.jsl(fn_init_sh, m8=False, x8=False, db=0x01)
            self.assertEqual(c.rw(0x7E0468), 0x0001)
            self.assertEqual(c.jsl(fn_is_sol, m8=True, x8=True, db=0x01)["C"], 0)

            c.jsl(fn_on_open, m8=False, x8=False, db=0x01)
            self.assertEqual(c.rw(0x7E0468), 0x0000)
            self.assertEqual(c.jsl(fn_is_sol, m8=True, x8=True, db=0x01)["C"], 1)

            # Re-entering $0133 initializes shutters open ($0468=0)!
            c.ww(0x7E0468, 0x0001)
            c.jsl(fn_init_sh, m8=False, x8=False, db=0x01)
            self.assertEqual(c.rw(0x7E0468), 0x0000)

            # 2. Mode-2 toggle shutter ($0131 tag1=0x17) opening ($0468: 1->0) via GbcMech_Tick persists + chimes
            c.wb(0x7E001B, 0x01)
            c.wb(0x7E0010, 0x07)
            c.wb(0x7E0011, 0x00)
            c.ww(0x7E00A0, 0x0131)
            c.ww(0x7E048E, 0x0031)  # intentionally truncated 8-bit $048E!
            c.ww(0x7E0468, 0x0001)
            c.jsl(fn_tick, m8=True, x8=True, db=0x07)
            # 16-bit $048E truncation repaired!
            self.assertEqual(c.rw(0x7E048E), 0x0131)
            self.assertEqual(c.jsl(fn_is_sol, m8=True, x8=True, db=0x01)["C"], 0)

            # Shutter opens ($0468 -> 0)
            c.ww(0x7E0468, 0x0000)
            c.wb(0x7E012F, 0x00)
            c.jsl(fn_tick, m8=True, x8=True, db=0x07)
            self.assertEqual(c.jsl(fn_is_sol, m8=True, x8=True, db=0x01)["C"], 1)
            self.assertEqual(c.rb(0x7E012F), 0x1B)

            # 3. Real SaveGameFile ($00894A) -> cold WRAM wipe -> Cart SRAM reload preserves $7EF487..$7EF48C!
            c.wb(GBC_BRIDGE_SRAM, 0x03)  # both $131 & $132 bridges solved
            exp_solved = [c.rb(GBC_SOLVED_SRAM + i) for i in range(5)]
            self.assertNotEqual(exp_solved, [0, 0, 0, 0, 0])
            c.wb(0x700000, 0x00)  # ensure slot 0 clean
            c.wb(0x7E0010, 0x07)
            c.wb(0x7E0112, 0x00)
            c.ww(0x7E0000, 0x0000)
            c.jsl(0x00894A, a=0x0000, m8=True, x8=True, db=0x00)
            c.cold_reload(0)
            self.assertEqual(c.rb(GBC_BRIDGE_SRAM), 0x03)
            self.assertEqual([c.rb(GBC_SOLVED_SRAM + i) for i in range(5)], exp_solved)

            # 4. On 1F-only builds ($22:FE00 == $0000), JabuWater_SyncBasins leaves authored $132/$133 0x0C9 water intact
            #    AND JabuWater_Tick keeps the $0131 3-pad B1 valve silent (no phantom chime/water-rush SFX)!
            raw = self.asm_rom.read_bytes()
            b1_140_hdr = int.from_bytes(raw[0x117E00:0x117E02], "little")
            if b1_140_hdr < 0x8000:
                c.reset_all()
                c.wb(0x7E001B, 0x01)
                c.ww(0x7E00A0, 0x0132)
                c.wb(lbl["JabuWaterLevel"], 0x00)
                c.wb(0x7F2000 + _col_off(40, 32), 0x08)
                c.jsl(fn_jabu_sync, m8=True, x8=True, db=0x07)
                self.assertEqual(c.rb(0x7F2000 + _col_off(40, 32)), 0x08)

                fn_jabu_tick = lbl["JabuWater_Tick"]
                c.reset_all()
                c.wb(0x7E0010, 0x07)
                c.wb(0x7E0011, 0x00)
                c.wb(0x7E001B, 0x01)
                c.ww(0x7E00A0, 0x0131)
                c.wb(lbl["JabuWaterLevel"], 0x00)
                for px, py in ((0x0100, 0x0070), (0x0170, 0x0070), (0x0080, 0x0070)):
                    c.ww(0x7E0022, px)
                    c.ww(0x7E0020, py)
                    c.wb(0x7E012E, 0x00)
                    c.wb(0x7E012F, 0x00)
                    c.jsl(fn_jabu_tick, m8=True, x8=True, db=0x07)
                    self.assertEqual(c.rb(lbl["JabuWaterLevel"]), 0x00)
                    self.assertEqual((c.rb(0x7E012F), c.rb(0x7E012E)), (0x00, 0x00))
        finally:
            c.close()

    def test_06_current_streaks_dive_bubbles_oam_and_1f_dive_guard(self) -> None:
        if not (self.asm_rom and self.asm_labels and self.harness_bin):
            self.skipTest("LakeSNES harness unavailable")
        lbl = self.asm_labels
        fn_oam = lbl["GbcMech_RenderCurrentAndDiveOam"]
        fn_latch = lbl["ZoraSwim_LatchSeaCurrent"]
        fn_dive = lbl["JabuWater_CheckDungeonDive"]
        bubble_tmr = lbl["Mermaid_BubbleTimer"]
        c = er_test.HarnessClient(self.harness_bin, self.asm_rom)
        try:
            def clear_oam() -> None:
                for slot in range(128):
                    c.wb(0x7E0801 + slot * 4, 0xF0)
                    c.wb(0x7E0A20 + slot, 0x02)  # preset to 16x16 so we prove emitter forces 8x8 ($00)

            def collect_oam() -> list[tuple[int, int, int, int, int, int]]:
                out = []
                for slot in range(128):
                    y = c.rb(0x7E0801 + slot * 4)
                    if y != 0xF0:
                        x = c.rb(0x7E0800 + slot * 4)
                        tile = c.rb(0x7E0802 + slot * 4)
                        attr = c.rb(0x7E0803 + slot * 4)
                        hi = c.rb(0x7E0A20 + slot)
                        out.append((slot, x, y, tile, attr, hi))
                return out

            # 1. Indoor ZoraSwim_LatchSeaCurrent must strip bit 7 WITHOUT spawning Ancilla #$15 splash!
            c.reset_all()
            c.wb(0x7E001B, 0x01)
            c.wb(0x7E005D, 0x04)
            c.wb(SEA_CURRENT_DIR, 0x83)
            c.jsl(fn_latch, m8=True, x8=True, db=0x07)
            self.assertEqual(c.rb(SEA_CURRENT_DIR), 0x03)
            self.assertEqual([c.rb(0x7E0C4A + i) for i in range(10)], [0] * 10)

            # 2. Directional 8x8 current streaks for all 4 directions (N/S/W/E)
            for cur_dir, exp_tiles, exp_lead_attr in (
                (0x81, [0xD3, 0xCF, 0xDF], 0x24),  # NORTH
                (0x82, [0xD3, 0xCF, 0xDF], 0xA4),  # SOUTH (V-flipped $D3)
                (0x83, [0xC2, 0xCF, 0xDF], 0x24),  # WEST
                (0x84, [0xC2, 0xCF, 0xDF], 0x64),  # EAST (H-flipped $C2)
            ):
                c.reset_all()
                clear_oam()
                c.wb(0x7E0010, 0x07)
                c.wb(0x7E001B, 0x01)
                c.wb(0x7E005D, 0x04)
                c.wb(SEA_CURRENT_DIR, cur_dir)
                c.ww(0x7E0022, 0x0180)
                c.ww(0x7E00E2, 0x0100)  # sx = $80, cx = $84
                c.ww(0x7E0020, 0x0170)
                c.ww(0x7E00E8, 0x0100)  # sy = $70, cy = $76
                c.wb(0x7E001A, 0x08)
                c.jsl(fn_oam, m8=True, x8=True, db=0x7E)

                sprites = collect_oam()
                self.assertEqual(len(sprites), 3, f"dir=${cur_dir:02X} expected 3 8x8 streak sprites")
                # Slots strictly <= 123 (never touches KORL_DockOam slots 124..127)
                for slot, sx, sy, _t, _a, hi in sprites:
                    self.assertLessEqual(slot, 123)
                    self.assertEqual(hi, 0x00, "Must force 8x8 OAM size ($0A20=0)")
                # Ordered descending from slot 123 -> 122 -> 121
                by_emit = sorted(sprites, key=lambda r: -r[0])
                self.assertEqual([r[3] for r in by_emit], exp_tiles)
                self.assertEqual(by_emit[0][4], exp_lead_attr)

            # 3. Rising dive bubbles (2 8x8 sprites: $D7 + $CF/$DF) when diving or BubbleTimer > 0
            for diving, tmr in ((1, 0), (0, 8)):
                c.reset_all()
                clear_oam()
                c.wb(0x7E0010, 0x07)
                c.wb(0x7E001B, 0x01)
                c.wb(ZORA_DIVING, diving)
                c.wb(bubble_tmr, tmr)
                c.ww(0x7E0022, 0x0180)
                c.ww(0x7E00E2, 0x0100)
                c.ww(0x7E0020, 0x0170)
                c.ww(0x7E00E8, 0x0100)
                c.wb(0x7E001A, 0x04)
                c.jsl(fn_oam, m8=True, x8=True, db=0x7E)
                sprites = collect_oam()
                self.assertEqual(len(sprites), 2)
                by_emit = sorted(sprites, key=lambda r: -r[0])
                self.assertEqual(by_emit[0][3], 0xD7)
                self.assertIn(by_emit[1][3], (0xCF, 0xDF))
                self.assertTrue(all(r[5] == 0x00 for r in by_emit))

            # 4. Idle dry frame emits 0 OAM sprites
            c.reset_all()
            clear_oam()
            c.wb(0x7E0010, 0x07)
            c.wb(0x7E001B, 0x01)
            c.wb(0x7E005D, 0x00)
            c.jsl(fn_oam, m8=True, x8=True, db=0x7E)
            self.assertEqual(collect_oam(), [])

            # 5. Jabu 1F dive guard on 1F-only build ($22:FE00 < $8000): A press returns C=0 (no 1-frame bounce)
            raw = self.asm_rom.read_bytes()
            b1_140_hdr = int.from_bytes(raw[0x117E00:0x117E02], "little")
            if b1_140_hdr < 0x8000:
                c.reset_all()
                c.wb(0x7E001B, 0x01)
                c.ww(0x7E00A0, 0x0131)
                c.wb(0x7E00F6, 0x80)
                self.assertEqual(c.jsl(fn_dive, m8=True, x8=True, db=0x07)["C"], 0)
                c.ww(0x7E00A0, 0x0140)
                self.assertEqual(c.jsl(fn_dive, m8=True, x8=True, db=0x07)["C"], 1)
        finally:
            c.close()


if __name__ == "__main__":
    unittest.main()

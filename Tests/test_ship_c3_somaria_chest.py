#!/usr/bin/env python3
"""Compiled 65816 LakeSNES proof & deck stager contract tests for Ship ($C3)
persistent Somaria chest (Piece of Heart; was the Boss-Key chest).

Covers:
1. Allocation & integrity: Bank $2B stays at 516 B free (0 B delta), Bank $2C
   cursor unchanged, new handlers live in Bank $62 ($62C000..$62FFFF), and
   RoomTag_SomariaSocketDoor ($01CC89 / tag $24) remains un-clobbered.
2. Scripts/Proposals/stage_ship_c3_somaria_deck.py: --dry-run on read-only copy,
   protected-dir refusers (Roms/, DevBuilds/, .yazeproj), staged deck layout,
   4 NW tentacle removals, Sheet $07 repair from Sheet $09, and idempotency.
3. LakeSNES 65816 execution of compiled ROM routines:
   - Negative anti-spoof controls (Link standing, carried block, thrown/
     elevated block, transit room, wrong tiletype, off-plate coords, wrong room).
   - Real SomariaBlock_CheckForSwitch ($08E75C) over (15, 16) $24 plate ->
     Underworld_HandleRoomTags ($01C2FD) reveals the chest at (20, 17).
   - Persistent restore via ShipC3_RoomLoadRestore ($01BD01) across room exit
     without Somaria block, followed by OpenChestForItem ($01EB66) returning
     Piece of Heart ($17; the Big Key is the $A2 Stalfos Knight drop) and
     persisting vanilla chest bit in $7EF186 ($0010), then
     restoring as opened ($2727 / obj14A4) without un-opening on re-trigger.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_post_b1_progression_and_fixes as pb1  # noqa: E402
import test_oosx_stage_a_expansion as oosx_t  # noqa: E402
from test_bosses_sfx_polish import get_lakesnes_lib  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
STAGER = ROOT / "Scripts" / "Proposals" / "stage_ship_c3_somaria_deck.py"
RECIPE = ROOT / "Data" / "dungeons" / "ship_c3_somaria_deck.json"


class ShipC3SomariaChestCompiledTests(unittest.TestCase):
    """Build disposable Oracle_main.asm image and prove $C3 ASM + deck stager."""

    @classmethod
    def setUpClass(cls):
        cls.asar = pb1.find_asar()
        cls.base_rom = pb1.find_base_rom_readonly()
        cls.lib = get_lakesnes_lib()
        cls.z3ed = pb1.find_z3ed()
        if not cls.asar or not cls.base_rom or not cls.lib or not cls.z3ed:
            raise unittest.SkipTest("asar, RO oos168.sfc, z3ed, or lakesnes missing")

        cls._tmp = tempfile.TemporaryDirectory(prefix="oos-ship-c3-")
        tdir = Path(cls._tmp.name)
        cls.rom_path = tdir / "oos168_ship_c3.sfc"
        cls.sym_path = tdir / "oos168_ship_c3.sym"
        if oosx_t._detect_native_ow_revision(cls.base_rom) == 5:
            # Revision5 base (Roms/oos168.sfc since 2026-12-06): the ordinary
            # native-overworld stage below refuses it (lyra_native_loaders.py
            # "Ordinary Build requires the installed revision3 or revision4
            # special-overworld format"). Build through the shared harness,
            # which binds a .yazeproj copy and passes --experimental-page-tile16
            # like a Yaze Build (row 573, d5fa38ade; as 2b98c09d6/9bcbb406d).
            cls.build_stdout, _shadow, shadow_td = oosx_t._shadow_assemble(
                cls.base_rom, cls.rom_path, cls.sym_path, cls.asar, cls.z3ed
            )
            cls.addClassCleanup(shadow_td.cleanup)
        else:
            shadow = tdir / "src"
            shadow.mkdir()

            for p in ROOT.iterdir():
                if p.name in (".git", ".cache", "Dungeons", "Roms"):
                    continue
                (shadow / p.name).symlink_to(p)
            (shadow / "Roms").mkdir()
            (shadow / "Oracle_main.asm").unlink()
            shutil.copy2(ROOT / "Oracle_main.asm", shadow / "Oracle_main.asm")

            (shadow / "Dungeons").mkdir()
            for p in (ROOT / "Dungeons").iterdir():
                if p.name == "generated":
                    continue
                (shadow / "Dungeons" / p.name).symlink_to(p)
            (shadow / "Dungeons" / "d4_water_control.asm").unlink()
            shutil.copy2(
                ROOT / "Dungeons" / "d4_water_control.asm",
                shadow / "Dungeons" / "d4_water_control.asm",
            )
            (shadow / "Dungeons" / "generated").mkdir()
            for p in (ROOT / "Dungeons" / "generated").iterdir():
                if p.name in ("d4_water", "water_gate_runtime_tables.asm"):
                    continue
                (shadow / "Dungeons" / "generated" / p.name).symlink_to(p)
            wgr = ROOT / "Dungeons" / "generated" / "water_gate_runtime_tables.asm"
            if wgr.is_file():
                shutil.copy2(wgr, shadow / "Dungeons" / "generated" / wgr.name)
            (shadow / ".cache").mkdir()

            cls.rom_path = tdir / "oos168_ship_c3.sfc"
            cls.sym_path = tdir / "oos168_ship_c3.sym"
            shutil.copyfile(cls.base_rom, cls.rom_path)

            subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "Scripts" / "Build" / "lyra_native_loaders.py"),
                    "--rom",
                    str(cls.rom_path),
                    "--constants",
                    str(shadow / ".cache" / "special_overworld_reader_constants.asm"),
                    "--build-cache",
                    str(shadow / ".cache"),
                    "--z3ed",
                    cls.z3ed,
                ],
                check=True,
                capture_output=True,
                text=True,
            )
            subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "Scripts" / "Rooms" / "d4_water_rooms.py"),
                    "--derive-saved",
                    "--root",
                    str(shadow),
                    "--source",
                    str(cls.rom_path),
                    "--output",
                    str(shadow / "Dungeons" / "generated"),
                    "--z3ed",
                    cls.z3ed,
                ],
                check=True,
                capture_output=True,
                text=True,
            )

            res = subprocess.run(
                [
                    cls.asar,
                    "--no-title-check",
                    "-I" + str(shadow),
                    "--symbols=wla",
                    f"--symbols-path={cls.sym_path}",
                    str(shadow / "Oracle_main.asm"),
                    str(cls.rom_path),
                ],
                cwd=str(shadow),
                capture_output=True,
                text=True,
            )
            assert res.returncode == 0, f"asar failed:\n{res.stdout}\n{res.stderr}"
            cls.build_stdout = res.stdout
        cls.rom_bytes = cls.rom_path.read_bytes()
        cls.labels = pb1.parse_wla_symbols(cls.sym_path)
        cand_manifest = cls.base_rom.parent / "hack_manifest.json"
        if not cand_manifest.is_file():
            cand_manifest = tdir / "generated_hack_manifest.json"
            subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "Scripts" / "Generate" / "generate_hack_manifest.py"),
                    "--root",
                    str(ROOT),
                    "--rom",
                    str(cls.rom_path),
                    "--output",
                    str(cand_manifest),
                ],
                check=True,
                capture_output=True,
                text=True,
            )
        cls.manifest_path = cand_manifest

    @classmethod
    def tearDownClass(cls):
        if hasattr(cls, "_tmp") and cls._tmp is not None:
            cls._tmp.cleanup()

    def _make_cpu(self) -> pb1.FullRomCpu:
        return pb1.FullRomCpu(self.lib, self.rom_bytes, self.labels)

    @staticmethod
    def _write_plate_tiles(cpu: pb1.FullRomCpu, tiletype: int = 0x24) -> None:
        for addr in (0x7F240F, 0x7F2410, 0x7F244F, 0x7F2450):
            cpu.put(addr, tiletype)

    @staticmethod
    def _setup_c3_somaria_block(
        cpu: pb1.FullRomCpu,
        *,
        slot: int = 0,
        ancilla_id: int = 0x2C,
        pressure: int = 1,
        hold: int = 0,
        transit: int = 0,
        switch_count: int = 4,
        switch_tile: int = 0x24,
        elev: int = 0,
        local_x: int = 128,
        local_y: int = 136,
    ) -> None:
        cpu.put(0x001B, 1)  # Indoors
        cpu.word(0x00A0, 0x00C3)
        cpu.put(0x00AE, 0)
        cpu.put(0x00AF, 0)
        cpu.put(0x0646, pressure)
        cpu.put(0x0308, hold)
        cpu.put(0x03F4, transit)
        cpu.put(0x0C4A + slot, ancilla_id)
        cpu.put(0x0394 + slot, 0)
        cpu.put(0x03C5 + slot, 0)
        cpu.put(0x0380 + slot, 0)
        cpu.put(0x03DB + slot, switch_count)
        cpu.put(0x03E4 + slot, switch_tile)
        cpu.put(0x029E + slot, elev)
        cpu.put(0x0C04 + slot, local_x & 0xFF)
        cpu.put(0x0C18 + slot, (local_x >> 8) & 0x01)
        cpu.put(0x0BFA + slot, local_y & 0xFF)
        cpu.put(0x0C0E + slot, (local_y >> 8) & 0x01)

    def _call_room_load_restore(self, cpu: pb1.FullRomCpu, *, y_reg: int = 0) -> None:
        # Simulate execution entering at $01:BD01 (M=16, X=16, $00=$5858).
        addr = self.labels["Oracle_ShipC3_RoomLoadRestore"]
        bank = (addr >> 16) & 0xFF
        cpu.word(0x0000, 0x5858)
        c = cpu.cpu
        c.mf = False
        c.xf = False
        c.c = False
        c.dp = 0x0000
        c.db = 0x00
        c.sp = 0x01FF
        c.a = 0x0000
        c.x = 0x0000
        c.y = y_reg
        c.k = bank
        c.pc = addr & 0xFFFF
        # ShipC3_RoomLoadRestore JMLs to $01BD06 or $01BD2B inside RoomDraw_DrawAllObjects
        # which runs until RTS ($01BD2A or $01BDA0). Trap the RTS by making $01BD06/$01BD2B
        # return via a sentinel pushed onto stack ONLY up to the target JML? Wait: instead
        # place a temporary 1-instruction sentinel on the target JML? Even cleaner: stop
        # when PC reaches $01BD06 or $01BD2B!
        stop_pcs = {0x01BD06, 0x01BD2B}
        for _ in range(10000):
            pc24 = (c.k << 16) | c.pc
            if pc24 in stop_pcs:
                return
            cpu.lib.cpu_runOpcode(cpu.ptr)
        raise AssertionError("ShipC3_RoomLoadRestore exceeded step budget")

    def test_bank62_high_half_and_bank2b_zero_delta_and_tag24_preserved(self):
        for sym in (
            "Oracle_ShipC3_FrameTick",
            "Oracle_ShipC3_RoomLoadRestore",
            "Oracle_ShipC3_ChestLookup",
            "Oracle_ShipC3_End",
        ):
            addr = self.labels.get(sym)
            self.assertIsNotNone(addr, f"Missing symbol {sym}")
            self.assertGreaterEqual(addr, 0x62C000, f"{sym} below $62C000: ${addr:06X}")
            self.assertLessEqual(addr, 0x630000, f"{sym} above $62FFFF: ${addr:06X}")

        m = pb1.re.search(r"Bank2B Free Space:\s*(\d+)\s+bytes", self.build_stdout)
        self.assertIsNotNone(m, self.build_stdout)
        self.assertEqual(int(m.group(1)), 516, "Bank $2B byte budget changed")

        for tool in ("check_zscream_overlap.py", "check_org_overlap.py"):
            res = subprocess.run(
                [sys.executable, str(ROOT / "Scripts" / "Build" / tool), "--symbols", str(self.sym_path)],
                cwd=str(ROOT),
                capture_output=True,
                text=True,
            )
            self.assertEqual(res.returncode, 0, f"{tool} failed:\n{res.stdout}\n{res.stderr}")

        # Verify RoomTag_SomariaSocketDoor ($01CC89) and tag $24 vector ($01C2C5) intact.
        p_vec = pb1.snes_to_pc(0x01C27D + 0x24 * 2) if hasattr(pb1, "snes_to_pc") else (0x01 * 0x8000 + (0xC2C5 - 0x8000))
        self.assertEqual(self.rom_bytes[p_vec] | (self.rom_bytes[p_vec + 1] << 8), 0xCC89)
        p_door = 0x01 * 0x8000 + (0xCC89 - 0x8000)
        self.assertEqual(self.rom_bytes[p_door], 0x5C)  # JML

    def test_anti_spoof_negative_controls_do_not_reveal_chest(self):
        cases = [
            ("link_on_plate_without_somaria", dict(ancilla_id=0x00, pressure=0)),
            ("follower_or_wrong_ancilla_id", dict(ancilla_id=0x2D, pressure=1)),
            ("block_currently_carried", dict(hold=0x80)),
            ("block_elevated_in_air", dict(elev=8)),
            ("transit_line_room_flag_set", dict(transit=1)),
            ("incomplete_switch_corners", dict(switch_count=3)),
            ("wrong_switch_tiletype_star_3B", dict(switch_tile=0x3B)),
            ("off_plate_coordinates", dict(local_x=320, local_y=320)),
        ]
        for label, kwargs in cases:
            with self.subTest(case=label):
                cpu = self._make_cpu()
                self._write_plate_tiles(cpu, 0x24)
                self._setup_c3_somaria_block(cpu, **kwargs)
                cpu.put(0x04C7, 0x01)
                cpu.call(0x01C2FD, m8=True, x8=True)
                self.assertEqual(cpu.get(0x7EF44C), 0x00, label)
                self.assertEqual(cpu.get16(0x0496), 0x0000, label)
                self.assertEqual(cpu.get(0x7F2454), 0x00, label)

        # Missing $24 plate at (15, 16)
        with self.subTest(case="plate_tiles_not_24"):
            cpu = self._make_cpu()
            self._write_plate_tiles(cpu, 0x00)
            self._setup_c3_somaria_block(cpu)
            cpu.call(0x01C2FD, m8=True, x8=True)
            self.assertEqual(cpu.get(0x7EF44C), 0x00)

        # Qualifying Somaria block in non-$C3 room ($B3)
        with self.subTest(case="wrong_room_B3"):
            cpu = self._make_cpu()
            self._write_plate_tiles(cpu, 0x24)
            self._setup_c3_somaria_block(cpu)
            cpu.word(0x00A0, 0x00B3)
            cpu.call(0x01C2FD, m8=True, x8=True)
            self.assertEqual(cpu.get(0x7EF44C), 0x00)

        # Non-zero room high byte ($01C3)
        with self.subTest(case="wrong_room_01C3"):
            cpu = self._make_cpu()
            self._write_plate_tiles(cpu, 0x24)
            self._setup_c3_somaria_block(cpu)
            cpu.word(0x00A0, 0x01C3)
            cpu.call(0x01C2FD, m8=True, x8=True)
            self.assertEqual(cpu.get(0x7EF44C), 0x00)

    def test_real_somaria_switch_reveals_persists_and_awards_boss_key(self):
        cpu = self._make_cpu()
        self._write_plate_tiles(cpu, 0x24)
        # Position Ancilla2C at Tile8 (15,16) center (128, 136) inside screen bounds ($E2=0, $E8=0).
        cpu.put(0x001B, 1)
        cpu.word(0x00A0, 0x00C3)
        cpu.word(0x00E2, 0x0000)
        cpu.word(0x00E8, 0x0000)
        slot = 0
        cpu.put(0x0C4A + slot, 0x2C)
        cpu.put(0x0C04 + slot, 128)
        cpu.put(0x0C18 + slot, 0)
        cpu.put(0x0BFA + slot, 136)
        cpu.put(0x0C0E + slot, 0)

        # Call real vanilla SomariaBlock_CheckForSwitch ($08E75C) via Bank $08 RTS/RTL trampoline!
        # Find an RTL in bank $08 ($08CC59 or scan for 0x6B in bank $08).
        b08_lo = 0x08 * 0x8000
        rtl08_off = self.rom_bytes[b08_lo : b08_lo + 0x8000].index(0x6B)
        rtl08_addr = 0x088000 + rtl08_off
        c = cpu.cpu
        c.mf = True
        c.xf = True
        c.dp = 0x0000
        c.db = 0x08
        c.sp = 0x01FF
        c.x = slot
        cpu.put(0x01FF, 0x08)
        cpu.put(0x01FE, 0x6F)
        cpu.put(0x01FD, 0xFF)
        cpu.put(0x01FC, ((rtl08_addr - 1) >> 8) & 0xFF)
        cpu.put(0x01FB, (rtl08_addr - 1) & 0xFF)
        c.sp = 0x01FA
        c.k = 0x08
        c.pc = 0xE75C
        for _ in range(20000):
            if ((c.k << 16) | c.pc) == 0x087000:
                break
            cpu.lib.cpu_runOpcode(cpu.ptr)
        else:
            raise AssertionError("SomariaBlock_CheckForSwitch did not return")

        self.assertFalse(c.c, "SomariaBlock_CheckForSwitch should clear C on all 4 $24 corners")
        self.assertEqual(cpu.get(0x03DB + slot), 4)
        self.assertEqual(cpu.get(0x03E4 + slot), 0x24)

        # Vanilla Ancilla2C increments $0646 when SomariaBlock_CheckForSwitch returns C=0.
        cpu.put(0x0646, 1)
        cpu.put(0x04C7, 0)

        # Run real Underworld_HandleRoomTags ($01C2FD) -> ShipC3_FrameTick -> RoomTag_OperateChestReveal.
        cpu.call(0x01C2FD, m8=True, x8=True, db=0x00)
        self.assertEqual(cpu.get(0x7EF44C), 0x01)
        self.assertEqual(cpu.get16(0x0496), 0x0002)
        self.assertEqual(cpu.get16(0x06E0), 0x08A8)
        self.assertEqual(cpu.get16(0x7F2454), 0x5858)
        self.assertEqual(cpu.get16(0x7F2494), 0x5858)
        self.assertEqual(cpu.get16(0x7E28A8), 0x19E1)
        self.assertEqual(cpu.get16(0x7E2928), 0x19F1)
        self.assertEqual(cpu.get16(0x7E28AA), 0x59E1)
        self.assertEqual(cpu.get16(0x7E292A), 0x59F1)
        self.assertEqual(cpu.get(0x012F), 0x1A)
        self.assertEqual(cpu.get(0x0014), 1)
        self.assertEqual(cpu.get16(0x1000), 0x0018)

        # Simulate leaving $C3 and re-entering WITHOUT a Somaria block (WRAM reset, SRAM kept).
        saved_flag = cpu.get(0x7EF44C)
        cpu.clear_ram()
        cpu.put(0x7EF44C, saved_flag)
        cpu.put(0x001B, 1)
        cpu.word(0x00A0, 0x00C3)
        self._call_room_load_restore(cpu, y_reg=0)
        self.assertEqual(cpu.get16(0x0496), 0x0002)
        self.assertEqual(cpu.get16(0x06E0), 0x08A8)
        self.assertEqual(cpu.get16(0x7F2454), 0x5858)
        self.assertEqual(cpu.get16(0x7F2494), 0x5858)
        self.assertEqual(cpu.get16(0x7E28A8), 0x19E1)

        # Open chest via vanilla OpenChestForItem ($01EB66) -> ShipC3_ChestLookup -> .small_chest.
        cpu.word(0x1000, 0x0000)
        cpu.put(0x012F, 0x00)
        cpu.call(0x01EB66, a=0x58, m8=True, x8=True, db=0x00)
        self.assertTrue(cpu.cpu.c, "OpenChestForItem must return Carry=1 when opening $C3 chest")
        self.assertEqual(cpu.get(0x000C), 0x17, "Expected Piece of Heart ($17) item receipt (Big Key is the $A2 drop)")
        self.assertEqual(cpu.get16(0x0402) & 0x0100, 0x0100)
        self.assertEqual(cpu.get16(0x7EF186) & 0x0010, 0x0010)
        self.assertEqual(cpu.get16(0x7F2454), 0x2727)
        self.assertEqual(cpu.get16(0x7F2494), 0x2727)
        self.assertEqual(cpu.get16(0x7E28A8), 0x19E2)

        # Save-reload simulation: clear WRAM, restore $0402 from $7EF186, reload $C3.
        sram_c3 = cpu.get16(0x7EF186)
        cpu.clear_ram()
        cpu.put(0x7EF44C, saved_flag)
        cpu.word(0x7EF186, sram_c3)
        cpu.word(0x0402, (sram_c3 & 0x0FF0) << 4)
        cpu.put(0x001B, 1)
        cpu.word(0x00A0, 0x00C3)
        self._call_room_load_restore(cpu, y_reg=0)
        self.assertEqual(cpu.get16(0x06E0), 0x0000)
        self.assertEqual(cpu.get16(0x7F2454), 0x2727)
        self.assertEqual(cpu.get16(0x7E28A8), 0x19E2)

        # Placing another Somaria block later must NEVER un-open the chest.
        self._write_plate_tiles(cpu, 0x24)
        self._setup_c3_somaria_block(cpu)
        cpu.call(0x01C2FD, m8=True, x8=True, db=0x00)
        self.assertEqual(cpu.get16(0x7E28A8), 0x19E2)
        self.assertEqual(cpu.get16(0x7F2454), 0x2727)

    def test_somaria_tag24_shutter_room_remains_independent(self):
        cpu = self._make_cpu()
        self._setup_c3_somaria_block(cpu, switch_tile=0x24)
        cpu.word(0x00A0, 0x00B3)
        cpu.put(0x00AE, 0x24)
        cpu.word(0x0468, 0x0001)
        cpu.call(0x01C2FD, m8=True, x8=True, db=0x00)
        self.assertEqual(cpu.get16(0x0468), 0x0000, "Tag $24 shutter should still open")
        self.assertEqual(cpu.get(0x7EF44C), 0x00, "$C3 latch must not set in room $B3")

    def test_deck_stager_dry_run_and_stage_dir_contract(self):
        self.assertTrue(RECIPE.is_file())
        with tempfile.TemporaryDirectory(prefix="oos-c3-stage-") as td:
            tpath = Path(td)
            ro_copy = tpath / "authoring_ro.sfc"
            shutil.copyfile(self.base_rom, ro_copy)
            ro_copy.chmod(0o444)
            ro_sha = hashlib.sha256(ro_copy.read_bytes()).hexdigest()

            # Protected destination guard
            for bad in (tpath / "Roms", tpath / "DevBuilds", tpath / "Test.yazeproj"):
                r_bad = subprocess.run(
                    [
                        sys.executable,
                        str(STAGER),
                        "--rom",
                        str(ro_copy),
                        "--manifest",
                        str(self.manifest_path),
                        "--z3ed",
                        self.z3ed,
                        "--stage-dir",
                        str(bad),
                    ],
                    capture_output=True,
                    text=True,
                )
                self.assertNotEqual(r_bad.returncode, 0, bad)

            # Dry-run on read-only copy
            r_dry = subprocess.run(
                [
                    sys.executable,
                    str(STAGER),
                    "--rom",
                    str(ro_copy),
                    "--manifest",
                    str(self.manifest_path),
                    "--z3ed",
                    self.z3ed,
                    "--dry-run",
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            doc_dry = json.loads(r_dry.stdout)
            self.assertEqual(hashlib.sha256(ro_copy.read_bytes()).hexdigest(), ro_sha)
            self.assertEqual(doc_dry["plate_tiletypes_upper"], [["0x24", "0x24"], ["0x24", "0x24"]])
            self.assertEqual(doc_dry["chest_preimage_upper"], [["0x00", "0x00"], ["0x00", "0x00"]])
            self.assertEqual(doc_dry["removed_tentacles"], 4)
            self.assertEqual(doc_dry["sheet07_repaired_tiles"], ["0x12", "0x13", "0x2B", "0x3B"])

            # Stage to private directory + idempotent re-run
            stage_out = tpath / "private_stage"
            r_stage = subprocess.run(
                [
                    sys.executable,
                    str(STAGER),
                    "--rom",
                    str(ro_copy),
                    "--manifest",
                    str(self.manifest_path),
                    "--z3ed",
                    self.z3ed,
                    "--stage-dir",
                    str(stage_out),
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            staged_rom = stage_out / "ship-c3-somaria-deck.sfc"
            self.assertTrue(staged_rom.is_file())
            self.assertFalse(list(stage_out.glob("*_backup_*")))
            doc_stage = json.loads(r_stage.stdout)
            self.assertEqual(doc_stage["sha256"], hashlib.sha256(staged_rom.read_bytes()).hexdigest())
            self.assertEqual(doc_stage["sha256"], doc_dry["sha256"])

            # Idempotency check against already-staged ROM
            r_idem = subprocess.run(
                [
                    sys.executable,
                    str(STAGER),
                    "--rom",
                    str(staged_rom),
                    "--manifest",
                    str(self.manifest_path),
                    "--z3ed",
                    self.z3ed,
                    "--dry-run",
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            doc_idem = json.loads(r_idem.stdout)
            self.assertEqual(doc_idem["sha256"], doc_stage["sha256"])
            self.assertEqual(doc_idem["removed_tentacles"], 0)
            self.assertEqual(doc_idem["sheet07_repaired_tiles"], [])


if __name__ == "__main__":
    unittest.main()

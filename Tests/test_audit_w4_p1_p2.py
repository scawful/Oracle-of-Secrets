#!/usr/bin/env python3
"""Wave 4 Lane 4C verification suite covering remaining Shard 1/2/3 P1 & P2 fixes.

Runs exclusively against disposable TemporaryDirectory copies of `Roms/oos168.sfc`
and LakeSNES C CPU emulation (all CPU metrics are `lakesnes-indicative pending
Mesen confirmation`). Zero writes to live `.yazeproj/`, `Roms/`, `DevBuilds/`,
or main checkout.
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TESTS_DIR = Path(__file__).resolve().parent
PROPOSALS_DIR = ROOT / "Scripts" / "Proposals"
for _p in (ROOT, TESTS_DIR, PROPOSALS_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import apply_graveyard_k1_kalyxo_20261121 as p_grave  # noqa: E402
import apply_post_b1_missing_items as p_missing  # noqa: E402
import apply_special_ow_beta_fixes as p_owbeta  # noqa: E402
import stage_audit_p1_sprite_placements as p_stage  # noqa: E402
from test_post_b1_progression_and_fixes import (  # noqa: E402
    FullRomCpu,
    find_asar,
    find_base_rom_readonly,
    find_z3ed,
    get_lakesnes_lib,
    parse_wla_symbols,
)
import test_oosx_stage_a_expansion as oosx_t  # noqa: E402
from bank_budgets import BANK2B_FREE_FLOOR  # noqa: E402

# Shared engine & project addresses (from Core/symbols.asm & Core/sram.asm)
INDOORS = 0x001B
LINK_DIR = 0x002F
LINK_FORM_STATE = 0x005D
OW_AREA = 0x008A
OAM_BUF_PTR = 0x0090
OAM_EXT_PTR = 0x0092
ROOM_LO = 0x00A0
ROOM_HI = 0x00A1
JOY1_PRESS = 0x00F6
CARRY_STATE = 0x0308
DUNGEON_ID = 0x040C
DUNGEON_ROOM_HI_BLOCK = 0x040D

SPR_Y = 0x0D00
SPR_X = 0x0D10
SPR_YH = 0x0D20
SPR_XH = 0x0D30
SPR_ACTION = 0x0D80
SPR_FRAME = 0x0D90
SPR_MISC_A = 0x0DA0
SPR_STATE = 0x0DD0
SPR_TIMER_A = 0x0DF0
SPR_TYPE = 0x0E20
SPR_SUBTYPE = 0x0E30
SPR_NBR_OAM = 0x0E40
SPR_FLOOR = 0x0F20

SLOT1_ACTIVE_OWNER = 0x7E022C
SLOT1_STAGE = 0x7E022D
NMI_BUDGET_REM = 0x7E0230
TIME_HOURS = 0x7EE000
TIME_MINUTES = 0x7EE001
TIME_MAP_SAVED_H = 0x7EC9DB
TIME_MAP_SAVED_M = 0x7EC9DC
CANARY_F900 = 0x7EF900
CANARY_F901 = 0x7EF901

TRAVEL_SPOTS_VISITED = 0x7EF3C8
KORL_MOUNTED = 0x7FF3D4
FARORE_SWAP_ACTIVE = 0x7F5F6F
FARORE_PARTNER_READY = 0x7F5F70
WOLFOS_VRAM_STATE = 0x7F5F22
WOLFOS_LAST_AREA = 0x7F5F23
WOLFOS_LAST_IND = 0x7F5F24
KOROK_VRAM_STATE = 0x7F57D2
NMI_CUSTOM_DMA_USED = 0x7F57D1
DEKU_BABA_VRAM_STATE = 0x7F57F2
DEKU_LEAF_VRAM_STATE = 0x7F57F5
MAGIC_BEAN_BLOCK_SLOT = 0x7ECC87

# Vanilla Bank $05/$06/$0D/$1D JSL hooks for deterministic sprite tests
ADDR_SPRITE_DRAW_WATER_RIPPLE = 0x059FFA
ADDR_SPRITE_DRAW_SHADOW = 0x06DC54
ADDR_SPRITE_CHECK_ACTIVE = 0x06E400
ADDR_SPRITE_PREP_OAM_COORD = 0x06E416
ADDR_SPRITE_IS_TO_RIGHT = 0x06EACD
ADDR_SPRITE_IS_BELOW = 0x06EAE4
ADDR_SPRITE_OAM_ALLOC = 0x06F864
ADDR_OAM_ALLOC_REGION_A = 0x0DBA80
ADDR_SPRITE_SPAWN_DYN = 0x1DF65D


def lorom_pc(snes_addr: int) -> int:
    return ((snes_addr >> 16) & 0x7F) * 0x8000 + (snes_addr & 0x7FFF)


class AuditRomCpu(FullRomCpu):
    """FullRomCpu subclass recording hardware I/O writes ($2100-$21FF, $4200-$43FF)."""

    def __init__(self, lib, rom: bytes, labels: dict[str, int]):
        self.io_writes: list[tuple[int, int]] = []
        super().__init__(lib, rom, labels)

    def clear_ram(self) -> None:
        super().clear_ram()
        self.io_writes.clear()

    def _write(self, addr: int, val: int) -> None:
        off = self.ram_offset(addr)
        if off is not None:
            self.ram[off] = val & 0xFF
            return
        if self.is_hw_reg(addr):
            self.io_writes.append((addr & 0xFFFF, val & 0xFF))
            return
        self.bad_writes.append((addr, val & 0xFF))


class AuditW4P1P2Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.asar = find_asar()
        cls.z3ed = find_z3ed()
        cls.base_rom = find_base_rom_readonly()
        cls.lib = get_lakesnes_lib()
        if not cls.asar or not cls.z3ed or cls.base_rom is None or cls.lib is None:
            raise unittest.SkipTest("asar, z3ed, Roms/oos168.sfc, or LakeSNES C CPU unavailable")

        cls._tmp = tempfile.TemporaryDirectory(prefix="oos-audit-w4-")
        tdir = Path(cls._tmp.name)
        cls.rom_path = tdir / "oos168_audit.sfc"
        cls.sym_path = tdir / "oos168_audit.sym"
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
            shutil.copy2(ROOT / "Dungeons" / "d4_water_control.asm", shadow / "Dungeons" / "d4_water_control.asm")
            (shadow / "Dungeons" / "generated").mkdir()
            for p in (ROOT / "Dungeons" / "generated").iterdir():
                if p.name in ("d4_water", "water_gate_runtime_tables.asm"):
                    continue
                (shadow / "Dungeons" / "generated" / p.name).symlink_to(p)
            (shadow / ".cache").mkdir()

            cls.rom_path = tdir / "oos168_audit.sfc"
            cls.sym_path = tdir / "oos168_audit.sym"
            shutil.copyfile(cls.base_rom, cls.rom_path)

            subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "Scripts" / "Build" / "lyra_native_loaders.py"),
                    "--rom", str(cls.rom_path),
                    "--constants", str(shadow / ".cache" / "special_overworld_reader_constants.asm"),
                    "--build-cache", str(shadow / ".cache"),
                    "--z3ed", cls.z3ed,
                ],
                check=True, capture_output=True, text=True,
            )
            subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "Scripts" / "Rooms" / "d4_water_rooms.py"),
                    "--derive-saved",
                    "--root", str(shadow),
                    "--source", str(cls.rom_path),
                    "--output", str(shadow / "Dungeons" / "generated"),
                    "--z3ed", cls.z3ed,
                ],
                check=True, capture_output=True, text=True,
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
                cwd=str(shadow), capture_output=True, text=True,
            )
            assert res.returncode == 0, f"asar build failed:\n{res.stdout}\n{res.stderr}"
            cls.build_stdout = res.stdout
        cls.rom_bytes = cls.rom_path.read_bytes()
        cls.labels = parse_wla_symbols(cls.sym_path)

    @classmethod
    def tearDownClass(cls) -> None:
        if getattr(cls, "_tmp", None) is not None:
            cls._tmp.cleanup()

    def _cpu(self) -> AuditRomCpu:
        c = AuditRomCpu(self.lib, self.rom_bytes, self.labels)
        self.addCleanup(c.close)
        return c

    def _sym(self, name: str) -> int:
        cand = self.labels.get(f"Oracle_{name}")
        return cand if cand is not None else self.labels[name]

    # ------------------------------------------------------------------
    # Shard 2: SH2-F1, SH2-F6, SH2-F7, SH2-F8, SH2-F9
    # ------------------------------------------------------------------

    def test_sh2_f1_farore_d8_lifecycle_and_safe_detransform(self) -> None:
        """lakesnes-indicative pending Mesen confirmation."""
        c = self._cpu()
        # 1. Outside D8 (OW $00), FaroreSwap_PartnerReady MUST be cleared on FrameTick.
        c.put(0x0010, 0x09)
        c.put(INDOORS, 0x00)
        c.put(FARORE_PARTNER_READY, 0x01)
        c.put(FARORE_SWAP_ACTIVE, 0x00)
        c.call("FaroreSwap_FrameTick", long_call=True)
        self.assertEqual(c.get(FARORE_PARTNER_READY), 0x00)

        # 2. Indoors non-D8 ($040C = $02 D4), FaroreSwap_PartnerReady MUST also be cleared.
        c.clear_ram()
        c.put(0x0010, 0x07)
        c.put(INDOORS, 0x01)
        c.put(DUNGEON_ID, 0x02)
        c.put(FARORE_PARTNER_READY, 0x01)
        c.call("FaroreSwap_FrameTick", long_call=True)
        self.assertEqual(c.get(FARORE_PARTNER_READY), 0x00)

        # 3. Inside D8 ($10=7, $1B=1, $040D=0, $040C=$04), carrying pot ($0308=1) or hurt ($5D=$04)
        #    keeps FaroreSwap_Active == 1 (no forced scene exit detransform).
        c.clear_ram()
        c.put(0x0010, 0x07)
        c.put(INDOORS, 0x01)
        c.put(ROOM_LO, 0x89)
        c.put(DUNGEON_ID, 0x04)
        c.put(DUNGEON_ROOM_HI_BLOCK, 0x00)
        c.word(0x7F5F78, 0x0089)  # FaroreSwap_AnchorRoom
        c.put(FARORE_PARTNER_READY, 0x01)
        c.put(FARORE_SWAP_ACTIVE, 0x01)
        c.put(0x02B2, 0x0A)  # !FaroreSwap_MaskId = $0A
        c.put(0x02E0, 0x00)
        c.put(CARRY_STATE, 0x01)
        c.put(LINK_FORM_STATE, 0x04)
        c.call("FaroreSwap_FrameTick", long_call=True)
        self.assertEqual(c.get(FARORE_PARTNER_READY), 0x01)
        self.assertEqual(c.get(FARORE_SWAP_ACTIVE), 0x01)

    def test_sh2_f6_gameover_clears_korl_and_farore(self) -> None:
        """lakesnes-indicative pending Mesen confirmation."""
        c = self._cpu()
        c.word(0x7FF3E2, 0x4B4C)  # KORL_Marker = !KORL_MagicMarker ('KL')
        c.put(KORL_MOUNTED, 0x01)
        c.put(FARORE_SWAP_ACTIVE, 0x01)
        c.put(FARORE_PARTNER_READY, 0x01)
        c.put(0x02B2, 0x01)
        c.call("ForceResetMask_GameOver", long_call=True)
        self.assertEqual(c.get(KORL_MOUNTED), 0x00)
        self.assertEqual(c.get(FARORE_SWAP_ACTIVE), 0x00)
        self.assertEqual(c.get(FARORE_PARTNER_READY), 0x00)

    def test_sh2_f7_boat_gfx_guarded_indoors(self) -> None:
        """lakesnes-indicative pending Mesen confirmation."""
        c = self._cpu()
        c.put(INDOORS, 0x01)
        c.put(OW_AREA, 0x38)
        c.call("CheckForChangeGraphicsNormalLoadBoat", long_call=True)
        dma_writes = [reg for reg, _ in c.io_writes if reg == 0x420B]
        self.assertEqual(dma_writes, [], "Boat VRAM DMA must NOT run when $1B != 0 even if $8A == $38")

    def test_sh2_f8_dungeon_map_colors_dealiased_from_sram_mirror(self) -> None:
        """lakesnes-indicative pending Mesen confirmation."""
        c = self._cpu()
        # Stub vanilla Overworld/Dungeon map color helpers called inside FixDungeonMapColors/Restore.
        c.add_rtl_stub(0x00894D, "Overworld_SetPalettes")
        c.add_rtl_stub(0x0AF00B, "UnderworldMap_RecoverGFX_Cont")
        c.add_rtl_stub(0x0AF0B2, "UnderworldMap_RecoverGFX_Exit")
        c.add_rtl_stub(0x0AF0D2, "UnderworldMap_RecoverGFX_Misc")

        c.put(TIME_HOURS, 0x14)
        c.put(TIME_MINUTES, 0x2D)
        c.put(CANARY_F900, 0xAA)
        c.put(CANARY_F901, 0x55)
        c.call("FixDungeonMapColors", long_call=True)
        self.assertEqual(c.get(TIME_MAP_SAVED_H), 0x14)
        self.assertEqual(c.get(TIME_MAP_SAVED_M), 0x2D)
        self.assertEqual(c.get(CANARY_F900), 0xAA)
        self.assertEqual(c.get(CANARY_F901), 0x55)
        self.assertEqual(c.get(TIME_HOURS), 0x08)
        self.assertEqual(c.get(TIME_MINUTES), 0x00)

        c.call("RestoreTimeForDungeonMap", long_call=True)
        self.assertEqual(c.get(TIME_HOURS), 0x14)
        self.assertEqual(c.get(TIME_MINUTES), 0x2D)
        self.assertEqual(c.get(CANARY_F900), 0xAA)
        self.assertEqual(c.get(CANARY_F901), 0x55)

    def test_sh2_f9_bank5f_headroom_and_bank2b_zero_delta(self) -> None:
        m2b = re.search(r"Bank2B Free Space:\s*(\d+)\s+bytes", self.build_stdout)
        self.assertIsNotNone(m2b, self.build_stdout)
        # Growth tripwire, not the ceiling (all_items.asm asserts the hard limits).
        # Rebaselined 516 -> 491 on master feacf6bc1 (2026-12-15): 506 before
        # ab8202ba8 (b102 Discord ports + Zora bird pin, -66 B), +51 B from the
        # Goldstar fix 90104dda7. Rebaseline only with the consuming commit named.
        self.assertGreaterEqual(int(m2b.group(1)), BANK2B_FREE_FLOOR, "Bank $2B headroom shrank below shared floor")

        m5f = re.search(r"Bank5F Transition Code End:\s*([0-9A-Fa-f]+)\s*\((\d+)\s+B free\)", self.build_stdout)
        self.assertIsNotNone(m5f, self.build_stdout)
        pc_val = int(m5f.group(1), 16)
        free_val = int(m5f.group(2))
        self.assertEqual(free_val, 0x5FFFFF - pc_val, "SH2-F9 Bank5F print must measure vs $5FFFFF")

    # ------------------------------------------------------------------
    # Shard 3: S3-03..S3-09
    # ------------------------------------------------------------------

    def test_s3_03_abyss_gbc_room_010b_allows_lw_a1(self) -> None:
        """lakesnes-indicative pending Mesen confirmation."""
        c = self._cpu()
        c.put(INDOORS, 0x01)
        c.put(ROOM_LO, 0x0B)
        c.put(ROOM_HI, 0x01)
        addr = self.labels.get("Oracle_AbyssGbc_GetStyle") or self.labels["AbyssGbc_GetStyle"]
        c.call(addr, long_call=False, db=(addr >> 16))
        self.assertEqual(c.cpu.a & 0xFF, 0x85, "Room $010B with $A1=$01 must select d4_zora_dark ($85)")

    def test_s3_04_crescent_thieves_rod_and_tunic_mask(self) -> None:
        """lakesnes-indicative pending Mesen confirmation."""
        c = self._cpu()
        c.add_rtl_stub(0x00D2C8, "DecompressSwordGfx")
        c.add_rtl_stub(0x00D308, "DecompressShieldGfx")
        c.add_rtl_stub(0x1BED03, "PalettesLoadSword")
        c.add_rtl_stub(self.labels.get("Oracle_SwordSlots_Sync") or self.labels["SwordSlots_Sync"], "SwordSlots_Sync")

        c.put(0x020B, 0x00)
        c.put(0x0016, 0x02)
        ref_addr = self.labels.get("Oracle_CrescentThieves_RefreshVisuals") or self.labels["CrescentThieves_RefreshVisuals"]
        c.call(ref_addr, long_call=False, db=(ref_addr >> 16))
        self.assertEqual(c.get(0x020B), 0x00, "$020B must remain 0 so Fire/Ice Rods are never locked out")
        self.assertEqual(c.get(0x0016), 0x03)

        # CaptureAndStrip must preserve !SwordSlot_TunicMask ($38) + !SwordSlot_Initialized ($80)
        c.clear_ram()
        c.put(0x7EF359, 0x03)  # Sword
        c.put(0x7EF35A, 0x02)  # Shield
        c.put(0x7EF3BD, 0x80 | 0x20 | 0x08 | 0x05)  # Init + Tunic bits ($28) + story bits
        c.call("CrescentThieves_CaptureAndStrip", long_call=True)
        self.assertTrue(c.cpu.c)
        self.assertEqual(c.get(0x7EF3BD) & 0xB8, 0x80 | 0x20 | 0x08, "Tunic mask $38 + Init $80 must survive strip")
        self.assertEqual(c.get(0x7EF3BD) & 0x07, 0x00, "Blade bits cleared on strip")

    def test_s3_05_exit77_proposals_reconciled(self) -> None:
        active_pcs = {e[1] for e in p_owbeta.DIRECT_BYTE_EDITS}
        active_names = {e[0] for e in p_owbeta.DIRECT_BYTE_EDITS}
        self.assertNotIn("edge004-exit-4d-py", active_names)
        self.assertNotIn(0x0160EB, active_pcs, "0x0160EB must not conflict in apply_special_ow_beta_fixes")
        owbeta_src = (ROOT / "Scripts/Proposals/apply_special_ow_beta_fixes.py").read_text(encoding="utf-8")
        self.assertIn("edge004-exit-4d-py retired", owbeta_src)

        # Graveyard proposal accepts both 0x03D8 and canonical 0x03E8 at Exit #77 (PC 0x0160EB)
        grave_src = (ROOT / "Scripts/Proposals/apply_graveyard_k1_kalyxo_20261121.py").read_text(encoding="utf-8")
        self.assertIn("exit77_py not in (0x03D8, 0x03E8)", grave_src)
        self.assertTrue(hasattr(p_grave, "_apply_bundle_c_kalyxo_polish"))

    @unittest.skip(
        "Frozen legacy Python stager (AGENTS.md rule 1): written for the Nov 22 rev3/4 base; "
        "Roms/oos168.sfc is OOSOW192 rev5 since 2026-12-06 (see 08074c2d0). Not run by the "
        "build; not to be extended."
    )
    def test_s3_06_post_b1_missing_items_dynamic_chest_resolution(self) -> None:
        # 1. Protected path refusal (rc=3)
        rc = p_missing.main(["--rom", str(self.base_rom), "--stage-dir", str(ROOT / "Roms")])
        self.assertEqual(rc, 3)

        # 2. Compacted & uncompacted chest table resolution (base copy patched to expected bottle-2 0x41)
        with tempfile.TemporaryDirectory(prefix="oos-s306-") as td:
            tpath = Path(td)
            ro_copy = tpath / "ro_base.sfc"
            shutil.copyfile(self.base_rom, ro_copy)
            raw = bytearray(ro_copy.read_bytes())
            # Seed Mountain Cave chest[79] with bottle-2 preimage 0x41 (as on .yazeproj/rom)
            raw[p_missing.CHEST_TABLE_PC + 79 * 3 : p_missing.CHEST_TABLE_PC + 80 * 3] = bytes((0xE8, 0x00, 0x41))

            # Uncompacted baseline dry-run
            res_uncomp = p_missing.plan_and_apply(bytearray(raw))
            self.assertEqual(p_missing.resolve_chest_record_count(raw), 168)
            self.assertGreaterEqual(len(res_uncomp), len(p_missing.CHEST_PATCHES))

            # Construct synthetic compacted 165-record chest table + direct operand patch
            table_pc = p_missing.CHEST_TABLE_PC
            recs = [bytes(raw[table_pc + i * 3 : table_pc + (i + 1) * 3]) for i in range(168)]
            compacted = [r for r in recs if r != bytes((0x00, 0x00, 0x00))]
            while len(compacted) > 165:
                compacted.pop(10)
            # Clear slots 12 & 40 and move red-boomerang (D8,00,41) & bottle-2 (E8,00,41)
            # to new dynamic slots 12 & 40 inside the compacted 165-record table.
            compacted = [bytes((0xFF, 0x00, 0x00)) if r[:2] in (bytes((0xD8, 0x00)), bytes((0xE8, 0x00))) else r for r in compacted]
            compacted[12] = bytes((0xD8, 0x00, 0x41))
            compacted[40] = bytes((0xE8, 0x00, 0x41))
            for i, rec in enumerate(compacted):
                raw[table_pc + i * 3 : table_pc + (i + 1) * 3] = rec
            raw[p_missing.CHEST_SIZE_OPERAND_PC - 1] = 0xE0  # CPX.w #...
            struct.pack_into("<H", raw, p_missing.CHEST_SIZE_OPERAND_PC, 165 * 3)

            self.assertEqual(p_missing.resolve_chest_record_count(raw), 165)
            comp_rom = tpath / "compacted.sfc"
            comp_rom.write_bytes(raw)
            out_dir = tpath / "staged"
            rc_stage = p_missing.main(["--rom", str(comp_rom), "--stage-dir", str(out_dir)])
            self.assertEqual(rc_stage, 0)
            res_comp = p_missing.plan_and_apply(bytearray(raw))
            by_name = {c["name"]: c for c in res_comp}
            self.assertEqual(by_name["red-boomerang-d6-rm00d8"]["pc_offset"], f"0x{table_pc + 12 * 3 + 2:06X}")
            self.assertEqual(by_name["bottle-2-mountain-cave-rm00e8"]["pc_offset"], f"0x{table_pc + 40 * 3 + 2:06X}")

    def test_s3_07_menu_exit_preserves_0305_tmw(self) -> None:
        """lakesnes-indicative pending Mesen confirmation."""
        c = self._cpu()
        c.add_rtl_stub(self._sym("SwordSlots_ExitReload"), "SwordSlots_ExitReload")
        c.add_rtl_stub(self._sym("Supply_ProcessPendingExitAction"), "Supply_ProcessPendingExitAction")
        c.add_rtl_stub(self._sym("MenuMapTravel_ExitAction"), "MenuMapTravel_ExitAction")
        c.add_rtl_stub(0x00D2C8, "DecompressSwordGfx")

        for item_slot in (0x05, 0x10):  # Hookshot & Byrna/Rod
            c.clear_ram()
            c.put(0x0200, 0x0A)
            c.put(0x010C, 0x09)
            c.put(0x0202, item_slot)
            c.put(0x0305, 0xA5)  # TMW / TSW canary right above $0304!
            c.call("Menu_Exit", long_call=False, db=0x2D)
            self.assertEqual(c.get(0x0305), 0xA5, f"Menu_Exit clobbered $0305 on slot {item_slot:#x}!")
            self.assertEqual(c.get(0x020B), 0x00)

    def test_s3_08_goldstar_transfer_leaves_hookshot_buffer_and_gfx_net(self) -> None:
        """lakesnes-indicative pending Mesen confirmation.

        The Goldstar head comes from $7EA180 and the NMI uploader streams the
        handle and chain from ROM, so the transfer no longer copies into the
        Hookshot tile buffer $7E9AC0..$7E9BBF (Dec 12 fix 7c3bac15). Both that
        buffer and GFX_NET ($7E9BC0..) must stay untouched in every direction.
        """
        c = self._cpu()
        art = bytes(range(256))
        for direction in (0x00, 0x02, 0x04, 0x06):
            c.clear_ram()
            for i, value in enumerate(art):
                c.put(0x7E9AC0 + i, value)
            for i in range(32):
                c.put(0x7E9BC0 + i, 0xCC)
            c.put(LINK_DIR, direction)
            c.call("LinkItem_BallChain_GfxTransfer", long_call=True)
            self.assertEqual(bytes(c.ram[0x9AC0:0x9BC0]), art, f"Hookshot buffer overwritten (dir {direction:#x})")
            self.assertEqual(bytes(c.ram[0x9BC0:0x9BE0]), b"\xCC" * 32, f"GFX_NET touched (dir {direction:#x})")

    def test_s3_09_ocarina_error_beeps_restore_bgm_duck(self) -> None:
        """lakesnes-indicative pending Mesen confirmation."""
        c = self._cpu()
        c.put(INDOORS, 0x01)
        c.put(0x7E03F0, 0x80)
        c.put(0x003A, 0x45)
        c.put(0x7E012C, 0xF2)
        c.call("OcarinaEffect_Epona", long_call=True)
        self.assertEqual(c.get(0x7E03F0), 0x00)
        self.assertEqual(c.get(0x003A) & 0x40, 0x00)
        self.assertEqual(c.get(0x7E012C), 0xF3)
        self.assertEqual(c.get(0x7E012E), 0x3C)

        c.clear_ram()
        c.put(INDOORS, 0x01)
        c.put(0x7E03F0, 0x40)
        c.put(0x7E012C, 0x05)
        c.call("OcarinaEffect_Epona", long_call=True)
        self.assertEqual(c.get(0x7E03F0), 0x00)
        self.assertEqual(c.get(0x7E012C), 0x05)

        c.clear_ram()
        c.put(0x030F, 0x03)
        c.put(0x00F4, 0x40)  # Y button newly pressed ($F4 bit 6)
        c.put(0x003A, 0x00)
        c.put(0x0303, 0x14)
        c.put(TRAVEL_SPOTS_VISITED, 0x00)
        c.put(0x7E012C, 0x00)
        c.add_rtl_stub(self._sym("Ocarina_SongLearned_Long"), "SongLearned", lambda x: setattr(x.cpu, "c", True))
        flute_addr = self._sym("LinkItem_NewFlute")
        c.call(flute_addr, long_call=False, db=0x00)
        self.assertEqual(c.get(0x7E03F0), 0x00)
        self.assertEqual(c.get(0x003A) & 0x40, 0x00)
        self.assertEqual(c.get(0x7E012C), 0xF3)
        self.assertEqual(c.get(0x7E012E), 0x3C)

    # ------------------------------------------------------------------
    # Shard 1: P1-1..P1-9 & P2-1..P2-2
    # ------------------------------------------------------------------

    def test_p1_1_oam_clamps_and_offscreen_guards(self) -> None:
        """lakesnes-indicative pending Mesen confirmation."""
        # Source guard for ZoraPrincess !NbrTiles = 11 and BeanVendor !NbrTiles = 06
        zp_txt = (ROOT / "Sprites/NPCs/zora_princess.asm").read_text(encoding="utf-8")
        self.assertRegex(zp_txt, r"!NbrTiles\s*=\s*11\b")
        bv_txt = (ROOT / "Sprites/NPCs/bean_vendor.asm").read_text(encoding="utf-8")
        self.assertRegex(bv_txt, r"!NbrTiles\s*=\s*06\b")

        c = self._cpu()
        # 1. Sprite_Octoboss_Long sets SprNbrOAM == $05 (6 tiles)
        c.add_rtl_stub(ADDR_SPRITE_PREP_OAM_COORD, "PrepOff", lambda f: setattr(f.cpu, "c", True))
        c.add_rtl_stub(ADDR_SPRITE_CHECK_ACTIVE, "ActOff", lambda f: setattr(f.cpu, "c", False))
        c.call("Sprite_Octoboss_Long", long_call=True, x=2)
        self.assertEqual(c.get(SPR_NBR_OAM + 2), 0x05)

        # 2. ZoraPrincess offscreen (Sprite_PrepOamCoord C=1) writes zero OAM
        c.clear_ram()
        c.add_rtl_stub(ADDR_SPRITE_PREP_OAM_COORD, "PrepOamOff", lambda f: setattr(f.cpu, "c", True))
        c.word(OAM_BUF_PTR, 0x0800)
        c.word(OAM_EXT_PTR, 0x0A20)
        c.put(0x0800, 0xFE)
        zp_draw = self._sym("Sprite_ZoraPrincess_Draw")
        c.call(zp_draw, long_call=False, db=(zp_draw >> 16), x=1)
        self.assertEqual(c.get(0x0800), 0xFE, "ZoraPrincess_Draw must abort early when offscreen (C=1)")

        # 3. Octorok Land allocates 2 ($01), Water allocates 3 ($02), restores saved SprNbrOAM after DrawShadow
        c.clear_ram()
        alloc_seen: list[int] = []
        shadow_nbr: list[int] = []
        c.add_rtl_stub(ADDR_SPRITE_PREP_OAM_COORD, "PrepOn", lambda f: (setattr(f.cpu, "c", False), f.word(0x00, 0x40), f.word(0x02, 0x40)))
        c.add_rtl_stub(ADDR_SPRITE_OAM_ALLOC, "Alloc", lambda f: alloc_seen.append(f.get(SPR_NBR_OAM + f.cpu.x)))
        c.add_rtl_stub(ADDR_SPRITE_DRAW_SHADOW, "Shadow", lambda f: shadow_nbr.append(f.get(SPR_NBR_OAM + f.cpu.x)))
        c.add_rtl_stub(ADDR_SPRITE_DRAW_WATER_RIPPLE, "Ripple", lambda f: None)
        c.add_rtl_stub(ADDR_SPRITE_CHECK_ACTIVE, "ActiveOff", lambda f: setattr(f.cpu, "c", False))
        c.word(OAM_BUF_PTR, 0x0800)
        c.word(OAM_EXT_PTR, 0x0A20)
        c.put(SPR_NBR_OAM + 3, 0x26)  # poof count = 6, priority bits $20
        c.put(SPR_SUBTYPE + 3, 0x00)  # Land
        c.call("Sprite_Octorok_Long", long_call=True, x=3)
        self.assertEqual(alloc_seen[-1] & 0x1F, 0x01, "Land Octorok must allocate 2 OAM slots")
        self.assertEqual(shadow_nbr[-1] & 0x1F, 0x01, "Shadow must see clamped SprNbrOAM")
        self.assertEqual(c.get(SPR_NBR_OAM + 3), 0x26, "Saved death poof SprNbrOAM must be restored after draw")

        c.put(SPR_SUBTYPE + 3, 0x01)  # Water
        c.call("Sprite_Octorok_Long", long_call=True, x=3)
        self.assertEqual(alloc_seen[-1] & 0x1F, 0x02, "Water Octorok must allocate 3 OAM slots")

        # Dying ($06) with SprTimerA < $0A takes .skip_draw without leaking pushed stack byte
        c.put(SPR_STATE + 3, 0x06)
        c.put(SPR_TIMER_A + 3, 0x05)
        c.call("Sprite_Octorok_Long", long_call=True, x=3)

        # 4. LyraTempleZora_DrawRiver allocates #$0C, preserves $05, clamps shadow to 2, skips offscreen C=1
        c.clear_ram()
        region_allocs: list[int] = []
        c.add_rtl_stub(ADDR_SPRITE_PREP_OAM_COORD, "PrepOff", lambda f: setattr(f.cpu, "c", True))
        c.add_rtl_stub(ADDR_OAM_ALLOC_REGION_A, "RegA", lambda f: region_allocs.append(f.cpu.a & 0xFF))
        c.put(0x0005, 0x77)
        c.call("LyraTempleZora_Draw", long_call=True, x=4)
        self.assertTrue(c.cpu.c, "Offscreen LyraTempleZora must return C=1")
        self.assertEqual(region_allocs, [], "Offscreen LyraTempleZora must not allocate OAM")
        self.assertEqual(c.get(0x0005), 0x77)

        c.add_rtl_stub(ADDR_SPRITE_PREP_OAM_COORD, "PrepOn", lambda f: (setattr(f.cpu, "c", False), f.word(0x00, 0x40), f.word(0x02, 0x40)))
        c.word(OAM_BUF_PTR, 0x0800)
        c.word(OAM_EXT_PTR, 0x0A20)
        c.call("LyraTempleZora_Draw", long_call=True, x=4)
        self.assertFalse(c.cpu.c)
        self.assertEqual(region_allocs, [0x0C], "LyraTempleZora must allocate 3 slots (#$0C)")
        self.assertEqual(c.get(0x0005), 0x77, "LyraTempleZora_DrawRiver must preserve DP $05")

        # 5. BeanVendor !NbrTiles=06 (7 OAM slots) & Room $0119 sub=2 avoids HouseVillager
        #    and dispatches to Elder draw (when WAYWARD_NPC_DRAW_ELDER enabled) or clamped BeanVendor_Draw.
        self.assertIn("WaywardNpc_EnsureAndDrawElder", bv_txt)
        c.clear_ram()
        c.put(INDOORS, 0x01)
        c.put(ROOM_LO, 0x19)
        c.put(ROOM_HI, 0x01)  # Room $0119 (Mayor Ruul, not Room $0104)
        c.put(SPR_SUBTYPE + 1, 0x02)
        c.put(SPR_NBR_OAM + 1, 0x06)  # !NbrTiles = 06 -> 7 OAM slots
        alloc_seen.clear()
        c.call("Sprite_BeanVendor_Long", long_call=True, x=1)
        self.assertEqual(alloc_seen[-1] & 0x1F, 0x06)

    @unittest.skip(
        "Frozen legacy Python stager (AGENTS.md rule 1): written for the Nov 22 rev3/4 base; "
        "Roms/oos168.sfc is OOSOW192 rev5 since 2026-12-06 (see 08074c2d0). Not run by the "
        "build; not to be extended."
    )
    def test_p1_2_3_9_staged_sprite_placements_proposal(self) -> None:
        # Guard refuses protected destinations (rc=3)
        rc = p_stage.main(["--rom", str(self.base_rom), "--stage-dir", str(ROOT / "Roms")])
        self.assertEqual(rc, 3)

        with tempfile.TemporaryDirectory(prefix="oos-p1-stage-test-") as td:
            tpath = Path(td)
            ro_src = tpath / "ro_168.sfc"
            shutil.copyfile(self.base_rom, ro_src)
            ro_sha = hashlib.sha256(ro_src.read_bytes()).hexdigest()

            dry = p_stage.plan_or_stage(ro_src, dry_run=True)
            self.assertEqual(hashlib.sha256(ro_src.read_bytes()).hexdigest(), ro_sha)
            self.assertGreater(dry["action_count"], 0)

            stg = p_stage.plan_or_stage(ro_src, stage_dir=tpath / "out", dry_run=False)
            staged_rom = Path(stg["staged_rom"])
            self.assertTrue(staged_rom.is_file())
            self.assertEqual(hashlib.sha256(ro_src.read_bytes()).hexdigest(), ro_sha, "Input ROM stayed untouched")

            redry = p_stage.plan_or_stage(staged_rom, dry_run=True)
            self.assertEqual({a["status"] for a in redry["actions"]}, {"already_applied"})

            raw_a = staged_rom.read_bytes()
            for scr, ph in ((0x06, 1), (0x06, 2), (0x43, 2)):
                self.assertEqual([s for s in p_stage._list_ow_sprites_raw(raw_a, scr, ph) if s["sid"] == 0xD0], [])
            for ph in (1, 2):
                sids = [s["sid"] for s in p_stage._list_ow_sprites_raw(raw_a, 0x36, ph)]
                self.assertNotIn(0x4C, sids)
                self.assertIn(0x71, sids)
            sp5b = p_stage._list_ow_sprites_raw(raw_a, 0x5B, 2)
            self.assertEqual([s for s in sp5b if s["sid"] == 0xB8], [{"index": 6, "x": 6, "y": 23, "sid": 0xB8, "pc": sp5b[6]["pc"]}])

    def test_p1_4_5_6_slot1_invalidation_wolfos_room_key_korok_dekuleaf(self) -> None:
        """lakesnes-indicative pending Mesen confirmation."""
        c = self._cpu()

        # P1-4: HouseVillager_LoadSheet clears Korok/Leaf/Baba/Wolfos/$0AA5 + Slot-1 and keeps M=8, X=16 & A
        c.put(0x7E0AA5, 0x01)
        c.put(KOROK_VRAM_STATE, 0x01)
        c.put(DEKU_LEAF_VRAM_STATE, 0x01)
        c.put(DEKU_BABA_VRAM_STATE, 0x01)
        c.put(WOLFOS_VRAM_STATE, 0x01)
        c.put(SLOT1_ACTIVE_OWNER, 0x03)
        c.add_rtl_stub(0x00FC62, "Sprite_LoadGraphicsProperties")
        c.call("HouseVillager_LoadSheet", a=0x42, x=0x1234, y=0x5678, db=0x00, m8=True, x8=False, long_call=True)
        self.assertEqual(c.cpu.a & 0xFF, 0x42)
        self.assertTrue(c.cpu.mf)
        self.assertFalse(c.cpu.xf)
        self.assertEqual(c.cpu.x, 0x1234, "HouseVillager_LoadSheet must preserve 16-bit X across SEP #$30")
        self.assertEqual(c.cpu.y, 0x5678, "HouseVillager_LoadSheet must preserve 16-bit Y ($0AA3*4 for UW SS >= $40)")
        self.assertEqual(c.get(0x7E0AA5), 0x00)
        self.assertEqual(c.get(KOROK_VRAM_STATE), 0x00)
        self.assertEqual(c.get(DEKU_LEAF_VRAM_STATE), 0x00)
        self.assertEqual(c.get(DEKU_BABA_VRAM_STATE), 0x00)
        self.assertEqual(c.get(WOLFOS_VRAM_STATE), 0x00)
        self.assertEqual(c.get(SLOT1_ACTIVE_OWNER), 0x00)

        # P1-5: Wolfos_ApplyGraphics disambiguates UW Room $0011 vs $0111
        c.clear_ram()
        w_apply = self._sym("Wolfos_ApplyGraphics")
        c.put(INDOORS, 0x01)
        c.put(ROOM_LO, 0x11)
        c.put(ROOM_HI, 0x00)
        c.call(w_apply, long_call=False, db=(w_apply >> 16))
        self.assertEqual(c.get(WOLFOS_LAST_AREA), 0x11)
        self.assertEqual(c.get(WOLFOS_LAST_IND), 0x80)
        self.assertEqual(c.get(WOLFOS_VRAM_STATE), 0x80)

        # Simulate loaded in Room $0011 -> switch to Room $0111 -> MUST re-arm stream!
        c.put(WOLFOS_VRAM_STATE, 0x01)
        c.put(ROOM_HI, 0x01)
        c.call(w_apply, long_call=False, db=(w_apply >> 16))
        self.assertEqual(c.get(WOLFOS_LAST_IND), 0x81)
        self.assertEqual(c.get(WOLFOS_VRAM_STATE), 0x80, "Room $0111 must not hit stale $0011 Wolfos cache!")

        # P1-6: Korok_NmiUpload stage 8 invalidates Slot-1; stage 16 invalidates Slot-2; DekuLeaf Draw requires VRAM==1
        c.clear_ram()
        c.put(KOROK_VRAM_STATE, 0x88)  # stage 8
        c.put(SLOT1_ACTIVE_OWNER, 0x02)
        c.call("Korok_NmiUpload", long_call=True)
        self.assertEqual(c.get(SLOT1_ACTIVE_OWNER), 0x00, "Korok stage 8 must invalidate Slot-1")

        c.clear_ram()
        c.put(KOROK_VRAM_STATE, 0x90)  # stage 16
        c.put(DEKU_LEAF_VRAM_STATE, 0x01)
        c.put(DEKU_BABA_VRAM_STATE, 0x01)
        c.put(WOLFOS_VRAM_STATE, 0x01)
        c.call("Korok_NmiUpload", long_call=True)
        self.assertEqual(c.get(DEKU_LEAF_VRAM_STATE), 0x00)
        self.assertEqual(c.get(DEKU_BABA_VRAM_STATE), 0x00)
        self.assertEqual(c.get(WOLFOS_VRAM_STATE), 0x00)

        # DekuLeaf_Draw gates on DekuLeaf_VramState == 1
        c.clear_ram()
        c.add_rtl_stub(ADDR_SPRITE_PREP_OAM_COORD, "PrepOn", lambda f: (setattr(f.cpu, "c", False), f.word(0x00, 0x40), f.word(0x02, 0x40)))
        c.add_rtl_stub(ADDR_SPRITE_OAM_ALLOC, "Alloc", lambda f: None)
        c.word(OAM_BUF_PTR, 0x0800)
        c.word(OAM_EXT_PTR, 0x0A20)
        c.put(0x0800, 0xFD)
        dl_draw = self._sym("Sprite_DekuLeaf_Draw")
        c.put(DEKU_LEAF_VRAM_STATE, 0x80)
        c.call(dl_draw, long_call=False, db=(dl_draw >> 16), x=0)
        self.assertEqual(c.get(0x0800), 0xFD, "DekuLeaf_Draw must skip OAM while DekuLeaf_VramState != 1")

        c.put(DEKU_LEAF_VRAM_STATE, 0x01)
        c.call(dl_draw, long_call=False, db=(dl_draw >> 16), x=0)
        self.assertNotEqual(c.get(0x0800), 0xFD, "DekuLeaf_Draw must emit OAM once DekuLeaf_VramState == 1")

    def test_p1_7_legacy_nmi_streamers_respect_3072_budget_and_chain(self) -> None:
        """lakesnes-indicative pending Mesen confirmation."""
        c = self._cpu()
        slot1_arb = self._sym("NmiArbiter_RunSlot1")

        streamers = [
            ("NightPoe_NmiUpload", self._sym("NightPoe_VramState"), 0x80, 256, True),
            ("LyraSea_NmiUpload", self._sym("LyraSea_VramState"), 0x80, 256, True),
            ("PigMoblin_NmiUpload", self._sym("PigMoblin_VramState"), 0x80, 256, True),
            ("DekuLeaf_NmiUpload", DEKU_LEAF_VRAM_STATE, 0x80, 256, True),
            ("DekuBaba_NmiUpload", DEKU_BABA_VRAM_STATE, 0x80, 256, True),
            ("P2_NmiUpload", self._sym("P2_Flags"), 0x01, 256, False),
        ]

        for entry_sym, state_addr, arm_val, expected_cost, chains_slot1 in streamers:
            c.clear_ram()
            c.put(0x0010, 0x09)    # Overworld mode
            c.put(0x7E022F, 0x01)  # Slot1_ArbiterActive = 1 (active NMI budget enforcement)
            c.add_rtl_stub(slot1_arb, "RunSlot1")
            c.word(NMI_BUDGET_REM, 0x0080)
            c.put(state_addr, arm_val)
            if entry_sym == "P2_NmiUpload":
                c.word(self._sym("P2_Magic"), 0x2B7C)
                c.word(self._sym("P2_Pose2"), 0x0000)
            c.call(entry_sym, long_call=True, x8=False, db=0x00)
            self.assertEqual([r for r, _ in c.io_writes if r == 0x420B], [], f"{entry_sym} ran DMA over budget!")
            self.assertEqual(c.get(state_addr), arm_val, f"{entry_sym} lost pending state on budget yield")
            if chains_slot1:
                self.assertIn("RunSlot1", c.stub_hits, f"{entry_sym} did not chain to NmiArbiter_RunSlot1 on yield")

            c.clear_ram()
            c.put(0x0010, 0x09)    # Overworld mode
            c.put(0x7E022F, 0x01)  # Slot1_ArbiterActive = 1
            c.add_rtl_stub(slot1_arb, "RunSlot1")
            c.word(NMI_BUDGET_REM, 3072)
            if entry_sym == "P2_NmiUpload":
                c.word(self._sym("P2_Magic"), 0x2B7C)
                c.word(self._sym("P2_Pose2"), 0x0000)
                c.put(state_addr, 0x05)  # b0 pose (256 B) + b2 blade (128 B)
                expected = 256 + 128
            else:
                c.put(state_addr, arm_val)
                expected = expected_cost
            c.call(entry_sym, long_call=True, x8=False, db=0x00)
            self.assertIn((0x420B, 0x01), c.io_writes, f"{entry_sym} did not trigger DMA0 when budget allowed")
            self.assertEqual(c.get16(NMI_BUDGET_REM), 3072 - expected, f"{entry_sym} spent wrong budget amount")
            if chains_slot1:
                self.assertIn("RunSlot1", c.stub_hits, f"{entry_sym} did not chain to NmiArbiter_RunSlot1 after DMA")

    def test_p1_8_magic_bean_slot1_owner_protection(self) -> None:
        """lakesnes-indicative pending Mesen confirmation."""
        c = self._cpu()
        c.word(0x7ECC80, 0x424E)  # !MB_Magic = !MAGIC_BEAN_MAGIC_SIG
        c.put(0x7ECC82, 0x01)     # !MB_ReqMask active
        c.put(INDOORS, 0x00)
        c.put(0x0010, 0x09)
        c.put(0x00E0, 0x00)
        c.put(SLOT1_ACTIVE_OWNER, 0x02)
        c.call("MagicBean_FrameEndScan_Long", long_call=True)
        occ_base = 0x7ECCBB
        self.assertEqual(c.get(occ_base + 2), 0xFF, "Slot1 owner must block MagicBean row 2 occupancy")
        self.assertEqual(c.get(occ_base + 3), 0xFF, "Slot1 owner must block MagicBean row 3 occupancy")

        c.clear_ram()
        c.word(0x7ECC80, 0x424E)
        c.put(SLOT1_ACTIVE_OWNER, 0x01)
        c.put(MAGIC_BEAN_BLOCK_SLOT, 0x02)
        c.put(0x7ECC8A, 0x80)
        c.call("MagicBean_NmiUpload_Long", long_call=True, x8=False, db=0x00)
        self.assertEqual([r for r, _ in c.io_writes if r == 0x420B], [], "Restore DMA must not clobber Slot1 row 2/3")

    def test_p2_1_kydrog_boss_indexed_misc_and_16bit_bone_coords(self) -> None:
        """lakesnes-indicative pending Mesen confirmation."""
        kb_txt = (ROOT / "Sprites/Bosses/kydrog_boss.asm").read_text(encoding="utf-8")
        self.assertNotRegex(kb_txt, r"LDA\.w SprMiscA(?!,\s*[XY])", "Unindexed SprMiscA found in kydrog_boss.asm")

        c = self._cpu()
        c.add_rtl_stub(ADDR_SPRITE_PREP_OAM_COORD, "PrepOff", lambda f: setattr(f.cpu, "c", True))
        c.word(OAM_BUF_PTR, 0x0800)
        c.word(OAM_EXT_PTR, 0x0A20)
        c.put(0x0800, 0xFB)
        k_draw = self._sym("Sprite_KydrogBoss_Draw")
        c.call(k_draw, long_call=False, db=(k_draw >> 16), x=1)
        self.assertEqual(c.get(0x0800), 0xFB)

        c.clear_ram()
        def _spawn_bone(f: AuditRomCpu) -> None:
            px = f.cpu.x & 0xFF
            f.put(0x00, f.get(SPR_X + px))
            f.put(0x01, f.get(SPR_XH + px))
            f.put(0x02, f.get(SPR_Y + px))
            f.put(0x03, f.get(SPR_YH + px))
            f.cpu.y = 5
            f.cpu.n = False

        c.add_rtl_stub(ADDR_SPRITE_SPAWN_DYN, "SpawnBone", _spawn_bone)
        c.add_rtl_stub(0x058000, "SfxStub")
        for sym_name in ("Sprite_ApplySpeedTowardsPlayer", "SpriteSFX_QueueSFX3WithPan", "SpriteSFX_QueueSFX2WithPan"):
            try:
                c.add_rtl_stub(self._sym(sym_name), sym_name)
            except KeyError:
                pass
        # Test 16-bit X carry ($00FC + $10 = $010C) AND 16-bit Y borrow ($0102 - $04 = $00FE)
        c.put(SPR_X + 2, 0xFC)
        c.put(SPR_XH + 2, 0x00)
        c.put(SPR_Y + 2, 0x02)
        c.put(SPR_YH + 2, 0x01)
        throw_addr = self._sym("Kydrog_ThrowBoneAtPlayer")
        c.call(throw_addr, long_call=False, db=(throw_addr >> 16), x=2)
        bone_x16 = c.get(SPR_X + 5) | (c.get(SPR_XH + 5) << 8)
        bone_y16 = c.get(SPR_Y + 5) | (c.get(SPR_YH + 5) << 8)
        self.assertEqual(bone_x16, 0x010C, f"Expected 16-bit carry $00FC+$10=$010C, got ${bone_x16:04X}")
        self.assertEqual(bone_y16, 0x00FE, f"Expected 16-bit borrow $0102-$04=$00FE, got ${bone_y16:04X}")

    def test_p2_2_sea_zora_reachable_left_facing_frame(self) -> None:
        """lakesnes-indicative pending Mesen confirmation."""
        c = self._cpu()
        c.add_rtl_stub(ADDR_SPRITE_IS_BELOW, "BelowYes", lambda f: setattr(f.cpu, "y", 0x01))
        c.add_rtl_stub(ADDR_SPRITE_IS_TO_RIGHT, "LeftOfZora", lambda f: setattr(f.cpu, "y", 0x01))
        track_addr = self._sym("Zora_TrackHeadToPlayer")
        c.put(SPR_ACTION + 1, 0x00)
        c.put(SPR_FRAME + 1, 0x00)
        c.call(track_addr, long_call=False, db=(track_addr >> 16), x=1)
        self.assertEqual(c.get(SPR_ACTION + 1), 0x02, "SeaZora must select SprAction=2 (Zora_Left)")

        z_left = self._sym("Zora_Left")
        c.put(0x0E00 + 1, 0x00)  # SprTimerB expired
        c.call(z_left, long_call=False, db=(z_left >> 16), x=1)
        c.put(0x0E00 + 1, 0x00)  # SprTimerB expired for next frame advance
        c.call(z_left, long_call=False, db=(z_left >> 16), x=1)
        self.assertEqual(c.get(SPR_FRAME + 1), 0x02, "Zora_Left must reach SprFrame=2 (H-flipped left frame)")


if __name__ == "__main__":
    unittest.main()

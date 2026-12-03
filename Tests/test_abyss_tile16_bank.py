#!/usr/bin/env python3
"""OOST v1 Dedicated World-1 Tile16 Bank ($64:C000 lo + $67:C000 hi) & LakeSNES 65816 CPU proofs.

LakeSNES execution checks below are marked `lakesnes-indicative pending Mesen
confirmation` per repo verification policy.
"""
from __future__ import annotations

import hashlib
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parent
ROOT = TESTS_DIR.parent
sys.path.insert(0, str(TESTS_DIR))
sys.path.insert(0, str(ROOT / "Scripts" / "Build"))

import test_oosx_stage_a_expansion as oosx  # noqa: E402
import test_post_b1_progression_and_fixes as pb1  # noqa: E402

OOST_META_PC = 0x07FF10
OOST_WORLD0_PC = 0x1E8000
OOST_WORLD1_LO_PC = 0x324000  # $64:C000..$64:FFFF (0x000..0x7FF)
OOST_WORLD1_HI_PC = 0x33C000  # $67:C000..$67:FFFF (0x800..0xFFF)
OOST_CODE_START_SNES = 0x6AF000
OOST_CODE_LIMIT_SNES = 0x6AF800


def world1_entry_pc(tid: int) -> int:
    if tid < 0x800:
        return OOST_WORLD1_LO_PC + tid * 8
    return OOST_WORLD1_HI_PC + (tid - 0x800) * 8


def _call_m16_x16(
    emu: pb1.FullRomCpu,
    target: int | str,
    *,
    a: int = 0,
    x: int = 0,
    y: int = 0,
    db: int = 0xBD,
    dp: int = 0x0000,
    c: bool = False,
    v: bool = False,
    limit: int = 20000,
) -> int:
    """Invoke a JSL routine in M16/X16 with explicit C/V/DP/DBR setup."""
    addr = emu.sym(target) if isinstance(target, str) else target
    bank = (addr >> 16) & 0xFF
    cpu = emu.cpu
    cpu.a = a & 0xFFFF
    cpu.x = x & 0xFFFF
    cpu.y = y & 0xFFFF
    cpu.mf = False
    cpu.xf = False
    cpu.c = c
    cpu.v = v
    cpu.d = False
    cpu.i = False
    cpu.dp = dp & 0xFFFF
    cpu.db = db & 0xFF
    cpu.sp = 0x01FF
    cpu.k = bank
    cpu.pc = addr & 0xFFFF
    sentinel = (bank << 16) | 0x7000
    sp = cpu.sp
    emu.put(sp, bank)
    emu.put(sp - 1, 0x6F)
    emu.put(sp - 2, 0xFF)
    cpu.sp = sp - 3
    steps = 0
    while steps < limit:
        cur = ((cpu.k & 0xFF) << 16) | (cpu.pc & 0xFFFF)
        if cur == sentinel:
            return steps
        emu.lib.cpu_runOpcode(emu.ptr)
        steps += 1
    raise AssertionError(
        f"Timed out after {limit} steps at ${(cpu.k << 16) | cpu.pc:06X} (target=${addr:06X})"
    )


class AbyssWorld1Tile16BankTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.asar = pb1.find_asar()
        cls.z3ed = pb1.find_z3ed()
        cls.lib = pb1.get_lakesnes_lib()
        cls.base_rom = cls._find_base_rom()
        if not cls.asar or not cls.base_rom:
            raise unittest.SkipTest("asar or base ROM missing")

        cls._tmp = tempfile.TemporaryDirectory(prefix="oos-abyss-tile16-bank-")
        tdir = Path(cls._tmp.name)
        cls.rom_path = tdir / "abyss_w1.sfc"
        cls.sym_path = tdir / "abyss_w1.sym"
        cls.base_bytes = cls.base_rom.read_bytes()

        rev = (
            int.from_bytes(cls.base_bytes[0x147008:0x14700A], "little")
            if cls.base_bytes[0x147000:0x147008] == b"OOSOW192"
            else 0
        )
        if rev == 5:
            cls.asar_log, cls.rom_bytes, cls.labels = cls._assemble_rev5(
                tdir, cls.base_rom, cls.rom_path, cls.sym_path
            )
        else:
            cls.asar_log, _, cls._shadow_td = oosx._shadow_assemble(
                cls.base_rom, cls.rom_path, cls.sym_path, cls.asar, cls.z3ed
            )
            cls.rom_bytes = cls.rom_path.read_bytes()
            cls.labels = pb1.parse_wla_symbols(cls.sym_path)

    @classmethod
    def _find_base_rom(cls) -> Path | None:
        live = Path("/Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/rom")
        if live.is_file():
            return live
        return pb1.find_base_rom_readonly()

    @classmethod
    def _assemble_rev5(
        cls,
        tdir: Path,
        base_rom: Path,
        out_rom: Path,
        out_sym: Path,
    ) -> tuple[str, bytes, dict[str, int]]:
        bundle = Path("/Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj")
        ctx = tdir / f"ctx_{out_rom.stem}"
        ctx.mkdir(parents=True, exist_ok=True)
        for item in ("project.yaze", "manifest.json", "assets", "project"):
            src = bundle / item
            dst = ctx / item
            if src.is_dir():
                shutil.copytree(src, dst)
            elif src.is_file():
                shutil.copy2(src, dst)
        rom_copy = ctx / "rom"
        shutil.copy2(base_rom, rom_copy)
        sha1 = hashlib.sha1(rom_copy.read_bytes()).hexdigest()
        py = ctx / "project.yaze"
        txt = py.read_text(encoding="utf-8")
        txt = re.sub(r"expected_hash=.*", f"expected_hash={sha1}", txt)
        # This synthetic fixture assembles ROOT with its own graphics catalog.
        # Bind the copied descriptor to that same source before reader export.
        txt = re.sub(r"^code_folder=.*$", f"code_folder={ROOT}", txt, flags=re.MULTILINE)
        txt = re.sub(r"^custom_objects_folder=.*$", f"custom_objects_folder={ROOT / 'Dungeons/Objects/Data'}",
                     txt, flags=re.MULTILINE)
        spec = ROOT / "Data/graphics/source_sprite_sheets.json"
        txt = re.sub(r"^source_spec_sha1=.*$", f"source_spec_sha1={hashlib.sha1(spec.read_bytes()).hexdigest()}",
                     txt, flags=re.MULTILINE)
        py.write_text(txt, encoding="utf-8")

        shadow = tdir / f"src_{out_rom.stem}"
        shadow.mkdir()
        for p in ROOT.iterdir():
            if p.name in (".git", ".cache", "Dungeons", "Roms"):
                continue
            (shadow / p.name).symlink_to(p)
        (shadow / "Roms").mkdir()
        (shadow / ".cache").mkdir()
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
        wgr = ROOT / "Dungeons" / "generated" / "water_gate_runtime_tables.asm"
        if wgr.is_file():
            shutil.copy2(wgr, shadow / "Dungeons" / "generated" / wgr.name)

        res_lyra = subprocess.run(
            [
                sys.executable,
                str(ROOT / "Scripts/Build/lyra_native_loaders.py"),
                "--rom", str(rom_copy),
                "--constants", str(shadow / ".cache/special_overworld_reader_constants.asm"),
                "--build-cache", str(shadow / ".cache"),
                "--experimental-page-tile16",
                "--project-context", str(py),
                "--z3ed", cls.z3ed or "/Users/scawful/.local/bin/z3ed",
            ],
            cwd=str(shadow),
            capture_output=True,
            text=True,
        )
        if res_lyra.returncode != 0:
            raise RuntimeError(f"lyra_native_loaders failed:\n{res_lyra.stdout}\n{res_lyra.stderr}")

        subprocess.run(
            [
                sys.executable,
                str(shadow / "Scripts/Rooms/d4_water_rooms.py"),
                "--derive-saved",
                "--root", str(shadow),
                "--source", str(rom_copy),
                "--output", str(shadow / "Dungeons/generated"),
                "--z3ed", cls.z3ed or "/Users/scawful/.local/bin/z3ed",
            ],
            check=True,
            capture_output=True,
            text=True,
        )
        shutil.copy2(rom_copy, out_rom)
        res = subprocess.run(
            [cls.asar, "--symbols=wla", f"--symbols-path={out_sym}", str(shadow / "Oracle_main.asm"), str(out_rom)],
            cwd=str(shadow),
            check=True,
            capture_output=True,
            text=True,
        )
        return res.stdout + res.stderr, out_rom.read_bytes(), pb1.parse_wla_symbols(out_sym)

    @classmethod
    def tearDownClass(cls) -> None:
        if hasattr(cls, "_shadow_td"):
            cls._shadow_td.cleanup()
        if hasattr(cls, "_tmp"):
            cls._tmp.cleanup()

    def test_01_oost_header_exact_binary_contract(self) -> None:
        hdr = self.rom_bytes[OOST_META_PC : OOST_META_PC + 32]
        self.assertEqual(hdr[0:4], b"OOST")
        version, flags, count = struct.unpack_from("<HHH", hdr, 4)
        world_count, reserved = struct.unpack_from("<BB", hdr, 10)
        w0, w1_lo, w2, w1_hi, r1 = struct.unpack_from("<IIIII", hdr, 12)
        self.assertEqual(version, 1)
        self.assertEqual(flags, 0x0004, "Unpopulated base ROM must default SPLIT_16K=1, WORLD1_ACTIVE=0")
        self.assertEqual(count, 0x1000)
        self.assertEqual(world_count, 3)
        self.assertEqual(reserved, 0)
        self.assertEqual(w0, 0x003D8000)
        self.assertEqual(w1_lo, 0x0064C000)
        self.assertEqual(w2, 0x003D8000)
        self.assertEqual(w1_hi, 0x0067C000)
        self.assertEqual(r1, 0)

    def test_02_code_bounds_clean_halfbanks_and_all_overlap_checks(self) -> None:
        start = self.labels["AbyssTile16_CodeStart"]
        end = self.labels["AbyssTile16_CodeEnd"]
        self.assertEqual(start, OOST_CODE_START_SNES)
        self.assertLessEqual(end, OOST_CODE_LIMIT_SNES)
        self.assertGreater(end - start, 0x100)

        # Both World-1 16 KiB half-banks ($64:C000 and $67:C000) must remain 100% untouched by Asar
        self.assertEqual(
            self.rom_bytes[OOST_WORLD1_LO_PC : OOST_WORLD1_LO_PC + 0x4000],
            self.base_bytes[OOST_WORLD1_LO_PC : OOST_WORLD1_LO_PC + 0x4000],
            "Asar must never emit into World-1 lo half-bank ($64:C000..$64:FFFF)",
        )
        self.assertEqual(
            self.rom_bytes[OOST_WORLD1_HI_PC : OOST_WORLD1_HI_PC + 0x4000],
            self.base_bytes[OOST_WORLD1_HI_PC : OOST_WORLD1_HI_PC + 0x4000],
            "Asar must never emit into World-1 hi half-bank ($67:C000..$67:FFFF)",
        )

        # All 3 overlap checkers + bank_headroom.py MUST pass
        for script_cmd in (
            [sys.executable, str(ROOT / "Scripts/Build/check_zscream_overlap.py"), "--symbols", str(self.sym_path)],
            [sys.executable, str(ROOT / "Scripts/Build/check_bank_overlap.py"), "--symbols", str(self.sym_path)],
            [sys.executable, str(ROOT / "Scripts/Build/check_rom_pack_overlap.py"), "--rom", str(self.rom_path), "--base-rom", str(self.base_rom), "--symbols", str(self.sym_path)],
        ):
            r = subprocess.run(script_cmd, capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, f"{script_cmd} failed:\n{r.stdout}\n{r.stderr}")

        log_path = Path(self._tmp.name) / "asar_headroom.log"
        log_path.write_text(self.asar_log, encoding="utf-8")
        rh = subprocess.run(
            [sys.executable, str(ROOT / "Scripts/Build/bank_headroom.py"), "--log", str(log_path)],
            capture_output=True, text=True,
        )
        self.assertEqual(rh.returncode, 0, f"bank_headroom failed:\n{rh.stdout}\n{rh.stderr}")

    def test_03_conditional_init_preserves_staged_oost_and_both_halfbanks_across_rebuild(self) -> None:
        tdir = Path(self._tmp.name)
        staged_base = tdir / "staged_base.sfc"
        rebuilt = tdir / "staged_rebuilt.sfc"
        rebuilt_sym = tdir / "staged_rebuilt.sym"

        buf = bytearray(self.base_bytes)
        hdr = struct.pack(
            "<4sHHHBBIIIII",
            b"OOST", 1, 0x0005, 0x1000, 3, 0,
            0x003D8000, 0x0064C000, 0x003D8000, 0x0067C000, 0,
        )
        buf[OOST_META_PC : OOST_META_PC + 32] = hdr
        sentinel_lo = bytes([0x11, 0x22, 0x33, 0x44, 0x55, 0x66, 0x77, 0x88])
        sentinel_hi = bytes([0x99, 0xAA, 0xBB, 0xCC, 0xDD, 0xEE, 0xF0, 0x0F])
        buf[world1_entry_pc(0x123) : world1_entry_pc(0x123) + 8] = sentinel_lo
        buf[world1_entry_pc(0x9AB) : world1_entry_pc(0x9AB) + 8] = sentinel_hi
        staged_base.write_bytes(buf)

        rev = (
            int.from_bytes(buf[0x147008:0x14700A], "little")
            if buf[0x147000:0x147008] == b"OOSOW192"
            else 0
        )
        if rev == 5:
            _, rb, _ = self._assemble_rev5(tdir, staged_base, rebuilt, rebuilt_sym)
        else:
            _, _, td2 = oosx._shadow_assemble(staged_base, rebuilt, rebuilt_sym, self.asar, self.z3ed)
            rb = rebuilt.read_bytes()
            td2.cleanup()

        self.assertEqual(rb[OOST_META_PC : OOST_META_PC + 32], hdr, "Rebuild must preserve staged OOST header & flags")
        self.assertEqual(rb[world1_entry_pc(0x123) : world1_entry_pc(0x123) + 8], sentinel_lo)
        self.assertEqual(rb[world1_entry_pc(0x9AB) : world1_entry_pc(0x9AB) + 8], sentinel_hi)

    def test_04_lakesnes_read_quadrants_lo_hi_boundaries_and_flag_abi(self) -> None:
        """lakesnes-indicative pending Mesen confirmation: Read0/2/4/6 across 0x000, 0x7FF, 0x800, 0xFFF."""
        if not self.lib:
            self.skipTest("LakeSNES shared library not built")
        rom = bytearray(self.rom_bytes)
        test_tids = {
            0x000: ((0x1001, 0x0000, 0x8002, 0x2345), (0x8ABC, 0x0000, 0x4DEF, 0x9123)),
            0x7FF: ((0x1100, 0x2200, 0x3300, 0x4400), (0xA101, 0xB202, 0x0000, 0xD404)),
            0x800: ((0x5500, 0x6600, 0x7700, 0x8800), (0x0000, 0xE111, 0x7222, 0xF333)),
            0xFFF: ((0x0001, 0x0002, 0x0003, 0x0004), (0x9999, 0x1234, 0x8000, 0x0000)),
        }
        for tid, (w0_q, w1_q) in test_tids.items():
            struct.pack_into("<4H", rom, OOST_WORLD0_PC + tid * 8, *w0_q)
            struct.pack_into("<4H", rom, world1_entry_pc(tid), *w1_q)

        emu = pb1.FullRomCpu(self.lib, bytes(rom), self.labels)
        try:
            # A. WORLD1_ACTIVE == 0 (flags = 0x0004) -> ALWAYS returns World 0 ($3D:8000)
            for tid, (w0_q, _) in test_tids.items():
                off = tid * 8
                for area in (0x00, 0x58, 0x80):
                    emu.clear_ram()
                    emu.word(0x7E008A, area)
                    emu.put(0x7E001B, 0x00)
                    for q_idx, sym_name in enumerate(("AbyssTile16_Read0", "AbyssTile16_Read2", "AbyssTile16_Read4", "AbyssTile16_Read6")):
                        _call_m16_x16(emu, sym_name, x=off, y=0xCAFE, db=0xBD, dp=0x0040, c=True, v=True)
                        self.assertEqual(emu.cpu.a, w0_q[q_idx])
                        self.assertTrue(emu.cpu.c and emu.cpu.v)
                        self.assertEqual((emu.cpu.x, emu.cpu.y, emu.cpu.db, emu.cpu.dp, emu.cpu.sp), (off, 0xCAFE, 0xBD, 0x0040, 0x01FF))

            # B. Activate WORLD1_ACTIVE (flags = 0x0005) -> test ALL 4 boundary IDs across LW, DW out, DW in, SW!
            struct.pack_into("<H", emu.rom, OOST_META_PC + 6, 0x0005)
            for tid, (w0_q, w1_q) in test_tids.items():
                off = tid * 8
                cases = [
                    (0x00, 0, w0_q),
                    (0x3F, 0, w0_q),
                    (0x40, 0, w1_q),
                    (0x58, 0, w1_q),
                    (0x7F, 0, w1_q),
                    (0x58, 1, w0_q),  # indoors -> W0!
                    (0x80, 0, w0_q),
                    (0xBF, 0, w0_q),
                ]
                for area, indoors, expected in cases:
                    emu.clear_ram()
                    emu.word(0x7E008A, area)
                    emu.put(0x7E001B, indoors)
                    for q_idx, sym_name in enumerate(("AbyssTile16_Read0", "AbyssTile16_Read2", "AbyssTile16_Read4", "AbyssTile16_Read6")):
                        _call_m16_x16(emu, sym_name, x=off, y=0x1357, db=0x00, dp=0x0000, c=(q_idx % 2 == 0), v=(q_idx % 2 == 1))
                        self.assertEqual(emu.cpu.a, expected[q_idx], f"tid=0x{tid:03X} area=${area:02X} in={indoors} {sym_name}")
                        self.assertEqual(emu.cpu.c, q_idx % 2 == 0)
                        self.assertEqual(emu.cpu.v, q_idx % 2 == 1)
                        self.assertEqual((emu.cpu.x, emu.cpu.y, emu.cpu.sp), (off, 0x1357, 0x01FF))
                        self.assertEqual(emu.cpu.z, expected[q_idx] == 0)
                        self.assertEqual(emu.cpu.n, bool(expected[q_idx] & 0x8000))
        finally:
            emu.close()

    def test_05_lakesnes_full_render_lo_hi_and_resident_chain(self) -> None:
        """lakesnes-indicative pending Mesen confirmation: Full0..3 + Lyra_ResidentFull0..3 on lo & hi IDs."""
        if not self.lib:
            self.skipTest("LakeSNES shared library not built")
        rom = bytearray(self.rom_bytes)
        struct.pack_into("<H", rom, OOST_META_PC + 6, 0x0005)  # SPLIT_16K + WORLD1_ACTIVE
        pairs = [
            (0x0240, (0x1111, 0x2222, 0x3333, 0x4444), (0x8555, 0x0000, 0x7777, 0x9888)),
            (0x0F76, (0x0101, 0x0202, 0x0303, 0x0404), (0xAAAA, 0xBBBB, 0x0000, 0x8DDD)),
        ]
        for tid, w0_q, w1_q in pairs:
            struct.pack_into("<4H", rom, OOST_WORLD0_PC + tid * 8, *w0_q)
            struct.pack_into("<4H", rom, world1_entry_pc(tid), *w1_q)

        emu = pb1.FullRomCpu(self.lib, bytes(rom), self.labels)
        try:
            full_targets = [
                ("AbyssTile16_Full0", 0x7F2000, 0),
                ("AbyssTile16_Full1", 0x7F2000, 1),
                ("AbyssTile16_Full2", 0x7F2040, 2),
                ("AbyssTile16_Full3", 0x7F2040, 3),
            ]
            if "Lyra_ResidentFull0" in self.labels:
                full_targets.extend([
                    ("Lyra_ResidentFull0", 0x7F2000, 0),
                    ("Lyra_ResidentFull1", 0x7F2000, 1),
                    ("Lyra_ResidentFull2", 0x7F2040, 2),
                    ("Lyra_ResidentFull3", 0x7F2040, 3),
                ])

            for tid, w0_q, w1_q in pairs:
                off = tid * 8
                for area, expected in ((0x23, w0_q), (0x58, w1_q), (0x63, w1_q)):
                    for sym_name, dst_base, q_idx in full_targets:
                        emu.clear_ram()
                        emu.word(0x7E008A, area)
                        emu.put(0x7E001B, 0x00)
                        dst_off = 0x0080
                        _call_m16_x16(emu, sym_name, x=dst_off, y=off, db=0xBD, c=True, v=False)
                        self.assertEqual(emu.get16(dst_base + dst_off), expected[q_idx], f"{sym_name} tid=0x{tid:03X} area=${area:02X}")
                        self.assertEqual(emu.cpu.a, expected[q_idx])
                        self.assertEqual((emu.cpu.x, emu.cpu.y, emu.cpu.db, emu.cpu.sp), (dst_off, off, 0xBD, 0x01FF))
                        self.assertTrue(emu.cpu.c)
                        self.assertFalse(emu.cpu.v)

                    # Enter through the item so a hard-coded shared-bank load
                    # in either its resident or direct path fails this check.
                    for quadrant, word in enumerate(expected):
                        emu.clear_ram()
                        emu.word(0x7E008A, area)
                        emu.call("IceRod_ReadTerrainWord", x=0x102, y=off + quadrant * 2,
                                 db=8, m8=False, x8=False, long_call=False)
                        self.assertEqual(emu.cpu.a, word)
                        self.assertEqual((emu.cpu.x, emu.cpu.y, emu.cpu.sp), (0x102, 0xFFFF, 0x01FF))
                        self.assertFalse(emu.cpu.c)
        finally:
            emu.close()

    def test_06_direct_non_resident_26_hook_standalone_assembly(self) -> None:
        """Verify Overworld/abyss_tile16_bank.asm assembles cleanly when RESIDENT/SEMANTIC=0 (direct 26 hooks)."""
        tdir = Path(self._tmp.name)
        mini_rom = tdir / "non_resident.sfc"
        mini_asm = tdir / "non_resident.asm"
        shutil.copy2(self.base_rom, mini_rom)
        mini_asm.write_text(
            "lorom\n"
            "!SPECIAL_OVERWORLD_RESIDENT_ENABLED = 0\n"
            "!SPECIAL_OVERWORLD_SEMANTIC_ENABLED = 0\n"
            f'incsrc "{ROOT / "Overworld/abyss_tile16_bank.asm"}"\n',
            encoding="utf-8",
        )
        res = subprocess.run([self.asar, str(mini_asm), str(mini_rom)], capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, f"Standalone non-resident assembly failed:\n{res.stdout}\n{res.stderr}")
        rb = mini_rom.read_bytes()
        sites = (
            0x02FE1B, 0x02FE22, 0x02FE2B, 0x02FE32,
            0x02F456, 0x02F45D, 0x02F466, 0x02F46D,
            0x02F51E, 0x02F525, 0x02F52E, 0x02F535,
            0x1BC9B2, 0x1BC9B9, 0x1BC9C0, 0x1BC9C7,
            0x1BCA3F, 0x1BCA46, 0x1BCA4D, 0x1BCA54,
            0x008864, 0x0EDE4E, 0x0EDEE8, 0x1BBEF5, 0x1BBF22, 0x1BC040,
        )
        for snes in sites:
            pc = ((snes & 0x7F0000) >> 1) | (snes & 0x7FFF)
            self.assertEqual(rb[pc], 0x22, f"Expected JSL ($22) at ${snes:06X}")


if __name__ == "__main__":
    unittest.main()

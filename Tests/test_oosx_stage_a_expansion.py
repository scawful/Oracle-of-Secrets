#!/usr/bin/env python3
"""Stage A OOSX v1 verification & LakeSNES 65816 proofs.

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

import test_post_b1_progression_and_fixes as pb1  # noqa: E402


OOSX_HEADER_SNES = 0x68A000
OOSX_HEADER_PC = 0x342000
OOSX_EXITS_PC = 0x342040
OOSX_HOLES_PC = 0x343740
OOSX_CHESTS_PC = 0x343880
OOSX_STAGE_B_START_PC = 0x344000  # $68:C000..$68:EFFF
OOSX_STAGE_B_END_PC = 0x347000
OOSR_META_PC = 0x07FE80
OOSG_META_PC = 0x07FED0
OW_ENT_EXT_PC = 0x2F0000  # $5E:8000..$5E:82FF


def snes_to_pc(addr: int) -> int:
    bank = (addr >> 16) & 0x7F
    off = addr & 0xFFFF
    return (bank << 15) | (off & 0x7FFF)


def _shadow_assemble(
    base_rom: Path,
    out_rom: Path,
    out_sym: Path,
    asar_bin: str,
    z3ed_bin: str | None,
    *,
    run_lyra: bool = True,
    preseeded_cache: Path | None = None,
) -> tuple[str, Path, object]:
    """Assemble Oracle_main.asm in a shadow copy; returns (stdout, shadow_dir, td_obj)."""
    td_obj = tempfile.TemporaryDirectory(prefix="oos-oosx-shadow-")
    tdir = Path(td_obj.name)
    shadow = tdir / "src"
    shadow.mkdir()

    for p in ROOT.iterdir():
        if p.name in (".git", ".cache", "Dungeons", "Roms"):
            continue
        (shadow / p.name).symlink_to(p)
    (shadow / "Roms").mkdir()
    if preseeded_cache is not None:
        shutil.copytree(preseeded_cache, shadow / ".cache")
    else:
        (shadow / ".cache").mkdir()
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

    native_args = ["--build-cache", str(shadow / ".cache")]
    if z3ed_bin:
        native_args.extend(["--z3ed", z3ed_bin])

    if run_lyra:
        subprocess.run(
            [
                sys.executable,
                str(ROOT / "Scripts" / "Build" / "lyra_native_loaders.py"),
                "--rom",
                str(base_rom),
                "--constants",
                str(shadow / ".cache" / "special_overworld_reader_constants.asm"),
                *native_args,
            ],
            check=True,
            capture_output=True,
            text=True,
        )
        if z3ed_bin:
            subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "Scripts" / "Rooms" / "d4_water_rooms.py"),
                    "--derive-saved",
                    "--root",
                    str(shadow),
                    "--source",
                    str(base_rom),
                    "--output",
                    str(shadow / "Dungeons" / "generated"),
                    "--z3ed",
                    z3ed_bin,
                ],
                check=True,
                capture_output=True,
                text=True,
            )

    def _run_asar() -> str:
        shutil.copyfile(base_rom, out_rom)
        res = subprocess.run(
            [
                asar_bin,
                "--no-title-check",
                f"-I{shadow}",
                "--symbols=wla",
                f"--symbols-path={out_sym}",
                str(shadow / "Oracle_main.asm"),
                str(out_rom),
            ],
            cwd=str(shadow),
            capture_output=True,
            text=True,
        )
        if res.returncode != 0:
            raise AssertionError(f"asar failed:\n{res.stdout}\n{res.stderr}")
        return res.stdout

    stdout = _run_asar()
    if run_lyra and (shadow / ".cache" / "special_overworld_native_source.json").is_file():
        subprocess.run(
            [
                sys.executable,
                str(ROOT / "Scripts" / "Build" / "lyra_native_loaders.py"),
                "--rom",
                str(base_rom),
                "--seal-compiled",
                str(out_rom),
                "--symbols",
                str(out_sym),
                *native_args,
            ],
            check=True,
            capture_output=True,
            text=True,
        )
        if (shadow / ".cache" / "binaries" / "special-overworld-directory.bin").is_file():
            stdout = _run_asar()

    if run_lyra:
        subprocess.run(
            [
                sys.executable,
                str(ROOT / "Scripts" / "Build" / "lyra_native_loaders.py"),
                "--rom",
                str(base_rom),
                "--compiled",
                str(out_rom),
                "--symbols",
                str(out_sym),
                *native_args,
            ],
            check=True,
            capture_output=True,
            text=True,
        )
    return stdout, shadow, td_obj  # caller cleans up td_obj


# Items/all_items.asm "Bank2B Free Space" must not drop below this.
BANK2B_FREE_FLOOR = 1388

class SramFullRomCpu(pb1.FullRomCpu):
    """pb1.FullRomCpu extended with $70:0000..$70:1FFF SRAM and stop_pcs runner."""

    def __init__(self, lib, rom: bytes, labels: dict[str, int]):
        self.cart_sram = bytearray(0x2000)
        super().__init__(lib, rom, labels)

    def _read(self, addr: int) -> int:
        if ((addr >> 16) & 0x7F) == 0x70 and (addr & 0xFFFF) < len(self.cart_sram):
            return self.cart_sram[addr & 0xFFFF]
        return super()._read(addr)

    def _write(self, addr: int, val: int) -> None:
        if ((addr >> 16) & 0x7F) == 0x70 and (addr & 0xFFFF) < len(self.cart_sram):
            self.cart_sram[addr & 0xFFFF] = val & 0xFF
            return
        super()._write(addr, val)

    def run_until(
        self,
        start_pc: int,
        stop_pcs: set[int],
        *,
        a: int = 0,
        x: int = 0,
        y: int = 0,
        db: int = 0,
        m8: bool = True,
        x8: bool = True,
        sp: int = 0x01FF,
        push_ret16: int | None = None,
        limit: int = 60000,
    ) -> int:
        cpu = self.cpu
        cpu.a = a & 0xFFFF
        cpu.x = x & 0xFFFF
        cpu.y = y & 0xFFFF
        cpu.mf = m8
        cpu.xf = x8
        cpu.c = False
        cpu.dp = 0x0000
        cpu.db = db & 0xFF
        cpu.sp = sp
        cpu.k = (start_pc >> 16) & 0xFF
        cpu.pc = start_pc & 0xFFFF
        if push_ret16 is not None:
            self.put(sp, (push_ret16 >> 8) & 0xFF)
            self.put(sp - 1, push_ret16 & 0xFF)
            cpu.sp = sp - 2
        for _ in range(limit):
            cur = ((cpu.k & 0xFF) << 16) | (cpu.pc & 0xFFFF)
            if cur in stop_pcs:
                return cur
            self.lib.cpu_runOpcode(self.ptr)
        cur = ((cpu.k & 0xFF) << 16) | (cpu.pc & 0xFFFF)
        raise AssertionError(f"run_until timed out at ${cur:06X} (start=${start_pc:06X})")


class OOSXStageAExpansionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.asar = pb1.find_asar()
        cls.base_rom = pb1.find_base_rom_readonly()
        cls.z3ed = pb1.find_z3ed()
        cls.lib = pb1.get_lakesnes_lib()
        if not cls.asar or not cls.base_rom:
            raise unittest.SkipTest("asar or base ROM missing")

        cls._tmp = tempfile.TemporaryDirectory(prefix="oos-oosx-stage-a-")
        tdir = Path(cls._tmp.name)
        cls.rom_path = tdir / "oosx_stage_a.sfc"
        cls.sym_path = tdir / "oosx_stage_a.sym"
        cls.base_bytes = cls.base_rom.read_bytes()

        stdout, shadow, shadow_td = _shadow_assemble(
            cls.base_rom, cls.rom_path, cls.sym_path, cls.asar, cls.z3ed
        )
        cls.base_cache = tdir / "base_cache"
        shutil.copytree(shadow / ".cache", cls.base_cache)
        shadow_td.cleanup()

        cls.build_stdout = stdout
        cls.rom_bytes = cls.rom_path.read_bytes()
        cls.labels = pb1.parse_wla_symbols(cls.sym_path)

    @classmethod
    def tearDownClass(cls):
        if hasattr(cls, "_tmp") and cls._tmp is not None:
            cls._tmp.cleanup()

    def _cpu(self, rom_override: bytes | None = None) -> SramFullRomCpu:
        if not self.lib:
            self.skipTest("LakeSNES C library unavailable")
        return SramFullRomCpu(self.lib, rom_override or self.rom_bytes, self.labels)

    def test_01_header_tables_and_static_checks(self):
        d = self.rom_bytes
        self.assertEqual(d[OOSX_HEADER_PC : OOSX_HEADER_PC + 4], b"OOSX")
        (
            ver,
            flags,
            exit_cap,
            ow_ent_cap,
            hole_cap,
            chest_cap,
            dgn_cap,
            base_cnt,
            ext_stride,
            exits_snes,
            ow_base_snes,
            ow_ext_snes,
            holes_snes,
            chests_snes,
            v2_hdr,
            v2_tbl,
            v2_rooms,
            v2_sram_kb,
            v2_ext_save,
        ) = struct.unpack_from("<HHHHHHBBHIIIIIIIHHI", d, OOSX_HEADER_PC + 4)

        self.assertEqual(ver, 1)
        self.assertEqual(flags, 0x001F)
        self.assertEqual(exit_cap, 256)
        self.assertEqual(ow_ent_cap, 256)
        self.assertEqual(hole_cap, 64)
        self.assertEqual(chest_cap, 512)
        self.assertEqual(dgn_cap, 16)
        self.assertEqual(base_cnt, 129)
        self.assertEqual(ext_stride, 0x0100)
        self.assertEqual(exits_snes, 0x0068A040)
        self.assertEqual(ow_base_snes, 0x001BB96F)
        self.assertEqual(ow_ext_snes, 0x005E8000)
        self.assertEqual(holes_snes, 0x0068B740)
        self.assertEqual(chests_snes, 0x0068B880)
        self.assertEqual((v2_hdr, v2_tbl, v2_rooms, v2_sram_kb, v2_ext_save), (0, 0, 0x0140, 8, 0))
        self.assertEqual(d[OOSX_HEADER_PC + 0x38 : OOSX_HEADER_PC + 0x40], b"\x00" * 8)

        # Bank $68 Stage B ($68:C000..$68:EFFF) completely untouched
        self.assertEqual(
            d[OOSX_STAGE_B_START_PC:OOSX_STAGE_B_END_PC],
            self.base_bytes[OOSX_STAGE_B_START_PC:OOSX_STAGE_B_END_PC],
        )
        # OOSR v1 and OOSG v1 untouched in Bank $0F
        self.assertEqual(d[OOSR_META_PC : OOSR_META_PC + 4], b"OOSR")
        self.assertEqual(d[OOSG_META_PC : OOSG_META_PC + 4], b"OOSG")

        # Bank $2B free space floor (no regression)
        m = re.search(r"Bank2B Free Space:\s*(\d+)\s+bytes", self.build_stdout)
        self.assertIsNotNone(m)
        # Regression floor: master beefc496 measures 1388 B free.
        self.assertGreaterEqual(int(m.group(1)), BANK2B_FREE_FLOOR)

        # Initial exit $2E keeps Ranch coordinates and $4F..$FF are clean deleted ($FFFF)
        y_player_4f = struct.unpack_from("<H", d, OOSX_EXITS_PC + 0x0900 + 0x4F * 2)[0]
        x_player_4f = struct.unpack_from("<H", d, OOSX_EXITS_PC + 0x0B00 + 0x4F * 2)[0]
        room_4f = struct.unpack_from("<H", d, OOSX_EXITS_PC + 0x4F * 2)[0]
        self.assertEqual((room_4f, y_player_4f, x_player_4f), (0xFFFF, 0xFFFF, 0xFFFF))
        self.assertEqual(struct.unpack_from("<H", d, OOSX_EXITS_PC + 0x0900 + 0x2E * 2)[0], 0x0289)
        self.assertEqual(struct.unpack_from("<H", d, OOSX_EXITS_PC + 0x0B00 + 0x2E * 2)[0], 0x01C8)

        # Holes 0..18 copied + 19..63 unused
        self.assertEqual(struct.unpack_from("<H", d, OOSX_HOLES_PC + 19 * 2)[0], 0xFFFF)
        self.assertEqual(d[OOSX_HOLES_PC + 256 + 19], 0xFF)

        # Chests pointer & length at $01:EBF6 / $01:EBFB clean and Shrines preserved
        self.assertEqual(d[snes_to_pc(0x01EBF5)], 0xE0)
        chest_len = struct.unpack_from("<H", d, snes_to_pc(0x01EBF6))[0]
        chest_ptr = int.from_bytes(d[snes_to_pc(0x01EBFB) : snes_to_pc(0x01EBFB) + 3], "little")
        self.assertEqual(chest_ptr, 0x68B880)
        self.assertGreater(chest_len, 0)
        self.assertLessEqual(chest_len, 0x0600)

        # Windmill $63 companion cells preserved in $5E:8000..$5E:82FF
        self.assertEqual(struct.unpack_from("<HHH", d, OW_ENT_EXT_PC), (0x0063, 0x0063, 0x0063))
        self.assertEqual(struct.unpack_from("<HHH", d, OW_ENT_EXT_PC + 0x100), (0x035C, 0x0360, 0x0362))
        self.assertEqual(d[OW_ENT_EXT_PC + 0x200 : OW_ENT_EXT_PC + 0x203], b"\x33\x33\x33")

        # Overlap & flag gates
        norm_sym = re.sub(
            r"(?:/private)?/var/folders/[^ ]+?/src/",
            str(ROOT.resolve()) + "/",
            self.sym_path.read_text(encoding="utf-8"),
        )
        nsym = Path(self._tmp.name) / "norm_static.sym"
        nsym.write_text(norm_sym, encoding="utf-8")
        log_p = Path(self._tmp.name) / "build.log"
        log_p.write_text(self.build_stdout, encoding="utf-8")
        for cmd in (
            [sys.executable, str(ROOT / "Scripts/Build/check_zscream_overlap.py"), "--symbols", str(nsym)],
            [sys.executable, str(ROOT / "Scripts/Build/check_bank_overlap.py"), "--symbols", str(nsym)],
            [sys.executable, str(ROOT / "Scripts/Build/check_org_overlap.py"), "--symbols", str(nsym), "--root", str(ROOT)],
            [sys.executable, str(ROOT / "Scripts/Build/verify_feature_flags.py"), "--strict"],
            [sys.executable, str(ROOT / "Scripts/Build/bank_headroom.py"), "--log", str(log_p)],
        ):
            r = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, f"{cmd[1]} failed:\n{r.stdout}\n{r.stderr}")

    def test_02_conditional_init_preserves_editor_mutations_across_reassembly(self):
        mut = bytearray(self.rom_bytes)
        # Exit #0x55 across all 13 SOA fields
        e = 0x55
        struct.pack_into("<H", mut, OOSX_EXITS_PC + 0x0000 + e * 2, 0x0129)
        mut[OOSX_EXITS_PC + 0x0200 + e] = 0x20
        struct.pack_into("<H", mut, OOSX_EXITS_PC + 0x0300 + e * 2, 0x0512)
        struct.pack_into("<H", mut, OOSX_EXITS_PC + 0x0500 + e * 2, 0x0210)
        struct.pack_into("<H", mut, OOSX_EXITS_PC + 0x0700 + e * 2, 0x0180)
        struct.pack_into("<H", mut, OOSX_EXITS_PC + 0x0900 + e * 2, 0x0290)
        struct.pack_into("<H", mut, OOSX_EXITS_PC + 0x0B00 + e * 2, 0x01A0)
        struct.pack_into("<H", mut, OOSX_EXITS_PC + 0x0D00 + e * 2, 0x02A0)
        struct.pack_into("<H", mut, OOSX_EXITS_PC + 0x0F00 + e * 2, 0x01C0)
        mut[OOSX_EXITS_PC + 0x1100 + e] = 0xFE
        mut[OOSX_EXITS_PC + 0x1200 + e] = 0x06
        struct.pack_into("<H", mut, OOSX_EXITS_PC + 0x1300 + e * 2, 0x1234)
        struct.pack_into("<H", mut, OOSX_EXITS_PC + 0x1500 + e * 2, 0x5678)

        # OW Entrance #0x85 (ext row 4) and row 127 (boundary)
        struct.pack_into("<H", mut, OW_ENT_EXT_PC + 4 * 2, 0x0020)
        struct.pack_into("<H", mut, OW_ENT_EXT_PC + 0x100 + 4 * 2, 0x103C)
        mut[OW_ENT_EXT_PC + 0x200 + 4] = 0x87
        struct.pack_into("<H", mut, OW_ENT_EXT_PC + 127 * 2, 0x0042)
        struct.pack_into("<H", mut, OW_ENT_EXT_PC + 0x100 + 127 * 2, 0x05A0)
        mut[OW_ENT_EXT_PC + 0x200 + 127] = 0x9A

        # Hole #0x15
        h = 0x15
        struct.pack_into("<H", mut, OOSX_HOLES_PC + h * 2, 0x0688)
        struct.pack_into("<H", mut, OOSX_HOLES_PC + 128 + h * 2, 0x0025)
        mut[OOSX_HOLES_PC + 256 + h] = 0x88

        # Chest #170 + update active length $01:EBF6 -> 171*3 = 513 ($0201)
        struct.pack_into("<HB", mut, OOSX_CHESTS_PC + 170 * 3, 0x0128, 0x4B)
        struct.pack_into("<H", mut, snes_to_pc(0x01EBF6), 0x0201)

        tdir = Path(self._tmp.name)
        mut_in = tdir / "mut_in.sfc"
        rebuilt = tdir / "rebuilt.sfc"
        rebuilt_sym = tdir / "rebuilt.sym"

        # 2a. Mutate unpatched base ROM with OOSX v1 + custom Exit #0x00 / #0x55 / Ent #0x85 / row 127 / Hole #0x15 / Chest #170
        mut_base = bytearray(self.base_bytes)
        mut_base[OOSX_HEADER_PC : OOSX_EXITS_PC] = mut[OOSX_HEADER_PC : OOSX_EXITS_PC]
        mut_base[OOSX_EXITS_PC : OOSX_EXITS_PC + 0x1700] = mut[OOSX_EXITS_PC : OOSX_EXITS_PC + 0x1700]
        # Also mutate existing Exit #0x00 MapId to prove vanilla rows $00..$4E preserve edits once OOSX is active
        mut_base[OOSX_EXITS_PC + 0x0200] = 0x77
        mut_base[OW_ENT_EXT_PC : OW_ENT_EXT_PC + 0x300] = mut[OW_ENT_EXT_PC : OW_ENT_EXT_PC + 0x300]
        mut_base[OOSX_HOLES_PC : OOSX_HOLES_PC + 0x140] = mut[OOSX_HOLES_PC : OOSX_HOLES_PC + 0x140]
        mut_base[OOSX_CHESTS_PC : OOSX_CHESTS_PC + 1536] = mut[OOSX_CHESTS_PC : OOSX_CHESTS_PC + 1536]
        mut_base[snes_to_pc(0x01EBF6) : snes_to_pc(0x01EBFE)] = mut[snes_to_pc(0x01EBF6) : snes_to_pc(0x01EBFE)]
        mut_base[snes_to_pc(0x01EC09) : snes_to_pc(0x01EC13)] = mut[snes_to_pc(0x01EC09) : snes_to_pc(0x01EC13)]
        mut_in.write_bytes(bytes(mut_base))

        _, _, shadow_td = _shadow_assemble(
            mut_in, rebuilt, rebuilt_sym, self.asar, self.z3ed
        )
        shadow_td.cleanup()
        after = rebuilt.read_bytes()

        self.assertEqual(after[OOSX_EXITS_PC : OOSX_EXITS_PC + 0x1700], mut_base[OOSX_EXITS_PC : OOSX_EXITS_PC + 0x1700])
        self.assertEqual(after[OOSX_EXITS_PC + 0x0200], 0x77)
        self.assertEqual(after[OW_ENT_EXT_PC : OW_ENT_EXT_PC + 0x300], mut_base[OW_ENT_EXT_PC : OW_ENT_EXT_PC + 0x300])
        self.assertEqual(after[OOSX_HOLES_PC : OOSX_HOLES_PC + 0x140], mut_base[OOSX_HOLES_PC : OOSX_HOLES_PC + 0x140])
        self.assertEqual(after[OOSX_CHESTS_PC : OOSX_CHESTS_PC + 1536], mut_base[OOSX_CHESTS_PC : OOSX_CHESTS_PC + 1536])
        self.assertEqual(struct.unpack_from("<H", after, snes_to_pc(0x01EBF6))[0], 0x0201)

        # 2b. Pre-OOSX base ROM with existing $5E:8000 entries preserves those entries on first OOSX build
        pre_oosx = bytearray(self.base_bytes)
        struct.pack_into("<H", pre_oosx, OW_ENT_EXT_PC + 4 * 2, 0x0021)
        struct.pack_into("<H", pre_oosx, OW_ENT_EXT_PC + 0x100 + 4 * 2, 0x0444)
        pre_oosx[OW_ENT_EXT_PC + 0x200 + 4] = 0x89
        struct.pack_into("<H", pre_oosx, OW_ENT_EXT_PC, 0x0063)  # existing row 0 != 0/FFFF
        pre_in = tdir / "pre_in.sfc"
        rebuilt2 = tdir / "rebuilt2.sfc"
        pre_in.write_bytes(bytes(pre_oosx))
        _, _, shadow_td2 = _shadow_assemble(
            pre_in, rebuilt2, rebuilt_sym, self.asar, self.z3ed
        )
        shadow_td2.cleanup()
        after2 = rebuilt2.read_bytes()
        self.assertEqual(after2[OOSX_HEADER_PC : OOSX_HEADER_PC + 4], b"OOSX")
        self.assertEqual(struct.unpack_from("<H", after2, OW_ENT_EXT_PC + 4 * 2)[0], 0x0021)
        self.assertEqual(after2[OW_ENT_EXT_PC + 0x200 + 4], 0x89)

    def test_03_lakesnes_exit_0x55_and_cached_fallback(self):
        """lakesnes-indicative pending Mesen confirmation."""
        rom = bytearray(self.rom_bytes)
        e = 0x55
        struct.pack_into("<H", rom, OOSX_EXITS_PC + 0x0000 + e * 2, 0x0129)
        rom[OOSX_EXITS_PC + 0x0200 + e] = 0x20
        struct.pack_into("<H", rom, OOSX_EXITS_PC + 0x0300 + e * 2, 0x0512)
        struct.pack_into("<H", rom, OOSX_EXITS_PC + 0x0500 + e * 2, 0x0210)
        struct.pack_into("<H", rom, OOSX_EXITS_PC + 0x0700 + e * 2, 0x0180)
        struct.pack_into("<H", rom, OOSX_EXITS_PC + 0x0900 + e * 2, 0x0290)
        struct.pack_into("<H", rom, OOSX_EXITS_PC + 0x0B00 + e * 2, 0x01A0)
        struct.pack_into("<H", rom, OOSX_EXITS_PC + 0x0D00 + e * 2, 0x02A0)
        struct.pack_into("<H", rom, OOSX_EXITS_PC + 0x0F00 + e * 2, 0x01C0)
        rom[OOSX_EXITS_PC + 0x1100 + e] = 0xFE
        rom[OOSX_EXITS_PC + 0x1200 + e] = 0x06
        struct.pack_into("<H", rom, OOSX_EXITS_PC + 0x1300 + e * 2, 0x1234)
        struct.pack_into("<H", rom, OOSX_EXITS_PC + 0x1500 + e * 2, 0x5678)

        c = self._cpu(bytes(rom))
        try:
            # 1. Room $0129 matches Exit #0x55 and hits Overworld_LoadNewScreenProperties_pre ($02:E58A)
            c.clear_ram()
            c.word(0x7E00A0, 0x0129)
            c.put(0x7E0010, 0x07)
            stopped = c.run_until(0x02E4A3, {0x02E58A, 0x02E4CE}, m8=True, x8=True, db=0x00, push_ret16=0x6FFF)
            self.assertEqual(stopped, 0x02E58A)
            self.assertFalse(c.cpu.mf)  # M=16
            self.assertTrue(c.cpu.xf)   # X=8
            self.assertEqual(c.get16(0x7E008A), 0x0020)
            self.assertEqual(c.get16(0x7E040A), 0x0020)
            self.assertEqual(c.get16(0x7E0084), 0x0512)
            self.assertEqual(c.get16(0x7E00E6), 0x0210)
            self.assertEqual(c.get16(0x7E00E0), 0x0180)
            self.assertEqual(c.get16(0x7E0020), 0x0290)
            self.assertEqual(c.get16(0x7E0022), 0x01A0)
            self.assertEqual(c.get16(0x7E0618), 0x02A0)
            self.assertEqual(c.get16(0x7E061C), 0x01C0)
            self.assertEqual(c.get16(0x7E0624), 0xFFFE)
            self.assertEqual(c.get16(0x7E0626), 0x0002)
            self.assertEqual(c.get16(0x7E0628), 0x0006)
            self.assertEqual(c.get16(0x7E062A), 0xFFFA)
            self.assertEqual(c.get16(0x7E0696), 0x1234)
            self.assertEqual(c.get16(0x7E0698), 0x5678)
            self.assertEqual(c.cpu.sp, 0x01FC)  # RTS(2) + PHB(1) still on stack at $02:E58A (PLB pops PHB next)

            # 2. Room $0128 (Wayward NE House, no exit row) falls back to LoadCachedEntranceProperties
            c.clear_ram()
            c.word(0x7E00A0, 0x0128)
            c.put(0x7E0010, 0x07)
            stopped2 = c.run_until(0x02E4A3, {0x02E58A, 0x02E4CE}, m8=True, x8=True, db=0x00, push_ret16=0x6FFF)
            self.assertEqual(stopped2, 0x02E4CE)
            self.assertFalse(c.cpu.mf)
            self.assertTrue(c.cpu.xf)
            self.assertEqual(c.cpu.sp, 0x01FC)
        finally:
            c.close()

    def test_04_lakesnes_ow_entrance_0x85_and_row127(self):
        """lakesnes-indicative pending Mesen confirmation."""
        rom = bytearray(self.rom_bytes)
        # Ext index #0x85 = 133 -> row 4 in $5E:8000
        struct.pack_into("<H", rom, OW_ENT_EXT_PC + 4 * 2, 0x0020)
        struct.pack_into("<H", rom, OW_ENT_EXT_PC + 0x100 + 4 * 2, 0x103C)
        rom[OW_ENT_EXT_PC + 0x200 + 4] = 0x87
        # Row 127 boundary ($FE offset, reached only via LDX.w #$0100)
        struct.pack_into("<H", rom, OW_ENT_EXT_PC + 127 * 2, 0x0042)
        struct.pack_into("<H", rom, OW_ENT_EXT_PC + 0x100 + 127 * 2, 0x05A0)
        rom[OW_ENT_EXT_PC + 0x200 + 127] = 0x9A

        c = self._cpu(bytes(rom))
        try:
            find_ent = self.labels["Oracle_FindEntrance"]
            for area, tile, exp_id in (
                (0x0020, 0x103C, 0x87),
                (0x0042, 0x05A0, 0x9A),
                (0x0063, 0x035C, 0x33),  # Windmill companion cell preserved
            ):
                c.clear_ram()
                c.word(0x7E040A, area)
                c.call(find_ent, a=0, x=0, y=tile, m8=False, x8=False, long_call=True)
                self.assertEqual(c.get(0x7E010E), exp_id, f"area=${area:02X} tile=${tile:04X}")
                self.assertEqual(c.get(0x7E0010), 0x0F)
        finally:
            c.close()

    def test_05_lakesnes_hole_0x15_and_houlihan_fallback(self):
        """lakesnes-indicative pending Mesen confirmation."""
        rom = bytearray(self.rom_bytes)
        # Hole #0x15 -> Area $0025, Pos $0688, Entrance $88
        h = 0x15
        struct.pack_into("<H", rom, OOSX_HOLES_PC + h * 2, 0x0688)
        struct.pack_into("<H", rom, OOSX_HOLES_PC + 128 + h * 2, 0x0025)
        rom[OOSX_HOLES_PC + 256 + h] = 0x88

        c = self._cpu(bytes(rom))
        try:
            # Configure $0708..$070E and $20/$22 so Overworld_GetPitDestination ($1B:B860) computes $00 = $0688:
            # $00 = (((Y&$FFF8) - $0708) & $070A) << 3  +  (((X&$FFF8)>>3 - $070C) & $070E)
            # With $0708=0, $070A=$0FF8, $070C=0, $070E=$003F: Y=$00D0 ($00D0<<3=$0680), X=$0040 ($40>>3=$08) -> $0688
            c.clear_ram()
            c.word(0x7E040A, 0x0025)
            c.word(0x7E070A, 0x0FF8)
            c.word(0x7E070E, 0x003F)
            c.word(0x7E0020, 0x00D0)
            c.word(0x7E0022, 0x0040)
            c.call(0x1BB860, m8=True, x8=True, db=0x07, long_call=True)
            self.assertEqual(c.get(0x7E010E), 0x88)
            self.assertEqual(c.get(0x7E010F), 0x00)
            self.assertTrue(c.cpu.mf)
            self.assertTrue(c.cpu.xf)

            # Miss -> Chris Houlihan ($82) + clears Dark World flag $7EF3CA
            c.clear_ram()
            c.put(0x7EF3CA, 0x40)
            c.word(0x7E040A, 0x0025)
            c.word(0x7E070A, 0x0FF8)
            c.word(0x7E070E, 0x003F)
            c.word(0x7E0020, 0x0010)
            c.word(0x7E0022, 0x0010)
            c.call(0x1BB860, m8=True, x8=True, db=0x07, long_call=True)
            self.assertEqual(c.get(0x7E010E), 0x82)
            self.assertEqual(c.get(0x7EF3CA), 0x00)
        finally:
            c.close()

    def test_06_lakesnes_chest_170_and_shipc3(self):
        """lakesnes-indicative pending Mesen confirmation."""
        rom = bytearray(self.rom_bytes)
        struct.pack_into("<HB", rom, OOSX_CHESTS_PC + 170 * 3, 0x0128, 0x4B)
        struct.pack_into("<H", rom, snes_to_pc(0x01EBF6), 0x0201)  # 171 * 3

        c = self._cpu(bytes(rom))
        try:
            # Open chest #170 in Room $0128 (small chest #0: A=$58, Y=0, X=0)
            c.clear_ram()
            c.word(0x7E00A0, 0x0128)
            c.word(0x7E06E0, 0x0128)  # chest object room word in room buffer
            c.add_rtl_stub(0x02B929, "Underworld_FlagRoomData_Quadrants")
            c.call(0x01EB66, a=0x0058, x=0x0000, y=0x0000, m8=True, x8=True, db=0x01, long_call=True)
            self.assertIn("Underworld_FlagRoomData_Quadrants", c.stub_hits)
            self.assertEqual(c.get(0x7E000C), 0x4B)
            self.assertEqual(c.get16(0x7E0402), 0x0100)  # RoomFlagMask[0] = $0100
            self.assertEqual(c.get16(0x7E0072), 0x0128)

            # Ship C3 Boss Key fallback still works with active chest length $0201
            c.clear_ram()
            c.word(0x7E00A0, 0x00C3)
            c.put(0x7EF44C, 0x01)  # ShipC3PlateFlags solved
            c.call(0x01EB66, a=0x0058, x=0x0000, y=0x0000, m8=True, x8=True, db=0x01, long_call=True)
            self.assertIn("Underworld_FlagRoomData_Quadrants", c.stub_hits)
            self.assertEqual(c.get(0x7E000C), 0x32)  # Boss Key
        finally:
            c.close()

    def test_07_lakesnes_dungeon_1c_1e_keys_sram_receipt_death_map_palace(self):
        """lakesnes-indicative pending Mesen confirmation."""
        c = self._cpu()
        try:
            sram_keys_1c = self.labels["Oracle_KeysDungeon1C"]
            sram_keys_1e = self.labels["Oracle_KeysDungeon1E"]
            sram_games_1c = self.labels["Oracle_GamesDungeon1C"]
            sram_games_1e = self.labels["Oracle_GamesDungeon1E"]
            self.assertEqual((sram_keys_1c, sram_keys_1e, sram_games_1c, sram_games_1e), (0x7EF450, 0x7EF451, 0x7EF452, 0x7EF454))

            # 1. Small keys save/load for $1C and $1E with FishingRod ($7EF38A) & Bananas ($7EF38B) safe
            c.clear_ram()
            c.put(0x7EF38A, 0x5A)
            c.put(0x7EF38B, 0x7B)
            c.put(0x7EF36F, 0x04)
            c.put(0x7E040C, 0x1C)
            c.call(0x02A1C7, m8=True, x8=True, db=0x02, long_call=True)
            self.assertEqual(c.get(0x7EF450), 0x04)
            self.assertEqual(c.get(0x7EF38A), 0x5A)
            self.assertEqual(c.get(0x7EF38B), 0x7B)

            # GameOver site ($09:F571) saves $1E cleanly and branches to $09:F588
            c.put(0x7EF36F, 0x02)
            c.put(0x7E040C, 0x1E)
            stopped_go = c.run_until(0x09F571, {0x09F588}, m8=True, x8=True, db=0x09)
            self.assertEqual(stopped_go, 0x09F588)
            self.assertEqual(c.get(0x7EF451), 0x02)
            self.assertEqual(c.get(0x7EF38B), 0x7B)

            # Load sites $02:824D & $02:9B27 restore $1C -> A before RebuildHUD_Keys
            for site, end_pc in ((0x02824D, 0x028260), (0x029B27, 0x029B3A)):
                c.put(0x7EF36F, 0x00)
                c.put(0x7E040C, 0x1C)
                stopped_ld = c.run_until(site, {end_pc}, m8=True, x8=True, db=0x02)
                self.assertEqual(stopped_ld, end_pc)
                self.assertEqual(c.cpu.a & 0xFF, 0x04)

            # 2. Death counter SaveDeathCount ($00:F9DD) stores $1C/$1E into $7EF452/$7EF454
            c.put(0x7E040C, 0x1C)
            c.word(0x7EF403, 0x0007)
            c.call(0x00F9DD, m8=True, x8=True, db=0x00, long_call=True)
            self.assertEqual(c.get16(0x7EF452), 0x0007)
            self.assertEqual(c.get16(0x7EF403), 0x0000)

            c.put(0x7E040C, 0x1E)
            c.word(0x7EF403, 0x0009)
            c.call(0x00F9DD, m8=True, x8=True, db=0x00, long_call=True)
            self.assertEqual(c.get16(0x7EF454), 0x0009)
            self.assertEqual(c.get16(0x7EF403), 0x0000)

            # Out-of-dungeon $FF must not corrupt SRAM
            c.put(0x7E040C, 0xFF)
            c.word(0x7EF403, 0x0003)
            c.call(0x00F9DD, m8=True, x8=True, db=0x00, long_call=True)
            self.assertEqual(c.get16(0x7EF403), 0x0000)
            self.assertEqual(c.get16(0x7EF452), 0x0007)
            self.assertEqual(c.get16(0x7EF454), 0x0009)

            # 3. Full SRAM save ($00:894A) -> cold WRAM wipe -> reload ($0C:CFBB) preserves $1C/$1E
            c.put(0x7EF3E5, 0xAA)
            c.put(0x7EF3E6, 0x55)
            c.cart_sram[0x1FFE] = 0x00
            c.cart_sram[0x1FFF] = 0x00
            c.call(0x00894A, m8=True, x8=True, db=0x00, long_call=True)
            c.clear_ram()
            self.assertEqual(c.get(0x7EF450), 0x00)
            c.word(0x7E0000, 0x0000)
            c.add_rtl_stub(0x0CD00E, "CopySaveDone")
            c.call(0x0CCFBB, m8=True, x8=True, db=0x0C, long_call=True)
            self.assertEqual(c.get(0x7EF450), 0x04)
            self.assertEqual(c.get(0x7EF451), 0x02)
            self.assertEqual(c.get16(0x7EF452), 0x0007)
            self.assertEqual(c.get16(0x7EF454), 0x0009)
            self.assertEqual(c.get(0x7EF38A), 0x5A)
            self.assertEqual(c.get(0x7EF38B), 0x7B)

            # 4. ItemReceiptMask helper ($09:86AE hook / OOSX_LoadItemReceiptMask)
            fn_mask = self.labels["Oracle_OOSX_LoadItemReceiptMask"]
            for dgn_id, exp_mask in ((0x00, 0x8000), (0x1C, 0x0002), (0x1E, 0x0001), (0xFF, 0x0000)):
                c.call(fn_mask, x=dgn_id, m8=True, x8=True, long_call=True)
                self.assertEqual(c.cpu.a & 0xFFFF, exp_mask, f"dgn=${dgn_id:02X}")
                self.assertFalse(c.cpu.mf)
                self.assertTrue(c.cpu.xf)

            # 5. CheckForTingleMaps blocks $1C, $1E, $FF (Z=1) and permits $00 (Z=0)
            fn_tingle = self.labels["Oracle_CheckForTingleMaps"]
            for dgn_id, expect_z in ((0x00, False), (0x1C, True), (0x1E, True), (0xFF, True)):
                c.put(0x7E040C, dgn_id)
                c.call(fn_tingle, m8=True, x8=True, db=0x02, long_call=True)
                self.assertEqual(bool(c.cpu.z), expect_z, f"CheckForTingleMaps dgn=${dgn_id:02X}")

            # 6. CheckPalaceItemPossession rejects $1C, $1E, $FF cleanly ($02=0, $03=0)
            fn_palace = self.labels["Oracle_CheckPalaceItemPossession"]
            for dgn_id in (0x1C, 0x1E, 0xFF):
                c.put(0x7E040C, dgn_id)
                c.put(0x7E0002, 0xAA)
                c.put(0x7E0003, 0xAA)
                c.call(fn_palace, m8=True, x8=True, db=(fn_palace >> 16), long_call=False)
                self.assertEqual((c.get(0x7E0002), c.get(0x7E0003)), (0, 0), f"palace dgn=${dgn_id:02X}")
        finally:
            c.close()


if __name__ == "__main__":
    unittest.main()

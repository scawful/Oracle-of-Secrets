"""Compiled resource-body boundaries, CPU/DMA runtime proofs, and Sea Zora BG4 compilation tests."""
from pathlib import Path
import ctypes as C
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest

TESTS_DIR = Path(__file__).resolve().parents[3] / 'Tests'
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(TESTS_DIR))
import lyra_native_loaders as N
import special_overworld_resources as R
from special_overworld_resident_abi import TRANSFER_CONSTANTS
from _lakesnes_cache import load_lakesnes_lib
from d4_compiled_fight_check import Cpu

ROOT = Path(__file__).resolve().parents[3]
ASSEMBLER = shutil.which('asar')


def constants(capacity=192):
    values = dict(SPECIAL_OVERWORLD_NATIVE=1,
                  SPECIAL_OVERWORLD_RESIDENT_ENABLED=1,
                  SPECIAL_OVERWORLD_RESOURCES_ENABLED=1,
                  SPECIAL_OVERWORLD_RESIDENT_FIRST=128,
                  SPECIAL_OVERWORLD_RESIDENT_END=capacity,
                  SPECIAL_OVERWORLD_RESOURCE_CODE_BASE=N.RESIDENT_RESOURCE_CODE_BASE,
                  SPECIAL_OVERWORLD_RESOURCE_CODE_END=N.RESIDENT_RESOURCE_CODE_LIMIT,
                  SPECIAL_OVERWORLD_TRANSFER_DIRECTORY=0x4E8000,
                  LYRA_CURRENT_RESIDENT_ANIMATION_DIRECTORY=0x4E9000)
    values.update({'GfxRT_' + key: value for key, value in TRANSFER_CONSTANTS.items()})
    values.update(GfxRT_Bank=0x4E, GfxRT_ParentCount=capacity)
    return values


def assemble(directory, values):
    directory = Path(directory)
    rom, asm, symbols = (directory / name for name in ('probe.sfc', 'probe.asm', 'probe.sym'))
    original = bytes([0xCC]) * 0x400000
    rom.write_bytes(original)
    text = 'lorom\nOracle_SpecialOverworldMainCache = $7E1E88\n'
    text += ''.join(f'!{key} = ${value:X}\n' for key, value in values.items())
    text += f'incsrc "{ROOT / "Overworld/special_overworld_graphics.asm"}"\n'
    asm.write_text(text)
    result = subprocess.run([ASSEMBLER, '--no-title-check', '--fix-checksum=off',
                             '--symbols=wla', f'--symbols-path={symbols}', str(asm), str(rom)],
                            capture_output=True, text=True)
    labels = {}
    if symbols.exists():
        labels = {name: int(bank + offset, 16) for bank, offset, name in re.findall(
            r'^([0-9A-Fa-f]{2}):([0-9A-Fa-f]{4})\s+(\w+)$', symbols.read_text(), re.M)}
    return result, original, rom.read_bytes(), labels


@unittest.skipUnless(ASSEMBLER, 'Asar required for resource-body checks')
class SpecialOverworldGraphicsTest(unittest.TestCase):
    def test_disabled_body_is_byte_identical(self):
        with tempfile.TemporaryDirectory() as directory:
            result, original, image, _ = assemble(directory, {})
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(image, original)

    def test_both_capacities_fit_only_the_assigned_code_interval(self):
        for capacity in (160, 192):
            with self.subTest(capacity=capacity), tempfile.TemporaryDirectory() as directory:
                result, original, image, labels = assemble(directory, constants(capacity))
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertNotIn('W65816_yy_x_does_not_exist', result.stderr)
                self.assertEqual(result.stderr.strip(), '')
                first = labels['Oracle_SpecialOverworldGraphicsCodeStart']
                end = labels['Oracle_SpecialOverworldGraphicsCodeEnd']
                self.assertEqual(first, N.RESIDENT_RESOURCE_CODE_BASE)
                self.assertLessEqual(end, N.RESIDENT_RESOURCE_CODE_LIMIT)
                lo, hi = N.pc(first), N.pc(first) + end - first
                self.assertEqual(image[:lo], original[:lo])
                self.assertEqual(image[hi:], original[hi:])
                for suffix in ('GraphicsNormalLoad', 'GraphicsInvalidateCache',
                               'GraphicsResetMainCache', 'GraphicsResolveSheet',
                               'GraphicsStageMain', 'GraphicsStageAux',
                               'AnimationForceTransition', 'AnimationStage',
                               'AnimationDecompress'):
                    self.assertTrue(first <= labels['Oracle_SpecialOverworld' + suffix] < end)

    def test_unbound_mismatched_and_unmapped_contracts_refuse(self):
        for key, value in (('SPECIAL_OVERWORLD_RESIDENT_END', 224),
                           ('GfxRT_ParentCount', 160),
                           ('GfxRT_HeaderSize', 21),
                           ('SPECIAL_OVERWORLD_RESOURCE_CODE_BASE', 0x7EC800),
                           ('SPECIAL_OVERWORLD_TRANSFER_DIRECTORY', 0x7E8000),
                           ('LYRA_CURRENT_RESIDENT_ANIMATION_DIRECTORY', 0x4EFF00),
                           ('LYRA_CURRENT_RESIDENT_ANIMATION_DIRECTORY', 0x14E9000),
                           ('SPECIAL_OVERWORLD_RESOURCE_CODE_END', None)):
            with self.subTest(key=key), tempfile.TemporaryDirectory() as directory:
                values = constants()
                if value is None:
                    del values[key]
                else:
                    values[key] = value
                result, _, _, _ = assemble(directory, values)
                self.assertNotEqual(result.returncode, 0)

    def test_current_source_joins_keep_native_conversion_and_upload_owners(self):
        text = (ROOT / 'Overworld/ZSCustomOverworld.asm').read_text()
        self.assertEqual(text.count('JSL Oracle_SpecialOverworldGraphicsStageMain'), 2)
        self.assertEqual(text.count('JSL Oracle_SpecialOverworldGraphicsStageAux'), 1)
        self.assertEqual(text.count('JSL Oracle_SpecialOverworldGraphicsResetMainCache'), 2)
        self.assertEqual(text.count('JSL Oracle_SpecialOverworldAnimationDecompress'), 6)
        self.assertIn('JSR.w PrepTransMainGFX\n                if !SPECIAL_OVERWORLD_RESOURCES_ENABLED', text)
        self.assertIn('JSL.l PrepTransAuxGFX\n        if !SPECIAL_OVERWORLD_RESOURCES_ENABLED', text)
        # The existing native 0400 animation DMA remains in its source owner.
        self.assertIn('LDA.w #$0400 : STA.w DMA.0_TransferSizeLow', text)
        body = (ROOT / 'Overworld/special_overworld_graphics.asm').read_text()
        self.assertIn('LDA.l $7E008A\n  CMP.w #!SPECIAL_OVERWORLD_RESIDENT_FIRST', body)
        self.assertNotIn('STA.l $7EC2FC', body)  # No native sprite-cache write.

    def _run_routine(self, image, labels, label_name, ram_init=None, *, x8=False):
        lib = load_lakesnes_lib(root=ROOT, cpu_cls=Cpu, optional=False)
        ram = bytearray(0x20000)
        if ram_init:
            for addr, val in ram_init.items():
                ram[addr - 0x7E0000] = val & 0xFF
        io = {}
        dma_transfers = []

        def read_cb(_ctx, addr):
            bank = (addr >> 16) & 0xFF
            lo = addr & 0xFFFF
            if bank in (0x7E, 0x7F):
                return ram[addr - 0x7E0000]
            if (bank & 0x7F) < 0x40 and lo < 0x2000:
                return ram[lo]
            if (bank & 0x7F) < 0x40 and 0x2100 <= lo <= 0x43FF:
                return io.get(lo, 0)
            if addr & 0x8000:
                pc = N.pc(addr)
                return image[pc] if pc < len(image) else 0
            return 0

        def write_cb(_ctx, addr, val):
            val &= 0xFF
            bank = (addr >> 16) & 0xFF
            lo = addr & 0xFFFF
            if bank in (0x7E, 0x7F):
                ram[addr - 0x7E0000] = val
                return
            if (bank & 0x7F) < 0x40 and lo < 0x2000:
                ram[lo] = val
                return
            if (bank & 0x7F) < 0x40 and 0x2100 <= lo <= 0x43FF:
                io[lo] = val
                if lo == 0x420B and (val & 0x01):
                    vram_word = io.get(0x2116, 0) | (io.get(0x2117, 0) << 8)
                    src = io.get(0x4302, 0) | (io.get(0x4303, 0) << 8) | (io.get(0x4304, 0) << 16)
                    sz = io.get(0x4305, 0) | (io.get(0x4306, 0) << 8)
                    dma_transfers.append((vram_word, src, sz))

        rcb = C.CFUNCTYPE(C.c_uint8, C.c_void_p, C.c_uint32)(read_cb)
        wcb = C.CFUNCTYPE(None, C.c_void_p, C.c_uint32, C.c_uint8)(write_cb)
        icb = C.CFUNCTYPE(None, C.c_void_p, C.c_bool)(lambda *_: None)
        ptr = lib.cpu_init(None, rcb, wcb, icb)
        cpu = ptr.contents

        # Seed sentinel RTL at $23:7000 and caller DP bytes $00..$0B
        ram[0x01FF] = 0x23
        ram[0x01FE] = 0x6F
        ram[0x01FD] = 0xFF
        entry = labels[label_name]
        cpu.a = 0xB55A
        cpu.x = 0x0034 if x8 else 0x1234
        cpu.y = 0x0078 if x8 else 0x5678
        cpu.db = 0x00
        cpu.dp = 0x0000
        cpu.mf = True
        cpu.xf = x8
        cpu.e = False
        cpu.sp = 0x01FC
        cpu.k = entry >> 16
        cpu.pc = entry & 0xFFFF

        for _ in range(50000):
            if ((cpu.k << 16) | cpu.pc) == 0x237000:
                self.assertEqual(cpu.sp, 0x01FF)
                return cpu, ram, dma_transfers
            lib.cpu_runOpcode(ptr)
        raise AssertionError(f'{label_name} exceeded step limit')

    def test_cove_tree_arrival_uses_staging_instead_of_direct_dma(self):
        with tempfile.TemporaryDirectory() as directory:
            result, _, image, labels = assemble(directory, constants())
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            rom = bytearray(image)
            directory_pc = N.pc(0x4E8000)
            struct.pack_into('<H', rom, directory_pc + 0x81 * 2, 0x8180)
            struct.pack_into('<HHBB', rom, directory_pc + 0x180, 1, 0x8196, 1, 3)
            struct.pack_into('<HH', rom, directory_pc + 0x180 + 13, 1, 0x819D)
            rom[directory_pc + 0x196 : directory_pc + 0x1A5] = bytes.fromhex(
                '00804f00200004' '00804f00207f0004')
            pixels = bytes(range(256)) * 4
            rom[N.pc(0x4F8000) : N.pc(0x4F8000) + len(pixels)] = pixels
            expected_dma = [(0x2000, 0x4F8000, 0x0400)]

            cases = (
                (0x0B, 0x1A, 0x82, []),
                (0x0B, 0x1A, 0x81, expected_dma),
                (0x08, 0x01, 0x82, expected_dma),
            )
            for module, submodule, entry, expected in cases:
                with self.subTest(module=module, submodule=submodule, entry=entry):
                    cpu, ram, dmas = self._run_routine(
                        rom, labels, 'Oracle_SpecialOverworldGraphicsNormalLoad',
                        ram_init={0x7E0010: module, 0x7E0011: submodule, 0x7E008A: 0x81,
                                  0x7E00A0: entry, 0x7E00A1: 0x01, 0x7E04CB: 0x22},
                        x8=True,
                    )
                    self.assertEqual(dmas, expected)
                    self.assertEqual((cpu.a, cpu.x, cpu.y, cpu.db, cpu.dp), (0xB55A, 0x34, 0x78, 0, 0))
                    self.assertTrue(cpu.mf and cpu.xf)
                    self.assertEqual((ram[0x04CB], ram[0x1E88]), (0xFF, 0x22))

            _, ram, dmas = self._run_routine(
                rom, labels, 'Oracle_SpecialOverworldGraphicsStageMain',
                ram_init={0x7E008A: 0x81}, x8=True,
            )
            self.assertEqual(dmas, [])
            self.assertEqual(ram[0x12000 : 0x12000 + len(pixels)], pixels)

    def test_normal_load_accepts_bg_and_protects_both_obj_pages(self):
        with tempfile.TemporaryDirectory() as directory:
            result, _, image, labels = assemble(directory, constants())
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            rom = bytearray(image)
            # Build SharedGraphics22B directory in Bank $4E ($4E:8000) for area $90:
            origin = 0x4E8000
            pc0 = N.pc(origin)
            profile_off = 192 * 2
            normal_off = profile_off + 22
            records = [
                (0x4F8000, 0x2000, 0x1000),  # first BG character
                (0x4F9000, 0x3800, 0x1000),  # ends exactly at OBJ page 0
                (0x4FA000, 0x1FF0, 0x0020),  # < $2000 tilemap protected -> skip
                (0x4FA000, 0x3FFF, 0x0004),  # crosses into OBJ page 0
                (0x4FA000, 0x4000, 0x0020),  # starts in OBJ page 0
                (0x4FA000, 0x5000, 0x0100),  # >= $5000 OBJ CHR protected -> skip
                (0x4FA000, 0x2000, 0x0000),  # zero-length (would DMA 64KB) -> skip
                (0x4FA000, 0x2000, 0x0003),  # odd byte length -> skip
            ]
            struct.pack_into('<H', rom, pc0 + 0x90 * 2, (origin + profile_off) & 0xFFFF)
            header = bytearray(22)
            struct.pack_into('<HHBB', header, 0, len(records), (origin + normal_off) & 0xFFFF, 0, 3)
            rom[pc0 + profile_off : pc0 + normal_off] = header
            for idx, (src, vram_w, cnt) in enumerate(records):
                off = pc0 + normal_off + idx * 7
                rom[off : off + 3] = src.to_bytes(3, 'little')
                struct.pack_into('<HH', rom, off + 3, vram_w, cnt)

            cpu, ram, dmas = self._run_routine(
                bytes(rom),
                labels,
                'Oracle_SpecialOverworldGraphicsNormalLoad',
                ram_init={0x7E001B: 0x00, 0x7E008A: 0x90, 0x7E0000: 0x42, 0x7E0005: 0x99},
            )
            self.assertEqual(dmas, [(0x2000, 0x4F8000, 0x1000), (0x3800, 0x4F9000, 0x1000)])
            self.assertEqual(cpu.a, 0xB55A)
            self.assertEqual(cpu.x, 0x1234)
            self.assertEqual(cpu.y, 0x5678)
            self.assertEqual(ram[0], 0x42)
            self.assertEqual(ram[5], 0x99)

            cpu8, ram8, dmas8 = self._run_routine(
                bytes(rom),
                labels,
                'Oracle_SpecialOverworldGraphicsNormalLoad',
                ram_init={0x7E001B: 0x00, 0x7E008A: 0x90, 0x7E0000: 0x42, 0x7E0005: 0x99},
                x8=True,
            )
            self.assertEqual(dmas8, [(0x2000, 0x4F8000, 0x1000), (0x3800, 0x4F9000, 0x1000)])
            self.assertEqual(cpu8.a, 0xB55A)
            self.assertEqual(cpu8.x, 0x0034)
            self.assertEqual(cpu8.y, 0x0078)
            self.assertEqual(ram8[0], 0x42)
            self.assertEqual(ram8[5], 0x99)

    def test_stage_main_keeps_decompb_7f4000_untouched(self):
        with tempfile.TemporaryDirectory() as directory:
            result, _, image, labels = assemble(directory, constants())
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            rom = bytearray(image)
            origin = 0x4E8000
            pc0 = N.pc(origin)
            profile_off = 192 * 2
            staging_off = profile_off + 22
            src_pc = N.pc(0x4F8000)
            rom[src_pc : src_pc + 4] = b'\x11\x22\x33\x44'
            rom[src_pc + 4 : src_pc + 8] = b'\xAA\xBB\xCC\xDD'
            records = [
                (0x4F8000, 0x7F2000, 4),  # valid StageMain < $7F:4000
                (0x4F8004, 0x7F4000, 4),  # >= $7F:4000 DECOMPB must skip
            ]
            struct.pack_into('<H', rom, pc0 + 0x90 * 2, (origin + profile_off) & 0xFFFF)
            header = bytearray(22)
            struct.pack_into('<HH', header, 13, len(records), (origin + staging_off) & 0xFFFF)
            rom[pc0 + profile_off : pc0 + staging_off] = header
            for idx, (src, dst, cnt) in enumerate(records):
                off = pc0 + staging_off + idx * 8
                rom[off : off + 3] = src.to_bytes(3, 'little')
                rom[off + 3 : off + 6] = dst.to_bytes(3, 'little')
                struct.pack_into('<H', rom, off + 6, cnt)

            _, ram, _ = self._run_routine(
                bytes(rom),
                labels,
                'Oracle_SpecialOverworldGraphicsStageMain',
                ram_init={
                    0x7E001B: 0x00, 0x7E008A: 0x90,
                    0x7F4000: 0xDE, 0x7F4001: 0xAD, 0x7F4002: 0xBE, 0x7F4003: 0xEF,
                },
            )
            self.assertEqual(bytes(ram[0x012000:0x012004]), b'\x11\x22\x33\x44')
            self.assertEqual(bytes(ram[0x014000:0x014004]), b'\xDE\xAD\xBE\xEF')

    def test_compile_sea_zora_bg4_area_opt_in_and_normal_dma_execution(self):
        sz_root = ROOT / 'Data/graphics/sea_zora_domain/imports'
        packs_90 = [sz_root / 'fish_house/bg4', sz_root / 'sluice/bg4', sz_root / 'lake_ladder/bg4']
        compiled = R.compile_area_4bpp_bg4_records(
            0x90, packs_90, start_ch=180, source_base_address=0x4F8000, directory_origin=0x4E8000
        )
        self.assertEqual(compiled['total_characters'], 254)
        self.assertEqual(compiled['total_bytes'], 254 * 32)
        self.assertEqual(compiled['cache_mask'], 0b01111100)
        # ch 180..191 occupy the tail of the third main sheet. ch 192 starts
        # the first auxiliary sheet at a different, noncontiguous WRAM base.
        first, second = compiled['staging_records'][:2]
        self.assertEqual((first['wram_address'], first['byte_count']), (0x7F3680, 12 * 32))
        self.assertEqual(second['wram_address'], 0x7F0000)
        self.assertEqual([a['resource_id'] for a in compiled['allocations']],
                         ['hut', 'stone', 'hut', 'lock', 'wood'])
        self.assertEqual(compiled['allocations'][0]['vram_word_address'], 0x2B40)
        self.assertEqual(compiled['end_ch'], 180 + 254)

        # Reject even a single allocated character on OBJ page 0.
        with self.assertRaisesRegex(ValueError, 'BG4_VRAM_OVERFLOW'):
            R.compile_area_4bpp_bg4_records(
                0x98,
                [sz_root / 'silver_gate/bg4'],
                start_ch=512,
            )

        with self.assertRaisesRegex(ValueError, 'BG4_ANIMATION_OVERLAP'):
            R.compile_area_4bpp_bg4_records(0x90, [sz_root / 'fish_house/bg4'], start_ch=400)
        with self.assertRaisesRegex(ValueError, 'BG4_DIRECTORY_PAYLOAD_OVERLAP'):
            R.compile_area_4bpp_bg4_records(0x90, packs_90, start_ch=180,
                                            source_base_address=0xCE8000, directory_origin=0x4E8000)

        # Assemble real graphics driver and verify area $90 DMAs all 254 4bpp tiles while $91 skips
        with tempfile.TemporaryDirectory() as directory:
            result, _, image, labels = assemble(directory, constants())
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            rom = bytearray(image)
            dir_pc = N.pc(compiled['directory_origin'])
            src_pc = N.pc(compiled['source_base_address'])
            rom[dir_pc : dir_pc + len(compiled['directory_bytes'])] = compiled['directory_bytes']
            rom[src_pc : src_pc + len(compiled['payload_bytes'])] = compiled['payload_bytes']

            _, _, dmas_90 = self._run_routine(
                bytes(rom), labels, 'Oracle_SpecialOverworldGraphicsNormalLoad',
                ram_init={0x7E001B: 0x00, 0x7E008A: 0x90},
            )
            self.assertEqual(len(dmas_90), len(compiled['normal_records']))
            self.assertEqual(sum(sz for _, _, sz in dmas_90), 254 * 32)
            self.assertEqual(dmas_90[0][0], 0x2B40)
            self.assertEqual(dmas_90[-1][0] + dmas_90[-1][2] // 2, 0x2000 + (180 + 254) * 16)

            for stage, lower, upper in (('StageMain', 0x7F2000, 0x7F4000),
                                        ('StageAux', 0x7F0000, 0x7F2000)):
                _, ram, _ = self._run_routine(
                    bytes(rom), labels, 'Oracle_SpecialOverworldGraphics' + stage,
                    ram_init={0x7E001B: 0, 0x7E008A: 0x90})
                for record in compiled['staging_records']:
                    dest = record['wram_address']
                    if lower <= dest < upper:
                        count = record['byte_count']
                        src = N.pc(record['source_address'])
                        self.assertEqual(ram[dest - 0x7E0000:dest - 0x7E0000 + count],
                                         rom[src:src + count])

            _, _, dmas_91 = self._run_routine(
                bytes(rom), labels, 'Oracle_SpecialOverworldGraphicsNormalLoad',
                ram_init={0x7E001B: 0x00, 0x7E008A: 0x91},
            )
            self.assertEqual(dmas_91, [])


if __name__ == '__main__':
    unittest.main()

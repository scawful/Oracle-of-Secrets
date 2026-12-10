from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

GENERATE_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = GENERATE_DIR.parents[1]
sys.path.insert(0, str(GENERATE_DIR))

from generate_hack_manifest import (  # noqa: E402
    ExactSpan,
    compute_exact_protected_regions,
    CUSTOM_COLLISION_DATA_END_PC,
    CUSTOM_COLLISION_DATA_START_PC,
    CUSTOM_COLLISION_POINTER_TABLE_PC,
    DUNGEON_MESSAGE_IDS_PC,
    DUNGEON_ROOM_COUNT,
    OBJECT_ROOM_COUNT,
    OBJECT_DATA_REGIONS_PC,
    OBJECT_TABLE_POINTER_OPERAND_PC,
    POT_BANK_LOADER_PC,
    POT_BANK_OPERAND_PC,
    POT_DATA_START_PC,
    POT_DATA_END_PC,
    POT_EXPANDED_BANK,
    POT_EXPANDED_DATA_START_PC,
    POT_EXPANDED_PAD_SENTINEL_PC,
    POT_PAD_WORD_COUNT,
    POT_PAD_WORDS_PC,
    POT_POINTER_TABLE_PC,
    ROOM_HEADER_BANK_PC,
    ROOM_HEADER_POINTER_PC,
    SPRITE_DATA_END_PC,
    SPRITE_TABLE_POINTER_OPERAND_PC,
    ManifestGenerationError,
    BOUNDED_HOOKS_BEFORE_NATIVE_AUTHORING_METADATA,
    BOUNDED_HOOKS_BEFORE_OW_PALETTE_TABLES,
    _physical_org_address,
    _validate_expanded_hooks_disjoint_from_editor_regions,
    _pc_to_snes,
    _snes_to_pc,
    _strict_lorom_to_pc,
    collect_reachable_asm_sources,
    compute_protected_regions,
    derive_dungeon_stream_regions,
    derive_editor_managed_regions,
    generate_manifest,
    scan_bank_ownership,
    scan_room_tags,
)
from dungeon_room_layout import METADATA_PC, V2_BASE, V2_COUNT
from generate_hooks_json import HookEntry, scan_hooks, scan_org_directives  # noqa: E402
import generate_hooks_json  # noqa: E402
from asm_source import (  # noqa: E402
    SourceGraphError,
    collect_reachable_asm_sources as collect_shared_sources,
)
from export_yazeproj_bundle import (  # noqa: E402
    PORTABLE_BUILD_COMMAND,
    PORTABLE_HACK_MANIFEST,
    validate_desktop_project_contract,
    validate_oracle_project_contract,
    verify_bundle,
    write_bundle_hack_manifest,
    write_ios_manifest,
    write_project_file,
)


def _generate_repo_manifest() -> dict:
    """Inspect repo sources regardless of whether Roms/oos168.sfc is absent, Rev-3/4, or Rev-5."""
    try:
        return generate_manifest(REPO_ROOT)
    except ManifestGenerationError as exc:
        if "revision3 or revision4" not in str(exc):
            raise
        return generate_manifest(REPO_ROOT, experimental_page_tile16=True)


class ManifestFixture:
    def __init__(self) -> None:
        self._temp = tempfile.TemporaryDirectory()
        self.root = Path(self._temp.name)

    def close(self) -> None:
        self._temp.cleanup()

    def write_text(self, relative: str, text: str) -> Path:
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def write_dev_rom(
        self,
        duplicate_room: int | None = None,
        pot_bank: int = 0x01,
        rom_size: int | None = None,
    ) -> Path:
        if rom_size is None:
            rom_size = 0x400000 if pot_bank != 0x01 else 0x200000
        data = bytearray(rom_size)

        object_table_pc = 0xF8000
        data[OBJECT_TABLE_POINTER_OPERAND_PC : OBJECT_TABLE_POINTER_OPERAND_PC + 3] = (
            _pc_to_snes(object_table_pc).to_bytes(3, "little")
        )
        for room_id in range(OBJECT_ROOM_COUNT):
            pointer_pc = object_table_pc + room_id * 3
            data[pointer_pc : pointer_pc + 3] = _pc_to_snes(0x50000).to_bytes(
                3, "little"
            )
        data[0x50000 : 0x50008] = b"\x00\x00\xFF\xFF\xFF\xFF\xFF\xFF"
        # Seed the 10-byte shared empty placeholder at $1F:8780 (PC 0xF8780)
        # used by unpopulated OOSR rooms ($012C/$012D/$012E/$013F).
        data[0xF8780 : 0xF878A] = bytes.fromhex("0000fffffffff0ffffff")

        sprite_table_pc = 0x4D2B2
        data[SPRITE_TABLE_POINTER_OPERAND_PC : SPRITE_TABLE_POINTER_OPERAND_PC + 2] = (
            _pc_to_snes(sprite_table_pc) & 0xFFFF
        ).to_bytes(2, "little")
        for room_id in range(DUNGEON_ROOM_COUNT):
            pointer_pc = sprite_table_pc + room_id * 2
            data[pointer_pc : pointer_pc + 2] = (0xD502).to_bytes(2, "little")
        data[0x4D502 : 0x4D504] = b"\x00\xFF"

        # RevealPotItem bank loader: LDA.w #$00bb at $01:E6C7.
        data[POT_BANK_LOADER_PC : POT_BANK_LOADER_PC + 3] = bytes(
            [0xA9, pot_bank, 0x00]
        )
        pot_data_pc = (
            POT_DATA_START_PC if pot_bank == 0x01 else POT_EXPANDED_DATA_START_PC
        )
        for room_id in range(DUNGEON_ROOM_COUNT):
            pointer_pc = POT_POINTER_TABLE_PC + room_id * 2
            data[pointer_pc : pointer_pc + 2] = (
                _pc_to_snes(pot_data_pc) & 0xFFFF
            ).to_bytes(2, "little")
        data[pot_data_pc : pot_data_pc + 2] = b"\xFF\xFF"
        if pot_bank != 0x01:
            # Migrated layout: pad words point at the reserved FFFF.
            data[
                POT_EXPANDED_PAD_SENTINEL_PC : POT_EXPANDED_PAD_SENTINEL_PC + 2
            ] = b"\xFF\xFF"
            for slot in range(POT_PAD_WORD_COUNT):
                pad_pc = POT_PAD_WORDS_PC + slot * 2
                data[pad_pc : pad_pc + 2] = (0xFFFE).to_bytes(2, "little")

        header_table_pc = 0x110000
        header_table_snes = _pc_to_snes(header_table_pc)
        data[ROOM_HEADER_POINTER_PC : ROOM_HEADER_POINTER_PC + 3] = (
            header_table_snes.to_bytes(3, "little")
        )
        data[ROOM_HEADER_BANK_PC] = 0x22

        first_header_offset = 0x8280
        for room_id in range(DUNGEON_ROOM_COUNT):
            source_room = (
                duplicate_room - 1
                if duplicate_room is not None and room_id == duplicate_room
                else room_id
            )
            header_offset = first_header_offset + source_room * 14
            pointer_pc = header_table_pc + room_id * 2
            data[pointer_pc : pointer_pc + 2] = header_offset.to_bytes(2, "little")

        message_end = DUNGEON_MESSAGE_IDS_PC + DUNGEON_ROOM_COUNT * 2
        self.assert_span_fits(data, DUNGEON_MESSAGE_IDS_PC, message_end)

        data[
            CUSTOM_COLLISION_POINTER_TABLE_PC : CUSTOM_COLLISION_POINTER_TABLE_PC + 3
        ] = _pc_to_snes(CUSTOM_COLLISION_DATA_START_PC).to_bytes(3, "little")
        data[CUSTOM_COLLISION_DATA_START_PC : CUSTOM_COLLISION_DATA_START_PC + 4] = (
            b"\xf0\xf0\xff\xff"
        )

        rom_path = self.root / "Roms" / "oos168.sfc"
        rom_path.parent.mkdir(parents=True, exist_ok=True)
        rom_path.write_bytes(data)
        return rom_path

    @staticmethod
    def write_rom_value(
        rom_path: Path,
        offset: int,
        value: int,
        size: int,
    ) -> None:
        data = bytearray(rom_path.read_bytes())
        data[offset:offset + size] = value.to_bytes(size, "little")
        rom_path.write_bytes(data)

    @staticmethod
    def assert_span_fits(data: bytes, start: int, end: int) -> None:
        if not 0 <= start < end <= len(data):
            raise AssertionError(
                f"Fixture span [0x{start:X}, 0x{end:X}) does not fit"
            )



class RoomTagMappingTest(unittest.TestCase):
    def setUp(self) -> None:
        self.fixture = ManifestFixture()
        self.fixture.write_text("Oracle_main.asm", 'incsrc "Dungeons/tags.asm"\n')

    def tearDown(self) -> None:
        self.fixture.close()

    def tags(self, source: str, defines=None, rom_data=None):
        self.fixture.write_text("Dungeons/tags.asm", source)
        options = {} if rom_data is None else {"rom_data": rom_data}
        return scan_room_tags(self.fixture.root, defines or {}, **options)

    def test_source_only_mapping_matches_us_dispatch_not_routine_spacing(self):
        tags = self.tags("".join(
            f"org $01CC{offset:02X} : JML Hook\n" for offset in range(0, 32, 4)
        ))
        self.assertEqual(
            [(tag["tag_id"], tag["address"]) for tag in tags],
            [("0x21", "0x01CC00"), ("0x23", "0x01CC04"),
             ("0x34", "0x01CC08"), ("0x35", "0x01CC0C"),
             ("0x36", "0x01CC10"), ("0x37", "0x01CC14"),
             ("0x39", "0x01CC18"), ("0x3A", "0x01CC1C")],
        )

    def test_source_only_maps_holes2_gateway_to_tag_24(self):
        tags = self.tags(
            "org $01CC89 : JML Socket ; @hook name=Socket\n"
            "org $01CC8D : JML NotAGateway\n"
        )
        self.assertEqual(
            [(tag["tag_id"], tag["address"], tag["name"]) for tag in tags],
            [("0x24", "0x01CC89", "Socket")],
        )

    def test_rom_vector_maps_holes2_gateway_only_when_vector_names_it(self):
        source = "org $01CC89 : JML Socket ; @hook name=Socket\n"
        data = bytearray(0xC2FD)
        data[0xC2C5:0xC2C7] = bytes.fromhex("89cc")
        self.assertEqual([tag["tag_id"] for tag in
                          self.tags(source, rom_data=bytes(data))], ["0x24"])
        data[0xC2C5:0xC2C7] = bytes.fromhex("8acc")
        self.assertEqual(self.tags(source, rom_data=bytes(data)), [])

    def test_bare_disabled_flag_is_not_advertised_as_active(self):
        tags = self.tags(
            "if !ENABLE_CART\norg $01CC14 : JML Cart ; @hook name=Cart\nendif\n",
            {"ENABLE_CART": 0},
        )
        self.assertEqual(tags[0]["tag_id"], "0x37")
        self.assertEqual(tags[0]["feature_flag"], "!ENABLE_CART")
        self.assertFalse(tags[0]["enabled"])

    def test_nested_endif_preserves_outer_disable(self):
        tags = self.tags(
            "if !ENABLE_OUTER == 1\nif !ENABLE_INNER\n"
            "db $00\nendif\norg $01CC08 : JML Crumble\nendif\n",
            {"ENABLE_OUTER": 0, "ENABLE_INNER": 1},
        )
        self.assertFalse(tags[0]["enabled"])
        self.assertEqual(tags[0]["feature_flag"], "!ENABLE_OUTER")

    def test_else_active_hook_wins_over_more_detailed_inactive_branch(self):
        tags = self.tags(
            "if !ENABLE_FIRST\n"
            "; A detailed inactive purpose\n"
            "org $01CC08 : JML First ; @hook name=First\n"
            "elseif !ENABLE_SECOND\n"
            "org $01CC08 : JML Second ; @hook name=Second\n"
            "else\norg $01CC08 : JML Last ; @hook name=Last\nendif\n",
            {"ENABLE_FIRST": 0, "ENABLE_SECOND": 1},
        )
        self.assertEqual(len(tags), 1)
        self.assertTrue(tags[0]["enabled"])
        self.assertEqual(tags[0]["name"], "Second")

    def test_rom_vectors_override_reference_and_preserve_aliases(self):
        data = bytearray(0xC2FD)
        for tag_id in (0x20, 0x22):
            pc = 0xC27D + tag_id * 2
            data[pc:pc + 2] = bytes.fromhex("08cc")
        tags = self.tags("org $01CC08 : JML Crumble\n", rom_data=bytes(data))
        self.assertEqual([tag["tag_id"] for tag in tags], ["0x20", "0x22"])

    def test_unmapped_rom_hook_does_not_fall_back_to_reference(self):
        self.assertEqual(self.tags("org $01CC08 : JML Crumble\n",
                                   rom_data=bytes(0xC2FD)), [])

    def test_truncated_vectors_are_rejected(self):
        with self.assertRaisesRegex(ManifestGenerationError,
                                    "room tag dispatch table PC span"):
            self.tags("org $01CC08 : JML Crumble\n", rom_data=bytes(0xC2FC))

    def test_source_only_does_not_invent_tags_for_routine_body_or_return(self):
        self.assertEqual(self.tags("org $01CC09\norg $01CC5A\n"), [])

    def test_manifest_separates_vectors_routines_and_unproven_free_slots(self):
        self.fixture.write_text("Dungeons/tags.asm", "org $01CC08 : JML Crumble\n")
        tags = generate_manifest(self.fixture.root)["room_tags"]
        self.assertEqual(tags["dispatch_table_start"], "0x01C27D")
        self.assertEqual(tags["dispatch_table_end"], "0x01C2FD")
        self.assertEqual(tags["dispatch_source"], "vanilla_us_reference")
        self.assertEqual(tags["routine_hooks_end"], "0x01CC20")
        self.assertEqual(tags["routine_hook_ranges"], [
            {"start": "0x01CC00", "end": "0x01CC20"},
            {"start": "0x01CC89", "end": "0x01CC8D"},
        ])
        self.assertEqual(tags["available_slots"], [])
        self.assertEqual(tags["tags"][0]["tag_id"], "0x34")

    def test_manifest_uses_selected_dev_rom_and_prefers_patched_vectors(self):
        self.fixture.write_text("Dungeons/tags.asm", "org $01CC08 : JML Crumble\n")
        dev = self.fixture.write_dev_rom()
        self.fixture.write_rom_value(dev, 0xC27D + 0x34 * 2, 0xCC08, 2)
        manifest = generate_manifest(self.fixture.root, dev_rom_path=dev)
        self.assertEqual(manifest["room_tags"]["dispatch_source"], "dev_rom")
        self.assertEqual(manifest["room_tags"]["tags"][0]["tag_id"], "0x34")
        patched = self.fixture.root / "Roms/patched.sfc"
        patched.write_bytes(dev.read_bytes())
        self.fixture.write_rom_value(patched, 0xC27D + 0x34 * 2, 0, 2)
        self.fixture.write_rom_value(patched, 0xC27D + 0x20 * 2, 0xCC08, 2)
        manifest = generate_manifest(self.fixture.root, rom_path=patched,
                                     dev_rom_path=dev)
        self.assertEqual(manifest["room_tags"]["dispatch_source"], "patched_rom")
        self.assertEqual(manifest["room_tags"]["tags"][0]["tag_id"], "0x20")


class GraphicsRelocationHolesTest(unittest.TestCase):
    def setUp(self):
        self.rom = bytearray(0x300000)

    def point_at(self, sheet, addr):
        for base, shift in [(0x4F80, 16), (0x505F, 8), (0x513E, 0)]:
            self.rom[base + sheet] = (addr >> shift) & 0xFF

    def test_compressed_and_raw_with_exact_alias(self):
        from generate_hack_manifest import _bank5d_relocation_holes
        from lz2 import stored

        self.point_at(0x0F, 0x5DA002)
        self.point_at(0x10, 0x5DA002)
        self.point_at(0x73, 0x5DE000)
        stream = stored(bytes(0x600))
        self.rom[0x2EA002:0x2EA002 + len(stream)] = stream
        self.assertEqual(_bank5d_relocation_holes(self.rom), [
            {"start": "0x5DA000", "end": "0x5DA002"},
            {"start": f"0x{0x5DA002 + len(stream):06X}", "end": "0x5DC000"},
            {"start": "0x5DE600", "end": "0x5DFC00"},
        ])

    def test_bad_stream_and_overlapping_raw_sheets_fail(self):
        from generate_hack_manifest import _bank5d_relocation_holes

        self.point_at(0x0F, 0x5DA000)
        self.rom[0x2EA000] = 0xFF
        with self.assertRaisesRegex(ManifestGenerationError, "Invalid relocated"):
            _bank5d_relocation_holes(self.rom)
        self.point_at(0x0F, 0)
        self.point_at(0x73, 0x5DA000)
        self.point_at(0x74, 0x5DA200)
        with self.assertRaisesRegex(ManifestGenerationError, "spans overlap"):
            _bank5d_relocation_holes(self.rom)


class LoRomConversionTest(unittest.TestCase):
    def test_wram_fastrom_mirrors_are_rejected(self) -> None:
        for address in (0xFE8000, 0xFF8000):
            with self.subTest(address=f"0x{address:06X}"):
                with self.assertRaisesRegex(
                    ManifestGenerationError, "WRAM or its FastROM mirror"
                ):
                    _strict_lorom_to_pc(address, "fixture pointer")
                with self.assertRaisesRegex(
                    ManifestGenerationError, "WRAM or its FastROM mirror"
                ):
                    _snes_to_pc(address)

    def test_pc_offsets_stop_before_wram_backed_window(self) -> None:
        self.assertEqual(_pc_to_snes(0x3EFFFF), 0x7DFFFF)
        self.assertEqual(
            _strict_lorom_to_pc(0x7DFFFF, "fixture pointer"),
            0x3EFFFF,
        )
        for address in (0x3F0000, 0x3FFFFF):
            with self.subTest(address=f"0x{address:X}"):
                with self.assertRaisesRegex(
                    ManifestGenerationError, "outside canonical ROM-backed LoROM"
                ):
                    _pc_to_snes(address)

    def test_fastrom_tail_rom_banks_omitted_from_owned_banks(self) -> None:
        self.assertEqual(_physical_org_address(0xFE8000), 0xFE8000)
        self.assertEqual(_physical_org_address(0xFF8000), 0xFF8000)
        with self.assertRaisesRegex(
            ManifestGenerationError, "WRAM or its FastROM mirror"
        ):
            _physical_org_address(0xFE0000)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            asm_path = root / "wardrobe_fixture.asm"
            asm_path.write_text(
                "org $7E2100\norg $758000\norg $FE8000\norg $FF8000\n",
                encoding="utf-8",
            )
            banks = {
                entry["bank"]: entry
                for entry in scan_bank_ownership(root, [asm_path])
            }
            self.assertEqual(banks["0x7E"]["ownership"], "ram")
            self.assertIn("0x75", banks)
            self.assertNotIn("0xFE", banks)
            self.assertNotIn("0xFF", banks)


class ReachableSourceTest(unittest.TestCase):
    def setUp(self) -> None:
        self.fixture = ManifestFixture()

    def tearDown(self) -> None:
        self.fixture.close()

    def native_entry(self):
        self.fixture.write_text('Util/macros.asm', '!SPECIAL_OVERWORLD_NATIVE = 0\n')
        self.fixture.write_text('Oracle_main.asm',
                                'incsrc "Util/macros.asm"\n'
                                'if read4($28F000) == $4F534F4F\n'
                                'incsrc ".cache/special_overworld_reader_constants.asm"\n'
                                'endif\n'
                                'if !SPECIAL_OVERWORLD_NATIVE == 1\n'
                                'incsrc "Overworld/native.asm"\nendif\n')

    def test_fresh_legacy_source_needs_no_generated_native_include(self):
        self.native_entry()
        sources = {p.relative_to(self.fixture.root.resolve()).as_posix()
                   for p in collect_reachable_asm_sources(self.fixture.root)}
        self.assertEqual(sources, {'Oracle_main.asm', 'Util/macros.asm'})
        with self.assertRaisesRegex(ManifestGenerationError, 'unresolved incsrc'):
            collect_reachable_asm_sources(self.fixture.root,
                                          defines={'SPECIAL_OVERWORLD_NATIVE': 1})

    def test_generated_native_constants_select_the_complete_source_graph(self):
        self.native_entry()
        self.fixture.write_text('.cache/special_overworld_reader_constants.asm',
                                '!SPECIAL_OVERWORLD_NATIVE = 1\n'
                                '!GfxRT_Bank = $CF\n'
                                '!GfxRT_HeaderSize = 22\n'
                                '!LYRA_CURRENT_CODE_BASE = $46C000\n')
        self.fixture.write_text('Overworld/native.asm', 'org $46C000\nRTL\n')
        sources = {p.relative_to(self.fixture.root.resolve()).as_posix()
                   for p in collect_reachable_asm_sources(self.fixture.root)}
        self.assertEqual(sources, {'Oracle_main.asm', 'Util/macros.asm',
                                  '.cache/special_overworld_reader_constants.asm',
                                  'Overworld/native.asm'})

    def test_shared_hook_source_graph_handles_legacy_and_native_constants(self):
        self.native_entry()
        sources = {p.relative_to(self.fixture.root.resolve()).as_posix()
                   for p in collect_shared_sources(self.fixture.root)}
        self.assertEqual(sources, {'Oracle_main.asm', 'Util/macros.asm'})
        self.fixture.write_text('Oracle_main.asm',
                                'incsrc "missing.asm"\n')
        with self.assertRaisesRegex(SourceGraphError, 'unresolved incsrc'):
            collect_shared_sources(self.fixture.root)
        self.native_entry()
        with self.assertRaisesRegex(SourceGraphError, 'unresolved incsrc'):
            collect_shared_sources(self.fixture.root,
                                   defines={'SPECIAL_OVERWORLD_NATIVE': 1})
        self.fixture.write_text('.cache/special_overworld_reader_constants.asm',
                                '!SPECIAL_OVERWORLD_NATIVE = 1\n')
        self.fixture.write_text('Overworld/native.asm', 'org $46C000\nRTL\n')
        sources = {p.relative_to(self.fixture.root.resolve()).as_posix()
                   for p in collect_shared_sources(self.fixture.root)}
        self.assertEqual(sources, {'Oracle_main.asm', 'Util/macros.asm',
                                  '.cache/special_overworld_reader_constants.asm',
                                  'Overworld/native.asm'})

    def test_hook_generator_cli_accepts_clean_legacy_and_native_source(self):
        self.native_entry()
        self.fixture.write_text('Roms/test.sfc', 'test ROM identity')
        for native in (None, 0, 1):
            with self.subTest(native=native):
                if native is not None:
                    self.fixture.write_text('.cache/special_overworld_reader_constants.asm',
                                            f'!SPECIAL_OVERWORLD_NATIVE = {native}\n')
                    self.fixture.write_text('Overworld/native.asm', 'org $46C000\nRTL\n')
                with (self.fixture.root / 'Oracle_main.asm').open('a') as source:
                    source.write('\norg $008000\nJSL $018000\n')
                with patch.object(sys, 'argv', ['generate_hooks_json.py',
                        '--root', str(self.fixture.root), '--rom', 'Roms/test.sfc',
                        '--output', 'hooks.json']):
                    self.assertEqual(generate_hooks_json.main(), 0)
                data = json.loads((self.fixture.root / 'hooks.json').read_text())
                self.assertTrue(data['hooks'])

    def test_native_constants_cannot_override_other_global_defines(self):
        self.native_entry()
        for text in ('!ENABLE_SOURCE_SPRITE_SHEETS = 0\n', 'org $468000\n',
                     '!GfxUnknown = 1\n', '!GfxRT_Bank = read4($008000)\n'):
            self.fixture.write_text('.cache/special_overworld_reader_constants.asm', text)
            with self.assertRaisesRegex(ValueError, 'owned numeric defines'):
                collect_reachable_asm_sources(self.fixture.root)

    def test_native_aliases_survive_legacy_context_defaults(self):
        from asm_source import _load_global_defines
        self.native_entry()
        self.fixture.write_text('.cache/special_overworld_reader_constants.asm',
            '!SPECIAL_OVERWORLD_NATIVE = 1\n!LYRA_CURRENT_MODE = 1\n'
            '!LYRA_CURRENT_ACTORS_ENABLED = 1\n!LYRA_CURRENT_EVENTS_ENABLED = 1\n')
        defines = _load_global_defines(self.fixture.root)
        for name in ('LYRA_CURRENT_MODE', 'LYRA_CURRENT_ACTORS_ENABLED',
                     'LYRA_CURRENT_EVENTS_ENABLED'):
            self.assertEqual(defines[name], 1)

    def test_prepared_context_rejects_simultaneous_native_directory(self):
        from asm_source import _load_global_defines, LYRA_CONSTANTS, LYRA_CONTEXT_ENV
        self.native_entry()
        constants = ('!LYRA_PROJECT_DATA_PRESENT = 1\n'
                     '!LYRA_NATIVE_A1_ENABLED = 1\n!LYRA_CURRENT_MODE = 0\n')
        self.fixture.write_text(LYRA_CONSTANTS, constants)
        self.fixture.write_text('Data/Generated/lyra_project/prepare.json', json.dumps({
            'kind': 'lyra.ordinary_build_prepare.v1', 'selected': True,
            'generated_files': {'runtime_constants.asm':
                hashlib.sha256(constants.encode()).hexdigest()},
        }))
        with patch.dict('os.environ', {LYRA_CONTEXT_ENV: '1'}):
            self.fixture.write_text('.cache/special_overworld_reader_constants.asm',
                                    '!SPECIAL_OVERWORLD_NATIVE = 0\n')
            self.assertEqual(_load_global_defines(self.fixture.root)['LYRA_NATIVE_A1_ENABLED'], 1)
            self.fixture.write_text('.cache/special_overworld_reader_constants.asm',
                                    '!SPECIAL_OVERWORLD_NATIVE = 1\n')
            with self.assertRaisesRegex(ValueError, 'cannot be selected together'):
                _load_global_defines(self.fixture.root)

    def test_native_constants_respect_existing_defined_default_guards(self):
        self.native_entry()
        self.fixture.write_text('.cache/special_overworld_reader_constants.asm',
            '!SPECIAL_OVERWORLD_NATIVE = 1\n!SPECIAL_OVERWORLD_RESOURCES_ENABLED = 1\n')
        self.fixture.write_text('Overworld/native.asm',
            'if not(defined("SPECIAL_OVERWORLD_RESOURCES_ENABLED"))\n'
            '!SPECIAL_OVERWORLD_RESOURCES_ENABLED = 0\nendif\n'
            'if !SPECIAL_OVERWORLD_RESOURCES_ENABLED == 1\n'
            'incsrc "Overworld/resources.asm"\nendif\n')
        self.fixture.write_text('Overworld/resources.asm', 'org $4DC800\nRTL\n')
        sources = {p.relative_to(self.fixture.root.resolve()).as_posix()
                   for p in collect_shared_sources(self.fixture.root)}
        self.assertIn('Overworld/resources.asm', sources)

    def test_defined_known_numeric_names_resolve_without_guessing_unknown_names(self):
        from asm_source import _eval_condition
        for value in (0, 1):
            self.assertIs(_eval_condition('defined("KNOWN")', {'KNOWN': value}), True)
            self.assertIs(_eval_condition('not(defined("KNOWN"))', {'KNOWN': value}), False)
        self.assertIsNone(_eval_condition('defined("UNRESOLVED")', {}))

    def test_native_revision3_does_not_require_generated_resident_data(self):
        self.native_entry()
        self.fixture.write_text('.cache/special_overworld_reader_constants.asm',
            '!SPECIAL_OVERWORLD_NATIVE = 1\n!SPECIAL_OVERWORLD_NATIVE_COMPILED = 0\n')
        self.fixture.write_text('Overworld/native.asm',
            'if !SPECIAL_OVERWORLD_NATIVE_COMPILED == 1\n'
            'incsrc ".cache/special_overworld_native_data.asm"\nendif\norg $46C000\nRTL\n')
        sources = {p.relative_to(self.fixture.root.resolve()).as_posix()
                   for p in collect_shared_sources(self.fixture.root)}
        self.assertIn('Overworld/native.asm', sources)
        self.assertNotIn('.cache/special_overworld_native_data.asm', sources)

    def test_collects_nested_and_root_relative_includes(self) -> None:
        self.fixture.write_text(
            "Oracle_main.asm",
            'incsrc "Core/active.asm"\n'
            '; incsrc "Core/commented.asm"\n',
        )
        self.fixture.write_text(
            "Core/active.asm",
            "incsrc nested.asm ; relative to this file\n",
        )
        self.fixture.write_text(
            "Core/nested.asm",
            'incsrc "Shared/root.asm"\n',
        )
        self.fixture.write_text("Shared/root.asm", "org $2F8000\n")
        self.fixture.write_text("Core/commented.asm", "org $228080\n")

        sources = {
            path.relative_to(self.fixture.root.resolve()).as_posix()
            for path in collect_reachable_asm_sources(self.fixture.root)
        }

        self.assertEqual(
            sources,
            {
                "Oracle_main.asm",
                "Core/active.asm",
                "Core/nested.asm",
                "Shared/root.asm",
            },
        )

    def test_unresolved_reachable_include_fails_closed(self) -> None:
        self.fixture.write_text(
            "Oracle_main.asm", 'incsrc "Core/missing.asm"\n'
        )

        with self.assertRaisesRegex(
            ManifestGenerationError,
            r"Oracle_main\.asm:1: unresolved incsrc 'Core/missing\.asm'",
        ):
            collect_reachable_asm_sources(self.fixture.root)

    def test_case_mismatched_include_fails_closed(self) -> None:
        self.fixture.write_text(
            "Oracle_main.asm", 'incsrc "Core/Active.asm"\n'
        )
        self.fixture.write_text("Core/active.asm", "org $2E8000\n")

        with self.assertRaisesRegex(
            ManifestGenerationError,
            r"Oracle_main\.asm:1: unresolved incsrc 'Core/Active\.asm'",
        ):
            collect_reachable_asm_sources(self.fixture.root)

    def test_disabled_sprite_edge_blocks_cross_root_descendants(
        self,
    ) -> None:
        self.fixture.write_text(
            "Oracle_main.asm",
            'incsrc "Config/module_flags.asm"\n'
            "if !DISABLE_SPRITES == 0\n"
            '  incsrc "Sprites/disabled.asm"\n'
            "endif\n"
            'incsrc "Core/shared.asm"\n',
        )
        self.fixture.write_text(
            "Config/module_flags.asm",
            "!DISABLE_SPRITES = 1\n",
        )
        self.fixture.write_text(
            "Sprites/disabled.asm",
            'incsrc "../Core/sprite_only.asm"\n'
            'incsrc "../Core/shared.asm"\n',
        )
        self.fixture.write_text(
            "Core/sprite_only.asm",
            "org $2F8000\n"
            "db $00\n",
        )
        self.fixture.write_text(
            "Core/shared.asm",
            "org $2E8000\n"
            "db $00\n",
        )

        sources = {
            path.relative_to(self.fixture.root.resolve()).as_posix()
            for path in collect_reachable_asm_sources(self.fixture.root)
        }
        manifest = generate_manifest(self.fixture.root)

        self.assertEqual(
            sources,
            {
                "Oracle_main.asm",
                "Config/module_flags.asm",
                "Core/shared.asm",
            },
        )
        self.assertEqual(
            {
                entry["bank"]
                for entry in manifest["owned_banks"]["banks"]
            },
            {"0x2E"},
        )

    def test_missing_include_in_inactive_module_condition_is_ignored(
        self,
    ) -> None:
        self.fixture.write_text(
            "Oracle_main.asm",
            'incsrc "Config/module_flags.asm"\n'
            "if !DISABLE_SPRITES == 0\n"
            '  incsrc "Sprites/missing.asm"\n'
            "endif\n"
            'incsrc "Core/active.asm"\n',
        )
        self.fixture.write_text(
            "Config/module_flags.asm",
            "!DISABLE_SPRITES = 1\n",
        )
        self.fixture.write_text("Core/active.asm", "org $2E8000\n")

        sources = {
            path.relative_to(self.fixture.root.resolve()).as_posix()
            for path in collect_reachable_asm_sources(self.fixture.root)
        }

        self.assertEqual(
            sources,
            {
                "Oracle_main.asm",
                "Config/module_flags.asm",
                "Core/active.asm",
            },
        )

    def test_unknown_cross_file_include_condition_unions_both_branches(
        self,
    ) -> None:
        self.fixture.write_text(
            "Oracle_main.asm",
            'incsrc "Core/defs.asm"\nincsrc "Core/select.asm"\n',
        )
        self.fixture.write_text("Core/defs.asm", "!FLAG = 0\n")
        self.fixture.write_text(
            "Core/select.asm",
            "if !FLAG == 1\n"
            '  incsrc "safe.asm"\n'
            "else\n"
            '  incsrc "unsafe.asm"\n'
            "endif\n",
        )
        self.fixture.write_text("Core/safe.asm", "org $0E9000\ndb $00\n")
        self.fixture.write_text(
            "Core/unsafe.asm", "org $258500\ndb $00\n"
        )
        rom_path = self.fixture.write_dev_rom()

        sources = {
            path.relative_to(self.fixture.root.resolve()).as_posix()
            for path in collect_reachable_asm_sources(self.fixture.root)
        }
        self.assertIn("Core/unsafe.asm", sources)
        with self.assertRaisesRegex(
            ManifestGenerationError,
            r"expanded hook Core/unsafe\.asm:1 at 0x258500 starts before",
        ):
            generate_manifest(self.fixture.root, dev_rom_path=rom_path)

    def test_unknown_hook_payload_uses_conservative_data_size(self) -> None:
        self.fixture.write_text(
            "Oracle_main.asm", 'incsrc "Core/active.asm"\n'
        )
        self.fixture.write_text(
            "Core/active.asm",
            "org $0E9000\n"
            "if !UNKNOWN_PAYLOAD\n"
            "  JSL MaybeShortHook\n"
            "else\n"
            "  db $00,$00,$00,$00,$00,$00,$00,$00\n"
            "endif\n",
        )

        hooks = scan_hooks(
            self.fixture.root,
            collect_reachable_asm_sources(self.fixture.root),
        )
        regions = compute_protected_regions(hooks)

        self.assertEqual(hooks[0].kind, "data")
        self.assertEqual(regions[0]["size"], 8)

    def test_hook_directive_preserves_explicit_protected_size(self) -> None:
        self.fixture.write_text(
            "Oracle_main.asm", 'incsrc "Core/active.asm"\n'
        )
        self.fixture.write_text(
            "Core/active.asm",
            "org $0D9000 ; @hook kind=data protected_size=$20\n"
            "  dw $0000\n",
        )

        hooks = scan_hooks(
            self.fixture.root,
            collect_reachable_asm_sources(self.fixture.root),
        )
        regions = compute_protected_regions(hooks)

        self.assertEqual(hooks[0].protected_size, 32)
        self.assertEqual(regions[0]["start"], "0x0D9000")
        self.assertEqual(regions[0]["end"], "0x0D9020")
        self.assertEqual(regions[0]["size"], 32)

    def test_hook_directive_rejects_invalid_protected_size(self) -> None:
        self.fixture.write_text(
            "Oracle_main.asm", 'incsrc "Core/active.asm"\n'
        )
        active = self.fixture.write_text(
            "Core/active.asm",
            "org $0D9000 ; @hook kind=data protected_size=0\n"
            "  dw $0000\n",
        )

        with self.assertRaisesRegex(
            ValueError,
            r"Core/active\.asm:1: @hook protected_size must be a positive",
        ):
            scan_hooks(self.fixture.root, [active])

    def test_hooks_cli_normalizes_absolute_rom_symlink_path(self) -> None:
        self.fixture.write_text(
            "Oracle_main.asm", 'incsrc "Core/active.asm"\n'
        )
        self.fixture.write_text(
            "Core/active.asm", "org $008000\n  JSL $128000\n"
        )
        rom = self.fixture.write_text("Roms/patched.sfc", "fixture")
        alias = self.fixture.root.parent / f"{self.fixture.root.name}-alias"
        alias.symlink_to(self.fixture.root, target_is_directory=True)
        self.addCleanup(alias.unlink)
        output = self.fixture.root / "Roms" / "hooks.json"

        result = subprocess.run(
            [
                sys.executable,
                str(GENERATE_DIR / "generate_hooks_json.py"),
                "--root",
                str(alias),
                "--output",
                str(output),
                "--rom",
                str(alias / rom.relative_to(self.fixture.root)),
            ],
            check=False,
            capture_output=True,
            text=True,
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        manifest = json.loads(output.read_text(encoding="utf-8"))
        self.assertEqual(manifest["rom"]["path"], "Roms/patched.sfc")

    def test_reachable_global_flag_override_fails_closed(self) -> None:
        self.fixture.write_text("Config/module_flags.asm", "!FLAG = 0\n")
        self.fixture.write_text(
            "Oracle_main.asm",
            'incsrc "Config/module_flags.asm"\n'
            'incsrc "Core/override.asm"\n'
            "if !FLAG == 1\n"
            '  incsrc "Core/danger.asm"\n'
            "endif\n",
        )
        self.fixture.write_text("Core/override.asm", "!FLAG = 1\n")
        self.fixture.write_text("Core/danger.asm", "org $258448\ndb $00\n")

        with self.assertRaisesRegex(
            ManifestGenerationError,
            r"Core/override\.asm:1: reachable source reassigns preloaded "
            r"global define !FLAG outside the canonical define files",
        ):
            collect_reachable_asm_sources(self.fixture.root)

    def test_reachable_global_target_override_fails_closed(self) -> None:
        self.fixture.write_text(
            "Config/feature_flags.asm", "!TARGET = $0E9000\n"
        )
        self.fixture.write_text(
            "Oracle_main.asm",
            'incsrc "Config/feature_flags.asm"\n'
            'incsrc "Core/override.asm"\n'
            'incsrc "Core/patch.asm"\n',
        )
        self.fixture.write_text("Core/override.asm", "!TARGET = $258448\n")
        self.fixture.write_text("Core/patch.asm", "org !TARGET\ndb $00\n")

        with self.assertRaisesRegex(
            ManifestGenerationError,
            r"Core/override\.asm:1: reachable source reassigns preloaded "
            r"global define !TARGET outside the canonical define files",
        ):
            generate_manifest(self.fixture.root)

    def test_literal_include_under_disabled_module_root_remains_reachable(
        self,
    ) -> None:
        self.fixture.write_text(
            "Config/module_flags.asm", "!DISABLE_SPRITES = 1\n"
        )
        self.fixture.write_text(
            "Oracle_main.asm", 'incsrc "Sprites/explicit.asm"\n'
        )
        self.fixture.write_text("Sprites/explicit.asm", "org $0E9000\ndb $00\n")

        sources = collect_reachable_asm_sources(self.fixture.root)
        hooks = scan_hooks(self.fixture.root, sources)

        self.assertIn(
            "Sprites/explicit.asm",
            {
                path.relative_to(self.fixture.root.resolve()).as_posix()
                for path in sources
            },
        )
        self.assertEqual([hook.address for hook in hooks], [0x0E9000])

    def test_duplicate_possible_hooks_preserve_maximum_protected_size(
        self,
    ) -> None:
        self.fixture.write_text(
            "Oracle_main.asm", 'incsrc "Core/active.asm"\n'
        )
        self.fixture.write_text(
            "Core/active.asm",
            'if defined("USE_JSL")\n'
            "  org $0D9000\n"
            "  JSL Foo\n"
            "else\n"
            "  org $0D9000\n"
            "  db $00,$01,$02,$03,$04,$05,$06,$07\n"
            "endif\n",
        )

        hooks = scan_hooks(
            self.fixture.root,
            collect_reachable_asm_sources(self.fixture.root),
        )
        regions = compute_protected_regions(hooks)

        self.assertEqual(hooks[0].kind, "jsl")
        self.assertEqual(hooks[0].protected_size, 8)
        self.assertEqual(regions[0]["size"], 8)

    def test_hook_payload_scanner_applies_local_define_mutations(self) -> None:
        self.fixture.write_text("Config/feature_flags.asm", "!MODE = 1\n")
        active_path = self.fixture.write_text(
            "Core/active.asm",
            "org $0D9000\n"
            "!MODE = 0\n"
            "if !MODE\n"
            "  JSL Foo\n"
            "else\n"
            "  db $00,$01,$02,$03,$04,$05,$06,$07\n"
            "endif\n",
        )

        hooks = scan_hooks(self.fixture.root, [active_path])
        regions = compute_protected_regions(hooks)

        self.assertEqual(hooks[0].kind, "data")
        self.assertEqual(regions[0]["size"], 8)

    def test_manifest_excludes_unreachable_bank_claims_and_hooks(self) -> None:
        self.fixture.write_text(
            "Oracle_main.asm", 'incsrc "Core/active.asm"\n'
        )
        self.fixture.write_text(
            "Core/active.asm",
            "org $2F8000\n"
            "db $00\n",
        )
        self.fixture.write_text(
            "Dungeons/Assets/Wagon Cart/WagonCart.asm",
            "org $228080\n"
            "db $00\n",
        )

        manifest = generate_manifest(self.fixture.root)
        owned_banks = {
            entry["bank"] for entry in manifest["owned_banks"]["banks"]
        }

        self.assertEqual(manifest["manifest_version"], 3)
        self.assertEqual(manifest["summary"]["total_hooks"], 1)
        self.assertIn("0x2F", owned_banks)
        self.assertNotIn("0x22", owned_banks)

    def test_reachable_tools_source_is_scanned_by_every_manifest_scanner(
        self,
    ) -> None:
        self.fixture.write_text(
            "Oracle_main.asm", 'incsrc "Tools/reachable.asm"\n'
        )
        self.fixture.write_text(
            "Tools/reachable.asm",
            "org $008100\n"
            "JSL ReachableToolsHook\n"
            "org $01CC18 : JML ReachableToolsTag ; @hook name=ToolsTag\n"
            "org $2F8000\n"
            "db $00\n",
        )

        manifest = generate_manifest(self.fixture.root)
        owned_banks = {
            entry["bank"] for entry in manifest["owned_banks"]["banks"]
        }

        self.assertEqual(manifest["summary"]["total_hooks"], 3)
        self.assertIn("0x2F", owned_banks)
        self.assertTrue(
            any(
                tag["name"] == "ToolsTag"
                for tag in manifest["room_tags"]["tags"]
            )
        )

    def test_fastrom_orgs_map_to_physical_spans_not_mirror_banks(self) -> None:
        self.fixture.write_text(
            "Oracle_main.asm", 'incsrc "Core/active.asm"\n'
        )
        self.fixture.write_text(
            "Core/active.asm",
            "org $808B6B : LDX.w #$6040\n"
            "org $20AF20\n"
            "db $00\n"
            "org $A0F000\n"
            "db $00\n",
        )

        manifest = generate_manifest(self.fixture.root)
        protected = manifest["protected_regions"]["regions"]
        banks = {
            entry["bank"]: entry for entry in manifest["owned_banks"]["banks"]
        }

        self.assertEqual(protected[0]["start"], "0x008B6B")
        self.assertNotIn("0x80", banks)
        self.assertNotIn("0xA0", banks)
        self.assertEqual(banks["0x20"]["ownership"], "shared")
        self.assertEqual(
            {
                region["start"] for region in banks["0x20"]["regions"]
            },
            {"0x20AF20", "0x20F000"},
        )

    def test_sheet_bank_policy_preserves_tables_and_d3_import(self) -> None:
        self.fixture.write_text(
            "Oracle_main.asm", 'incsrc "Core/gfx_sheet_table.asm"\n'
        )
        self.fixture.write_text(
            "Core/gfx_sheet_table.asm", "org $23FC00\ndb $00\n"
        )
        self.fixture.write_dev_rom()
        manifest = generate_manifest(self.fixture.root)
        banks = {b["bank"]: b for b in manifest["owned_banks"]["banks"]}
        self.assertEqual(banks["0x23"]["ownership"], "shared")
        self.assertNotIn("0x24", banks)
        self.assertIn(
            {"start": "0x23FC00", "end": "0x248000", "size": 0x400,
             "hook_count": 0, "module": "Core/gfx_sheet_table.asm reservation"},
            manifest["protected_regions"]["regions"],
        )
        graphics = manifest["graphics_sheet_regions"]
        self.assertEqual(graphics["allocation_regions"], [
            {"start": "0x238000", "end": "0x23C000"},
            {"start": "0x23D000", "end": "0x23FC00"},
        ])
        self.assertTrue({"0x7B", "0x7C", "0x6F", "0x70"}.issubset(
            graphics["reserved_sheets"]))
        # Audited dungeon BG sheets from Data/graphics/dungeon_bg_sheets.json
        # are also reserved when present.
        spec = json.loads((REPO_ROOT / "Data/graphics/dungeon_bg_sheets.json").read_text())
        self.fixture.write_text("Data/graphics/dungeon_bg_sheets.json", json.dumps(spec))
        self.fixture.write_text("Data/graphics/dungeon_bg/kettle_3L.txt",
                                (REPO_ROOT / "Data/graphics/dungeon_bg/kettle_3L.txt").read_text())
        manifest_with_bg = generate_manifest(self.fixture.root)
        self.assertTrue({"0x07", "0x1F", "0x22", "0x1C", "0x0E"}.issubset(
            manifest_with_bg["graphics_sheet_regions"]["reserved_sheets"]))
        # Expanded 4 MiB dev ROMs partition Yaze graphics relocation into dedicated shared Bank $5D
        # slices ($5DA000-$5DBFFF 8 KiB + $5DE000-$5DFBFF 7 KiB = 15 KiB), excluding $5DC000-$5DDFFF
        # (b68.1 base-ROM Graveyard/Church/Bean sheets $50/$4B/$81), Bank $23 $DF-$FE base streams,
        # and Bank $47/$44 sheet_overrides.
        rom_4m = self.fixture.write_dev_rom(rom_size=0x400000)
        manifest_4m = generate_manifest(self.fixture.root, dev_rom_path=rom_4m)
        self.assertEqual(
            manifest_4m["graphics_sheet_regions"]["allocation_regions"],
            [
                {"start": "0x5DA000", "end": "0x5DC000"},
                {"start": "0x5DE000", "end": "0x5DFC00"},
            ],
        )
        # Verify Bank $47 / Bank $44 / $5D8000 / $5DC000 / $5DFC00 overlap is refused fail-closed.
        from generate_hack_manifest import _validate_graphics_relocation_regions
        for bad_region in (
            {"start": "0x478000", "end": "0x47FC00"},
            {"start": "0x448000", "end": "0x44D000"},
            {"start": "0x5D8000", "end": "0x5DA000"},
            {"start": "0x5DC000", "end": "0x5DE000"},
            {"start": "0x5DF000", "end": "0x5DFD00"},
        ):
            bad_manifest = json.loads(json.dumps(manifest_4m))
            bad_manifest["graphics_sheet_regions"]["allocation_regions"] = [bad_region]
            bad_manifest["source_sprite_sheets"] = {
                "owned_region": {"pc_start": "0x205000", "pc_end": "0x208000"},
                "global_region": {"pc_start": "0x238000", "pc_end": "0x240000"},
                "global_overflow_region": {"pc_start": "0x220000", "pc_end": "0x226000"},
                "window_region": {"pc_start": "0x2EFC00", "pc_end": "0x2EFD80"},
            }
            with self.assertRaisesRegex(ManifestGenerationError, "graphics_sheet_regions overlap"):
                _validate_graphics_relocation_regions(
                    bad_manifest,
                    bad_manifest["owned_banks"]["banks"],
                    dev_data=rom_4m.read_bytes(),
                    has_gfx_sheet_table=True,
                    has_dungeon_bg_sheets=True,
                )
        objects = manifest["dungeon_stream_regions"]["objects"]
        self.assertEqual(objects["strategy"], "copy_on_write")
        self.assertIn({"start": "0x298000", "end": "0x2A8000"},
                      objects["data_regions"])
        self.assertEqual(objects["allocation_regions"], [
            {"start": "0x298000", "end": "0x29841E"},
            {"start": "0x2986B3", "end": "0x2A8000"},
        ])

    def test_expanded_hook_cannot_overlap_editor_managed_range(self) -> None:
        self.fixture.write_text(
            "Oracle_main.asm", 'incsrc "Core/active.asm"\n'
        )
        self.fixture.write_text(
            "Core/active.asm",
            "org $258500\n"
            "JSL ExpandedCollisionHook\n",
        )
        rom_path = self.fixture.write_dev_rom()

        with self.assertRaisesRegex(
            ManifestGenerationError,
            r"expanded hook Core/active\.asm:1 at 0x258500 starts before "
            r"editor-managed range 0x258450-0x25F000 ends in the same "
            r"physical LoROM bank",
        ):
            generate_manifest(self.fixture.root, dev_rom_path=rom_path)

    def test_expanded_hook_just_before_editor_range_fails_closed(self) -> None:
        self.fixture.write_text(
            "Oracle_main.asm", 'incsrc "Core/active.asm"\n'
        )
        self.fixture.write_text(
            "Core/active.asm",
            "org $258448\n"
            "JSL BoundaryStraddlingHook\n",
        )
        rom_path = self.fixture.write_dev_rom()

        with self.assertRaisesRegex(
            ManifestGenerationError,
            r"expanded hook Core/active\.asm:1 at 0x258448 starts before "
            r"editor-managed range 0x258450-0x25F000 ends in the same "
            r"physical LoROM bank",
        ):
            generate_manifest(self.fixture.root, dev_rom_path=rom_path)

    def test_expanded_hook_at_editor_range_end_is_allowed(self) -> None:
        self.fixture.write_text(
            "Oracle_main.asm", 'incsrc "Core/active.asm"\n'
        )
        self.fixture.write_text(
            "Core/active.asm",
            "org $25F000\n"
            "JSL WaterFillHook\n",
        )
        rom_path = self.fixture.write_dev_rom()

        manifest = generate_manifest(
            self.fixture.root, dev_rom_path=rom_path
        )

        self.assertEqual(manifest["summary"]["total_hooks"], 1)

    def test_computed_local_define_orgs_cannot_bypass_editor_guard(self) -> None:
        expressions = {
            "direct_define": "!addr = $258448\norg !addr\n",
            "define_arithmetic": "!base = $258440\norg !base+$08\n",
        }
        for name, source in expressions.items():
            with self.subTest(name=name):
                self.fixture.write_text(
                    "Oracle_main.asm", 'incsrc "Core/active.asm"\n'
                )
                self.fixture.write_text(
                    "Core/active.asm", source + "JSL ComputedHook\n"
                )
                rom_path = self.fixture.write_dev_rom()

                hooks = scan_hooks(
                    self.fixture.root,
                    collect_reachable_asm_sources(self.fixture.root),
                )
                self.assertEqual([hook.address for hook in hooks], [0x258448])
                with self.assertRaisesRegex(
                    ManifestGenerationError,
                    r"expanded hook Core/active\.asm:2 at 0x258448 starts "
                    r"before editor-managed range 0x258450-0x25F000",
                ):
                    generate_manifest(
                        self.fixture.root, dev_rom_path=rom_path
                    )

    def test_full_define_rhs_is_evaluated_before_org_guard(self) -> None:
        self.fixture.write_text(
            "Oracle_main.asm", 'incsrc "Core/active.asm"\n'
        )
        self.fixture.write_text(
            "Core/active.asm",
            "!addr = $248450+$010000\n"
            "org !addr\n"
            "JSL ComputedHook\n",
        )
        rom_path = self.fixture.write_dev_rom()

        hooks = scan_hooks(
            self.fixture.root,
            collect_reachable_asm_sources(self.fixture.root),
        )
        self.assertEqual([hook.address for hook in hooks], [0x258450])
        with self.assertRaisesRegex(
            ManifestGenerationError,
            r"expanded hook Core/active\.asm:2 at 0x258450 starts before",
        ):
            generate_manifest(self.fixture.root, dev_rom_path=rom_path)

    def test_unresolved_active_org_requires_source_bank_proof(self) -> None:
        self.fixture.write_text(
            "Oracle_main.asm", 'incsrc "Core/active.asm"\n'
        )
        self.fixture.write_text(
            "Core/active.asm",
            "org UnknownDestination\n"
            "db $00\n",
        )
        rom_path = self.fixture.write_dev_rom()

        with self.assertRaisesRegex(
            ManifestGenerationError,
            r"Core/active\.asm:1: unresolved active org expression "
            r"'UnknownDestination' has no @manifest-org-bank proof",
        ):
            generate_manifest(self.fixture.root, dev_rom_path=rom_path)

    def test_unresolved_org_proof_must_avoid_editor_banks(self) -> None:
        self.fixture.write_text(
            "Oracle_main.asm", 'incsrc "Core/active.asm"\n'
        )
        self.fixture.write_text(
            "Core/active.asm",
            "org UnknownDestination ; @manifest-org-bank=$25\n"
            "db $00\n",
        )
        rom_path = self.fixture.write_dev_rom()

        with self.assertRaisesRegex(
            ManifestGenerationError,
            r"unresolved active org expression 'UnknownDestination' may "
            r"affect editor-managed physical LoROM bank 0x25",
        ):
            generate_manifest(self.fixture.root, dev_rom_path=rom_path)

    def test_unresolved_org_proof_must_match_literal_bank_anchor(self) -> None:
        self.fixture.write_text(
            "Oracle_main.asm", 'incsrc "Core/active.asm"\n'
        )
        self.fixture.write_text(
            "Core/active.asm",
            "org $258448+!unknown ; @manifest-org-bank=$0D\n"
            "db $00\n",
        )
        rom_path = self.fixture.write_dev_rom()

        with self.assertRaisesRegex(
            ManifestGenerationError,
            r"address-literal bank anchor\(s\) 0x25, contradicting "
            r"@manifest-org-bank proof 0x0D",
        ):
            generate_manifest(self.fixture.root, dev_rom_path=rom_path)

    def test_unresolved_org_proof_must_match_known_define_bank_anchor(
        self,
    ) -> None:
        self.fixture.write_text(
            "Oracle_main.asm", 'incsrc "Core/active.asm"\n'
        )
        self.fixture.write_text(
            "Core/active.asm",
            "!base = $258448\n"
            "org !base+!unknown ; @manifest-org-bank=$0D\n"
            "db $00\n",
        )
        rom_path = self.fixture.write_dev_rom()

        with self.assertRaisesRegex(
            ManifestGenerationError,
            r"address-literal bank anchor\(s\) 0x25, contradicting "
            r"@manifest-org-bank proof 0x0D",
        ):
            generate_manifest(self.fixture.root, dev_rom_path=rom_path)

    def test_unrecognized_unresolved_org_is_rejected_despite_disjoint_proof(
        self,
    ) -> None:
        self.fixture.write_text(
            "Oracle_main.asm", 'incsrc "Core/active.asm"\n'
        )
        self.fixture.write_text(
            "Core/active.asm",
            "org DynamicVanillaAddress ; @manifest-org-bank=$0E\n"
            "db $00\n",
        )
        rom_path = self.fixture.write_dev_rom()

        with self.assertRaisesRegex(
            ManifestGenerationError,
            r"unresolved active org expression 'DynamicVanillaAddress' is "
            r"not an audited source/expression/bank contract",
        ):
            generate_manifest(self.fixture.root, dev_rom_path=rom_path)

    def test_native_backdrop_org_contract_is_source_expression_and_bank_specific(self):
        self.fixture.write_text('Oracle_main.asm',
                                'incsrc "Overworld/lyra_native_loaders.asm"\n')
        rom_path = self.fixture.write_dev_rom()
        for expression, bank, accepted in (
                ('Oracle_ReadOverworldBackdropColor', '$34', True),
                ('Oracle_ReadOverworldBackdropColor', '$35', False),
                ('UnknownBackdropColor', '$34', False)):
            self.fixture.write_text('Overworld/lyra_native_loaders.asm',
                f'org {expression} ; @manifest-org-bank={bank}\nJML $46C100\nNOP\n')
            if accepted:
                generate_manifest(self.fixture.root, dev_rom_path=rom_path)
            else:
                with self.assertRaisesRegex(ManifestGenerationError, 'not an audited'):
                    generate_manifest(self.fixture.root, dev_rom_path=rom_path)

    def test_invoked_unresolved_macro_org_requires_proof(self) -> None:
        self.fixture.write_text(
            "Oracle_main.asm", 'incsrc "Core/active.asm"\n'
        )
        self.fixture.write_text(
            "Core/active.asm",
            "macro WriteAt(addr)\n"
            "  org <addr>\n"
            "  db $00\n"
            "endmacro\n"
            "%WriteAt($258448)\n",
        )
        rom_path = self.fixture.write_dev_rom()

        with self.assertRaisesRegex(
            ManifestGenerationError,
            r"Core/active\.asm:2: unresolved active org expression '<addr>' "
            r"has no @manifest-org-bank proof",
        ):
            generate_manifest(self.fixture.root, dev_rom_path=rom_path)

    def test_invoked_macro_placeholder_rejects_single_bank_proof(self) -> None:
        self.fixture.write_text(
            "Oracle_main.asm", 'incsrc "Core/active.asm"\n'
        )
        self.fixture.write_text(
            "Core/active.asm",
            "!unknown = $08\n"
            "macro WriteAt(offset)\n"
            "  org <offset>+!unknown ; @manifest-org-bank=$0D\n"
            "  db $00\n"
            "endmacro\n"
            "%WriteAt($258448)\n",
        )
        rom_path = self.fixture.write_dev_rom()

        with self.assertRaisesRegex(
            ManifestGenerationError,
            r"Core/active\.asm:3: unresolved active org expression "
            r"'<offset>\+!unknown' contains a macro placeholder; a single "
            r"@manifest-org-bank proof cannot cover every invocation",
        ):
            generate_manifest(self.fixture.root, dev_rom_path=rom_path)

    def test_variadic_macro_placeholder_rejects_single_bank_proof(self) -> None:
        self.fixture.write_text(
            "Oracle_main.asm", 'incsrc "Core/active.asm"\n'
        )
        self.fixture.write_text(
            "Core/active.asm",
            "macro WriteAt(...)\n"
            "  org <...[0]> ; @manifest-org-bank=$0D\n"
            "  db $00\n"
            "endmacro\n"
            "%WriteAt($258448)\n",
        )
        rom_path = self.fixture.write_dev_rom()

        with self.assertRaisesRegex(
            ManifestGenerationError,
            r"unresolved active org expression '<\.\.\.\[0\]>' contains "
            r"a macro placeholder",
        ):
            generate_manifest(self.fixture.root, dev_rom_path=rom_path)

    def test_unsupported_asar_read_cannot_claim_literal_bank_proof(self) -> None:
        self.fixture.write_text(
            "Oracle_main.asm", 'incsrc "Core/active.asm"\n'
        )
        self.fixture.write_text(
            "Core/active.asm",
            "org read3($0D8000) ; @manifest-org-bank=$0D\n"
            "db $00\n",
        )
        rom_path = self.fixture.write_dev_rom()

        with self.assertRaisesRegex(
            ManifestGenerationError,
            r"unresolved active org expression 'read3\(\$0D8000\)' is not "
            r"an audited source/expression/bank contract",
        ):
            generate_manifest(self.fixture.root, dev_rom_path=rom_path)

    def test_cross_file_define_cannot_claim_unverified_bank_proof(self) -> None:
        self.fixture.write_text(
            "Oracle_main.asm",
            'incsrc "Core/defs.asm"\nincsrc "Core/active.asm"\n',
        )
        self.fixture.write_text("Core/defs.asm", "!base = $258448\n")
        self.fixture.write_text(
            "Core/active.asm",
            "org !base+$08 ; @manifest-org-bank=$0D\n"
            "db $00\n",
        )
        rom_path = self.fixture.write_dev_rom()

        with self.assertRaisesRegex(
            ManifestGenerationError,
            r"Core/active\.asm:1: unresolved active org expression "
            r"'!base\+\$08' is not an audited source/expression/bank contract",
        ):
            generate_manifest(self.fixture.root, dev_rom_path=rom_path)

    def test_unknown_macro_condition_scans_every_possible_org_branch(
        self,
    ) -> None:
        self.fixture.write_text(
            "Oracle_main.asm", 'incsrc "Core/active.asm"\n'
        )
        self.fixture.write_text(
            "Core/active.asm",
            "macro WriteAt(addr)\n"
            "  if <addr> == $258448\n"
            "    org $0E9000\n"
            "    db $00\n"
            "  else\n"
            "    org $258448\n"
            "    db $00\n"
            "  endif\n"
            "endmacro\n"
            "%WriteAt($000000)\n",
        )
        rom_path = self.fixture.write_dev_rom()

        with self.assertRaisesRegex(
            ManifestGenerationError,
            r"expanded hook Core/active\.asm:6 at 0x258448 starts before",
        ):
            generate_manifest(self.fixture.root, dev_rom_path=rom_path)

    def test_unknown_macro_branches_merge_only_identical_define_states(
        self,
    ) -> None:
        self.fixture.write_text(
            "Oracle_main.asm", 'incsrc "Core/active.asm"\n'
        )
        self.fixture.write_text(
            "Core/active.asm",
            "macro WriteAt(addr)\n"
            "  if <addr>\n"
            "    !target = $258448\n"
            "  else\n"
            "    !target = $0E9000\n"
            "  endif\n"
            "  org !target\n"
            "  db $00\n"
            "endmacro\n"
            "%WriteAt($000001)\n",
        )
        rom_path = self.fixture.write_dev_rom()

        with self.assertRaisesRegex(
            ManifestGenerationError,
            r"Core/active\.asm:7: unresolved active org expression "
            r"'!target' has no @manifest-org-bank proof",
        ):
            generate_manifest(self.fixture.root, dev_rom_path=rom_path)

    def test_uninvoked_literal_macro_does_not_create_hook(self) -> None:
        self.fixture.write_text(
            "Oracle_main.asm", 'incsrc "Core/active.asm"\n'
        )
        self.fixture.write_text(
            "Core/active.asm",
            "macro NeverCalled()\n"
            "  org $258448\n"
            "  db $00\n"
            "endmacro\n"
            "org $0E9000\n"
            "db $00\n",
        )
        rom_path = self.fixture.write_dev_rom()

        manifest = generate_manifest(
            self.fixture.root, dev_rom_path=rom_path
        )

        self.assertEqual(manifest["summary"]["total_hooks"], 1)

    def test_literal_overworld_incsrc_remains_reachable_despite_flag(
        self,
    ) -> None:
        self.fixture.write_text(
            "Oracle_main.asm",
            'incsrc "Config/module_flags.asm"\n'
            'incsrc "Core/active.asm"\n'
            'incsrc "Overworld/disabled.asm"\n',
        )
        self.fixture.write_text(
            "Config/module_flags.asm",
            "!DISABLE_OVERWORLD = 1\n",
        )
        self.fixture.write_text(
            "Core/active.asm",
            "org $2E8000\n"
            "db $00\n",
        )
        self.fixture.write_text(
            "Overworld/disabled.asm",
            "org $008200\n"
            "JSL DisabledOverworldHook\n"
            "org $01CC18 : JML DisabledTag ; @hook name=DisabledTag\n"
            "org $408000\n"
            "db $00\n",
        )

        manifest = generate_manifest(self.fixture.root)
        owned_banks = {
            entry["bank"] for entry in manifest["owned_banks"]["banks"]
        }

        self.assertEqual(manifest["summary"]["total_hooks"], 4)
        self.assertEqual(owned_banks, {"0x2E", "0x40"})
        self.assertEqual(len(manifest["room_tags"]["tags"]), 1)


class RepositorySourceRegressionTest(unittest.TestCase):
    # Actual displaced native spans; includes the common art entry in bank $00.
    BOMBCHU_HOOKS = {
        0x07B594: ("jsl", "BombchuReceipt_LoadOverflow", 5),
        0x07B5A0: ("jsl", "BombchuReceipt_SramLow", 4),
        0x07B5A6: ("jsl", "BombchuReceipt_SramHigh", 4),
        0x098617: ("jsl", "BombchuReceipt_LoadLow", 5),
        0x09861C: ("jsl", "BombchuReceipt_LoadHigh", 5),
        0x098625: ("jsl", "BombchuReceipt_UncleValue", 5),
        0x09862D: ("jsl", "BombchuReceipt_LoadLow", 5),
        0x098632: ("jsl", "BombchuReceipt_LoadHigh", 5),
        0x098637: ("jsl", "BombchuReceipt_LoadValue", 7),
        0x09877D: ("jsl", "BombchuReceipt_LoadGfx", 5),
        0x098861: ("jsl", "BombchuReceipt_LoadOffsetY", 6),
        0x09886F: ("jsl", "BombchuReceipt_LoadOffsetX", 6),
        0x0988CB: ("jml", "BombchuReceipt_WidthBranch", 5),
        0x098903: ("jsl", "BombchuReceipt_LoadOffsetY", 6),
        0x09891C: ("jsl", "BombchuReceipt_LoadOffsetX", 6),
        0x098A4A: ("jsl", "BombchuReceipt_LoadGfx", 5),
        0x098AFD: ("jsl", "BombchuReceipt_LoadGfx", 5),
        0x098BE1: ("jsl", "BombchuReceipt_LoadGfx", 5),
        0x08C5C1: ("jsl", "BombchuReceipt_LoadMessage", 6),
        0x08C6A4: ("jsl", "BombchuReceipt_Prop", 4),
        0x08C6BA: ("jsl", "BombchuReceipt_WidthX", 4),
        0x08C6D5: ("jsl", "BombchuReceipt_Prop", 4),
        0x06C4D6: ("jsl", "BombchuReceipt_Prop", 4),
        0x06C4E6: ("jsl", "BombchuReceipt_WidthX", 4),
        0x00D4ED: ("jml", "BombchuReceipt_LoadArt", 4),
    }

    def bombchu_fixture(self) -> tuple[ManifestFixture, Path]:
        fixture = ManifestFixture()
        self.addCleanup(fixture.close)
        fixture.write_text(
            "Oracle_main.asm", 'incsrc "Items/bombchu_receipt.asm"\n'
        )
        fixture.write_text(
            "Items/bombchu_receipt.asm",
            (REPO_ROOT / "Items/bombchu_receipt.asm").read_text(),
        )
        return fixture, fixture.write_dev_rom()

    def test_key_hooks_protect_every_byte_to_the_continuation(self) -> None:
        hooks = scan_hooks(REPO_ROOT, [REPO_ROOT / "Core/oosx_expansion.asm"])
        sizes = {hook.address: hook.protected_size for hook in hooks}
        for start, end in ((0x02824D, 0x028260), (0x029B27, 0x029B3A), (0x09F571, 0x09F588)):
            with self.subTest(start=hex(start)):
                self.assertEqual(start + sizes[start], end)

    def test_actual_bombchu_multibank_hooks_are_fully_protected(self) -> None:
        fixture, rom = self.bombchu_fixture()
        # Supplying the real dungeon shape exercises the org-proof guard that
        # source-only manifest generation (without a dev ROM) does not reach.
        manifest = generate_manifest(fixture.root, dev_rom_path=rom)
        sources = collect_reachable_asm_sources(fixture.root)
        directives = scan_org_directives(fixture.root, sources)
        self.assertEqual(len(directives), len(self.BOMBCHU_HOOKS))
        self.assertEqual({d.address for d in directives}, self.BOMBCHU_HOOKS.keys())
        self.assertTrue(all(d.macro_name is None for d in directives))
        self.assertEqual({d.address >> 16 for d in directives}, {0, 6, 7, 8, 9})
        hooks = scan_hooks(fixture.root, sources)
        self.assertEqual(
            {h.address: (h.kind, h.target, h.protected_size) for h in hooks},
            self.BOMBCHU_HOOKS,
        )
        regions = manifest["protected_regions"]["regions"]
        for address, (_, _, size) in self.BOMBCHU_HOOKS.items():
            with self.subTest(address=f"0x{address:06X}"):
                self.assertTrue(any(
                    int(region["start"], 16) <= address
                    and int(region["end"], 16) >= address + size
                    for region in regions
                ))

    def test_actual_bombchu_hook_moved_to_editor_bank_is_refused(self) -> None:
        fixture, rom = self.bombchu_fixture()
        source = fixture.root / "Items/bombchu_receipt.asm"
        text = source.read_text()
        self.assertEqual(text.count("org $07B594"), 1)
        source.write_text(text.replace("org $07B594", "org $25B594"))
        with self.assertRaisesRegex(ManifestGenerationError, "editor-managed"):
            generate_manifest(fixture.root, dev_rom_path=rom)

    def test_real_fastrom_orgs_use_physical_manifest_ranges(self) -> None:
        manifest = _generate_repo_manifest()
        protected = manifest["protected_regions"]["regions"]
        banks = {
            entry["bank"]: entry for entry in manifest["owned_banks"]["banks"]
        }

        for region in protected:
            self.assertLess(int(region["start"], 16), 0x800000)
            self.assertLessEqual(int(region["end"], 16), 0x800000)

        for start, size in (
            (0x008B6B, 3),  # Menu/menu.asm:26 org $808B6B : LDX.w #$6040
            (0x06F725, 4),
            (0x0DDFB2, 4),  # Menu/menu.asm:29 org $8DDFB2 : LDA.l Menu_ItemIndex, X
        ):
            with self.subTest(start=f"0x{start:06X}", size=size):
                matches = [
                    region
                    for region in protected
                    if int(region["start"], 16) <= start
                    and int(region["end"], 16) >= start + size
                ]
                self.assertEqual(len(matches), 1)

        self.assertFalse(
            {"0x80", "0x86", "0x8D", "0xA0"} & banks.keys()
        )
        lost_woods = [
            region for region in banks["0x20"]["regions"]
            if region["start"] == "0x20F000"
            and region["source"].startswith("Overworld/lost_woods.asm:")
        ]
        self.assertEqual(len(lost_woods), 1)
        file, line = lost_woods[0]["source"].rsplit(":", 1)
        source_line = (REPO_ROOT / file).read_text().splitlines()[int(line) - 1]
        self.assertEqual(source_line.partition(";")[0].strip(), "org $A0F000")

    def test_house_wall_tables_publish_complete_protected_spans(self) -> None:
        manifest = _generate_repo_manifest()
        protected = manifest["protected_regions"]["regions"]

        for start, size in (
            (0x009E1A, 32),
            (0x009E3A, 32),
            (0x00A6B8, 128),
        ):
            with self.subTest(start=f"0x{start:06X}", size=size):
                matches = [
                    region
                    for region in protected
                    if int(region["start"], 16) <= start
                    and int(region["end"], 16) >= start + size
                ]
                self.assertEqual(len(matches), 1)


class PortableBundleManifestTest(unittest.TestCase):
    def setUp(self) -> None:
        self.fixture = ManifestFixture()
        source_rom = self.fixture.write_dev_rom()
        self.bundle_root = self.fixture.root / "first" / "Oracle.yazeproj"
        self.project_root = self.bundle_root / "project"
        self.project_root.mkdir(parents=True)
        shutil.copy2(source_rom, self.bundle_root / "rom")

        self.write_source(
            "Oracle_main.asm",
            'incsrc "Core/active.asm"\n',
        )
        self.write_source(
            "Core/active.asm",
            "org $0D9000 ; @hook kind=data protected_size=$20\n"
            "  dw $0000\n",
        )
        self.write_source(
            "Core/message.asm",
            "org $0ED436\n  JML MessageExpand\n",
        )
        self.write_source(
            "Core/Generated/expanded_messages.asm",
            "Message_18D:\n  db $00\n",
        )
        self.write_source(
            "Data/dialogue/expanded_messages.json",
            '{"format":"yaze-message-bundle","version":1}\n',
        )
        self.write_source(
            "Sprites/Objects/data/minecart_tracks.asm",
            "; fixture track source\n",
        )
        self.write_source(
            "Config/feature_flags.asm",
            "!ENABLE_FIXTURE = 1\n",
        )
        self.write_source(
            "Core/sram.asm",
            "FixtureState = $7EF300\n",
        )
        self.write_source(
            "Scripts/Build/build_rom.sh",
            "#!/bin/sh\n",
        )
        planning = self.project_root / "Docs" / "Dev" / "Planning"
        planning.mkdir(parents=True)
        for filename in (
            "oracle_resource_labels.json",
            "story_events.json",
            "overworld.json",
        ):
            (planning / filename).write_text("{}\n", encoding="utf-8")

        rom_sha1 = hashlib.sha1(
            (self.bundle_root / "rom").read_bytes()
        ).hexdigest()
        write_project_file(self.bundle_root, "Oracle", rom_sha1)
        write_ios_manifest(self.bundle_root, "Oracle", rom_sha1)
        write_bundle_hack_manifest(self.bundle_root)

    def tearDown(self) -> None:
        self.fixture.close()

    def write_source(self, relative: str, content: str) -> Path:
        path = self.project_root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path

    def read_manifest(self) -> dict:
        return json.loads(
            (self.bundle_root / PORTABLE_HACK_MANIFEST).read_text(
                encoding="utf-8"
            )
        )

    def test_manifest_uses_one_bundle_root_namespace_after_relocation(
        self,
    ) -> None:
        manifest = self.read_manifest()
        pipeline = manifest["build_pipeline"]
        self.assertEqual(pipeline["dev_rom"], "rom")
        self.assertEqual(
            pipeline["patched_rom"], "project/Roms/oos168x.sfc"
        )
        self.assertEqual(pipeline["entry_point"], "project/Oracle_main.asm")
        self.assertEqual(
            pipeline["build_script"], "project/Scripts/Build/build_rom.sh"
        )
        self.assertEqual(
            manifest["messages"]["source"]["canonical_bundle_path"],
            "project/Data/dialogue/expanded_messages.json",
        )
        self.assertEqual(
            manifest["minecart_tracks"]["source"]["path"],
            "project/Sprites/Objects/data/minecart_tracks.asm",
        )
        self.assertNotIn(
            str(self.fixture.root),
            json.dumps(manifest, sort_keys=True),
        )
        verify_bundle(self.bundle_root)

        relocated = self.fixture.root / "moved" / "Renamed.yazeproj"
        relocated.parent.mkdir(parents=True)
        shutil.move(self.bundle_root, relocated)
        self.bundle_root = relocated
        self.project_root = relocated / "project"
        verify_bundle(self.bundle_root)

    def test_manifest_root_is_strict_only_when_explicit(self) -> None:
        external_rom = self.bundle_root / "rom"
        local_manifest = generate_manifest(
            self.project_root,
            dev_rom_path=external_rom,
        )
        self.assertEqual(
            local_manifest["build_pipeline"]["dev_rom"],
            str(external_rom.resolve()),
        )

        with self.assertRaisesRegex(
            ManifestGenerationError,
            "Manifest path escapes declared root",
        ):
            generate_manifest(
                self.project_root,
                dev_rom_path=external_rom,
                manifest_root=self.project_root,
            )

    def test_verifier_rejects_stale_source_until_manifest_is_regenerated(
        self,
    ) -> None:
        verify_bundle(self.bundle_root)
        self.write_source(
            "Core/active.asm",
            "org $0D9100 ; @hook kind=data protected_size=$20\n"
            "  dw $0000\n",
        )

        with self.assertRaisesRegex(ValueError, "hack_manifest.json is stale"):
            verify_bundle(self.bundle_root)

        write_bundle_hack_manifest(self.bundle_root)
        verify_bundle(self.bundle_root)

    def test_verifier_rejects_absolute_or_escaping_source_paths(self) -> None:
        for invalid in (
            "/tmp/minecart_tracks.asm",
            "../minecart_tracks.asm",
            r"C:\\Oracle\\minecart_tracks.asm",
        ):
            with self.subTest(path=invalid):
                manifest = self.read_manifest()
                manifest["minecart_tracks"]["source"]["path"] = invalid
                (self.bundle_root / PORTABLE_HACK_MANIFEST).write_text(
                    json.dumps(manifest) + "\n",
                    encoding="utf-8",
                )
                with self.assertRaisesRegex(
                    ValueError,
                    "portable source contract",
                ):
                    verify_bundle(self.bundle_root)
                write_bundle_hack_manifest(self.bundle_root)

    def test_portable_descriptor_is_explicitly_fail_closed(self) -> None:
        descriptor_bytes = (self.bundle_root / "project.yaze").read_bytes()
        self.assertNotIn(b"\r", descriptor_bytes)
        descriptor = descriptor_bytes.decode("utf-8")
        self.assertIn("yaze_version=\n", descriptor)
        self.assertNotIn("yaze_version=0.8.0", descriptor)
        self.assertIn(
            f"hack_manifest_file={PORTABLE_HACK_MANIFEST}\n",
            descriptor,
        )
        self.assertIn(f"build_script={PORTABLE_BUILD_COMMAND}\n", descriptor)
        validate_oracle_project_contract(descriptor)

        unsafe_values = (
            ("save_dungeon_maps=false", "save_dungeon_maps=true"),
            ("save_graphics_sheet=false", "save_graphics_sheet=true"),
            (
                "save_dungeon_water_fill_zones=false",
                "save_dungeon_water_fill_zones=true",
            ),
            ("autosave_enabled=false", "autosave_enabled=true"),
            ("backup_on_save=true", "backup_on_save=false"),
        )
        for safe, unsafe in unsafe_values:
            with self.subTest(field=safe):
                with self.assertRaises(ValueError):
                    validate_oracle_project_contract(
                        descriptor.replace(safe, unsafe, 1)
                    )

        duplicate = descriptor.replace(
            "save_dungeon_maps=false\n",
            "save_dungeon_maps=false\nsave_dungeon_maps=false\n",
            1,
        )
        with self.assertRaisesRegex(ValueError, "exactly one save_dungeon_maps"):
            validate_oracle_project_contract(duplicate)
        with self.assertRaisesRegex(ValueError, "LF-only"):
            validate_oracle_project_contract(descriptor.replace("\n", "\r\n"))


class PortableAllocationLedgerCliTest(unittest.TestCase):
    def test_refresh_export_keeps_ledger_and_rejects_asm_source_escape(self) -> None:
        """Exercise the real CLI with the integrated ledger in a disposable repo."""
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            repo = root / "repo"
            tracked = subprocess.run(
                ["git", "ls-files", "-z"],
                cwd=REPO_ROOT,
                capture_output=True,
                check=True,
            ).stdout.split(b"\0")
            # A reviewed working candidate can have a new, untracked include.
            # Copy only the existing validator's reachable in-root ASM graph,
            # rather than admitting arbitrary untracked fixture contents.
            source_paths = {Path(p.decode()) for p in tracked if p}
            source_paths.update(
                path.relative_to(REPO_ROOT.resolve())
                for path in collect_reachable_asm_sources(REPO_ROOT)
            )
            for relative in sorted(source_paths):
                source = REPO_ROOT / relative
                if source.is_file():
                    destination = repo / relative
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(source, destination)

            fixture = ManifestFixture()
            try:
                rom = repo / "Roms" / "oos168.sfc"
                rom.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(fixture.write_dev_rom(), rom)
                bundle = root / "Oracle.yazeproj"
                result = subprocess.run(
                    [
                        sys.executable,
                        str(repo / "Scripts/Generate/export_yazeproj_bundle.py"),
                        "--rom", str(rom),
                        "--out", str(bundle),
                        "--refresh-planning",
                    ],
                    cwd=repo,
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            finally:
                fixture.close()

            verify_bundle(bundle)
            manifest_path = bundle / PORTABLE_HACK_MANIFEST
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            allocation = manifest["allocation_contracts"]
            canonical = json.loads(
                (repo / "Config/allocation_ownership.json").read_text(
                    encoding="utf-8"
                )
            )
            self.assertEqual(allocation["ledger"], canonical)
            self.assertEqual(
                allocation["ledger_sha256"],
                hashlib.sha256(
                    (repo / "Config/allocation_ownership.json").read_bytes()
                ).hexdigest(),
            )
            self.assertFalse(allocation["allocation_available"])
            self.assertEqual(
                allocation["evidence_status"],
                "requires_validate_allocation_contracts",
            )

            # Path:line provenance is still strict even though ledger source
            # IDs use a different, namespaced schema.
            region = next(
                region
                for bank in manifest["owned_banks"]["banks"]
                for region in bank["regions"]
                if isinstance(region.get("source"), str)
            )
            region["source"] = "../escape.asm:1"
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            with self.assertRaisesRegex(
                ValueError, "Manifest source locations must resolve"
            ):
                verify_bundle(bundle)
            region["source"] = None
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            with self.assertRaisesRegex(
                ValueError, "source must be a path:line string"
            ):
                verify_bundle(bundle)

            ledger_path = (
                bundle / "project/Config/allocation_ownership.json"
            )
            invalid_ledger = json.loads(ledger_path.read_text(encoding="utf-8"))
            invalid_ledger["claims"][0]["provenance"].append("missing:source")
            ledger_path.write_text(
                json.dumps(invalid_ledger), encoding="utf-8"
            )
            with self.assertRaisesRegex(
                ManifestGenerationError, "missing provenance"
            ):
                write_bundle_hack_manifest(bundle)


class RepositoryProjectSafetyTest(unittest.TestCase):
    def test_water_fill_save_scope_is_disabled_exactly_once(self) -> None:
        project_lines = (REPO_ROOT / "Oracle-of-Secrets.yaze").read_text(
            encoding="utf-8"
        ).splitlines()

        self.assertEqual(
            [
                line
                for line in project_lines
                if line.startswith("save_dungeon_water_fill_zones=")
            ],
            ["save_dungeon_water_fill_zones=false"],
        )

    def test_repository_descriptor_satisfies_full_save_contract(self) -> None:
        # The repo descriptor is the desktop (Mac) project: graphics sheet saving is the
        # approved editing workflow; the portable/iOS contract keeps it off.
        project = (REPO_ROOT / "Oracle-of-Secrets.yaze").read_bytes()
        self.assertNotIn(b"\r", project)
        validate_desktop_project_contract(project.decode("utf-8"))

    def test_desktop_and_portable_contracts_stay_separate(self) -> None:
        desktop = (REPO_ROOT / "Oracle-of-Secrets.yaze").read_text(encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "save_graphics_sheet must equal false"):
            validate_oracle_project_contract(desktop)
        with self.assertRaisesRegex(ValueError, "save_graphics_sheet must equal true"):
            validate_desktop_project_contract(
                desktop.replace("save_graphics_sheet=true", "save_graphics_sheet=false", 1)
            )
        with self.assertRaisesRegex(ValueError, "reserved_sheets must include"):
            validate_desktop_project_contract(
                desktop.replace("reserved_sheets=0x7B,0x7C", "reserved_sheets=0x7B", 1)
            )
        unsafe = (
            ("save_dungeon_maps=false", "save_dungeon_maps=true"),
            ("save_dungeon_water_fill_zones=false", "save_dungeon_water_fill_zones=true"),
            ("autosave_enabled=false", "autosave_enabled=true"),
            ("backup_on_save=true", "backup_on_save=false"),
        )
        for safe, bad in unsafe:
            with self.subTest(desktop_field=safe):
                self.assertIn(safe, desktop)
                with self.assertRaises(ValueError):
                    validate_desktop_project_contract(desktop.replace(safe, bad, 1))

    def test_build_preserves_default_and_records_selected_manifest_path(self) -> None:
        build = (REPO_ROOT / "Scripts/Build/build_rom.sh").read_text(
            encoding="utf-8"
        )
        self.assertEqual(
            build.count('--output "$manifest_output"'),
            1,
        )
        self.assertIn('manifest_output="$rom_dir/hack_manifest.json"', build)
        self.assertIn('receipt artifact --name manifest --path "$manifest_output"', build)
        self.assertEqual(
            build.count('manifest_args+=(--manifest-root "$manifest_root")'),
            1,
        )
        self.assertIn('if [[ -n "${OOS_MANIFEST_ROOT:-}" ]]', build)
        self.assertNotIn(
            'manifest_root="${OOS_MANIFEST_ROOT:-$repo_root}"', build
        )
        # Every assembler invocation runs from the repo root (relative includes and
        # portable bundles depend on it), whatever the number of branches.
        lines = build.splitlines()
        invocations = [
            i for i, line in enumerate(lines)
            if line.strip().startswith('"$asar_bin"') and "Oracle_main.asm" in line
        ]
        self.assertGreaterEqual(len(invocations), 2)
        for i in invocations:
            previous = next(
                lines[j].strip() for j in range(i - 1, -1, -1) if lines[j].strip()
            )
            self.assertEqual(previous, 'cd "$repo_root"', lines[i])
        producer_call = 'python3 "$repo_root/Scripts/Rooms/d4_water_rooms.py"'
        self.assertEqual(build.count(producer_call), 1)
        producer_args = build[build.index(producer_call):].split("\n    )", 1)[0]
        for argument in ('--derive-saved', '--root "$repo_root"',
                         '--source "$water_table_rom_arg"',
                         '--output "$repo_root/Dungeons/generated"',
                         '--z3ed "$native_z3ed"'):
            self.assertIn(argument, producer_args)
        self.assertNotIn('--source "$patched_rom"', producer_args)
        self.assertIn(
            'water_fill_dest="$repo_root/Dungeons/generated/water_fill_table.asm"',
            build,
        )
        self.assertIn(
            'cmp -s "$water_fill_tmp" "$water_fill_dest"',
            build,
        )
        self.assertIn(
            'resolved_asar_bin="$(command -v "$asar_bin")"', build
        )
        self.assertIn('asar_bin="$resolved_asar_bin"', build)
        self.assertLess(
            build.index('resolved_asar_bin="$(command -v "$asar_bin")"'),
            build.index("if [[ $emit_symbols -eq 1 ]]"),
        )


class RepositoryMessageSourceTest(unittest.TestCase):
    def test_manifest_exposes_durable_expanded_message_source(self) -> None:
        messages = _generate_repo_manifest()["messages"]

        self.assertEqual(messages["data_start"], "0x2F8026")
        self.assertEqual(messages["data_end"], "0x2FFDFF")
        bundle = json.loads((REPO_ROOT / "Data/dialogue/expanded_messages.json").read_text())
        ids = [0x18D + row["id"] for row in bundle["messages"] if row["bank"] == "expanded"]
        self.assertEqual(min(ids), 0x18D)
        self.assertEqual(len(ids), bundle["counts"]["expanded"])
        self.assertEqual(messages["expanded_range"], {
            "first": "0x18D", "last": f"0x{max(ids):03X}", "count": len(ids),
        })
        self.assertEqual(
            messages["source"],
            {
                "format": "yaze-message-bundle",
                "version": 1,
                "canonical_bundle_path": (
                    "Data/dialogue/expanded_messages.json"
                ),
                "generated_asm_include_path": (
                    "Core/Generated/expanded_messages.asm"
                ),
            },
        )
        policy_text = str(messages)
        self.assertIn("ASM-owned bank $2F", policy_text)
        self.assertIn("Scripts/Build/build_rom.sh 168", policy_text)
        self.assertNotIn("message-write", policy_text)

    def test_build_exposes_manifest_generation_with_explicit_roms(self) -> None:
        project = (REPO_ROOT / "Oracle-of-Secrets.yaze").read_text(
            encoding="utf-8"
        )
        build = (REPO_ROOT / "Scripts/Build/build_rom.sh").read_text(
            encoding="utf-8"
        )

        self.assertIn(
            "hack_manifest_file=Roms/hack_manifest.json",
            project.splitlines(),
        )
        self.assertIn("Scripts/Generate/generate_hack_manifest.py", build)
        self.assertIn('manifest_output="$rom_dir/hack_manifest.json"', build)
        self.assertIn('--output "$manifest_output"', build)
        self.assertIn('--dev-rom "$base_rom"', build)
        self.assertIn('--rom "$patched_rom"', build)
        self.assertLess(
            build.index("run_check collision_source"),
            build.index("run_check assembly"),
        )
        self.assertLess(
            build.index("run_check message_source"),
            build.index("run_check assembly"),
        )
        self.assertLess(
            build.index("run_check assembly"),
            build.index("run_check manifest"),
        )


class RepositoryMinecartTrackSourceTest(unittest.TestCase):
    def test_manifest_exposes_durable_minecart_track_source(self) -> None:
        manifest = _generate_repo_manifest()

        self.assertEqual(manifest["manifest_version"], 3)
        self.assertEqual(
            manifest["minecart_tracks"]["source"],
            {
                "format": "yaze-minecart-track-table",
                "version": 1,
                "path": "Sprites/Objects/data/minecart_tracks.asm",
            },
        )


class DevRomProvenanceTest(unittest.TestCase):
    def setUp(self) -> None:
        self.fixture = ManifestFixture()
        self.fixture.write_text("Oracle_main.asm", "")
        self.canonical = self.fixture.write_dev_rom()

    def tearDown(self) -> None:
        self.fixture.close()

    def write_distinct_rom(self, path: Path) -> Path:
        data = bytearray(self.canonical.read_bytes())
        data[-1] ^= 0xA5
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def test_selected_legacy_rom_drives_pipeline_hash_and_ranges(self) -> None:
        legacy = self.write_distinct_rom(
            self.fixture.root / "Roms" / "oos168_test2.sfc"
        )
        self.fixture.write_rom_value(
            legacy, ROOM_HEADER_BANK_PC, 0x23, 1
        )

        manifest = generate_manifest(
            self.fixture.root,
            dev_rom_path=Path("Roms/oos168_test2.sfc"),
        )

        self.assertEqual(
            manifest["build_pipeline"]["dev_rom"],
            "Roms/oos168_test2.sfc",
        )
        self.assertEqual(
            manifest["rom"]["dev_rom_sha1"],
            hashlib.sha1(legacy.read_bytes()).hexdigest(),
        )
        self.assertNotEqual(
            manifest["rom"]["dev_rom_sha1"],
            hashlib.sha1(self.canonical.read_bytes()).hexdigest(),
        )
        self.assertEqual(
            manifest["rom"]["dev_rom_size"], legacy.stat().st_size
        )
        self.assertEqual(
            manifest["editor_managed_regions"]["regions"],
            [
                {"start": "0x07F61D", "end": "0x07F86D"},
                {"start": "0x238280", "end": "0x2392B0"},
                {"start": "0x258090", "end": "0x258408"},
                {"start": "0x258450", "end": "0x25F000"},
            ],
        )

    def test_external_dev_rom_uses_absolute_manifest_path(self) -> None:
        with tempfile.TemporaryDirectory() as external_dir:
            external = self.write_distinct_rom(
                Path(external_dir) / "override.sfc"
            ).resolve()

            manifest = generate_manifest(
                self.fixture.root,
                dev_rom_path=external,
            )

            self.assertEqual(
                manifest["build_pipeline"]["dev_rom"], str(external)
            )
            self.assertEqual(
                manifest["rom"]["dev_rom_sha1"],
                hashlib.sha1(external.read_bytes()).hexdigest(),
            )

    def test_explicit_missing_dev_rom_fails_closed(self) -> None:
        missing = Path("Roms/missing.sfc")

        with self.assertRaisesRegex(
            ManifestGenerationError,
            "Editable dev ROM not found:.*Roms/missing.sfc",
        ):
            generate_manifest(
                self.fixture.root,
                dev_rom_path=missing,
            )

    def test_explicit_missing_patched_rom_fails_closed(self) -> None:
        missing = Path("Roms/missing-patched.sfc")

        with self.assertRaisesRegex(
            ManifestGenerationError,
            "Patched ROM not found:.*Roms/missing-patched.sfc",
        ):
            generate_manifest(
                self.fixture.root,
                rom_path=missing,
            )

    def test_cli_records_selected_dev_and_patched_rom_paths(self) -> None:
        legacy = self.write_distinct_rom(
            self.fixture.root / "Roms" / "oos168_test2.sfc"
        )
        patched = self.fixture.root / "Roms" / "oos169x.sfc"
        patched.write_bytes(b"patched-rom")
        output = self.fixture.root / "Roms" / "hack_manifest.json"

        result = subprocess.run(
            [
                sys.executable,
                str(GENERATE_DIR / "generate_hack_manifest.py"),
                "--root",
                str(self.fixture.root),
                "--output",
                str(output),
                "--dev-rom",
                str(legacy),
                "--rom",
                str(patched),
                "--hook-source",
                "python-scan",
            ],
            check=False,
            capture_output=True,
            text=True,
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        manifest = json.loads(output.read_text(encoding="utf-8"))
        self.assertEqual(manifest["hook_source"]["mode"], "python-scan")
        self.assertFalse(manifest["protected_regions"]["exact"])
        self.assertEqual(manifest["build_pipeline"]["assembler"], "asar")
        self.assertEqual(
            manifest["build_pipeline"]["dev_rom"],
            "Roms/oos168_test2.sfc",
        )
        self.assertEqual(
            manifest["build_pipeline"]["patched_rom"],
            "Roms/oos169x.sfc",
        )
        self.assertEqual(manifest["rom"]["path"], "Roms/oos169x.sfc")


class DungeonStreamRegionsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.fixture = ManifestFixture()
        self.fixture.write_text("Oracle_main.asm", "")

    def tearDown(self) -> None:
        self.fixture.close()

    def test_manifest_emits_exact_live_dungeon_layout(self) -> None:
        rom_path = self.fixture.write_dev_rom()

        manifest = generate_manifest(
            self.fixture.root,
            dev_rom_path=rom_path,
        )

        self.assertEqual(
            manifest["dungeon_stream_regions"],
            {
                "objects": {
                    "pointer_table": "0x1F8000",
                    "pointer_count": OBJECT_ROOM_COUNT,
                    "pointer_encoding": "long24",
                    "strategy": "copy_on_write",
                    "data_regions": [
                        {"start": "0x0A8000", "end": "0x0AB730"},
                        {"start": "0x1F8780", "end": "0x208000"},
                        {"start": "0x03EB90", "end": "0x048000"},
                        {"start": "0x278000", "end": "0x288000"},
                        {"start": "0x298000", "end": "0x2A8000"},
                    ],
                    "allocation_regions": [
                        {"start": "0x298000", "end": "0x29841E"},
                        {"start": "0x2986B3", "end": "0x2A8000"},
                    ],
                },
                "sprites": {
                    "pointer_table": "0x09D2B2",
                    "pointer_count": DUNGEON_ROOM_COUNT,
                    "pointer_encoding": "bank16",
                    "pointer_bank": "0x09",
                    "strategy": "copy_on_write",
                    "data_regions": [{"start": "0x09D502", "end": "0x09EC9F"}],
                    "allocation_regions": [{"start": "0x09D502", "end": "0x09EC9F"}],
                },
                "pot_items": {
                    "pointer_table": "0x01DB69",
                    "pointer_count": DUNGEON_ROOM_COUNT,
                    "pointer_encoding": "bank16",
                    "pointer_bank": "0x01",
                    "strategy": "repack_all",
                    "data_regions": [{"start": "0x01DDE7", "end": "0x01E6B2"}],
                    "allocation_regions": [{"start": "0x01DDE7", "end": "0x01E6B2"}],
                },
            },
        )

    def test_oosr_objects_320_accepts_shared_empty_placeholder_at_1f8780(self) -> None:
        rom_path = self.fixture.write_dev_rom()
        data = bytearray(rom_path.read_bytes())
        # Point OOSR Wind Tribe / expanded rooms ($012C..$012E, $013F) at $1F:8780
        for rid in (0x12C, 0x12D, 0x12E, 0x13F):
            off = 0xF8000 + rid * 3
            data[off : off + 3] = (0x1F8780).to_bytes(3, "little")
        rom_path.write_bytes(data)

        regions = derive_dungeon_stream_regions(rom_path)
        self.assertEqual(regions["objects"]["pointer_count"], 320)
        self.assertEqual(regions["sprites"]["pointer_count"], 296)
        self.assertEqual(
            regions["objects"]["data_regions"][1],
            {"start": "0x1F8780", "end": "0x208000"},
        )

    def test_pot_items_layout_follows_the_loader_bank_operand(self) -> None:
        rom_path = self.fixture.write_dev_rom(pot_bank=POT_EXPANDED_BANK)

        pot_items = derive_dungeon_stream_regions(rom_path)["pot_items"]

        self.assertEqual(
            pot_items,
            {
                "pointer_table": "0x01DB69",
                "pointer_count": DUNGEON_ROOM_COUNT,
                "pointer_encoding": "bank16",
                "pointer_bank": "0x5C",
                "strategy": "repack_all",
                "data_regions": [{"start": "0x5C8000", "end": "0x5CFFFE"}],
                "allocation_regions": [{"start": "0x5C8000", "end": "0x5CB000"}],
            },
        )

    def test_pot_items_expanded_allocation_reserves_bank5c_ow_gfx(self) -> None:
        rom = self.fixture.write_dev_rom(pot_bank=POT_EXPANDED_BANK)
        data = bytearray(rom.read_bytes())
        # Point room 0x000 into the reserved Bank $5C OW GFX window ($5C:B000 = PC 0x2E3000)
        data[POT_POINTER_TABLE_PC : POT_POINTER_TABLE_PC + 2] = bytes.fromhex("00 B0")
        data[0x2E3000 : 0x2E3002] = bytes.fromhex("FF FF")
        rom.write_bytes(data)
        with self.assertRaisesRegex(
            ManifestGenerationError, "room 0x000.*outside pot-item allocation region"
        ):
            derive_dungeon_stream_regions(rom)

    def test_expanded_pot_slots_include_real_cellar_and_empty_sentinel(self) -> None:
        rom = self.fixture.write_dev_rom(pot_bank=POT_EXPANDED_BANK)
        data = bytearray(rom.read_bytes())
        data[METADATA_PC : METADATA_PC + 4] = b"OOSR"
        data[ROOM_HEADER_POINTER_PC - 1] = 0xBF
        data[METADATA_PC + 18 : METADATA_PC + 20] = V2_BASE.to_bytes(2, "little")
        data[METADATA_PC + 20 : METADATA_PC + 24] = (0x228000).to_bytes(4, "little")
        final_slot = POT_POINTER_TABLE_PC + 2 * (V2_BASE - 1)
        data[final_slot : final_slot + 2] = bytes.fromhex("FE FF")
        cellar_slot = POT_POINTER_TABLE_PC + 2 * 0x12F
        data[cellar_slot : cellar_slot + 2] = bytes.fromhex("2D 89")
        cellar = POT_EXPANDED_DATA_START_PC + 0x92D
        data[cellar : cellar + 8] = bytes.fromhex("CC 1A 0C D0 1A 0C FF FF")

        for version, count in ((1, V2_BASE), (2, V2_COUNT)):
            with self.subTest(version=version):
                data[METADATA_PC + 4 : METADATA_PC + 8] = (
                    version.to_bytes(2, "little") + count.to_bytes(2, "little")
                )
                rom.write_bytes(data)
                pots = derive_dungeon_stream_regions(rom)["pot_items"]
                self.assertEqual(pots["pointer_count"], V2_BASE)
                self.assertEqual(pots["data_regions"][0]["end"], "0x5D8000")
                self.assertEqual(pots["allocation_regions"][0]["end"], "0x5CB000")

        # The last room must be checked too. No stream may borrow the sentinel
        # as its own terminator when it starts inside the allocation pool.
        data[final_slot : final_slot + 2] = bytes.fromhex("FB FF")
        rom.write_bytes(data)
        with self.assertRaisesRegex(ManifestGenerationError, "room 0x13F"):
            derive_dungeon_stream_regions(rom)

    def test_pot_bank_loader_mismatches_fail_closed(self) -> None:
        cases = {
            # Operand says $5C while the data is still in bank $01: bank
            # $5C is empty, so the reserved pad FFFF is missing.
            "operand_without_migration": (
                0x01,
                POT_BANK_OPERAND_PC,
                POT_EXPANDED_BANK,
                "pot-item pad sentinel",
            ),
            "pad_sentinel_overwritten": (
                POT_EXPANDED_BANK,
                POT_EXPANDED_PAD_SENTINEL_PC,
                0x00,
                "pot-item pad sentinel",
            ),
            "pad_word_left_in_bank_01": (
                POT_EXPANDED_BANK,
                POT_PAD_WORDS_PC + 2,
                0xB0,
                "pot-item pad word 1 ",
            ),
            # Data migrated but the operand still says $01.
            "migration_without_operand": (
                POT_EXPANDED_BANK,
                POT_BANK_OPERAND_PC,
                0x01,
                "outside pot-item data region",
            ),
            "unsupported_bank": (
                0x01,
                POT_BANK_OPERAND_PC,
                0x5B,
                r"pot-item bank operand .* is \$5B",
            ),
            "wram_bank": (
                0x01,
                POT_BANK_OPERAND_PC,
                0x7E,
                r"pot-item bank operand .* is \$7E",
            ),
            "loader_opcode_changed": (
                0x01,
                POT_BANK_LOADER_PC,
                0xEA,
                "pot-item bank loader",
            ),
            "loader_high_byte_changed": (
                0x01,
                POT_BANK_LOADER_PC + 2,
                0x01,
                "pot-item bank loader",
            ),
        }
        for name, (pot_bank, target_pc, replacement, expected) in cases.items():
            with self.subTest(name=name):
                rom_path = self.fixture.write_dev_rom(
                    pot_bank=pot_bank, rom_size=0x400000
                )
                self.fixture.write_rom_value(rom_path, target_pc, replacement, 1)
                with self.assertRaisesRegex(ManifestGenerationError, expected):
                    derive_dungeon_stream_regions(rom_path)

    def test_invalid_live_stream_pointers_fail_closed(self) -> None:
        mutations = {
            "object": (
                0xF8000,
                _pc_to_snes(0x60000),
                3,
                "object pointer for room 0x000",
            ),
            "sprite": (
                0x4D2B2,
                0xD501,
                2,
                "minimum sprite pointer",
            ),
            "pot": (
                POT_POINTER_TABLE_PC,
                0x7000,
                2,
                "pot-item pointer for room 0x000 is unmapped",
            ),
            "pot_below_fixed_floor": (
                POT_POINTER_TABLE_PC,
                0xDDBD,
                2,
                "pot-item pointer for room 0x000.*outside pot-item data region",
            ),
        }
        for name, (target_pc, replacement, size, expected) in mutations.items():
            with self.subTest(name=name):
                rom_path = self.fixture.write_dev_rom()
                self.fixture.write_rom_value(
                    rom_path,
                    target_pc,
                    replacement,
                    size,
                )
                with self.assertRaisesRegex(ManifestGenerationError, expected):
                    derive_dungeon_stream_regions(rom_path)

    def test_streams_must_terminate_before_region_or_bank_end(self) -> None:
        mutations = {
            "object": (
                0xF8000,
                _pc_to_snes(OBJECT_DATA_REGIONS_PC[0][1] - 1),
                3,
                "objects stream for room 0x000 is missing its two-byte header",
            ),
            "sprite": (
                0x4D2B2,
                _pc_to_snes(SPRITE_DATA_END_PC - 1) & 0xFFFF,
                2,
                "sprites stream for room 0x000 has no 0xFF terminator",
            ),
            "pot": (
                POT_POINTER_TABLE_PC,
                _pc_to_snes(POT_DATA_END_PC - 1) & 0xFFFF,
                2,
                "pot_items stream for room 0x000 has no 0xFFFF terminator",
            ),
        }
        for name, (target_pc, replacement, size, expected) in mutations.items():
            with self.subTest(name=name):
                rom_path = self.fixture.write_dev_rom()
                self.fixture.write_rom_value(
                    rom_path,
                    target_pc,
                    replacement,
                    size,
                )
                with self.assertRaisesRegex(ManifestGenerationError, expected):
                    derive_dungeon_stream_regions(rom_path)


class EditorManagedRegionsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.fixture = ManifestFixture()
        self.fixture.write_text("Oracle_main.asm", "")

    def tearDown(self) -> None:
        self.fixture.close()

    def test_derives_exact_editor_managed_ranges(self) -> None:
        rom_path = self.fixture.write_dev_rom()

        regions = derive_editor_managed_regions(rom_path)

        self.assertEqual(
            regions,
            [
                {"start": "0x07F61D", "end": "0x07F86D"},
                {"start": "0x228280", "end": "0x2292B0"},
                {"start": "0x258090", "end": "0x258408"},
                {"start": "0x258450", "end": "0x25F000"},
            ],
        )

    def test_oost_split_world1_ownership_requires_active_canonical_tables(self) -> None:
        rom = self.fixture.write_dev_rom(rom_size=0x400000)
        data = bytearray(rom.read_bytes())
        header = bytes.fromhex(
            "4f4f5354 0100 0400 0010 0300 00803d00 00c06400 00803d00 00c06700 00000000")
        data[0x7FF10:0x7FF30] = header
        rom.write_bytes(data)
        fallback = derive_editor_managed_regions(rom)
        data[0x7FF16] = 5
        rom.write_bytes(data)
        self.assertEqual(derive_editor_managed_regions(rom), fallback + [
            {"start": "0x64C000", "end": "0x658000"},
            {"start": "0x67C000", "end": "0x688000"},
        ])
        w1_w2_header = bytes.fromhex(
            "4f4f5354 0100 0f00 0010 0300 00803d00 00c06400 00c02100 00c06700 00c02400")
        data[0x7FF10:0x7FF30] = w1_w2_header
        rom.write_bytes(data)
        self.assertEqual(
            derive_editor_managed_regions(rom),
            sorted(
                fallback + [
                    {"start": "0x21C000", "end": "0x228000"},
                    {"start": "0x24C000", "end": "0x258000"},
                    {"start": "0x64C000", "end": "0x658000"},
                    {"start": "0x67C000", "end": "0x688000"},
                ],
                key=lambda r: int(r["start"], 16),
            ),
        )
        data[0x7FF22] = 0x65
        rom.write_bytes(data)
        with self.assertRaisesRegex(ManifestGenerationError, "Unsupported OOST"):
            derive_editor_managed_regions(rom)

    def test_oost_bounds_reject_unbounded_or_overlapping_kit(self) -> None:
        path = "Dungeons/Data/kits/kits.asm"
        regions = [{"start": "0x64C000", "end": "0x658000"}]
        for org, tail, ok in [
            (0x649300, 'assert pc() <= $649900, "kit slice one"', True),
            (0x649900, 'assert pc() <= $64A000, "kit slice two"', True),
            (0x649900, 'assert pc() <= $64C100, "overlaps table"', False),
            (0x64A000, 'assert pc() <= $64C000, "kit limit"', True),
            (0x64C000, 'assert pc() <= $64F000, "old placement"', False),
            (0x64A000, 'assert pc() <= $64C000, "kit limit"\ndb $01', False),
            (0x64A000, 'if 0\nassert pc() <= $64C000\nendif', False),
        ]:
            with self.subTest(org=org, tail=tail):
                self.fixture.write_text(path, f"org ${org:06X}\ndb $01\n{tail}\npullpc\n")
                hook = HookEntry(org, "kit", "data", None, path + ":1")
                def validate():
                    _validate_expanded_hooks_disjoint_from_editor_regions(
                        [hook], regions, self.fixture.root)
                if ok:
                    validate()
                else:
                    with self.assertRaises(ManifestGenerationError):
                        validate()

    def test_native_authoring_table_is_exact_editor_managed_range(self) -> None:
        rom_path = self.fixture.write_dev_rom()
        self.assertNotIn(
            {"start": "0x4DD000", "end": "0x4DF000"},
            derive_editor_managed_regions(rom_path),
        )

        with patch(
            "lyra_native_loaders.read_native_directory",
            return_value=(192, 0x4E, {412: (0x4DD000, 256)}),
        ):
            regions = derive_editor_managed_regions(rom_path)
        self.assertEqual(regions[-1], {"start": "0x4DD000", "end": "0x4DF000"})
        self.assertEqual(len(regions), 5)

        for entry in ((0x4DD100, 256), (0x4DD000, 257)):
            with patch(
                "lyra_native_loaders.read_native_directory",
                return_value=(192, 0x4E, {412: entry}),
            ):
                with self.assertRaisesRegex(
                    ManifestGenerationError, "table 412 moved"
                ):
                    derive_editor_managed_regions(rom_path)

    def _bounded_hook_fixture(self) -> tuple[list[HookEntry], list[dict]]:
        self.fixture.write_text(
            "Overworld/special_overworld_resident.asm",
            "assert !LYRA_CURRENT_RESIDENT_CODE_END-!LYRA_CURRENT_RESIDENT_CODE_BASE <= $0600\n"
            'assert pc() <= !LYRA_CURRENT_RESIDENT_CODE_END, "bound"\n',
        )
        self.fixture.write_text(
            "Overworld/special_overworld_graphics.asm",
            "assert !SPECIAL_OVERWORLD_RESOURCE_CODE_END == $4DD000\n"
            "assert pc() <= !SPECIAL_OVERWORLD_RESOURCE_CODE_END\n",
        )
        hooks = [
            HookEntry(0x4DC200, "resident", "data", None,
                      "Overworld/special_overworld_resident.asm:77"),
            HookEntry(0x4DC800, "graphics", "data", None,
                      "Overworld/special_overworld_graphics.asm:47"),
        ]
        return hooks, [{"start": "0x4DD000", "end": "0x4DF000"}]

    def _assert_refused(self, hooks, regions, message) -> None:
        with self.assertRaisesRegex(ManifestGenerationError, message):
            _validate_expanded_hooks_disjoint_from_editor_regions(
                hooks, regions, self.fixture.root
            )

    def test_named_bounded_hooks_pass_before_native_authoring_table(self) -> None:
        hooks, regions = self._bounded_hook_fixture()
        _validate_expanded_hooks_disjoint_from_editor_regions(
            hooks, regions, self.fixture.root
        )

    def test_third_hook_before_native_authoring_table_is_refused(self) -> None:
        hooks, regions = self._bounded_hook_fixture()
        hooks.append(HookEntry(0x4DC900, "third", "data", None,
                               "Overworld/other.asm:1"))
        self._assert_refused(hooks, regions, "exact end is unknown")

    def test_moved_named_hooks_are_refused(self) -> None:
        for index, moved in ((0, 0x4DC300), (1, 0x4DC900)):
            with self.subTest(moved=hex(moved)):
                hooks, regions = self._bounded_hook_fixture()
                hooks[index].address = moved
                self._assert_refused(hooks, regions, "exact end is unknown")

    def test_named_hook_without_bounding_assert_is_refused(self) -> None:
        for index, path in enumerate((
            "Overworld/special_overworld_resident.asm",
            "Overworld/special_overworld_graphics.asm",
        )):
            for replacement in ("", "; assert pc() <= !DISABLED\n"):
                with self.subTest(path=path, replacement=replacement):
                    hooks, regions = self._bounded_hook_fixture()
                    self.fixture.write_text(path, replacement)
                    self._assert_refused(
                        hooks[index:index + 1], regions, "lost its bounding assert"
                    )

    def test_bounded_hook_exemption_covers_only_table_412(self) -> None:
        hooks, _ = self._bounded_hook_fixture()
        self._assert_refused(
            hooks[:1],
            [{"start": "0x4DCF00", "end": "0x4DD000"}],
            "exact end is unknown",
        )

    def test_bounded_hook_end_past_table_start_is_refused(self) -> None:
        hooks, regions = self._bounded_hook_fixture()
        key = ("Overworld/special_overworld_graphics.asm", 0x4DC800)
        original = BOUNDED_HOOKS_BEFORE_NATIVE_AUTHORING_METADATA[key]
        with patch.dict(
            BOUNDED_HOOKS_BEFORE_NATIVE_AUTHORING_METADATA,
            {key: (0x4DD001, original[1])},
        ):
            self._assert_refused(hooks[1:], regions, "past editor range start")

    OW_PALETTE_REGIONS = [
        {"start": "0x45F400", "end": "0x45F860"},
        {"start": "0x45F900", "end": "0x468000"},
    ]

    def test_ow_palette_tables_are_editor_managed_only_when_enabled(self) -> None:
        rom_path = self.fixture.write_dev_rom(rom_size=0x400000)
        disabled = derive_editor_managed_regions(rom_path)
        enabled = derive_editor_managed_regions(rom_path, ow_palette_tables=True)
        for region in self.OW_PALETTE_REGIONS:
            self.assertNotIn(region, disabled)
            self.assertIn(region, enabled)
        # The gap between the Main and Aux records stays ASM-owned.
        self.assertNotIn({"start": "0x45F860", "end": "0x45F900"}, enabled)
        self.assertEqual(len(enabled), len(disabled) + 2)

    def test_ow_palette_tables_not_granted_on_a_rom_without_bank_45(self) -> None:
        rom_path = self.fixture.write_dev_rom()
        self.assertEqual(
            derive_editor_managed_regions(rom_path, ow_palette_tables=True),
            derive_editor_managed_regions(rom_path),
        )

    def _bank45_hook_fixture(self) -> tuple[list[HookEntry], list[dict]]:
        hooks = []
        for (source, address), (end, _) in BOUNDED_HOOKS_BEFORE_OW_PALETTE_TABLES.items():
            self.fixture.write_text(
                source, f'assert pc() <= ${end:06X}, "bound"\n'
            )
            hooks.append(HookEntry(address, source, "data", None, f"{source}:1"))
        return hooks, list(self.OW_PALETTE_REGIONS)

    def test_bank45_emitters_bounded_below_palette_tables_pass(self) -> None:
        hooks, regions = self._bank45_hook_fixture()
        _validate_expanded_hooks_disjoint_from_editor_regions(
            hooks, regions, self.fixture.root
        )

    def test_unlisted_bank45_hook_before_palette_tables_is_refused(self) -> None:
        hooks, regions = self._bank45_hook_fixture()
        hooks.append(HookEntry(0x45F200, "other", "data", None,
                               "Overworld/other.asm:1"))
        self._assert_refused(hooks, regions, "exact end is unknown")

    def test_bank45_emitter_without_bounding_assert_is_refused(self) -> None:
        hooks, regions = self._bank45_hook_fixture()
        self.fixture.write_text("Overworld/aux_palette_extension.asm",
                                "assert pc() <= $45F800\n")
        aux = [h for h in hooks if h.address == 0x45F000]
        self._assert_refused(aux, regions, "lost its bounding assert")

    def test_manifest_v3_includes_derived_editor_ranges(self) -> None:
        self.fixture.write_dev_rom()

        manifest = generate_manifest(self.fixture.root)

        self.assertEqual(manifest["manifest_version"], 3)
        self.assertEqual(
            manifest["build_pipeline"]["entry_point"], "Oracle_main.asm"
        )
        self.assertEqual(
            manifest["editor_managed_regions"]["regions"],
            [
                {"start": "0x07F61D", "end": "0x07F86D"},
                {"start": "0x228280", "end": "0x2292B0"},
                {"start": "0x258090", "end": "0x258408"},
                {"start": "0x258450", "end": "0x25F000"},
            ],
        )

    def test_duplicate_room_header_pointer_fails_closed(self) -> None:
        rom_path = self.fixture.write_dev_rom(duplicate_room=1)

        with self.assertRaisesRegex(
            ManifestGenerationError,
            "Room-header pointers are not unique",
        ):
            derive_editor_managed_regions(rom_path)

    def test_custom_collision_pointer_into_water_fill_tail_fails_closed(
        self,
    ) -> None:
        rom_path = self.fixture.write_dev_rom()
        data = bytearray(rom_path.read_bytes())
        data[METADATA_PC : METADATA_PC + 8] = b"OOSR\x01\x00\x40\x01"
        rom_path.write_bytes(data)
        self.assertIn(
            {"start": "0x258090", "end": "0x258450"},
            derive_editor_managed_regions(rom_path),
        )
        self.fixture.write_rom_value(
            rom_path,
            CUSTOM_COLLISION_POINTER_TABLE_PC + 0x13F * 3,
            _pc_to_snes(CUSTOM_COLLISION_DATA_END_PC),
            3,
        )

        with self.assertRaisesRegex(
            ManifestGenerationError,
            "custom-collision pointer for room 0x13F.*outside the "
            "editor-owned region",
        ):
            derive_editor_managed_regions(rom_path)

    def test_custom_collision_stream_cannot_cross_water_fill_tail(self) -> None:
        rom_path = self.fixture.write_dev_rom()
        self.fixture.write_rom_value(
            rom_path,
            CUSTOM_COLLISION_POINTER_TABLE_PC,
            _pc_to_snes(CUSTOM_COLLISION_DATA_END_PC - 1),
            3,
        )
        data = bytearray(rom_path.read_bytes())
        data[CUSTOM_COLLISION_DATA_END_PC - 1] = 0xFF
        rom_path.write_bytes(data)

        with self.assertRaisesRegex(
            ManifestGenerationError,
            "crosses reserved WaterFill data",
        ):
            derive_editor_managed_regions(rom_path)

    def test_custom_collision_geometry_must_fit_64x64_map(self) -> None:
        malformed_streams = {
            "zero_dimension": (
                b"\x00\x00\x00\x01\xFF\xFF",
                "zero dimension 0x1",
            ),
            "single_offset_0x1000": (
                b"\xF0\xF0\x00\x10\x07\xFF\xFF",
                "single-tile offset 0x1000.*outside the 64x64 map",
            ),
            "rectangle_crosses_right_edge": (
                b"\xFF\x0F\x02\x01\x01\x02\xFF\xFF",
                "offset 0x0FFF with size 2x1 exceeds the 64x64 map",
            ),
        }
        for name, (stream, expected) in malformed_streams.items():
            with self.subTest(name=name):
                rom_path = self.fixture.write_dev_rom()
                data = bytearray(rom_path.read_bytes())
                end = CUSTOM_COLLISION_DATA_START_PC + len(stream)
                data[CUSTOM_COLLISION_DATA_START_PC:end] = stream
                rom_path.write_bytes(data)

                with self.assertRaisesRegex(
                    ManifestGenerationError, expected
                ):
                    derive_editor_managed_regions(rom_path)

    def test_low_half_header_table_pointer_fails_closed(self) -> None:
        rom_path = self.fixture.write_dev_rom()
        self.fixture.write_rom_value(
            rom_path, ROOM_HEADER_POINTER_PC, 0x220000, 3
        )

        with self.assertRaisesRegex(
            ManifestGenerationError,
            "Room-header pointer-table operand "
            "0x220000 is not a high-half LoROM pointer",
        ):
            derive_editor_managed_regions(rom_path)

    def test_wram_header_table_pointer_fails_closed(self) -> None:
        rom_path = self.fixture.write_dev_rom()
        self.fixture.write_rom_value(
            rom_path, ROOM_HEADER_POINTER_PC, 0x7E8000, 3
        )

        with self.assertRaisesRegex(
            ManifestGenerationError,
            "Room-header pointer-table operand 0x7E8000 points to WRAM",
        ):
            derive_editor_managed_regions(rom_path)

    def test_low_half_room_header_pointer_fails_closed(self) -> None:
        rom_path = self.fixture.write_dev_rom()
        self.fixture.write_rom_value(rom_path, 0x110000, 0x0280, 2)

        with self.assertRaisesRegex(
            ManifestGenerationError,
            "Room-header pointer for room 0x000 "
            "0x220280 is not a high-half LoROM pointer",
        ):
            derive_editor_managed_regions(rom_path)

    def test_wram_room_header_bank_fails_closed(self) -> None:
        rom_path = self.fixture.write_dev_rom()
        self.fixture.write_rom_value(
            rom_path, ROOM_HEADER_BANK_PC, 0x7E, 1
        )

        with self.assertRaisesRegex(
            ManifestGenerationError,
            "Room-header pointer for room 0x000 "
            "0x7E8280 points to WRAM",
        ):
            derive_editor_managed_regions(rom_path)

    def test_manifest_v3_canonicalizes_legacy_low_half_hook(self) -> None:
        hook = HookEntry(
            address=0x1E7F21,
            name="ArrghusHook",
            kind="patch",
            target=None,
            source="Sprites/Bosses/arrghus.asm:3",
            module="Sprites",
        )

        regions = compute_protected_regions([hook])

        self.assertEqual(regions[0]["start"], "0x1EFF21")
        self.assertEqual(regions[0]["end"], "0x1EFF25")


class ExactHookSourceTest(unittest.TestCase):
    """z3asm hooks.json mode: exact spans, hash-gated, fail closed."""

    def setUp(self) -> None:
        self.fixture = ManifestFixture()
        self.fixture.write_text("Oracle_main.asm", "")
        self.dev_rom = self.fixture.write_dev_rom()
        self.patched = self.fixture.root / "Roms" / "oos168x.sfc"
        self.patched.write_bytes(self.dev_rom.read_bytes())
        self.hooks_path = self.fixture.root / "Roms" / "hooks.json"
        self.output = self.fixture.root / "Roms" / "hack_manifest.json"

    def tearDown(self) -> None:
        self.fixture.close()

    def write_hooks(self, hooks: list[dict], **rom_overrides: object) -> None:
        data = self.patched.read_bytes()
        rom = {
            "path": "Roms/oos168x.sfc",
            "sha256": hashlib.sha256(data).hexdigest(),
            "size": len(data),
        }
        rom.update(rom_overrides)
        for key in [key for key, value in rom.items() if value is None]:
            del rom[key]
        self.hooks_path.write_text(
            json.dumps({"version": 1, "rom": rom, "hooks": hooks}),
            encoding="utf-8",
        )

    @staticmethod
    def hook(address: int, size: int, kind: str = "patch", **extra) -> dict:
        return {"address": f"0x{address:06X}", "size": size, "kind": kind,
                "name": f"hook_{address:06X}", "module": "Core", **extra}

    def build(self) -> dict:
        return generate_manifest(
            self.fixture.root, self.patched, self.dev_rom, self.hooks_path
        )

    def run_cli(self, *hook_args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(GENERATE_DIR / "generate_hack_manifest.py"),
             "--root", str(self.fixture.root), "--output", str(self.output),
             "--dev-rom", str(self.dev_rom), "--rom", str(self.patched),
             *hook_args],
            check=False, capture_output=True, text=True,
        )

    def regions(self, manifest: dict) -> list[tuple[str, str]]:
        return [(r["start"], r["end"]) for r in manifest["protected_regions"]["regions"]]

    # --- provenance gate -------------------------------------------------

    def test_valid_hooks_record_exact_provenance(self) -> None:
        self.write_hooks([self.hook(0x008000, 4, "jsl")])
        manifest = self.build()
        source = manifest["hook_source"]
        self.assertEqual(source["mode"], "z3asm-hooks")
        self.assertTrue(source["exact"])
        self.assertEqual(source["path"], "Roms/hooks.json")
        self.assertEqual(
            source["patched_rom_sha256"],
            hashlib.sha256(self.patched.read_bytes()).hexdigest(),
        )
        self.assertEqual(
            source["sha256"], hashlib.sha256(self.hooks_path.read_bytes()).hexdigest()
        )
        self.assertEqual(manifest["build_pipeline"]["assembler"], "z3asm")
        self.assertTrue(manifest["protected_regions"]["exact"])

    def test_missing_hash_fails_closed(self) -> None:
        self.write_hooks([self.hook(0x008000, 4)], sha256=None)
        with self.assertRaisesRegex(ManifestGenerationError, "no valid rom.sha256"):
            self.build()

    def test_hash_of_other_rom_fails_closed(self) -> None:
        self.write_hooks([self.hook(0x008000, 4)])
        self.fixture.write_rom_value(self.patched, 0x100, 0xAB, 1)
        with self.assertRaisesRegex(ManifestGenerationError, "different ROM"):
            self.build()

    def test_hash_of_editable_base_is_not_accepted_for_patched(self) -> None:
        self.fixture.write_rom_value(self.patched, 0x100, 0xAB, 1)
        base = self.dev_rom.read_bytes()
        self.write_hooks([self.hook(0x008000, 4)],
                         sha256=hashlib.sha256(base).hexdigest(), size=len(base))
        with self.assertRaisesRegex(ManifestGenerationError, "different ROM"):
            self.build()

    def test_size_mismatch_fails_closed(self) -> None:
        self.write_hooks([self.hook(0x008000, 4)], size=123)
        with self.assertRaisesRegex(ManifestGenerationError, "different ROM"):
            self.build()

    def test_unsupported_version_fails_closed(self) -> None:
        self.write_hooks([self.hook(0x008000, 4)])
        data = json.loads(self.hooks_path.read_text())
        data["version"] = 2
        self.hooks_path.write_text(json.dumps(data))
        with self.assertRaisesRegex(ManifestGenerationError, "unsupported version"):
            self.build()

    def test_invalid_entries_fail_closed(self) -> None:
        cases = [
            (self.hook(0x008000, 0), "invalid size"),
            (self.hook(0x008000, -4), "invalid size"),
            (self.hook(0x008000, True), "invalid size"),
            (self.hook(0x008000, 4, "mystery"), "invalid kind"),
            ({"size": 4, "kind": "patch"}, "invalid address"),
            (self.hook(0x7E2100, 4), "WRAM"),
            (self.hook(0x008000, 4) | {"address": "0x000100"}, "high-half"),
            (self.hook(0x408000, 4), "past the patched ROM"),
            (self.hook(0x3FFFFE, 4), "past the patched ROM"),
        ]
        for entry, pattern in cases:
            with self.subTest(entry=entry):
                self.write_hooks([entry])
                with self.assertRaisesRegex(ManifestGenerationError, pattern):
                    self.build()

    def test_missing_hooks_file_fails_closed(self) -> None:
        with self.assertRaisesRegex(ManifestGenerationError, "Hook file not found"):
            self.build()

    def test_exact_mode_requires_patched_rom(self) -> None:
        self.write_hooks([self.hook(0x008000, 4)])
        with self.assertRaisesRegex(ManifestGenerationError, "requires the patched ROM"):
            generate_manifest(self.fixture.root, None, self.dev_rom, self.hooks_path)

    # --- CLI modes ---------------------------------------------------------

    def test_cli_requires_exactly_one_hook_source(self) -> None:
        self.write_hooks([self.hook(0x008000, 4)])
        neither = self.run_cli()
        self.assertNotEqual(neither.returncode, 0)
        self.assertIn("one of the arguments --hooks --hook-source is required", neither.stderr)
        both = self.run_cli("--hooks", str(self.hooks_path), "--hook-source", "python-scan")
        self.assertNotEqual(both.returncode, 0)
        self.assertIn("not allowed with argument", both.stderr)
        self.assertFalse(self.output.exists())

    def test_cli_rejection_keeps_previous_manifest(self) -> None:
        self.write_hooks([self.hook(0x008000, 4)])
        ok = self.run_cli("--hooks", str(self.hooks_path))
        self.assertEqual(ok.returncode, 0, ok.stderr)
        previous = self.output.read_bytes()

        self.fixture.write_rom_value(self.patched, 0x100, 0xAB, 1)  # stale hooks
        rejected = self.run_cli("--hooks", str(self.hooks_path))
        self.assertEqual(rejected.returncode, 1)
        self.assertIn("different ROM", rejected.stderr)
        self.assertEqual(self.output.read_bytes(), previous)
        self.assertEqual(
            [p.name for p in self.output.parent.iterdir() if p.name.endswith(".tmp")], []
        )

    # --- exact spans -------------------------------------------------------

    def test_touching_spans_merge_and_one_byte_gap_stays_editable(self) -> None:
        self.write_hooks([
            self.hook(0x0DB080, 2, "data"),
            self.hook(0x0DB082, 2, "data"),   # touches: merged
            self.hook(0x0DB085, 1, "data"),   # one-byte gap at $0DB084
            self.hook(0x0DB090, 4, "data"),
            self.hook(0x0DB091, 1, "data"),   # overlaps: merged
        ])
        self.assertEqual(
            self.regions(self.build()),
            [("0x0DB080", "0x0DB084"), ("0x0DB085", "0x0DB086"),
             ("0x0DB090", "0x0DB094")],
        )

    def test_exact_union_does_not_pad_gaps_like_estimates(self) -> None:
        # Two neighbouring sprite-property writes 8 bytes apart.
        spans = [
            ExactSpan(_snes_to_pc(0x0DB080), _snes_to_pc(0x0DB080) + 1,
                      HookEntry(0x0DB080, "a", "data", None, "", module="Core")),
            ExactSpan(_snes_to_pc(0x0DB088), _snes_to_pc(0x0DB088) + 1,
                      HookEntry(0x0DB088, "b", "data", None, "", module="Core")),
        ]
        exact = compute_exact_protected_regions(spans)
        self.assertEqual(sum(r["size"] for r in exact), 2)
        estimated = compute_protected_regions([s.hook for s in spans])
        self.assertGreater(sum(r["size"] for r in estimated), 2)

    def test_span_crossing_lorom_bank_is_one_canonical_range(self) -> None:
        self.write_hooks([self.hook(0x02FFFE, 4, "data")])
        self.assertEqual(self.regions(self.build()), [("0x02FFFE", "0x038002")])

    def test_exact_sheet_table_protection_includes_unemitted_padding(self) -> None:
        self.fixture.write_text(
            "Oracle_main.asm", 'incsrc "Core/gfx_sheet_table.asm"\n'
        )
        self.fixture.write_text(
            "Core/gfx_sheet_table.asm", "org $23FC00\ndb $00\n"
        )
        self.write_hooks([self.hook(0x23FC00, 1, "data")])
        manifest = self.build()
        self.assertTrue(manifest["protected_regions"]["exact"])
        ranges = manifest["protected_regions"]["regions"]
        self.assertTrue(any(r["start"] == "0x23FC00" and
                            r["end"] == "0x248000" and r["size"] == 0x400
                            for r in ranges))
        self.assertEqual(
            next(b for b in manifest["owned_banks"]["banks"]
                 if b["bank"] == "0x23")["ownership"], "shared")

    def test_shared_bank_write_is_protected_and_neighbor_stays_editable(self) -> None:
        # Bank $28 with an org but no incsrc ownership claim: shared/unclassified.
        self.write_hooks([self.hook(0x288149, 2, "data")])
        manifest = self.build()
        self.assertEqual(self.regions(manifest), [("0x288149", "0x28814B")])

    def test_owned_bank_spans_are_left_to_owned_banks(self) -> None:
        self.fixture.write_text(
            "Oracle_main.asm", "org $308000\nOwned:\n  RTL\n"
        )
        self.write_hooks([self.hook(0x308000, 1, "patch"), self.hook(0x008000, 4, "jsl")])
        manifest = self.build()
        owned = {b["bank"]: b["ownership"] for b in manifest["owned_banks"]["banks"]}
        self.assertIn(owned.get("0x30"), ("asm_owned", "asm_expansion"))
        self.assertEqual(self.regions(manifest), [("0x008000", "0x008004")])

    def test_write_into_editor_managed_range_fails_closed(self) -> None:
        # $07F61D-$07F86D is editor-managed in the fixture dev ROM.
        self.write_hooks([self.hook(0x07F860, 0x20, "data")])
        with self.assertRaisesRegex(ManifestGenerationError, "editor_managed_regions"):
            self.build()

    def test_expanded_write_crossing_into_other_bank_editor_range_fails(self) -> None:
        # Starts in bank $21, crosses into the $22:8280 room-header range.
        self.write_hooks([self.hook(0x21FFF0, 0x300, "data")])
        with self.assertRaisesRegex(ManifestGenerationError, "editor_managed_regions"):
            self.build()

    def test_write_ending_at_editor_range_start_is_allowed(self) -> None:
        self.write_hooks([self.hook(0x07F619, 4, "data")])  # ends at $07F61D
        self.assertEqual(self.regions(self.build()), [("0x07F619", "0x07F61D")])

    def test_writes_into_stream_pointer_tables_and_data_fail_closed(self) -> None:
        cases = [
            (0x1F8000, "objects.pointer_table"),   # object pointer table
            (0x09D2B2, "sprites.pointer_table"),
            (0x01DB69, "pot_items.pointer_table"),
            (0x09D502, "sprites.data_regions"),
        ]
        for address, pattern in cases:
            with self.subTest(address=f"{address:06X}"):
                self.write_hooks([self.hook(address, 1, "data")])
                with self.assertRaisesRegex(ManifestGenerationError, pattern):
                    self.build()

    def test_python_scan_mode_is_unchanged_and_labeled(self) -> None:
        manifest = generate_manifest(self.fixture.root, self.patched, self.dev_rom)
        self.assertEqual(manifest["hook_source"]["mode"], "python-scan")
        self.assertFalse(manifest["protected_regions"]["exact"])
        self.assertEqual(manifest["build_pipeline"]["assembler"], "asar")

    def test_oosr_sprite_ptr_seeds_stay_editor_writable_while_empty_sentinel_protected(self) -> None:
        # Python-scan mode: one-time Bank $09 OOSR v1 ($09:EABC..$09:EAEB) & v2 ($09:EC00..$09:EC1F)
        # pointer table seeds must remain editor-writable, while $09:EAEC..$09:EAED stays protected.
        self.fixture.write_text(
            "Oracle_main.asm",
            (
                "org $09EABC\n  dw $EAEC\n"
                "org $09EAEC ; @hook module=Dungeons name=ExpandedRooms_EmptySpriteListInit kind=data expected_m=none expected_x=none protected_size=2\n  db $00, $FF\n"
                "org $09EC00\n  dw $EAEC\n"
            ),
        )
        manifest = generate_manifest(self.fixture.root, self.patched, self.dev_rom)
        self.assertEqual(self.regions(manifest), [("0x09EAEC", "0x09EAEE")])



class ExperimentalNativeManifestTest(unittest.TestCase):
    def setUp(self):
        import generate_hack_manifest as G
        sys.path.insert(0, str(REPO_ROOT / 'Scripts/Build/tests'))
        import test_special_overworld_resources as F
        self.G, self.N = G, F.R.native
        self.native = F.ExperimentalPageTile16ResourcesTest(); self.native.setUp()
        self.fixture = ManifestFixture(); self.addCleanup(self.fixture.close)
        self.fixture.write_text('Oracle_main.asm', '')
        self.path = self.fixture.write_dev_rom()
        self.dungeon = self.path.read_bytes()
        self.native.address = 0x519000
        self.v5, _ = self.native.install(self.native.rows, authoring=True)
        self.write_native(self.v5)

    def write_native(self, source):
        image = bytearray(source)
        directory = image[self.N.DIRECTORY_PC:self.N.DIRECTORY_PC+self.N.DIRECTORY_SIZE]
        image[:len(self.dungeon)] = self.dungeon
        image[self.N.DIRECTORY_PC:self.N.DIRECTORY_PC+self.N.DIRECTORY_SIZE] = directory
        image[0x140145] = 3
        self.path.write_bytes(self.native.reseal(image))

    def test_explicit_manifest_emits_authenticated_413_default_refuses(self):
        with self.assertRaisesRegex(ManifestGenerationError, 'revision3 or revision4'):
            generate_manifest(self.fixture.root)
        manifest = generate_manifest(self.fixture.root, experimental_page_tile16=True)
        self.assertEqual(manifest['manifest_version'], 3)
        self.assertIn({'start':'0x519000', 'end':'0x519030'},
                      manifest['editor_managed_regions']['regions'])
        self.assertIn({'start':'0x4DD000', 'end':'0x4DF000'},
                      manifest['editor_managed_regions']['regions'])

    def test_corrupt_stale_unknown_and_malformed_native_refuse(self):
        good = self.path.read_bytes(); at=self.N.pc(0x519000)
        mutations=[]
        bad=bytearray(good);bad[at+4]^=1;mutations.append(bytes(bad)) # stale payload CRC
        bad=bytearray(good);bad[self.N.DIRECTORY_PC+28]^=1;mutations.append(bytes(bad))
        bad=bytearray(good);bad[self.N.DIRECTORY_PC+8]=6;mutations.append(bytes(bad))
        bad=bytearray(good);bad[at:at+2]=b'\x7F\x00';mutations.append(self.native.reseal(bad))
        for image in mutations:
            self.path.write_bytes(image)
            with self.subTest(), self.assertRaises(ManifestGenerationError):
                generate_manifest(self.fixture.root, experimental_page_tile16=True)

    def test_cli_explicit_admission_and_failed_output_preservation(self):
        output=self.fixture.write_text('manifest.json','retain previous manifest')
        command=[sys.executable,str(GENERATE_DIR/'generate_hack_manifest.py'),
                 '--root',str(self.fixture.root),'--dev-rom',str(self.path),'--output',str(output),
                 '--hook-source','python-scan']
        refused=subprocess.run(command,capture_output=True,text=True)
        self.assertNotEqual(refused.returncode,0);self.assertEqual(output.read_text(),'retain previous manifest')
        admitted=subprocess.run(command+['--experimental-page-tile16'],capture_output=True,text=True)
        self.assertEqual(admitted.returncode,0,admitted.stderr)
        self.assertIn({'start':'0x519000','end':'0x519030'},json.loads(output.read_text())['editor_managed_regions']['regions'])
        retained=output.read_bytes();image=bytearray(self.path.read_bytes());image[self.N.pc(0x519000)+4]^=1;self.path.write_bytes(image)
        failed=subprocess.run(command+['--experimental-page-tile16'],capture_output=True,text=True)
        self.assertNotEqual(failed.returncode,0);self.assertEqual(output.read_bytes(),retained)

    def test_revision4_manifest_golden_unchanged(self):
        self.write_native(self.native.fixture.source)
        manifest=generate_manifest(self.fixture.root)
        raw=json.dumps(manifest,sort_keys=True,separators=(',',':')).encode()
        self.assertEqual(hashlib.sha256(raw).hexdigest(),'a535dec9f7bc727dab5a23afeba7ab64dddcd98e2829d66c8b93bc263bbcc88a')

    def test_source_attribute_tail_requires_exact_literal_513_byte_span(self):
        root=self.fixture.root
        source='.cache/special_overworld_native_data.asm'
        path=self.fixture.write_text(source,'')
        hook=HookEntry(0x518300,'attributes','patch',None,source+':3')
        regions=[{'start':'0x519000','end':'0x519030'}]
        defines={f'SPECIAL_OVERWORLD_SEMANTIC_{k}':v for k,v in
                 dict(ENABLED=1,REVISION=5,CODE_BASE=0x518000,CODE_END=0x519000,ROWS=0x519000,COUNT=4).items()}
        defines.update(SPECIAL_OVERWORLD_SOURCE_ATTRIBUTES_ENABLED=1,
                       SPECIAL_OVERWORLD_SOURCE_ATTRIBUTES_TABLE_BASE=0x518300)
        def text(count=513):
            return '; preceding managed payload\npushpc\norg $518300\n  db '+','.join(['$A5']*count)+'\nassert pc() == $518501\nassert pc() == Lyra_SourceTileTypes90_End\npullpc\n'
        good=text();path.write_text(good)
        _validate_expanded_hooks_disjoint_from_editor_regions([hook],regions,root,semantic_defines=defines)
        bad=[text(512),text(514),good.replace('$518501','$518502'),
             good.replace('db $A5,','db $A5+0,'),good.replace('db $A5,','skip 1\ndb '),
             good.replace('db $A5,','incbin "data.bin"\ndb '),
             good.replace('db $A5,','org $518300\ndb '),
             good.replace('db $A5,','if 1\nendif\ndb '),good+'org $519000\n',
             good.replace('assert pc() == $518501','; assert pc() == $518501')]
        for content in bad:
            path.write_text(content)
            with self.subTest(content=content[:90]),self.assertRaises(ManifestGenerationError):
                _validate_expanded_hooks_disjoint_from_editor_regions([hook],regions,root,semantic_defines=defines)
        path.write_text(good)
        for key,value in [('SPECIAL_OVERWORLD_SOURCE_ATTRIBUTES_ENABLED',0),
                          ('SPECIAL_OVERWORLD_SOURCE_ATTRIBUTES_TABLE_BASE',0x518301),
                          ('SPECIAL_OVERWORLD_SEMANTIC_CODE_END',0x518500)]:
            wrong=dict(defines);wrong[key]=value
            with self.subTest(key=key),self.assertRaises(ManifestGenerationError):
                _validate_expanded_hooks_disjoint_from_editor_regions([hook],regions,root,semantic_defines=wrong)
        for address,src in [(0x518301,source+':3'),(0x518300,'other.asm:3'),(0x518300,source+':2')]:
            wrong=HookEntry(address,'wrong','patch',None,src)
            with self.subTest(src=src,address=address),self.assertRaises(ManifestGenerationError):
                _validate_expanded_hooks_disjoint_from_editor_regions([wrong],regions,root,semantic_defines=defines)

    def test_semantic_source_bound_is_narrow_and_active(self):
        root=self.fixture.root
        path=self.fixture.write_text('Overworld/special_overworld_semantic.asm',
            (REPO_ROOT/'Overworld/special_overworld_semantic.asm').read_text())
        regions=[{'start':'0x519000','end':'0x519030'}]
        hook=HookEntry(0x518000,'semantic','patch',None,'Overworld/special_overworld_semantic.asm:1')
        defines={f'SPECIAL_OVERWORLD_SEMANTIC_{k}':v for k,v in
                 dict(ENABLED=1,REVISION=5,CODE_BASE=0x518000,CODE_END=0x519000,ROWS=0x519000,COUNT=4).items()}
        _validate_expanded_hooks_disjoint_from_editor_regions([hook],regions,root,semantic_defines=defines)
        # FastROM rows alias the same PC289000 boundary: numerical SNES
        # ordering must not authorize code crossing that physical boundary.
        alias=dict(defines, SPECIAL_OVERWORLD_SEMANTIC_ROWS=0xD19000)
        _validate_expanded_hooks_disjoint_from_editor_regions([hook],regions,root,semantic_defines=alias)
        crossing=dict(alias, SPECIAL_OVERWORLD_SEMANTIC_CODE_END=0x519100)
        with self.assertRaises(ManifestGenerationError):
            _validate_expanded_hooks_disjoint_from_editor_regions([hook],regions,root,semantic_defines=crossing)
        # The active ASM pc<=end assertion uses one SNES bank, not aliases.
        alias_end=dict(defines, SPECIAL_OVERWORLD_SEMANTIC_CODE_END=0xD19000)
        with self.assertRaises(ManifestGenerationError):
            _validate_expanded_hooks_disjoint_from_editor_regions([hook],regions,root,semantic_defines=alias_end)
        for key,value in [('ENABLED',0),('REVISION',4),('CODE_BASE',0x518001),('CODE_END',0x519001),('ROWS',0x519001),('COUNT',5)]:
            changed=dict(defines);changed['SPECIAL_OVERWORLD_SEMANTIC_'+key]=value
            with self.subTest(key=key),self.assertRaises(ManifestGenerationError):
                _validate_expanded_hooks_disjoint_from_editor_regions([hook],regions,root,semantic_defines=changed)
        other=HookEntry(0x518000,'other','patch',None,'Overworld/other.asm:1')
        with self.assertRaises(ManifestGenerationError):
            _validate_expanded_hooks_disjoint_from_editor_regions([other],regions,root,semantic_defines=defines)
        for text in ('; assert pc() <= !SPECIAL_OVERWORLD_SEMANTIC_CODE_END\n',
                     'if 0\nassert pc() <= !SPECIAL_OVERWORLD_SEMANTIC_CODE_END\nendif\n'):
            path.write_text(text)
            with self.assertRaisesRegex(ManifestGenerationError,'active bounding assert'):
                _validate_expanded_hooks_disjoint_from_editor_regions([hook],regions,root,semantic_defines=defines)


class ZeroByteOrgHooksTest(unittest.TestCase):
    """Regression coverage for QUEUE236: scan_hooks skips zero-byte label orgs."""

    def setUp(self) -> None:
        self.fixture = ManifestFixture()
        self.addCleanup(self.fixture.close)

    def test_scan_hooks_skips_zero_byte_label_and_disabled_pool_orgs(self) -> None:
        self.fixture.write_text(
            "Oracle_main.asm", 'incsrc "Overworld/sample.asm"\n'
        )
        self.fixture.write_text(
            "Overworld/sample.asm",
            "!UseVanillaPool = 0\n"
            "org $02A63C\n"
            "OverworldMixedCoordsChange:\n"
            "{\n"
            "  dw $FFF0, $0010, $FFFE, $0002\n"
            "}\n"
            "assert pc() <= $02A644\n"
            "org $02A644\n"
            "Overworld_HandleOverlaysAndBombDoors_bombable_door_location_New:\n"
            "org $02A784\n"
            "OverworldData_HiddenItems_New:\n"
            "org $02C098\n"
            "  ADC.w OverworldMixedCoordsChange, Y\n"
            "org $02F88D\n"
            "Pool_BufferAndBuildMap16Stripes_overworldScreenSize:\n"
            "{\n"
            "  if !UseVanillaPool > 0\n"
            "    db $01, $01\n"
            "  endif\n"
            "}\n"
            "assert pc() <= $02F94D\n"
            "org $02AC40\n"
            "  db $D0\n"
            "org $0ED652\n"
            "InitColorLoad2_Return:\n"
            "pullpc\n"
            "org $1AF981 : Lanmola_SpawnShrapnel:\n",
        )
        hooks = scan_hooks(
            self.fixture.root,
            collect_reachable_asm_sources(self.fixture.root),
        )
        self.assertEqual(
            [hook.address for hook in hooks],
            [0x02A63C, 0x02AC40, 0x02C098],
        )

    def test_scan_hooks_preserves_org_saved_with_pushpc_before_incsrc_or_pullpc(
        self,
    ) -> None:
        self.fixture.write_text(
            "Oracle_main.asm", 'incsrc "Masks/sample.asm"\n'
        )
        self.fixture.write_text("Masks/child.asm", "pullpc\n  RTL\n")
        self.fixture.write_text(
            "Masks/sample.asm",
            "org $07F89D : pushpc\n"
            "org $378000\n"
            '  incsrc "Masks/child.asm"\n',
        )
        hooks = scan_hooks(
            self.fixture.root,
            collect_reachable_asm_sources(self.fixture.root),
        )
        self.assertEqual([hook.address for hook in hooks], [0x07F89D, 0x378000])

    def test_real_zscustomoverworld_excludes_zero_byte_mirror_and_size_orgs(
        self,
    ) -> None:
        defines = generate_hooks_json._load_global_defines(REPO_ROOT)
        hooks = scan_hooks(
            REPO_ROOT,
            [REPO_ROOT / "Overworld/ZSCustomOverworld.asm"],
            defines=defines,
        )
        addrs = {hook.address for hook in hooks}
        self.assertNotIn(0x02A644, addrs)
        self.assertNotIn(0x02A784, addrs)
        self.assertNotIn(0x02F88D, addrs)
        self.assertIn(0x02A63C, addrs)
        self.assertIn(0x02C098, addrs)
        self.assertIn(0x02AC40, addrs)


if __name__ == "__main__":
    unittest.main()

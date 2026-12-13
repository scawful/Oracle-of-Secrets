"""Synthetic (no-ROM) unit tests for Lane L324 Tile16 validity & OOSG v2 fixes.

Covers:
  - Scripts/Build/check_overworld_tile_integrity.py:
      * --region all-maps (192 maps 0x00..0xBF)
      * T16_ID_OUT_OF_RANGE on high/negative placed Tile16s without bogus secondary snags
      * Record 413 page_tile16 overrides not falsely flagged as out of range
      * OOSG v2 header parsing (+0x1C world-select) and world 4 (Minish) routing on $BE/$BF
      * decode_sheet bounds guards (UNCLAIMED_OOSG on $00/$FFFFFF, OOSG_WORLD_OOB, GLOBAL_SHEET_OOB)
      * load_source_sheet_world_rules world 4 ("minish"/"w4") support
      * apply_baseline_ratchet fail-closed missing/corrupt baseline, resolved_keys, CLI exit codes
  - Scripts/Build/check_sheet_reveal_safety.py:
      * Pass 1 placed_tile16_bounds (T16_ID_OUT_OF_RANGE) & Record 413 sem_covered bypass
      * Pass 2 reveal_tile16_bounds (T16_ID_OUT_OF_RANGE)
      * --strict exit code 1 when only out_of_range_findings are present
  - Scripts/Tools/scene_intent_preflight.py:
      * analyze_overworld_area out_of_range_tile16s reporting (line 538 skip)
      * detect_exterior_building_footprint out_of_range_tile16s reporting (line 700 skip)
      * render_markdown_packet surfacing T16_ID_OUT_OF_RANGE warnings
"""
from __future__ import annotations

import contextlib
import io
import json
import struct
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image


def _find_repo_root() -> Path:
    here = Path(__file__).resolve()
    for cand in (*here.parents, Path.cwd(), *Path.cwd().parents):
        if (cand / "Scripts" / "Build" / "check_overworld_tile_integrity.py").is_file():
            return cand
    raise RuntimeError("Could not locate oracle-of-secrets repository root")


REPO = _find_repo_root()
for _rel in ("Scripts/Build", "Scripts/Tools"):
    _p = str(REPO / _rel)
    if _p not in sys.path:
        sys.path.insert(0, _p)

import check_overworld_tile_integrity as coti  # noqa: E402
import check_sheet_reveal_safety as csrs  # noqa: E402
import scene_intent_preflight as sip  # noqa: E402


def _make_stub_auditor(
    grid: list[list[int]],
    *,
    table_len: int = 16,
    world_tables: dict[int, list[tuple[int, int, int, int]]] | None = None,
    page_tile16: dict[tuple[int, int], tuple[int, int, int, int]] | None = None,
    tile_types: dict[int, int] | None = None,
    oosg: coti.OosgHeader | None = None,
    parent: int = 0x00,
) -> coti.OverworldTileIntegrityAuditor:
    """Build a synthetic in-memory auditor with zero ROM I/O."""
    aud = object.__new__(coti.OverworldTileIntegrityAuditor)
    base_tbl = [(0x0800, 0x0800, 0x0800, 0x0800)] * table_len
    fake_ctx = mock.MagicMock()
    fake_ctx.screen_grid.return_value = grid
    fake_ctx.page_tile16 = dict(page_tile16 or {})
    fake_ctx.tile16_table = base_tbl
    fake_ctx.world_tile16_tables = dict(world_tables) if world_tables is not None else {0: base_tbl}
    fake_ctx.parent_and_size.return_value = (parent, 0)

    def _tile16_words(map_id: int, tid: int) -> tuple[int, int, int, int]:
        if (map_id, tid) in fake_ctx.page_tile16:
            return fake_ctx.page_tile16[(map_id, tid)]
        tbl = fake_ctx.world_tile16_tables.get(map_id // 0x40, fake_ctx.tile16_table)
        if 0 <= tid < len(tbl):
            return tbl[tid]
        return (0, 0, 0, 0)

    fake_ctx.tile16_words.side_effect = _tile16_words
    aud.ctx = fake_ctx
    aud.rom = b"\x00" * 0x10000
    aud.tables = {}
    aud.catalog = {}
    aud.sheet_world_rules = {}
    aud.entrances_by_map = {}
    aud.oosg = oosg if oosg is not None else coti.OosgHeader(present=False)
    aud.tile_type_source = "synthetic"
    aud.resolve_map_gfx = mock.MagicMock(return_value=([0x3A, 0x3B, 0x3C, 0x3D, 0x53, 0x4D, 0x3E, 0x5B], 0))
    aud.decode_sheet = mock.MagicMock(return_value=([(1,) * 64] * 64, "ok"))
    tt_map = dict(tile_types or {})
    aud.map_tile_type = mock.MagicMock(side_effect=lambda _m, w: tt_map.get(w & 0x1FF, 0x00))
    cgram = {(row, half): [0x7FFF] * 7 for row in range(2, 8) for half in ("LOW", "HIGH")}
    pmeta = {"main": 0, "pset": 0, "aux1": 0, "aux2": 0, "anim": 0}
    aud.build_cgram = mock.MagicMock(return_value=(cgram, pmeta, []))
    return aud


def _build_synthetic_oosg_v2_rom(
    *,
    map_world_overrides: dict[int, int] | None = None,
    window_entries: dict[tuple[int, int], int] | None = None,
) -> bytes:
    """Construct a minimal 3 MB ROM buffer carrying a valid OOSG v2 header and world-select block."""
    rom = bytearray(0x300000)
    win_bank_snes = 0x5DFC00
    g_bank_snes = 0x23FD00
    g_hi_snes = 0x23FE00
    g_lo_snes = 0x23FF00
    select_snes = 0x5DFDE0
    stride = 0xA0

    rom[coti.PC_OOSG_HEADER:coti.PC_OOSG_HEADER + 4] = b"OOSG"
    struct.pack_into("<HBBBBH", rom, coti.PC_OOSG_HEADER + 4, 2, 0xDF, 0x20, 5, 0, stride)
    struct.pack_into("<I", rom, coti.PC_OOSG_HEADER + 12, win_bank_snes)
    struct.pack_into("<I", rom, coti.PC_OOSG_HEADER + 16, g_bank_snes)
    struct.pack_into("<I", rom, coti.PC_OOSG_HEADER + 20, g_hi_snes)
    struct.pack_into("<I", rom, coti.PC_OOSG_HEADER + 24, g_lo_snes)
    struct.pack_into("<I", rom, coti.PC_OOSG_HEADER + 28, select_snes)

    sel_pc = coti.snes_to_pc(select_snes)
    rom[sel_pc] = 0xC0
    rom[sel_pc + 1] = 0x00
    for m in range(0xC0):
        rom[sel_pc + 2 + m] = m >> 6
    for m, w in (map_world_overrides or {}).items():
        rom[sel_pc + 2 + m] = w

    win_pc = coti.snes_to_pc(win_bank_snes)
    for (world, sid), snes_ptr in (window_entries or {}).items():
        idx = world * 0x20 + (sid - 0xDF)
        rom[win_pc + idx] = (snes_ptr >> 16) & 0xFF
        rom[win_pc + stride + idx] = (snes_ptr >> 8) & 0xFF
        rom[win_pc + 2 * stride + idx] = snes_ptr & 0xFF
    return bytes(rom)


class TestOverworldTileIntegrityL324(unittest.TestCase):
    def test_all_maps_region_covers_all_192_maps(self) -> None:
        maps = coti.parse_map_list("all-maps", None)
        self.assertEqual(len(maps), 192)
        self.assertEqual(maps, list(range(0x00, 0xC0)))

    def test_out_of_range_tile16_high_and_negative_without_secondary_snags(self) -> None:
        # Place valid tile 0 everywhere, plus OOR tiles 0x0FFF and -2 adjacent to a walk+solid tile 1.
        # Because OOR tiles leave sub_tt=-1 (non-walkable), tile 1 must NOT trigger a false
        # COL_INTERIOR_WALK_SOLID_SNAG, and OOR tiles themselves must only emit T16_ID_OUT_OF_RANGE.
        grid = [[0 for _ in range(32)] for _ in range(32)]
        grid[5][5] = 0x0FFF
        grid[5][6] = 1
        grid[10][10] = -2

        tbl = [(0x0800, 0x0800, 0x0800, 0x0800)] * 16
        tbl[1] = (0x0800, 0x0801, 0x0800, 0x0800)  # mixed walk ($00) + solid ($01)
        aud = _make_stub_auditor(
            grid,
            table_len=16,
            world_tables={0: tbl},
            tile_types={0x000: 0x00, 0x001: 0x01},
        )
        _summary, findings = aud.audit_map(0x00)
        oor = [f for f in findings if f.code == "T16_ID_OUT_OF_RANGE"]
        self.assertEqual(len(oor), 2)
        self.assertEqual({f.details["tile16"] for f in oor}, {"0xFFF", "-2"})
        self.assertTrue(all(f.severity == "ERROR" for f in oor))
        snag_codes = {f.code for f in findings if f.code.startswith("COL_")}
        self.assertEqual(snag_codes, set())

    def test_record413_page_tile16_override_not_flagged_out_of_range(self) -> None:
        grid = [[0 for _ in range(32)] for _ in range(32)]
        grid[2][3] = 0x0F50  # exceeds table_len=16, but present in page_tile16 for map 0x00
        aud = _make_stub_auditor(
            grid,
            table_len=16,
            page_tile16={(0x00, 0x0F50): (0x0800, 0x0800, 0x0800, 0x0800)},
        )
        _summary, findings = aud.audit_map(0x00)
        self.assertFalse(any(f.code == "T16_ID_OUT_OF_RANGE" for f in findings))

    def test_oosg_v2_parses_world_select_and_routes_world4_separately_from_default_gfx(self) -> None:
        # Map $BE/$BF assigned to world 4 (Minish) in OOSG v2 world-select block.
        # Put a valid LZ2 stream pointer at (world=4, sheet=$FC), leave (world=2, sheet=$FC) unclaimed.
        stream_snes = 0x248000
        rom = bytearray(
            _build_synthetic_oosg_v2_rom(
                map_world_overrides={0xBE: 4, 0xBF: 4},
                window_entries={(4, 0xFC): stream_snes},
            )
        )
        # Write a valid 0x600-byte (64 3bpp chars) LC-LZ2 stream (two 0x300-byte $55 fills + $FF)
        stream_pc = coti.snes_to_pc(stream_snes)
        lz2_stream = b"\xE6\xFF\x55\xE6\xFF\x55\xFF"
        rom[stream_pc:stream_pc + len(lz2_stream)] = lz2_stream
        hdr = coti.parse_oosg_header(bytes(rom))
        self.assertTrue(hdr.present)
        self.assertEqual(hdr.version, 2)
        self.assertEqual(hdr.world_count, 5)
        self.assertEqual(hdr.stride, 0xA0)
        self.assertEqual(len(hdr.world_select_maps), 0xC0)
        self.assertEqual(hdr.world_select_maps[0xBE], 4)
        self.assertEqual(hdr.world_select_maps[0xBF], 4)

        grid = [[0 for _ in range(32)] for _ in range(32)]
        aud = _make_stub_auditor(grid, oosg=hdr, parent=0xBE)
        aud.rom = bytes(rom)
        aud._sheet_cache = {}
        # Geographic world stays 2 (for 3-world Pool_DefaultGFXGroups); OOSG world is 4.
        self.assertEqual(aud.map_world(0xBE), 2)
        self.assertEqual(aud.oosg_world(0xBE), 4)
        self.assertEqual(aud.oosg_world(0xBF), 4)

        # World 2 sheet $FC is unclaimed; World 4 sheet $FC resolves cleanly via stride 0xA0.
        chars_w2, info_w2 = coti.OverworldTileIntegrityAuditor.decode_sheet(aud, 2, 0xFC)
        self.assertIsNone(chars_w2)
        self.assertEqual(info_w2, "UNCLAIMED_OOSG")

        chars_w4, info_w4 = coti.OverworldTileIntegrityAuditor.decode_sheet(aud, 4, 0xFC)
        self.assertIsNotNone(chars_w4)
        self.assertIn("$248000", info_w4)

        # Out-of-bounds world index fails closed instead of raising IndexError.
        chars_oob, info_oob = coti.OverworldTileIntegrityAuditor.decode_sheet(aud, 9, 0xFC)
        self.assertIsNone(chars_oob)
        self.assertEqual(info_oob, "OOSG_WORLD_OOB:w9")

    def test_load_source_sheet_world_rules_supports_minish_world_4(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            manifest = Path(td) / "sheets.json"
            manifest.write_text(
                json.dumps({
                    "sheets": [
                        {"global_sheet_id": "0xFC", "worlds": ["minish"]},
                        {"global_sheet_id": "0xFD", "worlds": ["w4"]},
                        {"global_sheet_id": "0xFE"},
                    ]
                }),
                encoding="utf-8",
            )
            rules = coti.load_source_sheet_world_rules(manifest)
            self.assertEqual(rules[0xFC], {4})
            self.assertEqual(rules[0xFD], {4})
            self.assertEqual(rules[0xFE], {0, 1, 2, 3, 4})

    def test_baseline_ratchet_fail_closed_and_resolved_keys(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            missing = Path(td) / "does_not_exist.json"
            with self.assertRaises(FileNotFoundError):
                coti.apply_baseline_ratchet({"findings": []}, missing, write_baseline=False)

            bad = Path(td) / "bad.json"
            bad.write_text('{"keys": "not-a-list"}\n', encoding="utf-8")
            with self.assertRaises(ValueError):
                coti.apply_baseline_ratchet({"findings": []}, bad, write_baseline=False)

            bp = Path(td) / "baseline.json"
            rep1 = {
                "findings": [
                    {"map": "0x01", "severity": "ERROR", "code": "GFX_BLANK_NONVOID_QUAD"},
                    {"map": "0x02", "severity": "WARN", "code": "GFX_VANILLA_BGCOLOR_QUAD"},
                ]
            }
            coti.apply_baseline_ratchet(rep1, bp, write_baseline=True)
            self.assertEqual(rep1["ratchet"]["new_count"], 0)
            self.assertEqual(rep1["ratchet"]["resolved_keys"], [])

            rep2 = {
                "findings": [
                    {"map": "0x01", "severity": "ERROR", "code": "GFX_BLANK_NONVOID_QUAD"},
                    {"map": "0x03", "severity": "ERROR", "code": "T16_ID_OUT_OF_RANGE"},
                ]
            }
            coti.apply_baseline_ratchet(rep2, bp, write_baseline=False)
            self.assertEqual(rep2["ratchet"]["baselined_count"], 1)
            self.assertEqual(rep2["ratchet"]["new_count"], 1)
            self.assertEqual(rep2["ratchet"]["new_error_count"], 1)
            self.assertEqual(rep2["ratchet"]["resolved_count"], 1)
            self.assertEqual(rep2["ratchet"]["resolved_keys"], ["0x02|WARN|GFX_VANILLA_BGCOLOR_QUAD"])

    def test_cli_write_baseline_requires_baseline_and_ratchet_exit_codes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            fake_rom = Path(td) / "dummy.sfc"
            fake_rom.write_bytes(b"\x00" * 64)
            bp = Path(td) / "base.json"

            # --write-baseline without --baseline must exit 2 via argparse
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr):
                with self.assertRaises(SystemExit) as cm:
                    coti.main(["--rom", str(fake_rom), "--write-baseline"])
            self.assertEqual(cm.exception.code, 2)

            fake_report = {
                "oosg_v1_present": True,
                "oosg_version": 2,
                "tile_type_source": "synthetic",
                "maps_checked": 192,
                "elapsed_sec": 0.123,
                "error_count": 1,
                "warning_count": 0,
                "maps": [],
                "findings": [
                    {"map": "0x10", "severity": "ERROR", "code": "GFX_BLANK_NONVOID_QUAD", "message": "L324_BASELINED_FINDING_TEXT"},
                ],
            }
            with mock.patch.object(coti.sic, "load_rom_bytes", return_value=b"\x00" * 64), \
                 mock.patch.object(coti, "OverworldTileIntegrityAuditor") as aud_cls:
                aud_cls.return_value.audit_maps.return_value = dict(fake_report)

                # Missing baseline without --write-baseline fails closed with exit 2
                err_buf = io.StringIO()
                with contextlib.redirect_stderr(err_buf):
                    rc_missing = coti.main(["--rom", str(fake_rom), "--baseline", str(bp)])
                self.assertEqual(rc_missing, 2)

                # Write baseline -> exit 0 and compact ratchet output
                out_buf = io.StringIO()
                with contextlib.redirect_stdout(out_buf):
                    rc_write = coti.main(["--rom", str(fake_rom), "--baseline", str(bp), "--write-baseline"])
                self.assertEqual(rc_write, 0)
                self.assertIn("OOSG=v2", out_buf.getvalue())
                self.assertIn("Ratchet", out_buf.getvalue())
                self.assertNotIn("L324_BASELINED_FINDING_TEXT", out_buf.getvalue())

                # New T16_ID_OUT_OF_RANGE finding -> exit 1 and prints [NEW ERROR]
                rep_new = dict(fake_report)
                rep_new["error_count"] = 2
                rep_new["findings"] = list(fake_report["findings"]) + [
                    {"map": "0x55", "severity": "ERROR", "code": "T16_ID_OUT_OF_RANGE", "message": "boom"},
                ]
                aud_cls.return_value.audit_maps.return_value = rep_new
                out_buf2 = io.StringIO()
                with contextlib.redirect_stdout(out_buf2):
                    rc_new = coti.main(["--rom", str(fake_rom), "--baseline", str(bp)])
                self.assertEqual(rc_new, 1)
                self.assertIn("[NEW ERROR] 0x55 T16_ID_OUT_OF_RANGE", out_buf2.getvalue())


class TestSheetRevealSafetyOutOfRange(unittest.TestCase):
    def _run_synthetic_scan(
        self,
        grid: list[list[int]],
        *,
        sem_covered: dict[int, set[int]] | None = None,
        reveal_overrides: dict[tuple[int, int], tuple[int, ...]] | None = None,
    ) -> dict:
        rom = bytes(0x72000)
        tile16s = [(0, 0, 0, 0)] * 0x100
        sheets = [0x3A, 0x3B, 0x3C, 0x3D, 0x53, 0x4D, 0xDF, 0x5B]
        sheet_chars = {s: [(1,) * 64] * 64 for s in (0xDF, 0x3E, 0x45)}
        saved_overrides = dict(csrs.ASM_REVEAL_OVERRIDES)
        try:
            if reveal_overrides is not None:
                csrs.ASM_REVEAL_OVERRIDES.clear()
                csrs.ASM_REVEAL_OVERRIDES.update(reveal_overrides)
            with mock.patch.object(csrs.ctp, "_native_table_addresses", return_value=(1, {})), \
                 mock.patch.object(csrs.ctp, "decode_map32_table", return_value=[]), \
                 mock.patch.object(csrs.sic, "decode_tile16_table", return_value=tile16s), \
                 mock.patch.object(csrs.sic, "decode_oost_world_tile16_tables", return_value={}), \
                 mock.patch.object(csrs, "_read_record413_semantic_tiles", return_value=sem_covered or {}), \
                 mock.patch.object(csrs, "_read_area_parent_and_sheets", return_value=(0, sheets)), \
                 mock.patch.object(csrs.sic, "decode_sheet_chars", return_value=sheet_chars), \
                 mock.patch.object(csrs.ctp, "extract_overlay_stream_refs", return_value={}), \
                 mock.patch.object(csrs.ctp, "decode_map16_grid", return_value=grid):
                return csrs.scan_sheet_reveal_safety(rom)
        finally:
            csrs.ASM_REVEAL_OVERRIDES.clear()
            csrs.ASM_REVEAL_OVERRIDES.update(saved_overrides)

    def test_placed_and_reveal_out_of_range_reported_and_sem_covered_exempt(self) -> None:
        grid = [[0 for _ in range(32)] for _ in range(32)]
        grid[1][2] = 0x0FFF  # placed OOR -> must report placed_tile16_bounds
        grid[1][3] = 0x0FFE  # covered by Record 413 -> exempt
        grid[2][2] = 0x0036  # interactive bush -> override reveal to OOR 0x1555

        report = self._run_synthetic_scan(
            grid,
            sem_covered={0: {0x0FFE}},
            reveal_overrides={(0, 0x0036): (0x1555,)},
        )
        self.assertEqual(report["out_of_range_count"], 2)
        by_check = {f["check"]: f for f in report["out_of_range_findings"]}
        self.assertEqual(set(by_check.keys()), {"placed_tile16_bounds", "reveal_tile16_bounds"})
        self.assertEqual(by_check["placed_tile16_bounds"]["code"], "T16_ID_OUT_OF_RANGE")
        self.assertEqual(by_check["placed_tile16_bounds"]["tile16"], "0xFFF")
        self.assertEqual(by_check["reveal_tile16_bounds"]["code"], "T16_ID_OUT_OF_RANGE")
        self.assertEqual(by_check["reveal_tile16_bounds"]["tile16"], "0x1555")

    def test_strict_cli_fails_on_out_of_range_only(self) -> None:
        fake_report = {
            "maps_scanned": 1,
            "custom_sheets_found": ["0xDF"],
            "asm_reveal_overrides_applied": [],
            "check_a_reveal_corruption_count": 0,
            "check_b_slot6_bleed_count": 0,
            "out_of_range_count": 1,
            "check_a_findings": [],
            "check_b_findings": [],
            "out_of_range_findings": [
                {
                    "code": "T16_ID_OUT_OF_RANGE",
                    "check": "placed_tile16_bounds",
                    "map_id": "0x00",
                    "parent_id": "0x00",
                    "tile16": "0xFFF",
                    "placements": 1,
                    "table_len": 256,
                    "severity": "error",
                }
            ],
        }
        with tempfile.TemporaryDirectory() as td:
            fake_rom = Path(td) / "dummy.sfc"
            fake_rom.write_bytes(b"\x00" * 16)
            out_buf = io.StringIO()
            with mock.patch.object(csrs, "scan_sheet_reveal_safety", return_value=fake_report), \
                 contextlib.redirect_stdout(out_buf):
                rc = csrs.main(["--rom", str(fake_rom), "--strict"])
            self.assertEqual(rc, 1)
            self.assertIn("T16_ID_OUT_OF_RANGE", out_buf.getvalue())


class TestSceneIntentPreflightOutOfRange(unittest.TestCase):
    def test_exterior_building_footprint_reports_oor_at_seed_and_neighbor(self) -> None:
        tile16s = [(0, 0, 0, 0), (1, 1, 1, 1)]
        tile_types = bytearray(512)
        tile_types[1] = 0x01  # solid wall (in EXTERIOR_BUILDING_TILETYPES)

        # Case 1: OOR Tile16 at seed cell -> building_found=False + out_of_range_tile16s reported
        grid_seed = [[0 for _ in range(32)] for _ in range(32)]
        grid_seed[8][11] = 0x1FFF
        area_rep = {
            "area_id": "0x00",
            "grid_tile16": grid_seed,
            "tile16_table": tile16s,
            "tile_types": bytes(tile_types),
        }
        fp_seed = sip.detect_exterior_building_footprint(area_rep, 11 * 16, 8 * 16)
        self.assertFalse(fp_seed["building_found"])
        self.assertIn("out_of_range_tile16s", fp_seed)
        self.assertEqual(fp_seed["out_of_range_tile16s"][0]["code"], "T16_ID_OUT_OF_RANGE")
        self.assertEqual(fp_seed["out_of_range_tile16s"][0]["tile16"], "0x1FFF")
        self.assertEqual(fp_seed["out_of_range_tile16s"][0]["coord"], [11, 8])

        # Case 2: Valid building with adjacent OOR neighbor -> building_found=True + out_of_range_tile16s
        grid_nb = [[0 for _ in range(32)] for _ in range(32)]
        grid_nb[8][11] = 1
        grid_nb[8][12] = 0x1FFE
        area_rep["grid_tile16"] = grid_nb
        fp_nb = sip.detect_exterior_building_footprint(area_rep, 11 * 16, 8 * 16)
        self.assertTrue(fp_nb["building_found"])
        self.assertIn("out_of_range_tile16s", fp_nb)
        self.assertEqual(fp_nb["out_of_range_tile16s"][0]["tile16"], "0x1FFE")

        # Case 3: Clean grid omits out_of_range_tile16s key
        grid_clean = [[0 for _ in range(32)] for _ in range(32)]
        grid_clean[8][11] = 1
        area_rep["grid_tile16"] = grid_clean
        fp_clean = sip.detect_exterior_building_footprint(area_rep, 11 * 16, 8 * 16)
        self.assertTrue(fp_clean["building_found"])
        self.assertNotIn("out_of_range_tile16s", fp_clean)

    def test_analyze_overworld_area_and_markdown_surface_out_of_range(self) -> None:
        grid = [[0 for _ in range(32)] for _ in range(32)]
        grid[4][3] = 0x1234
        grid[6][5] = 0x1234
        tile16s = [(0, 0, 0, 0)] * 4
        blank_img = Image.new("RGBA", (16, 16), (0, 0, 0, 255))

        with mock.patch.object(sip.C, "load_area_static_graphics", return_value=[0x3A] * 8), \
             mock.patch.object(sip.C, "load_area_animated_sheet", return_value=0x5B), \
             mock.patch.object(sip.C, "decode_large_overworld_grid", return_value=(grid, "small")), \
             mock.patch.object(sip.C, "decode_tile16_table", return_value=tile16s), \
             mock.patch.object(sip.C, "decode_overworld_palette_128", return_value=[(0, 0, 0)] * 128), \
             mock.patch.object(sip.C, "load_overworld_slot_chars", return_value={}), \
             mock.patch.object(sip.C, "area_parent_id", return_value=0x00), \
             mock.patch.object(sip.C, "render_tile16_rgba", return_value=blank_img), \
             mock.patch.object(sip, "_scan_asm_protected_tile16s", return_value=set()):
            ow = sip.analyze_overworld_area(
                b"\x00" * 64,
                0x00,
                repo_root=REPO,
                staged_rom=None,
                z3ed_bin=None,
                z3ed_cmds=set(),
                ledger_map={},
                out_dir=None,
            )

        self.assertEqual(len(ow["out_of_range_tile16s"]), 1)
        entry = ow["out_of_range_tile16s"][0]
        self.assertEqual(entry["code"], "T16_ID_OUT_OF_RANGE")
        self.assertEqual(entry["tile16"], "0x1234")
        self.assertEqual(entry["count"], 2)
        self.assertEqual(entry["sample"], [[3, 4], [5, 6]])
        self.assertEqual(entry["table_len"], 4)

        pkt = {
            "rom": {"path": "synthetic.sfc", "sha256": "0" * 64},
            "targets": {"overworld_areas": ["0x00"], "rooms": ["0x0001"]},
            "z3ed": {"bin": None, "wave1b_catalog": False},
            "intent": {
                "decisions": [],
                "design_proposals": [],
                "asm_overlays_and_hooks": {"sram_overlay_flags": [], "sram_flag_refs": [], "asm_hooks": []},
                "dialogue": [],
            },
            "overworld": [ow],
            "rooms": [
                {
                    "room_id": "0x0001",
                    "name": "Synthetic",
                    "blast_radius": {"error": "synthetic"},
                    "partition_png": None,
                    "partition_flags": [],
                    "subroom_components": [],
                    "entrances_mapped": [
                        {
                            "entrance_id": "0x00",
                            "room_local_px": [128, 128],
                            "component_id": 0,
                            "ow_exterior_footprint": {
                                "ow_area": "0x00",
                                "building_found": False,
                                "out_of_range_tile16s": [
                                    {"code": "T16_ID_OUT_OF_RANGE", "tile16": "0x1FFF", "coord": [11, 8]}
                                ],
                            },
                        }
                    ],
                }
            ],
        }
        md = sip.render_markdown_packet(pkt)
        self.assertIn("T16_ID_OUT_OF_RANGE", md)
        self.assertIn("0x1234(x2)", md)
        self.assertIn("0x1FFF", md)


if __name__ == "__main__":
    unittest.main()

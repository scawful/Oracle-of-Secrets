"""Unit tests for Scripts/Validate/check_art_preview_gate.py and task contract schema."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[3]
SCRIPT = REPO_ROOT / "Scripts" / "Validate" / "check_art_preview_gate.py"
SCHEMA_PATH = REPO_ROOT / "Data" / "schemas" / "task_contract.schema.json"
EXAMPLE_CONTRACT = REPO_ROOT / ".oos-task-contract.example.json"

for _rel in ("Scripts/Generate",):
    _p = str(REPO_ROOT / _rel)
    if _p not in sys.path:
        sys.path.insert(0, _p)

import sheet_codec  # noqa: E402
import yaze_4bpp_kit as kit4  # noqa: E402

spec = importlib.util.spec_from_file_location("check_art_preview_gate", SCRIPT)
gate = importlib.util.module_from_spec(spec)
sys.modules["check_art_preview_gate"] = gate
spec.loader.exec_module(gate)


def _save_rgba_png(path: Path, width: int, height: int, fill=(10, 20, 30, 255), edits=None) -> None:
    im = Image.new("RGBA", (width, height), fill)
    px = im.load()
    if edits:
        for x, y, color in edits:
            px[x, y] = color
    im.save(path)


def _save_indexed_png(path: Path, grid: list[list[int]], *, palette_size: int = 16, add_strip: bool = False) -> None:
    h = len(grid)
    w = len(grid[0])
    total_h = h + 8 if add_strip else h
    im = Image.new("P", (w, total_h))
    pal = []
    for i in range(palette_size):
        pal.extend([(i * 15) % 256, (i * 37) % 256, (i * 73) % 256])
    pal.extend([0] * (768 - len(pal)))
    im.putpalette(pal)
    flat = [v for row in grid for v in row]
    if add_strip:
        for _y in range(8):
            for c in range(16):
                flat.extend([c] * 8)
    im.putdata(flat)
    im.info["transparency"] = 0
    im.save(path, transparency=0)


class ArtPreviewGateTests(unittest.TestCase):
    def test_masked_diff_rect_pass_and_fail(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            before = d / "before.png"
            after_ok = d / "after_ok.png"
            after_bad = d / "after_bad.png"
            _save_rgba_png(before, 32, 32)
            _save_rgba_png(after_ok, 32, 32, edits=[(10, 10, (255, 0, 0, 255)), (15, 15, (0, 255, 0, 255))])
            _save_rgba_png(after_bad, 32, 32, edits=[(10, 10, (255, 0, 0, 255)), (0, 0, (1, 1, 1, 255)), (31, 31, (2, 2, 2, 255))])

            ok_res = gate.check_masked_diff(before, after_ok, mask_rects=[gate.parse_mask_rect("8,8,8,8")])
            self.assertTrue(ok_res["ok"])
            self.assertEqual(ok_res["outside_mask_diff_pixels"], 0)
            self.assertEqual(ok_res["inside_mask_diff_pixels"], 2)

            bad_res = gate.check_masked_diff(before, after_bad, mask_rects=[gate.parse_mask_rect("8,8,8,8")])
            self.assertFalse(bad_res["ok"])
            self.assertEqual(bad_res["outside_mask_diff_pixels"], 2)
            self.assertEqual(bad_res["inside_mask_diff_pixels"], 1)

    def test_masked_diff_png_mask(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            before = d / "before.png"
            after = d / "after.png"
            mask = d / "mask.png"
            _save_rgba_png(before, 16, 16)
            _save_rgba_png(after, 16, 16, edits=[(4, 4, (200, 10, 10, 255)), (12, 12, (200, 10, 10, 255))])
            _save_rgba_png(mask, 16, 16, fill=(0, 0, 0, 0), edits=[(4, 4, (255, 255, 255, 255))])

            res = gate.check_masked_diff(before, after, mask_path=mask)
            self.assertFalse(res["ok"])
            self.assertEqual(res["outside_mask_diff_pixels"], 1)
            self.assertEqual(res["inside_mask_diff_pixels"], 1)

    def test_3bpp_literal_donor_with_bijection_and_flips(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            # Build 128x32 donor grid with a structured 8x8 tile at (0, 0).
            donor_grid = [[0] * 128 for _ in range(32)]
            base_tile = [
                [0, 1, 1, 2, 0, 0, 0, 0],
                [1, 2, 3, 2, 1, 0, 0, 0],
                [1, 3, 3, 3, 1, 0, 0, 0],
                [0, 1, 2, 1, 0, 0, 0, 0],
                [0, 0, 1, 0, 0, 0, 0, 0],
                [0, 0, 0, 0, 0, 0, 0, 0],
                [0, 0, 0, 0, 0, 0, 0, 0],
                [0, 0, 0, 0, 0, 0, 0, 0],
            ]
            for y in range(8):
                for x in range(8):
                    donor_grid[y][x] = base_tile[y][x]
            donor_png = d / "donor.png"
            _save_indexed_png(donor_png, donor_grid, palette_size=8)

            # Target 3bpp sheet uses H+V flip + bijective remap {0->0, 1->5, 2->6, 3->7} at tile 2.
            remap = {0: 0, 1: 5, 2: 6, 3: 7}
            target_grid = [[0] * 128 for _ in range(32)]
            for y in range(8):
                for x in range(8):
                    target_grid[y][16 + x] = remap[base_tile[7 - y][7 - x]]
            ok_bin = d / "ok.3bpp"
            ok_bin.write_bytes(sheet_codec.grid_to_sheet(target_grid))

            res_ok = gate.check_tiles_against_donors(ok_bin, 3, [donor_png], literal_only=True)
            self.assertTrue(res_ok["ok"])
            self.assertEqual(res_ok["matched_tiles"], 1)
            self.assertEqual(res_ok["unmatched_tile_indices"], [])

            # Add an unmatched tile at tile index 5.
            target_grid[0][40] = 4
            target_grid[0][41] = 2
            bad_bin = d / "bad.3bpp"
            bad_bin.write_bytes(sheet_codec.grid_to_sheet(target_grid))
            res_bad = gate.check_tiles_against_donors(bad_bin, 3, [donor_png], literal_only=True)
            self.assertFalse(res_bad["ok"])
            self.assertEqual(res_bad["unmatched_tile_indices"], [5])

    def test_4bpp_literal_donor_ignores_yaze_palette_strip(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            donor_grid = [[0] * 128 for _ in range(32)]
            for y in range(8):
                for x in range(8):
                    donor_grid[y][x] = ((x + y) % 4) + 1 if x <= y else 0
            donor_png = d / "donor_4bpp.png"
            _save_indexed_png(donor_png, donor_grid, palette_size=16, add_strip=True)

            # Encode tile 0 matching donor, plus tile 1 as solid index 9 (should NOT match Yaze palette strip!).
            t0_grid = [[donor_grid[y][7 - x] for x in range(8)] for y in range(8)]
            t1_solid = [[9] * 8 for _ in range(8)]
            raw_ok = kit4.encode_tile_4bpp(t0_grid, 0, 0)
            ok_bin = d / "ok.4bpp"
            ok_bin.write_bytes(raw_ok)
            self.assertTrue(gate.check_tiles_against_donors(ok_bin, 4, [donor_png], literal_only=True)["ok"])

            bad_bin = d / "bad_solid.4bpp"
            bad_bin.write_bytes(raw_ok + kit4.encode_tile_4bpp(t1_solid, 0, 0))
            res_bad = gate.check_tiles_against_donors(bad_bin, 4, [donor_png], literal_only=True)
            self.assertFalse(res_bad["ok"])
            self.assertEqual(res_bad["unmatched_tile_indices"], [1])

    def test_markdown_preview_rules(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            ok_md = d / "ok.md"
            ok_md.write_text("# Board\n![Before vs After](/tmp/board.png)\n[bundle](/tmp/bundle.zip)\n", encoding="utf-8")
            self.assertTrue(gate.check_markdown_preview(ok_md)["ok"])

            zip_only_md = d / "zip_only.md"
            zip_only_md.write_text("# Board\nDownload [renders](/tmp/renders.zip)\n", encoding="utf-8")
            res_zip = gate.check_markdown_preview(zip_only_md)
            self.assertFalse(res_zip["ok"])
            self.assertTrue(res_zip["zip_without_inline_preview"])

            ws_md = d / "ws.md"
            ws_md.write_text("![alt]( /tmp/board.png)\n", encoding="utf-8")
            res_ws = gate.check_markdown_preview(ws_md)
            self.assertFalse(res_ws["ok"])
            self.assertEqual(len(res_ws["whitespace_errors"]), 1)

    def test_rom_patch_spans_vs_sym(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            sym = d / "test.sym"
            # Bank $63 PC 0x318000..0x318400 owned by Dungeons/Data/kits/kits.asm
            sym.write_text(
                "[source files]\n"
                "0001 12345678 Dungeons/Data/kits/kits.asm\n\n"
                "[addr-to-line mapping]\n"
                "63:8000 0001:0001\n"
                "63:8400 0001:0002\n",
                encoding="utf-8",
            )
            ok_spans = d / "ok_spans.json"
            ok_spans.write_text(
                json.dumps([{"label": "safe_bank5d", "start_pc": "0x2E8000", "end_pc": "0x2E8600"}]),
                encoding="utf-8",
            )
            res_ok = gate.check_rom_patch_spans(ok_spans, sym, repo_root=REPO_ROOT)
            self.assertTrue(res_ok["ok"])
            self.assertEqual(res_ok["violation_count"], 0)

            bad_spans = d / "bad_spans.json"
            bad_spans.write_text(
                json.dumps([{"label": "graveyard_sheet_50", "start_pc": "0x318200", "end_pc": "0x318600"}]),
                encoding="utf-8",
            )
            res_bad = gate.check_rom_patch_spans(bad_spans, sym, repo_root=REPO_ROOT)
            self.assertFalse(res_bad["ok"])
            self.assertEqual(res_bad["violation_count"], 1)

    def test_cli_exit_codes_and_task_contract_schema(self) -> None:
        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        example = json.loads(EXAMPLE_CONTRACT.read_text(encoding="utf-8"))
        for req in ("scope", "bpp", "donor_policy", "target_mask", "inline_preview", "forbidden_paths"):
            self.assertIn(req, schema["required"])
            self.assertIn(req, example)
        self.assertIn(example["bpp"], (2, 3, 4))
        self.assertIsInstance(example["inline_preview"], bool)
        self.assertIsInstance(example["forbidden_paths"], list)

        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            before = d / "b.png"
            after = d / "a.png"
            _save_rgba_png(before, 16, 16)
            _save_rgba_png(after, 16, 16, edits=[(1, 1, (255, 0, 0, 255))])
            proc = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPT),
                    "--before",
                    str(before),
                    "--after",
                    str(after),
                    "--mask-rect",
                    "8,8,8,8",
                    "--json",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 1)
            payload = json.loads(proc.stdout)
            self.assertFalse(payload["ok"])
            self.assertEqual(payload["checks"]["masked_diff"]["outside_mask_diff_pixels"], 1)


if __name__ == "__main__":
    unittest.main()

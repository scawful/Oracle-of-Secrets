#!/usr/bin/env python3
"""Functional + compiled 65816 tests for OW-01 seam/alcove/P1-1 staging & Windmill gating."""
from __future__ import annotations

import ast
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
TESTS_DIR = Path(__file__).resolve().parent
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))

from _lakesnes_cache import Cpu, find_lakesnes as _cache_find_lakesnes, load_lakesnes_lib  # noqa: E402
from d4_compiled_fight_check import Fixture  # noqa: E402

ASAR_BIN = os.environ.get("ASAR_BIN") or shutil.which("asar") or shutil.which("z3asm")
LAKESNES_DIR = _cache_find_lakesnes(root=ROOT)


def _load_module(rel: str, name: str):
    path = ROOT / rel
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def find_base_rom_readonly() -> Path | None:
    env = os.environ.get("OOS_BASE_ROM")
    cands = [Path(env)] if env else []
    cands.extend([
        ROOT / "Roms" / "oos168.sfc",
        ROOT.parent / "oracle-of-secrets" / "Roms" / "oos168.sfc",
        Path("/Users/scawful/src/hobby/oracle-of-secrets/Roms/oos168.sfc"),
    ])
    for cand in cands:
        if cand.is_file():
            return cand
    return None


def _snes_to_pc(addr: int) -> int:
    return ((addr >> 16) & 0x7F) * 0x8000 + (addr & 0x7FFF)


def _assemble(tmp_dir: Path, name: str, rom_buf: bytearray, asm_src: str) -> tuple[bytes, dict[str, int]]:
    assert ASAR_BIN is not None
    rom_path = tmp_dir / f"{name}.sfc"
    asm_path = tmp_dir / f"{name}.asm"
    sym_path = tmp_dir / f"{name}.sym"
    rom_path.write_bytes(rom_buf)
    asm_path.write_text(asm_src, encoding="utf-8")
    args = [ASAR_BIN]
    if "z3asm" not in Path(ASAR_BIN).name:
        args += ["--no-title-check", "--fix-checksum=off"]
    args += ["--symbols=wla", f"--symbols-path={sym_path}", str(asm_path), str(rom_path)]
    proc = subprocess.run(args, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise AssertionError(f"asar failed for {name}:\n{proc.stdout}\n{proc.stderr}")
    labels: dict[str, int] = {}
    for bank, offset, lname in re.findall(
        r"^([0-9A-Fa-f]{2}):([0-9A-Fa-f]{4})\s+([A-Za-z0-9_.:]+)$",
        sym_path.read_text(encoding="utf-8"),
        re.M,
    ):
        labels[lname] = (int(bank, 16) << 16) | int(offset, 16)
    return rom_path.read_bytes(), labels


def _run_call_traced(
    f: Fixture,
    addr: int,
    *,
    db: int = 0x02,
    watch_addrs: set[int] | None = None,
    max_steps: int = 20000,
) -> dict[int, list[int]]:
    """Run a JSL/RTL routine and record cpu.y whenever PC hits any address in watch_addrs."""
    p = f.cpu
    p.k = (addr >> 16) & 0xFF
    p.pc = addr & 0xFFFF
    p.a = 0
    p.x = 0
    p.y = 0
    p.db = db
    p.dp = 0x0000
    p.e = False
    p.mf = True
    p.xf = True
    p.c = False
    initial_sp = p.sp
    for b in (p.k, 0x6F, 0xFF):
        f.put(p.sp, b)
        p.sp -= 1
    target_k = (addr >> 16) & 0xFF
    watched = watch_addrs or set()
    hits: dict[int, list[int]] = {w: [] for w in watched}
    for _ in range(max_steps):
        pc24 = (p.k << 16) | p.pc
        if pc24 in hits:
            hits[pc24].append(p.y)
        if p.pc == 0x7000 and p.k == target_k:
            assert p.sp == initial_sp, f"Stack imbalance: sp={p.sp:04X} vs {initial_sp:04X}"
            assert not f.bad_writes, f"Bad ROM/IO writes: {f.bad_writes}"
            return hits
        f.lib.cpu_runOpcode(f.p)
    raise AssertionError(f"Instruction limit at ${p.k:02X}:{p.pc:04X}")


class TestOw01SourceContracts(unittest.TestCase):
    def test_stage_script_exists_and_refuses_protected_paths(self) -> None:
        stage = _load_module("Scripts/Proposals/stage_ow01_fixes.py", "stage_ow01_fixes")
        self.assertTrue(callable(stage.build_plan))
        self.assertTrue(stage.is_protected_rom(
            Path("/Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/rom")
        ))
        self.assertTrue(stage.is_protected_rom(ROOT / "Roms" / "oos168x.sfc"))
        self.assertTrue(stage.is_protected_rom(ROOT / "Roms" / "oos168.sfc"))
        self.assertFalse(stage.is_protected_rom(Path("/tmp/ow01_private_candidate.sfc")))

    def test_stage_plan_constants_cover_lease_maps_and_ten_seams(self) -> None:
        stage = _load_module("Scripts/Proposals/stage_ow01_fixes.py", "stage_ow01_fixes")
        cos = _load_module("Scripts/Build/check_overworld_seams.py", "check_overworld_seams")
        self.assertEqual(len(cos.OW01_SPECIAL_SEAM_PAIRS), 10)
        self.assertEqual(len(cos.OW01_ALCOVE_TARGETS), 7)
        leased = {ed["map"] for ed in stage.LIVE_SEAM_TILE_EDITS}
        self.assertTrue(leased.issubset(cos.OW01_LEASED_MAPS))
        self.assertIn(0x99, leased)

    def test_stage_module_parses_cleanly(self) -> None:
        src = (ROOT / "Scripts" / "Proposals" / "stage_ow01_fixes.py").read_text(encoding="utf-8")
        ast.parse(src)
        src2 = (ROOT / "Scripts" / "Build" / "check_overworld_seams.py").read_text(encoding="utf-8")
        ast.parse(src2)


@unittest.skipUnless(ASAR_BIN and LAKESNES_DIR is not None, "Asar/z3asm and LakeSnes sources required")
class TestOw01WindmillCenterCompiled(unittest.TestCase):
    """Compiled Asar + LakeSNES 65816 execution tests for OW01_WindmillCenter."""

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory(prefix="oos-ow01-windmill-")
        tmp_dir = Path(cls._tmp.name)
        buf = bytearray(0x400000)

        def put_bytes(snes: int, raw: bytes) -> None:
            pc = _snes_to_pc(snes)
            buf[pc:pc + len(raw)] = raw

        def put_u16(snes: int, val: int) -> None:
            pc = _snes_to_pc(snes)
            buf[pc] = val & 0xFF
            buf[pc + 1] = (val >> 8) & 0xFF

        # Seed OverworldDoor_ExitOpen preimages asserted by entrances.asm.
        put_bytes(0x02EEF7, bytes.fromhex("A9A40D9F00207E"))
        put_bytes(0x02EF1A, bytes.fromhex("9F02207E"))
        put_bytes(0x02EF26, bytes.fromhex("9C9606"))

        # Clear vanilla entrance rows, then seed DW Windmill row 41 ($0063, $035E -> Ent $33).
        for i in range(129):
            put_u16(0x1BB96F + i * 2, 0xFFFF)
            put_u16(0x1BBA71 + i * 2, 0xFFFF)
            buf[_snes_to_pc(0x1BBB73 + i)] = 0xFF
        put_u16(0x1BB96F + 41 * 2, 0x0063)
        put_u16(0x1BBA71 + 41 * 2, 0x035E)
        buf[_snes_to_pc(0x1BBB73 + 41)] = 0x33

        # Seed real Windmill Tile16 definitions ($0FE5..$0FE9) at $3D8000.
        tile16_defs = {
            0x0FE5: (0x0135, 0x01B8, 0x0138, 0x0139),
            0x0FE6: (0x01B9, 0x01BC, 0x01A4, 0x01A4),  # BL/BR = $01A4/$01A4
            0x0FE7: (0x0131, 0x01A1, 0x0131, 0x0131),
            0x0FE8: (0x01B9, 0x0188, 0x01A4, 0x01A4),  # BL/BR = $01A4/$01A4
            0x0FE9: (0x018B, 0x0132, 0x0139, 0x0138),
        }
        for tid, ws in tile16_defs.items():
            for q, w in enumerate(ws):
                put_u16(0x3D8000 + tid * 8 + q * 2, w)

        asm_src = f"""
lorom
!SPECIAL_OVERWORLD_NATIVE = 0
!SPECIAL_OVERWORLD_SEMANTIC_ENABLED = 0
!DISABLE_DUNGEON = 0
!ENABLE_SKY_OVERWORLD_ROUTE = 1
!ENABLE_HORSE_FORM = 0

org $368000
Overworld_DrawMap16_Persist:
  STA.l $7E2000, X
  RTL
org $1BC983
  RTL
org $0EDD40
  RTL
org $0FFDAA
  RTL
org $0FFDB0
D3Prison_WingEntranceAllowed:
  SEC
  RTL

org $358000
incsrc "{ROOT}/Overworld/entrances.asm"
incsrc "{ROOT}/Overworld/door_pattern_lookup.asm"
"""
        cls.rom, cls.labels = _assemble(tmp_dir, "ow01_entrances", buf, asm_src)
        cls.lib = load_lakesnes_lib(lakesnes=LAKESNES_DIR, root=ROOT, cpu_cls=Cpu)
        assert cls.lib is not None
        cls.entry = cls.labels["Overworld_UseEntranceEntry"]
        cls.find_entrance = cls.labels["FindEntrance"]
        cls.windmill_center = cls.labels["OW01_WindmillCenter"]

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()

    def _run_use_entrance(
        self,
        *,
        area: int,
        x: int,
        y: int,
        tiles: dict[int, int],
        facing: int = 0x00,
        dpad: int = 0x08,
    ) -> tuple[Fixture, dict[int, list[int]]]:
        f = Fixture(self.lib, self.rom, self.labels)
        f.put(0x7E0010, 0x09)
        f.word(0x7E040A, area)
        f.word(0x7E0708, 0x0000)
        f.word(0x7E070A, 0x03F0)
        f.word(0x7E070C, 0x0000)
        f.word(0x7E070E, 0x007E)
        f.word(0x7E0020, y)
        f.word(0x7E0022, x)
        f.put(0x7E002F, facing)
        f.put(0x7E00F0, dpad)
        for cell, t16 in tiles.items():
            f.word(0x7E2000 + cell, t16)
        hits = _run_call_traced(
            f,
            self.entry,
            watch_addrs={self.windmill_center, self.find_entrance},
        )
        return f, hits

    def test_windmill_center_cell_0360_west_half_normalizes_to_035e_and_enters(self) -> None:
        tiles = {0x035E: 0x0FE6, 0x0360: 0x0FE7, 0x0362: 0x0FE8}
        for nib in (0, 4, 7):
            with self.subTest(nib=nib):
                f, hits = self._run_use_entrance(area=0x0063, x=48 * 16 + nib, y=6 * 16 + 8, tiles=tiles)
                try:
                    self.assertEqual(hits[self.windmill_center], [0x0360])
                    self.assertEqual(hits[self.find_entrance], [0x035E])
                    self.assertEqual(f.get(0x7E0000) | (f.get(0x7E0001) << 8), 0x035E)  # FindEntrance sets $00 = Y
                    self.assertEqual(f.get(0x7E0010), 0x0F)
                    self.assertEqual(f.get(0x7E010E), 0x33)
                finally:
                    f.close()

    def test_windmill_center_cell_0360_east_half_rejected_to_no_door(self) -> None:
        tiles = {0x035E: 0x0FE6, 0x0360: 0x0FE7, 0x0362: 0x0FE8}
        for nib in (8, 12, 15):
            with self.subTest(nib=nib):
                f, hits = self._run_use_entrance(area=0x0063, x=48 * 16 + nib, y=6 * 16 + 8, tiles=tiles)
                try:
                    self.assertEqual(hits[self.windmill_center], [0x0360])
                    self.assertEqual(hits[self.find_entrance], [])
                    self.assertEqual(f.get(0x7E0010), 0x09)
                    self.assertEqual(f.get(0x7E010E), 0x00)
                finally:
                    f.close()

    def test_windmill_other_cells_matching_01a4_fall_through_without_redirect(self) -> None:
        # At Y=$035C (cx=46, cy=6), Y+2=$035E is $0FE6 whose BL/BR are ALSO $01A4/$01A4.
        # CPY #$0360 must fall through .not_windmill_center without DEY:DEY -> $035A
        # and without rejecting east half (nib >= 8).
        tiles = {0x035C: 0x0FE5, 0x035E: 0x0FE6}
        for nib in (0, 4, 8, 12):
            with self.subTest(nib=nib):
                f, hits = self._run_use_entrance(area=0x0063, x=46 * 16 + nib, y=6 * 16 + 8, tiles=tiles)
                try:
                    self.assertEqual(hits[self.windmill_center], [0x035C])
                    self.assertEqual(hits[self.find_entrance], [0x035C])
                    self.assertEqual(f.get(0x7E0010), 0x0F)
                    self.assertEqual(f.get(0x7E010E), 0x33)
                finally:
                    f.close()

        # Non-registered cell Y=$0370 with identical $01A4/$01A4 neighbor also must NOT redirect to $036E.
        non_ent_tiles = {0x0370: 0x0FE5, 0x0372: 0x0FE6}
        f, hits = self._run_use_entrance(area=0x0063, x=56 * 16 + 4, y=6 * 16 + 8, tiles=non_ent_tiles)
        try:
            self.assertEqual(hits[self.windmill_center], [0x0370])
            self.assertEqual(hits[self.find_entrance], [0x0370])
            self.assertEqual(f.get(0x7E0010), 0x09)
        finally:
            f.close()


class TestOw01StageFunctional(unittest.TestCase):
    """Functional tests for check_overworld_seams & stage_ow01_fixes on temp ROM copies."""

    def test_diagnose_60_6d_and_audit_ow01_focus_on_base_rom(self) -> None:
        base_rom = find_base_rom_readonly()
        if base_rom is None:
            self.skipTest("Roms/oos168.sfc not present on host")
        stage = _load_module("Scripts/Proposals/stage_ow01_fixes.py", "stage_ow01_fixes")
        cos = _load_module("Scripts/Build/check_overworld_seams.py", "check_overworld_seams")

        rom_bytes = base_rom.read_bytes()
        focus = cos.audit_ow01_focus(rom_bytes, root=ROOT)
        self.assertEqual(focus["focus"], "OW-01")
        self.assertTrue(focus["lw31_warp_corners"]["ok"])
        self.assertEqual(focus["alcove_flat_count"], 0)
        self.assertEqual(focus["pool_parent_mismatch_count"], 32)
        self.assertIn("special_seam_error_count", focus)

        diag = stage.diagnose_60_6d(rom_bytes)
        self.assertEqual(len(diag["maps"]), 14)  # $60..$6D
        by_map = {row["map"]: row for row in diag["maps"]}
        self.assertTrue(by_map["0x60"]["identical_to_parent_map"])
        self.assertEqual(by_map["0x60"]["parent"], "0x58")
        self.assertTrue(by_map["0x61"]["identical_to_parent_map"])
        self.assertTrue(by_map["0x64"]["identical_to_parent_map"])
        self.assertEqual(by_map["0x64"]["parent"], "0x63")
        self.assertEqual(len(by_map["0x63"]["pool_gfx_sheets"]), 8)
        self.assertGreater(by_map["0x63"]["tile16_ge_0x800"], 0)
        self.assertTrue(diag["summary"])
        self.assertTrue(diag["fix_hint"])

    def test_stage_plan_and_apply_on_temp_base_rom_is_clean_and_idempotent(self) -> None:
        base_rom = find_base_rom_readonly()
        if base_rom is None:
            self.skipTest("Roms/oos168.sfc not present on host")
        stage = _load_module("Scripts/Proposals/stage_ow01_fixes.py", "stage_ow01_fixes")
        cos = _load_module("Scripts/Build/check_overworld_seams.py", "check_overworld_seams")

        src_sha_before = stage.sha256_file(base_rom)
        script_path = ROOT / "Scripts" / "Proposals" / "stage_ow01_fixes.py"

        with tempfile.TemporaryDirectory(prefix="oos-ow01-stage-") as td:
            tdir = Path(td)
            rom_copy = tdir / "base_copy.sfc"
            shutil.copy2(base_rom, rom_copy)
            out1 = tdir / "staged_1.sfc"
            out2 = tdir / "staged_2.sfc"
            plan_json = tdir / "plan.json"
            apply1_json = tdir / "apply1.json"
            apply2_json = tdir / "apply2.json"

            # 1. --plan against base copy: (0x99, 0, 30) is 0x2C3 (clean), so tile_edits is empty.
            res_plan = subprocess.run(
                [sys.executable, str(script_path), "--rom", str(rom_copy), "--out-json", str(plan_json)],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(res_plan.returncode, 0, res_plan.stdout + res_plan.stderr)
            plan_doc = json.loads(plan_json.read_text(encoding="utf-8"))
            self.assertEqual(plan_doc["tile_edits"], [])
            skipped = {s["id"]: s for s in plan_doc["skipped_tile_edits"]}
            self.assertEqual(skipped["seam-98-99-y30"]["reason"], "already_clean")
            self.assertEqual(skipped["seam-98-99-y30"]["tile16"], "0x2C3")
            self.assertEqual(len(plan_doc["pool_parent_sync"]), 32)
            self.assertEqual(len(plan_doc["base_arrival_fixes"]), 5)

            # 2. --apply WITHOUT --skip-tiles succeeds cleanly (does not abort on before=0x827).
            res_apply1 = subprocess.run(
                [
                    sys.executable, str(script_path),
                    "--rom", str(rom_copy), "--apply", "--out", str(out1),
                    "--out-json", str(apply1_json),
                ],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(res_apply1.returncode, 0, res_apply1.stdout + res_apply1.stderr)
            doc1 = json.loads(apply1_json.read_text(encoding="utf-8"))
            rep1 = doc1["apply_report"]
            self.assertEqual(rep1["changed_ops"], 37)  # 32 pool sync + 5 arrival fixes
            self.assertEqual(rep1["after_focus_summary"]["pool_parent_mismatch_count"], 0)
            after1 = cos.audit_ow01_focus(out1.read_bytes(), root=ROOT)
            self.assertEqual(after1["exit_error_count"], 0)
            self.assertEqual(after1["entrance_error_count"], 0)

            # Also verify direct apply_tile_edits(out1, LIVE_SEAM_TILE_EDITS) skips 0x2C3 without erroring.
            direct_changed = stage.apply_tile_edits(out1, stage.LIVE_SEAM_TILE_EDITS, dry_run=False)
            self.assertEqual(direct_changed, 0)

            # 3. Second --apply pass on out1 -> strictly idempotent (0 changes, identical SHA-256).
            res_apply2 = subprocess.run(
                [
                    sys.executable, str(script_path),
                    "--rom", str(out1), "--apply", "--out", str(out2),
                    "--out-json", str(apply2_json),
                ],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(res_apply2.returncode, 0, res_apply2.stdout + res_apply2.stderr)
            doc2 = json.loads(apply2_json.read_text(encoding="utf-8"))
            self.assertEqual(doc2["tile_edits"], [])
            self.assertEqual(doc2["pool_parent_sync"], [])
            self.assertEqual(doc2["base_arrival_fixes"], [])
            self.assertEqual(doc2["apply_report"]["changed_ops"], 0)
            self.assertEqual(doc2["apply_report"]["output_sha256"], rep1["output_sha256"])

        self.assertEqual(stage.sha256_file(base_rom), src_sha_before)

    def test_genuine_0x827_mismatch_is_planned_applied_and_idempotent(self) -> None:
        base_rom = find_base_rom_readonly()
        if base_rom is None:
            self.skipTest("Roms/oos168.sfc not present on host")
        stage = _load_module("Scripts/Proposals/stage_ow01_fixes.py", "stage_ow01_fixes")
        cos = _load_module("Scripts/Build/check_overworld_seams.py", "check_overworld_seams")
        z3ed = stage.find_z3ed()

        src_sha_before = stage.sha256_file(base_rom)
        script_path = ROOT / "Scripts" / "Proposals" / "stage_ow01_fixes.py"

        with tempfile.TemporaryDirectory(prefix="oos-ow01-mismatch-") as td:
            tdir = Path(td)
            rom_mm = tdir / "mismatch.sfc"
            rom_fixed = tdir / "fixed.sfc"
            rom_fixed2 = tdir / "fixed2.sfc"
            shutil.copy2(base_rom, rom_mm)

            # Inject genuine 0x827 mismatch at (0x99, 0, 30) on the disposable temp copy.
            mut = subprocess.run(
                [
                    z3ed, "overworld-set-tile", f"--rom={rom_mm}",
                    "--map=0x99", "--x=0", "--y=30", "--tile=0x827", "--write",
                ],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(mut.returncode, 0, mut.stdout + mut.stderr)

            plan = stage.build_plan(rom_mm.read_bytes(), allow_neighbor=False)
            self.assertEqual([e["id"] for e in plan["tile_edits"]], ["seam-98-99-y30"])

            res1 = subprocess.run(
                [sys.executable, str(script_path), "--rom", str(rom_mm), "--apply", "--out", str(rom_fixed)],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(res1.returncode, 0, res1.stdout + res1.stderr)
            ctx_fixed = cos.OverworldContext(rom_fixed.read_bytes(), root=ROOT)
            self.assertEqual(stage.read_tile16(ctx_fixed, 0x99, 0, 30), 0x1EA)

            # Second pass sees target 0x1EA and skips cleanly with 0 changes.
            plan2 = stage.build_plan(rom_fixed.read_bytes(), allow_neighbor=False)
            self.assertEqual(plan2["tile_edits"], [])
            skipped2 = {s["id"]: s for s in plan2["skipped_tile_edits"]}
            self.assertEqual(skipped2["seam-98-99-y30"]["reason"], "already_target")

            res2 = subprocess.run(
                [sys.executable, str(script_path), "--rom", str(rom_fixed), "--apply", "--out", str(rom_fixed2)],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(res2.returncode, 0, res2.stdout + res2.stderr)
            self.assertEqual(stage.sha256_file(rom_fixed), stage.sha256_file(rom_fixed2))
            self.assertEqual(stage.apply_tile_edits(rom_fixed, stage.LIVE_SEAM_TILE_EDITS, dry_run=False), 0)

        self.assertEqual(stage.sha256_file(base_rom), src_sha_before)

    def test_apply_tile_edits_fails_loudly_on_z3ed_probe_errors(self) -> None:
        stage = _load_module("Scripts/Proposals/stage_ow01_fixes.py", "stage_ow01_fixes")
        fake_rom = Path("/tmp/nonexistent_ow01_unit.sfc")
        edits = [dict(stage.LIVE_SEAM_TILE_EDITS[0])]

        bad_responses = [
            subprocess.CompletedProcess(["z3ed"], 1, stdout="", stderr="boom"),
            subprocess.CompletedProcess(["z3ed"], 0, stdout="not json at all", stderr=""),
            subprocess.CompletedProcess(["z3ed"], 0, stdout="{malformed", stderr=""),
            subprocess.CompletedProcess(["z3ed"], 0, stdout='{"Overworld Tile": {"x": 0}}', stderr=""),
            subprocess.CompletedProcess(
                ["z3ed"], 0, stdout='{"Overworld Tile": {"tile_id": "0x0999"}}', stderr=""
            ),
        ]
        with mock.patch.object(stage, "find_z3ed", return_value="/usr/bin/z3ed"):
            for resp in bad_responses:
                with self.subTest(resp=resp):
                    with mock.patch.object(stage.subprocess, "run", return_value=resp) as mrun:
                        with self.assertRaises(RuntimeError):
                            stage.apply_tile_edits(fake_rom, edits, dry_run=False)
                        self.assertEqual(mrun.call_count, 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)

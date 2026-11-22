#!/usr/bin/env python3
"""Tests for Aether Spire Phase 2 (Parts A, B, and C).

Covers:
  Part A: Room $00F7 Wind Tribe Temple Interior (`room_0F7.plan.json`,
          `stage_wind_tribe_temple_room.py`, `SkyRoom_List`, `wall_profiles.json`).
  Part B: D8 Aether Spire `$93/$A0/$B0` object plans + 1F chest reorder + `$92`
          Red Mail (`$23`) Big Chest (`stage_d8_aether_spire_complete.py`).
  Part C: Sky `$8C` Cloud-Drop Warp Hole `(13..15, 18..20)` -> Garrison `$83 (16, 13)`
          compiled Asar + 65816 LakeSnes CPU verification (`Sky8C_TryCloudDrop` +
          `.land_garrison_83` + `finale_breach_portal.asm` chain).
"""
from __future__ import annotations

import json
import os
import re
import shutil
import struct
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ASAR_BIN = os.environ.get("ASAR_BIN") or shutil.which("asar") or "/Users/scawful/src/third_party/asar-repo/build/asar/bin/asar"
LAKESNES_DIR = Path(os.environ.get("LAKESNES_DIR", "/Users/scawful/src/hobby/LakeSnes"))
B68_1_SNAPSHOT = Path(
    os.environ.get(
        "OOS_PHASE2_BASE_ROM",
        "/Users/scawful/src/hobby/oracle-of-secrets-scratch/sky-swarm-20261122/base_rom_b68_1.sfc",
    )
)

sys.path.insert(0, str(ROOT / "Tests"))
sys.path.insert(0, str(ROOT / "Scripts" / "Proposals"))

import stage_d8_aether_spire_complete as sd8  # noqa: E402
import stage_wind_tribe_temple_room as swt  # noqa: E402
from d4_compiled_fight_check import Fixture  # noqa: E402
from test_special_ow_quality import _assemble, _compile_lakesnes, _run_call  # noqa: E402

TRANS_ASM = (ROOT / "Overworld" / "special_overworld_transitions.asm").read_text(encoding="utf-8")
FINALE_ASM = (ROOT / "Overworld" / "finale_breach_portal.asm").read_text(encoding="utf-8")


def _extract_block(src: str, header: str) -> str:
    idx = src.index(header)
    brace = src.index("{", idx)
    depth = 0
    for pos in range(brace, len(src)):
        if src[pos] == "{":
            depth += 1
        elif src[pos] == "}":
            depth -= 1
            if depth == 0:
                return src[idx : pos + 1]
    raise ValueError(f"Unclosed block for {header}")


class Phase2PlansAndSourceTests(unittest.TestCase):
    def test_room_0f7_plan_valid_and_clears_npc_pads(self) -> None:
        plan = json.loads((ROOT / "Data/dungeons/wind_tribe_temple/room_0F7.plan.json").read_text(encoding="utf-8"))
        self.assertEqual(plan["version"], 1)
        self.assertEqual(plan["room"], 0x00F7)
        self.assertGreaterEqual(len(plan["edits"]), 40)
        solid_coords: set[tuple[int, int]] = set()
        for ed in plan["edits"]:
            self.assertEqual(ed["op"], "append")
            obj = ed["object"]
            if obj["id"] in (117, 292, 135, 4015):  # columns, statues, torches, pots
                solid_coords.add((obj["x"], obj["y"]))
        # Verify @sky-sprites #44 Room $00F7 NPC standing pads (sprite coords * 2 -> Tile8)
        # do not collide directly with any placed solid column/statue/torch/pot origin.
        npc_tile8_pads = [
            (14, 12),  # Gregal (7,6)
            (18, 14),  # Siroc (9,7)
            (10, 36),  # Hailey (5,18)
            (20, 36),  # Scholar (10,18)
            (20, 48),  # Scholar (10,24)
            (10, 50),  # Loomi Emissary (5,25)
            (15, 55),  # Link spawn landing
        ]
        for pad in npc_tile8_pads:
            self.assertNotIn(pad, solid_coords, f"Solid prop collides with NPC/spawn pad {pad}")

    def test_d8_wave5_plans_present_and_well_formed(self) -> None:
        for room_id, fname in ((0x093, "room_093.plan.json"), (0x0A0, "room_0A0.plan.json"), (0x0B0, "room_0B0.plan.json")):
            p = ROOT / "Data/dungeons/d8_aether_spire" / fname
            self.assertTrue(p.is_file(), f"Missing {p}")
            d = json.loads(p.read_text(encoding="utf-8"))
            self.assertEqual(d["room"], room_id)
            self.assertGreater(len(d["edits"]), 10)

    def test_protected_path_refusal(self) -> None:
        for bad in (
            Path("/tmp/Oracle.yazeproj/rom"),
            Path("/Users/scawful/src/hobby/oracle-of-secrets/Roms/oos168.sfc"),
            Path("/tmp/DevBuilds/test.sfc"),
        ):
            with self.assertRaises(PermissionError):
                swt.assert_not_protected_path(bad)

    def test_cloud_drop_hooks_and_garrison_83_landing(self) -> None:
        self.assertIn("CMP.b #$83 : BEQ .land_garrison_83", TRANS_ASM)
        self.assertIn("LDA.w #$0700 : STA.b $22", TRANS_ASM)
        self.assertIn("LDA.w #$00C4 : STA.b $20", TRANS_ASM)
        self.assertIn("LDA.b #$02 : STA.b $2F", TRANS_ASM)
        self.assertIn("LDA.b #$01 : STA.w $069C : STA.w $0418", TRANS_ASM)
        self.assertIn("org $07D15C", TRANS_ASM)
        self.assertIn("JSL Sky8C_TryCloudDrop", TRANS_ASM)
        self.assertIn("JML Sky8C_TryCloudDrop", FINALE_ASM)


class Sky8CCloudDropCompiled65816Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        if not Path(ASAR_BIN).is_file():
            raise unittest.SkipTest(f"asar not found at {ASAR_BIN}")
        if not LAKESNES_DIR.is_dir():
            raise unittest.SkipTest(f"LakeSnes not found at {LAKESNES_DIR}")

        cls.tmpdir = Path(tempfile.mkdtemp(prefix="sky8c_drop_65816_"))
        cls.lib = _compile_lakesnes(cls.tmpdir)
        consts = re.findall(r"^!Sky8C_\w+\s*=.*$", TRANS_ASM, flags=re.MULTILINE)
        body = _extract_block(TRANS_ASM, "Sky8C_TryCloudDrop:")
        asm = "\n".join([
            "lorom",
            "SpecialOverworld_CrossWorldDest = $7EC132",
            *consts,
            "org $5FD800",
            body,
        ])
        import test_special_ow_quality as tsq
        tsq.ASAR_BIN = ASAR_BIN
        cls.rom, cls.labels = _assemble(cls.tmpdir, "sky8c_drop", bytearray(0x400000), asm)

    @classmethod
    def tearDownClass(cls) -> None:
        if hasattr(cls, "tmpdir") and cls.tmpdir.exists():
            shutil.rmtree(cls.tmpdir, ignore_errors=True)

    def _call_drop(
        self,
        *,
        x: int,
        y: int,
        area: int = 0x8C,
        indoors: int = 0x00,
        mod: int = 0x09,
        sub: int = 0x00,
        recoil: int = 0x00,
        bird_carry: int = 0x00,
        invuln: int = 0x7A,
        slot0357: int = 0x5A,
    ) -> Fixture:
        f = Fixture(self.lib, self.rom, self.labels)
        f.put(0x7E001B, indoors)
        f.put(0x7E008A, area)
        f.put(0x7E0010, mod)
        f.put(0x7E0011, sub)
        f.put(0x7E004D, recoil)
        f.put(0x7E02DA, bird_carry)
        f.put(0x7E02DB, 0x01)
        f.put(0x7E031F, invuln)
        f.put(0x7E0357, slot0357)
        f.put(0x7E0410, 0x02)
        f.put(0x7E0416, 0x03)
        f.put(0x7EC132, 0x00)
        f.put(0x7E012E, 0x00)
        f.put(0x7E012C, 0x00)
        f.word(0x7E0022, x)
        f.word(0x7E0020, y)
        _run_call(f, self.labels["Sky8C_TryCloudDrop"], m16=False, x16=False, db=0x07)
        self.assertTrue(f.cpu.mf and f.cpu.xf, "Sky8C_TryCloudDrop must exit M=8, X=8")
        self.assertEqual(f.cpu.a & 0xFF, slot0357, "Must return LDA.w $0357 in A")
        self.assertEqual(f.ram[0x02DB], 0x00, "Must execute replaced STZ.w $02DB")
        return f

    def test_triggers_inside_cloud_drop_warp_hole_3x3(self) -> None:
        # Center (14,19)=($08E0,$0330) plus corners [$08D0..$08F0] x [$031C..$033C]
        for x, y in ((0x08E0, 0x0330), (0x08D0, 0x031C), (0x08F0, 0x033C), (0x08E0, 0x0328)):
            f = self._call_drop(x=x, y=y, invuln=0x7A)
            self.assertEqual(f.ram[0x0C132], 0x83, f"Expected CrossWorldDest=$83 at ({x:#x},{y:#x})")
            self.assertEqual(f.ram[0x0010], 0x09)
            self.assertEqual(f.ram[0x0011], 0x24)
            self.assertEqual(f.ram[0x012E], 0x20, "Expected SFX2.$20 falling swoosh")
            self.assertEqual(f.ram[0x012C], 0xF1, "Expected music fade $F1")
            self.assertEqual(f.ram[0x031F], 0x00, "Expected invuln blink timer cleared")
            self.assertEqual(f.ram[0x0410], 0x00)
            self.assertEqual(f.ram[0x0416], 0x00)

    def test_preserves_soaring_pad_and_outside_bounds(self) -> None:
        # Soaring Pin 8 arrival (14,11)=($08E0,$02B0) & step-out (14,12)=($08E0,$02C0) + boundary outside
        for x, y in (
            (0x08E0, 0x02B0),
            (0x08E0, 0x02C0),
            (0x08CF, 0x0330),
            (0x08F1, 0x0330),
            (0x08E0, 0x031B),
            (0x08E0, 0x033D),
        ):
            f = self._call_drop(x=x, y=y)
            self.assertEqual(f.ram[0x0C132], 0x00, f"Should NOT trigger at ({x:#x},{y:#x})")
            self.assertEqual(f.ram[0x0011], 0x00)

    def test_guards_bird_carry_recoil_indoors_and_other_maps(self) -> None:
        cases = [
            dict(bird_carry=0x01),
            dict(recoil=0x01),
            dict(indoors=0x01),
            dict(area=0x87),
            dict(area=0x83),
            dict(area=0x0B),
            dict(mod=0x07),
            dict(sub=0x01),
        ]
        for kw in cases:
            f = self._call_drop(x=0x08E0, y=0x0330, **kw)
            self.assertEqual(f.ram[0x0C132], 0x00, f"Guard failed for {kw}")
            self.assertEqual(f.ram[0x0011], kw.get("sub", 0x00))


class Phase2ReversibleStagingTests(unittest.TestCase):
    def test_apply_and_exact_lifo_cas_revert_on_b68_1(self) -> None:
        if not B68_1_SNAPSHOT.is_file():
            self.skipTest(f"b68.1 snapshot not present at {B68_1_SNAPSHOT}")
        try:
            z3ed_bin = swt.find_z3ed_bin()
        except FileNotFoundError as exc:
            self.skipTest(str(exc))

        with tempfile.TemporaryDirectory(prefix="phase2_stage_test_") as tmpdir:
            tmp = Path(tmpdir)
            work_rom = tmp / "private_b68_1.sfc"
            orig_bytes = B68_1_SNAPSHOT.read_bytes()
            orig_sha = swt.sha256_bytes(orig_bytes)
            work_rom.write_bytes(orig_bytes)

            wt_rb = tmp / "wt.rb.json"
            d8_rb = tmp / "d8.rb.json"

            # 1. Apply Part A (Room $00F7 Wind Tribe Temple)
            rep_a = swt.apply_wind_tribe_temple(
                work_rom, swt.DEFAULT_PLAN, wt_rb, z3ed_bin
            )
            self.assertEqual(rep_a["status"], "applied")
            self.assertEqual(rep_a["entrance_71"]["room_id"], "0x00F7")
            self.assertEqual(rep_a["door"]["type_id"], "0x0A")
            self.assertIn("cleared_ganon_0xD6", rep_a["sprite_status"])

            # 2. Apply Part B (D8 $93/$A0/$B0 + Chest Reorder + $92 Red Mail)
            rep_b = sd8.apply_d8_complete(
                work_rom, sd8.DEFAULT_PLAN_DIR, d8_rb, z3ed_bin
            )
            self.assertEqual(rep_b["status"], "applied")
            self.assertEqual(len(rep_b["plans"]), 3)
            staged = work_rom.read_bytes()
            # Verify D8 chest bytes directly
            self.assertEqual(struct.unpack_from("<HB", staged, sd8.CHEST_TABLE_PC + 107 * 3), (0x0090, 0x24))
            self.assertEqual(struct.unpack_from("<HB", staged, sd8.CHEST_TABLE_PC + 103 * 3), (0x0091, 0x25))
            self.assertEqual(struct.unpack_from("<HB", staged, sd8.CHEST_TABLE_PC + 104 * 3), (0x8092, 0x23))
            self.assertEqual(struct.unpack_from("<HB", staged, sd8.CHEST_TABLE_PC + 105 * 3), (0x0094, 0x33))
            self.assertEqual(struct.unpack_from("<HB", staged, sd8.CHEST_TABLE_PC + 106 * 3), (0x0095, 0x24))
            self.assertEqual(struct.unpack_from("<HB", staged, sd8.CHEST_TABLE_PC + 167 * 3), (0x00B0, 0x32))
            # Verify Bank $5DC000..$5DDFFF Graveyard sheets untouched
            self.assertEqual(staged[0x2EC000:0x2EE000], orig_bytes[0x2EC000:0x2EE000])

            # 3. LIFO CAS Revert -> exact bit-for-bit original SHA-256!
            rev_b = sd8.revert_d8_complete(work_rom, d8_rb)
            self.assertEqual(rev_b["status"], "reverted")
            rev_a = swt.revert_wind_tribe_temple(work_rom, wt_rb)
            self.assertEqual(rev_a["status"], "reverted")
            self.assertEqual(swt.sha256_bytes(work_rom.read_bytes()), orig_sha)


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""Unit and invariant checks for Scripts/Proposals/apply_d8_fractured_spire.py."""
from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Scripts/Proposals"))
import apply_d8_fractured_spire as P  # noqa: E402


class D8FracturedSpireProposalTests(unittest.TestCase):
    def test_safety_guards_refuse_live_rom_and_repo_root(self):
        with self.assertRaises(P.SafetyError):
            P.assert_safe_rom_path(Path("/Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/rom"))
        with self.assertRaises(P.SafetyError):
            P.assert_safe_rom_path(ROOT / "Roms" / "oos168x.sfc")
        with self.assertRaises(P.SafetyError):
            P.assert_safe_sandbox_dir(ROOT)

        proc = subprocess.run(
            [
                sys.executable,
                str(ROOT / "Scripts/Proposals/apply_d8_fractured_spire.py"),
                "--mode",
                "patch-sandbox-asm",
                "--sandbox-src",
                str(ROOT),
            ],
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 3, proc.stderr)

    def test_object_codecs_round_trip_type1_type2_type3(self):
        samples_t1 = [
            (0x0C2, 0, 32, 13),
            (0x029, 18, 39, 6),
            (0x032, 50, 17, 0x0D),
            (0x06B, 5, 40, 15),
        ]
        for oid, x, y, s in samples_t1:
            rec = P.encode_type1(oid, x, y, s)
            self.assertEqual(P.decode_any(rec), (oid, x, y, s))

        samples_t2 = [
            (0x138, 50, 36),
            (0x139, 22, 4),
            (0x138, 46, 4),
            (0x120, 24, 56),
        ]
        for oid, x, y in samples_t2:
            rec = P.encode_type2(oid, x, y)
            self.assertEqual(P.decode_any(rec), (oid, x, y, 0))

        for oid, x, y in ((0xFB1, 47, 15), (0xF99, 47, 52)):
            rec = P.encode_type3(oid, x, y)
            self.assertEqual(P.decode_any(rec), (oid, x, y, 0))

        with self.assertRaises(ValueError):
            P.sky_crack_obj(0x0B, 10, 10)

    def test_phase2_open_and_enclosed_sets_partition_d8_and_d9(self):
        open_set = set(P.PHASE2_OPEN_SKY_ROOMS)
        enc_set = set(P.PHASE2_ENCLOSED_ROOMS)
        self.assertEqual(len(open_set & enc_set), 0)
        # All 11 D8 owned rooms covered across enclosed 1F ($90-$92) + open sky B1-B3 ($93-$95,$A0,$B0,$A7,$A6,$96)
        self.assertEqual((open_set | enc_set) - {0x8C, 0x9B, 0x9C, 0x9D}, set(P.D8_ROOMS))
        self.assertEqual(open_set, {0x93, 0x94, 0x95, 0xA0, 0xB0, 0xA7, 0xA6, 0x96})
        self.assertTrue({0x90, 0x91, 0x92}.issubset(enc_set))
        self.assertTrue({0x8C, 0x9B, 0x9C, 0x9D}.issubset(enc_set))

    def test_inverted_pause_map_slot2_invariants(self):
        self.assertEqual(P.INVERTED_SLOT2_BASEMENTS, 3)
        self.assertEqual(P.INVERTED_SLOT2_UPPERS, 1)
        self.assertEqual(P.INVERTED_SLOT2_BOSS_FLOOR, -3)
        floor_names = [name for name, _ in P.INVERTED_SLOT2_GRIDS]
        self.assertEqual(floor_names, ["B3", "B2", "B1", "1F"])
        by_floor = dict(P.INVERTED_SLOT2_GRIDS)
        self.assertEqual(by_floor["B3"], {(1, 2): 0x96, (2, 2): 0xA6})
        self.assertEqual(by_floor["B2"], {(1, 2): 0xA7, (2, 2): 0xA0, (3, 2): 0xB0})
        self.assertEqual(by_floor["B1"], {(2, 1): 0x93, (2, 2): 0x94, (2, 3): 0x95})
        self.assertEqual(by_floor["1F"], {(2, 1): 0x90, (2, 2): 0x91, (2, 3): 0x92})
        placed = []
        for _fname, cells in P.INVERTED_SLOT2_GRIDS:
            for (r, c), rid in cells.items():
                self.assertIn(r, range(5))
                self.assertIn(c, range(5))
                placed.append(rid)
        self.assertEqual(len(placed), 11)
        self.assertEqual(set(placed), set(P.D8_ROOMS))
        # Ensure stale D9 rooms are absent
        for d9 in (0x8C, 0x9B, 0x9C, 0x9D):
            self.assertNotIn(d9, placed)

    def test_room_A6_has_no_wrapping_zero_size_walls(self):
        with tempfile.TemporaryDirectory(prefix="oos-d8-a6-unit-") as td:
            bak = Path("/Users/scawful/Zelda/Projects/Oracle-of-Secrets/Backups/pre-d8-phase3-20261120/rom.bak")
            if not bak.is_file():
                self.skipTest("pre-Phase-3 backup ROM unavailable")
            out_rom = Path(td) / "out.sfc"
            P.apply_phase2(bak.read_bytes(), out_rom=out_rom)
            rom_after = out_rom.read_bytes()
            wrap_oids = {0x000, 0x001, 0x002, 0x060, 0x061, 0x062}
            for rid in (0x90, 0x91, 0x92, 0x93, 0x94, 0x95, 0xA0, 0xA7, 0xA6, 0x96):
                _, stream, _, _ = P.read_room_stream(rom_after, rid)
                for rec in stream.lists[0]:
                    oid, x, y, sz = P.decode_any(rec)
                    if oid in wrap_oids:
                        self.assertNotEqual(
                            sz,
                            0,
                            f"Room ${rid:02X} has size=0 special-wrap wall oid=0x{oid:03X} at ({x},{y})",
                        )
            _, st_a6, _, _ = P.read_room_stream(rom_after, 0xA6)
            dec_a6 = [P.decode_any(r) for r in st_a6.lists[0]]
            self.assertNotIn((0x001, 58, 14, 0), dec_a6)

    def test_patch_sandbox_asm_modifies_only_sandbox_and_balances_tables(self):
        with tempfile.TemporaryDirectory(prefix="oos-d8-p2-test-") as td:
            sb = Path(td)
            (sb / "Dungeons").mkdir()
            shutil.copyfile(ROOT / "Dungeons/sky_room_sky.asm", sb / "Dungeons/sky_room_sky.asm")
            shutil.copyfile(ROOT / "Dungeons/sky_pit_damage.asm", sb / "Dungeons/sky_pit_damage.asm")

            res = P.patch_sandbox_asm(sb)
            self.assertEqual(res["sandbox_src"], str(sb))
            sky_txt = (sb / "Dungeons/sky_room_sky.asm").read_text(encoding="utf-8")
            pit_txt = (sb / "Dungeons/sky_pit_damage.asm").read_text(encoding="utf-8")

            self.assertIn("dw $0093, $0094, $0095, $00A0, $00B0, $00A7, $00A6, $0096", sky_txt)
            self.assertIn("dw $008C, $0090, $0091, $0092, $009B, $009C, $009D", sky_txt)
            # Current sky_pit_damage.asm holds the unified 80/83-word table
            # (base + Goron + Glacia + D8/Wind Tribe + Root Nexus + D1 $0009),
            # which patch_sandbox_asm preserves idempotently without shrinking.
            self.assertIn("!PIT_DAMAGE_EXT_WORDS = 80", pit_txt)
            self.assertIn("!PIT_DAMAGE_EXT_WORDS = 83", pit_txt)
            for size in (160, 166):
                self.assertIn(f"protected_size={size} name=RoomsWithPitDamageExt", pit_txt)
            self.assertEqual(pit_txt.count("dw $0079"), 1)
            P.patch_sandbox_asm(sb)
            self.assertEqual((sb / "Dungeons/sky_pit_damage.asm").read_text(encoding="utf-8"), pit_txt)
            self.assertIn("dw $0090, $0091, $0092, $0093, $0094, $0095, $00A0, $00B0, $00A7, $00A6, $0096, $00F7, $012E, $013B, $013F", pit_txt)

    def test_legacy_nine_sky_rooms_shrink_once_with_their_tail_guards(self):
        with tempfile.TemporaryDirectory(prefix="oos-d8-p2-test-") as td:
            sb = Path(td)
            (sb / "Dungeons").mkdir()
            shutil.copyfile(ROOT / "Dungeons/sky_room_sky.asm", sb / "Dungeons/sky_room_sky.asm")
            path = sb / "Dungeons/sky_pit_damage.asm"
            # Self-contained pre-Phase-3 legacy table fixture (nine sky rooms,
            # shrinkable (71+0) word formula, and explicit tail read4 guards).
            legacy = (
                "if !ENABLE_D5_GLACIA_CHUTES == 1\n"
                "  !PIT_DAMAGE_EXT_WORDS = 74\n"
                "else\n"
                "  !PIT_DAMAGE_EXT_WORDS = (71+0)\n"
                "endif\n"
                "if !ENABLE_D5_GLACIA_CHUTES == 1\n"
                "  org $33F860 ; @hook module=Dungeons kind=data protected_size=148 name=RoomsWithPitDamageExt\n"
                "  assert read4($33F860) == 0 && read4($33F8EE) == 0\n"
                "else\n"
                "  org $33F860 ; @hook module=Dungeons kind=data protected_size=142 name=RoomsWithPitDamageExt\n"
                "  assert read4($33F860) == 0 && read4($33F8E2) == 0 && read4($33F8E6) == 0 && read4($33F8EA) == 0\n"
                "endif\n"
                "RoomsWithPitDamage_Ext:\n"
                "  dw $0090, $0091, $0092, $0093, $0094, $0095, $00A0, $00B0, $00A7\n"
                "RoomsWithPitDamage_Ext_end:\n"
            )
            path.write_text(legacy, encoding="utf-8")
            P.patch_sandbox_asm(sb)
            result = path.read_text(encoding="utf-8")
            self.assertIn("!PIT_DAMAGE_EXT_WORDS = (70+0)", result)
            self.assertIn("protected_size=140 name=RoomsWithPitDamageExt", result)
            self.assertIn("protected_size=146 name=RoomsWithPitDamageExt", result)
            self.assertIn("read4($33F8E0) == 0 && read4($33F8E4) == 0 && read4($33F8E8) == 0", result)
            P.patch_sandbox_asm(sb)
            self.assertEqual(path.read_text(encoding="utf-8"), result)

    def test_room_96_somaria_socket_marker_and_clearance(self):
        objs, _doors = P.build_room_96_objects()
        decoded = [P.decode_any(rec) for rec in objs]
        self.assertIn((0xFD0, 7, 54, 0), decoded)
        braziers = [(x, y) for oid, x, y, _ in decoded if oid == 0x120]
        self.assertEqual(len(braziers), 4)
        for bx, by in braziers:
            brazier_tiles = {(bx + dx, by + dy) for dx in (0, 1) for dy in (0, 1)}
            socket_box = {(tx, ty) for tx in range(6, 10) for ty in range(53, 57)}
            self.assertEqual(
                brazier_tiles & socket_box,
                set(),
                f"Brazier at ({bx},{by}) overlaps Boss $C3 Somaria socket zone {sorted(brazier_tiles & socket_box)}",
            )

        wiped = set()
        for oid, x, y, sz in decoded:
            if oid == 0xC2:
                w = ((sz >> 2) + 1) * 4
                h = ((sz & 3) + 1) * 4
                wiped |= {(x + dx, y + dy) for dx in range(w) for dy in range(h)}
            elif oid == 0xC3:
                w = ((sz >> 2) + 1) * 3
                h = ((sz & 3) + 1) * 3
                wiped |= {(x + dx, y + dy) for dx in range(w) for dy in range(h)}
        expected_wiped = (
            {(x, y) for x in range(32) for y in range(32, 64)}
            - ({(x, y) for x in range(6, 26) for y in range(40, 58)} | {(x, y) for x in range(12, 20) for y in range(58, 64)})
        )
        self.assertEqual(wiped, expected_wiped)

    def test_live_rom_lock_guard_refuses_when_editor_lock_exists(self):
        with tempfile.TemporaryDirectory(prefix="oos-d8-lock-test-") as td:
            root = Path(td)
            proj = root / "Sample.yazeproj"
            proj.mkdir()
            rom = proj / "rom"
            rom.write_bytes(b"\x00" * 16)
            lock = root / ".rom-editor.lock"
            lock.write_text("{\"pid\": 123}\n", encoding="utf-8")
            with self.assertRaises(P.SafetyError):
                P.assert_no_editor_lock(rom)
            lock.unlink()
            P.assert_no_editor_lock(rom)


class D8FracturedSpirePolishTests(unittest.TestCase):
    SCRATCH_BASE_ROM = Path(
        "/Users/scawful/src/hobby/oracle-of-secrets-scratch/d8-fractured-spire-20261124/yazeproj_copy/rom"
    )

    @staticmethod
    def _import_polish():
        import sys

        pdir = str(ROOT / "Scripts" / "Proposals")
        if pdir not in sys.path:
            sys.path.insert(0, pdir)
        import stage_d8_fractured_spire_polish as polish

        return polish

    def test_refuses_live_yazeproj_and_shared_roms_targets(self):
        polish = self._import_polish()

        for bad in (
            Path("/Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/rom"),
            ROOT / "Roms" / "oos168.sfc",
        ):
            with self.subTest(bad=bad):
                with self.assertRaises(polish.SafetyError):
                    polish.assert_safe_rom_path(bad)
                rc = polish.main(["--rom", str(bad), "--mode", "apply"])
                self.assertEqual(rc, 3)

    def test_spriteset_compatibility_and_protected_ranges(self):
        polish = self._import_polish()

        if not self.SCRATCH_BASE_ROM.is_file():
            self.skipTest("Scratch baseline ROM unavailable in this environment")
        rom = self.SCRATCH_BASE_ROM.read_bytes()
        for rid, expected_spr in ((0x91, 0x0A), (0xA0, 0x24), (0xB0, 0x24)):
            hpc = polish.read_room_header_pc(rom, rid)
            self.assertEqual(rom[hpc + 3], expected_spr, f"Unexpected spriteset on 0x{rid:02X}")

        def spriteset_sheets(spr_id: int) -> set[int]:
            base = 0x005B57 + (0x40 + spr_id) * 4
            return set(rom[base : base + 4])

        self.assertIn(0x2F, spriteset_sheets(0x0A))  # Beamos ($61)
        sheets_24 = spriteset_sheets(0x24)
        self.assertIn(0x1F, sheets_24)
        self.assertIn(0x0D, sheets_24)  # Wizzrobe ($9B) & Stalfos ($A7)
        self.assertIn(0x29, sheets_24)

    def test_apply_and_exact_sha256_revert_on_temp_copy(self):
        import hashlib
        import shutil
        import tempfile

        polish = self._import_polish()

        if not self.SCRATCH_BASE_ROM.is_file():
            self.skipTest("Scratch baseline ROM unavailable in this environment")
        with tempfile.TemporaryDirectory(prefix="d8-polish-unit-") as td:
            tmp = Path(td)
            rom_copy = tmp / "work.sfc"
            rollback = tmp / "work.rollback.json"
            shutil.copy2(self.SCRATCH_BASE_ROM, rom_copy)
            pre = hashlib.sha256(rom_copy.read_bytes()).hexdigest()
            z3ed = polish.swt.find_z3ed_bin(None)
            res = polish.apply_polish(rom_copy, rollback, z3ed, dry_run=False)
            self.assertEqual(res["status"], "applied")
            self.assertGreater(res["changed_bytes"], 0)
            post_bytes = rom_copy.read_bytes()
            base_bytes = self.SCRATCH_BASE_ROM.read_bytes()
            a0, a1 = polish.PROTECTED_BANK09_SPAN
            self.assertEqual(post_bytes[a0:a1], base_bytes[a0:a1])
            self.assertEqual(post_bytes[0x2EC000:0x2EE000], base_bytes[0x2EC000:0x2EE000])
            rev = polish.revert_polish(rom_copy, rollback)
            self.assertEqual(rev["restored_sha256"], pre)
            self.assertEqual(hashlib.sha256(rom_copy.read_bytes()).hexdigest(), pre)


if __name__ == "__main__":
    unittest.main()

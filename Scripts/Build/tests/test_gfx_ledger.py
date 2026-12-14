#!/usr/bin/env python3
"""Tests for gfx_ledger.py bank-overlap and sheet classification (no ROM needed)."""
import contextlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import gfx_ledger as g  # noqa: E402


class BankChecks(unittest.TestCase):
    def test_default_claims_do_not_overlap(self):
        self.assertEqual(g.overlap_conflicts(g.BANK_CLAIMS), [])

    def test_two_owners_on_one_bank_fail(self):
        claims = g.BANK_CLAIMS + [{"owner": "x", "lo": 0x23, "hi": 0x24, "sources": []}]
        self.assertEqual(len(g.overlap_conflicts(claims)), 1)

    def test_foreign_org_fails(self):
        out = g.source_conflicts(g.BANK_CLAIMS, [("Sprites/foo.asm", 3, 0x2A)])
        self.assertEqual(len(out), 1)
        self.assertEqual(g.source_conflicts(g.BANK_CLAIMS, [("Sprites/Bosses/ganondorf.asm", 3, 0x2A)]), [])

    def test_relocation_partition_guards_sheet_banks_and_oosg_tables(self):
        self.assertEqual(g.check_relocation_partition(g.REPO_ROOT), [])
        for bad in (
            [{"start": "0x478000", "end": "0x47FC00"}],
            [{"start": "0x448000", "end": "0x44E000"}],
            [{"start": "0x5D8000", "end": "0x5DA000"}],
            [{"start": "0x5DC000", "end": "0x5DE000"}],
            [{"start": "0x5DFA00", "end": "0x5DFD00"}],
            [{"start": "0x628000", "end": "0x62C000"}],
        ):
            errs = g.check_relocation_partition(g.REPO_ROOT, allocation_regions=bad)
            self.assertTrue(errs, f"expected relocation overlap error for {bad}")

    def test_bank43_partition_and_sheet_overrides_overflow_guard(self):
        self.assertEqual(
            g.source_conflicts(g.BANK_CLAIMS, [("Core/Generated/source_sprite_sheets/sheet_overrides.asm", 154, 0x43)]),
            [],
        )
        self.assertEqual(g.check_bank43_partition(g.REPO_ROOT), [])
        syrup = "Sprites/NPCs/syrup_hut.asm"
        self.assertEqual(g.source_conflicts(g.BANK_CLAIMS, [(syrup, 1, 0x43)]), [])
        self.assertTrue(g.check_bank43_partition(g.REPO_ROOT, [(syrup, 1, 0x43DFFF)]))
        bad_menu = g.check_bank43_partition(
            g.REPO_ROOT,
            bank43_entries=[("Core/Generated/menu_icons/menu_icon_overrides.asm", 10, 0x43A000)],
        )
        self.assertTrue(bad_menu, "menu_icon_overrides.asm crossing into $43A000 must fail")
        bad_sheet = g.check_bank43_partition(
            g.REPO_ROOT,
            bank43_entries=[("Core/Generated/source_sprite_sheets/sheet_overrides.asm", 154, 0x439000)],
        )
        self.assertTrue(bad_sheet, "sheet_overrides.asm below $43A000 must fail")


class Classify(unittest.TestCase):
    def test_off_limits_beats_owner(self):
        self.assertEqual(g.classify(0x7B, {}, "someone", 0)[0], "OFF-LIMITS")
        self.assertEqual(g.classify(0xD9, {}, None, 0)[0], "OFF-LIMITS")
        self.assertEqual(g.classify(0xDA, {}, None, 0)[0], "OFF-LIMITS")

    def test_free_and_check(self):
        self.assertEqual(g.classify(0x5E, {}, None, 0)[0], "FREE-ID")
        self.assertEqual(g.classify(0x5E, {}, None, 3)[0], "CHECK")
        self.assertEqual(g.classify(0x63, {}, "PR", 9)[0], "CLAIMED")


def find_rom(name="oos168x.sfc"):
    """Roms/ is untracked; in a worktree it lives in the main checkout."""
    roots = [g.REPO_ROOT]
    proc = subprocess.run(["git", "-C", str(g.REPO_ROOT), "rev-parse", "--git-common-dir"],
                          capture_output=True, text=True)
    if proc.returncode == 0:
        common = Path(proc.stdout.strip())
        roots.append((common if common.is_absolute() else g.REPO_ROOT / common).resolve().parent)
    for root in roots:
        if (root / "Roms" / name).is_file():
            return root / "Roms" / name
    return None


JUNGLE = [0xA6, 0xA7, 0xAE, 0xAF]


class TailMaps(unittest.TestCase):
    def inv(self, tail):
        return {"overworld_areas": {}, "main_blocksets": {}, "room_blocksets": {},
                "spritesets": {"5": [1, 2, 3, 4]}, "tail_areas": tail,
                "sheets": [{"hex": "0x6C", "usage": {"ow_areas_static": []}}]}

    def test_tail_area_rows_count_as_users(self):
        row = {"static_graphics": [0x69, 0x3B, 0x3C, 0x6C, 0x6D, 0x6E, 0x96, 0x5B],
               "sprite_graphics": [5, 5, 0]}
        inv = self.inv({str(a): row for a in JUNGLE})
        L = g.build_loaders(inv)
        self.assertEqual(L[0x6C]["area"], {3: JUNGLE})
        self.assertEqual(L[0x6D]["area"], {4: JUNGLE})
        self.assertEqual(L[0x74]["area_spriteset"][0], [a for a in JUNGLE for _ in range(2)])
        # z3ed does not list tail maps, so they are not a cross-check mismatch.
        self.assertEqual(g.check_inventory_usage(inv, L), [])
        # An empty stub with tail users is no longer reported as a free id.
        n = sum(len(v) for kinds in L[0x6C].values() for v in kinds.values())
        self.assertEqual(g.classify(0x6C, {}, None, n)[0], "CHECK")

    def test_inventory_without_tail_areas_still_builds(self):
        inv = self.inv({})
        del inv["tail_areas"]
        L = g.build_loaders(inv)
        self.assertFalse(any({"area", "area_spriteset"} & set(kinds) for kinds in L.values()))

    def test_real_rom_jungle_maps_load_6c_6d(self):
        rom = find_rom()
        if rom is None:
            self.skipTest("Roms/oos168x.sfc not present")
        before = g.sha256(rom)
        tail = g.read_tail_areas(rom.read_bytes())  # read-only
        self.assertEqual(sorted(tail), list(range(0xA0, 0xC0)))
        loaded = self.inv({str(a): v for a, v in tail.items()})
        L = g.build_loaders(loaded)
        users = {}
        for sheet in (0x6C, 0x6D):
            users[sheet] = sorted({a for ids in L[sheet]["area"].values() for a in ids})
            self.assertTrue(users[sheet], f"sheet ${sheet:02X} has no tail users")
            self.assertTrue(set(users[sheet]) <= set(tail), f"sheet ${sheet:02X}")
        # The pair shares one tail-map set. Membership comes from the ROM tables,
        # not a second hardcoded map list.
        self.assertEqual(users[0x6C], users[0x6D])
        for area in users[0x6C]:
            static = tail[area]["static_graphics"]
            self.assertIn(0x6C, static)
            self.assertIn(0x6D, static)
        self.assertEqual(g.sha256(rom), before)


class GitScan(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.repo = Path(temp.name)
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)
        patcher = mock.patch.object(g, "REPO_ROOT", self.repo)
        patcher.start()
        self.addCleanup(patcher.stop)

    def track_asm(self, text):
        path = self.repo / "Sprites" / "foreign.asm"
        path.parent.mkdir(exist_ok=True)
        path.write_text(text)
        subprocess.run(["git", "-C", str(self.repo), "add", str(path)], check=True)

    def test_foreign_writers_in_collision_and_overworld_banks_fail(self):
        self.track_asm("org $258000\ndb $01\norg $288000\ndb $02\n")
        self.assertEqual(g.scan_orgs(None), [
            ("Sprites/foreign.asm", 1, 0x25),
            ("Sprites/foreign.asm", 3, 0x28),
        ])
        self.assertEqual(len(g.check_banks(g.BANK_CLAIMS, None)), 2)

    def test_invalid_ref_exits_nonzero_without_pass(self):
        self.track_asm("org $238000\n")
        stdout, stderr = io.StringIO(), io.StringIO()
        with mock.patch.object(sys, "argv", [
            "gfx_ledger.py", "--check-banks-only", "--ref", "nonexistent-ref",
        ]), contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            self.assertEqual(g.main(), 2)
        self.assertNotIn("PASS", stdout.getvalue())
        self.assertIn("git grep failed", stderr.getvalue())

    def test_successful_search_without_matches_passes(self):
        self.track_asm("org $018000\n")
        self.assertEqual(g.check_banks(g.BANK_CLAIMS, None), [])


class AsmAndJsonLoaders(unittest.TestCase):
    def test_scan_asm_catches_lastsprset_aa3_and_kits(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "Sprites").mkdir()
            (root / "Sprites" / "maple.asm").write_text(
                "LDA.b #$55 : STA.l LASTSPRSET3\nLDA.b #$42 : STA.l LASTSPRSET1\n"
            )
            (root / "Sprites" / "owl.asm").write_text(
                "LDA.w $0AA3 : CMP.b #$05 : BEQ .ok\n"
            )
            (root / "Dungeons").mkdir()
            (root / "Dungeons" / "kits.asm").write_text(
                "org $00DDF7\n  db $FD, read1($00DDC4), read1($00DDC5), $F4\npullpc\n"
            )
            (root / "Dungeons" / "sky_tower_graphics.asm").write_text(
                "org $00E0B3\n  db $E8\npullpc\n"
            )
            (root / "Data" / "graphics").mkdir(parents=True)
            (root / "Data" / "graphics" / "source_sprite_sheets.json").write_text(json.dumps({
                "sheets": [
                    {"sprite_sheet": "0x64", "source": "spr64.png"},
                    {"global_sheet": "0xE7", "source": "refuge.txt", "worlds": [2, 3]},
                ]
            }))
            inv = {
                "overworld_areas": {},
                "main_blocksets": {},
                "room_blocksets": {},
                "spritesets": {"5": [1, 2, 3, 4]},
                "sheets": [
                    {"hex": "0x5E", "kind": "3bpp", "pc": "0x000000", "unreferenced": True, "usage": {}},
                    {"hex": "0xD6", "kind": "3bpp", "pc": "0x000000", "unreferenced": True, "usage": {}},
                ],
            }
            L = g.build_loaders(inv, repo_root=root, include_code_refs=True)
            # LASTSPRSET3 #$55 -> 0x55 + 0x73 = 0xC8; LASTSPRSET1 #$42 -> 0xB5
            self.assertIn(3, L[0xC8]["asm_code"])
            self.assertIn(1, L[0xB5]["asm_code"])
            # $0AA3 == #$05 -> spriteset [1,2,3,4] -> 0x74..0x77
            self.assertIn(0, L[0x74]["asm_code"])
            # Kit blockset -> $FD, $F4; main blockset $00E0B3 -> $E8
            self.assertIn(0, L[0xFD]["asm_code"])
            self.assertIn(3, L[0xF4]["asm_code"])
            self.assertIn(0, L[0xE8]["asm_code"])
            # JSON specs -> 0x64+0x73 = 0xD7 (Impa follower), 0xE7 (refuge)
            self.assertIn(0, L[0xD7]["json_spec"])
            self.assertIn(0, L[0xE7]["json_spec"])
            # Fixed follower loader -> 0xCB, 0xD7, 0xD9
            self.assertIn(0, L[0xCB]["asm_code"])
            self.assertIn(0, L[0xD9]["asm_code"])
            rows = g.build_rows(inv, {}, repo_root=root)
            by_sid = {r["sheet"]: r for r in rows}
            self.assertEqual(by_sid[0xE7]["status"], "IN-USE")
            self.assertEqual(by_sid[0xFD]["status"], "IN-USE")
            self.assertEqual(by_sid[0xE8]["status"], "IN-USE")
            self.assertEqual(by_sid[0xD6]["status"], "FREE-ID")
            self.assertIn("reclaimed", by_sid[0xD6]["reason"])
            self.assertEqual(g.classify(0xD6, {}, None, 1)[0], "CHECK")

    def test_scan_window_claims_rejects_duplicate_and_checks_real_repo(self):
        claims, errs = g.scan_window_claims(g.REPO_ROOT)
        self.assertEqual(errs, [], f"Repo window claim errors: {errs}")
        self.assertIn(0xE8, claims[3])
        self.assertIn(0xE3, claims[0])
        self.assertIn(0xF7, claims[1])
        self.assertIn(0xEB, claims[2])
        # W2 has no free slot: $F2 is Goron Coast (unflagged, 6f1464e9c); $ED/$FA/$FB
        # are ENABLE_MINISH_WORLD_CONTENT-flagged rows over live Sky $94 / Dragon Ship
        # $AD/$B5; $FC stays omitted from W2 JSON (Seashore base ROM) while claimed in
        # W0/W3/W4.
        self.assertIn(0xF2, claims[2])
        self.assertEqual([c["flag"] for c in claims[2][0xF2]], [""])
        self.assertIn(0xED, claims[2])
        self.assertEqual([c["flag"] for c in claims[2][0xED]], ["ENABLE_MINISH_WORLD_CONTENT"])
        self.assertIn(0xFC, claims[0])
        self.assertIn(0xFC, claims[4])
        self.assertNotIn(0xFC, claims[2])

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "Data" / "graphics").mkdir(parents=True)
            (root / "Data" / "graphics" / "source_sprite_sheets.json").write_text(json.dumps({
                "sheets": [
                    {"global_sheet": "0xE7", "source": "a.txt", "worlds": [2, 3]},
                    {"global_sheet": "0xE7", "source": "b.txt", "worlds": [3]},
                ]
            }))
            _, bad_errs = g.scan_window_claims(root)
            self.assertTrue(any("conflicting claims" in e for e in bad_errs), bad_errs)

    def test_scan_window_claims_validates_flagged_entries_regardless_of_flag_value(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "Config").mkdir(parents=True)
            (root / "Config" / "feature_flags.asm").write_text("!ENABLE_MINISH_WORLD_CONTENT = 0\n")
            (root / "Data" / "graphics").mkdir(parents=True)
            spec_path = root / "Data" / "graphics" / "source_sprite_sheets.json"
            # Control: one default + one flagged entry on the same slot is allowed.
            spec_path.write_text(json.dumps({
                "sheets": [
                    {"global_sheet": "0xE8", "source": "default.txt", "worlds": [3]},
                    {"global_sheet": "0xE8", "source": "flagged.txt", "worlds": [3],
                     "flag": "ENABLE_MINISH_WORLD_CONTENT"},
                ]
            }))
            claims, errs = g.scan_window_claims(root)
            self.assertEqual(errs, [])
            self.assertEqual([c["flag"] for c in claims[3][0xE8]], ["", "ENABLE_MINISH_WORLD_CONTENT"])
            # Duplicate identical flag still fails even when that flag is 0.
            spec_path.write_text(json.dumps({
                "sheets": [
                    {"global_sheet": "0xED", "source": "a.txt", "worlds": [2],
                     "flag": "ENABLE_MINISH_WORLD_CONTENT"},
                    {"global_sheet": "0xED", "source": "b.txt", "worlds": [2],
                     "flag": "ENABLE_MINISH_WORLD_CONTENT"},
                ]
            }))
            _, dup_errs = g.scan_window_claims(root)
            self.assertTrue(any("conflicting claims" in e for e in dup_errs), dup_errs)

    def test_read_oosg_window_ptrs_validates_and_fails_closed(self):
        rom = bytearray(0x400000)
        # Absent OOSG magic -> empty dict
        self.assertEqual(g.read_oosg_window_ptrs(rom), {})
        # Seed minimal valid OOSG header pointing to $5DFC00
        hdr = 0x07FED0
        rom[hdr:hdr + 4] = b"OOSG"
        rom[hdr + 4:hdr + 6] = (1).to_bytes(2, "little")
        rom[hdr + 6] = 0xDF
        rom[hdr + 7] = 32
        rom[hdr + 8] = 4
        rom[hdr + 10:hdr + 12] = (128).to_bytes(2, "little")
        rom[hdr + 12:hdr + 15] = bytes((0x00, 0xFC, 0x5D))
        tbl_pc = 0x2EFC00
        idx = 2 * 32 + (0xFA - 0xDF)
        rom[tbl_pc + idx] = 0xA3
        rom[tbl_pc + 128 + idx] = 0xF2
        rom[tbl_pc + 256 + idx] = 0xA2
        ptrs = g.read_oosg_window_ptrs(rom)
        self.assertEqual(ptrs[2][0xFA], 0x11F2A2)
        # Corrupt stride -> fail closed
        rom[hdr + 10] = 64
        with self.assertRaises(ValueError):
            g.read_oosg_window_ptrs(rom)



class Z3edSelection(unittest.TestCase):
    """gfx-sheet-inventory must use the build's z3ed, not whatever is first on PATH."""

    def test_explicit_override_wins_over_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            chosen = Path(tmp) / "chosen" / "z3ed"
            decoy = Path(tmp) / "decoy" / "z3ed"
            for exe in (chosen, decoy):
                exe.parent.mkdir()
                exe.write_text("#!/bin/sh\nexit 0\n")
                exe.chmod(0o755)
            env = {"OOS_Z3ED_BIN": str(chosen), "PATH": f"{decoy.parent}:/usr/bin:/bin"}
            with mock.patch.dict("os.environ", env):
                self.assertEqual(g.find_z3ed(), chosen.resolve())

    def test_inventory_invokes_the_resolved_binary(self):
        with tempfile.TemporaryDirectory() as tmp:
            rom = Path(tmp) / "rom.sfc"
            rom.write_bytes(b"\0" * 16)
            calls = []

            def fake_run(cmd, **_kw):
                calls.append(cmd)
                out = Path(cmd[cmd.index("--out") + 1])
                out.write_text(json.dumps({"areas": []}))
                return subprocess.CompletedProcess(cmd, 0, "", "")

            with mock.patch.object(g.subprocess, "run", side_effect=fake_run), \
                    mock.patch.object(g, "add_tail_areas"):
                g.run_inventory(rom, z3ed=Path("/opt/chosen/z3ed"))
            self.assertEqual(calls[0][0], "/opt/chosen/z3ed")

    def test_no_bare_z3ed_invocation(self):
        source = Path(g.__file__).read_text(encoding="utf-8")
        self.assertNotIn('["z3ed",', source)


if __name__ == "__main__":
    unittest.main()

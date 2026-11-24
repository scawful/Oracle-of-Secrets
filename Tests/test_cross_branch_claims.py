#!/usr/bin/env python3
"""Unit and end-to-end git tests for Scripts/Build/check_cross_branch_claims.py (J3 Conflict Radar).

Tests synthetic collisions and clean cases across ALL 8 multi-agent surfaces:
  1. SRAM $7EFxxx definitions + bitmasks
  2. WRAM $7E/$7F definitions vs Config/allocation_ownership.json
  3. Expanded ROM Bank org $XXYYYY spans ($20..$7F), FastROM mirrors, protected banks, tight-bank warnings
  4. OOSG $DF-$FE per-world sheet claims
  5. 2bpp Menu/HUD tile IDs (menu_icons.json, PROTECTED_TILES, dynamic NMI VRAM $7000..$7BFF)
  6. Bank $45 extended palettes & Tile16 IDs (incl. exact c1eb062c/d5648367 vs Sky regression)
  7. Expanded Message IDs (message_registry.json + ASM constants)
  8. OW Map & UW Room stager targets (Scripts/Proposals/*.py)
Plus real temporary `git init` CLI tests for --auto-active, --include-dirty-worktrees,
--json, --markdown, and fail-closed --check exit status.
"""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_BUILD = REPO_ROOT / "Scripts" / "Build"
if str(SCRIPTS_BUILD) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_BUILD))

import check_cross_branch_claims as cbc  # noqa: E402


def _claims_from_files(files: dict[str, str]) -> list[cbc.Claim]:
    out: list[cbc.Claim] = []
    for rel, txt in files.items():
        out.extend(cbc.extract_all_claims_for_file(rel, txt))
    return out


class TestCrossBranchClaimsSurfaces(unittest.TestCase):
    # ------------------------------------------------------------------
    # Surface 1: SRAM $7EFxxx definitions + bitmasks
    # ------------------------------------------------------------------
    def test_01_sram_address_and_bitmask_collisions_vs_clean(self) -> None:
        base = _claims_from_files({
            "Core/sram.asm": (
                "; SideQuestProgress2 Bits ($7EF3D8)\n"
                "!SideQuest2_RanchGirl = $01 ; bit 0\n"
                "SideQuestProgress2 = $7EF3D8\n"
            ),
        })
        # Collision: two branches take same $7EF3C3 under different names, AND both claim bit 2 ($04) on $7EF3D8
        br_a = _claims_from_files({
            "Core/sram.asm": (
                "; SideQuestProgress2 Bits ($7EF3D8)\n"
                "!SideQuest2_WindBell = $04 ; bit 2\n"
                "SlingshotBowFlags = $7EF3C3\n"
            ),
        })
        br_b = _claims_from_files({
            "Core/sram.asm": (
                "; SideQuestProgress2 Bits ($7EF3D8)\n"
                "!SideQuest2_JournalSeen = $04 ; bit 2\n"
                "JournalSavedFlags = $7EF3C3\n"
            ),
        })
        findings = cbc.analyze_claims("master", base, {"branch-a": br_a, "branch-b": br_b})
        hard_res = {f.resource for f in findings if f.severity == "HARD" and f.surface == "sram"}
        self.assertIn("sram:$7EF3C3", hard_res)
        self.assertIn("sram_bit:$7EF3D8:bit2", hard_res)

        # Clean: disjoint addresses & disjoint bits, plus shared identical symbol
        br_c = _claims_from_files({
            "Core/sram.asm": (
                "; SideQuestProgress2 Bits ($7EF3D8)\n"
                "!SideQuest2_CleanBit3 = $08 ; bit 3\n"
                "SongBits = $7EF3B1\n"
            ),
        })
        br_d = _claims_from_files({
            "Core/sram.asm": (
                "; SideQuestProgress2 Bits ($7EF3D8)\n"
                "!SideQuest2_CleanBit4 = $10 ; bit 4\n"
                "SlingshotBowFlags = $7EF3C3\n"
            ),
        })
        clean = cbc.analyze_claims("master", base, {"branch-c": br_c, "branch-d": br_d})
        self.assertEqual([f for f in clean if f.severity == "HARD"], [])

    # ------------------------------------------------------------------
    # Surface 2: WRAM $7E/$7F vs Config/allocation_ownership.json
    # ------------------------------------------------------------------
    def test_02_wram_cross_branch_and_ledger_collisions_vs_clean(self) -> None:
        ledger_json = json.dumps({
            "schema_version": 1,
            "claims": [
                {
                    "id": "existing_wram",
                    "owner": "Existing feature",
                    "space": "wram",
                    "base": 0x7EC9DD,
                    "size": 3,
                    "binding": {"symbol": "Ocarina_Cooldown"},
                    "aliases": ["Ocarina_State"],
                }
            ],
        })
        base = _claims_from_files({"Config/allocation_ownership.json": ledger_json})

        # Collision 1: branch A overlaps ledger $7EC9DD..$7EC9DF with different name
        # Collision 2: branch A and branch B both claim $7EC9E1 under different names
        br_a = _claims_from_files({
            "Items/foo.asm": (
                "Foo_OverlapLedger = $7EC9DE\n"
                "Foo_SharedSlot    = $7EC9E1\n"
            ),
        })
        br_b = _claims_from_files({
            "Menu/bar.asm": "Journal_Tab = $7EC9E1\n",
        })
        findings = cbc.analyze_claims("master", base, {"branch-a": br_a, "branch-b": br_b})
        hard_res = {f.resource for f in findings if f.severity == "HARD" and f.surface == "wram"}
        self.assertIn("wram:$7EC9DE", hard_res)
        self.assertIn("wram:$7EC9E1", hard_res)

        # Clean: disjoint WRAM + matching alias
        br_clean_a = _claims_from_files({"Items/ocarina.asm": "Ocarina_Cooldown = $7EC9DD\n"})
        br_clean_b = _claims_from_files({"Menu/journal.asm": "Journal_Tab = $7EC9E1\n"})
        clean = cbc.analyze_claims("master", base, {"a": br_clean_a, "b": br_clean_b})
        self.assertEqual([f for f in clean if f.severity == "HARD"], [])

    # ------------------------------------------------------------------
    # Surface 3: Expanded ROM Bank org $XXYYYY spans & tight banks
    # ------------------------------------------------------------------
    def test_03_rom_bank_overlap_fastrom_mirror_protected_and_tight_warn(self) -> None:
        # Cross-branch overlap between $6E:8000 and FastROM mirror $EE:8040, plus protected Bank $63 & Bank $5D Graveyard
        br_a = _claims_from_files({
            "Items/alpha.asm": (
                "org $6E8000\n"
                "  fill $200\n"
                "assert pc() <= $6E8400\n"
            ),
            "Overworld/bad_graveyard.asm": (
                "org $5DC000\n"
                "  fill $100\n"
                "assert pc() <= $5DC200\n"
            ),
        })
        br_b = _claims_from_files({
            "Items/beta.asm": (
                "org $EE8040\n"
                "  fill $100\n"
                "assert pc() <= $EE8200\n"
            ),
            "Items/tight_bank2b.asm": (
                "org $2BFE00\n"
                "  NOP\n"
                "assert pc() <= $2BFE10\n"
            ),
        })
        findings = cbc.analyze_claims("master", [], {"a": br_a, "b": br_b})
        hard = [f for f in findings if f.severity == "HARD" and f.surface == "rom_bank"]
        warn = [f for f in findings if f.severity == "WARN" and f.surface == "rom_bank"]
        self.assertTrue(any("Bank $6E" in f.reason for f in hard), hard)
        self.assertTrue(any("Graveyard" in f.reason for f in hard), hard)
        self.assertTrue(any(f.resource == "bank:$2B" for f in warn), warn)

        # Clean disjoint spans in free banks $6F and $70
        ca = _claims_from_files({"Items/a.asm": "org $6F8000\n  NOP\nassert pc() <= $6F8100\n"})
        cb = _claims_from_files({"Items/b.asm": "org $708000\n  NOP\nassert pc() <= $708100\n"})
        clean = cbc.analyze_claims("master", [], {"a": ca, "b": cb})
        self.assertEqual(clean, [])

    # ------------------------------------------------------------------
    # Surface 4: OOSG $DF-$FE per-world sheet claims
    # ------------------------------------------------------------------
    def test_04_oosg_per_world_sheet_collision_vs_disjoint_worlds(self) -> None:
        def make_spec(sheets: list[dict]) -> str:
            return json.dumps({"schema_version": 2, "sheets": sheets})

        br_a = _claims_from_files({
            "Data/graphics/source_sprite_sheets.json": make_spec([
                {"global_sheet": "0xE8", "source": "korok/gE8.txt", "decoded_sha256": "aaaa", "worlds": [2]},
            ]),
        })
        br_b = _claims_from_files({
            "Data/graphics/source_sprite_sheets.json": make_spec([
                {"global_sheet": "0xE8", "source": "other/gE8.txt", "decoded_sha256": "bbbb", "worlds": [2]},
            ]),
        })
        findings = cbc.analyze_claims("master", [], {"a": br_a, "b": br_b})
        hard = [f for f in findings if f.severity == "HARD" and f.surface == "oosg_sheet"]
        self.assertEqual(len(hard), 1)
        self.assertEqual(hard[0].resource, "oosg:w2:0xE8")

        # Disjoint worlds (world 2 vs world 3) on same sheet $E8 => CLEAN!
        br_c = _claims_from_files({
            "Data/graphics/source_sprite_sheets.json": make_spec([
                {"global_sheet": "0xE8", "source": "dungeon/gE8.txt", "decoded_sha256": "cccc", "worlds": [3]},
            ]),
        })
        clean = cbc.analyze_claims("master", [], {"a": br_a, "c": br_c})
        self.assertEqual([f for f in clean if f.severity == "HARD"], [])

    # ------------------------------------------------------------------
    # Surface 5: 2bpp Menu/HUD tile IDs (menu_icons.json, PROTECTED_TILES, NMI DMA)
    # ------------------------------------------------------------------
    def test_05_menu_hud_tile_protected_and_dynamic_nmi_collision_vs_clean(self) -> None:
        base = _claims_from_files({
            "Scripts/Generate/menu_icon_overrides.py": (
                "PROTECTED_TILES = frozenset({\n"
                "    0x015, 0x132, 0x133, 0x13A, 0x142, 0x143,\n"
                "})\n"
            ),
            "Overworld/time_system.asm": (
                "  LDY.w #$7A10 : STY.w $2116 ; tiles $142/$143\n"
                "  LDY.w #$0020 : STY.w $4305\n"
            ),
        })
        # Bad branch places icon on $132 (LEVEL protected) and $143 (Epona carrot NMI slot!)
        br_bad = _claims_from_files({
            "Data/graphics/menu_icons.json": json.dumps({
                "icons": [{"name": "slingshot_old", "source": "s.2bpp", "tiles": ["0x132", "0x143"]}],
            }),
        })
        findings = cbc.analyze_claims("master", base, {"bad": br_bad})
        hard_res = {f.resource for f in findings if f.severity == "HARD" and f.surface == "menu_hud_tile"}
        self.assertIn("tile2bpp:0x132", hard_res)
        self.assertIn("tile2bpp:0x143", hard_res)

        # Clean disjoint pair: Slingshot ($125..$128) vs Journal NMI ($121/$122 via $7908)
        br_sling = _claims_from_files({
            "Data/graphics/menu_icons.json": json.dumps({
                "icons": [{"name": "slingshot", "source": "s.2bpp", "tiles": ["0x125", "0x126", "0x127", "0x128"]}],
            }),
        })
        br_journal = _claims_from_files({
            "Menu/menu_journal.asm": (
                "  LDY.w #$7908 : STY.w $2116 ; tiles $121/$122\n"
                "  LDY.w #$0020 : STY.w $4305\n"
            ),
        })
        clean = cbc.analyze_claims("master", base, {"sling": br_sling, "journal": br_journal})
        self.assertEqual([f for f in clean if f.severity == "HARD"], [])

    # ------------------------------------------------------------------
    # Surface 6: Bank $45 extended palettes & Tile16 IDs (c1eb062c + d5648367 vs Sky)
    # ------------------------------------------------------------------
    def test_06_bank45_palette_and_tile16_catches_c1eb062c_d5648367_vs_sky(self) -> None:
        sky_base = _claims_from_files({
            "Data/graphics/sky_overworld/sky_cloud_cliffs_catalog.json": json.dumps({
                "palette_sets": {
                    "0x15": {"aux1": "0x20", "aux2": "0x21", "anim": "0x0A"},
                },
                "map_bindings": {
                    "0x86": {"main_palette": "0x08", "palette_set": "0x15"},
                },
                "tiles": [
                    {"id": "0xF89", "name": "LOOMI_MUSH_CORAL_R3C0"},
                    {"id": "0xF8A", "name": "LOOMI_MUSH_CORAL_R3C1"},
                    {"id": "0x9D9", "name": "LOOMI_CLOVER_TL"},
                    {"id": "0x9DA", "name": "LOOMI_CLOVER_TR"},
                    {"id": "0x9DB", "name": "LOOMI_CLOVER_BL"},
                    {"id": "0x9DC", "name": "LOOMI_CLOVER_BR"},
                    {"id": "0x9DD", "name": "LOOMI_BLOSSOM_BUSH"},
                    {"id": "0x9DE", "name": "LOOMI_STEP_PATH"},
                ],
            }),
        })
        br_d5648367 = _claims_from_files({
            "Scripts/Generate/build_mt_crenel_ow_art.py": (
                "MT_CRENEL_MAIN_PAL_ID = 8\n"
                "MT_CRENEL_AUX1_PAL_ID = 32\n"
                "T16_LAVA_OTL = 0x0F89\n"
                "T16_LAVA_OTR = 0x0F8A\n"
                "def build_tile16_definitions(): return {}\n"
            ),
        })
        br_c1eb062c = _claims_from_files({
            "Scripts/Proposals/apply_lane_b_deku_swamp_20261121.py": (
                "NEW_TILE16_IDS = (0x09D9, 0x09DA, 0x09DB, 0x09DC, 0x09DD, 0x09DE)\n"
            ),
        })
        findings = cbc.analyze_claims(
            "master",
            sky_base,
            {"ss/goron-overworld-d5648367": br_d5648367, "lane-b-c1eb062c": br_c1eb062c},
        )
        hard_res = {f.resource for f in findings if f.severity == "HARD" and f.surface == "bank45_palette_tile16"}
        for expected in (
            "MainPal:0x08",
            "AuxPal:0x20",
            "Tile16:0x0F89",
            "Tile16:0x0F8A",
            "Tile16:0x09D9",
            "Tile16:0x09DA",
            "Tile16:0x09DB",
            "Tile16:0x09DC",
            "Tile16:0x09DD",
            "Tile16:0x09DE",
        ):
            self.assertIn(expected, hard_res, f"Failed to catch {expected} collision!")

        # Clean disjoint palette & Tile16s
        br_clean = _claims_from_files({
            "Scripts/Generate/build_korok_cove_kit.py": (
                "KOROK_MAIN_PAL_ID = 10\n"
                "KOROK_AUX1_PAL_ID = 36\n"
                "NEW_TILE16_IDS = (0x07B2, 0x07B4)\n"
            ),
        })
        clean = cbc.analyze_claims("master", sky_base, {"korok-clean": br_clean})
        self.assertEqual([f for f in clean if f.severity == "HARD"], [])

    # ------------------------------------------------------------------
    # Surface 7: Expanded Message IDs (Data/dialogue/message_registry.json)
    # ------------------------------------------------------------------
    def test_07_message_registry_and_asm_collisions_vs_clean(self) -> None:
        base = _claims_from_files({
            "Data/dialogue/message_registry.json": json.dumps({
                "next_append_id": "0x234",
                "ranges": [
                    {"start": "0x18D", "end": "0x1BB", "status": "occupied", "owner": "legacy-expanded"},
                    {"start": "0x1E4", "end": "0x1E4", "status": "occupied", "owner": "goron-elder"},
                ],
            }),
        })
        # Collision: both branches claim 0x234 and advance next_append_id concurrently; plus ASM reusing occupied 0x1E4
        br_a = _claims_from_files({
            "Data/dialogue/message_registry.json": json.dumps({
                "next_append_id": "0x235",
                "ranges": [{"start": "0x234", "end": "0x234", "status": "occupied", "owner": "slingshot"}],
            }),
            "Sprites/NPCs/g.asm": "!NewMsg_Conflict = $01E4\n",
        })
        br_b = _claims_from_files({
            "Data/dialogue/message_registry.json": json.dumps({
                "next_append_id": "0x236",
                "ranges": [{"start": "0x234", "end": "0x235", "status": "occupied", "owner": "ranch"}],
            }),
        })
        findings = cbc.analyze_claims("master", base, {"a": br_a, "b": br_b})
        hard_res = {f.resource for f in findings if f.severity == "HARD" and f.surface == "message_id"}
        self.assertIn("msg:0x234", hard_res)
        self.assertIn("message_registry:next_append_id", hard_res)
        self.assertIn("msg:0x1E4", hard_res)

        # Clean: ASM naming existing legacy-expanded slot 0x1A2 without mutating registry
        br_legacy_ref = _claims_from_files({"Sprites/NPCs/lib.asm": "!LibrarianMsg_Song = $01A2\n"})
        clean = cbc.analyze_claims("master", base, {"lib": br_legacy_ref})
        self.assertEqual([f for f in clean if f.severity == "HARD"], [])

    # ------------------------------------------------------------------
    # Surface 8: OW Map & UW Room stager targets (Scripts/Proposals/*.py)
    # ------------------------------------------------------------------
    def test_08_stager_target_shared_ow_map_and_uw_room_collisions_vs_clean(self) -> None:
        br_a = _claims_from_files({
            "Scripts/Proposals/stage_lane_a.py": (
                'EXPECTED_BASE_SHA256 = "969a5af7cc0d"\n'
                "TARGET_MAPS = (0x36, 0x37)\n"
                "TARGET_ROOMS = (0x093,)\n"
            ),
        })
        br_b = _claims_from_files({
            "Scripts/Proposals/stage_lane_b.py": (
                'EXPECTED_BASE_SHA256 = "7338991eab87"\n'
                "MOSAIC_STAGE_RULES = {\n"
                "    0x36: (0x08, 'north'),\n"
                "}\n"
                'PLAN = "Data/dungeons/d8_aether_spire/room_093.plan.json"\n'
            ),
        })
        findings = cbc.analyze_claims("master", [], {"a": br_a, "b": br_b})
        hard_res = {f.resource for f in findings if f.severity == "HARD" and f.surface == "stager_target"}
        self.assertIn("ow_map:0x36", hard_res)
        self.assertIn("uw_room:0x093", hard_res)
        self.assertTrue(any("base SHA mismatch" in f.reason for f in findings))

        # Clean disjoint maps & rooms
        br_c = _claims_from_files({
            "Scripts/Proposals/stage_lane_c.py": (
                "TARGET_MAPS = (0x81, 0x82)\n"
                "TARGET_ROOMS = (0x0F7,)\n"
            ),
        })
        clean = cbc.analyze_claims("master", [], {"a": br_a, "c": br_c})
        self.assertEqual([f for f in clean if f.severity == "HARD"], [])


class TestCrossBranchClaimsGitCLI(unittest.TestCase):
    def _git(self, cwd: Path, *args: str) -> str:
        res = subprocess.run(
            ["git", "-C", str(cwd), *args],
            capture_output=True,
            text=True,
            check=True,
        )
        return res.stdout

    def test_09_end_to_end_git_repo_branches_dirty_worktree_and_check_exit_codes(self) -> None:
        with tempfile.TemporaryDirectory(prefix="oos-radar-git-") as td:
            repo = Path(td) / "repo"
            wt_dir = Path(td) / "wt-dirty"
            repo.mkdir()
            self._git(repo, "init", "-b", "master")
            self._git(repo, "config", "user.name", "Test")
            self._git(repo, "config", "user.email", "test@example.com")

            (repo / "Core").mkdir(parents=True)
            (repo / "Core/sram.asm").write_text("GameState = $7EF3C5\n", encoding="utf-8")
            self._git(repo, "add", ".")
            self._git(repo, "commit", "-m", "base")

            # Branch 1: sky-swarm/lane-a claims $7EF3C3
            self._git(repo, "checkout", "-b", "sky-swarm/lane-a")
            (repo / "Core/sram.asm").write_text("GameState = $7EF3C5\nSlingshotFlags = $7EF3C3\n", encoding="utf-8")
            self._git(repo, "add", ".")
            self._git(repo, "commit", "-m", "lane a")

            # Branch 2: sky-swarm/lane-b claims disjoint $7EF3B1 (clean!)
            self._git(repo, "checkout", "master")
            self._git(repo, "checkout", "-b", "sky-swarm/lane-b")
            (repo / "Core/sram.asm").write_text("GameState = $7EF3C5\nSongBits = $7EF3B1\n", encoding="utf-8")
            self._git(repo, "add", ".")
            self._git(repo, "commit", "-m", "lane b")

            self._git(repo, "checkout", "master")

            json_clean = Path(td) / "clean.json"
            md_clean = Path(td) / "clean.md"
            rc_clean = cbc.main([
                "--root", str(repo),
                "--base", "master",
                "--auto-active",
                "--json", str(json_clean),
                "--markdown", str(md_clean),
                "--check",
            ])
            self.assertEqual(rc_clean, 0)
            rep_clean = json.loads(json_clean.read_text(encoding="utf-8"))
            self.assertEqual(rep_clean["summary"]["hard_collisions"], 0)
            self.assertIn("Hard Collisions (0)", md_clean.read_text(encoding="utf-8"))

            # Add dirty worktree on sky-swarm/lane-c colliding with lane-a on $7EF3C3!
            self._git(repo, "worktree", "add", "-b", "sky-swarm/lane-c", str(wt_dir), "master")
            (wt_dir / "Core/sram.asm").write_text("GameState = $7EF3C5\nDirtyCollision = $7EF3C3\n", encoding="utf-8")

            json_dirty = Path(td) / "dirty.json"
            md_dirty = Path(td) / "dirty.md"
            rc_dirty = cbc.main([
                "--root", str(repo),
                "--base", "master",
                "--auto-active",
                "--include-dirty-worktrees",
                "--json", str(json_dirty),
                "--markdown", str(md_dirty),
                "--check",
            ])
            self.assertEqual(rc_dirty, 1)
            rep_dirty = json.loads(json_dirty.read_text(encoding="utf-8"))
            self.assertGreaterEqual(rep_dirty["summary"]["hard_collisions"], 1)
            self.assertTrue(
                any(f["resource"] == "sram:$7EF3C3" and "[dirty]" in (f["branch_a"] + (f.get("branch_b") or ""))
                    for f in rep_dirty["findings"]),
                rep_dirty["findings"],
            )
            self.assertIn("sram:$7EF3C3", md_dirty.read_text(encoding="utf-8"))

    def test_10_resource_claims_json_reservations(self) -> None:
        claims_doc = json.dumps({
            "schema_version": 1,
            "claims": [
                {
                    "id": "w2-e3",
                    "surface": "oosg_sheet",
                    "resource": "oosg:w2:0xE3",
                    "owner": "claude/pass5-compose-20261122",
                    "allowed_branches": ["claude/pass5-compose-20261122"],
                    "label": "Deku Twilight Mire",
                    "mode": "exclusive",
                },
                {
                    "id": "sea-dir",
                    "surface": "wram",
                    "resource": "wram:$7E0AB9",
                    "owner": "SeaCurrentDir",
                    "aliases": ["!SeaCurrentDir"],
                    "start": "0x7E0AB9",
                    "end": "0x7E0ABA",
                    "allowed_branches": ["agy/lyra-currents-courage-20261124"],
                    "mode": "shared_contract",
                },
            ],
        })
        base = _claims_from_files({"Data/resource_claims.json": claims_doc})
        bad_branch = _claims_from_files({
            "Data/graphics/source_sprite_sheets.json": json.dumps({
                "schema_version": 2,
                "sheets": [{
                    "global_sheet": "0xE3",
                    "worlds": [2],
                    "source": "lyra/bad_e3.txt",
                    "decoded_sha256": "0" * 64,
                    "why": "conflict test",
                }],
            }),
        })
        good_branch = _claims_from_files({
            "Data/graphics/source_sprite_sheets.json": json.dumps({
                "schema_version": 2,
                "sheets": [{
                    "global_sheet": "0xE3",
                    "worlds": [2],
                    "source": "deku_twilight_mire/gE3.txt",
                    "decoded_sha256": "1" * 64,
                    "why": "authorized owner",
                }],
            }),
        })
        shared_consumer = _claims_from_files({
            "Masks/zora_mask.asm": "!SeaCurrentDir = $7E0AB9\n",
        })
        findings = cbc.analyze_claims(
            "master",
            base,
            {
                "agy/rogue-branch": bad_branch,
                "claude/pass5-compose-20261122": good_branch,
                "agy/mask-abilities-p2-20261124": shared_consumer,
            },
        )
        hard = [f for f in findings if f.severity == "HARD"]
        self.assertGreaterEqual(len(hard), 1, findings)
        self.assertTrue(all(f.resource == "oosg:w2:0xE3" for f in hard), hard)
        self.assertTrue(
            any("reserved resource" in f.reason and f.branch_a == "agy/rogue-branch" for f in hard),
            hard,
        )

        # Authorized branches only -> 0 HARD collisions even against reservations
        clean_findings = cbc.analyze_claims(
            "master",
            base,
            {
                "claude/pass5-compose-20261122": good_branch,
                "agy/mask-abilities-p2-20261124": shared_consumer,
            },
        )
        self.assertEqual([f for f in clean_findings if f.severity == "HARD"], [])

    def test_11_git_batch_read_blobs_large_payload_no_deadlock(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            subprocess.run(["git", "-C", str(repo), "init", "-b", "master"], check=True, capture_output=True)
            subprocess.run(["git", "-C", str(repo), "config", "user.email", "test@example.com"], check=True, capture_output=True)
            subprocess.run(["git", "-C", str(repo), "config", "user.name", "Test"], check=True, capture_output=True)
            (repo / "sample.asm").write_text("; hello\n", encoding="utf-8")
            subprocess.run(["git", "-C", str(repo), "add", "sample.asm"], check=True, capture_output=True)
            subprocess.run(["git", "-C", str(repo), "commit", "-m", "init"], check=True, capture_output=True)
            # > 180 KB spec list exceeds OS pipe buffers; must stream cleanly without deadlocking.
            specs = ["master:sample.asm"] + [
                f"master:nonexistent/deeply/nested/path_{i:04d}_with_long_padding_segment.asm"
                for i in range(2500)
            ]
            out = cbc.git_batch_read_blobs(repo, specs)
            self.assertEqual(out, {"master:sample.asm": "; hello\n"})


if __name__ == "__main__":
    unittest.main()

"""Tests for --fast-asm build mode, impact_router.py, and oos_verify_dag.py."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
BUILD_DIR = REPO_ROOT / "Scripts" / "Build"
if str(BUILD_DIR) not in sys.path:
    sys.path.insert(0, str(BUILD_DIR))

import impact_router  # noqa: E402
import oos_verify_dag  # noqa: E402


class BuildRomFastAsmTests(unittest.TestCase):
    def _setup_fixture_repo(self, root: Path) -> tuple[Path, dict[str, str]]:
        env = {
            k: v
            for k, v in os.environ.items()
            if not k.startswith(("OOS_", "SKIP_", "ASAR_", "MESEN2_", "YAZE_PROJECT_"))
        }
        env.update(
            PYTHONDONTWRITEBYTECODE="1",
            OOS_SKIP_WATER_TABLE_GEN="1",
            OOS_SKIP_WATER_FILL_TABLE_GEN="1",
            OOS_SKIP_MENU_VALIDATE="1",
            OOS_SKIP_VERSION_STAMP="1",
            OOS_BACKUP_ROOT=str(root / "Roms/backups"),
        )

        def copy_rel(rel: str) -> None:
            dst = root / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(REPO_ROOT / rel, dst)

        def write_rel(rel: str, text: str) -> Path:
            dst = root / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_text(text, encoding="utf-8")
            return dst

        for name in (
            "build_rom.sh",
            "build_checks.sh",
            "z3ed_locator.sh",
            "build_receipt.py",
            "bank_headroom.py",
            "verify_feature_flags.py",
            "set_feature_flags.py",
            "lyra_native_loaders.py",
            "native_overworld_authoring_metadata.py",
        ):
            copy_rel(f"Scripts/Build/{name}")
        for name in ("generate_hooks_json.py", "asm_source.py"):
            copy_rel(f"Scripts/Generate/{name}")
        copy_rel("Scripts/Validate/verify_hooks_json.py")

        write_rel("Util/macros.asm", "!ENABLE_FIXTURE = 1\n")
        write_rel("Config/feature_flags.asm", "!ENABLE_FIXTURE = 1\n")
        write_rel("Config/module_flags.asm", "!DISABLE_OVERWORLD = 0\n")
        write_rel(
            "Oracle_main.asm",
            'incsrc "Util/macros.asm"\nincsrc "Config/feature_flags.asm"\n'
            "org $028000 ; @hook module=Core\nRTL\n",
        )
        write_rel("Roms/oos999.sfc", "disposable fixture bytes")

        for name in (
            "sheet_overrides.py",
            "menu_icon_overrides.py",
            "dungeon_bg_overrides.py",
            "validate_custom_collision_source.py",
            "validate_expanded_message_source.py",
            "generate_room_state_table.py",
        ):
            write_rel(f"Scripts/Generate/{name}", "import sys\nsys.exit(0)\n")
        write_rel("Scripts/Generate/gen_wall_profiles.py", "import sys\nsys.exit(0)\n")
        write_rel("Scripts/Generate/sync_sprite_sets_night_p2_vram.py", "import sys\nsys.exit(0)\n")
        write_rel("Scripts/Build/check_overlay_tile16.py", "import sys\nsys.exit(0)\n")
        write_rel("Scripts/Build/check_vram_layout.py", "import sys\nsys.exit(0)\n")
        # Guardrails build_rom.sh runs around assembly; each has its own suite.
        for name in ("check_asm_hygiene.py", "check_overworld_overlay_and_doors.py",
                     "check_sprite_vram_collisions.py", "check_sprite_sheet_compat.py",
                     "check_tile16_pins.py", "check_org_overlap.py",
                     "check_yaze_owned_writes.py"):
            write_rel(f"Scripts/Build/{name}", "import sys\nsys.exit(0)\n")
        write_rel("Scripts/Validate/check_window_sheet_claims.py", "import sys\nsys.exit(0)\n")
        # z3ed_locator.sh asks oracle_render.py which z3ed to use; an empty
        # answer means no z3ed, so z3ed-backed checks are skipped in the fixture.
        write_rel("Scripts/Tools/oracle_render.py", "import sys\nsys.exit(0)\n")
        write_rel(
            "Scripts/Build/check_zscream_overlap.py",
            'import pathlib, sys\n'
            'root = pathlib.Path(__file__).resolve().parents[2]\n'
            '(root / "Roms/zscream-ran").write_text("1")\n'
            'sys.exit(0)\n',
        )
        write_rel(
            "Scripts/Build/check_bank_overlap.py",
            'import pathlib, sys\n'
            'root = pathlib.Path(__file__).resolve().parents[2]\n'
            '(root / "Roms/bank-overlap-ran").write_text("1")\n'
            'sys.exit(0)\n',
        )
        write_rel(
            "Scripts/Build/check_rom_pack_overlap.py",
            "import sys\nsys.exit(0)\n",
        )
        write_rel(
            "Scripts/Generate/generate_hack_manifest.py",
            'import json, pathlib, sys\n'
            'pathlib.Path(sys.argv[sys.argv.index("--output")+1]).write_text(json.dumps({"fixture": True}))\n',
        )
        write_rel(
            "Scripts/Generate/export_symbols.py",
            'import pathlib, sys\n'
            'pathlib.Path(sys.argv[sys.argv.index("-o")+1]).write_text("fixture mlb")\n',
        )
        analyzer = write_rel("tools/oracle_analyzer.py", "import sys\nsys.exit(0)\n")
        env["OOS_ANALYZER"] = str(analyzer)

        assembler = write_rel(
            "tools/fake-asar",
            f"#!{sys.executable}\n"
            "import pathlib, sys\n"
            "rom = pathlib.Path(sys.argv[-1])\n"
            "rom.write_bytes(rom.read_bytes() + b' assembled')\n"
            "for bank in ('30', '31', '32'):\n"
            "    print(f'Bank{bank} Free Space: 4096 bytes')\n"
            "for arg in sys.argv:\n"
            "    if arg.startswith('--symbols-path='):\n"
            "        pathlib.Path(arg.split('=', 1)[1]).write_text('[labels]\\n2C:8000 Oracle_Fixture\\n')\n",
        )
        assembler.chmod(0o755)
        return assembler, env

    def test_help_shows_fast_asm_and_bash_syntax_passes(self):
        syntax = subprocess.run(
            ["bash", "-n", str(REPO_ROOT / "Scripts/Build/build_rom.sh")],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(syntax.returncode, 0, syntax.stderr)

        help_proc = subprocess.run(
            ["bash", str(REPO_ROOT / "Scripts/Build/build_rom.sh"), "--help"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(help_proc.returncode, 0, help_proc.stderr)
        self.assertIn("--fast-asm", help_proc.stdout + help_proc.stderr)

    def test_fast_asm_skips_slow_generators_and_stamps_receipt(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "repo"
            root.mkdir(parents=True)
            assembler, env = self._setup_fixture_repo(root)

            proc = subprocess.run(
                ["bash", str(root / "Scripts/Build/build_rom.sh"), "999", str(assembler), "--fast-asm"],
                cwd=tmp,
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)

            receipt = json.loads((root / "Roms/oos999x.build.json").read_text(encoding="utf-8"))
            self.assertEqual(receipt["state"], "completed_with_gaps")
            self.assertEqual(receipt.get("build_mode"), "fast_asm")

            checks = {c["name"]: c for c in receipt["checks"]}
            for required_pass in (
                "assembly",
                "wall_kit_palette_ownership",
                "bank_headroom",
                "overlap",
                "bank_overlap",
            ):
                self.assertEqual(checks[required_pass]["status"], "passed", required_pass)

            for skipped_name in ("hooks_generation", "hooks", "manifest", "symbol_export"):
                self.assertEqual(checks[skipped_name]["status"], "skipped", skipped_name)
                self.assertIn("fast_asm", checks[skipped_name]["detail"])

            self.assertTrue((root / "Roms/zscream-ran").is_file())
            self.assertTrue((root / "Roms/bank-overlap-ran").is_file())
            self.assertFalse((root / "Roms/hack_manifest.json").exists())
            self.assertFalse((root / "Roms/oos999x.mlb").exists())
            self.assertNotIn("manifest", receipt["artifacts"])
            self.assertNotIn("mlb", receipt["artifacts"])

    def test_default_build_preserves_full_generators(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "repo"
            root.mkdir(parents=True)
            assembler, env = self._setup_fixture_repo(root)

            proc = subprocess.run(
                ["bash", str(root / "Scripts/Build/build_rom.sh"), "999", str(assembler)],
                cwd=tmp,
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)

            receipt = json.loads((root / "Roms/oos999x.build.json").read_text(encoding="utf-8"))
            self.assertNotEqual(receipt.get("build_mode"), "fast_asm")
            checks = {c["name"]: c for c in receipt["checks"]}
            for name in ("hooks_generation", "hooks", "manifest", "symbol_export", "overlap", "bank_overlap"):
                self.assertEqual(checks[name]["status"], "passed", name)
            self.assertTrue((root / "Roms/hack_manifest.json").is_file())
            self.assertTrue((root / "Roms/oos999x.mlb").is_file())

    def test_fast_asm_fails_when_hooks_explicitly_required(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "repo"
            root.mkdir(parents=True)
            assembler, env = self._setup_fixture_repo(root)
            env["OOS_REQUIRE_CHECKS"] = "hooks"

            proc = subprocess.run(
                ["bash", str(root / "Scripts/Build/build_rom.sh"), "999", str(assembler), "--fast-asm"],
                cwd=tmp,
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(proc.returncode, 0)
            receipt = json.loads((root / "Roms/oos999x.build.json").read_text(encoding="utf-8"))
            self.assertEqual(receipt.get("build_mode"), "fast_asm")
            self.assertEqual(receipt["state"], "failed")


class ImpactRouterTests(unittest.TestCase):
    def _assert_all_refs_exist(self, plan: dict) -> None:
        self.assertEqual(plan["missing_references"], [])
        for key in ("t0_gates", "t1_tests", "t2_scenes"):
            for ref in plan[key]:
                file_part = ref.split("#", 1)[0]
                self.assertTrue(
                    (REPO_ROOT / file_part).is_file(),
                    f"Missing mapped reference in {key}: {ref}",
                )

    def test_docs_only_routes_to_t0(self):
        plan = impact_router.route_paths(["Docs/README.md", "README.md"], repo_root=REPO_ROOT)
        self.assertEqual(plan["tier"], "T0")
        self.assertFalse(plan["fast_asm_eligible"])
        self.assertEqual(plan["t1_tests"], [])
        self.assertEqual(plan["t2_scenes"], [])
        self._assert_all_refs_exist(plan)

    def test_subsystem_routing_masks_sprites_overworld_and_all_families(self):
        cases = [
            (["Masks/gbc_form.asm"], "T2", True, "Tests/test_startup_gbc_spawn.py"),
            (["Sprites/Enemies/hylian_guard.asm"], "T2", True, "Tests/test_hylian_guard.py"),
            (["Overworld/time_system.asm"], "T2", True, "Tests/test_intro_containment.py"),
            (["Items/gust_jar.asm"], "T2", True, "Tests/test_gust_jar_garo_glide.py"),
            (["Menu/menu_hud.asm"], "T2", True, "Tests/test_menu_v5_overhaul.py"),
            (["Dungeons/d4_water_control.asm"], "T2", True, "Tests/test_seashore_temple_collision.py"),
            (["Music/all_music.asm"], "T1", True, "Tests/test_music_mix.py"),
            (["Data/graphics/d4_zora_sprite_sheets.json"], "T1", True, "Tests/test_yaze_editable_art.py"),
            (["Tests/test_verify_dag.py"], "T1", False, "Tests/test_verify_dag.py"),
            (["Scripts/Build/build_rom.sh"], "T1", False, "Tests/test_verify_dag.py"),
            (["Scripts/Agents/scene.py"], "T1", False, "Tests/test_mesen_turbo.py"),
            (["Scripts/Workflows/overworld_hillclimb_workflow.py"], "T1", False, "Tests/test_hillclimb_workflows.py"),
            (["Scripts/Build/check_world_topology.py"], "T1", False, "Tests/test_world_topology.py"),
        ]
        for paths, expected_tier, expected_fast, expected_test in cases:
            with self.subTest(paths=paths):
                plan = impact_router.route_paths(paths, repo_root=REPO_ROOT)
                self.assertEqual(plan["tier"], expected_tier)
                self.assertEqual(plan["fast_asm_eligible"], expected_fast)
                self.assertIn(expected_test, plan["t1_tests"])
                self._assert_all_refs_exist(plan)

    def test_shared_headers_fan_out_broadly_to_t3(self):
        for shared in (
            "Core/ram.asm",
            "Core/symbols.asm",
            "Core/structs.asm",
            "Util/macros.asm",
            "Oracle_main.asm",
        ):
            with self.subTest(shared=shared):
                plan = impact_router.route_paths([shared], repo_root=REPO_ROOT)
                self.assertEqual(plan["tier"], "T3")
                self.assertTrue(plan["shared_header_fanout"])
                self.assertFalse(plan["fast_asm_eligible"])
                self.assertIn("Tests/test_startup_gbc_spawn.py", plan["t1_tests"])
                self.assertIn("Tests/test_hylian_guard.py", plan["t1_tests"])
                self.assertIn("Tests/test_intro_containment.py", plan["t1_tests"])
                self.assertIn("Tests/test_item_bindings_compiled.py", plan["t1_tests"])
                self.assertIn("Tests/test_menu_v5_overhaul.py", plan["t1_tests"])
                self.assertIn("Tests/test_seashore_temple_collision.py", plan["t1_tests"])
                self.assertIn("Tests/test_music_mix.py", plan["t1_tests"])
                self.assertGreater(len(plan["t2_scenes"]), 5)
                self._assert_all_refs_exist(plan)

    def test_collect_changed_paths_with_include_dirty(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            subprocess.run(["git", "init"], cwd=repo, check=True, capture_output=True)
            subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=repo, check=True, capture_output=True)
            subprocess.run(["git", "config", "user.name", "Test"], cwd=repo, check=True, capture_output=True)
            (repo / "Docs").mkdir()
            (repo / "Docs/a.md").write_text("v1\n", encoding="utf-8")
            subprocess.run(["git", "add", "."], cwd=repo, check=True, capture_output=True)
            subprocess.run(["git", "commit", "-m", "init"], cwd=repo, check=True, capture_output=True)
            (repo / "Docs/b.md").write_text("v2\n", encoding="utf-8")
            subprocess.run(["git", "add", "."], cwd=repo, check=True, capture_output=True)
            subprocess.run(["git", "commit", "-m", "second"], cwd=repo, check=True, capture_output=True)
            (repo / "Masks").mkdir()
            (repo / "Masks/dirty.asm").write_text("; dirty\n", encoding="utf-8")

            committed_only = impact_router.collect_changed_paths(repo, base="HEAD~1", include_dirty=False)
            self.assertEqual(committed_only, ["Docs/b.md"])
            with_dirty = impact_router.collect_changed_paths(repo, base="HEAD~1", include_dirty=True)
            self.assertEqual(with_dirty, ["Docs/b.md", "Masks/dirty.asm"])


class VerifyDagTests(unittest.TestCase):
    def test_dry_run_dag_ordering_and_early_stop(self):
        report_full = oos_verify_dag.run_verify_dag(
            repo_root=REPO_ROOT,
            explicit_paths=["Masks/gbc_form.asm"],
            max_tier=2,
            dry_run=True,
            telemetry=False,
        )
        self.assertTrue(report_full["passed"])
        self.assertEqual(report_full["exit_code"], 0)
        self.assertEqual(report_full["executed_tiers"], ["T0", "T1", "T2"])
        self.assertFalse(report_full["stopped_early"])

        tier_nums = [node["tier_num"] for node in report_full["nodes"]]
        self.assertEqual(tier_nums, sorted(tier_nums))
        self.assertEqual(tier_nums, [0, 0, 1, 1, 2])
        seen_ids: set[str] = set()
        for node in report_full["nodes"]:
            for dep in node["depends_on"]:
                self.assertIn(dep, seen_ids)
            seen_ids.add(node["id"])
            self.assertEqual(node["status"], "planned")

        # Early stop at --max-tier 1
        report_t1 = oos_verify_dag.run_verify_dag(
            repo_root=REPO_ROOT,
            explicit_paths=["Masks/gbc_form.asm"],
            max_tier=1,
            dry_run=True,
            telemetry=False,
        )
        self.assertEqual(report_t1["executed_tiers"], ["T0", "T1"])
        self.assertEqual(report_t1["skipped_tiers"], ["T2"])
        self.assertTrue(report_t1["stopped_early"])
        by_id = {n["id"]: n for n in report_t1["nodes"]}
        self.assertEqual(by_id["t0_static_gates"]["status"], "planned")
        self.assertEqual(by_id["t1_lakesnes_tests"]["status"], "planned")
        self.assertEqual(by_id["t2_mesen_scenes"]["status"], "skipped")
        self.assertIn("--max-tier 1", by_id["t2_mesen_scenes"]["skip_reason"])

        # Early stop at --max-tier 0
        report_t0 = oos_verify_dag.run_verify_dag(
            repo_root=REPO_ROOT,
            explicit_paths=["Masks/gbc_form.asm"],
            max_tier=0,
            dry_run=True,
            telemetry=False,
        )
        self.assertEqual(report_t0["executed_tiers"], ["T0"])
        self.assertEqual(report_t0["skipped_tiers"], ["T1", "T2"])

    def test_cli_dry_run_json(self):
        proc = subprocess.run(
            [
                sys.executable,
                str(REPO_ROOT / "Scripts/Build/oos_verify_dag.py"),
                "--paths",
                "Masks/gbc_form.asm",
                "--max-tier",
                "1",
                "--dry-run",
                "--no-telemetry",
                "--json",
            ],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertEqual(payload["executed_tiers"], ["T0", "T1"])
        self.assertEqual(payload["skipped_tiers"], ["T2"])

    def test_prefers_merged_topology_and_fast_tests_when_present(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for rel in (
                "Scripts/Build/verify_feature_flags.py",
                "Scripts/Build/check_intro_containment.py",
                "Scripts/Build/check_overworld_seams.py",
                "Scripts/Build/check_world_topology.py",
                "Scripts/Build/build_rom.sh",
                "Tests/run_fast_tests.py",
                "Tests/test_mask_environment_palette_compiled.py",
                "Tests/test_minish_and_enemy_fixes.py",
                "Tests/test_startup_gbc_spawn.py",
                "Tests/test_zora_dispatch_and_palette.py",
                "Tests/test_zora_swim_dive.py",
                "Tests/test_horse_bush_trample.py",
                "Tests/test_horse_charge_compiled.py",
                "Tests/test_horse_overhaul_compiled.py",
                "Tests/test_horse_q319_compiled.py",
                "Tests/test_horse_vblank_budget.py",
                "Tests/test_korl_mount.py",
                "Tests/test_farore_playable.py",
                "Tests/test_wolfos_combat.py",
                "Tests/test_b68_hotfix_routines.py",
                "Tests/native/suite_runner.py",
                "Tests/suites/beta_smoke.json",
                "Masks/gbc_form.asm",
            ):
                p = root / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                if rel.endswith(".json"):
                    p.write_text(
                        json.dumps({"scenarios": [{"id": i} for i in (
                            "vblank_deku_hover",
                            "vblank_epona_ranch",
                            "vblank_korl_quay",
                            "soar_abyss_moosh",
                            "sq_abyss_pre_farore",
                            "sq_abyss_post_farore",
                            "rod_after_equipment",
                        )]}),
                        encoding="utf-8",
                    )
                else:
                    p.write_text("# fixture\n", encoding="utf-8")

            subprocess.run(["git", "init"], cwd=root, check=True, capture_output=True)
            subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=root, check=True, capture_output=True)
            subprocess.run(["git", "config", "user.name", "Test"], cwd=root, check=True, capture_output=True)
            subprocess.run(["git", "add", "."], cwd=root, check=True, capture_output=True)
            subprocess.run(["git", "commit", "-m", "base"], cwd=root, check=True, capture_output=True)
            (root / "Masks/gbc_form.asm").write_text("; changed\n", encoding="utf-8")
            subprocess.run(["git", "add", "Masks/gbc_form.asm"], cwd=root, check=True, capture_output=True)
            subprocess.run(["git", "commit", "-m", "mask change"], cwd=root, check=True, capture_output=True)

            report = oos_verify_dag.run_verify_dag(
                repo_root=root,
                base="HEAD~1",
                max_tier=2,
                dry_run=True,
                telemetry=False,
            )
            by_id = {n["id"]: n for n in report["nodes"]}
            self.assertTrue(by_id["t0_world_topology"]["metadata"]["world_topology_merged"])
            self.assertIn("check_world_topology.py", " ".join(by_id["t0_world_topology"]["commands"][0]))
            t0_gate_joined = " ".join(" ".join(c) for c in by_id["t0_static_gates"]["commands"])
            self.assertNotIn("check_world_topology.py", t0_gate_joined)
            self.assertTrue(by_id["t1_lakesnes_tests"]["metadata"]["fast_runner_used"])
            t1_cmd = by_id["t1_lakesnes_tests"]["commands"][0]
            self.assertIn("run_fast_tests.py", " ".join(t1_cmd))
            self.assertIn("--files", t1_cmd)

            # Verify --paths explicit invocation also wires run_fast_tests.py --files + scene.py batch
            scene_py = root / "Scripts/Agents/scene.py"
            scene_py.parent.mkdir(parents=True, exist_ok=True)
            scene_py.write_text('batch = sub.add_parser("batch")\n', encoding="utf-8")
            scene_json = root / "Scripts/Agents/scenes/menu_tour.json"
            scene_json.parent.mkdir(parents=True, exist_ok=True)
            scene_json.write_text("{}\n", encoding="utf-8")
            (root / "Menu").mkdir(exist_ok=True)
            (root / "Menu/menu_hud.asm").write_text("; menu\n", encoding="utf-8")
            for tname in (
                "Tests/test_menu_map_input_routing.py",
                "Tests/test_menu_v5_overhaul.py",
                "Tests/test_equipment_cell_tables.py",
                "Tests/test_equipment_menu_sfx.py",
                "Tests/test_minimap_special_names.py",
                "Tests/test_hud_clock_12h.py",
                "Tests/test_bugfix_rod_menu_swords.py",
                "Tests/test_quest_essence_layout.py",
                "Tests/test_essence_count_contract.py",
                "Tests/test_map_supplies.py",
                "Tests/test_minigame_prizes.py",
                "Tests/test_perf_tier1_blackbars.py",
            ):
                tp = root / tname
                tp.parent.mkdir(parents=True, exist_ok=True)
                tp.write_text("# stub\n", encoding="utf-8")

            ckpt_dir = root / "ckpts"
            ckpt_dir.mkdir(exist_ok=True)
            explicit_report = oos_verify_dag.run_verify_dag(
                repo_root=root,
                explicit_paths=["Menu/menu_hud.asm"],
                checkpoints_dir=ckpt_dir,
                max_tier=2,
                dry_run=True,
                telemetry=False,
            )
            eb = {n["id"]: n for n in explicit_report["nodes"]}
            self.assertTrue(eb["t1_lakesnes_tests"]["metadata"]["fast_runner_used"])
            self.assertIn("--files", eb["t1_lakesnes_tests"]["commands"][0])
            self.assertTrue(eb["t2_mesen_scenes"]["metadata"]["scene_batch_used"])
            batch_cmd = next(c for c in eb["t2_mesen_scenes"]["commands"] if "scene.py" in " ".join(c))
            self.assertIn("batch", batch_cmd)
            self.assertIn("--checkpoints", batch_cmd)

    def test_live_fail_fast_propagates_exit_code(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            tpath = root / "telemetry.jsonl"
            for rel, code in (
                ("Scripts/Build/verify_feature_flags.py", "import sys; sys.exit(4)\n"),
                ("Scripts/Build/check_intro_containment.py", "import sys; sys.exit(0)\n"),
                ("Scripts/Build/build_rom.sh", "#!/bin/bash\nexit 0\n"),
                ("Tests/test_verify_dag.py", "import sys; sys.exit(0)\n"),
                ("Scripts/Build/tests/test_build_pipeline_receipt.py", "import sys; sys.exit(0)\n"),
                ("Scripts/Build/tests/test_build_verification.py", "import sys; sys.exit(0)\n"),
                ("Scripts/Build/tests/test_build_receipt.py", "import sys; sys.exit(0)\n"),
            ):
                p = root / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(code, encoding="utf-8")

            report = oos_verify_dag.run_verify_dag(
                repo_root=root,
                explicit_paths=["Scripts/Build/build_rom.sh"],
                max_tier=2,
                dry_run=False,
                telemetry=True,
                telemetry_path=tpath,
            )
            self.assertFalse(report["passed"])
            self.assertEqual(report["exit_code"], 4)
            by_id = {n["id"]: n for n in report["nodes"]}
            self.assertEqual(by_id["t0_static_gates"]["status"], "failed")
            self.assertEqual(by_id["t0_static_gates"]["exit_code"], 4)
            self.assertGreaterEqual(by_id["t0_static_gates"]["duration_ms"], 0.0)
            self.assertEqual(by_id["t1_lakesnes_tests"]["status"], "skipped")
            self.assertIn("Upstream", by_id["t1_lakesnes_tests"]["skip_reason"])
            self.assertTrue(tpath.is_file())

    def test_record_escape_and_stats_jsonl_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            tpath = Path(tmp) / "nested" / "verify_dag_telemetry.jsonl"
            cmd_rec1 = subprocess.run(
                [
                    sys.executable,
                    str(REPO_ROOT / "Scripts/Build/oos_verify_dag.py"),
                    "record-escape",
                    "--bug-id",
                    "B068-1",
                    "--files",
                    "Masks/gbc_form.asm",
                    "Overworld/edge_guard.asm",
                    "--caught-tier",
                    "T3",
                    "--target-tier",
                    "T0",
                    "--detector",
                    "python3 Scripts/Build/check_world_topology.py --strict",
                    "--telemetry-path",
                    str(tpath),
                    "--json",
                ],
                cwd=REPO_ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(cmd_rec1.returncode, 0, cmd_rec1.stderr)
            rec1_payload = json.loads(cmd_rec1.stdout)
            self.assertEqual(rec1_payload["recorded"]["bug_id"], "B068-1")
            self.assertEqual(rec1_payload["recorded"]["target_tier"], "T0")
            self.assertEqual(rec1_payload["stats"]["total_escapes"], 1)

            env = dict(os.environ, OOS_VERIFY_TELEMETRY=str(tpath))
            cmd_rec2 = subprocess.run(
                [
                    sys.executable,
                    str(REPO_ROOT / "Scripts/Build/oos_verify_dag.py"),
                    "record-escape",
                    "--bug-id",
                    "B068-2",
                    "--files",
                    "Sprites/Enemies/hylian_guard.asm",
                    "--caught-tier",
                    "T3",
                    "--target-tier",
                    "T1",
                    "--detector",
                    "python3 -m unittest Tests/test_hylian_guard.py",
                    "--json",
                ],
                cwd=REPO_ROOT,
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(cmd_rec2.returncode, 0, cmd_rec2.stderr)

            cmd_stats = subprocess.run(
                [
                    sys.executable,
                    str(REPO_ROOT / "Scripts/Build/oos_verify_dag.py"),
                    "stats",
                    "--json",
                ],
                cwd=REPO_ROOT,
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(cmd_stats.returncode, 0, cmd_stats.stderr)
            stats = json.loads(cmd_stats.stdout)
            self.assertEqual(stats["total_escapes"], 2)
            self.assertEqual(stats["escapes_by_caught_tier"], {"T3": 2})
            self.assertEqual(stats["escapes_by_target_tier"], {"T0": 1, "T1": 1})
            self.assertEqual([e["bug_id"] for e in stats["escapes"]], ["B068-1", "B068-2"])


if __name__ == "__main__":
    unittest.main()

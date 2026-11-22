#!/usr/bin/env python3
"""Tests for Scripts/Workflows/hillclimb_core.py and all 3 run_workflow scripts."""
from __future__ import annotations

import ast
import asyncio
import contextlib
import io
import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW_DIR = ROOT / "Scripts" / "Workflows"
if str(WORKFLOW_DIR) not in sys.path:
    sys.path.insert(0, str(WORKFLOW_DIR))

import hillclimb_core as hc  # noqa: E402


WORKFLOW_SCRIPTS = (
    WORKFLOW_DIR / "overworld_hillclimb_workflow.py",
    WORKFLOW_DIR / "dungeon_hillclimb_workflow.py",
    WORKFLOW_DIR / "sprite_art_hillclimb_workflow.py",
)


def _make_indexed_png(path: Path, size: tuple[int, int] = (16, 16), colors: int = 4) -> Path:
    im = Image.new("P", size, color=0)
    palette = []
    for i in range(256):
        palette.extend([(i * 17) % 256, (i * 37) % 256, (i * 59) % 256])
    im.putpalette(palette)
    px = im.load()
    for y in range(2, size[1] - 2):
        for x in range(2, size[0] - 2):
            px[x, y] = 1 + ((x + y) % max(1, colors - 1))
    path.parent.mkdir(parents=True, exist_ok=True)
    im.save(path, format="PNG")
    return path


class HillclimbCoreUnitTests(unittest.TestCase):
    def test_candidate_dataclass_fields(self) -> None:
        cand = hc.Candidate(
            id="c1",
            round_idx=1,
            branch="ss/test",
            patch_summary="Adjusted cliff corner",
            metrics={"seam_errors": 0.0},
            critic_scores={"spatial": 0.9, "visual": 0.85},
            defects=[{"severity": "minor", "tile_x": 4, "tile_y": 7, "reason": "flat wall", "fix_hint": "step cliff"}],
            image_paths=["/tmp/a.png"],
            hard_gate_passed=True,
            niche_key="loop_shortcut",
            pareto_rank=1,
        )
        self.assertEqual(cand.id, "c1")
        self.assertEqual(cand.round_idx, 1)
        self.assertTrue(cand.hard_gate_passed)
        self.assertEqual(cand.niche_key, "loop_shortcut")

    def test_select_pareto_beam_dominance_and_hard_gate_priority(self) -> None:
        objs = ("spatial", "visual", "route")
        # Front 1 trade-off pair (non-dominated)
        c_a = hc.Candidate(
            id="a_spatial",
            round_idx=1,
            critic_scores={"spatial": 0.96, "visual": 0.72, "route": 0.85},
            hard_gate_passed=True,
            niche_key="niche_a",
        )
        c_b = hc.Candidate(
            id="b_visual",
            round_idx=1,
            critic_scores={"spatial": 0.74, "visual": 0.95, "route": 0.86},
            hard_gate_passed=True,
            niche_key="niche_b",
        )
        # Strictly dominated by c_a
        c_dom = hc.Candidate(
            id="dom",
            round_idx=1,
            critic_scores={"spatial": 0.80, "visual": 0.70, "route": 0.80},
            hard_gate_passed=True,
            niche_key="niche_c",
        )
        # Hard-gate failure with inflated scores must NOT outrank hard-gate passers
        c_fail = hc.Candidate(
            id="gate_fail",
            round_idx=1,
            critic_scores={"spatial": 0.99, "visual": 0.99, "route": 0.99},
            hard_gate_passed=False,
            niche_key="niche_fail",
        )
        beam = hc.select_pareto_beam([c_fail, c_dom, c_b, c_a], objs, beam_width=2)
        self.assertEqual({c.id for c in beam}, {"a_spatial", "b_visual"})
        self.assertEqual(c_a.pareto_rank, 1)
        self.assertEqual(c_b.pareto_rank, 1)
        self.assertEqual(c_dom.pareto_rank, 2)
        self.assertGreater(c_fail.pareto_rank, c_dom.pareto_rank)

    def test_select_pareto_beam_preserves_map_elites_niche_diversity(self) -> None:
        objs = ("spatial", "visual")
        # 3 top candidates all clustered in the exact same niche ("loop")
        l1 = hc.Candidate(
            id="loop_1",
            round_idx=1,
            critic_scores={"spatial": 0.95, "visual": 0.94},
            hard_gate_passed=True,
            niche_key="loop",
        )
        l2 = hc.Candidate(
            id="loop_2",
            round_idx=1,
            critic_scores={"spatial": 0.94, "visual": 0.95},
            hard_gate_passed=True,
            niche_key="loop",
        )
        l3 = hc.Candidate(
            id="loop_3",
            round_idx=1,
            critic_scores={"spatial": 0.93, "visual": 0.93},
            hard_gate_passed=True,
            niche_key="loop",
        )
        # Distinct niche ("landmark") slightly dominated in raw scores -> must survive in beam!
        m1 = hc.Candidate(
            id="landmark_1",
            round_idx=1,
            critic_scores={"spatial": 0.86, "visual": 0.87},
            hard_gate_passed=True,
            niche_key="landmark",
        )
        beam = hc.select_pareto_beam([l1, l2, l3, m1], objs, beam_width=2)
        self.assertEqual(len(beam), 2)
        self.assertEqual({c.niche_key for c in beam}, {"loop", "landmark"})
        self.assertIn(m1, beam)

    def test_should_stop_target_plateau_and_max_rounds(self) -> None:
        # Target achieved
        d_target = hc.should_stop([0.75, 0.93], max_rounds=4, min_improvement=0.03, target_score=0.92)
        self.assertTrue(bool(d_target))
        self.assertEqual(d_target.reason, "target_achieved")

        # Hard-gate failures scoring high must NOT trigger target_achieved
        fail_round = [
            hc.Candidate(id="bad", round_idx=1, critic_scores={"s": 0.99}, hard_gate_passed=False)
        ]
        d_fail = hc.should_stop([fail_round], max_rounds=4, min_improvement=0.03, target_score=0.92)
        self.assertFalse(bool(d_fail))
        self.assertEqual(d_fail.reason, "continue")

        # Plateau (< min_improvement 0.03)
        d_plateau = hc.should_stop([0.80, 0.81], max_rounds=4, min_improvement=0.03, target_score=0.92)
        self.assertTrue(bool(d_plateau))
        self.assertEqual(d_plateau.reason, "plateau")

        # Sufficient improvement -> continue
        d_cont = hc.should_stop([0.80, 0.85], max_rounds=4, min_improvement=0.03, target_score=0.92)
        self.assertFalse(bool(d_cont))
        self.assertEqual(d_cont.reason, "continue")

        # Max rounds cap
        d_max = hc.should_stop([0.70, 0.75, 0.80, 0.85], max_rounds=4, min_improvement=0.03, target_score=0.92)
        self.assertTrue(bool(d_max))
        self.assertEqual(d_max.reason, "max_rounds")

    def test_format_defect_feedback_caps_at_top_3_by_severity(self) -> None:
        cand = hc.Candidate(
            id="cand_x",
            round_idx=2,
            niche_key="terrain_flow",
            critic_scores={"spatial": 0.8},
            hard_gate_passed=True,
            defects=[
                {"severity": "minor", "tile_x": 1, "tile_y": 2, "reason": "minor flower noise", "fix_hint": "cluster props"},
                {"severity": "major", "tile_x": 8, "tile_y": 9, "reason": "choke lane 1-tile wide", "fix_hint": "widen to 2 tiles"},
                {"severity": "critical", "tile_x": 15, "tile_y": 3, "reason": "uncapped cliff end", "fix_hint": "cap with corner tile"},
                {"severity": "minor", "tile_x": 20, "tile_y": 4, "reason": "unused corner detail", "fix_hint": "add bush cluster"},
                {"severity": "critical", "tile_x": 5, "tile_y": 1, "reason": "broken east seam", "fix_hint": "match neighbor edge"},
                {"severity": "major", "tile_x": 12, "tile_y": 6, "reason": "blind dead end", "fix_hint": "add chest reward"},
            ],
        )
        fb = hc.format_defect_feedback(cand, max_defects=3)
        bullet_lines = [line for line in fb.splitlines() if line.startswith("- ")]
        self.assertEqual(len(bullet_lines), 3)
        self.assertIn("(5, 1)", bullet_lines[0])
        self.assertIn("[CRITICAL]", bullet_lines[0])
        self.assertIn("(15, 3)", bullet_lines[1])
        self.assertIn("(12, 6)", bullet_lines[2])
        self.assertNotIn("minor flower noise", fb)
        self.assertNotIn("unused corner detail", fb)

    def test_schemas_require_numeric_subscores_and_concrete_defects(self) -> None:
        for req in ("candidate_id", "niche_key", "branch", "patch_summary", "staged_artifacts", "image_paths", "staging_only"):
            self.assertIn(req, hc.MUTATOR_SCHEMA["required"])

        for name, schema in (
            ("SPATIAL_CRITIC_SCHEMA", hc.SPATIAL_CRITIC_SCHEMA),
            ("VISUAL_CRITIC_SCHEMA", hc.VISUAL_CRITIC_SCHEMA),
            ("CANON_CRITIC_SCHEMA", hc.CANON_CRITIC_SCHEMA),
        ):
            with self.subTest(schema=name):
                self.assertIn("overall_score", schema["required"])
                self.assertIn("subscores", schema["required"])
                self.assertIn("defects", schema["required"])
                sub_props = schema["properties"]["subscores"]["properties"]
                self.assertGreaterEqual(len(sub_props), 3)
                for sub_name, sub_def in sub_props.items():
                    self.assertEqual(sub_def["type"], "number", sub_name)
                    self.assertEqual(sub_def["minimum"], 0.0, sub_name)
                    self.assertEqual(sub_def["maximum"], 1.0, sub_name)
                defect_item = schema["properties"]["defects"]["items"]
                for field_name in ("severity", "tile_x", "tile_y", "reason", "fix_hint"):
                    self.assertIn(field_name, defect_item["required"])
                self.assertEqual(defect_item["properties"]["tile_x"]["type"], "integer")
                self.assertEqual(defect_item["properties"]["tile_y"]["type"], "integer")

    def test_build_contact_sheet_png_and_missing_pillow_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            p1 = _make_indexed_png(tmp_dir / "c1.png", size=(32, 32), colors=6)
            p2 = _make_indexed_png(tmp_dir / "c2.png", size=(32, 32), colors=8)
            c1 = hc.Candidate(
                id="c1",
                round_idx=1,
                critic_scores={"spatial": 0.91, "visual": 0.89},
                image_paths=[str(p1)],
                hard_gate_passed=True,
                niche_key="donor_faithful",
                pareto_rank=1,
            )
            c2 = hc.Candidate(
                id="c2",
                round_idx=1,
                critic_scores={"spatial": 0.0, "visual": 0.0},
                defects=[{"severity": "critical", "tile_x": 0, "tile_y": 0, "reason": "bad gate", "fix_hint": "fix"}],
                image_paths=[str(p2)],
                hard_gate_passed=False,
                niche_key="compact_oam",
                pareto_rank=2,
            )
            out_png = tmp_dir / "sheet_4x.png"
            written = hc.build_contact_sheet([c1, c2], out_png, cols=2, zoom=4, title="Test Sheet")
            self.assertEqual(written, out_png)
            self.assertTrue(out_png.is_file())
            self.assertGreater(out_png.stat().st_size, 500)
            with Image.open(out_png) as rendered:
                self.assertEqual(rendered.format, "PNG")
                self.assertGreater(rendered.width, 500)
                self.assertGreater(rendered.height, 200)

            with patch.object(hc, "Image", None):
                with self.assertRaisesRegex(RuntimeError, "Pillow"):
                    hc.build_contact_sheet([c1], tmp_dir / "fail.png")

    def test_disposable_path_and_sprite_budget_gates(self) -> None:
        self.assertTrue(hc.is_forbidden_live_path("/Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/rom"))
        self.assertTrue(hc.is_forbidden_live_path(ROOT / "Roms" / "oos168.sfc", repo_root=ROOT))
        self.assertTrue(hc.is_forbidden_live_path(ROOT / "DevBuilds" / "b68.sfc", repo_root=ROOT))
        self.assertFalse(hc.is_forbidden_live_path("/tmp/oos-hillclimb-staging/cand/out.sfc", repo_root=ROOT))

        with self.assertRaises(ValueError):
            hc.validate_disposable_path("Oracle-of-Secrets.yazeproj/rom")

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            good_png = _make_indexed_png(tmp_dir / "good.png", size=(16, 16), colors=8)
            pal_file = tmp_dir / "pal.bin"
            pal_file.write_bytes(struct.pack("<16H", *range(16)))
            res_ok = hc.check_sprite_sheet_budget(
                good_png, bpp=4, max_tiles_per_frame=4, max_bytes=256, palette_path=pal_file
            )
            self.assertTrue(res_ok["passed"], res_ok)

            # Non-8px dimensions + byte overflow should fail deterministically
            bad_png = _make_indexed_png(tmp_dir / "bad.png", size=(15, 16), colors=4)
            res_bad = hc.check_sprite_sheet_budget(
                bad_png, bpp=4, max_tiles_per_frame=4, max_bytes=32, palette_path=pal_file
            )
            self.assertFalse(res_bad["passed"])
            self.assertGreaterEqual(len(res_bad["defects"]), 2)

    def test_extract_gate_defects_parses_seams_grammar_and_reveal_json(self) -> None:
        seam_payload = {
            "seam_errors": [
                {"map_a": "$40", "map_b": "$41", "axis": "east-west", "error_tile_count": 3, "spans": [{"start_tile": 14, "end_tile": 16}]}
            ],
            "exit_findings": [
                {"exit_id": "$12", "map_id": "$40", "kind": "blocked_landing", "foot_tile": [18, 22]}
            ],
        }
        cnt, defs = hc.extract_gate_defects_from_json(seam_payload, "seams")
        self.assertEqual(cnt, 2)
        self.assertEqual(len(defs), 2)
        self.assertEqual((defs[0]["tile_x"], defs[0]["tile_y"]), (14, 0))
        self.assertEqual((defs[1]["tile_x"], defs[1]["tile_y"]), (18, 22))

        gram_payload = {
            "findings": [
                {"severity": "WARN", "rule_id": "PROP-001", "message": "warn ignored"},
                {"severity": "ERROR", "rule_id": "CURV-001", "tx": 7, "ty": 9, "message": "uncapped cliff", "fix_hint": "cap cliff"},
            ]
        }
        gcnt, gdefs = hc.extract_gate_defects_from_json(gram_payload, "grammar")
        self.assertEqual(gcnt, 1)
        self.assertEqual((gdefs[0]["tile_x"], gdefs[0]["tile_y"]), (7, 9))

        rev_payload = {
            "check_a_findings": [{"severity": "warn", "reason": "warn only"}, {"severity": "error", "reason": "blanked reveal"}],
            "check_b_findings": [{"kind": "slot6_bleed", "x": 3, "y": 5, "reason": "cliff tile interactive"}],
        }
        rcnt, rdefs = hc.extract_gate_defects_from_json(rev_payload, "reveal")
        self.assertEqual(rcnt, 2)
        self.assertEqual((rdefs[1]["tile_x"], rdefs[1]["tile_y"]), (3, 5))


class WorkflowAstAndRuntimeTests(unittest.TestCase):
    def test_workflow_scripts_ast_compile_and_structure(self) -> None:
        expected_critics = {
            "overworld_hillclimb_workflow.py": {"Spatial Critic", "Visual Critic", "Route Critic"},
            "dungeon_hillclimb_workflow.py": {"Pacing Critic", "Visual Critic", "Sightline Critic"},
            "sprite_art_hillclimb_workflow.py": {"Silhouette Critic", "Palette Critic", "Animation-Continuity Critic"},
        }
        for path in WORKFLOW_SCRIPTS:
            with self.subTest(script=path.name):
                self.assertTrue(path.is_file())
                src = path.read_text(encoding="utf-8")
                tree = ast.parse(src, filename=str(path))
                code = compile(src, str(path), "exec", flags=ast.PyCF_ALLOW_TOP_LEVEL_AWAIT)
                self.assertIsNotNone(code)

                # Must use top-level await
                has_top_level_await = any(
                    isinstance(node, ast.Await)
                    for stmt in tree.body
                    for node in ast.walk(stmt)
                    if not isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
                )
                self.assertTrue(has_top_level_await, f"{path.name} missing top-level await")

                call_names = {
                    node.func.id
                    for node in ast.walk(tree)
                    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                }
                for req_fn in (
                    "phase",
                    "parallel",
                    "agent",
                    "log",
                    "select_pareto_beam",
                    "should_stop",
                    "format_defect_feedback",
                    "build_contact_sheet",
                ):
                    self.assertIn(req_fn, call_names, f"{path.name} missing {req_fn}()")

                # Verify agent(..., workspace="branch", schema=...) is present
                branch_agent_calls = [
                    node
                    for node in ast.walk(tree)
                    if isinstance(node, ast.Call)
                    and isinstance(node.func, ast.Name)
                    and node.func.id == "agent"
                    and any(
                        kw.arg == "workspace"
                        and isinstance(kw.value, ast.Constant)
                        and kw.value.value == "branch"
                        for kw in node.keywords
                    )
                    and any(kw.arg == "schema" for kw in node.keywords)
                ]
                self.assertGreaterEqual(len(branch_agent_calls), 1, f"{path.name} missing workspace='branch' agent")

                # Verify all 3 critic role labels appear in CRITIC_SPECS
                for critic_role in expected_critics[path.name]:
                    self.assertIn(critic_role, src)

                # Must never hardcode live .yazeproj ROM writes
                self.assertNotIn("Oracle-of-Secrets.yazeproj", src)
                self.assertNotIn("oos168x.sfc", src)

    def _run_workflow_with_stubs(
        self,
        script_path: Path,
        args_dict: dict[str, object],
        mutator_fn,
        critic_fn,
    ) -> tuple[dict[str, object], list[str], list[str]]:
        src = script_path.read_text(encoding="utf-8")
        code = compile(src, str(script_path), "exec", flags=ast.PyCF_ALLOW_TOP_LEVEL_AWAIT)
        phases: list[str] = []
        logs: list[str] = []

        async def _parallel(items, fn):
            return await asyncio.gather(*(fn(item) for item in items))

        def _agent(prompt=None, schema=None, role=None, type_name="self", workspace="inherit", model=None):
            async def _coro():
                if schema is hc.MUTATOR_SCHEMA:
                    return mutator_fn(prompt=prompt, role=role, workspace=workspace)
                return critic_fn(prompt=prompt, schema=schema, role=role)
            return _coro()

        env = {
            "__builtins__": __builtins__,
            "__name__": "__main__",
            "WORKSPACES": (str(ROOT),),
            "CONVERSATION_ID": "test-conv",
            "STEP_INDEX": 1,
            "args": args_dict,
            "phase": lambda name: phases.append(str(name)),
            "parallel": _parallel,
            "agent": _agent,
            "log": lambda *a: logs.append(" ".join(str(x) for x in a)),
        }
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            coro = eval(code, env)
            asyncio.run(coro)
        return json.loads(buf.getvalue()), phases, logs

    def test_sprite_workflow_executes_hard_gate_before_critics_and_builds_4x_sheet(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            staging = tmp_dir / "staging"
            critic_calls: list[str] = []

            def mutator(prompt: str, role: str, workspace: str):
                self.assertEqual(workspace, "branch")
                cand_id = role.split()[-1]
                cand_dir = staging / cand_id
                cand_dir.mkdir(parents=True, exist_ok=True)
                if "compact_oam" in cand_id:
                    # Deliberately emit non-8px sheet to trigger deterministic hard gate
                    png = _make_indexed_png(cand_dir / "bad.png", size=(15, 16), colors=4)
                else:
                    png = _make_indexed_png(cand_dir / "good.png", size=(16, 16), colors=8)
                return {
                    "candidate_id": cand_id,
                    "niche_key": "compact_oam" if "compact_oam" in cand_id else (
                        "donor_faithful" if "donor_faithful" in cand_id else "expressive_pose"
                    ),
                    "branch": f"branch/{cand_id}",
                    "workspace_path": str(cand_dir),
                    "patch_summary": f"Staged sprite candidate {cand_id}",
                    "hypothesis": "Preserve face anchor and pack 4bpp sheet cleanly.",
                    "staged_artifacts": [str(png)],
                    "image_paths": [str(png)],
                    "changed_files": [],
                    "staging_only": True,
                }

            def critic(prompt: str, schema: dict, role: str):
                critic_calls.append(role)
                # Ensure the hard-gate failure NEVER reached any LLM critic!
                self.assertNotIn("compact_oam", role)
                subs = {k: 0.94 for k in schema["properties"]["subscores"]["properties"]}
                return {
                    "candidate_id": "ok",
                    "overall_score": 0.94,
                    "subscores": subs,
                    "defects": [],
                    "strengths": ["Crisp 1x silhouette and valid palette ramp"],
                }

            report, phases, _ = self._run_workflow_with_stubs(
                WORKFLOW_DIR / "sprite_art_hillclimb_workflow.py",
                {
                    "target_sprite": "farore_walk",
                    "staging_dir": str(staging),
                    "bpp": 4,
                    "max_tiles_per_frame": 8,
                    "max_bytes": 4096,
                    "max_rounds": 3,
                    "beam_width": 2,
                    "zoom": 4,
                },
                mutator,
                critic,
            )
            self.assertEqual(report["workflow"], "sprite_art_hillclimb")
            self.assertEqual(len(report["rounds"]), 1)  # Stopped on target_achieved >= 0.92
            self.assertEqual(report["rounds"][0]["stop_reason"], "target_achieved")
            # 2 passing niches * 3 parallel critics = 6 critic calls; 1 failing niche skipped!
            self.assertEqual(len(critic_calls), 6)
            self.assertTrue(Path(report["final_contact_sheet"]).is_file())
            self.assertIn("Round 1: Deterministic Byte-Budget & Palette Hard Gate", phases)

    def test_dungeon_workflow_runs_with_mock_z3ed_and_rejects_oob_trace(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            staging = tmp_dir / "staging"
            fake_rom = tmp_dir / "readonly_base.sfc"
            fake_rom.write_bytes(b"\x00" * 1024)
            fake_z3ed = tmp_dir / "z3ed"
            fake_z3ed.write_text(
                f"""#!{sys.executable}
import json, sys
from pathlib import Path
from PIL import Image
args = sys.argv[1:]
cmd = args[0]
opts = dict(a.split("=", 1) for a in args[1:] if "=" in a)
if cmd == "dungeon-describe-room":
    print(json.dumps({{"room_id": opts["--room"], "project_objects_without_data": 0}}))
elif cmd == "dungeon-get-entrance":
    print(json.dumps({{"entrance_id": opts["--entrance"], "room_id": "0x0098"}}))
elif cmd == "dungeon-object-validate":
    rom_name = Path(opts["--rom"]).parent.name
    xt = 99 if "layered_route" in rom_name else 12
    trace = {{"cases": [{{"object_index": 0, "room_id": 152, "state_profile": "default", "object_layer": 0, "object_id": "0x01", "object_id_dec": 1, "size": 4, "object_x": 12, "object_y": 10, "tiles": [{{"layer": 0, "x_tile": xt, "y_tile": 10, "tile_id": "0x0100", "tile_id_dec": 256, "flags": 0}}]}}]}}
    Path(opts["--trace-out"]).write_text(json.dumps(trace))
    print(json.dumps({{"ok": True}}))
elif cmd == "dungeon-render":
    Image.new("RGB", (256, 256), (40, 80, 120)).save(opts["--output"])
    print(json.dumps({{"ok": True}}))
""",
                encoding="utf-8",
            )
            fake_z3ed.chmod(0o755)

            critic_calls: list[str] = []

            def mutator(prompt: str, role: str, workspace: str):
                cand_id = role.split()[-1]
                cand_dir = staging / cand_id
                cand_dir.mkdir(parents=True, exist_ok=True)
                cand_rom = cand_dir / "candidate.sfc"
                cand_rom.write_bytes(fake_rom.read_bytes())
                niche = next(n for n in ("sightline_puzzle", "loop_encounter", "layered_route") if n in cand_id)
                return {
                    "candidate_id": cand_id,
                    "niche_key": niche,
                    "branch": f"branch/{cand_id}",
                    "workspace_path": str(cand_dir),
                    "patch_summary": f"Room 0x98 layout for {niche}",
                    "hypothesis": "Improve switch sightline from entrance",
                    "staged_rom_path": str(cand_rom),
                    "staged_artifacts": [str(cand_rom)],
                    "image_paths": [],
                    "changed_files": [],
                    "staging_only": True,
                }

            def critic(prompt: str, schema: dict, role: str):
                critic_calls.append(role)
                self.assertNotIn("layered_route", role)
                subs = {k: 0.93 for k in schema["properties"]["subscores"]["properties"]}
                return {
                    "candidate_id": "ok",
                    "overall_score": 0.93,
                    "subscores": subs,
                    "defects": [],
                    "strengths": ["Clear target sightline from entrance door"],
                }

            report, _, _ = self._run_workflow_with_stubs(
                WORKFLOW_DIR / "dungeon_hillclimb_workflow.py",
                {
                    "room_id": "0x98",
                    "entrance_id": "0x34",
                    "source_rom": str(fake_rom),
                    "z3ed_bin": str(fake_z3ed),
                    "staging_dir": str(staging),
                    "max_rounds": 3,
                    "beam_width": 2,
                },
                mutator,
                critic,
            )
            self.assertEqual(report["workflow"], "dungeon_hillclimb")
            self.assertEqual(len(critic_calls), 6)  # 2 valid niches * 3 critics; OOB trace niche skipped!
            self.assertTrue(Path(report["final_contact_sheet"]).is_file())

    def test_overworld_workflow_runs_multi_round_plateau_stop_and_feedback_compression(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            staging = Path(tmp) / "staging"
            prompts_seen: list[str] = []

            def mutator(prompt: str, role: str, workspace: str):
                prompts_seen.append(prompt)
                cand_id = role.split()[-1]
                cand_dir = staging / cand_id
                png = _make_indexed_png(cand_dir / "preview.png", size=(64, 64), colors=6)
                niche = next(n for n in ("loop_shortcut", "landmark_focal", "terrain_flow") if n in cand_id)
                return {
                    "candidate_id": cand_id,
                    "niche_key": niche,
                    "branch": f"branch/{cand_id}",
                    "workspace_path": str(cand_dir),
                    "patch_summary": f"Overworld layout {cand_id}",
                    "hypothesis": "Improve GBC quadrant sightline and cliff loop",
                    "staged_artifacts": [str(png)],
                    "image_paths": [str(png)],
                    "changed_files": [],
                    "staging_only": True,
                }

            def critic(prompt: str, schema: dict, role: str):
                # Round 1 scores 0.80, Round 2 scores 0.81 -> delta 0.01 < 0.03 -> plateau!
                score = 0.80 if "_r1_" in role else 0.81
                subs = {k: score for k in schema["properties"]["subscores"]["properties"]}
                return {
                    "candidate_id": "ok",
                    "overall_score": score,
                    "subscores": subs,
                    "defects": [
                        {"severity": "major", "tile_x": 4, "tile_y": 8, "reason": "choke path", "fix_hint": "widen lane"},
                        {"severity": "minor", "tile_x": 9, "tile_y": 11, "reason": "single rock", "fix_hint": "group pebbles"},
                        {"severity": "minor", "tile_x": 12, "tile_y": 2, "reason": "plain corner", "fix_hint": "round cliff"},
                        {"severity": "minor", "tile_x": 14, "tile_y": 14, "reason": "extra bush", "fix_hint": "trim bush"},
                    ],
                }

            report, _, _ = self._run_workflow_with_stubs(
                WORKFLOW_DIR / "overworld_hillclimb_workflow.py",
                {
                    "target_areas": ["0x40"],
                    "staging_dir": str(staging),
                    "max_rounds": 4,
                    "beam_width": 2,
                    "min_improvement": 0.03,
                    "target_score": 0.92,
                },
                mutator,
                critic,
            )
            self.assertEqual(report["workflow"], "overworld_hillclimb")
            self.assertEqual(len(report["rounds"]), 2)
            self.assertEqual(report["rounds"][-1]["stop_reason"], "plateau")
            self.assertTrue(Path(report["final_contact_sheet"]).is_file())
            # Round 2 mutator prompts must contain compressed top-3 feedback (never all 4 defects)
            round2_prompts = [p for p in prompts_seen if "round 2" in p]
            self.assertTrue(round2_prompts)
            self.assertIn("fix top 3 defect(s)", round2_prompts[0])
            self.assertNotIn("extra bush", round2_prompts[0])

    def test_extract_gate_defects_handles_world_topology_json(self) -> None:
        topo_payload = {
            "status": "failed",
            "errors": ["Part 0 containment leak: 0x2E"],
            "checks": {
                "minish_portal_connectivity": {
                    "blocked_65_tiles_woods": [{"map_id": "0x29", "tx": 14, "ty": 22}],
                    "narrow_65_corridors_woods": [],
                },
                "isolated_exit_yards": {
                    "hazards": [
                        {
                            "exit_id": 14,
                            "exit_hex": "0x0E",
                            "map_id": "0x18",
                            "foot_tile": [49, 4],
                            "classification": "TRAPPED_MINISH_STRIPPED",
                        }
                    ]
                },
            },
        }
        err_count, defects = hc.extract_gate_defects_from_json(topo_payload, "topology")
        self.assertEqual(err_count, 3)
        self.assertEqual(len(defects), 3)
        coords = {(d["tile_x"], d["tile_y"]) for d in defects}
        self.assertIn((14, 22), coords)
        self.assertIn((49, 4), coords)
        self.assertIn((0, 0), coords)


if __name__ == "__main__":
    unittest.main()

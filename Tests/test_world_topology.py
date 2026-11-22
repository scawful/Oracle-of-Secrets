#!/usr/bin/env python3
"""Unit and integration tests for Scripts/Build/check_world_topology.py."""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_BUILD = str(ROOT / "Scripts" / "Build")
SCRIPTS_TOOLS = str(ROOT / "Scripts" / "Tools")
for _p in (SCRIPTS_BUILD, SCRIPTS_TOOLS):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import check_intro_containment as cic  # noqa: E402
import check_overworld_seams as cos  # noqa: E402
import check_world_topology as cwt  # noqa: E402
import scene_intent_common as sic  # noqa: E402

B68_1_ROM = Path(
    "/Users/scawful/src/hobby/oracle-of-secrets-scratch/"
    "b68-1-unified-20261122/release/oracle-of-secrets-v0.9.0-b68.1.sfc"
)


def _blank_grid(fill: int = 1, w: int = 32, h: int = 32) -> list[list[int]]:
    return [[fill for _ in range(w)] for _ in range(h)]


def _write_fake_asm_root(
    tmp_dir: Path,
    *,
    retain_lw_minish: bool = True,
    open_intro_leak_34_east: bool = False,
) -> Path:
    """Create minimal ASM tree in tmp_dir for isolated ASM parser tests."""
    masks_dir = tmp_dir / "Masks"
    ow_dir = tmp_dir / "Overworld"
    so_dir = ow_dir / "special_overworld"
    sprites_dir = tmp_dir / "Sprites" / "NPCs"
    masks_dir.mkdir(parents=True, exist_ok=True)
    so_dir.mkdir(parents=True, exist_ok=True)
    sprites_dir.mkdir(parents=True, exist_ok=True)

    cmp_line = (
        "  CMP.b #$06 : BCC .refresh             ; keep Minish ($05) across LW cave/house exits"
        if retain_lw_minish
        else "  CMP.b #$05 : BCC .refresh             ; BUG: strips Minish ($05) on LW exit"
    )
    (masks_dir / "gbc_form.asm").write_text(
        f"""LoadOverworld_CheckForGbcLink:
{{
  LDA.w !CurrentMask : BEQ +
  CMP.b #$08 : BEQ .refresh
  CMP.b #$0A : BEQ .refresh
{cmp_line}
  +
  LDA.l SavedWorld : BEQ .return_lw
    RTL
  .return_lw
  STZ.w $02B2
  .refresh
  JSL Palette_ArmorAndGloves
  .done
  RTL
}}
""",
        encoding="utf-8",
    )

    real_edge = (ROOT / "Overworld" / "special_overworld" / "edge_guard.asm").read_text(encoding="utf-8")
    if open_intro_leak_34_east:
        real_edge = real_edge.replace(
            "db !EG_L|!EG_D|!EG_U                    ; $34: Loom Beach NE",
            "db !EG_ALL                               ; $34: LEAK EAST TO $35",
        )
    (so_dir / "edge_guard.asm").write_text(real_edge, encoding="utf-8")

    # Minimal stubs so check_intro_containment.verify_asm_gates passes on synthetic ASM root
    (ow_dir / "ZSCustomOverworld.asm").write_text("JSL.l Oracle_LyraEdgeGuard\n", encoding="utf-8")
    (ow_dir / "kalyxo_boat.asm").write_text(
        "Boat_TravelBlocked:\n  LDA.l GameState : LDA.l StoryProgress2 : AND.b #!Story2_Part0Storm\n}\n",
        encoding="utf-8",
    )
    (sprites_dir / "deku_scrub.asm").write_text(
        "Sprite_DekuScrub_Prep:\n  LDA.b $1B : CMP.b #$2E : CMP.b #$2F : LDA.l GameState : LDA.l $7EF37A : AND.b #!Crystal_D2_TailPalace : STZ.w SprState, X\nSprite_DekuScrub_Main:\n",
        encoding="utf-8",
    )
    return tmp_dir


def _build_synthetic_part0_world(
    *,
    intro_perms: tuple[int, ...] | None = None,
) -> cwt.SyntheticOverworldContext:
    """Build a synthetic 192-map world covering Part 0 + Woods + endgame maps."""
    tile16_quads = {
        0: (0x00, 0x00, 0x00, 0x00),  # walkable ground
        1: (0x01, 0x01, 0x01, 0x01),  # solid wall
        2: (0x64, 0x00, 0x00, 0x00),  # Minish portal
        3: (0x65, 0x65, 0x65, 0x65),  # pure Minish corridor
    }
    area_grids: dict[int, list[list[int]]] = {}
    for m in cic.ALLOWED_INTRO_MAPS | {0x35, 0x2E, 0x2F, 0x0B}:
        area_grids[m] = _blank_grid(0)  # open walkable 32x32 map

    # Woods areas ($18, $28, $29) with connected portals and pure 0x65 paths
    for m in (0x18, 0x28, 0x29):
        g = _blank_grid(0)
        g[5][5] = 2
        g[6][5] = 3
        g[7][5] = 2
        area_grids[m] = g

    if intro_perms is None:
        intro_perms = cic.parse_intro_permissions(ROOT)

    return cwt.SyntheticOverworldContext(
        capacity=192,
        area_grids=area_grids,
        tile16_quads=tile16_quads,
        intro_perms=intro_perms,
    )


class TestExactThreeProbeCollision(unittest.TestCase):
    def test_bank07_probe_offsets_and_8px_narrow_vs_16px_corridor(self) -> None:
        # 2x2 Tile16 synthetic strip (32x32 px):
        # Row 0..1: col 0 = solid/walkable, col 1 = solid/walkable
        # Build a 1-Tile8 (8px) gap vs a 2-Tile8 (16px) corridor!
        # Tile16 (0,0) = [01, 00, 01, 00] -> left 8px solid, right 8px open
        # Tile16 (1,0) = [01, 01, 01, 01] -> all solid -> only 8px wide gap!
        tile16_8px_gap = {
            (0, 0): (0x01, 0x00, 0x01, 0x00),
            (1, 0): (0x01, 0x01, 0x01, 0x01),
            (0, 1): (0x00, 0x00, 0x00, 0x00),
            (1, 1): (0x00, 0x00, 0x00, 0x00),
        }

        def sample_gap(px: int, py: int) -> tuple[int, tuple[int, int, int, int]]:
            qt = tile16_8px_gap[(px // 16, py // 16)]
            q = ((py & 8) >> 2) | ((px & 8) >> 3)
            return qt[q], qt

        # Moving up into y=8..15 from body at (gx=1, gy=2 -> lx=8, ly=8):
        # 3-probe up at ly-1 = 7 checks (8,15), (16,15), (23,15): (16,15) hits 0x01 -> BLOCKED!
        self.assertFalse(cwt.can_step_8px(sample_gap, gx=1, gy=2, direction="up", mode="normal", dims8=(4, 4)))
        ok_px, probes = cwt.check_3probe_pixel_probes(sample_gap, lx=8, ly=7, direction="up", mode="normal")
        self.assertFalse(ok_px)
        self.assertTrue(probes[0]["passable"])   # x=8 (col 1 = 0x00)
        self.assertFalse(probes[1]["passable"])  # x=16 (col 2 = 0x01)
        self.assertFalse(probes[2]["passable"])  # x=23 (col 2 = 0x01)

        # Now widen (1,0) to [00, 01, 00, 01] so col 1 (0x00) + col 2 (0x00) form a 16px corridor!
        tile16_16px_corridor = {
            (0, 0): (0x01, 0x00, 0x01, 0x00),
            (1, 0): (0x00, 0x01, 0x00, 0x01),
            (0, 1): (0x00, 0x00, 0x00, 0x00),
            (1, 1): (0x00, 0x00, 0x00, 0x00),
        }

        def sample_corridor(px: int, py: int) -> tuple[int, tuple[int, int, int, int]]:
            qt = tile16_16px_corridor[(px // 16, py // 16)]
            q = ((py & 8) >> 2) | ((px & 8) >> 3)
            return qt[q], qt

        self.assertTrue(cwt.can_step_8px(sample_corridor, gx=1, gy=2, direction="up", mode="normal", dims8=(4, 4)))
        ok_px2, probes2 = cwt.check_3probe_pixel_probes(sample_corridor, lx=8, ly=7, direction="up", mode="normal")
        self.assertTrue(ok_px2)
        self.assertTrue(all(p["passable"] for p in probes2))

    def test_minish_tile_all_quadrants_and_modes(self) -> None:
        # Allowed: {0x65, 0x48, 0x00, 0x01, 0x02} with walk_count >= 2 ({0x65, 0x48, 0x00})
        self.assertTrue(cwt.minish_tile_all_quadrants((0x65, 0x65, 0x65, 0x65)))
        self.assertTrue(cwt.minish_tile_all_quadrants((0x48, 0x65, 0x48, 0x65)))
        self.assertTrue(cwt.minish_tile_all_quadrants((0x02, 0x65, 0x02, 0x65)))
        self.assertTrue(cwt.minish_tile_all_quadrants((0x01, 0x00, 0x65, 0x02)))

        # Blocked: single-corner (walk_count=1 < 2), or water/bush/pit mixed
        self.assertFalse(cwt.minish_tile_all_quadrants((0x02, 0x02, 0x02, 0x65)))
        self.assertFalse(cwt.minish_tile_all_quadrants((0x08, 0x65, 0x08, 0x65)))
        self.assertFalse(cwt.minish_tile_all_quadrants((0x50, 0x65, 0x50, 0x65)))
        self.assertFalse(cwt.minish_tile_all_quadrants((0x20, 0x65, 0x65, 0x65)))

        # Mode matrix on a pure Minish tile, bush tile, and Zora rough water tile
        self.assertFalse(cwt.is_quadrant_passable(0x65, (0x65, 0x65, 0x65, 0x65), "normal"))
        self.assertFalse(cwt.is_quadrant_passable(0x65, (0x65, 0x65, 0x65, 0x65), "normal_cut"))
        self.assertTrue(cwt.is_quadrant_passable(0x65, (0x65, 0x65, 0x65, 0x65), "minish_nocut"))
        self.assertFalse(cwt.is_quadrant_passable(0x65, (0x02, 0x02, 0x02, 0x65), "minish_nocut"))

        self.assertFalse(cwt.is_quadrant_passable(0x50, (0x50, 0x50, 0x50, 0x50), "normal"))
        self.assertTrue(cwt.is_quadrant_passable(0x50, (0x50, 0x50, 0x50, 0x50), "normal_cut"))
        self.assertFalse(cwt.is_quadrant_passable(0x50, (0x50, 0x50, 0x50, 0x50), "minish_nocut"))

        self.assertFalse(cwt.is_quadrant_passable(0x08, (0x08, 0x08, 0x08, 0x08), "normal"))
        self.assertTrue(cwt.is_quadrant_passable(0x08, (0x08, 0x08, 0x08, 0x08), "zora_swim"))
        self.assertTrue(cwt.is_quadrant_passable(0x6C, (0x6C, 0x6C, 0x6C, 0x6C), "zora_swim"))
        self.assertFalse(cwt.is_quadrant_passable(0x6C, (0x6C, 0x6C, 0x6C, 0x6C), "normal_cut"))


class TestSyntheticWorldTopology(unittest.TestCase):
    def test_blocked_65_and_split_portals_caught_in_woods(self) -> None:
        # Map 0x28 has a single-corner blocked $65 tile AND portals split by a solid wall
        g28 = _blank_grid(0)
        g28[4][4] = 2    # Portal A
        g28[10] = [1] * 32  # Solid horizontal wall splitting map 0x28
        g28[20][20] = 2  # Portal B
        g28[15][15] = 4  # Blocked $65 tile (0x02, 0x02, 0x02, 0x65)

        ctx = cwt.SyntheticOverworldContext(
            capacity=192,
            area_grids={
                0x18: _blank_grid(0),
                0x28: g28,
                0x29: _blank_grid(0),
                **{m: _blank_grid(0) for m in cic.ALLOWED_INTRO_MAPS},
            },
            tile16_quads={
                0: (0x00, 0x00, 0x00, 0x00),
                1: (0x01, 0x01, 0x01, 0x01),
                2: (0x64, 0x00, 0x00, 0x00),
                3: (0x65, 0x65, 0x65, 0x65),
                4: (0x02, 0x02, 0x02, 0x65),
            },
            intro_perms=cic.parse_intro_permissions(ROOT),
        )
        rep = cwt.analyze_world_topology(ctx, asm_root=ROOT)
        cb = rep["checks"]["minish_portal_connectivity"]
        self.assertFalse(cb["passed"])
        self.assertEqual(len(cb["blocked_65_tiles_woods"]), 1)
        self.assertEqual(cb["blocked_65_tiles_woods"][0]["map_id"], "0x28")
        self.assertTrue(any("0x28" in err for err in cb["errors"]))

    def test_part0_containment_catches_intro_permission_leak(self) -> None:
        # Valid Part 0 permissions pass with 0 leaks
        ctx_ok = _build_synthetic_part0_world()
        rep_ok = cwt.analyze_world_topology(ctx_ok, asm_root=ROOT)
        self.assertTrue(rep_ok["checks"]["part0_intro_containment"]["passed"])
        self.assertEqual(rep_ok["checks"]["part0_intro_containment"]["disallowed_leaks"], [])

        # Mutate $34 East permission bit -> leaks into $35!
        leaked_perms = list(cic.parse_intro_permissions(ROOT))
        leaked_perms[0x34] |= cos.EG_R
        ctx_leak = _build_synthetic_part0_world(intro_perms=tuple(leaked_perms))
        rep_leak = cwt.analyze_world_topology(ctx_leak, asm_root=ROOT)
        ca = rep_leak["checks"]["part0_intro_containment"]
        self.assertFalse(ca["passed"])
        self.assertIn("0x35", ca["disallowed_leaks"])

    def test_isolated_exit_yard_safe_vs_trapped_and_exports(self) -> None:
        # Build synthetic map 0x18 with:
        # - Main yard (left half) containing a $64 portal at (6, 6)
        # - Solid vertical wall at col 14 separating main yard from an isolated fenced yard
        # - Isolated fenced yard at cols 15..19, rows 4..8 (closed on all sides except a 16px-wide
        #   Minish bridge tile at (14, 6) = pure 0x65!)
        # - Exit ID 14 at foot=(17, 4) inside the isolated yard
        g18 = _blank_grid(0)
        for y in range(2, 11):
            for x in range(14, 21):
                if x in (14, 20) or y in (2, 3, 9, 10):
                    g18[y][x] = 1
        g18[6][14] = 3  # 16px-wide Minish-only bridge through wall!
        g18[6][6] = 2   # $64 portal in main yard

        exits = [{
            "exit_id": 14,
            "room_id": 0x00F2,
            "map_id": 0x18,
            "parent_id": 0x18,
            "size": 0,
            "door_type_1": 0,
            "door_type_2": 0,
            "foot_tile_x": 17,
            "foot_tile_y": 4,
        }]

        with tempfile.TemporaryDirectory(prefix="oos-world-graph-") as td:
            tmp = Path(td)
            safe_asm = _write_fake_asm_root(tmp / "safe_asm", retain_lw_minish=True)
            bad_asm = _write_fake_asm_root(tmp / "bad_asm", retain_lw_minish=False)

            woods_open = _blank_grid(0)
            woods_open[5][5] = 2
            woods_open[6][5] = 3
            woods_open[7][5] = 2

            base_grids = {m: _blank_grid(0) for m in cic.ALLOWED_INTRO_MAPS}
            base_grids[0x18] = g18
            base_grids[0x28] = woods_open
            base_grids[0x29] = woods_open
            tile16_quads = {
                0: (0x00, 0x00, 0x00, 0x00),
                1: (0x01, 0x01, 0x01, 0x01),
                2: (0x64, 0x00, 0x00, 0x00),
                3: (0x65, 0x65, 0x65, 0x65),
            }

            ctx_safe = cwt.SyntheticOverworldContext(
                capacity=192,
                area_grids=base_grids,
                tile16_quads=tile16_quads,
                exits=exits,
            )
            rep_safe = cwt.analyze_world_topology(ctx_safe, asm_root=safe_asm, strict_asm=True, include_graph=True)
            cc_safe = rep_safe["checks"]["isolated_exit_yards"]
            self.assertTrue(cc_safe["passed"])
            self.assertTrue(rep_safe["asm_minish_retention"]["lw_minish_retained"])
            self.assertEqual(len(cc_safe["dependencies"]), 1)
            self.assertEqual(cc_safe["dependencies"][0]["exit_id"], 14)
            self.assertEqual(cc_safe["dependencies"][0]["classification"], "SAFE_REQUIRES_MINISH_RETENTION")
            self.assertEqual(cc_safe["hazards"], [])

            # Test .dot and .json exports
            dot_text = cwt.export_topology_dot(rep_safe)
            self.assertIn("digraph WorldTopology {", dot_text)
            self.assertIn("SAFE_REQUIRES_MINISH_RETENTION", dot_text)
            self.assertIn("minish_portal", dot_text)

            dot_path = tmp / "world.dot"
            json_path = tmp / "world.json"
            dot_path.write_text(dot_text, encoding="utf-8")
            json_path.write_text(json.dumps(rep_safe), encoding="utf-8")
            loaded = json.loads(json_path.read_text(encoding="utf-8"))
            self.assertEqual(loaded["status"], "passed")
            self.assertGreater(loaded["graph"]["node_count"], 0)
            self.assertGreater(loaded["graph"]["edge_count"], 0)

            # Now test stripped Minish ASM -> TRAPPED_MINISH_STRIPPED hazard!
            rep_bad = cwt.analyze_world_topology(ctx_safe, asm_root=bad_asm, strict_asm=True)
            cc_bad = rep_bad["checks"]["isolated_exit_yards"]
            self.assertFalse(cc_bad["passed"])
            self.assertFalse(rep_bad["asm_minish_retention"]["lw_minish_retained"])
            self.assertEqual(len(cc_bad["hazards"]), 1)
            self.assertEqual(cc_bad["hazards"][0]["exit_id"], 14)
            self.assertEqual(cc_bad["hazards"][0]["classification"], "TRAPPED_MINISH_STRIPPED")


class TestIntegrationB681Rom(unittest.TestCase):
    def test_real_rom_topology_and_cli_exports(self) -> None:
        if not B68_1_ROM.is_file():
            self.skipTest(f"Integration ROM absent: {B68_1_ROM}")

        rom = sic.load_rom_bytes(B68_1_ROM)
        ctx = cos.OverworldContext(rom, root=ROOT)
        rep = cwt.analyze_world_topology(ctx, asm_root=ROOT, strict_asm=True)

        self.assertEqual(rep["status"], "passed", msg=f"Errors: {rep['errors']}")
        self.assertLess(rep["elapsed_ms"], 3000.0)

        # (a) Part 0 Intro Containment: 0 leaks, 13/13 approved maps, endgame unreachable
        ca = rep["checks"]["part0_intro_containment"]
        self.assertTrue(ca["passed"])
        self.assertEqual(ca["disallowed_leaks"], [])
        self.assertEqual(ca["missing_approved_maps"], [])
        self.assertEqual(len(ca["reachable_maps"]), 13)
        for endgame_hex in ("0x2E", "0x35", "0x36", "0x2F", "0x0B", "0x28", "0x29"):
            self.assertTrue(ca["endgame_unreachable"][endgame_hex], f"{endgame_hex} leaked in Part 0")

        # (b) Minish Portals & Corridors: 0 blocked $65, all 11 portals in Woods connected
        cb = rep["checks"]["minish_portal_connectivity"]
        self.assertTrue(cb["passed"])
        self.assertEqual(cb["blocked_65_tiles_woods"], [])
        self.assertEqual(cb["narrow_65_corridors_woods"], [])
        self.assertEqual(cb["total_target_portals"], 11)
        self.assertEqual(cb["connected_target_portals"], 11)
        for area_rep in cb["woods_areas"]:
            self.assertTrue(area_rep["single_minish_component"], msg=f"Woods area split: {area_rep}")

        # (c) Isolated Exit-Yard Audit: exit_id=14 safe with 06cb3bed CMP.b #$06 fix
        asm = rep["asm_minish_retention"]
        self.assertTrue(asm["lw_minish_retained"])
        self.assertIn("CMP.b #$06", asm["guard_detail"])

        cc = rep["checks"]["isolated_exit_yards"]
        self.assertTrue(cc["passed"])
        self.assertEqual(cc["hazards"], [])
        ex14 = [d for d in cc["dependencies"] if d["exit_id"] == 14]
        self.assertEqual(len(ex14), 1)
        self.assertEqual(ex14[0]["room_id"], "0x00F2")
        self.assertEqual(ex14[0]["foot_tile"], [49, 4])
        self.assertEqual(ex14[0]["norm_comp"], 60)
        self.assertGreater(ex14[0]["minish_comp"], 60)
        self.assertEqual(ex14[0]["classification"], "SAFE_REQUIRES_MINISH_RETENTION")

        # CLI integration: --json --timing --strict --strict-asm --export-dot --export-json
        with tempfile.TemporaryDirectory(prefix="oos-topo-cli-") as td:
            tmp = Path(td)
            dot_out = tmp / "topology.dot"
            json_out = tmp / "topology.json"
            proc = subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "Scripts" / "Build" / "check_world_topology.py"),
                    "--rom",
                    str(B68_1_ROM),
                    "--asm-root",
                    str(ROOT),
                    "--json",
                    "--timing",
                    "--strict",
                    "--strict-asm",
                    "--export-dot",
                    str(dot_out),
                    "--export-json",
                    str(json_out),
                ],
                cwd=str(ROOT),
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc.returncode, 0, msg=f"STDERR:\n{proc.stderr}\nSTDOUT:\n{proc.stdout}")
            cli_rep = json.loads(proc.stdout)
            self.assertEqual(cli_rep["status"], "passed")
            self.assertLess(cli_rep["elapsed_ms"], 3000.0)
            self.assertTrue(dot_out.is_file() and dot_out.stat().st_size > 1000)
            self.assertTrue(json_out.is_file() and json_out.stat().st_size > 1000)
            dot_content = dot_out.read_text(encoding="utf-8")
            self.assertTrue(dot_content.startswith("digraph WorldTopology {"))
            self.assertIn("SAFE_REQUIRES_MINISH_RETENTION", dot_content)


if __name__ == "__main__":
    unittest.main()

"""Unit tests for the 3-layer Oracle Dungeon Design Scorer."""

from __future__ import annotations

import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest import mock

TESTS_DIR = Path(__file__).resolve().parent
ROOMS_DIR = TESTS_DIR.parent
for _p in (ROOMS_DIR, TESTS_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))
import alttp_room_corpus as corpus_mod
import dungeon_design_scorer as scorer_mod
from test_alttp_room_corpus import _make_blank_tile_rows, _synth_room_bundle

REPO_ROOT = Path(__file__).resolve().parents[3]
FROZEN_CORPUS = REPO_ROOT / "Data" / "benchmarks" / "alttp_vanilla_corpus.json"


def _load_or_build_min_corpus() -> dict:
    if FROZEN_CORPUS.exists():
        return json.loads(FROZEN_CORPUS.read_text(encoding="utf-8"))
    # Minimal fallback synthetic corpus matching schema if run in isolation
    base_dist = {"count": 10, "p10": 15.0, "p25": 25.0, "p50": 40.0, "p75": 60.0, "p90": 80.0, "mean": 42.0, "std": 15.0}
    metrics = {m: dict(base_dist) for m in corpus_mod.ROOM_NUMERIC_METRICS}
    metrics["interior_walkable_ratio"] = {"count": 10, "p10": 0.4, "p25": 0.55, "p50": 0.65, "p75": 0.75, "p90": 0.85, "mean": 0.65, "std": 0.1}
    return {
        "rom_sha256": "0" * 64,
        "tier_progression_summary": {
            "intro": {"mean_difficulty": 4.0, "min_difficulty": 4.0, "max_difficulty": 4.0, "dungeons": ["hc"]},
            "early": {"mean_difficulty": 4.2, "min_difficulty": 3.5, "max_difficulty": 4.6, "dungeons": ["ep"]},
            "mid": {"mean_difficulty": 5.6, "min_difficulty": 4.4, "max_difficulty": 6.2, "dungeons": ["pod"]},
            "late": {"mean_difficulty": 7.0, "min_difficulty": 6.2, "max_difficulty": 7.6, "dungeons": ["ip"]},
            "endgame": {"mean_difficulty": 8.5, "min_difficulty": 8.5, "max_difficulty": 8.5, "dungeons": ["gt"]},
        },
        "baselines": {
            "by_role": {r: {"room_count": 10, "metrics": metrics} for r in ("puzzle_room", "combat_arena", "entrance", "boss", "hub")},
            "by_tier": {"mid": {"room_count": 10, "metrics": metrics}},
            "by_tier_role": {},
        },
    }


class DungeonDesignScorerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.corpus = _load_or_build_min_corpus()

    def test_l1_tag_prereqs_and_oracle_custom_exemptions(self):
        # 1. Vanilla kill_shutter tag 0x01 with 0 enemies -> L1 error
        d1, t1, r1 = _synth_room_bundle(0x010, tag1=0x01, sprites=[])
        f_bad = corpus_mod.extract_room_features(0x010, d1, t1, r1, dungeon_id="D3", tier="mid", is_oracle=True)

        # 2. Oracle custom Somaria Socket 0x24 + CustomTag 0x39 + D4 Water Gate 0x1A -> MUST NOT trigger L1 error
        d2, t2, r2 = _synth_room_bundle(0x011, tag1=0x24, tag2=0x39, sprites=[], has_custom_collision=True)
        d3, t3, r3 = _synth_room_bundle(0x012, tag1=0x1A, sprites=[])
        f_cust = corpus_mod.extract_room_features(0x011, d2, t2, r2, dungeon_id="D3", tier="mid", is_oracle=True)
        f_wat = corpus_mod.extract_room_features(0x012, d3, t3, r3, dungeon_id="D3", tier="mid", is_oracle=True)

        # 3. Sprite slot overflow (>=15 -> error)
        d4, t4, r4 = _synth_room_bundle(
            0x013,
            sprites=[{"sprite_id": "0x24", "name": "Moblin", "key_drop": 0} for _ in range(15)],
        )
        f_spr = corpus_mod.extract_room_features(0x013, d4, t4, r4, dungeon_id="D3", tier="mid", is_oracle=True)

        summary = corpus_mod.compute_dungeon_summary("D3", "Kalyxo", "mid", [f_bad, f_cust, f_wat, f_spr], [0x010])
        l1 = scorer_mod.evaluate_layer1_invariants(summary, [f_bad, f_cust, f_wat, f_spr])

        codes_by_room = {(f["room_hex"], f["code"]): f["severity"] for f in l1}
        self.assertEqual(codes_by_room.get(("0x010", "L1_TAG_PREREQ_MISSING")), "error")
        self.assertEqual(codes_by_room.get(("0x013", "L1_SPRITE_SLOT_OVERFLOW")), "error")
        self.assertNotIn(("0x011", "L1_TAG_PREREQ_MISSING"), codes_by_room)
        self.assertNotIn(("0x012", "L1_TAG_PREREQ_MISSING"), codes_by_room)

    def test_l2_oracle_ceiling_exemption_protects_complex_healthy_rooms(self):
        # High object count (180 objects) + Oracle custom tag + healthy 65% floor -> style score stays high
        objs = [{"object_id": "0x050"} for _ in range(180)]
        d_c, t_c, r_c = _synth_room_bundle(0x050, tag1=0x24, objects=objs, sprites=[{"sprite_id": "0x24", "name": "Moblin", "key_drop": 0}] * 3, has_custom_collision=True)
        feat = corpus_mod.extract_room_features(0x050, d_c, t_c, r_c, dungeon_id="D6", tier="late", is_oracle=True)
        res = scorer_mod.score_room_style(feat, self.corpus, ref_tier="late")
        self.assertTrue(res["oracle_ceiling_exemption_applied"])
        self.assertGreaterEqual(res["metric_subscores"]["objects_total"], 90.0)
        self.assertGreaterEqual(res["metric_subscores"]["complexity_score"], 90.0)

    def test_l3_separates_justified_divergences_from_actionable_smells(self):
        # Room A: justified Oracle custom tag + custom collision + high detail on clean floor
        # Room B: cramped 15% walkable floor with 7 clone enemies (OVER_CROWDED_FLOOR + ENEMY_CLONE_SPAM)
        # Room C: inert empty non-safe room (UNDER_POPULATED_OR_EMPTY_ROOM)
        cramped_grid = [[0x01] * 64 for _ in range(64)]
        for y in range(10, 14):
            for x in range(10, 22):
                cramped_grid[y][x] = 0x00  # tiny walkable strip inside quadrant 0
        cramped_rows = [bytes(row).hex() for row in cramped_grid]

        spec = {
            "dungeon_id": "SOW",
            "name": "Shrine of Wisdom",
            "tier": "shrine",
            "ref_tier": "early",
            "room_specs": {
                0x100: {"room_id": 0x100, "name": "Entrance Custom", "type": "entrance"},
                0x101: {"room_id": 0x101, "name": "Cramped Spam", "type": "normal"},
                0x102: {"room_id": 0x102, "name": "Empty Inert", "type": "normal"},
            },
            "room_ids": [0x100, 0x101, 0x102],
            "entrances": [0x100],
            "bosses": set(),
            "minibosses": set(),
        }
        d0, t0, rom = _synth_room_bundle(
            0x100,
            name="Entrance Custom",
            tag1=0x21,
            objects=[{"object_id": "0x050"}] * 160 + [{"object_id": "0x092"}],
            doors=[
                {"direction": "East", "type_id": "0x00", "type": "Normal Door", "position": 7},
                {"direction": "South", "type_id": "0x00", "type": "Normal Door", "position": 7},
            ],
            sprites=[{"sprite_id": "0x24", "name": "Moblin", "key_drop": 0}] * 2,
            has_custom_collision=True,
        )
        d1, t1, _ = _synth_room_bundle(
            0x101,
            name="Cramped Spam",
            doors=[{"direction": "West", "type_id": "0x00", "type": "Normal Door", "position": 1}],
            sprites=[{"sprite_id": "0x24", "name": "Moblin", "key_drop": 0} for _ in range(7)],
            upper_rows=cramped_rows,
        )
        d2, t2, _ = _synth_room_bundle(
            0x102,
            name="Empty Inert",
            objects=[{"object_id": "0x001"}] * 4,
            doors=[{"direction": "North", "type_id": "0x00", "type": "Normal Door", "position": 1}],
            sprites=[],
        )

        scored = scorer_mod.score_oracle_dungeon(
            spec,
            {0x100: (d0, t0), 0x101: (d1, t1), 0x102: (d2, t2)},
            rom,
            self.corpus,
            custom_vectors={0xD0},
        )
        j_codes = {j["code"] for j in scored["layer3_divergences"]["justified_oracle_divergences"]}
        s_codes = {(s["room_hex"], s["code"]) for s in scored["layer3_divergences"]["actionable_design_smells"]}
        self.assertIn("ORACLE_CUSTOM_TAG_SYSTEM", j_codes)
        self.assertIn("ORACLE_CUSTOM_TILE_MECHANIC", j_codes)
        self.assertIn("ORACLE_HIGHER_ROOM_DETAIL", j_codes)
        self.assertIn(("0x101", "OVER_CROWDED_FLOOR"), s_codes)
        self.assertIn(("0x101", "ENEMY_CLONE_SPAM"), s_codes)
        self.assertIn(("0x102", "UNDER_POPULATED_OR_EMPTY_ROOM"), s_codes)

    def test_type2_collision_torches_and_poltergeist_subtypes_not_false_positives(self):
        # Room A: tag1=0x3E Light Torches with Type-2 torch collision cells 0xC0..0xC3 (no 0x11C object) -> MUST NOT error
        d_torch, t_torch, rom = _synth_room_bundle(
            0x0B9,
            tag1=0x3E,
            type_counts_upper=[
                {"type": "0x00", "cells": 4080},
                {"type": "0xC0", "cells": 4},
                {"type": "0xC1", "cells": 4},
                {"type": "0xC2", "cells": 4},
                {"type": "0xC3", "cells": 4},
            ],
        )
        # Room B: 9 Poltergeist sprites (0xEF) across 5 distinct haunted furniture subtypes -> NO ENEMY_CLONE_SPAM
        polter_sprites = [
            {"sprite_id": "0xEF", "name": "EF", "subtype": sub, "key_drop": 0}
            for sub in (0, 0, 0, 6, 16, 17, 17, 18, 19)
        ]
        d_polter, t_polter, _ = _synth_room_bundle(
            0x0CB,
            doors=[{"direction": "North", "type_id": "0x00", "type": "Normal Door", "position": 0}],
            sprites=polter_sprites,
        )
        f_torch = corpus_mod.extract_room_features(0x0B9, d_torch, t_torch, rom, dungeon_id="D6", tier="late", is_oracle=True)
        f_polter = corpus_mod.extract_room_features(0x0CB, d_polter, t_polter, rom, dungeon_id="D5", tier="mid", is_oracle=True)

        summary = corpus_mod.compute_dungeon_summary("D5", "Glacia", "mid", [f_torch, f_polter], [0x0B9])
        l1 = scorer_mod.evaluate_layer1_invariants(summary, [f_torch, f_polter])
        self.assertEqual([f for f in l1 if f["code"] == "L1_TAG_PREREQ_MISSING"], [])

        tier_eval = scorer_mod.evaluate_tier_alignment(summary["difficulty_index"], self.corpus, tier="mid", ref_tier="mid")
        l3 = scorer_mod.classify_layer3_divergences(summary, [f_torch, f_polter], {}, l1, tier_eval, self.corpus, tier="mid", ref_tier="mid")
        self.assertEqual([s for s in l3["actionable_design_smells"] if s["code"] == "ENEMY_CLONE_SPAM"], [])

    def test_per_tag_slot_exemption_and_diff_mode(self):
        # 1. Per-tag-slot exemption: Oracle custom tag1=0x24 MUST NOT mask broken vanilla kill tag2=0x01
        d_mixed, t_mixed, rom = _synth_room_bundle(0x040, tag1=0x24, tag2=0x01, sprites=[])
        f_mixed = corpus_mod.extract_room_features(0x040, d_mixed, t_mixed, rom, dungeon_id="D4", tier="mid", is_oracle=True)
        summary_m = corpus_mod.compute_dungeon_summary("D4", "Zora", "mid", [f_mixed], [0x040])
        l1_m = scorer_mod.evaluate_layer1_invariants(summary_m, [f_mixed])
        self.assertEqual([f["severity"] for f in l1_m if f["code"] == "L1_TAG_PREREQ_MISSING"], ["error"])

        # 2. Before vs After diff mode tracks resolved findings & deltas
        spec = {
            "dungeon_id": "D2",
            "name": "Tail Palace",
            "tier": "early",
            "ref_tier": "early",
            "room_specs": {0x05F: {"room_id": 0x05F, "name": "Entrance", "type": "entrance"}},
            "room_ids": [0x05F],
            "entrances": [0x05F],
            "bosses": set(),
            "minibosses": set(),
        }
        d_before, t_before, _ = _synth_room_bundle(
            0x05F,
            tag1=0x00,
            sprites=[{"sprite_id": "0x24", "name": "BlueMiri", "key_drop": 0} for _ in range(14)],
        )
        d_after, t_after, _ = _synth_room_bundle(
            0x05F,
            tag1=0x00,
            sprites=[{"sprite_id": "0x05", "name": "HelmetChuchu", "key_drop": 0} for _ in range(3)],
        )
        b_dun = scorer_mod.score_oracle_dungeon(spec, {0x05F: (d_before, t_before)}, rom, self.corpus)
        a_dun = scorer_mod.score_oracle_dungeon(spec, {0x05F: (d_after, t_after)}, rom, self.corpus)
        diff = scorer_mod.compute_diff_report(
            {"rom_path": "before.sfc", "rom_sha256": "a" * 64, "dungeons": [b_dun]},
            {"rom_path": "after.sfc", "rom_sha256": "b" * 64, "dungeons": [a_dun]},
        )
        drow = diff["dungeons"][0]
        self.assertEqual(drow["delta_sprites"], -11)
        self.assertEqual({f["code"] for f in drow["l1_resolved"]}, {"L1_SPRITE_SLOT_OVERFLOW"})
        self.assertEqual({s["code"] for s in drow["smells_resolved"]}, {"SPRITE_SLOT_PRESSURE", "ENEMY_CLONE_SPAM"})
        self.assertIn("Before vs. After Edit Delta", scorer_mod.render_diff_markdown(diff))

    def test_strict_l1_cli_exit_codes_and_markdown_render(self):
        with TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            rom_path = tmp_path / "dummy.sfc"
            rom_path.write_bytes(b"\x00" * 0x20000)
            corpus_path = tmp_path / "corpus.json"
            corpus_path.write_text(json.dumps(self.corpus), encoding="utf-8")
            dj_path = tmp_path / "dungeons.json"
            dj_path.write_text(json.dumps({
                "dungeons": [{
                    "id": "D1",
                    "name": "Test Grotto",
                    "rooms": [{"id": "0x010", "name": "Broken Kill Room", "type": "entrance"}],
                }]
            }), encoding="utf-8")
            out_md = tmp_path / "score.md"
            out_json = tmp_path / "score.json"

            d_bad, t_bad, _ = _synth_room_bundle(0x010, tag1=0x01, sprites=[])  # L1 error (kill tag, 0 enemies)
            with mock.patch.object(corpus_mod, "fetch_room_z3ed_bundle", return_value=(0x010, d_bad, t_bad)):
                rc_strict = scorer_mod.main([
                    "--rom", str(rom_path),
                    "--corpus", str(corpus_path),
                    "--dungeons-json", str(dj_path),
                    "--dungeon", "D1",
                    "--strict-l1",
                    "--out-md", str(out_md),
                    "--out-json", str(out_json),
                ])
                self.assertEqual(rc_strict, 1)
                self.assertIn("Oracle of Secrets — Dungeon Design & Vanilla ALTTP Parity Benchmark", out_md.read_text())

            d_ok, t_ok, _ = _synth_room_bundle(0x010, tag1=0x00, sprites=[{"sprite_id": "0x24", "name": "Moblin", "key_drop": 0}] * 2)
            with mock.patch.object(corpus_mod, "fetch_room_z3ed_bundle", return_value=(0x010, d_ok, t_ok)):
                rc_clean = scorer_mod.main([
                    "--rom", str(rom_path),
                    "--corpus", str(corpus_path),
                    "--dungeons-json", str(dj_path),
                    "--dungeon", "D1",
                    "--strict-l1",
                    "--out-md", str(out_md),
                ])
                self.assertEqual(rc_clean, 0)

    def test_non_interactive_overlay_and_rail_vectors_do_not_exempt_l1(self):
        # 1. Room with non-interactive custom_collision_cells > 0 and switch_shutter tag must still trigger L1 warning
        d_sw, t_sw, rom = _synth_room_bundle(0x090, tag1=0x16, has_custom_collision=True, sprites=[])
        f_sw = corpus_mod.extract_room_features(0x090, d_sw, t_sw, rom, dungeon_id="D8", tier="late", is_oracle=True)
        f_sw["tiles"]["custom_collision_cells"] = 32
        f_sw["tiles"]["interactive_custom_vector_hit"] = False
        summary_sw = corpus_mod.compute_dungeon_summary("D8", "Sky", "late", [f_sw], [0x090])
        l1_sw = scorer_mod.evaluate_layer1_invariants(summary_sw, [f_sw])
        self.assertIn("L1_TAG_PREREQ_MISSING", {f["code"] for f in l1_sw})

        # 2. Custom vector extraction excludes "rail" and includes "conditional" / "interaction"
        fake_meta = {
            "custom_vectors": {
                "0xB0": {"vector": "0xF100", "kind": "rail"},
                "0x27": {"vector": "0xF200", "kind": "conditional"},
                "0x65": {"vector": "0xF300", "kind": "interaction"},
            }
        }
        with mock.patch.object(scorer_mod.route_audit, "inspect_tile_dispatch", return_value=({}, fake_meta)):
            _, all_vecs, ivecs = scorer_mod._extract_custom_vector_sets(rom, None)
        self.assertEqual(all_vecs, {0xB0, 0x27, 0x65})
        self.assertEqual(ivecs, {0x27, 0x65})

    def test_diff_mode_preserves_duplicate_room_findings_and_membership_deltas(self):
        # Two L1_TAG_PREREQ_MISSING errors on the same room (kill tag1 + torch tag2) must not collide.
        d_dual, t_dual, rom = _synth_room_bundle(0x040, tag1=0x01, tag2=0x3E, sprites=[])
        f_dual = corpus_mod.extract_room_features(0x040, d_dual, t_dual, rom, dungeon_id="D4", tier="mid", is_oracle=True)
        sum_dual = corpus_mod.compute_dungeon_summary("D4", "Zora", "mid", [f_dual], [0x040])
        spec_before = {
            "dungeon_id": "D4",
            "name": "Zora",
            "tier": "mid",
            "ref_tier": "mid",
            "room_specs": {0x040: {"room_id": 0x040, "name": "Dual Broken", "type": "entrance"}},
            "room_ids": [0x040],
            "entrances": [0x040],
            "bosses": set(),
            "minibosses": set(),
        }
        b_dun = scorer_mod.score_oracle_dungeon(spec_before, {0x040: (d_dual, t_dual)}, rom, self.corpus)
        # Resolve torch tag2 while leaving kill tag1 broken
        d_half, t_half, _ = _synth_room_bundle(0x040, tag1=0x01, tag2=0x00, sprites=[])
        d_new, t_new, _ = _synth_room_bundle(0x041, tag1=0x00, sprites=[{"sprite_id": "0x08", "name": "Octorok", "key_drop": 0}])
        spec_after = {
            **spec_before,
            "room_specs": {
                0x040: {"room_id": 0x040, "name": "Half Fixed", "type": "entrance"},
                0x041: {"room_id": 0x041, "name": "Added Wing", "type": "normal"},
            },
            "room_ids": [0x040, 0x041],
        }
        a_dun = scorer_mod.score_oracle_dungeon(spec_after, {0x040: (d_half, t_half), 0x041: (d_new, t_new)}, rom, self.corpus)
        # Add dummy dungeon to verify added/removed tracking
        b_dummy = {**b_dun, "dungeon_id": "D_OLD", "name": "Removed"}
        a_dummy = {**a_dun, "dungeon_id": "D_NEW", "name": "Added"}
        diff = scorer_mod.compute_diff_report(
            {"rom_path": "before.sfc", "rom_sha256": "a" * 64, "dungeons": [b_dun, b_dummy]},
            {"rom_path": "after.sfc", "rom_sha256": "b" * 64, "dungeons": [a_dun, a_dummy]},
        )
        self.assertEqual(diff["dungeons_added"], ["D_NEW"])
        self.assertEqual(diff["dungeons_removed"], ["D_OLD"])
        dd = diff["dungeons"][0]
        self.assertEqual(len(dd["l1_resolved"]), 1)
        self.assertEqual(dd["rooms_added"], ["0x041"])
        self.assertEqual(dd["rooms_removed"], [])
        md = scorer_mod.render_diff_markdown(diff)
        self.assertIn("Dungeon Membership Delta", md)
        self.assertIn("Room Membership Changes", md)


if __name__ == "__main__":
    unittest.main()

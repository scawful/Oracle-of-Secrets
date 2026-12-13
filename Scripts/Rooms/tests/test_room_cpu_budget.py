"""Unit and regression tests for Scripts/Rooms/room_cpu_budget.py.

Requires NO external ROM file, NO Pillow, and NO emulator: uses an in-memory
synthetic 4MB LoROM builder, synthetic WLA `.sym` text, synthetic PC-sample
traces, and synthetic `oos.route-gate.lag.v1` fixtures.
"""
from __future__ import annotations

from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

THIS_DIR = Path(__file__).resolve().parent
ROOMS_DIR = THIS_DIR.parent


def _resolve_repo_root() -> Path:
    for cand in (THIS_DIR.parents[2], Path.cwd()):
        if (cand / "Scripts" / "QA" / "cpu_profiler.py").is_file():
            return cand
    return THIS_DIR.parents[2]


REPO_ROOT = _resolve_repo_root()
for _p in (
    ROOMS_DIR,
    REPO_ROOT / "Scripts" / "QA",
    REPO_ROOT / "Scripts" / "Build",
    REPO_ROOT / "Scripts" / "Generate",
):
    if _p.is_dir() and str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import cpu_profiler  # noqa: E402
import room_cpu_budget as rcb  # noqa: E402


def _write_u16(buf: bytearray, off: int, val: int) -> None:
    buf[off] = val & 0xFF
    buf[off + 1] = (val >> 8) & 0xFF


def _write_u24(buf: bytearray, off: int, val: int) -> None:
    buf[off] = val & 0xFF
    buf[off + 1] = (val >> 8) & 0xFF
    buf[off + 2] = (val >> 16) & 0xFF


class _SyntheticBudgetRom:
    """Minimal 4MB LoROM image in memory for room/screen CPU budget tests."""

    def __init__(self, *, enable_oosr: bool = False) -> None:
        self.rom = bytearray(0x400000)
        # ZS v3 self-parent map for $00..$9F
        self.rom[rcb.PC_ZS_VERSION] = 0x03
        for m in range(0xA0):
            self.rom[rcb.PC_ZS_PARENT_EXPANDED + m] = m

        # Shared empty OW sprite stream at $09:8000 (PC 0x048000)
        self.rom[0x048000] = 0xFF
        for ph_base in rcb.OW_SPR_PTRS_EXPANDED:
            for m in range(0xA0):
                _write_u16(self.rom, ph_base + m * 2, 0x8000)
        self._ow_cursor = 0x8010

        # Legacy UW sprite pointer table at $09:D2B2 (PC 0x04D2B2)
        _write_u16(self.rom, rcb.ROOMS_SPRITE_PTR_PC, 0xD2B2)
        # Empty UW list [sort=0x00, end=0xFF] at $09:8800 (PC 0x048800)
        self.rom[0x048800] = 0x00
        self.rom[0x048801] = 0xFF
        for r in range(rcb.LEGACY_ROOM_COUNT):
            _write_u16(self.rom, 0x04D2B2 + r * 2, 0x8800)
        self._uw_cursor = 0x8810

        if enable_oosr:
            meta = 0x07FE80
            self.rom[meta:meta + 4] = b"OOSR"
            _write_u16(self.rom, meta + 4, 1)
            _write_u16(self.rom, meta + 6, 320)
            _write_u24(self.rom, meta + 8, 0x09EABC)
            for r in range(320 - rcb.LEGACY_ROOM_COUNT):
                _write_u16(self.rom, 0x04EABC + r * 2, 0x8800)

    def set_ow_parent(self, area_id: int, parent_id: int) -> None:
        self.rom[rcb.PC_ZS_PARENT_EXPANDED + area_id] = parent_id

    def set_ow_sprites(self, area_id: int, phase: int, entries: list[tuple[int, int, int]]) -> None:
        snes_off = self._ow_cursor
        pc = rcb.ctp.snes_to_pc(0x090000 | snes_off)
        for sy, sx, sid in entries:
            self.rom[pc] = sy & 0xFF
            self.rom[pc + 1] = sx & 0xFF
            self.rom[pc + 2] = sid & 0xFF
            pc += 3
        self.rom[pc] = 0xFF
        self._ow_cursor += len(entries) * 3 + 1
        _write_u16(self.rom, rcb.OW_SPR_PTRS_EXPANDED[phase] + area_id * 2, snes_off)

    def set_room_sprites(self, room_id: int, entries: list[tuple[int, int, int]]) -> None:
        snes_off = self._uw_cursor
        pc = rcb.ctp.snes_to_pc(0x090000 | snes_off)
        self.rom[pc] = 0x00  # sort byte
        pc += 1
        for b0, b1, sid in entries:
            self.rom[pc] = b0 & 0xFF
            self.rom[pc + 1] = b1 & 0xFF
            self.rom[pc + 2] = sid & 0xFF
            pc += 3
        self.rom[pc] = 0xFF
        self._uw_cursor += 1 + len(entries) * 3 + 1
        if room_id < rcb.LEGACY_ROOM_COUNT:
            _write_u16(self.rom, 0x04D2B2 + room_id * 2, snes_off)
        else:
            _write_u16(self.rom, 0x04EABC + (room_id - rcb.LEGACY_ROOM_COUNT) * 2, snes_off)

    def set_new_spr_routine(self, sid: int, snes_addr: int) -> None:
        tbl_pc = rcb.ctp.snes_to_pc(rcb.NEW_SPR_ROUTINES_LONG_DEFAULT)
        _write_u24(self.rom, tbl_pc + sid * 3, snes_addr)

    def to_bytes(self) -> bytes:
        return bytes(self.rom)


SAMPLE_SYM_TEXT = """\
[labels]
00:000B Oracle_Sprite_Cucco
00:0039 Oracle_Sprite_ZoraBaby
00:00A3 Oracle_Sprite_Minecart
00:00A9 Oracle_Sprite_Wolfos
06:BCAC Oracle_Sprite_39_ZoraBaby
06:EA12 Oracle_Sprite_ApplySpeedTowardsPlayer
06:F121 Oracle_Sprite_CheckDamageToPlayer
30:8000 Oracle_SpriteActiveExp_MainLong
30:8034 Oracle_NewSprTable_null_sprite
30:806E Oracle_NewSprRoutinesLong
30:836B Oracle_NewSprPrepRoutinesLong
31:ABDA Oracle_Sprite_Minecart_Long
31:AE88 Oracle_Sprite_Minecart_Main
31:DDC3 Oracle_Sprite_Wolfos_Long
31:DFE7 Oracle_Sprite_Wolfos_Main
35:9000 AbyssGbcNpc_Cucco_Main
35:9040 AbyssGbcNpc_Cucco_Draw
35:9100 SharedCustomStub_Main
"""


def _make_cost_doc(costs: dict[int, tuple[float, int, str]]) -> dict:
    """Build a valid `oracle.sprite_cpu_cost.v1` doc with selected measured IDs."""
    sprites = []
    by_conf = {"high": 0, "medium": 0, "low": 0, "unmeasured": 0}
    for sid in range(rcb.SPRITE_ID_COUNT):
        if sid in costs:
            share, samples, conf = costs[sid]
            by_conf[conf] += 1
            sprites.append({
                "id": f"0x{sid:02X}",
                "name": f"Sprite_0x{sid:02X}",
                "status": "measured",
                "samples": samples,
                "active_frames": max(1, samples // 4),
                "hit_frames": max(1, samples // 4),
                "median_share_per_active_instance": share,
                "p90_share_per_active_instance": share,
                "confidence": conf,
                "measured_on_sha256": "a" * 64,
                "attributed_symbols": [f"Oracle_Sprite_{sid:02X}_Main"],
            })
        else:
            by_conf["unmeasured"] += 1
            sprites.append({
                "id": f"0x{sid:02X}",
                "name": f"Sprite_0x{sid:02X}",
                "status": "unmeasured",
                "samples": 0,
                "active_frames": 0,
                "hit_frames": 0,
                "median_share_per_active_instance": None,
                "p90_share_per_active_instance": None,
                "confidence": "unmeasured",
                "measured_on_sha256": None,
                "attributed_symbols": [],
            })
    return {
        "schema": rcb.COST_TABLE_SCHEMA,
        "description": "synthetic test table",
        "measurement_status": "measured" if costs else "unmeasured_emulator_unrun",
        "measured_on_sha256": ("a" * 64) if costs else None,
        "symbol_source": "synthetic.sym",
        "sampling_mode": "offline_pc_traces" if costs else None,
        "routes_measured": ["synthetic"] if costs else [],
        "total_frames_sampled": 100 if costs else 0,
        "total_pc_samples": 1000 if costs else 0,
        "attributed_pc_samples": 500 if costs else 0,
        "unattributed_pc_samples": 400 if costs else 0,
        "shared_helper_pc_samples": 100 if costs else 0,
        "wait_loop_pc_range": [
            f"0x{rcb.NMI_WAIT_LOOP_START:06X}",
            f"0x{rcb.NMI_WAIT_LOOP_END:06X}",
        ],
        "wait_loop_pc_samples": 0,
        "wait_loop_pc_share": 0.0,
        "wait_loop_only_frames": 0,
        "wait_loop_excluded": False,
        "confidence_thresholds": rcb.CONFIDENCE_THRESHOLDS,
        "summary": {
            "total_sprites": rcb.SPRITE_ID_COUNT,
            "measured": len(costs),
            "biased_sample": 0,
            "unmeasured": rcb.SPRITE_ID_COUNT - len(costs),
            "by_confidence": by_conf,
        },
        "sprites": sprites,
    }


class TestSymbolAttribution(unittest.TestCase):
    def test_custom_hex_fastrom_shared_helper_and_wram_constant_guard(self) -> None:
        sym = cpu_profiler.SymbolTable(max_symbol_distance=0x2000)
        sym.load_sym_text(SAMPLE_SYM_TEXT, source="test.sym")
        resolver = rcb.SpriteSymbolResolver.build(sym, max_symbol_offset=0x400)

        self.assertEqual(resolver.classify_symbol(sym.resolve(0x31ABDA)), ("sprite", 0xA3))
        self.assertEqual(resolver.classify_symbol(sym.resolve(0x31AE98)), ("sprite", 0xA3))
        # FastROM mirror ($B1 = $31 | $80)
        self.assertEqual(resolver.classify_symbol(sym.resolve(0xB1AE98)), ("sprite", 0xA3))
        # Hex-prefixed vanilla hook label
        self.assertEqual(resolver.classify_symbol(sym.resolve(0x06BCB4)), ("sprite", 0x39))
        # Shared helpers must never be attributed to one sprite ID
        self.assertEqual(resolver.classify_symbol(sym.resolve(0x06EA12)), ("shared_helper", None))
        self.assertEqual(resolver.classify_symbol(sym.resolve(0x06F125)), ("shared_helper", None))
        self.assertEqual(resolver.classify_symbol(sym.resolve(0x308004)), ("shared_helper", None))
        # Far offset past max_symbol_offset must not misattribute unlabeled code
        self.assertEqual(
            resolver.classify_symbol(sym.resolve(0x31B500)),
            ("unattributed_far_offset", None),
        )
        # WRAM-mapped sprite-ID constant (00:00A3 -> 7E:00A3) must never count as ROM code
        self.assertEqual(resolver.classify_symbol(sym.resolve(0x7E00A3)), ("non_sprite", None))

    def test_new_spr_routines_long_dynamic_binding_and_shared_stub_skip(self) -> None:
        sym = cpu_profiler.SymbolTable(max_symbol_distance=0x1000)
        sym.load_sym_text(SAMPLE_SYM_TEXT, source="test.sym")
        rom = _SyntheticBudgetRom()
        rom.set_new_spr_routine(0x0B, 0x359000)  # unique owner: AbyssGbcNpc_Cucco_Main
        rom.set_new_spr_routine(0x00, 0x359100)  # shared custom stub (>1 owners)
        rom.set_new_spr_routine(0x01, 0x359100)  # shared custom stub (>1 owners)
        rom.set_new_spr_routine(0x02, 0x308034)  # shared null_sprite helper

        resolver = rcb.SpriteSymbolResolver.build(sym, rom_bytes=rom.to_bytes())
        self.assertEqual(resolver.classify_symbol(sym.resolve(0x359000)), ("sprite", 0x0B))
        self.assertEqual(resolver.classify_symbol(sym.resolve(0x359048)), ("sprite", 0x0B))
        self.assertEqual(resolver.classify_symbol(sym.resolve(0x359100)), ("non_sprite", None))
        self.assertEqual(resolver.classify_symbol(sym.resolve(0x308034)), ("shared_helper", None))

    def test_colliding_first_token_sprite_names_do_not_misattribute(self) -> None:
        vanilla_sym = cpu_profiler.SymbolTable(max_symbol_distance=0x400)
        vanilla_sym.load_sym_text(
            "[labels]\n"
            "06:9000 Sprite_Roller\n"
            "06:9040 Sprite_RollerDown\n"
            "06:9080 Sprite_LaserEye\n"
            "06:90C0 Sprite_Firebar\n"
            "06:9100 Sprite_BlueSoldier\n"
            "06:9140 Sprite_BlueSoldierFast\n"
            "06:9180 Sprite_Raven\n",
            source="vanilla.sym",
        )
        sprite_names = {
            0x00: "Raven",
            0x42: "BlueSoldier",
            0x44: "BlueSoldier_Fast",
            0x5A: "Roller_Down",
            0x5B: "Roller_Up",
            0x71: "Firebar_CW",
            0x72: "Firebar_CCW",
            0xC5: "LaserEye_Left",
            0xC6: "LaserEye_Right",
        }
        resolver = rcb.SpriteSymbolResolver.build(
            vanilla_sym,
            sprite_names=sprite_names,
            max_symbol_offset=0x400,
        )
        # Colliding first-token keys must be skipped rather than mapped first-wins
        self.assertEqual(resolver.classify_symbol(vanilla_sym.resolve(0x069000)), ("non_sprite", None))
        self.assertEqual(resolver.classify_symbol(vanilla_sym.resolve(0x069080)), ("non_sprite", None))
        self.assertEqual(resolver.classify_symbol(vanilla_sym.resolve(0x0690C0)), ("non_sprite", None))
        self.assertEqual(resolver.classify_symbol(vanilla_sym.resolve(0x069100)), ("non_sprite", None))
        # Unique full names and non-colliding single-owner names still attribute accurately
        self.assertEqual(resolver.classify_symbol(vanilla_sym.resolve(0x069040)), ("sprite", 0x5A))
        self.assertEqual(resolver.classify_symbol(vanilla_sym.resolve(0x069140)), ("sprite", 0x44))
        self.assertEqual(resolver.classify_symbol(vanilla_sym.resolve(0x069180)), ("sprite", 0x00))


class TestSpriteCpuCostComputation(unittest.TestCase):
    def test_median_share_per_active_instance_and_no_guessing_for_unmeasured(self) -> None:
        sym = cpu_profiler.SymbolTable(max_symbol_distance=0x400)
        sym.load_sym_text(SAMPLE_SYM_TEXT, source="test.sym")
        samples = [
            # Frame 1: 2x Minecart (0xA3) + 1x unlabeled Octorok (0x08); 4/10 PCs in Minecart -> 0.20/instance
            rcb.FramePcSample(
                frame=1,
                location="room:098",
                pcs=(0x31AE88,) * 4 + (0x06EA12,) * 2 + (0x008050,) * 4,
                active_sprite_ids=(0xA3, 0xA3, 0x08),
                route_id="d6_clear",
            ),
            # Frame 2: 1x Minecart + 1x Octorok; 3/10 PCs in Minecart -> 0.30/instance
            rcb.FramePcSample(
                frame=2,
                location="room:098",
                pcs=(0x31AE90,) * 3 + (0x008050,) * 7,
                active_sprite_ids=(0xA3, 0x08),
                route_id="d6_clear",
            ),
            # Frame 3: 2x Minecart + 1x Octorok; 2/10 PCs in Minecart -> 0.10/instance
            rcb.FramePcSample(
                frame=3,
                location="room:098",
                pcs=(0x31ABDA,) * 2 + (0x008050,) * 8,
                active_sprite_ids=(0xA3, 0xA3, 0x08),
                route_id="d6_clear",
            ),
        ]
        doc = rcb.compute_sprite_cpu_costs(
            samples,
            sym,
            rom_sha256="b" * 64,
            symbol_source="test.sym",
        )
        self.assertEqual(doc["schema"], rcb.COST_TABLE_SCHEMA)
        self.assertEqual(len(doc["sprites"]), rcb.SPRITE_ID_COUNT)
        self.assertEqual(doc["summary"]["measured"], 1)
        self.assertEqual(doc["summary"]["biased_sample"], 0)
        self.assertEqual(doc["summary"]["unmeasured"], rcb.SPRITE_ID_COUNT - 1)
        self.assertEqual(doc["shared_helper_pc_samples"], 2)

        _, by_id = rcb.load_cost_table(doc)
        minecart = by_id[0xA3]
        self.assertEqual(minecart["status"], "measured")
        self.assertEqual(minecart["samples"], 9)
        self.assertEqual(minecart["active_frames"], 3)
        self.assertAlmostEqual(minecart["median_share_per_active_instance"], 0.2, places=6)
        self.assertEqual(minecart["confidence"], "low")
        self.assertEqual(minecart["measured_on_sha256"], "b" * 64)

        # Active sprite with 0 attributed PC hits MUST stay unmeasured (never fake 0.0)
        octorok = by_id[0x08]
        self.assertEqual(octorok["status"], "unmeasured")
        self.assertEqual(octorok["samples"], 0)
        self.assertEqual(octorok["active_frames"], 3)
        self.assertIsNone(octorok["median_share_per_active_instance"])
        self.assertEqual(octorok["confidence"], "unmeasured")

        # Completely unobserved sprite stays unmeasured
        raven = by_id[0x00]
        self.assertEqual(raven["status"], "unmeasured")
        self.assertIsNone(raven["median_share_per_active_instance"])
        self.assertIsNone(raven["measured_on_sha256"])

    def test_biased_frame_end_trail_excludes_wait_loop_and_caps_confidence(self) -> None:
        sym = cpu_profiler.SymbolTable(max_symbol_distance=0x400)
        sym.load_sym_text(SAMPLE_SYM_TEXT, source="test.sym")

        # 80 pure NMI wait-loop frames ($00:8034..$00:8037 + FastROM $80:8034..$80:8037)
        # + 20 active hit frames (300 hits >= 200, 100 active_frames >= 30).
        # Without wait-loop exclusion and bias capping this would wrongly produce
        # status="measured", confidence="high", median=0.0.
        wait_frames = [
            rcb.FramePcSample(
                frame=i,
                location="room:098",
                pcs=(0x008034, 0x008036, 0x808034, 0x808036),
                active_sprite_ids=(0xA3,),
                route_id="d6_clear",
                sampling_mode="lakesnes_frame_end_pc_trail_256",
            )
            for i in range(1, 81)
        ]
        hit_frames = [
            rcb.FramePcSample(
                frame=80 + i,
                location="room:098",
                pcs=(0x31AE88,) * 15 + (0x008050,) * 15 + (0x008034,) * 10,
                active_sprite_ids=(0xA3,),
                route_id="d6_clear",
                sampling_mode="lakesnes_frame_end_pc_trail_256",
            )
            for i in range(1, 21)
        ]
        samples = wait_frames + hit_frames

        doc = rcb.compute_sprite_cpu_costs(
            samples,
            sym,
            rom_sha256="c" * 64,
            symbol_source="test.sym",
            sampling_mode="lakesnes_frame_end_pc_trail_256",
        )
        self.assertEqual(doc["measurement_status"], "biased_sample")
        self.assertTrue(doc["wait_loop_excluded"])
        self.assertEqual(doc["wait_loop_pc_range"], ["0x008034", "0x008037"])
        self.assertEqual(doc["wait_loop_only_frames"], 80)
        self.assertEqual(doc["wait_loop_pc_samples"], 80 * 4 + 20 * 10)
        self.assertEqual(doc["summary"]["measured"], 0)
        self.assertEqual(doc["summary"]["biased_sample"], 1)
        self.assertEqual(doc["summary"]["unmeasured"], rcb.SPRITE_ID_COUNT - 1)
        self.assertEqual(doc["summary"]["by_confidence"]["high"], 0)
        self.assertEqual(doc["summary"]["by_confidence"]["low"], 1)

        _, by_id = rcb.load_cost_table(doc)
        minecart = by_id[0xA3]
        self.assertEqual(minecart["status"], "biased_sample")
        self.assertEqual(minecart["confidence"], "low")
        self.assertEqual(minecart["samples"], 300)
        self.assertEqual(minecart["active_frames"], 100)
        self.assertEqual(minecart["hit_frames"], 20)
        self.assertAlmostEqual(minecart["median_share_per_active_instance"], 0.5, places=6)

        # Biased table must never drive authoritative predictions or CI gate recommendations
        builder = _SyntheticBudgetRom()
        rooms_and_counts = [(0x010, 1), (0x011, 2), (0x012, 3), (0x013, 4), (0x014, 5), (0x015, 6)]
        for rid, cnt in rooms_and_counts:
            builder.set_room_sprites(rid, [(i, i, 0xA3) for i in range(cnt)])
        rep = rcb.predict_room_cpu_budgets(builder.to_bytes(), doc, scope="dungeon")
        self.assertEqual(rep["summary"]["measured_sprites_in_cost_table"], 0)
        self.assertEqual(rep["summary"]["biased_sprites_in_cost_table"], 1)
        by_loc = {r["location"]: r for r in rep["locations"]}
        self.assertEqual(by_loc["room:015"]["predicted_cpu_share"], 0.0)
        self.assertEqual(by_loc["room:015"]["sprite_breakdown"][0]["status"], "biased_sample")
        lag_doc = {
            "schema": rcb.ROUTE_LAG_SCHEMA,
            "route": "synthetic_route",
            "rooms": {
                f"room:{rid:03X}": {
                    "frames": 100,
                    "lag_frames": cnt * 10,
                    "p50": float(cnt),
                    "p99": float(cnt * 4),
                    "max": cnt * 5,
                    "max_streak": cnt,
                }
                for rid, cnt in rooms_and_counts
            },
        }
        corr = rcb.correlate_with_route_lag(rep, [lag_doc])
        self.assertEqual(corr["gate_recommendation"], "do_not_gate")

        # Wait-loop-dominated offline_pc_traces (>=50% wait-loop-only frames) also triggers bias guard
        doc_dom = rcb.compute_sprite_cpu_costs(
            samples,
            sym,
            rom_sha256="c" * 64,
            symbol_source="test.sym",
            sampling_mode="offline_pc_traces",
        )
        self.assertEqual(doc_dom["measurement_status"], "biased_sample")
        self.assertTrue(doc_dom["wait_loop_excluded"])
        _, by_id_dom = rcb.load_cost_table(doc_dom)
        self.assertEqual(by_id_dom[0xA3]["status"], "biased_sample")
        self.assertEqual(by_id_dom[0xA3]["confidence"], "low")

        # Control: unbiased mid-frame offline_pc_traces reaches status="measured" and confidence="high"
        unbiased_samples = [
            rcb.FramePcSample(
                frame=i,
                location="room:098",
                pcs=(0x31AE88,) * 10 + (0x008050,) * 10,
                active_sprite_ids=(0xA3,),
                route_id="d6_clear",
            )
            for i in range(1, 31)
        ]
        doc_ctrl = rcb.compute_sprite_cpu_costs(
            unbiased_samples,
            sym,
            rom_sha256="d" * 64,
            symbol_source="test.sym",
            sampling_mode="offline_pc_traces",
        )
        self.assertEqual(doc_ctrl["measurement_status"], "measured")
        self.assertFalse(doc_ctrl["wait_loop_excluded"])
        _, by_id_ctrl = rcb.load_cost_table(doc_ctrl)
        self.assertEqual(by_id_ctrl[0xA3]["status"], "measured")
        self.assertEqual(by_id_ctrl[0xA3]["confidence"], "high")
        self.assertAlmostEqual(by_id_ctrl[0xA3]["median_share_per_active_instance"], 0.5, places=6)

    def test_wait_loop_pc_share_ratio_marks_mostly_wait_unknown_mode_biased(self) -> None:
        sym = cpu_profiler.SymbolTable(max_symbol_distance=0x400)
        sym.load_sym_text(SAMPLE_SYM_TEXT, source="test.sym")

        # Example: 70% wait-loop PCs spread across EVERY frame (0 wait-loop-only frames)
        # with an unknown sampling_mode must still be quarantined as biased_sample.
        mostly_wait_samples = [
            rcb.FramePcSample(
                frame=i,
                location="room:098",
                pcs=(0x008034,) * 14 + (0x808036,) * 14 + (0x31AE88,) * 6 + (0x008050,) * 6,
                active_sprite_ids=(0xA3,),
                route_id="d6_clear",
                sampling_mode="unknown_custom_sampler",
            )
            for i in range(1, 36)
        ]
        doc = rcb.compute_sprite_cpu_costs(
            mostly_wait_samples,
            sym,
            rom_sha256="e" * 64,
            symbol_source="test.sym",
            sampling_mode="unknown_custom_sampler",
        )
        self.assertEqual(doc["measurement_status"], "biased_sample")
        self.assertTrue(doc["wait_loop_excluded"])
        self.assertEqual(doc["wait_loop_only_frames"], 0)
        self.assertEqual(doc["wait_loop_pc_samples"], 35 * 28)
        self.assertEqual(doc["total_pc_samples"], 35 * 40)
        self.assertAlmostEqual(doc["wait_loop_pc_share"], 0.7, places=6)
        self.assertEqual(doc["summary"]["measured"], 0)
        self.assertEqual(doc["summary"]["biased_sample"], 1)
        self.assertEqual(doc["summary"]["by_confidence"]["high"], 0)
        self.assertEqual(doc["summary"]["by_confidence"]["low"], 1)
        _, by_id = rcb.load_cost_table(doc)
        self.assertEqual(by_id[0xA3]["status"], "biased_sample")
        self.assertEqual(by_id[0xA3]["confidence"], "low")
        self.assertEqual(by_id[0xA3]["samples"], 210)
        self.assertEqual(by_id[0xA3]["active_frames"], 35)
        self.assertAlmostEqual(by_id[0xA3]["median_share_per_active_instance"], 0.5, places=6)

        # Threshold boundary: exact 50% wait-loop PC share -> biased_sample
        at_threshold_samples = [
            rcb.FramePcSample(
                frame=i,
                location="room:098",
                pcs=(0x008034,) * 10 + (0x31AE88,) * 6 + (0x008050,) * 4,
                active_sprite_ids=(0xA3,),
                route_id="d6_clear",
                sampling_mode="unknown_custom_sampler",
            )
            for i in range(1, 36)
        ]
        doc_edge = rcb.compute_sprite_cpu_costs(
            at_threshold_samples,
            sym,
            rom_sha256="e" * 64,
            symbol_source="test.sym",
            sampling_mode="unknown_custom_sampler",
        )
        self.assertEqual(doc_edge["measurement_status"], "biased_sample")
        self.assertTrue(doc_edge["wait_loop_excluded"])
        self.assertEqual(doc_edge["wait_loop_only_frames"], 0)
        self.assertAlmostEqual(doc_edge["wait_loop_pc_share"], 0.5, places=6)
        _, by_id_edge = rcb.load_cost_table(doc_edge)
        self.assertEqual(by_id_edge[0xA3]["status"], "biased_sample")
        self.assertEqual(by_id_edge[0xA3]["confidence"], "low")

        # Below threshold (40% wait-loop PC share) -> stays measured
        below_threshold_samples = [
            rcb.FramePcSample(
                frame=i,
                location="room:098",
                pcs=(0x008034,) * 8 + (0x31AE88,) * 6 + (0x008050,) * 6,
                active_sprite_ids=(0xA3,),
                route_id="d6_clear",
                sampling_mode="unknown_custom_sampler",
            )
            for i in range(1, 36)
        ]
        doc_below = rcb.compute_sprite_cpu_costs(
            below_threshold_samples,
            sym,
            rom_sha256="e" * 64,
            symbol_source="test.sym",
            sampling_mode="unknown_custom_sampler",
        )
        self.assertEqual(doc_below["measurement_status"], "measured")
        self.assertFalse(doc_below["wait_loop_excluded"])
        self.assertAlmostEqual(doc_below["wait_loop_pc_share"], 0.4, places=6)
        _, by_id_below = rcb.load_cost_table(doc_below)
        self.assertEqual(by_id_below[0xA3]["status"], "measured")
        self.assertEqual(by_id_below[0xA3]["confidence"], "high")
        self.assertAlmostEqual(by_id_below[0xA3]["median_share_per_active_instance"], 0.3, places=6)

        # Control: real non-wait trace (0% wait PCs) with the same unknown mode stays measured
        non_wait_samples = [
            rcb.FramePcSample(
                frame=i,
                location="room:098",
                pcs=(0x31AE88,) * 8 + (0x008050,) * 12,
                active_sprite_ids=(0xA3,),
                route_id="d6_clear",
                sampling_mode="unknown_custom_sampler",
            )
            for i in range(1, 36)
        ]
        doc_ctrl = rcb.compute_sprite_cpu_costs(
            non_wait_samples,
            sym,
            rom_sha256="f" * 64,
            symbol_source="test.sym",
            sampling_mode="unknown_custom_sampler",
        )
        self.assertEqual(doc_ctrl["measurement_status"], "measured")
        self.assertFalse(doc_ctrl["wait_loop_excluded"])
        self.assertEqual(doc_ctrl["wait_loop_only_frames"], 0)
        self.assertEqual(doc_ctrl["wait_loop_pc_samples"], 0)
        self.assertAlmostEqual(doc_ctrl["wait_loop_pc_share"], 0.0, places=6)
        _, by_id_ctrl = rcb.load_cost_table(doc_ctrl)
        self.assertEqual(by_id_ctrl[0xA3]["status"], "measured")
        self.assertEqual(by_id_ctrl[0xA3]["confidence"], "high")
        self.assertAlmostEqual(by_id_ctrl[0xA3]["median_share_per_active_instance"], 0.4, places=6)

    def test_confidence_tiers_and_serialization_roundtrip(self) -> None:
        self.assertEqual(rcb.classify_confidence(0, 0), "unmeasured")
        self.assertEqual(rcb.classify_confidence(0, 50), "unmeasured")
        self.assertEqual(rcb.classify_confidence(1, 1), "low")
        self.assertEqual(rcb.classify_confidence(200, 5), "low")
        self.assertEqual(rcb.classify_confidence(50, 10), "medium")
        self.assertEqual(rcb.classify_confidence(200, 30), "high")

        doc = _make_cost_doc({0xA3: (0.125, 240, "high")})
        serialized = rcb.dump_cost_table(doc)
        parsed = json.loads(serialized)
        _, by_id = rcb.load_cost_table(parsed)
        self.assertEqual(len(by_id), rcb.SPRITE_ID_COUNT)
        self.assertAlmostEqual(by_id[0xA3]["median_share_per_active_instance"], 0.125, places=6)
        self.assertEqual(by_id[0x00]["status"], "unmeasured")

    def test_repo_cost_table_schema_integrity(self) -> None:
        if rcb.DEFAULT_COST_TABLE.is_file():
            doc, by_id = rcb.load_cost_table(rcb.DEFAULT_COST_TABLE)
        else:
            empty = rcb.compute_sprite_cpu_costs([], cpu_profiler.SymbolTable())
            doc, by_id = rcb.load_cost_table(empty)
        self.assertEqual(doc["schema"], rcb.COST_TABLE_SCHEMA)
        self.assertEqual(set(by_id.keys()), set(range(rcb.SPRITE_ID_COUNT)))
        if doc["measurement_status"] == "unmeasured_emulator_unrun":
            self.assertEqual(doc["summary"]["measured"], 0)
            self.assertEqual(doc["summary"]["unmeasured"], rcb.SPRITE_ID_COUNT)
            self.assertNotIn("measured from PC samples", doc["description"])
        for sid, entry in by_id.items():
            if entry["status"] == "unmeasured":
                self.assertEqual(entry["samples"], 0, f"0x{sid:02X}")
                self.assertIsNone(entry["median_share_per_active_instance"], f"0x{sid:02X}")
                self.assertEqual(entry["confidence"], "unmeasured", f"0x{sid:02X}")
            elif entry["status"] == "biased_sample":
                self.assertGreater(entry["samples"], 0, f"0x{sid:02X}")
                self.assertEqual(entry["confidence"], "low", f"0x{sid:02X}")
                self.assertIsInstance(entry["median_share_per_active_instance"], (int, float))
            else:
                self.assertEqual(entry["status"], "measured", f"0x{sid:02X}")
                self.assertGreater(entry["samples"], 0, f"0x{sid:02X}")
                self.assertIsInstance(entry["median_share_per_active_instance"], (int, float))


class TestRomPlacementAndBudgetPrediction(unittest.TestCase):
    def test_dungeon_multiplicity_keydrop_overlord_and_oosr_v1(self) -> None:
        builder = _SyntheticBudgetRom(enable_oosr=True)
        # Room 0x098: 3x Minecart (0xA3), 1x drop-key marker ($E4, b0=0xFE),
        # 1x overlord (b1=0xE1), 1x unmeasured Octorok (0x08)
        builder.set_room_sprites(0x098, [
            (4, 5, 0xA3),
            (6, 7, 0xA3),
            (8, 9, 0xA3),
            (0xFE, 0x00, 0xE4),
            (0x00, 0xE1, 0x07),
            (10, 11, 0x08),
        ])
        # OOSR v1 expanded room 0x12A (>= 296): 2x Wolfos (0xA9)
        builder.set_room_sprites(0x12A, [(4, 4, 0xA9), (8, 8, 0xA9)])

        cost_doc = _make_cost_doc({
            0xA3: (0.08, 120, "medium"),
            0xA9: (0.15, 220, "high"),
        })
        report = rcb.predict_room_cpu_budgets(builder.to_bytes(), cost_doc, scope="dungeon")
        self.assertEqual(report["summary"]["dungeon_rooms"], 320)
        by_loc = {r["location"]: r for r in report["locations"]}

        r98 = by_loc["room:098"]
        self.assertEqual(r98["total_sprites"], 4)
        self.assertEqual(r98["measured_sprites"], 3)
        self.assertEqual(r98["unmeasured_sprites"], 1)
        self.assertEqual(r98["key_drop_markers"], 1)
        self.assertEqual(r98["overlord_count"], 1)
        self.assertAlmostEqual(r98["predicted_cpu_share"], 0.24, places=6)
        self.assertEqual(r98["coverage_pct"], 75.0)

        r12a = by_loc["room:12A"]
        self.assertEqual(r12a["total_sprites"], 2)
        self.assertAlmostEqual(r12a["predicted_cpu_share"], 0.30, places=6)
        # Ranking puts room:12A (0.30) ahead of room:098 (0.24)
        self.assertEqual(report["top_dungeon"][0]["location"], "room:12A")
        self.assertEqual(report["top_dungeon"][1]["location"], "room:098")

    def test_overworld_phases_child_screen_skip_and_overlords(self) -> None:
        builder = _SyntheticBudgetRom()
        builder.set_ow_sprites(0x23, 0, [(4, 4, 0xA3)])
        builder.set_ow_sprites(0x23, 1, [(4, 4, 0xA3), (6, 6, 0xA3), (8, 8, 0xA3), (10, 10, 0xF5)])
        builder.set_ow_sprites(0x23, 2, [])
        # Child screen 0x24 -> parent 0x23 must be skipped even with sprites in ROM
        builder.set_ow_parent(0x24, 0x23)
        builder.set_ow_sprites(0x24, 1, [(2, 2, 0xA3)] * 5)

        cost_doc = _make_cost_doc({0xA3: (0.10, 210, "high")})
        rep_worst = rcb.predict_room_cpu_budgets(builder.to_bytes(), cost_doc, scope="overworld", phase="worst")
        by_loc = {r["location"]: r for r in rep_worst["locations"]}
        self.assertNotIn("area:24", by_loc)
        a23 = by_loc["area:23"]
        self.assertEqual(a23["selected_phase"], 1)
        self.assertEqual(a23["total_sprites"], 3)
        self.assertEqual(a23["overlord_count"], 1)
        self.assertAlmostEqual(a23["predicted_cpu_share"], 0.30, places=6)

        rep_p0 = rcb.predict_room_cpu_budgets(builder.to_bytes(), cost_doc, scope="overworld", phase="0")
        a23_p0 = {r["location"]: r for r in rep_p0["locations"]}["area:23"]
        self.assertEqual(a23_p0["selected_phase"], 0)
        self.assertAlmostEqual(a23_p0["predicted_cpu_share"], 0.10, places=6)


class TestSpearmanAndRouteLagCorrelation(unittest.TestCase):
    def test_spearman_math_edge_cases(self) -> None:
        self.assertAlmostEqual(rcb.spearman_rank_correlation([1, 2, 3, 4, 5], [10, 20, 30, 40, 50]), 1.0)
        self.assertAlmostEqual(rcb.spearman_rank_correlation([1, 2, 3, 4, 5], [50, 40, 30, 20, 10]), -1.0)
        self.assertAlmostEqual(rcb.spearman_rank_correlation([1, 1, 2, 3], [5, 5, 10, 20]), 1.0)
        self.assertIsNone(rcb.spearman_rank_correlation([0, 0, 0, 0], [1, 2, 3, 4]))
        self.assertIsNone(rcb.spearman_rank_correlation([1, 2], [3, 4]))

    def test_correlation_unmeasured_weak_and_strong_gate_verdicts(self) -> None:
        builder = _SyntheticBudgetRom()
        rooms_and_counts = [(0x010, 1), (0x011, 2), (0x012, 3), (0x013, 4), (0x014, 5), (0x015, 6)]
        for rid, cnt in rooms_and_counts:
            builder.set_room_sprites(rid, [(i, i, 0xA3) for i in range(cnt)])

        # Lag baseline strongly increasing with room index, including float p99
        lag_doc_strong = {
            "schema": rcb.ROUTE_LAG_SCHEMA,
            "route": "synthetic_route",
            "rooms": {
                "boot": {"frames": 500, "lag_frames": 250, "p50": 30.0, "p99": 59.5, "max": 60, "max_streak": 40},
                **{
                    f"room:{rid:03X}": {
                        "frames": 100,
                        "lag_frames": cnt * 10,
                        "p50": float(cnt * 2),
                        "p99": round(cnt * 5.25, 2),
                        "max": cnt * 6,
                        "max_streak": cnt,
                    }
                    for rid, cnt in rooms_and_counts
                },
            },
        }
        lag_doc_weak = {
            "schema": rcb.ROUTE_LAG_SCHEMA,
            "route": "synthetic_weak",
            "rooms": {
                f"room:{rid:03X}": {
                    "frames": 100,
                    "lag_frames": (7 - cnt) * 10,
                    "p50": float(7 - cnt),
                    "p99": float((7 - cnt) * 4),
                    "max": (7 - cnt) * 5,
                    "max_streak": 7 - cnt,
                }
                for rid, cnt in rooms_and_counts
            },
        }

        # 1. Unmeasured table -> must refuse to gate
        rep_unmeas = rcb.predict_room_cpu_budgets(builder.to_bytes(), _make_cost_doc({}), scope="dungeon")
        corr_unmeas = rcb.correlate_with_route_lag(rep_unmeas, [lag_doc_strong])
        self.assertIsNone(corr_unmeas["spearman_rho_vs_lag_rate"])
        self.assertEqual(corr_unmeas["correlation_strength"], "unmeasured")
        self.assertEqual(corr_unmeas["gate_recommendation"], "do_not_gate")

        # 2. Measured table with strong correlation
        rep_meas = rcb.predict_room_cpu_budgets(
            builder.to_bytes(),
            _make_cost_doc({0xA3: (0.05, 250, "high")}),
            scope="dungeon",
        )
        corr_strong = rcb.correlate_with_route_lag(rep_meas, [lag_doc_strong])
        self.assertAlmostEqual(corr_strong["spearman_rho_vs_lag_rate"], 1.0, places=6)
        self.assertEqual(corr_strong["gate_recommendation"], "candidate_advisory_ratchet")
        row_015 = {r["location"]: r for r in corr_strong["locations"]}["room:015"]
        self.assertAlmostEqual(row_015["lag_p99"], 31.5, places=2)

        # 3. Measured table with weak/negative correlation -> must NOT propose a gate
        corr_weak = rcb.correlate_with_route_lag(rep_meas, [lag_doc_weak])
        self.assertAlmostEqual(corr_weak["spearman_rho_vs_lag_rate"], -1.0, places=6)
        self.assertEqual(corr_weak["gate_recommendation"], "do_not_gate")


class TestBaselineRatchetAndCli(unittest.TestCase):
    def test_baseline_ratchet_cli_lifecycle(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            rom_path = tmp / "test.sfc"
            cost_path = tmp / "cost.json"
            base_path = tmp / "baseline.json"

            builder = _SyntheticBudgetRom()
            builder.set_room_sprites(0x098, [(4, 4, 0xA3), (6, 6, 0xA3)])
            rom_path.write_bytes(builder.to_bytes())
            cost_path.write_text(rcb.dump_cost_table(_make_cost_doc({0xA3: (0.10, 220, "high")})), encoding="utf-8")

            # Write baseline -> exit 0
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = rcb.main([
                    "--rom", str(rom_path),
                    "--cost-table", str(cost_path),
                    "--scope", "dungeon",
                    "--no-correlate",
                    "--write-baseline", str(base_path),
                ])
            self.assertEqual(rc, 0)
            self.assertTrue(base_path.is_file())

            # Re-run unchanged -> exit 0
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = rcb.main([
                    "--rom", str(rom_path),
                    "--cost-table", str(cost_path),
                    "--scope", "dungeon",
                    "--no-correlate",
                    "--baseline", str(base_path),
                    "--json",
                ])
            self.assertEqual(rc, 0)
            rep_same = json.loads(buf.getvalue())
            self.assertEqual(rep_same["ratchet"]["summary"]["new_regressions"], 0)

            # Add 2 more Minecarts -> regression (exit 1)
            builder.set_room_sprites(0x098, [(i, i, 0xA3) for i in range(4)])
            rom_path.write_bytes(builder.to_bytes())
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = rcb.main([
                    "--rom", str(rom_path),
                    "--cost-table", str(cost_path),
                    "--scope", "dungeon",
                    "--no-correlate",
                    "--baseline", str(base_path),
                    "--json",
                ])
            self.assertEqual(rc, 1)
            rep_reg = json.loads(buf.getvalue())
            self.assertEqual(rep_reg["ratchet"]["new_regressions"][0]["location"], "room:098")

            # Remove all Minecarts -> resolved (exit 0)
            builder.set_room_sprites(0x098, [])
            rom_path.write_bytes(builder.to_bytes())
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = rcb.main([
                    "--rom", str(rom_path),
                    "--cost-table", str(cost_path),
                    "--scope", "dungeon",
                    "--no-correlate",
                    "--baseline", str(base_path),
                    "--json",
                ])
            self.assertEqual(rc, 0)
            rep_res = json.loads(buf.getvalue())
            self.assertEqual(rep_res["ratchet"]["resolved_regressions"][0]["location"], "room:098")

    def test_from_traces_end_to_end_cli(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            sym_path = tmp / "test.sym"
            trace_path = tmp / "trace.jsonl"
            cost_path = tmp / "sprite_cpu_cost.json"
            rom_path = tmp / "test.sfc"
            out_json = tmp / "report.json"
            out_md = tmp / "report.md"

            sym_path.write_text(SAMPLE_SYM_TEXT, encoding="utf-8")
            trace_rows = [
                {
                    "frame": i,
                    "route_id": "d6_clear",
                    "location": "room:098",
                    "active_sprite_ids": ["0xA3"],
                    "pcs": ["0x31AE88", "0x31AE88", "0x008050", "0x008050"],
                }
                for i in range(1, 15)
            ]
            trace_path.write_text(
                "\n".join(json.dumps(r) for r in trace_rows) + "\n",
                encoding="utf-8",
            )
            builder = _SyntheticBudgetRom()
            builder.set_room_sprites(0x098, [(4, 4, 0xA3), (8, 8, 0xA3)])
            rom_path.write_bytes(builder.to_bytes())

            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = rcb.main([
                    "--from-traces", str(trace_path),
                    "--sym", str(sym_path),
                    "--write-cost-table", str(cost_path),
                    "--rom", str(rom_path),
                    "--scope", "dungeon",
                    "--no-correlate",
                    "--out-json", str(out_json),
                    "--out-md", str(out_md),
                ])
            self.assertEqual(rc, 0)
            self.assertTrue(cost_path.is_file())
            self.assertTrue(out_json.is_file())
            self.assertTrue(out_md.is_file())
            cost_doc, by_id = rcb.load_cost_table(cost_path)
            self.assertEqual(cost_doc["summary"]["measured"], 1)
            self.assertAlmostEqual(by_id[0xA3]["median_share_per_active_instance"], 0.5, places=6)
            rep = json.loads(out_json.read_text(encoding="utf-8"))
            self.assertAlmostEqual(rep["top_dungeon"][0]["predicted_cpu_share"], 1.0, places=6)
            self.assertIn("Room & Overworld Screen CPU Budget Report", out_md.read_text(encoding="utf-8"))

    def test_biased_write_refused_for_default_path_unless_explicit_override(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            default_cost = tmp / "default_sprite_cpu_cost.json"
            scratch_cost = tmp / "scratch_biased_cost.json"
            sym_path = tmp / "test.sym"
            biased_trace = tmp / "biased.jsonl"

            sym_path.write_text(SAMPLE_SYM_TEXT, encoding="utf-8")
            trace_rows = [
                {
                    "frame": i,
                    "route_id": "d6_clear",
                    "location": "room:098",
                    "sampling_mode": "lakesnes_frame_end_pc_trail_256",
                    "active_sprite_ids": ["0xA3"],
                    "pcs": ["0x008034", "0x008036", "0x808034", "0x808036"],
                }
                for i in range(1, 81)
            ] + [
                {
                    "frame": 80 + i,
                    "route_id": "d6_clear",
                    "location": "room:098",
                    "sampling_mode": "lakesnes_frame_end_pc_trail_256",
                    "active_sprite_ids": ["0xA3"],
                    "pcs": ["0x31AE88"] * 15 + ["0x008050"] * 15,
                }
                for i in range(1, 21)
            ]
            biased_trace.write_text(
                "\n".join(json.dumps(r) for r in trace_rows) + "\n",
                encoding="utf-8",
            )

            with mock.patch.object(rcb, "DEFAULT_COST_TABLE", default_cost):
                # (a) --measure-routes targeting default path must fail fast before launching LakeSnes
                err = io.StringIO()
                with mock.patch.object(rcb, "measure_routes_with_lakesnes") as mock_measure:
                    with redirect_stderr(err):
                        rc = rcb.main([
                            "--measure-routes",
                            "--write-cost-table", str(default_cost),
                        ])
                self.assertEqual(rc, 2)
                mock_measure.assert_not_called()
                self.assertFalse(default_cost.exists())
                self.assertIn("refusing", err.getvalue())

                # (b) --from-traces with biased trace targeting default path must fail with rc 2
                err = io.StringIO()
                with redirect_stderr(err):
                    rc = rcb.main([
                        "--from-traces", str(biased_trace),
                        "--sym", str(sym_path),
                        "--write-cost-table", str(default_cost),
                    ])
                self.assertEqual(rc, 2)
                self.assertFalse(default_cost.exists())
                self.assertIn("refusing", err.getvalue())

                # (c) Non-default scratch path succeeds and marks entries biased_sample / low
                out = io.StringIO()
                with redirect_stdout(out):
                    rc = rcb.main([
                        "--from-traces", str(biased_trace),
                        "--sym", str(sym_path),
                        "--write-cost-table", str(scratch_cost),
                    ])
                self.assertEqual(rc, 0)
                self.assertTrue(scratch_cost.is_file())
                doc_scratch, by_id_scratch = rcb.load_cost_table(scratch_cost)
                self.assertEqual(doc_scratch["measurement_status"], "biased_sample")
                self.assertEqual(by_id_scratch[0xA3]["status"], "biased_sample")
                self.assertEqual(by_id_scratch[0xA3]["confidence"], "low")

                # (d) Explicit --allow-biased-write allows writing biased data to default path
                out = io.StringIO()
                with redirect_stdout(out):
                    rc = rcb.main([
                        "--from-traces", str(biased_trace),
                        "--sym", str(sym_path),
                        "--write-cost-table", str(default_cost),
                        "--allow-biased-write",
                    ])
                self.assertEqual(rc, 0)
                self.assertTrue(default_cost.is_file())
                doc_def, by_id_def = rcb.load_cost_table(default_cost)
                self.assertEqual(doc_def["measurement_status"], "biased_sample")
                self.assertEqual(by_id_def[0xA3]["status"], "biased_sample")
                self.assertEqual(by_id_def[0xA3]["confidence"], "low")

    def test_from_traces_cli_unknown_mode_mostly_wait_is_biased_and_refuses_default_write(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            default_cost = tmp / "default_sprite_cpu_cost.json"
            scratch_cost = tmp / "scratch_mostly_wait_cost.json"
            sym_path = tmp / "test.sym"
            mostly_wait_trace = tmp / "mostly_wait.jsonl"
            clean_trace = tmp / "clean.jsonl"

            sym_path.write_text(SAMPLE_SYM_TEXT, encoding="utf-8")
            mostly_wait_rows = [
                {
                    "frame": i,
                    "route_id": "d6_clear",
                    "location": "room:098",
                    "sampling_mode": "mystery_sampler_v1",
                    "active_sprite_ids": ["0xA3"],
                    "pcs": ["0x008034"] * 14 + ["0x808036"] * 14 + ["0x31AE88"] * 6 + ["0x008050"] * 6,
                }
                for i in range(1, 36)
            ]
            mostly_wait_trace.write_text(
                "\n".join(json.dumps(r) for r in mostly_wait_rows) + "\n",
                encoding="utf-8",
            )
            clean_rows = [
                {
                    "frame": i,
                    "route_id": "d6_clear",
                    "location": "room:098",
                    "sampling_mode": "mystery_sampler_v1",
                    "active_sprite_ids": ["0xA3"],
                    "pcs": ["0x31AE88"] * 6 + ["0x008050"] * 14,
                }
                for i in range(1, 36)
            ]
            clean_trace.write_text(
                "\n".join(json.dumps(r) for r in clean_rows) + "\n",
                encoding="utf-8",
            )

            with mock.patch.object(rcb, "DEFAULT_COST_TABLE", default_cost):
                # Example: unknown sampling_mode + 70% wait PCs spread across all frames -> refused for default path
                err = io.StringIO()
                with redirect_stderr(err):
                    rc = rcb.main([
                        "--from-traces", str(mostly_wait_trace),
                        "--sym", str(sym_path),
                        "--write-cost-table", str(default_cost),
                    ])
                self.assertEqual(rc, 2)
                self.assertFalse(default_cost.exists())
                self.assertIn("refusing", err.getvalue())
                self.assertIn("wait_loop_pc_share=0.700", err.getvalue())

                # Writing to a scratch path succeeds and tags output biased_sample / low
                out = io.StringIO()
                with redirect_stdout(out):
                    rc = rcb.main([
                        "--from-traces", str(mostly_wait_trace),
                        "--sym", str(sym_path),
                        "--write-cost-table", str(scratch_cost),
                    ])
                self.assertEqual(rc, 0)
                doc_scratch, by_id_scratch = rcb.load_cost_table(scratch_cost)
                self.assertEqual(doc_scratch["measurement_status"], "biased_sample")
                self.assertEqual(doc_scratch["sampling_mode"], "mystery_sampler_v1")
                self.assertEqual(doc_scratch["wait_loop_only_frames"], 0)
                self.assertEqual(doc_scratch["wait_loop_pc_samples"], 35 * 28)
                self.assertAlmostEqual(doc_scratch["wait_loop_pc_share"], 0.7, places=6)
                self.assertTrue(doc_scratch["wait_loop_excluded"])
                self.assertEqual(by_id_scratch[0xA3]["status"], "biased_sample")
                self.assertEqual(by_id_scratch[0xA3]["confidence"], "low")

                # Control: real non-wait trace with the same unknown sampling_mode writes cleanly as measured/high
                out = io.StringIO()
                with redirect_stdout(out):
                    rc = rcb.main([
                        "--from-traces", str(clean_trace),
                        "--sym", str(sym_path),
                        "--write-cost-table", str(default_cost),
                    ])
                self.assertEqual(rc, 0)
                self.assertTrue(default_cost.is_file())
                doc_clean, by_id_clean = rcb.load_cost_table(default_cost)
                self.assertEqual(doc_clean["measurement_status"], "measured")
                self.assertAlmostEqual(doc_clean["wait_loop_pc_share"], 0.0, places=6)
                self.assertFalse(doc_clean["wait_loop_excluded"])
                self.assertEqual(by_id_clean[0xA3]["status"], "measured")
                self.assertEqual(by_id_clean[0xA3]["confidence"], "high")
                self.assertAlmostEqual(by_id_clean[0xA3]["median_share_per_active_instance"], 0.3, places=6)


if __name__ == "__main__":
    unittest.main()

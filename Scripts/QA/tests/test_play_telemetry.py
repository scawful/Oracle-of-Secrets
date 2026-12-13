#!/usr/bin/env python3
"""Unit tests for Scripts/QA/play_telemetry.py and play_telemetry.lua contracts.

Uses synthetic fixtures only (no ROM or emulator required).
"""
from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

QA_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = Path(__file__).resolve().parents[3]
if str(QA_DIR) not in sys.path:
    sys.path.insert(0, str(QA_DIR))

import play_telemetry as pt  # noqa: E402


def _write_jsonl(path: Path, records: list[dict | str]) -> Path:
    lines: list[str] = []
    for item in records:
        if isinstance(item, str):
            lines.append(item)
        else:
            lines.append(json.dumps(item, separators=(",", ":")))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


class _FakeBridge:
    def __init__(self, *, rom_info: dict | None = None, load_ok: bool = True):
        self.rom_info = rom_info or {}
        self.load_ok = load_ok
        self.calls: list[tuple[str, dict]] = []
        self.closed = False

    def send_command(self, cmd: str, params: dict, timeout: float = 2.0) -> dict:
        self.calls.append((cmd, dict(params)))
        if cmd == "ROMINFO":
            return {"success": True, "data": json.dumps(self.rom_info)}
        if cmd == "LOADSCRIPT":
            if self.load_ok:
                return {"success": True, "data": "42"}
            return {"success": False, "error": "load rejected"}
        return {"success": False, "error": f"unexpected {cmd}"}

    def close(self) -> None:
        self.closed = True


class TestPlayTelemetrySummarize(unittest.TestCase):
    def test_single_session_time_deaths_damage_pauses_saves(self) -> None:
        sha256 = "a" * 64
        sha1 = "b" * 40
        events = [
            {
                "schema": pt.EVENT_SCHEMA,
                "event": "session_start",
                "seq": 1,
                "session_id": "sess-1",
                "instance": "human-test",
                "frame": 1,
                "wall_ts": "2026-12-12T10:00:00Z",
                "rom_sha": sha256,
                "rom_sha256": sha256,
                "rom_sha1": sha1,
                "rom_name": "oos168x.sfc",
                "source": "human",
                "fps": 60,
            },
            {
                "event": "location_enter",
                "seq": 2,
                "session_id": "sess-1",
                "frame": 10,
                "enter_frame": 10,
                "location_key": "area:0x10",
                "kind": "area",
                "area_id": 0x10,
                "indoors": False,
                "rom_sha": sha256,
            },
            {
                "event": "location_leave",
                "seq": 3,
                "session_id": "sess-1",
                "frame": 130,
                "enter_frame": 10,
                "leave_frame": 130,
                "duration_frames": 120,
                "pause_frames": 0,
                "location_key": "area:0x10",
                "kind": "area",
                "area_id": 0x10,
                "indoors": False,
                "rom_sha": sha256,
            },
            {
                "event": "location_enter",
                "seq": 4,
                "session_id": "sess-1",
                "frame": 130,
                "enter_frame": 130,
                "location_key": "room:0x004A",
                "kind": "room",
                "room_id": 0x004A,
                "indoors": True,
                "rom_sha": sha256,
            },
            {
                "event": "pause_start",
                "seq": 5,
                "session_id": "sess-1",
                "frame": 200,
                "enter_frame": 200,
                "pause_kind": "item_menu",
                "location_key": "room:0x004A",
            },
            {
                "event": "pause_end",
                "seq": 6,
                "session_id": "sess-1",
                "frame": 260,
                "enter_frame": 200,
                "leave_frame": 260,
                "duration_frames": 60,
                "pause_kind": "item_menu",
                "location_key": "room:0x004A",
            },
            {
                "event": "pause_start",
                "seq": 7,
                "session_id": "sess-1",
                "frame": 300,
                "enter_frame": 300,
                "pause_kind": "dungeon_map",
                "location_key": "room:0x004A",
            },
            {
                "event": "pause_end",
                "seq": 8,
                "session_id": "sess-1",
                "frame": 330,
                "enter_frame": 300,
                "leave_frame": 330,
                "duration_frames": 30,
                "pause_kind": "dungeon_map",
                "location_key": "room:0x004A",
            },
            {
                "event": "damage",
                "seq": 9,
                "session_id": "sess-1",
                "frame": 350,
                "location_key": "room:0x004A",
                "amount": 8,
                "hp_before": 24,
                "hp_after": 16,
            },
            {
                "event": "location_leave",
                "seq": 10,
                "session_id": "sess-1",
                "frame": 430,
                "enter_frame": 130,
                "leave_frame": 430,
                "duration_frames": 300,
                "pause_frames": 90,
                "location_key": "room:0x004A",
                "kind": "room",
                "room_id": 0x004A,
                "indoors": True,
            },
            {
                "event": "location_enter",
                "seq": 11,
                "session_id": "sess-1",
                "frame": 430,
                "enter_frame": 430,
                "location_key": "room:0x005A",
                "kind": "room",
                "room_id": 0x005A,
                "indoors": True,
            },
            {
                "event": "damage",
                "seq": 12,
                "session_id": "sess-1",
                "frame": 500,
                "location_key": "room:0x005A",
                "amount": 12,
                "hp_before": 16,
                "hp_after": 4,
            },
            {
                "event": "fairy_revive",
                "seq": 13,
                "session_id": "sess-1",
                "frame": 520,
                "location_key": "room:0x005A",
            },
            {
                "event": "death",
                "seq": 14,
                "session_id": "sess-1",
                "frame": 610,
                "location_key": "room:0x005A",
            },
            {
                "event": "location_leave",
                "seq": 15,
                "session_id": "sess-1",
                "frame": 610,
                "enter_frame": 430,
                "leave_frame": 610,
                "duration_frames": 180,
                "pause_frames": 0,
                "location_key": "room:0x005A",
                "kind": "room",
                "room_id": 0x005A,
                "indoors": True,
                "reason": "death",
            },
            {
                "event": "save",
                "seq": 16,
                "session_id": "sess-1",
                "frame": 620,
                "location_key": "room:0x005A",
                "source": "game_over_save",
            },
            {
                "event": "session_end",
                "seq": 17,
                "session_id": "sess-1",
                "frame": 650,
                "total_frames": 650,
                "wall_ts": "2026-12-12T10:00:11Z",
                "reason": "script_ended",
            },
        ]

        sess = pt.summarize_session("sess-1", events, fps=60.0)
        self.assertTrue(sess["closed"])
        self.assertEqual(sess["rom_sha"], sha256)
        self.assertEqual(sess["rom_sha256s"], [sha256])
        self.assertEqual(sess["rom_sha1s"], [sha1])

        tot = sess["totals"]
        self.assertEqual(tot["session_span_frames"], 650)
        self.assertEqual(tot["location_frames"], 600)  # 120 + 300 + 180
        self.assertEqual(tot["pause_frames"], 90)
        self.assertEqual(tot["active_frames"], 510)
        self.assertEqual(tot["location_seconds"], 10.0)
        self.assertEqual(tot["active_seconds"], 8.5)
        self.assertEqual(tot["pause_count"], 2)
        self.assertEqual(tot["deaths"], 1)
        self.assertEqual(tot["fairy_revives"], 1)
        self.assertEqual(tot["damage_taken"], 20)
        self.assertEqual(tot["damage_hearts"], 2.5)
        self.assertEqual(tot["damage_hits"], 2)
        self.assertEqual(tot["saves"], 1)

        r4a = sess["locations_by_key"]["room:0x004A"]
        self.assertEqual(r4a["total_frames"], 300)
        self.assertEqual(r4a["pause_frames"], 90)  # Not double-counted with leave.pause_frames
        self.assertEqual(r4a["active_frames"], 210)
        self.assertEqual(r4a["pause_count"], 2)
        self.assertEqual(r4a["damage_taken"], 8)
        self.assertEqual(r4a["deaths"], 0)

        r5a = sess["locations_by_key"]["room:0x005A"]
        self.assertEqual(r5a["deaths"], 1)
        self.assertEqual(r5a["fairy_revives"], 1)
        self.assertEqual(r5a["saves"], 1)
        self.assertEqual(r5a["damage_taken"], 12)

    def test_backtracks_revisits_ping_pongs_and_same_room_retry(self) -> None:
        # Path: 4A -> (death/retry) -> 4A -> 3A -> 4A (ping-pong) -> 2A -> 3A (loop backtrack)
        seq = [
            ("room:0x004A", 0, 60),
            ("room:0x004A", 60, 120),  # same-room retry: NOT a backtrack
            ("room:0x003A", 120, 180),
            ("room:0x004A", 180, 240),  # 4A -> 3A -> 4A: backtrack + ping-pong
            ("room:0x002A", 240, 300),
            ("room:0x003A", 300, 360),  # 3A -> 4A -> 2A -> 3A: backtrack, NOT ping-pong
        ]
        events: list[dict] = []
        for loc, start, end in seq:
            events.append({"event": "location_enter", "frame": start, "location_key": loc})
            events.append({"event": "location_leave", "frame": end, "location_key": loc})

        sess = pt.summarize_session("bt-1", events)
        by_key = sess["locations_by_key"]

        self.assertEqual(by_key["room:0x004A"]["visits"], 3)
        self.assertEqual(by_key["room:0x004A"]["backtracks"], 1)
        self.assertEqual(by_key["room:0x004A"]["ping_pongs"], 1)

        self.assertEqual(by_key["room:0x003A"]["visits"], 2)
        self.assertEqual(by_key["room:0x003A"]["backtracks"], 1)
        self.assertEqual(by_key["room:0x003A"]["ping_pongs"], 0)

        self.assertEqual(by_key["room:0x002A"]["visits"], 1)
        self.assertEqual(by_key["room:0x002A"]["backtracks"], 0)
        self.assertEqual(by_key["room:0x002A"]["ping_pongs"], 0)

        self.assertEqual(sess["totals"]["backtracks"], 2)
        self.assertEqual(sess["totals"]["ping_pongs"], 1)

    def test_multi_session_aggregation_and_directory_discovery(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sub = root / "nested"
            sub.mkdir()

            _write_jsonl(
                root / "s1.jsonl",
                [
                    {"event": "session_start", "session_id": "s1", "frame": 1, "rom_sha": "1111"},
                    {"event": "location_enter", "session_id": "s1", "frame": 10, "location_key": "room:0x004A"},
                    {"event": "location_leave", "session_id": "s1", "frame": 130, "location_key": "room:0x004A"},
                    {"event": "location_enter", "session_id": "s1", "frame": 130, "location_key": "room:0x005A"},
                    {"event": "death", "session_id": "s1", "frame": 190, "location_key": "room:0x005A"},
                    {"event": "location_leave", "session_id": "s1", "frame": 190, "location_key": "room:0x005A"},
                    {"event": "location_enter", "session_id": "s1", "frame": 200, "location_key": "room:0x004A"},
                    {"event": "location_leave", "session_id": "s1", "frame": 260, "location_key": "room:0x004A"},
                    {"event": "session_end", "session_id": "s1", "frame": 260, "total_frames": 260},
                ],
            )
            _write_jsonl(
                sub / "s2.jsonl",
                [
                    {"event": "session_start", "session_id": "s2", "frame": 1, "rom_sha": "2222"},
                    {"event": "location_enter", "session_id": "s2", "frame": 10, "location_key": "room:0x004A"},
                    {"event": "damage", "session_id": "s2", "frame": 50, "location_key": "room:0x004A", "amount": 16},
                    {"event": "location_leave", "session_id": "s2", "frame": 190, "location_key": "room:0x004A"},
                    {"event": "location_enter", "session_id": "s2", "frame": 190, "location_key": "room:0x005A"},
                    {"event": "death", "session_id": "s2", "frame": 250, "location_key": "room:0x005A"},
                    {"event": "death", "session_id": "s2", "frame": 310, "location_key": "room:0x005A"},
                    {"event": "location_leave", "session_id": "s2", "frame": 310, "location_key": "room:0x005A"},
                    {"event": "session_end", "session_id": "s2", "frame": 310, "total_frames": 310},
                ],
            )

            summary = pt.summarize_paths([root], resolve_names=False)
            self.assertEqual(summary["session_count"], 2)
            self.assertEqual(len(summary["files_read"]), 2)
            self.assertEqual(summary["rom_shas"], ["1111", "2222"])

            agg = summary["aggregate"]
            self.assertEqual(agg["totals"]["visits"], 5)
            self.assertEqual(agg["totals"]["deaths"], 3)
            self.assertEqual(agg["totals"]["damage_taken"], 16)
            # Only s1 backtracked to 4A (s2 starting in 4A is NOT a cross-session backtrack)
            self.assertEqual(agg["totals"]["backtracks"], 1)
            self.assertEqual(agg["totals"]["ping_pongs"], 1)

            r4a = agg["locations_by_key"]["room:0x004A"]
            self.assertEqual(r4a["sessions"], 2)
            self.assertEqual(r4a["visits"], 3)
            self.assertEqual(r4a["backtracks"], 1)
            self.assertEqual(r4a["total_frames"], 360)  # (120 + 60) + 180

            r5a = agg["locations_by_key"]["room:0x005A"]
            self.assertEqual(r5a["deaths"], 3)
            self.assertEqual(agg["hotspots"]["top_deaths"][0]["location_key"], "room:0x005A")
            self.assertEqual(agg["hotspots"]["top_time"][0]["location_key"], "room:0x004A")
            self.assertEqual(agg["hotspots"]["top_backtracks"][0]["location_key"], "room:0x004A")
            self.assertEqual(agg["hotspots"]["top_damage"][0]["location_key"], "room:0x004A")

    def test_unclosed_session_heartbeat_and_open_pause_no_double_count(self) -> None:
        events = [
            {"event": "session_start", "session_id": "kill-1", "frame": 1, "rom_sha": "deadbeef"},
            {"event": "location_enter", "session_id": "kill-1", "frame": 100, "location_key": "room:0x002A"},
            {"event": "pause_start", "session_id": "kill-1", "frame": 200, "location_key": "room:0x002A"},
            {
                "event": "heartbeat",
                "session_id": "kill-1",
                "frame": 260,
                "location_key": "room:0x002A",
                "visit_enter_frame": 100,
                "visit_duration_frames": 160,
                "visit_pause_frames": 60,
                "paused": True,
            },
        ]
        sess = pt.summarize_session("kill-1", events)
        self.assertFalse(sess["closed"])
        self.assertEqual(sess["unclosed_visits"], 1)
        r2a = sess["locations_by_key"]["room:0x002A"]
        self.assertEqual(r2a["total_frames"], 160)
        self.assertEqual(r2a["pause_frames"], 60)  # Must NOT double-count open pause + heartbeat
        self.assertEqual(r2a["active_frames"], 100)
        self.assertEqual(r2a["pause_count"], 1)
        self.assertEqual(r2a["unclosed_visits"], 1)

    def test_malformed_lines_and_mesen_log_prefix_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "mixed.jsonl"
            _write_jsonl(
                log,
                [
                    "",
                    "[Lua] PLAY_TELEMETRY:" + json.dumps(
                        {"event": "location_enter", "session_id": "log-1", "frame": 10, "location_key": "area:0x29"}
                    ),
                    "{truncated json line",
                    "[1, 2, 3]",
                    "[Lua] PLAY_TELEMETRY:" + json.dumps(
                        {"event": "location_leave", "session_id": "log-1", "frame": 70, "location_key": "area:0x29"}
                    ),
                ],
            )
            summary = pt.summarize_paths([log], resolve_names=False)
            self.assertEqual(summary["parse_errors"], 2)
            self.assertEqual(summary["session_count"], 1)
            a29 = summary["aggregate"]["locations_by_key"]["area:0x29"]
            self.assertEqual(a29["total_frames"], 60)

    def test_location_name_resolution_synthetic_registry(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            reg = Path(tmp) / "location_registry.json"
            reg.write_text(
                json.dumps(
                    {
                        "dungeons": {
                            "D1_mushroom_grotto": {
                                "name": "Mushroom Grotto",
                                "rooms": {"0x4A": {"name": "Entrance"}},
                            }
                        },
                        "houses": {"kaly_hotel": {"name": "Kaly Hotel", "room": "0x10F"}},
                        "overworld_areas": {
                            "light_world": {"0x10": "Toadstool Woods"},
                            "dark_world": {"0x10": "Shrine Courage"},
                        },
                        "worlds": {
                            "lyra_sea": {
                                "coastal_label": "East Kalyxo",
                                "coastal_maps": ["0x90"],
                            }
                        },
                    }
                ),
                encoding="utf-8",
            )
            names = pt.load_location_names(reg)
            self.assertEqual(names["room:0x004A"], "Mushroom Grotto: Entrance")
            self.assertEqual(names["room:0x010F"], "Kaly Hotel")
            self.assertEqual(names["area:0x10"], "Kalyxo: Toadstool Woods")
            self.assertEqual(names["area:0x50"], "Eon Abyss: Shrine Courage")
            self.assertEqual(names["area:0x90"], "East Kalyxo")

            # Missing registry returns empty dict gracefully
            self.assertEqual(pt.load_location_names(Path(tmp) / "does_not_exist.json"), {})

    def test_min_frames_aggregates_before_filtering(self) -> None:
        grouped = {
            "s1": [
                {"event": "location_enter", "frame": 0, "location_key": "room:0x004A"},
                {"event": "location_leave", "frame": 40, "location_key": "room:0x004A"},
                {"event": "location_enter", "frame": 40, "location_key": "room:0x0001"},
                {"event": "location_leave", "frame": 50, "location_key": "room:0x0001"},
                {"event": "location_enter", "frame": 50, "location_key": "room:0x0099"},
                {"event": "death", "frame": 55, "location_key": "room:0x0099"},
                {"event": "location_leave", "frame": 55, "location_key": "room:0x0099"},
            ],
            "s2": [
                {"event": "location_enter", "frame": 0, "location_key": "room:0x004A"},
                {"event": "location_leave", "frame": 40, "location_key": "room:0x004A"},
                {"event": "location_enter", "frame": 40, "location_key": "room:0x0001"},
                {"event": "location_leave", "frame": 50, "location_key": "room:0x0001"},
            ],
        }
        summary = pt.summarize_events(grouped, min_frames=60)
        agg_keys = set(summary["aggregate"]["locations_by_key"].keys())
        self.assertIn("room:0x004A", agg_keys)  # 40 + 40 = 80 >= 60
        self.assertIn("room:0x0099", agg_keys)  # death > 0 retained
        self.assertNotIn("room:0x0001", agg_keys)  # 10 + 10 = 20 < 60

    def test_cli_summarize_formats_and_out_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            log = _write_jsonl(
                root / "play.jsonl",
                [
                    {"event": "session_start", "session_id": "cli-1", "frame": 1, "rom_sha": "abc123def456"},
                    {"event": "location_enter", "session_id": "cli-1", "frame": 10, "location_key": "room:0x004A"},
                    {"event": "location_leave", "session_id": "cli-1", "frame": 70, "location_key": "room:0x004A"},
                    {"event": "session_end", "session_id": "cli-1", "frame": 70, "total_frames": 70},
                ],
            )
            out_json = root / "summary.json"
            rc = pt.main(["summarize", str(log), "--no-names", "--format", "json", "--out", str(out_json)])
            self.assertEqual(rc, 0)
            parsed = json.loads(out_json.read_text(encoding="utf-8"))
            self.assertEqual(parsed["schema"], pt.SUMMARY_SCHEMA)
            self.assertEqual(parsed["aggregate"]["locations_by_key"]["room:0x004A"]["total_frames"], 60)

            for fmt, needle in (("text", "Play Telemetry Summary"), ("markdown", "# Play Telemetry Summary")):
                buf = io.StringIO()
                with mock.patch.object(sys, "stdout", buf):
                    rc_fmt = pt.main(["summarize", str(log), "--no-names", "--format", fmt])
                self.assertEqual(rc_fmt, 0)
                self.assertIn(needle, buf.getvalue())

            err_buf = io.StringIO()
            with mock.patch.object(sys, "stderr", err_buf):
                rc_missing = pt.main(["summarize", str(root / "missing.jsonl")])
            self.assertEqual(rc_missing, 2)


class TestPlayTelemetryAttachAndContracts(unittest.TestCase):
    def test_build_telemetry_script_content_wraps_config(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fake_lua = root / "play_telemetry.lua"
            fake_lua.write_text("-- body\nreturn {}\n", encoding="utf-8")
            content = pt.build_telemetry_script_content(
                root / "telemetry",
                "sess-99",
                "oos-test",
                rom_sha256="ABCDEF0123",
                rom_path="/tmp/fake.sfc",
                source="unit",
                heartbeat_frames=900,
                script_path=fake_lua,
            )
            self.assertIn("_G.OOS_PLAY_TELEMETRY_CONFIG = {", content)
            self.assertIn('session_id = "sess-99"', content)
            self.assertIn('instance_id = "oos-test"', content)
            self.assertIn('rom_sha256 = "abcdef0123"', content)
            self.assertIn("heartbeat_frames = 900,", content)
            self.assertTrue(content.endswith("-- body\nreturn {}\n"))

    def test_attach_telemetry_uses_socket_bridge_name_and_idempotent_marker(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fake_lua = root / "play_telemetry.lua"
            fake_lua.write_text("-- telemetry lua\nreturn {}\n", encoding="utf-8")
            fake_rom = root / "fake.sfc"
            fake_rom.write_bytes(b"SYNTHETIC_ROM_BYTES")
            expected_sha256 = hashlib.sha256(b"SYNTHETIC_ROM_BYTES").hexdigest()
            fake_sock = root / "mesen2-test.sock"
            fake_sock.write_text("", encoding="utf-8")

            bridges: list[_FakeBridge] = []

            def fake_connect(_sock: Path | str) -> _FakeBridge:
                b = _FakeBridge()
                bridges.append(b)
                return b

            out_dir = root / "telemetry"
            res1 = pt.attach_telemetry(
                fake_sock,
                out_dir,
                session_id="sess-attach",
                instance_id="test-inst",
                rom_path=fake_rom,
                script_path=fake_lua,
                connect_fn=fake_connect,
            )
            self.assertEqual(res1["status"], "attached")
            self.assertEqual(res1["rom_sha256"], expected_sha256)
            self.assertEqual(res1["script_id"], "42")
            self.assertEqual(len(bridges), 1)
            self.assertTrue(bridges[0].closed)
            load_calls = [p for cmd, p in bridges[0].calls if cmd == "LOADSCRIPT"]
            self.assertEqual(len(load_calls), 1)
            # Critical Mesen2-OOS contract: name starts with mesen_socket_bridge
            self.assertTrue(load_calls[0]["name"].startswith("mesen_socket_bridge"))
            self.assertIn(expected_sha256, load_calls[0]["content"])

            # Second attach without --force is idempotent
            res2 = pt.attach_telemetry(
                fake_sock,
                out_dir,
                session_id="sess-attach",
                instance_id="test-inst",
                rom_path=fake_rom,
                script_path=fake_lua,
                connect_fn=fake_connect,
            )
            self.assertEqual(res2["status"], "already_attached")
            self.assertEqual(len(bridges), 1)

            # With force=True it re-attaches
            res3 = pt.attach_telemetry(
                fake_sock,
                out_dir,
                session_id="sess-attach-2",
                instance_id="test-inst",
                rom_path=fake_rom,
                script_path=fake_lua,
                force=True,
                connect_fn=fake_connect,
            )
            self.assertEqual(res3["status"], "attached")
            self.assertEqual(len(bridges), 2)

    def test_lua_script_static_contract(self) -> None:
        lua_path = REPO_ROOT / "Scripts" / "Lua" / "play_telemetry.lua"
        self.assertTrue(lua_path.is_file(), f"Missing {lua_path}")
        src = lua_path.read_text(encoding="utf-8")

        self.assertIn('"oos-play-telemetry-v1"', src)
        for addr in (
            "0x7E0010",
            "0x7E0011",
            "0x7E001B",
            "0x7E008A",
            "0x7E00A0",
            "0x7EF35C",
            "0x7EF36C",
            "0x7EF36D",
            "0x7EF405",
            "0x00894A",
            "0x80894A",
        ):
            self.assertIn(addr, src, f"Expected address {addr} in play_telemetry.lua")

        for ev in (
            '"session_start"',
            '"location_enter"',
            '"location_leave"',
            '"damage"',
            '"death"',
            '"fairy_revive"',
            '"pause_start"',
            '"pause_end"',
            '"save"',
            '"heartbeat"',
            '"session_end"',
        ):
            self.assertIn(ev, src, f"Expected event {ev} in play_telemetry.lua")

        # Dialogue submodule $02 must not be classified as a pause menu
        pause_block = src.split("local PAUSE_SUBMODULES = {", 1)[1].split("}", 1)[0]
        for sub in ("0x01", "0x03", "0x07", "0x0B"):
            self.assertIn(f"[{sub}]", pause_block)
        self.assertNotIn("[0x02]", pause_block)
        # Avoid Lua 5.2+ deprecated %z pattern
        self.assertNotIn("%z", src)

    def test_launcher_opt_in_flag_contract(self) -> None:
        launcher = REPO_ROOT / "Scripts" / "Mesen2" / "mesen2_launch_instance.sh"
        if launcher.is_file():
            src = launcher.read_text(encoding="utf-8")
        else:
            diff_file = REPO_ROOT / "lane.diff"
            self.assertTrue(diff_file.is_file(), f"Missing {launcher} and {diff_file}")
            src = diff_file.read_text(encoding="utf-8")
        for token in (
            "--play-telemetry",
            "--no-play-telemetry",
            "--telemetry-dir",
            "--telemetry-session",
            "OOS_PLAY_TELEMETRY",
            "Scripts/QA/play_telemetry.py",
        ):
            self.assertIn(token, src, f"Expected {token} in mesen2_launch_instance.sh")


if __name__ == "__main__":
    unittest.main()

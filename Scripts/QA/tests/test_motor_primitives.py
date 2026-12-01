"""Unit tests for Lane T7 motor primitives (enter_ow_door, dismiss_messages, HpPinFixture, provenance)."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

QA_DIR = Path(__file__).resolve().parents[1]
AGENTS_DIR = Path(__file__).resolve().parents[2] / "Agents"
for path in (str(QA_DIR), str(AGENTS_DIR)):
    if path not in sys.path:
        sys.path.insert(0, path)

import campaign_motor as motor
from lakesnes_gauntlet import (
    SRAM_CUR_HP,
    SRAM_MAX_HP,
    WRAM_AREA,
    WRAM_BRIGHT,
    WRAM_INDOORS,
    WRAM_LINK_DIR,
    WRAM_LINK_X,
    WRAM_LINK_Y,
    WRAM_MESSAGE,
    WRAM_MODULE,
    WRAM_MSG_SUB,
    WRAM_ROOM,
    WRAM_SUB,
)
import native_evidence as evidence


class FakeRuntime:
    """Deterministic in-memory runtime stub for testing motor primitives."""

    def __init__(self, *, x: int = 3300, y: int = 3570, area: int = 0x36,
                 ow_x_off: int = 384, ow_y_off: int = 3072,
                 ow_x_mask: int = 0x007E, ow_y_mask: int = 0x03F0,
                 door_tile_index: int | None = 0x0EA0,
                 door_room: int = 0x98,
                 door_min_x: int | None = None,
                 door_max_x: int | None = None,
                 door_trigger_y: int = 3552,
                 hp: int = 40, max_hp: int = 40) -> None:
        self.mem: dict[int, int] = {}
        self.w8(WRAM_MODULE, motor.MODULE_OVERWORLD)
        self.w8(WRAM_SUB, 0)
        self.w8(WRAM_BRIGHT, 0x0F)
        self.w8(WRAM_INDOORS, 0)
        self.w8(WRAM_AREA, area)
        self.w16(WRAM_ROOM, 0)
        self.w16(WRAM_LINK_X, x)
        self.w16(WRAM_LINK_Y, y)
        self.w8(WRAM_LINK_DIR, 2)  # down
        self.w8(WRAM_MSG_SUB, 0)
        self.w16(WRAM_MESSAGE, 0)
        self.w16(motor.WRAM_OW_Y_OFF, ow_y_off)
        self.w16(motor.WRAM_OW_Y_MASK, ow_y_mask)
        self.w16(motor.WRAM_OW_X_OFF, ow_x_off)
        self.w16(motor.WRAM_OW_X_MASK, ow_x_mask)
        self.w8(SRAM_MAX_HP, max_hp)
        self.w8(SRAM_CUR_HP, hp)

        self.door_tile_index = door_tile_index
        self.door_room = door_room
        self.door_min_x = door_min_x
        self.door_max_x = door_max_x
        self.door_trigger_y = door_trigger_y
        self._transition_countdown = 0
        self._msg_queue: list[tuple[int, int]] = []  # (msg_id, presses_needed)
        self._damage_schedule: dict[int, int] = {}  # frame -> damage
        self.frame = 0
        self.button_log: list[tuple[int, str]] = []
        self.saved_states: list[bytes] = []

    def u8(self, addr: int) -> int:
        return self.mem.get(addr, 0) & 0xFF

    def u16(self, addr: int) -> int:
        return self.u8(addr) | (self.u8(addr + 1) << 8)

    def w8(self, addr: int, val: int) -> None:
        self.mem[addr] = val & 0xFF

    def w16(self, addr: int, val: int) -> None:
        self.mem[addr] = val & 0xFF
        self.mem[addr + 1] = (val >> 8) & 0xFF

    def probe(self) -> dict:
        return {
            "indoors": self.u8(WRAM_INDOORS),
            "area": self.u8(WRAM_AREA),
            "room": self.u16(WRAM_ROOM),
            "x": self.u16(WRAM_LINK_X),
            "y": self.u16(WRAM_LINK_Y),
            "module": self.u8(WRAM_MODULE),
            "sub": self.u8(WRAM_SUB),
            "bright_q": self.u8(WRAM_BRIGHT),
            "msg_sub": self.u8(WRAM_MSG_SUB),
            "message": self.u16(WRAM_MESSAGE),
            "dir": self.u8(WRAM_LINK_DIR),
        }

    def save_state(self) -> bytes:
        blob = json.dumps({"frame": self.frame, "room": self.u16(WRAM_ROOM)}).encode("utf-8")
        self.saved_states.append(blob)
        return blob

    def queue_messages(self, items: list[tuple[int, int]]) -> None:
        self._msg_queue = list(items)
        if self._msg_queue:
            self.w8(WRAM_MODULE, motor.MODULE_INTERFACE)
            self.w8(WRAM_SUB, motor.SUB_DISPLAY_MESSAGE)
            self.w8(WRAM_MSG_SUB, 1)
            self.w16(WRAM_MESSAGE, self._msg_queue[0][0])

    def step(self, frames: int = 1, buttons: str = "") -> list:
        btn = buttons.upper() if isinstance(buttons, str) else ""
        self.button_log.append((frames, btn))
        for _ in range(frames):
            self.frame += 1
            if self.frame in self._damage_schedule:
                dmg = self._damage_schedule[self.frame]
                self.w8(SRAM_CUR_HP, max(0, self.u8(SRAM_CUR_HP) - dmg))

            # Handle open message box
            if self._msg_queue and btn == "A":
                # Consume 1 press on the first frame of an A hold
                pass

            if self._transition_countdown > 0:
                self._transition_countdown -= 1
                if self._transition_countdown == 0:
                    self.w8(WRAM_INDOORS, 1)
                    self.w8(WRAM_MODULE, motor.MODULE_UNDERWORLD)
                    self.w8(WRAM_SUB, 0)
                    self.w8(WRAM_BRIGHT, 0x0F)
                    self.w16(WRAM_ROOM, self.door_room)
                continue

            if self.u8(WRAM_MODULE) == motor.MODULE_OVERWORLD:
                x = self.u16(WRAM_LINK_X)
                y = self.u16(WRAM_LINK_Y)
                if btn == "LEFT":
                    self.w8(WRAM_LINK_DIR, 4)
                    self.w16(WRAM_LINK_X, x - 1)
                elif btn == "RIGHT":
                    self.w8(WRAM_LINK_DIR, 6)
                    self.w16(WRAM_LINK_X, x + 1)
                elif btn == "DOWN":
                    self.w8(WRAM_LINK_DIR, 2)
                    self.w16(WRAM_LINK_Y, y + 1)
                elif btn == "UP":
                    self.w8(WRAM_LINK_DIR, motor.DIR_UP)
                    if y > self.door_trigger_y:
                        self.w16(WRAM_LINK_Y, y - 1)
                        y = y - 1
                    # Check door trigger
                    if self.door_tile_index is not None and y <= self.door_trigger_y:
                        off = motor.ow_entrance_tile_offset(
                            x, y,
                            self.u16(motor.WRAM_OW_Y_OFF),
                            self.u16(motor.WRAM_OW_Y_MASK),
                            self.u16(motor.WRAM_OW_X_OFF),
                            self.u16(motor.WRAM_OW_X_MASK),
                        )
                        x_ok = True
                        if self.door_min_x is not None and x < self.door_min_x:
                            x_ok = False
                        if self.door_max_x is not None and x > self.door_max_x:
                            x_ok = False
                        if off == self.door_tile_index and x_ok:
                            self.w8(WRAM_MODULE, motor.MODULE_SPOTLIGHT_CLOSE)
                            self._transition_countdown = 12

        if self._msg_queue and btn == "A":
            msg_id, remaining = self._msg_queue[0]
            remaining -= 1
            if remaining <= 0:
                self._msg_queue.pop(0)
                if self._msg_queue:
                    self.w16(WRAM_MESSAGE, self._msg_queue[0][0])
                else:
                    self.w8(WRAM_MODULE, motor.MODULE_OVERWORLD)
                    self.w8(WRAM_SUB, 0)
                    self.w8(WRAM_MSG_SUB, 0)
            else:
                self._msg_queue[0] = (msg_id, remaining)
        return []


def _make_synthetic_rom() -> bytes:
    rom = bytearray(0x350000)
    # Mark expanded entrance signature
    rom[motor.EXPANDED_ENTRANCE_SIG_PC:motor.EXPANDED_ENTRANCE_SIG_PC + len(motor.EXPANDED_ENTRANCE_SIG)] = (
        motor.EXPANDED_ENTRANCE_SIG
    )
    # Base entrance slot 5: map 0x33, tile 0x0796, eid 0x01 -> room 0x0104
    slot = 5
    rom[motor.OW_ENTRANCE_SCREENS_PC + slot * 2:motor.OW_ENTRANCE_SCREENS_PC + slot * 2 + 2] = (0x0033).to_bytes(2, "little")
    rom[motor.OW_ENTRANCE_TILES_PC + slot * 2:motor.OW_ENTRANCE_TILES_PC + slot * 2 + 2] = (0x0796).to_bytes(2, "little")
    rom[motor.OW_ENTRANCE_IDS_PC + slot] = 0x01
    rom[motor.EXPANDED_ENTRANCE_ROOMS_PC + 0x01 * 2:motor.EXPANDED_ENTRANCE_ROOMS_PC + 0x01 * 2 + 2] = (0x0104).to_bytes(2, "little")

    # OOSX header + overflow slot 2: map 0x36, tile 0x0EA0, eid 0x27 -> room 0x0098
    rom[motor.OOSX_META_PC:motor.OOSX_META_PC + 6] = b"OOSX\x01\x00"
    rom[motor.OOSX_META_PC + 0x0A:motor.OOSX_META_PC + 0x0C] = b"\x00\x01"
    rom[motor.OOSX_META_PC + 0x11:motor.OOSX_META_PC + 0x14] = b"\x81\x00\x01"
    rom[motor.OOSX_META_PC + 0x1C:motor.OOSX_META_PC + 0x20] = b"\x00\x80\x5E\x00"
    oslot = 2
    rom[motor.OOSX_ENTRANCE_SCREENS_PC + oslot * 2:motor.OOSX_ENTRANCE_SCREENS_PC + oslot * 2 + 2] = (0x0036).to_bytes(2, "little")
    rom[motor.OOSX_ENTRANCE_TILES_PC + oslot * 2:motor.OOSX_ENTRANCE_TILES_PC + oslot * 2 + 2] = (0x0EA0).to_bytes(2, "little")
    rom[motor.OOSX_ENTRANCE_IDS_PC + oslot] = 0x27
    rom[motor.EXPANDED_ENTRANCE_ROOMS_PC + 0x27 * 2:motor.EXPANDED_ENTRANCE_ROOMS_PC + 0x27 * 2 + 2] = (0x0098).to_bytes(2, "little")
    return bytes(rom)


class TestOverworldDoorAlignment(unittest.TestCase):
    def test_d6_alignment_math_matches_entrances_asm(self) -> None:
        # D6 Goron Mines ($36, parent $36: col=6 -> origin_x=3072 -> ow_x_off=384, row=6 -> origin_y=3072)
        # Tile index $0EA0 -> cell = 0x0750 -> tile_y = 29, tile_x = 16
        # column_x = 3072 + 16*16 = 3328..3343; door_y = 3072 + 29*16 = 3536
        align = motor.ow_door_alignment(0x0EA0, ow_y_off=3072, ow_x_off=384)
        self.assertEqual(align["tile_x"], 16)
        self.assertEqual(align["tile_y"], 29)
        self.assertEqual(align["column_x_min"], 3328)
        self.assertEqual(align["column_x_max"], 3343)
        self.assertEqual(align["target_x"], 3332)
        self.assertEqual(align["door_y"], 3536)

        # Every X in 3328..3343 at y=3536 hits $0EA0
        for x in (3328, 3332, 3343):
            self.assertEqual(
                motor.ow_entrance_tile_offset(x, 3536, 3072, 0x03F0, 384, 0x007E),
                0x0EA0,
            )
        # X=3352 hits right neighbor $0EA2 (solid gatepost)
        self.assertEqual(
            motor.ow_entrance_tile_offset(3352, 3536, 3072, 0x03F0, 384, 0x007E),
            0x0EA2,
        )

    def test_lookup_base_and_oosx_entrances(self) -> None:
        rom = _make_synthetic_rom()
        house = motor.lookup_ow_entrance(rom, 0x33, 0x01)
        self.assertEqual(house["source"], "base")
        self.assertEqual(house["tile_index"], 0x0796)
        self.assertEqual(house["room_id"], 0x0104)

        mines = motor.lookup_ow_entrance(rom, 0x36, 0x27)
        self.assertEqual(mines["source"], "oosx")
        self.assertEqual(mines["tile_index"], 0x0EA0)
        self.assertEqual(mines["room_id"], 0x0098)

        with self.assertRaises(KeyError):
            motor.lookup_ow_entrance(rom, 0x36, 0x99)

    def test_enter_ow_door_natural_entry_and_inset_fallback(self) -> None:
        rom = _make_synthetic_rom()
        # Require strict x in 3328..3330 (so initial inset +4 at 3332 stalls, fallback +0 succeeds!)
        rt = FakeRuntime(
            x=3310, y=3560, area=0x36,
            ow_x_off=384, ow_y_off=3072,
            door_tile_index=0x0EA0, door_room=0x98,
            door_min_x=3328, door_max_x=3330, door_trigger_y=3536,
        )
        with tempfile.TemporaryDirectory() as tmp:
            # The run declares it began naturally (e.g. file select + walking).
            res = motor.enter_ow_door(
                rt, 0x36, 0x27, rom_bytes=rom, run_dir=Path(tmp), run_provenance="natural"
            )
            self.assertTrue(res["ok"], res)
            self.assertEqual(res["provenance"], "natural")
            self.assertEqual(res["room"], 0x98)
            prov = json.loads((Path(tmp) / "provenance.json").read_text(encoding="utf-8"))
            self.assertEqual(prov["provenance"], "natural")
            # The real walk_progress module received a record.
            lines = (Path(tmp) / "progress.jsonl").read_text(encoding="utf-8").splitlines()
            self.assertEqual(json.loads(lines[-1])["provenance"], "natural")

    def test_enter_ow_door_without_run_history_is_unknown(self) -> None:
        """Review 2026-12-02 MEDIUM 17: no recorded run provenance -> unknown, not natural."""
        rom = _make_synthetic_rom()
        rt = FakeRuntime(
            x=3310, y=3560, area=0x36,
            ow_x_off=384, ow_y_off=3072,
            door_tile_index=0x0EA0, door_room=0x98,
            door_min_x=3328, door_max_x=3330, door_trigger_y=3536,
        )
        with tempfile.TemporaryDirectory() as tmp:
            res = motor.enter_ow_door(rt, 0x36, 0x27, rom_bytes=rom, run_dir=Path(tmp))
            self.assertTrue(res["ok"], res)
            self.assertEqual(res["provenance"], "unknown")
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "provenance.json").write_text(json.dumps({"provenance": "warp"}))
            self.assertEqual(motor.carried_provenance("natural", run_dir=tmp), "warp")

    def test_enter_ow_door_reports_failure_when_blocked(self) -> None:
        rt = FakeRuntime(x=3328, y=3560, door_tile_index=None)
        res = motor.enter_ow_door(rt, 0x36, 0x27, tile_index=0x0EA0, expected_room=0x98, max_push_frames=64)
        self.assertFalse(res["ok"])
        self.assertEqual(res["reason"], "door_did_not_trigger")


class TestDismissMessagesAndHpPin(unittest.TestCase):
    def test_dismiss_messages_logs_unique_ids_and_closes(self) -> None:
        rt = FakeRuntime()
        rt.queue_messages([(0x0052, 2), (0x01E0, 1)])
        self.assertTrue(motor.is_message_open(rt))

        res = motor.dismiss_messages(rt, max_presses=10, press_frames=2, settle_frames=4)
        self.assertTrue(res["ok"])
        self.assertTrue(res["dismissed"])
        self.assertEqual(res["message_ids"], [0x0052, 0x01E0])
        self.assertEqual(res["presses"], 3)
        self.assertFalse(motor.is_message_open(rt))

    def test_dismiss_messages_noop_when_closed(self) -> None:
        rt = FakeRuntime()
        res = motor.dismiss_messages(rt)
        self.assertTrue(res["ok"])
        self.assertFalse(res["dismissed"])
        self.assertEqual(res["message_ids"], [])
        self.assertEqual(res["presses"], 0)

    def test_hp_pin_logs_damage_restores_hp_and_tags_fixture(self) -> None:
        rt = FakeRuntime(hp=40, max_hp=40)
        rt._damage_schedule = {2: 8, 6: 16}  # 1 heart, then 2 hearts
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp)
            pin = motor.HpPinFixture(enabled=True, run_dir=run_dir)
            motor._step_with_hp_pin(rt, 10, "", hp_pin=pin, chunk=2)

            self.assertEqual(rt.u8(SRAM_CUR_HP), 40)
            summary = pin.summary()
            self.assertEqual(summary["provenance"], "fixture")
            self.assertEqual(summary["hit_count"], 2)
            self.assertEqual(summary["total_damage"], 24)
            self.assertEqual(summary["total_hearts_lost"], 3.0)

            prov = json.loads((run_dir / "provenance.json").read_text(encoding="utf-8"))
            self.assertEqual(prov["provenance"], "fixture")
            self.assertIn("hp_pin", prov["fixtures"])

    def test_cli_hp_pin_flag(self) -> None:
        parser = motor.add_motor_cli_args(argparse.ArgumentParser())
        args_default = parser.parse_args([])
        self.assertFalse(args_default.hp_pin)
        args_pinned = parser.parse_args(["--hp-pin"])
        self.assertTrue(args_pinned.hp_pin)

    def test_walk_progress_hook_optional_and_callable(self) -> None:
        rt = FakeRuntime()
        with mock.patch.object(motor, "_walk_progress_mod", None):
            self.assertFalse(motor.emit_walk_progress(rt, step_label="test"))

        # No run dir known: nothing to write.
        with mock.patch.dict("os.environ", {"OOS_NATIVE_SESSION_RUN_DIR": ""}):
            self.assertFalse(motor.emit_walk_progress(rt, step_label="test"))

    def test_walk_progress_writes_through_real_module(self) -> None:
        """Review 2026-12-02 MEDIUM 16: use the real walk_progress signature, no MagicMock."""
        import walk_progress

        self.assertIs(motor._walk_progress_mod, walk_progress)
        rt = FakeRuntime()
        with tempfile.TemporaryDirectory() as tmp:
            self.assertTrue(motor.emit_walk_progress(
                rt, step_label="enter_room", provenance="natural", run_dir=tmp, extra={"ok": True}
            ))
            rec = json.loads((Path(tmp) / "progress.jsonl").read_text(encoding="utf-8").splitlines()[-1])
            self.assertEqual(rec["step_label"], "enter_room")
            self.assertEqual(rec["provenance"], "natural")
        # A real write failure propagates instead of returning False silently.
        with tempfile.TemporaryDirectory() as tmp:
            blocker = Path(tmp) / "file"
            blocker.write_text("x")
            with self.assertRaises(OSError):
                motor.emit_walk_progress(rt, step_label="x", run_dir=blocker / "sub")


class TestProvenanceHelpers(unittest.TestCase):
    def test_combine_and_merge_provenance(self) -> None:
        self.assertEqual(evidence.combine_provenance("natural", "natural"), "natural")
        self.assertEqual(evidence.combine_provenance("natural", "fixture"), "fixture")
        self.assertEqual(evidence.combine_provenance("fixture", "warp"), "warp")
        self.assertEqual(evidence.combine_provenance("natural", "unknown"), "unknown")

        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp)
            evidence.tag_run_provenance(run_dir, "natural", reason="walk")
            evidence.tag_run_provenance(run_dir, "fixture", reason="hp-pin", fixtures=["hp_pin"])
            # Subsequent natural tag must NOT downgrade fixture back to natural!
            evidence.tag_run_provenance(run_dir, "natural", reason="later step")
            data = json.loads((run_dir / "provenance.json").read_text(encoding="utf-8"))
            self.assertEqual(data["provenance"], "fixture")
            self.assertEqual(data["fixtures"], ["hp_pin"])


if __name__ == "__main__":
    unittest.main()

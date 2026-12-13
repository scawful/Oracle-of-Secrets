"""Unit tests for Scripts/QA/settle_oracle.py."""
from __future__ import annotations

import ast
import sys
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "Scripts" / "QA"))

import settle_oracle  # noqa: E402
from settle_oracle import (  # noqa: E402
    Sample,
    SettleClass,
    classify_sample,
    is_playable_settled,
    is_settled_playable_state,
    reject_force_sub0_for_proof,
    wait_until_settled,
)


def _s(mod: int, sub: int, bright: int = 0x0F, room: int | None = 0x56, frame: int = 0) -> Sample:
    return Sample(module=mod, submodule=sub, bright=bright, room=room, indoors=1, frame=frame)


class SettleOracleTests(unittest.TestCase):
    def test_unknown_room_cannot_prove_a_named_destination(self) -> None:
        unknown = _s(7, 0, room=None)
        self.assertTrue(is_playable_settled(unknown))
        for room in (0x70, 0):
            with self.subTest(room=room):
                observed = _s(7, 0, room=room)
                self.assertTrue(is_playable_settled(observed, expected_room=room))
                self.assertFalse(is_playable_settled(observed, expected_room=room, require_indoors=False))
                self.assertFalse(is_playable_settled(unknown, expected_room=room))
                self.assertEqual(classify_sample(unknown, expected_room=room), SettleClass.NOT_SETTLED)
                result = wait_until_settled([unknown, unknown], expected_room=room, stable_frames=2)
                self.assertFalse(result.ok)
                self.assertEqual(result.stable_frames, 0)

    def test_missing_room_resets_destination_stability(self) -> None:
        samples = [_s(7, 0, room=room, frame=i) for i, room in enumerate((0x70, None, 0x70, 0x70))]
        result = wait_until_settled(samples, expected_room=0x70, stable_frames=2)
        self.assertTrue(result.ok)
        self.assertEqual(result.frames_waited, 4)

    def test_settled_underworld(self) -> None:
        samples = [_s(7, 0, frame=i) for i in range(8)]
        result = wait_until_settled(samples, expected_room=0x56, stable_frames=4)
        self.assertTrue(result.ok)
        self.assertEqual(result.settle_class, SettleClass.SETTLED)

    def test_fade_stall_sub_15(self) -> None:
        samples = [_s(7, 0x15, bright=0, frame=i) for i in range(200)]
        result = wait_until_settled(samples, fade_stall_frames=50, stable_frames=4)
        self.assertFalse(result.ok)
        self.assertEqual(result.settle_class, SettleClass.FADE_STALL)

    def test_mod_1b_module_27(self) -> None:
        samples = [_s(0x1B, 0, bright=0, room=0, frame=i) for i in range(10)]
        result = wait_until_settled(samples, stable_frames=2)
        self.assertFalse(result.ok)
        self.assertIn(result.settle_class, (SettleClass.MOD_1B, SettleClass.MODULE_27))

    def test_wrong_room(self) -> None:
        samples = [_s(7, 0, room=0x10, frame=i) for i in range(8)]
        result = wait_until_settled(samples, expected_room=0x56, stable_frames=2)
        self.assertFalse(result.ok)
        self.assertEqual(result.settle_class, SettleClass.WRONG_ROOM)

    def test_file_select(self) -> None:
        samples = [_s(0x02, 0, bright=0, room=0, frame=i) for i in range(5)]
        result = wait_until_settled(samples, stable_frames=2)
        self.assertFalse(result.ok)
        self.assertEqual(result.settle_class, SettleClass.FILE_SELECT)

    def test_force_sub0_cannot_prove(self) -> None:
        samples = [_s(7, 0, frame=i) for i in range(8)]
        result = wait_until_settled(samples, force_sub0_mode=True, stable_frames=2)
        self.assertFalse(result.ok)
        self.assertEqual(result.settle_class, SettleClass.FORCE_SUB0_DIAGNOSTIC)
        self.assertIsNotNone(
            reject_force_sub0_for_proof(force_sub0_mode=True, climb_proven=True)
        )

    def test_classify_fade(self) -> None:
        sc = classify_sample(_s(7, 0x21, bright=0), frames_in_state=200, fade_stall_frames=100)
        self.assertEqual(sc, SettleClass.FADE_STALL)

    def test_is_settled_playable_state_table(self) -> None:
        cases = [
            ("underworld_settled", 0x07, 0x00, 0x0F, {}, True),
            ("overworld_settled", 0x09, 0x00, 0x0F, {}, True),
            ("special_ow_settled", 0x0B, 0x00, 0x0F, {}, True),
            ("title_module", 0x00, 0x00, 0x0F, {}, False),
            ("file_select_module", 0x01, 0x00, 0x0F, {}, False),
            ("underworld_load_module", 0x06, 0x00, 0x0F, {}, False),
            ("overworld_load_module", 0x08, 0x00, 0x0F, {}, False),
            ("cutscene_module", 0x0D, 0x00, 0x0F, {}, False),
            ("interface_module", 0x0E, 0x00, 0x0F, {}, False),
            ("save_quit_module", 0x17, 0x00, 0x0F, {}, False),
            ("spawn_select_module", 0x1B, 0x00, 0x0F, {}, False),
            ("nonzero_sub_01", 0x07, 0x01, 0x0F, {}, False),
            ("fade_sub_0f", 0x09, 0x0F, 0x0F, {}, False),
            ("fade_sub_15", 0x07, 0x15, 0x0F, {}, False),
            ("fade_sub_21", 0x0B, 0x21, 0x0F, {}, False),
            ("black_screen", 0x09, 0x00, 0x00, {}, False),
            ("mid_fade_bright", 0x07, 0x00, 0x08, {}, False),
            ("almost_bright_0e", 0x09, 0x00, 0x0E, {}, False),
            ("forced_blank_80", 0x09, 0x00, 0x80, {}, False),
            ("forced_blank_8f", 0x09, 0x00, 0x8F, {}, False),
            ("quiet_false_ignores_msg_sub_none", 0x09, 0x00, 0x0F, {"quiet_message": False, "msg_sub": None}, True),
            ("quiet_false_ignores_msg_sub_nonzero", 0x09, 0x00, 0x0F, {"quiet_message": False, "msg_sub": 1}, True),
            ("quiet_true_msg_sub_zero", 0x09, 0x00, 0x0F, {"quiet_message": True, "msg_sub": 0}, True),
            ("quiet_true_msg_sub_nonzero", 0x09, 0x00, 0x0F, {"quiet_message": True, "msg_sub": 1}, False),
            ("quiet_true_msg_sub_none", 0x09, 0x00, 0x0F, {"quiet_message": True, "msg_sub": None}, False),
            ("quiet_true_still_checks_sub", 0x07, 0x01, 0x0F, {"quiet_message": True, "msg_sub": 0}, False),
            ("quiet_true_still_checks_bright", 0x07, 0x00, 0x08, {"quiet_message": True, "msg_sub": 0}, False),
            ("custom_playable_excludes_07", 0x07, 0x00, 0x0F, {"playable_modules": (0x09,)}, False),
            ("custom_playable_includes_09", 0x09, 0x00, 0x0F, {"playable_modules": (0x09,)}, True),
        ]
        for label, mod, sub, bright, kwargs, expected in cases:
            with self.subTest(case=label):
                self.assertEqual(
                    is_settled_playable_state(mod, sub, bright, **kwargs),
                    expected,
                )

    def test_is_playable_settled_delegates_to_shared_predicate(self) -> None:
        with mock.patch.object(
            settle_oracle,
            "is_settled_playable_state",
            wraps=settle_oracle.is_settled_playable_state,
        ) as spy:
            self.assertTrue(is_playable_settled(_s(0x07, 0, 0x0F)))
            spy.assert_called_once_with(0x07, 0, 0x0F)
        with mock.patch.object(settle_oracle, "PLAYABLE_MODULES", frozenset({0x09})):
            self.assertFalse(is_playable_settled(_s(0x07, 0, 0x0F)))
            self.assertTrue(is_playable_settled(_s(0x09, 0, 0x0F)))


def _imported_modules(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                names.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module.split(".")[0])
    return names


class RuntimeSettleDelegationTests(unittest.TestCase):
    def test_lakesnes_runtime_delegates_to_settle_oracle(self) -> None:
        import lakesnes_gauntlet as lg

        mem = {
            lg.WRAM_MODULE: 0x07,
            lg.WRAM_SUB: 0x00,
            lg.WRAM_BRIGHT: 0x0F,
            lg.WRAM_MSG_SUB: 0x01,
        }
        reads: list[int] = []
        rt = object.__new__(lg.LakeSnesRuntime)

        def _u8(addr: int) -> int:
            reads.append(addr)
            return mem.get(addr, 0) & 0xFF

        rt.u8 = _u8  # type: ignore[assignment]

        self.assertIsInstance(lg.PLAYABLE_MODULES, tuple)
        self.assertEqual(lg.PLAYABLE_MODULES, (0x07, 0x09, 0x0B))
        self.assertIs(lg._settle_oracle, settle_oracle)

        # Default quiet_message=False ignores and does not read WRAM_MSG_SUB.
        self.assertTrue(rt.is_settled_playable())
        self.assertTrue(rt._is_settled_playable())
        self.assertNotIn(lg.WRAM_MSG_SUB, reads)

        # quiet_message=True reads WRAM_MSG_SUB and requires it to be 0.
        self.assertFalse(rt.is_settled_playable(quiet_message=True))
        self.assertIn(lg.WRAM_MSG_SUB, reads)
        mem[lg.WRAM_MSG_SUB] = 0x00
        self.assertTrue(rt.is_settled_playable(quiet_message=True))

        # Unbound duck-typed call (used by sprite_contact_sheet._is_settled_playable_rt).
        class _Duck:
            def u8(self, addr: int) -> int:
                return mem.get(addr, 0) & 0xFF

        self.assertTrue(lg.LakeSnesRuntime.is_settled_playable(_Duck()))

        # Prove delegation through settle_oracle.is_settled_playable_state.
        with mock.patch.object(
            settle_oracle,
            "is_settled_playable_state",
            wraps=settle_oracle.is_settled_playable_state,
        ) as spy:
            self.assertTrue(rt._is_settled_playable())
            spy.assert_called_once_with(
                0x07,
                0x00,
                0x0F,
                msg_sub=None,
                quiet_message=False,
                playable_modules=None,
            )

        with mock.patch.object(settle_oracle, "PLAYABLE_MODULES", frozenset({0x09})):
            self.assertFalse(rt.is_settled_playable())
            mem[lg.WRAM_MODULE] = 0x09
            self.assertTrue(rt.is_settled_playable())

        # Backwards compatibility for callers/tests patching lg.PLAYABLE_MODULES.
        mem[lg.WRAM_MODULE] = 0x07
        with mock.patch.object(lg, "PLAYABLE_MODULES", (0x09,)):
            self.assertFalse(rt.is_settled_playable())
            self.assertFalse(lg.LakeSnesRuntime.is_settled_playable_state(0x07, 0, 0x0F))
            self.assertTrue(lg.LakeSnesRuntime.is_settled_playable_state(0x09, 0, 0x0F))

    def test_mesen_runtime_delegates_to_settle_oracle(self) -> None:
        native_dir = str(REPO / "Tests" / "native")
        if native_dir not in sys.path:
            sys.path.insert(0, native_dir)
        import suite_runner as sr

        mem = {
            sr.MODULE: 0x07,
            sr.SUB: 0x00,
            sr.BRIGHT: 0x0F,
            sr.MSG_SUB: 0x01,
        }
        reads: list[int] = []
        rt = object.__new__(sr.MesenRuntime)

        def _u8(addr: int) -> int:
            reads.append(addr)
            return mem.get(addr, 0) & 0xFF

        rt.u8 = _u8  # type: ignore[assignment]

        self.assertIsInstance(sr.PLAYABLE, tuple)
        self.assertEqual(sr.PLAYABLE + (0x0E,), (0x07, 0x09, 0x0B, 0x0E))
        self.assertIs(sr._settle_oracle, settle_oracle)

        # Default quiet_message=False ignores and does not read MSG_SUB.
        self.assertTrue(rt.is_settled_playable())
        self.assertTrue(rt._is_settled_playable(quiet_message=False))
        self.assertNotIn(sr.MSG_SUB, reads)

        # quiet_message=True reads MSG_SUB and requires it to be 0.
        self.assertFalse(rt._is_settled_playable(quiet_message=True))
        self.assertIn(sr.MSG_SUB, reads)
        mem[sr.MSG_SUB] = 0x00
        self.assertTrue(rt._is_settled_playable(quiet_message=True))

        # Prove delegation through settle_oracle.is_settled_playable_state.
        mem[sr.MSG_SUB] = 0x02
        with mock.patch.object(
            settle_oracle,
            "is_settled_playable_state",
            wraps=settle_oracle.is_settled_playable_state,
        ) as spy:
            self.assertFalse(rt._is_settled_playable(quiet_message=True))
            spy.assert_called_once_with(
                0x07,
                0x00,
                0x0F,
                msg_sub=0x02,
                quiet_message=True,
                playable_modules=None,
            )

        with mock.patch.object(settle_oracle, "PLAYABLE_MODULES", frozenset({0x09})):
            self.assertFalse(rt._is_settled_playable())
            mem[sr.MODULE] = 0x09
            self.assertTrue(rt._is_settled_playable())

        mem[sr.MODULE] = 0x07
        with mock.patch.object(sr, "PLAYABLE", (0x09,)):
            self.assertFalse(rt._is_settled_playable())
            self.assertTrue(sr.MesenRuntime.is_settled_playable_state(0x09, 0, 0x0F))

    def test_no_import_cycle_between_oracle_and_runtimes(self) -> None:
        oracle_imports = _imported_modules(REPO / "Scripts" / "QA" / "settle_oracle.py")
        lakesnes_imports = _imported_modules(REPO / "Scripts" / "QA" / "lakesnes_gauntlet.py")
        suite_imports = _imported_modules(REPO / "Tests" / "native" / "suite_runner.py")
        self.assertNotIn("lakesnes_gauntlet", oracle_imports)
        self.assertNotIn("suite_runner", oracle_imports)
        self.assertIn("settle_oracle", lakesnes_imports)
        self.assertNotIn("suite_runner", lakesnes_imports)
        self.assertIn("settle_oracle", suite_imports)
        self.assertNotIn("lakesnes_gauntlet", suite_imports)


if __name__ == "__main__":
    unittest.main()

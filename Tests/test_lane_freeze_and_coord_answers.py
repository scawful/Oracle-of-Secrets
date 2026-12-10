"""Tests for record_lane / FREEZE sync and COORD_ANSWERS fold guards."""
from __future__ import annotations

import hashlib
import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "Scripts" / "Agents"))

import coord_answers  # noqa: E402
import gameplay_cartridge  # noqa: E402
import lane_freeze  # noqa: E402
import oos_coord  # noqa: E402


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class LaneFreezeTests(unittest.TestCase):
    def _bundle(self, root: Path):
        proj = root / "T.yazeproj"
        (proj / "source-native" / "Roms").mkdir(parents=True)
        (proj / "compiler-source").mkdir(parents=True)
        editable = proj / "rom"
        playable = proj / "source-native" / "Roms" / "oos168x.sfc"
        editable.write_bytes(b"EDIT" * 32)
        playable.write_bytes(b"PLAY" * 32)
        project = proj / "project.yaze"
        project.write_text(
            "[files]\nrom_filename = rom\n"
            "[build]\nbuild_target = source-native/Roms/oos168x.sfc\n",
            encoding="utf-8",
        )
        selection = root / "gameplay_cartridge.json"
        selection.write_text(
            json.dumps(
                {
                    "version": 1,
                    "current": {
                        "project": str(project),
                        "editable": str(editable),
                        "editable_sha256": _sha(editable.read_bytes()),
                        "playable": str(playable),
                        "playable_sha256": _sha(playable.read_bytes()),
                        "source": "t",
                    },
                    "lanes": {},
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        return project, editable, playable, selection

    def test_lane_status_rejects_other_rom_and_lane_proofs(self) -> None:
        from Tests.test_dungeon_proof import _png_rgb, _settled_timeline, dp
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            project, editable, playable, selection = self._bundle(root)
            handoff = root / "handoff"
            handoff.mkdir()
            (handoff / "FREEZE.md").write_text("test freeze")
            png = handoff / "ok.png"
            png.write_bytes(_png_rgb(8, 8, (40, 80, 120)))
            gameplay_cartridge.record_lane(name="demo-lane", project=project,
                                          editable=editable, playable=playable, path=selection)
            for sha, lane, expected in (("a" * 64, "demo-lane", False),
                                        (_sha(playable.read_bytes()), "old-lane", False),
                                        (_sha(playable.read_bytes()), "demo-lane", True)):
                proof = dp.build_receipt(lane=lane, rom_sha=sha, srm_sha="b" * 64,
                                        steps=["door"], timeline=_settled_timeline(),
                                        room_before=0, room_after=0x56, bright=15,
                                        png_paths=[str(png)], door_crossed=True)
                (handoff / "dungeon_proof.json").write_text(json.dumps(proof))
                output = io.StringIO()
                with contextlib.redirect_stdout(output):
                    rc = oos_coord.main(["lane-status", "--name", "demo-lane", "--selection",
                                         str(selection), "--handoff-dir", str(handoff), "--json"])
                self.assertEqual(rc, 0)  # Lane validity and proof status remain separate.
                self.assertEqual(json.loads(output.getvalue())["dungeon_proof"]["ok"], expected)

    def test_record_lane_and_invalidate(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            project, editable, playable, selection = self._bundle(root)
            lane_play = root / "lane.sfc"
            lane_edit = root / "work.sfc"
            lane_play.write_bytes(b"LANEPLAY" * 16)
            lane_edit.write_bytes(b"LANEEDIT" * 16)
            gameplay_cartridge.record_lane(
                name="demo-lane",
                project=project,
                editable=lane_edit,
                playable=lane_play,
                path=selection,
                registered_by="coord",
                registered_at="2026-12-09T00:00:00Z",
            )
            status = gameplay_cartridge.lane_status("demo-lane", path=selection)
            self.assertEqual(status["status"], "VALID")
            lane_play.write_bytes(b"CHANGED!" * 16)
            status2 = gameplay_cartridge.lane_status("demo-lane", path=selection)
            self.assertEqual(status2["status"], "INVALIDATED")

    def test_freeze_md_and_controller_patch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            handoff = Path(tmp) / "handoff"
            handoff.mkdir()
            (handoff / "CONTROLLER_WEST.md").write_text(
                "# walk\n**Freeze SHA-256:** `aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa`\n",
                encoding="utf-8",
            )
            (handoff / "PRIVATE_LANE.md").write_text(
                "`export OOS_GAMEPLAY_LANE=old-lane`\n",
                encoding="utf-8",
            )
            entry = {
                "playable_sha256": "b" * 64,
                "editable_sha256": "c" * 64,
                "based_on": "d" * 64,
                "playable": "/tmp/play.sfc",
                "editable": "/tmp/work.sfc",
                "proof_sha": "b" * 64,
                "merged_sha": "c" * 64,
                "live_baseline_sha": "d" * 64,
                "registered_at": "2026-12-09T00:00:00Z",
            }
            docs = lane_freeze.sync_lane_docs(handoff, entry, lane="new-lane")
            self.assertTrue(Path(docs["freeze_md"]).is_file())
            ctrl = (handoff / "CONTROLLER_WEST.md").read_text(encoding="utf-8")
            self.assertIn("b" * 64, ctrl)
            priv = (handoff / "PRIVATE_LANE.md").read_text(encoding="utf-8")
            self.assertIn("OOS_GAMEPLAY_LANE=new-lane", priv)


class CoordAnswersTests(unittest.TestCase):
    def test_fold_guard(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "COORD_ANSWERS.json"
            coord_answers.set_ask(
                "d4-soft",
                decision="Defer W4",
                fold_allowed=False,
                sha_holdouts=["abcdef0123456789abcdef0123456789abcdef0123456789abcdef0123456789"],
                note="combat soft",
                path=path,
            )
            blocked = coord_answers.check_fold_sha(
                "abcdef0123456789abcdef0123456789abcdef0123456789abcdef0123456789",
                path,
            )
            self.assertFalse(blocked["ok"])
            ok = coord_answers.check_fold_sha("1" * 64, path)
            self.assertTrue(ok["ok"])
            viol = coord_answers.lint_text_for_held_out_folds(
                "fold soft abcdef012345 into review_all",
                path,
            )
            self.assertTrue(viol)


class CloseDungeonProofGateTests(unittest.TestCase):
    def test_close_binds_proof_to_handoff_rom(self) -> None:
        from Tests.test_dungeon_proof import _png_rgb, _settled_timeline, dp
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            handoff = root / "handoff"
            handoff.mkdir()
            png = handoff / "ok.png"
            png.write_bytes(_png_rgb(8, 8, (40, 80, 120)))
            proof = dp.build_receipt(lane="test-lane", rom_sha="a" * 64, srm_sha="b" * 64,
                                    steps=["door"], timeline=_settled_timeline(),
                                    room_before=0, room_after=0x56, bright=15,
                                    png_paths=[str(png)], door_crossed=True)
            for sha, topic, proof_step, expected in (("c" * 64, "door_crossed", "door", 1),
                                                     ("a" * 64, "climb_proven", "door", 1),
                                                     ("a" * 64, "door_crossed", "climb", 1),
                                                     ("a" * 64, "door_crossed", "door", 0)):
                proof.update(steps=[proof_step], door_crossed=proof_step == "door",
                             climb_proven=proof_step == "climb")
                (handoff / "dungeon_proof.json").write_text(json.dumps(proof))
                with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                    common = ["--dir", str(root / "coord")]
                    rc = oos_coord.main(common + ["handoff", "--id", "test", "--from", "test",
                                                  "--next", "review", "--topic", topic,
                                                  "--summary", "test proof", "--rom-sha256", sha,
                                                  "--handoff-path", str(handoff)])
                    self.assertEqual(rc, 0)
                    rc = oos_coord.main(common + ["close", "--id", "test", "--owner", "test"])
                self.assertEqual(rc, expected)

    def test_close_refuses_climb_claim_without_proof(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            coord = root / "coord"
            handoff = root / "handoff"
            handoff.mkdir()
            # Seed a climb_proven handoff ticket via handoff create + pickup path
            # is heavy; call _find_passing_dungeon_proof + cmd_close helpers directly.
            path, reasons = oos_coord._find_passing_dungeon_proof(handoff)
            self.assertIsNone(path)
            self.assertTrue(reasons)
            self.assertTrue(
                oos_coord._handoff_text_claims_climb_door("door_crossed private OK")
            )


class BreakpointTests(unittest.TestCase):
    def test_coord_ack_sticky(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            lane_dir = Path(tmp)
            rc = oos_coord.main(
                [
                    "breakpoint",
                    "set",
                    "--lane-dir",
                    str(lane_dir),
                    "--state",
                    "FROZEN_SCOUT",
                    "--sealed-sha",
                    "41586562" + "0" * 56,
                    "--awaiting-ack",
                    "false",
                    "--owner",
                    "coord",
                ]
            )
            self.assertEqual(rc, 0)
            data = json.loads((lane_dir / "BREAKPOINT.json").read_text(encoding="utf-8"))
            self.assertFalse(data["awaiting_ack"])
            rc2 = oos_coord.main(
                [
                    "breakpoint",
                    "set",
                    "--lane-dir",
                    str(lane_dir),
                    "--awaiting-ack",
                    "true",
                    "--owner",
                    "worker-fos",
                ]
            )
            self.assertEqual(rc2, oos_coord.EXIT_CONFLICT)


if __name__ == "__main__":
    unittest.main()

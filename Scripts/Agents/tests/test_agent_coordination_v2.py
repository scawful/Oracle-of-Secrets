"""Unit tests for atomic live-ROM promotion, pinned rom_guard snapshots,
structured oos_coord ledger, and farm-first native_session routing.
"""
from __future__ import annotations

import argparse
from contextlib import redirect_stderr, redirect_stdout
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "Scripts" / "Agents"))

import gameplay_cartridge
import native_session
import oos_coord
import promote_live_rom
import rom_guard


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class _FakeFarm:
    def __init__(self, status_by_host: dict[str, dict | None]):
        self._status = status_by_host

    def hosts(self) -> dict[str, dict]:
        return {name: {"name": name} for name in self._status}

    def host_status(self, host: dict) -> dict | None:
        return self._status.get(host["name"])


class AgentCoordinationV2Tests(unittest.TestCase):
    def _make_bundle(self, root: Path) -> tuple[Path, Path, Path, Path]:
        proj_dir = root / "Test.yazeproj"
        (proj_dir / "source-native" / "Roms").mkdir(parents=True)
        (proj_dir / "compiler-source").mkdir(parents=True)
        editable = proj_dir / "rom"
        playable = proj_dir / "source-native" / "Roms" / "oos168x.sfc"
        editable.write_bytes(b"EDITABLE_V1" * 16)
        playable.write_bytes(b"PLAYABLE_V1" * 16)
        project_file = proj_dir / "project.yaze"
        project_file.write_text(
            "[files]\n"
            "rom_filename = rom\n"
            "code_folder = compiler-source\n"
            "output_folder = source-native/Roms\n"
            "[build]\n"
            "build_target = source-native/Roms/oos168x.sfc\n"
            "output_folder = source-native/Roms\n",
            encoding="utf-8",
        )
        selection = root / "gameplay_cartridge.json"
        selection.write_text(
            json.dumps({
                "version": 1,
                "current": {
                    "project": str(project_file),
                    "editable": str(editable),
                    "editable_sha256": _sha(editable.read_bytes()),
                    "playable": str(playable),
                    "playable_sha256": _sha(playable.read_bytes()),
                    "source": "initial",
                },
                "lanes": {},
            }, indent=2),
            encoding="utf-8",
        )
        return project_file, editable, playable, selection

    def test_pinned_snapshot_survives_midflight_editable_promotion(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            project_file, editable, playable, selection = self._make_bundle(root)
            v1_playable = root / "v1_snapshot.sfc"
            v1_bytes = playable.read_bytes()
            v1_playable.write_bytes(v1_bytes)
            v1_sha = _sha(v1_bytes)

            # Simulate another lane promoting V2 (changing editable + playable & archiving V1 into history)
            v2_ed = b"EDITABLE_V2" * 16
            v2_pl = b"PLAYABLE_V2" * 16
            editable.write_bytes(v2_ed)
            playable.write_bytes(v2_pl)
            gameplay_cartridge.record_promotion(
                project=project_file,
                editable=editable,
                editable_sha256=_sha(v2_ed),
                playable=playable,
                playable_sha256=_sha(v2_pl),
                source="v2 promo",
                promoted_by="other-lane",
                promoted_at="2026-12-07T12:16:00Z",
                path=selection,
            )

            old_env = os.environ.get("OOS_GAMEPLAY_SELECTION")
            os.environ["OOS_GAMEPLAY_SELECTION"] = str(selection)
            try:
                # Unpinned check of V1 snapshot still refuses (strict default preserved)
                code_unpinned, entry_unpinned = rom_guard.evaluate(
                    v1_playable, owner="reviewer", floor={}, session_records=[], env={}, log=lambda _: None
                )
                self.assertEqual(code_unpinned, rom_guard.REFUSED)
                self.assertTrue(entry_unpinned["refused"])

                # Pinned read-only check of V1 snapshot passes via recorded history!
                code_pinned, entry_pinned = rom_guard.evaluate(
                    v1_playable, owner="reviewer", floor={}, session_records=[], env={},
                    log=lambda _: None, pinned_sha=v1_sha,
                )
                self.assertEqual(code_pinned, 0)
                self.assertEqual(entry_pinned["overrides"].get("pinned_snapshot"), v1_sha)

                # Unrecorded arbitrary bytes STILL fail closed even with --pinned-sha!
                bogus = root / "unverified.sfc"
                bogus.write_bytes(b"BOGUS_ROM" * 16)
                code_bogus, _ = rom_guard.evaluate(
                    bogus, owner="reviewer", floor={}, session_records=[], env={},
                    log=lambda _: None, pinned_sha=_sha(bogus.read_bytes()),
                )
                self.assertEqual(code_bogus, rom_guard.REFUSED)
            finally:
                if old_env is None:
                    os.environ.pop("OOS_GAMEPLAY_SELECTION", None)
                else:
                    os.environ["OOS_GAMEPLAY_SELECTION"] = old_env

    def test_promote_live_rom_preflight_cas_build_failure_and_atomic_reconcile(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            project_file, editable, playable, selection = self._make_bundle(root)
            coord_dir = root / "coord"
            leases_file = root / "leases.json"
            v1_ed_sha = _sha(editable.read_bytes())
            v1_pl_sha = _sha(playable.read_bytes())

            # 1. CAS mismatch refuses with exit 3
            rc_cas, _ = promote_live_rom.execute_preflight(
                project_file=project_file, owner="promo-bot",
                reason="cas test", expected_editable_sha256="deadbeef" * 8,
                leases_file=leases_file, skip_lock_check=True,
            )
            self.assertEqual(rc_cas, promote_live_rom.EXIT_CAS_MISMATCH)

            # 2. Simulate Yaze/z3ed saving V2 editable ROM, then build failure leaves selection untouched
            editable.write_bytes(b"CANDIDATE_V2" * 16)
            v2_ed_sha = _sha(editable.read_bytes())
            fail_cmd = [sys.executable, "-c", "import sys; sys.exit(7)"]
            rc_fail, _ = promote_live_rom.execute_reconcile(
                project_file=project_file, owner="promo-bot",
                reason="broken build", expected_editable_sha256=v2_ed_sha,
                rebuild=True, apply=True, selection_path=selection,
                coord_dir=coord_dir, leases_file=leases_file,
                build_cmd=fail_cmd, skip_lock_check=True,
            )
            self.assertEqual(rc_fail, 1)
            sel_after_fail = json.loads(selection.read_text())
            self.assertEqual(sel_after_fail["current"]["editable_sha256"], v1_ed_sha)

            # 3. Successful rebuild + reconcile atomically updates selection, archives history, logs coord event
            ok_cmd = [
                sys.executable, "-c",
                f"from pathlib import Path; Path({str(playable)!r}).write_bytes(b'PLAYABLE_V2' * 16)",
            ]
            rc_ok, res_ok = promote_live_rom.execute_reconcile(
                project_file=project_file, owner="promo-bot",
                reason="clean promotion", expected_editable_sha256=v2_ed_sha,
                rollback="/tmp/backup_v1.sfc",
                rebuild=True, apply=True, selection_path=selection,
                coord_dir=coord_dir, leases_file=leases_file,
                build_cmd=ok_cmd, skip_lock_check=True,
            )
            self.assertEqual(rc_ok, 0, res_ok)
            self.assertTrue(Path(res_ok["selection_backup"]).is_file())
            sel_after = json.loads(selection.read_text())
            self.assertEqual(sel_after["current"]["editable_sha256"], v2_ed_sha)
            self.assertEqual(sel_after["current"]["playable_sha256"], _sha(b"PLAYABLE_V2" * 16))
            self.assertEqual(sel_after["history"][-1]["playable_sha256"], v1_pl_sha)
            coord_state = json.loads((coord_dir / "state.json").read_text())
            self.assertEqual(len(coord_state["promotions"]), 1)
            self.assertEqual(coord_state["promotions"][0]["owner"], "promo-bot")

    def test_oos_coord_bank_wram_conflicts_handoff_pickup_and_board(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            coord_dir = root / "coord"
            leases_file = root / "leases.json"
            base = ["--dir", str(coord_dir), "--leases-file", str(leases_file)]

            def run_coord(*argv: str) -> tuple[int, str]:
                buf = io.StringIO()
                with redirect_stdout(buf):
                    rc = oos_coord.main([*base, *argv])
                return rc, buf.getvalue()

            # Lane A claims bank $6A + WRAM $7F80B0..$7F80BF
            rc, _ = run_coord(
                "claim", "--owner", "lane-a", "--scope", "world2",
                "--banks", "$6A", "--wram", "$7F80B0..$7F80BF", "--maps", "0xA4", "--json",
            )
            self.assertEqual(rc, 0)

            # Lane B overlapping WRAM $7F80B4..$7F80B8 is refused with exit 2
            rc_b, _ = run_coord(
                "claim", "--owner", "lane-b", "--scope", "stash",
                "--wram", "$7F80B4..$7F80B8", "--json",
            )
            self.assertEqual(rc_b, oos_coord.EXIT_CONFLICT)

            # Lane A posts structured handoff ticket
            rc_h, out_h = run_coord(
                "handoff", "--id", "rev-w2", "--from", "lane-a", "--to", "any",
                "--next", "review", "--topic", "oost-w2", "--summary", "Review W2 split-16K",
                "--commit", "oracle-of-secrets=a8f4de14a", "--commit", "yaze=9c4b13f2c",
                "--rom-sha256", "71f45665" * 8, "--json",
            )
            self.assertEqual(rc_h, 0)
            self.assertEqual(json.loads(out_h)["handoff"]["commits"]["yaze"], "9c4b13f2c")

            # Reviewer 1 discovers via `next` and atomically picks up
            rc_n, out_n = run_coord("next", "--action", "review", "--json")
            self.assertEqual(rc_n, 0)
            self.assertEqual(json.loads(out_n)["count"], 1)

            rc_p1, _ = run_coord("pickup", "--id", "rev-w2", "--owner", "reviewer-1", "--json")
            self.assertEqual(rc_p1, 0)

            # Reviewer 2 gets conflict trying to pick up the same ticket
            rc_p2, _ = run_coord("pickup", "--id", "rev-w2", "--owner", "reviewer-2", "--json")
            self.assertEqual(rc_p2, oos_coord.EXIT_CONFLICT)

            # Queue land + render board (verify every line <= 160 chars)
            rc_ql, _ = run_coord("queue-land", "--branch", "agy/w2-fixes", "--owner", "lane-a", "--json")
            self.assertEqual(rc_ql, 0)
            rc_st, out_st = run_coord("render-board")
            self.assertEqual(rc_st, 0)
            self.assertTrue((coord_dir / "board.md").is_file())
            for line in out_st.splitlines():
                self.assertLessEqual(len(line), 160)

            # Close handoff and release lease
            rc_cl, _ = run_coord("close", "--id", "rev-w2", "--owner", "reviewer-1", "--json")
            self.assertEqual(rc_cl, 0)
            rc_rel, _ = run_coord("release", "--owner", "lane-a", "--scope", "world2", "--json")
            self.assertEqual(rc_rel, 0)

    def _run_coord_capture(
        self,
        coord_dir: Path,
        *argv: str,
        now: str = "2026-12-13T19:00:00Z",
    ) -> tuple[int, str, str]:
        out_buf, err_buf = io.StringIO(), io.StringIO()
        with redirect_stdout(out_buf), redirect_stderr(err_buf):
            rc = oos_coord.main(["--dir", str(coord_dir), "--now", now, *argv])
        return rc, out_buf.getvalue(), err_buf.getvalue()

    def _create_handoff(self, coord_dir: Path, ticket_id: str) -> None:
        rc, _, err = self._run_coord_capture(
            coord_dir,
            "handoff",
            "--id",
            ticket_id,
            "--from",
            "lane-a",
            "--to",
            "lane-b",
            "--next",
            "review",
            "--topic",
            "coord-close-guard",
            "--summary",
            "Verify close refuses overwriting closed tickets",
        )
        self.assertEqual(rc, 0, err)

    def test_oos_coord_close_refuses_already_done_ticket(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            coord_dir = Path(td) / "coord"
            self._create_handoff(coord_dir, "t-done")

            rc_first, _, err_first = self._run_coord_capture(
                coord_dir,
                "close",
                "--id",
                "t-done",
                "--owner",
                "alice",
                "--status",
                "done",
                "--note",
                "verified complete",
                "--result-path",
                "scratchpad/done.md",
                now="2026-12-13T19:01:00Z",
            )
            self.assertEqual(rc_first, 0, err_first)

            state_path = coord_dir / "state.json"
            events_path = coord_dir / "events.jsonl"
            state_before = state_path.read_bytes()
            events_before = events_path.read_bytes()

            rc_dup, out_dup, err_dup = self._run_coord_capture(
                coord_dir,
                "close",
                "--id",
                "t-done",
                "--owner",
                "bob",
                "--status",
                "superseded",
                "--note",
                "stale sweep",
                now="2026-12-13T19:05:00Z",
            )
            self.assertEqual(rc_dup, oos_coord.EXIT_CONFLICT)
            self.assertEqual(out_dup, "")
            self.assertIn("done", err_dup)
            self.assertIn("alice", err_dup)
            self.assertIn("--force", err_dup)
            self.assertEqual(state_path.read_bytes(), state_before)
            self.assertEqual(events_path.read_bytes(), events_before)

            rc_json, out_json, err_json = self._run_coord_capture(
                coord_dir,
                "close",
                "--id",
                "t-done",
                "--owner",
                "bob",
                "--status",
                "superseded",
                "--json",
                now="2026-12-13T19:06:00Z",
            )
            self.assertEqual(rc_json, oos_coord.EXIT_CONFLICT)
            self.assertEqual(out_json, "")
            payload = json.loads(err_json)
            self.assertFalse(payload["ok"])
            self.assertEqual(payload["reason"], "already_closed")
            self.assertEqual(payload["status"], "done")
            self.assertEqual(payload["closed_by"], "alice")
            self.assertEqual(state_path.read_bytes(), state_before)
            self.assertEqual(events_path.read_bytes(), events_before)

    def test_oos_coord_close_refuses_already_superseded_ticket(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            coord_dir = Path(td) / "coord"
            self._create_handoff(coord_dir, "t-sup")

            rc_first, _, err_first = self._run_coord_capture(
                coord_dir,
                "close",
                "--id",
                "t-sup",
                "--owner",
                "director",
                "--status",
                "superseded",
                "--note",
                "replaced",
                now="2026-12-13T19:01:00Z",
            )
            self.assertEqual(rc_first, 0, err_first)

            state_path = coord_dir / "state.json"
            state_before = state_path.read_bytes()

            rc_second, _, err_second = self._run_coord_capture(
                coord_dir,
                "close",
                "--id",
                "t-sup",
                "--owner",
                "lane-b",
                "--status",
                "done",
                now="2026-12-13T19:02:00Z",
            )
            self.assertEqual(rc_second, oos_coord.EXIT_CONFLICT)
            self.assertIn("superseded", err_second)
            self.assertIn("director", err_second)
            self.assertEqual(state_path.read_bytes(), state_before)

    def test_oos_coord_close_allows_open_ticket_control(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            coord_dir = Path(td) / "coord"
            self._create_handoff(coord_dir, "t-open")

            rc, out, err = self._run_coord_capture(
                coord_dir,
                "close",
                "--id",
                "t-open",
                "--owner",
                "carol",
                "--status",
                "done",
                "--note",
                "closed from open",
                now="2026-12-13T19:02:00Z",
            )
            self.assertEqual(rc, 0, err)
            self.assertIn("closed t-open status=done", out)
            state = json.loads((coord_dir / "state.json").read_text(encoding="utf-8"))
            ticket = state["handoffs"]["t-open"]
            self.assertEqual(ticket["status"], "done")
            self.assertEqual(ticket["closed_by"], "carol")
            self.assertEqual(ticket["close_note"], "closed from open")

    def test_oos_coord_close_allows_claimed_ticket_control(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            coord_dir = Path(td) / "coord"
            self._create_handoff(coord_dir, "t-claimed")

            rc_pu, _, err_pu = self._run_coord_capture(
                coord_dir,
                "pickup",
                "--id",
                "t-claimed",
                "--owner",
                "dave",
                now="2026-12-13T19:01:00Z",
            )
            self.assertEqual(rc_pu, 0, err_pu)

            rc_cl, out_cl, err_cl = self._run_coord_capture(
                coord_dir,
                "close",
                "--id",
                "t-claimed",
                "--owner",
                "eve",
                "--status",
                "superseded",
                "--note",
                "closed from claimed",
                now="2026-12-13T19:02:00Z",
            )
            self.assertEqual(rc_cl, 0, err_cl)
            self.assertIn("closed t-claimed status=superseded", out_cl)
            state = json.loads((coord_dir / "state.json").read_text(encoding="utf-8"))
            ticket = state["handoffs"]["t-claimed"]
            self.assertEqual(ticket["status"], "superseded")
            self.assertEqual(ticket["closed_by"], "eve")
            self.assertEqual(ticket["close_note"], "closed from claimed")

    def test_oos_coord_close_force_overrides_already_closed_ticket(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            coord_dir = Path(td) / "coord"
            self._create_handoff(coord_dir, "t-force")

            rc_first, _, err_first = self._run_coord_capture(
                coord_dir,
                "close",
                "--id",
                "t-force",
                "--owner",
                "alice",
                "--status",
                "done",
                "--note",
                "initial close",
                now="2026-12-13T19:01:00Z",
            )
            self.assertEqual(rc_first, 0, err_first)

            rc_force, out_force, err_force = self._run_coord_capture(
                coord_dir,
                "close",
                "--id",
                "t-force",
                "--owner",
                "bob",
                "--status",
                "superseded",
                "--note",
                "forced override",
                "--force",
                "--json",
                now="2026-12-13T19:05:00Z",
            )
            self.assertEqual(rc_force, 0, err_force)
            self.assertEqual(err_force, "")
            data = json.loads(out_force)
            self.assertTrue(data["ok"])
            self.assertEqual(data["handoff"]["status"], "superseded")
            self.assertEqual(data["handoff"]["closed_by"], "bob")
            self.assertEqual(data["handoff"]["close_note"], "forced override")

            state = json.loads((coord_dir / "state.json").read_text(encoding="utf-8"))
            ticket = state["handoffs"]["t-force"]
            self.assertEqual(ticket["status"], "superseded")
            self.assertEqual(ticket["closed_by"], "bob")
            self.assertEqual(ticket["closed_at"], "2026-12-13T19:05:00Z")
            self.assertEqual(ticket["close_note"], "forced override")

            events = [
                json.loads(line)
                for line in (coord_dir / "events.jsonl").read_text(encoding="utf-8").splitlines()
                if line.strip()
            ]
            last_ev = events[-1]
            self.assertEqual(last_ev["event"], "close")
            self.assertTrue(last_ev["forced"])
            self.assertEqual(last_ev["previous_status"], "done")
            self.assertEqual(last_ev["previous_closed_by"], "alice")
            self.assertEqual(last_ev["status"], "superseded")
            self.assertEqual(last_ev["owner"], "bob")

    def test_oos_coord_handoff_refuses_existing_done_id(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            coord_dir = Path(td) / "coord"
            self._create_handoff(coord_dir, "t-hdone")

            rc_cl, _, err_cl = self._run_coord_capture(
                coord_dir,
                "close",
                "--id",
                "t-hdone",
                "--owner",
                "alice",
                "--status",
                "done",
                "--note",
                "verified complete",
                "--result-path",
                "scratchpad/done.md",
                now="2026-12-13T19:01:00Z",
            )
            self.assertEqual(rc_cl, 0, err_cl)

            state_path = coord_dir / "state.json"
            events_path = coord_dir / "events.jsonl"
            state_before = state_path.read_bytes()
            events_before = events_path.read_bytes()

            rc_dup, out_dup, err_dup = self._run_coord_capture(
                coord_dir,
                "handoff",
                "--id",
                "t-hdone",
                "--from",
                "bob",
                "--to",
                "any",
                "--next",
                "review",
                "--topic",
                "retry",
                "--summary",
                "accidental id reuse",
                now="2026-12-13T19:05:00Z",
            )
            self.assertEqual(rc_dup, oos_coord.EXIT_CONFLICT)
            self.assertEqual(out_dup, "")
            self.assertIn("done", err_dup)
            self.assertIn("alice", err_dup)
            self.assertIn("--force", err_dup)
            self.assertEqual(state_path.read_bytes(), state_before)
            self.assertEqual(events_path.read_bytes(), events_before)

            rc_json, out_json, err_json = self._run_coord_capture(
                coord_dir,
                "handoff",
                "--id",
                "t-hdone",
                "--from",
                "bob",
                "--to",
                "any",
                "--next",
                "review",
                "--topic",
                "retry",
                "--summary",
                "accidental id reuse",
                "--json",
                now="2026-12-13T19:06:00Z",
            )
            self.assertEqual(rc_json, oos_coord.EXIT_CONFLICT)
            self.assertEqual(out_json, "")
            payload = json.loads(err_json)
            self.assertFalse(payload["ok"])
            self.assertEqual(payload["reason"], "already_exists")
            self.assertEqual(payload["id"], "t-hdone")
            self.assertEqual(payload["status"], "done")
            self.assertEqual(payload["closed_by"], "alice")
            self.assertEqual(state_path.read_bytes(), state_before)
            self.assertEqual(events_path.read_bytes(), events_before)

    def test_oos_coord_handoff_refuses_existing_open_and_claimed_id(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            coord_dir = Path(td) / "coord"
            self._create_handoff(coord_dir, "t-hopen")

            state_path = coord_dir / "state.json"
            events_path = coord_dir / "events.jsonl"
            state_open = state_path.read_bytes()
            events_open = events_path.read_bytes()

            rc_open, out_open, err_open = self._run_coord_capture(
                coord_dir,
                "handoff",
                "--id",
                "t-hopen",
                "--from",
                "bob",
                "--next",
                "fix",
                "--topic",
                "dup-open",
                "--summary",
                "duplicate open id",
                now="2026-12-13T19:01:00Z",
            )
            self.assertEqual(rc_open, oos_coord.EXIT_CONFLICT)
            self.assertEqual(out_open, "")
            self.assertIn("open", err_open)
            self.assertIn("lane-a", err_open)
            self.assertIn("--force", err_open)
            self.assertEqual(state_path.read_bytes(), state_open)
            self.assertEqual(events_path.read_bytes(), events_open)

            rc_pu, _, err_pu = self._run_coord_capture(
                coord_dir,
                "pickup",
                "--id",
                "t-hopen",
                "--owner",
                "dave",
                now="2026-12-13T19:02:00Z",
            )
            self.assertEqual(rc_pu, 0, err_pu)
            state_claimed = state_path.read_bytes()
            events_claimed = events_path.read_bytes()

            rc_clm, out_clm, err_clm = self._run_coord_capture(
                coord_dir,
                "handoff",
                "--id",
                "t-hopen",
                "--from",
                "bob",
                "--next",
                "fix",
                "--topic",
                "dup-claimed",
                "--summary",
                "duplicate claimed id",
                now="2026-12-13T19:03:00Z",
            )
            self.assertEqual(rc_clm, oos_coord.EXIT_CONFLICT)
            self.assertEqual(out_clm, "")
            self.assertIn("claimed", err_clm)
            self.assertIn("dave", err_clm)
            self.assertIn("--force", err_clm)
            self.assertEqual(state_path.read_bytes(), state_claimed)
            self.assertEqual(events_path.read_bytes(), events_claimed)

    def test_oos_coord_handoff_allows_new_id_control(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            coord_dir = Path(td) / "coord"
            self._create_handoff(coord_dir, "t-hnew-1")

            rc, out, err = self._run_coord_capture(
                coord_dir,
                "handoff",
                "--id",
                "t-hnew-2",
                "--from",
                "carol",
                "--to",
                "dave",
                "--next",
                "verify",
                "--topic",
                "fresh-id",
                "--summary",
                "distinct ticket id works",
                "--json",
                now="2026-12-13T19:02:00Z",
            )
            self.assertEqual(rc, 0, err)
            self.assertEqual(err, "")
            data = json.loads(out)
            self.assertTrue(data["ok"])
            self.assertEqual(data["handoff"]["id"], "t-hnew-2")
            self.assertEqual(data["handoff"]["status"], "open")
            self.assertEqual(data["handoff"]["from"], "carol")

            state = json.loads((coord_dir / "state.json").read_text(encoding="utf-8"))
            self.assertIn("t-hnew-1", state["handoffs"])
            self.assertIn("t-hnew-2", state["handoffs"])

    def test_oos_coord_handoff_force_replaces_existing_done_ticket(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            coord_dir = Path(td) / "coord"
            self._create_handoff(coord_dir, "t-hforce")

            rc_cl, _, err_cl = self._run_coord_capture(
                coord_dir,
                "close",
                "--id",
                "t-hforce",
                "--owner",
                "alice",
                "--status",
                "done",
                "--note",
                "first close",
                now="2026-12-13T19:01:00Z",
            )
            self.assertEqual(rc_cl, 0, err_cl)

            rc_force, out_force, err_force = self._run_coord_capture(
                coord_dir,
                "handoff",
                "--id",
                "t-hforce",
                "--from",
                "bob",
                "--to",
                "carol",
                "--next",
                "fix",
                "--topic",
                "reopen",
                "--summary",
                "forced replacement",
                "--force",
                "--json",
                now="2026-12-13T19:05:00Z",
            )
            self.assertEqual(rc_force, 0, err_force)
            self.assertEqual(err_force, "")
            data = json.loads(out_force)
            self.assertTrue(data["ok"])
            self.assertEqual(data["handoff"]["status"], "open")
            self.assertEqual(data["handoff"]["from"], "bob")
            self.assertEqual(data["handoff"]["summary"], "forced replacement")
            self.assertIsNone(data["handoff"]["closed_at"])
            self.assertNotIn("closed_by", data["handoff"])

            state = json.loads((coord_dir / "state.json").read_text(encoding="utf-8"))
            ticket = state["handoffs"]["t-hforce"]
            self.assertEqual(ticket["status"], "open")
            self.assertEqual(ticket["from"], "bob")
            self.assertEqual(ticket["summary"], "forced replacement")
            self.assertIsNone(ticket["closed_at"])

            events = [
                json.loads(line)
                for line in (coord_dir / "events.jsonl").read_text(encoding="utf-8").splitlines()
                if line.strip()
            ]
            last_ev = events[-1]
            self.assertEqual(last_ev["event"], "handoff")
            self.assertTrue(last_ev["forced"])
            self.assertEqual(last_ev["previous_status"], "done")
            self.assertEqual(last_ev["previous_closed_by"], "alice")
            self.assertEqual(last_ev["data"]["id"], "t-hforce")

    def test_promote_live_rom_load_sibling_registers_module_before_exec(self) -> None:
        observed: list[bool] = []
        orig_spec_from_file = promote_live_rom.importlib.util.spec_from_file_location

        class _SpyLoader:
            def __init__(self, inner: object, name: str) -> None:
                self._inner = inner
                self._name = name

            def exec_module(self, module: object) -> None:
                observed.append(sys.modules.get(self._name) is module)
                self._inner.exec_module(module)

            def __getattr__(self, attr: str) -> object:
                return getattr(self._inner, attr)

        def _wrapped_spec(name: str, location: object, *args: object, **kwargs: object):
            spec = orig_spec_from_file(name, location, *args, **kwargs)
            spec.loader = _SpyLoader(spec.loader, name)
            return spec

        saved = sys.modules.pop("editable_leak_guard", None)
        try:
            with mock.patch.object(
                promote_live_rom.importlib.util,
                "spec_from_file_location",
                side_effect=_wrapped_spec,
            ):
                loaded = promote_live_rom._load_sibling("editable_leak_guard")
            self.assertEqual(observed, [True])
            self.assertIs(sys.modules.get("editable_leak_guard"), loaded)
            hook = loaded.DataHook(
                name="Demo",
                file="demo.asm",
                line=1,
                snes=0x008010,
                pc=0x10,
                size=4,
                size_known=True,
            )
            self.assertEqual(hook.end, 0x14)
        finally:
            if saved is None:
                sys.modules.pop("editable_leak_guard", None)
            else:
                sys.modules["editable_leak_guard"] = saved

    def test_native_session_farm_first_routing(self) -> None:
        fake_free = _FakeFarm({"mm": {"slots": [{"busy": False}, {"busy": True}]}})
        fake_full = _FakeFarm({"mm": {"slots": [{"busy": True}, {"busy": True}]}})

        picked = native_session.pick_farm_host("mm", farm=fake_free)
        self.assertEqual(picked, ("mm", 1, 2))
        self.assertIsNone(native_session.pick_farm_host("mm", farm=fake_full))

        captured: list[list[str]] = []
        args = argparse.Namespace(
            owner="oost-review",
            purpose="w2 proof",
            run_dir="/tmp/run-test",
            deadline=300.0,
            wait=60.0,
            poll=5.0,
            lane="mesen",
            max_run=None,
            farm_rom="/tmp/oos168x.sfc",
            farm_host="mm",
            farm_file=["/tmp/driver.py"],
            farm_battery="/tmp/save.srm",
            farm_bookmark=None,
            local=False,
            farm_only=False,
            command=["--", "python3", "{inputs}/driver.py", "{socket}", "{out}"],
        )
        rc = native_session.cmd_run(args, farm=fake_free, runner=lambda cmd: (captured.append(cmd) or 0))
        self.assertEqual(rc, 0)
        self.assertEqual(len(captured), 1)
        self.assertIn("farm.py", captured[0][1])
        self.assertIn("--host", captured[0])
        self.assertIn("mm", captured[0])
        self.assertIn("/tmp/driver.py", captured[0])
        self.assertIn("/tmp/save.srm", captured[0])

        # --farm-only returns exit 3 when farm host is full
        args.farm_only = True
        rc_full = native_session.cmd_run(args, farm=fake_full, runner=lambda _cmd: 0)
        self.assertEqual(rc_full, 3)

        # farm-route reports structured JSON
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc_fr = native_session.cmd_farm_route(
                argparse.Namespace(host="mm", json=True), farm=fake_free
            )
        self.assertEqual(rc_fr, 0)
        route_data = json.loads(buf.getvalue())
        self.assertEqual(route_data["route"], "farm")
        self.assertEqual(route_data["selected_host"], "mm")
        self.assertEqual(route_data["free_slots"], 1)


if __name__ == "__main__":
    unittest.main()

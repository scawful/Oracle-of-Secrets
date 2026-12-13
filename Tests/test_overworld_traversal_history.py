import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Scripts/QA"))
from overworld_edges import parse_buttons_mask, summarize
from overworld_traversal_history import direction, ingest, open_history, records, sha


def save(path, value):
    path.write_text(json.dumps(value))
    return path


def pose(area, module=9, indoors=0, room=0, sub=0, hp=12):
    return dict(area=area, module=module, indoors=indoors, room=room, sub=sub, hp=hp, x=24, y=48)


class TraversalHistoryTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.db = open_history(self.root / "history.sqlite")
        self.addCleanup(self.db.close)

    def fixture(
        self,
        name="first",
        frames=3,
        areas=(0x33, 0x23),
        button="UP",
        rom="a" * 64,
        interrupted=False,
        second=False,
    ):
        directory = self.root / name
        directory.mkdir()
        a, b = areas
        origin, destination = pose(a), pose(b)
        steps = []
        state = pose(0, module=0)

        def step(length, after, buttons=""):
            nonlocal state
            steps.append(dict(frames=length, buttons=buttons, before=state, after=after))
            state = after

        step(1, pose(0, module=4))
        step(1, pose(0, module=7, indoors=1, room=0x104))
        step(1, origin)
        step(5, origin, button)
        step(frames, destination, button)
        blank = directory / "blank.srm"
        blank.write_bytes(bytes(8192))
        audit = directory / "input.jsonl"
        save(audit, dict(event="rom", frame=0, sha256=rom, runtime=name))

        def crossing(fr, to, start, n, i):
            rows = [
                dict(
                    pose(fr if tick == 0 else to, sub=int(0 < tick < n)),
                    frame=start + tick,
                    buttons=button,
                    lag=tick == 1,
                    mosaic=tick == 2,
                )
                for tick in range(n + 1)
            ]
            trace = save(directory / f"{i}.trace.json", rows)
            edge = summarize(rows, to)
            edge.update(trace=str(trace), source_sha256=sha(trace))
            return edge

        edges = [crossing(a, b, 8, frames, 0)]
        if second:
            step(2, pose(0, module=7, indoors=1) if interrupted else destination, button)
            step(2, destination, button)
            step(2, pose(0x13), button)
            edges.append(crossing(b, 0x13, 8 + frames + 4, 2, 1))
        journal = save(
            directory / "run.json",
            dict(
                rom_sha256=rom,
                blank_sha256=sha(blank),
                blank_byte=0,
                origin="cold_boot_blank_sram",
                steps=steps,
            ),
        )
        report = save(
            directory / "edges.json",
            dict(
                schema="oracle.overworld-edges.v1",
                coverage="hardware frame observer",
                rom_sha256=rom,
                run_path=str(journal),
                run_sha256=sha(journal),
                frame_clock="runtime.frames_run",
                edges=edges,
            ),
        )
        return report, dict(audit=audit, blank=blank)

    def test_cross_run_records_separate_route_rom_and_reverse(self):
        report, origin = self.fixture()
        for _ in range(2):
            self.assertEqual(1, ingest(self.db, report, "house", **origin))
        fast, source = self.fixture("fast", 2)
        ingest(self.db, fast, "house", **source)
        reverse, source = self.fixture("reverse", 2, (0x23, 0x33), "DOWN")
        ingest(self.db, reverse, "house", **source)
        alternate, source = self.fixture("different-cart", 2, rom="b" * 64)
        ingest(self.db, alternate, "house", **source)
        ingest(self.db, report, "other-itinerary", **origin)
        result = records(self.db)
        self.assertEqual(4, len(result))
        forward = next(
            r
            for r in result
            if r["rom_sha256"] == "a" * 64 and r["input_direction"] == "up" and r["route"] == "house"
        )
        self.assertEqual(
            (2, 2, 2, 2.5),
            tuple(
                forward[k]
                for k in (
                    "recordings",
                    "ranked_crossings",
                    "best_crossing_frames",
                    "median_crossing_frames",
                )
            ),
        )
        attempt = forward["attempts"][0]
        self.assertEqual(
            (1, 1, 1, 0, None),
            tuple(
                attempt[k]
                for k in (
                    "lag_frames",
                    "mosaic_episodes",
                    "stationary_directional_intervals",
                    "hp_loss_observed",
                    "target_hp_drop_observed",
                )
            ),
        )

    def test_unsupported_origin_and_incomplete_samples_are_observations(self):
        report, origin = self.fixture()
        ingest(self.db, report, "route")
        self.assertIsNone(records(self.db)[0]["best_crossing_frames"])
        ingest(self.db, report, "route", **origin)
        self.assertEqual(1, records(self.db)[0]["ranked_crossings"])
        data = json.loads(report.read_text())
        edge = data["edges"][0]
        data["coverage"] = "saved scene samples"
        edge.pop("trace")
        edge.update(
            samples=2,
            consecutive_frames=False,
            settled=False,
            lag_frames=None,
            mosaic_frames=None,
            mosaic_episodes=None,
        )
        ingest(self.db, save(report, data), "sampled", **origin)
        view = records(self.db, "sampled")[0]
        self.assertEqual(0, view["ranked_crossings"])
        self.assertIsNone(view["attempts"][0]["lag_frames"])
        self.assertIsNone(view["best_crossing_frames"])

    def test_no_through_screen_credit_after_indoor_detour(self):
        for interrupted in (True, False):
            report, source = self.fixture(str(interrupted), second=True, interrupted=interrupted)
            ingest(self.db, report, str(interrupted), **source)
            crossed = next(v for v in records(self.db, str(interrupted)) if v["from_area"] == 0x23)
            expected = [] if interrupted else [dict(inbound_area=0x33, samples=1, best_frames=6)]
            self.assertEqual(expected, crossed["through_screen_records"])

    def test_reject_tampered_journal_boot_trace_and_claim(self):
        report, source = self.fixture()
        data = json.loads(report.read_text())
        edge = data["edges"][0]
        journal = Path(data["run_path"])
        original = journal.read_bytes()
        journal.write_bytes(original + b" ")
        with self.assertRaisesRegex(ValueError, "journal changed"):
            ingest(self.db, report, "route", **source)
        journal.write_bytes(original)
        source["blank"].write_bytes(bytes([1]) * 8192)
        with self.assertRaisesRegex(ValueError, "Blank SRAM"):
            ingest(self.db, report, "route", **source)
        source["blank"].write_bytes(bytes(8192))
        with source["audit"].open("a") as f:
            f.write('\n{"event":"seed"}')
        with self.assertRaisesRegex(ValueError, "runtime injections"):
            ingest(self.db, report, "route", **source)
        save(source["audit"], dict(event="rom", frame=0, sha256="a" * 64, runtime="fixture"))
        edge["settled"] = False
        with self.assertRaisesRegex(ValueError, "settled differs"):
            ingest(self.db, save(report, data), "route", **source)
        edge["settled"] = True
        edge["source_sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "trace changed"):
            ingest(self.db, save(report, data), "route", **source)
        self.assertEqual([], records(self.db))

    def test_append_only_journal_does_not_create_a_second_run(self):
        report, origin = self.fixture()
        ingest(self.db, report, "route", **origin)
        edge_file = json.loads(report.read_bytes())
        journal = Path(edge_file["run_path"])
        data = json.loads(journal.read_bytes())
        end = data["steps"][-1]["after"]
        data["steps"].append(dict(frames=1, buttons="", before=end, after=end))
        save(journal, data)
        edge_file["run_sha256"] = sha(journal)
        ingest(self.db, save(report, edge_file), "route", **origin)
        row = records(self.db)[0]
        self.assertEqual((1, 1, 1), (row["recordings"], row["observations"], row["ranked_crossings"]))

    def test_hardware_and_journal_controller_disagreement(self):
        report, origin = self.fixture()
        data = json.loads(report.read_bytes())
        journal = Path(data["run_path"])
        raw = json.loads(journal.read_bytes())
        raw["steps"][-1]["buttons"] = "DOWN"
        save(journal, raw)
        data["run_sha256"] = sha(journal)
        with self.assertRaisesRegex(ValueError, "does not match frame"):
            ingest(self.db, save(report, data), "route", **origin)
        self.assertEqual([], records(self.db))

    def test_ambiguous_direction_never_ranks(self):
        report, origin = self.fixture(button="LEFT+UP")
        ingest(self.db, report, "route", **origin)
        row = records(self.db)[0]
        self.assertEqual(("unknown", 0), (row["input_direction"], row["ranked_crossings"]))
        self.assertEqual("right", direction(["B+RIGHT", "RIGHT"]))

    def test_verified_bare_tape_contributes_only_observed_crossings(self):
        report, origin = self.fixture()
        raw = json.loads(report.read_bytes())
        tape = dict(schema="oos.controller-tape.v1", entries=[["", 3], ["UP", 8]], total_frames=11)
        path = save(report.parent / "stop.tape.json", tape)
        pads = bytes(6) + parse_buttons_mask("UP").to_bytes(2, "little") * 8
        raw.update(
            run_path=str(path), run_sha256=sha(path),
            runtime_inputs={"rom": {"sha256": raw["rom_sha256"]}},
            controller_stream=dict(from_frame_one=True, frames=11,
                                   pad16le_sha256=hashlib.sha256(pads).hexdigest()),
        )
        ingest(self.db, save(report, raw), "bare")
        row, = records(self.db, "bare")
        attempt, = row["attempts"]
        self.assertEqual((1, 0, "up"), (row["observations"], row["ranked_crossings"], row["input_direction"]))
        self.assertEqual(3, attempt["elapsed_observed_frames"])
        self.assertFalse(attempt["evidence"]["fresh_house_exit_observed"])
        self.assertEqual(sha(path), attempt["evidence"]["journal_sha256"])
        self.assertNotIn("stationary_directional_intervals", attempt)
        with self.assertRaisesRegex(ValueError, "no registration"):
            ingest(self.db, report, "invalid", **origin)
        raw["coverage"] = "saved scene samples"
        with self.assertRaisesRegex(ValueError, "hardware frame observer"):
            ingest(self.db, save(report, raw), "invalid")
        raw["coverage"] = "hardware frame observer"
        raw["runtime_inputs"]["rom"]["sha256"] = "b" * 64
        with self.assertRaisesRegex(ValueError, "cartridge mismatch"):
            ingest(self.db, save(report, raw), "invalid")
        raw["runtime_inputs"]["rom"]["sha256"] = raw["rom_sha256"]
        tape["entries"][0][0] = "A"
        save(path, tape)
        raw["run_sha256"] = sha(path)
        with self.assertRaisesRegex(ValueError, "full observed controller"):
            ingest(self.db, save(report, raw), "invalid")
        self.assertEqual([], records(self.db, "invalid"))

    def test_sha_handles_empty_small_and_multichunk_files(self):
        payloads = (
            ("empty.bin", b""),
            ("small.bin", b"oracle-of-secrets\n"),
            ("multichunk.bin", bytes(range(256)) * 600),
        )
        for name, data in payloads:
            target = self.root / name
            target.write_bytes(data)
            expected = hashlib.sha256(data).hexdigest()
            self.assertEqual(expected, sha(target))
            self.assertEqual(expected, sha(str(target)))


if __name__ == "__main__":
    unittest.main()

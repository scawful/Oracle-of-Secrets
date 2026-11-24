"""Tests for Scripts/Review/{publish_board,collect_feedback}.py (QUEUE238).

Compatible with both `pytest Scripts/Review/tests` and
`python3 -m unittest discover -s Scripts/Review/tests`.
"""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest
import zlib

REVIEW_DIR = Path(__file__).resolve().parents[1]
if str(REVIEW_DIR) not in sys.path:
    sys.path.insert(0, str(REVIEW_DIR))

import collect_feedback  # noqa: E402
import factory_gate  # noqa: E402
import publish_board  # noqa: E402


def make_png_bytes(
    width: int = 4, height: int = 3, rgb: tuple[int, int, int] = (20, 80, 160)
) -> bytes:
    """Create a minimal valid RGB PNG in memory."""

    def chunk(tag: bytes, payload: bytes) -> bytes:
        crc = zlib.crc32(tag + payload) & 0xFFFFFFFF
        return (
            struct.pack(">I", len(payload))
            + tag
            + payload
            + struct.pack(">I", crc)
        )

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    row = b"\x00" + bytes(rgb) * width
    idat = zlib.compress(row * height)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", idat)
        + chunk(b"IEND", b"")
    )


def write_png(
    path: Path,
    width: int = 4,
    height: int = 3,
    rgb: tuple[int, int, int] = (20, 80, 160),
) -> tuple[Path, str]:
    data = make_png_bytes(width=width, height=height, rgb=rgb)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path, hashlib.sha256(data).hexdigest()


def sample_v2_board(board_id: str = "sky-8c-style-01", *, all_kinds: bool = False) -> dict:
    questions = [
        {
            "id": "cliff_style",
            "prompt": "Pick cliff style?",
            "kind": "single",
            "required": True,
            "default": "a",
            "options": [
                {
                    "id": "a",
                    "label": "Brown b58 rock",
                    "detail": "Matches Sky sheets",
                    "media": 0,
                    "recommended": True,
                },
                {
                    "id": "b",
                    "label": "Vanilla trim",
                    "detail": "Zero extra tile8",
                    "media": 1,
                    "recommended": False,
                },
            ],
            "allow_other": True,
        },
        {
            "id": "keep_layers",
            "prompt": "Keep optional trim?",
            "kind": "multi",
            "required": False,
            "options": [
                {"id": "a", "label": "Cloud fringe"},
                {"id": "c", "label": "Rope posts"},
            ],
            "allow_other": True,
            "default": ["a"],
        },
    ]
    if all_kinds:
        questions.extend(
            [
                {
                    "id": "notes",
                    "prompt": "Bridge placement notes",
                    "kind": "text",
                    "required": False,
                    "placeholder": "Optional tile offset note",
                },
                {
                    "id": "bridge_shift",
                    "prompt": "East bridge shift (tiles)",
                    "kind": "number",
                    "required": True,
                    "min": -4,
                    "max": 4,
                    "default": 0,
                },
            ]
        )
    questions.append(
        {
            "id": "ship_now",
            "prompt": "Apply now?",
            "kind": "yes_no",
            "required": True,
            "default": True,
        }
    )
    return {
        "schema": "yaze.review_board.v2",
        "id": board_id,
        "title": "Sky Island SW cliff style",
        "tldr": "Brown cliff rock blends cleanly with Sky Island south dock tiles.",
        "changes": [
            "Match cliff corner rock palette to Sky Island ground tiles.",
            "Keep rope posts around south landing approach.",
        ],
        "ask": "Pick the Sky Island cliff style.",
        "priority": "high",
        "why": "Compare brown rock vs vanilla trim.",
        "author": "Gemini-4-Carbon",
        "group": "sky-islands",
        "subject": {"kind": "map", "id": "$8C", "label": "Sky Island SW"},
        "factory_gate": {"visual_critic": {"passed": True, "reviewer": "unit-test"}},
        "questions": questions,
    }


class ReviewBoardScriptsTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_resolve_default_dest_reads_app_data_folder(self) -> None:
        bundle = self.tmp_path / "Sample.yazeproj"
        bundle.mkdir(parents=True)
        (bundle / "project.yaze").write_text(
            "# sample project\napp_data_folder=.workspace/yaze\n",
            encoding="utf-8",
        )
        resolved = publish_board.resolve_default_dest(bundle)
        self.assertEqual(resolved, bundle / ".workspace/yaze/review_boards")

    def test_publish_v2_board_copies_media_fills_order_and_created_at(self) -> None:
        dest = self.tmp_path / "review_boards"
        scratch = self.tmp_path / "scratch"
        src_dir = self.tmp_path / "src"
        img_a, sha_a = write_png(src_dir / "opt_a.png", 16, 12)
        img_b, sha_b = write_png(src_dir / "opt_b.png", 32, 24)

        existing_dir = dest / "existing-01"
        existing_dir.mkdir(parents=True)
        (existing_dir / "board.json").write_text(
            json.dumps(
                {
                    "schema": "yaze.review_board.v1",
                    "id": "existing-01",
                    "title": "Old",
                    "order": 7,
                }
            ),
            encoding="utf-8",
        )

        draft_path = src_dir / "draft.json"
        draft_path.write_text(json.dumps(sample_v2_board(all_kinds=True)), encoding="utf-8")

        with contextlib.redirect_stderr(io.StringIO()):
            rc = publish_board.main(
                [
                    "--board",
                    str(draft_path),
                    "--media",
                    str(img_a),
                    "--media",
                    str(img_b),
                    "--dest",
                    str(dest),
                    "--scratch-root",
                    str(scratch),
                    "--skip-factory-gate",
                ]
            )
        self.assertEqual(rc, 0)

        published_file = dest / "sky-8c-style-01" / "board.json"
        self.assertTrue(published_file.is_file())
        published = json.loads(published_file.read_text(encoding="utf-8"))
        self.assertEqual(published["schema"], "yaze.review_board.v2")
        self.assertEqual(published["order"], 8)
        self.assertTrue(published["created_at"].endswith("Z"))
        self.assertEqual(published["priority"], "high")
        self.assertEqual(len(published["questions"]), 5)
        self.assertEqual(published["media"][0]["sha256"], sha_a)
        self.assertEqual(published["media"][0]["width"], 16)
        self.assertEqual(published["media"][0]["height"], 12)
        self.assertEqual(published["media"][1]["sha256"], sha_b)
        self.assertTrue(
            (dest / "sky-8c-style-01" / published["media"][0]["path"]).is_file()
        )
        self.assertTrue(
            (dest / "sky-8c-style-01" / published["media"][1]["path"]).is_file()
        )

    def test_supersedes_replace_rollback_and_feedback_preservation(self) -> None:
        dest = self.tmp_path / "review_boards"
        scratch = self.tmp_path / "scratch"
        src_dir = self.tmp_path / "src"
        img_a, _ = write_png(src_dir / "a.png")
        img_b, _ = write_png(src_dir / "b.png", rgb=(40, 140, 80))

        first = sample_v2_board("sky-8c-v1")
        first_draft = src_dir / "first.json"
        first_draft.write_text(json.dumps(first), encoding="utf-8")
        self.assertEqual(
            publish_board.main(
                [
                    "--board",
                    str(first_draft),
                    "--media",
                    str(img_a),
                    str(img_b),
                    "--dest",
                    str(dest),
                    "--scratch-root",
                    str(scratch),
                ]
            ),
            0,
        )

        fb_v1 = dest / "sky-8c-v1" / "feedback-sky-8c-v1.json"
        fb_sentinel = '{"sentinel": "untouched"}\n'
        fb_v1.write_text(fb_sentinel, encoding="utf-8")

        # Refuses overwrite without --replace.
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(
                publish_board.main(
                    [
                        "--board",
                        str(first_draft),
                        "--media",
                        str(img_a),
                        str(img_b),
                        "--dest",
                        str(dest),
                        "--scratch-root",
                        str(scratch),
                    ]
                ),
                1,
            )
        self.assertEqual(fb_v1.read_text(encoding="utf-8"), fb_sentinel)

        # --replace updates board.json and media, saves rollback copies for both,
        # and keeps feedback untouched.
        img_a_v1_bytes = (dest / "sky-8c-v1" / "media" / "a.png").read_bytes()
        img_a_v2, sha_a_v2 = write_png(src_dir / "a.png", width=8, height=6)
        first_replaced = sample_v2_board("sky-8c-v1")
        first_replaced["title"] = "Updated v1 title"
        first_draft.write_text(json.dumps(first_replaced), encoding="utf-8")
        self.assertEqual(
            publish_board.main(
                [
                    "--board",
                    str(first_draft),
                    "--media",
                    str(img_a_v2),
                    str(img_b),
                    "--dest",
                    str(dest),
                    "--scratch-root",
                    str(scratch),
                    "--replace",
                ]
            ),
            0,
        )
        self.assertEqual(fb_v1.read_text(encoding="utf-8"), fb_sentinel)
        self.assertEqual(
            hashlib.sha256(
                (dest / "sky-8c-v1" / "media" / "a.png").read_bytes()
            ).hexdigest(),
            sha_a_v2,
        )
        media_backups = list(scratch.glob("*/sky-8c-v1/media/a.png"))
        self.assertEqual(len(media_backups), 1)
        self.assertEqual(media_backups[0].read_bytes(), img_a_v1_bytes)
        manifests = [
            json.loads(p.read_text(encoding="utf-8"))
            for p in scratch.glob("*/manifest.json")
        ]
        self.assertTrue(
            any("media/a.png" in m.get("media_backed_up", []) for m in manifests)
        )

        # Superseding board updates sky-8c-v1 status + superseded_by.
        second = sample_v2_board("sky-8c-v2")
        second["supersedes"] = ["sky-8c-v1"]
        second_draft = src_dir / "second.json"
        second_draft.write_text(json.dumps(second), encoding="utf-8")
        self.assertEqual(
            publish_board.main(
                [
                    "--board",
                    str(second_draft),
                    "--media",
                    str(img_a),
                    str(img_b),
                    "--dest",
                    str(dest),
                    "--scratch-root",
                    str(scratch),
                ]
            ),
            0,
        )

        old_after = json.loads(
            (dest / "sky-8c-v1" / "board.json").read_text(encoding="utf-8")
        )
        self.assertEqual(old_after["status"], "superseded")
        self.assertIn("sky-8c-v2", old_after["superseded_by"])
        self.assertEqual(fb_v1.read_text(encoding="utf-8"), fb_sentinel)

        backups = list(scratch.glob("*/sky-8c-v1/board.json"))
        self.assertGreaterEqual(len(backups), 2)

    def test_set_status_and_dry_run(self) -> None:
        dest = self.tmp_path / "review_boards"
        scratch = self.tmp_path / "scratch"
        src_dir = self.tmp_path / "src"
        img_a, _ = write_png(src_dir / "a.png")
        img_b, _ = write_png(src_dir / "b.png", rgb=(40, 140, 80))
        draft = src_dir / "board.json"
        draft.write_text(
            json.dumps(sample_v2_board("triage-01")), encoding="utf-8"
        )

        self.assertEqual(
            publish_board.main(
                [
                    "--board",
                    str(draft),
                    "--media",
                    str(img_a),
                    str(img_b),
                    "--dest",
                    str(dest),
                    "--scratch-root",
                    str(scratch),
                    "--dry-run",
                ]
            ),
            0,
        )
        self.assertFalse(dest.exists())
        self.assertFalse(scratch.exists())

        self.assertEqual(
            publish_board.main(
                [
                    "--board",
                    str(draft),
                    "--media",
                    str(img_a),
                    str(img_b),
                    "--dest",
                    str(dest),
                    "--scratch-root",
                    str(scratch),
                ]
            ),
            0,
        )
        self.assertEqual(
            publish_board.main(
                [
                    "--set-status",
                    "triage-01",
                    "stale_decided",
                    "--reason",
                    "Settled in decisions.org",
                    "--dest",
                    str(dest),
                    "--scratch-root",
                    str(scratch),
                ]
            ),
            0,
        )
        updated = json.loads(
            (dest / "triage-01" / "board.json").read_text(encoding="utf-8")
        )
        self.assertEqual(updated["status"], "stale_decided")
        self.assertEqual(updated["status_reason"], "Settled in decisions.org")

    def test_publish_rejects_schema_violations(self) -> None:
        dest = self.tmp_path / "review_boards"
        scratch = self.tmp_path / "scratch"
        src_dir = self.tmp_path / "src"
        img_a, _ = write_png(src_dir / "a.png")
        img_b, _ = write_png(src_dir / "b.png", rgb=(40, 140, 80))

        mutators = [
            lambda b: b.update({"priority": "urgent"}),
            lambda b: b["questions"][0].update({"id": "BadUpper"}),
            lambda b: b["questions"].append(dict(b["questions"][0])),
            lambda b: b.update(
                {
                    "questions": [
                        {"id": f"q_{i}", "prompt": f"Q{i}", "kind": "yes_no"}
                        for i in range(13)
                    ]
                }
            ),
            lambda b: b["questions"][0].update(
                {
                    "options": [
                        {"id": f"o_{i}", "label": f"O{i}"} for i in range(13)
                    ]
                }
            ),
            lambda b: b["questions"][0]["options"][0].update({"media": 9}),
            lambda b: b["questions"][3].update({"min": 5, "max": 2}),
            lambda b: b["questions"][4].update({"default": "not-bool"}),
        ]

        for idx, mutate in enumerate(mutators):
            with self.subTest(case=idx):
                bad = sample_v2_board(f"bad-{idx:02d}", all_kinds=True)
                mutate(bad)
                draft = src_dir / f"bad_{idx}.json"
                draft.write_text(json.dumps(bad), encoding="utf-8")
                with contextlib.redirect_stderr(io.StringIO()):
                    rc = publish_board.main(
                        [
                            "--board",
                            str(draft),
                            "--media",
                            str(img_a),
                            str(img_b),
                            "--dest",
                            str(dest),
                            "--scratch-root",
                            str(scratch),
                        ]
                    )
                self.assertEqual(rc, 1)
                self.assertFalse((dest / f"bad-{idx:02d}").exists())

    def test_collect_feedback_reads_v1_and_v2_and_advances_state(self) -> None:
        dest = self.tmp_path / "review_boards"
        state_file = self.tmp_path / "seen.json"

        b1 = dest / "board-v1"
        b1.mkdir(parents=True)
        (b1 / "feedback-board-v1.json").write_text(
            json.dumps(
                {
                    "schema": "yaze.review_board_feedback.v1",
                    "id": "board-v1",
                    "status": "looks_good",
                    "history": [
                        {
                            "at": "2026-11-17T10:00:00.250000+00:00",
                            "board_sha256": "a" * 64,
                            "decision": "looks_good",
                            "category": "general",
                            "comment": "Ship it",
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )

        b2 = dest / "board-v2"
        b2.mkdir(parents=True)
        (b2 / "feedback-board-v2.json").write_text(
            json.dumps(
                {
                    "schema": "yaze.review_board_feedback.v2",
                    "id": "board-v2",
                    "status": "looks_good",
                    "answers": {
                        "cliff_style": {"value": "a"},
                        "pick": {"value": ["a", "c"], "other": "mix"},
                    },
                    "history": [
                        {
                            "at": "2026-11-17T11:30:00Z",
                            "board_sha256": "b" * 64,
                            "decision": "looks_good",
                            "category": "layout",
                            "comment": "Move bridge 2 tiles",
                            "answers": {
                                "cliff_style": {"value": "a"},
                                "pick": {"value": ["a", "c"], "other": "mix"},
                            },
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )

        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = collect_feedback.main(
                [
                    "--dest",
                    str(dest),
                    "--state-file",
                    str(state_file),
                    "--json",
                    "--mark-seen",
                ]
            )
        self.assertEqual(rc, 0)
        out = json.loads(buf.getvalue())
        self.assertEqual([r["id"] for r in out], ["board-v1", "board-v2"])
        self.assertEqual(out[1]["answers"]["cliff_style"], {"value": "a"})
        self.assertEqual(
            out[1]["answers"]["pick"], {"value": ["a", "c"], "other": "mix"}
        )
        self.assertTrue(state_file.is_file())

        buf2 = io.StringIO()
        with contextlib.redirect_stdout(buf2):
            rc2 = collect_feedback.main(
                ["--dest", str(dest), "--state-file", str(state_file), "--json"]
            )
        self.assertEqual(rc2, 0)
        self.assertEqual(json.loads(buf2.getvalue()), [])

        buf3 = io.StringIO()
        with contextlib.redirect_stdout(buf3):
            rc3 = collect_feedback.main(
                ["--dest", str(dest), "--since", "2026-11-17T10:30:00Z"]
            )
        self.assertEqual(rc3, 0)
        lines = buf3.getvalue().strip().splitlines()
        self.assertEqual(len(lines), 1)
        self.assertTrue(lines[0].startswith("board-v2\tdecision=looks_good\tanswers="))

    def test_factory_gate_rejects_black_and_stale_and_increments_revision(self) -> None:
        dest = self.tmp_path / "review_boards"
        scratch = self.tmp_path / "scratch"
        src_dir = self.tmp_path / "src"
        src_dir.mkdir(parents=True)

        bundle = self.tmp_path / "Sample.yazeproj"
        bundle.mkdir(parents=True)
        live_rom = bundle / "rom"
        live_rom.write_bytes(b"LIVE-ROM-V2")
        live_sha = hashlib.sha256(b"LIVE-ROM-V2").hexdigest()

        # 1. All-black PNG must fail factory_gate during publish
        black_png = src_dir / "black.png"
        black_png.write_bytes(make_png_bytes(width=16, height=16, rgb=(0, 0, 0)))
        bad_board = sample_v2_board("fg-black")
        bad_draft = src_dir / "fg_black.json"
        bad_draft.write_text(json.dumps(bad_board), encoding="utf-8")
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(
                publish_board.main([
                    "--board", str(bad_draft),
                    "--media", str(black_png),
                    "--dest", str(dest),
                    "--scratch-root", str(scratch),
                    "--bundle", str(bundle),
                ]),
                1,
            )

        # 2. Stale baseline_sha256 on playable_rom fails, whereas design_pick passes
        good_png, _ = write_png(src_dir / "good.png", width=64, height=64)
        good_png_b, _ = write_png(src_dir / "good_b.png", width=64, height=64, rgb=(40, 140, 80))
        stale_play = sample_v2_board("fg-stale")
        stale_play["readiness_tier"] = "playable_rom"
        stale_play["baseline_sha256"] = "0" * 64
        stale_draft = src_dir / "fg_stale.json"
        stale_draft.write_text(json.dumps(stale_play), encoding="utf-8")
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(
                publish_board.main([
                    "--board", str(stale_draft),
                    "--media", str(good_png), str(good_png_b),
                    "--dest", str(dest),
                    "--scratch-root", str(scratch),
                    "--bundle", str(bundle),
                ]),
                1,
            )

        design_board = sample_v2_board("fg-design")
        design_board["readiness_tier"] = "design_pick"
        design_board["baseline_sha256"] = "0" * 64
        design_draft = src_dir / "fg_design.json"
        design_draft.write_text(json.dumps(design_board), encoding="utf-8")
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(
                publish_board.main([
                    "--board", str(design_draft),
                    "--media", str(good_png), str(good_png_b),
                    "--dest", str(dest),
                    "--scratch-root", str(scratch),
                    "--bundle", str(bundle),
                ]),
                0,
            )

        # 3. Live matching playable_rom + >2048px megaboard emits warning; --replace bumps revision
        mega_png, _ = write_png(src_dir / "mega.png", width=2560, height=64)
        mega_png_b, _ = write_png(src_dir / "mega_b.png", width=2560, height=64, rgb=(40, 140, 80))
        ok_board = sample_v2_board("fg-live")
        ok_board["readiness_tier"] = "playable_rom"
        ok_board["baseline_sha256"] = live_sha
        ok_draft = src_dir / "fg_live.json"
        ok_draft.write_text(json.dumps(ok_board), encoding="utf-8")
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(
                publish_board.main([
                    "--board", str(ok_draft),
                    "--media", str(mega_png), str(mega_png_b),
                    "--dest", str(dest),
                    "--scratch-root", str(scratch),
                    "--bundle", str(bundle),
                ]),
                0,
            )
        b1 = json.loads((dest / "fg-live" / "board.json").read_text(encoding="utf-8"))
        self.assertEqual(b1["revision"], 1)
        self.assertTrue(b1["updated_at"].endswith("Z"))
        self.assertTrue(b1["factory_gate"]["passed"])
        self.assertTrue(any("megaboard" in w for w in b1["factory_gate"]["warnings"]))

        ok_board["title"] = "Updated Rev 2"
        ok_draft.write_text(json.dumps(ok_board), encoding="utf-8")
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(
                publish_board.main([
                    "--board", str(ok_draft),
                    "--media", str(good_png), str(good_png_b),
                    "--dest", str(dest),
                    "--scratch-root", str(scratch),
                    "--bundle", str(bundle),
                    "--replace",
                ]),
                0,
            )
        b2 = json.loads((dest / "fg-live" / "board.json").read_text(encoding="utf-8"))
        self.assertEqual(b2["revision"], 2)

    def test_prose_gate_auto_defaults_and_unified_fields(self) -> None:
        dest = self.tmp_path / "review_boards"
        scratch = self.tmp_path / "scratch"
        src_dir = self.tmp_path / "src"
        bundle = self.tmp_path / "Sample.yazeproj"
        qdir = bundle / ".workspace" / "proposals"
        qdir.mkdir(parents=True)
        (qdir / "proposal-queue.json").write_text(
            json.dumps({
                "schema": "yaze.proposal_queue.v1",
                "entries": [{
                    "id": "prop-unified-1",
                    "kind": "private_rom",
                    "state": "queued",
                    "baseline_sha256": "a" * 64,
                    "candidate_sha256": "b" * 64,
                }],
            }),
            encoding="utf-8",
        )
        img_a, _ = write_png(src_dir / "a.png", width=64, height=64)
        img_b, _ = write_png(src_dir / "b.png", width=64, height=64, rgb=(40, 140, 80))

        # 1. Shell-mangled //// summary is always rejected by factory_gate
        mangled = sample_v2_board("prose-mangled")
        mangled_res = factory_gate.evaluate_board(
            mangled,
            [img_a, img_b],
            bundle_dir=bundle,
            proposal_entry={"summary": "Broken rooms across //// wing"},
        )
        self.assertFalse(mangled_res["ok"])
        self.assertTrue(any("shell-mangled" in e for e in mangled_res["errors"]))

        # 2. Recommended single-choice defaults auto-populate + tldr/changes/proposal_ids persist
        board = sample_v2_board("prose-clean")
        board["questions"] = board["questions"][:2]
        board["questions"][0].pop("default", None)
        board["tldr"] = "Clean cliff edge blends and optional cloud trim on Sky Island."
        board["changes"] = [
            "Match cliff corner rock palette to Sky Island ground tiles.",
            "Keep rope posts visible around the south landing dock.",
        ]
        board["ask"] = "Pick which cliff trim reads clearest in-game."
        board["proposal_ids"] = ["prop-unified-1"]
        board["baseline_sha256"] = "a" * 64
        board["playtest"] = {"rom": "/tmp/fake.sfc"}
        board["story_beats"] = [{"id": "beat-1", "speaker": "Elder", "lines": ["Hi.", "Go east.", ""]}]

        draft = src_dir / "clean.json"
        draft.write_text(json.dumps(board), encoding="utf-8")
        with contextlib.redirect_stderr(io.StringIO()):
            rc = publish_board.main([
                "--board", str(draft),
                "--media", str(img_a), str(img_b),
                "--dest", str(dest),
                "--scratch-root", str(scratch),
                "--bundle", str(bundle),
            ])
        self.assertEqual(rc, 0)
        pub = json.loads((dest / "prose-clean" / "board.json").read_text(encoding="utf-8"))
        self.assertEqual(pub["questions"][0]["default"], "a")
        self.assertEqual(pub["tldr"], board["tldr"])
        self.assertEqual(pub["changes"], board["changes"])
        self.assertEqual(pub["proposal_ids"], ["prop-unified-1"])
        self.assertEqual(pub["story_beats"][0]["id"], "beat-1")

        q_after = json.loads((qdir / "proposal-queue.json").read_text(encoding="utf-8"))
        self.assertEqual(q_after["entries"][0]["review_board_id"], "prose-clean")

        # 3. Direct strict lint check passes when visual_critic is also stamped
        pub["factory_gate"] = {"visual_critic": {"passed": True}}
        strict_res = factory_gate.evaluate_board(pub, [img_a, img_b], bundle_dir=bundle, strict=True)
        self.assertTrue(strict_res["ok"], strict_res["errors"])

    def test_publish_strict_default_draft_baseline_and_semantic_staleness(self) -> None:
        dest = self.tmp_path / "review_boards"
        scratch = self.tmp_path / "scratch"
        src_dir = self.tmp_path / "src"
        bundle = self.tmp_path / "Sample.yazeproj"
        bundle.mkdir(parents=True)
        live_rom = bundle / "rom"
        live_rom.write_bytes(b"LIVE-ROM-HASH")
        live_sha = hashlib.sha256(b"LIVE-ROM-HASH").hexdigest()
        img_a, _ = write_png(src_dir / "a.png", width=64, height=64)
        img_b, _ = write_png(src_dir / "b.png", width=64, height=64, rgb=(40, 140, 80))

        # 1. Incomplete current board fails publish by default (no --strict-gate needed)
        incomplete = sample_v2_board("strict-default-fail")
        incomplete.pop("tldr", None)
        incomplete.pop("changes", None)
        incomplete.pop("factory_gate", None)
        inc_path = src_dir / "incomplete.json"
        inc_path.write_text(json.dumps(incomplete), encoding="utf-8")
        with contextlib.redirect_stderr(io.StringIO()):
            rc_fail = publish_board.main([
                "--board", str(inc_path),
                "--media", str(img_a), str(img_b),
                "--dest", str(dest),
                "--scratch-root", str(scratch),
                "--bundle", str(bundle),
            ])
        self.assertEqual(rc_fail, 1)
        self.assertFalse((dest / "strict-default-fail").exists())

        # 2. Same incomplete board succeeds with --draft, records status='draft' & advisory errors
        rc_draft = publish_board.main([
            "--board", str(inc_path),
            "--media", str(img_a), str(img_b),
            "--dest", str(dest),
            "--scratch-root", str(scratch),
            "--bundle", str(bundle),
            "--draft",
        ])
        self.assertEqual(rc_draft, 0)
        draft_pub = json.loads((dest / "strict-default-fail" / "board.json").read_text(encoding="utf-8"))
        self.assertEqual(draft_pub["status"], "draft")
        self.assertTrue(draft_pub["factory_gate"]["draft"])
        self.assertFalse(draft_pub["factory_gate"]["passed"])
        self.assertTrue(draft_pub["factory_gate"]["pending_errors"])

        # Promoting incomplete draft -> current via --set-status also fails strict gate
        with contextlib.redirect_stderr(io.StringIO()):
            rc_promote = publish_board.main([
                "--set-status", "strict-default-fail", "current",
                "--dest", str(dest),
                "--scratch-root", str(scratch),
                "--bundle", str(bundle),
            ])
        self.assertEqual(rc_promote, 1)

        # 3. playable_rom without baseline_sha256 fails strict publish by default
        no_base = sample_v2_board("playable-no-base")
        no_base["readiness_tier"] = "playable_rom"
        no_base_path = src_dir / "no_base.json"
        no_base_path.write_text(json.dumps(no_base), encoding="utf-8")
        with contextlib.redirect_stderr(io.StringIO()):
            rc_nobase = publish_board.main([
                "--board", str(no_base_path),
                "--media", str(img_a), str(img_b),
                "--dest", str(dest),
                "--scratch-root", str(scratch),
                "--bundle", str(bundle),
            ])
        self.assertEqual(rc_nobase, 1)

        # 4. Semantic staleness: disjoint scope + verified receipt => minor_baseline_drift warning (ok=True)
        stale_disjoint = sample_v2_board("stale-disjoint")
        stale_disjoint["readiness_tier"] = "playable_rom"
        stale_disjoint["baseline_sha256"] = "0" * 64
        stale_disjoint["scope_maps"] = ["$8C", "$8D"]
        stale_disjoint["baseline_drift_receipt"] = {
            "disjoint_verified": True,
            "live_changed_maps": ["$99"],
            "live_changed_rooms": ["$0B5"],
        }
        res_disjoint = factory_gate.evaluate_board(stale_disjoint, [img_a, img_b], bundle_dir=bundle, strict=True)
        self.assertTrue(res_disjoint["ok"], res_disjoint["errors"])
        self.assertEqual(res_disjoint["checks"]["baseline_drift_kind"], "minor_baseline_drift")
        self.assertTrue(any("Minor baseline drift" in w for w in res_disjoint["warnings"]))

        # Overlapping scope => scope_conflict hard failure
        stale_conflict = dict(stale_disjoint)
        stale_conflict["scope_maps"] = ["0x99"]
        res_conflict = factory_gate.evaluate_board(stale_conflict, [img_a, img_b], bundle_dir=bundle, strict=True)
        self.assertFalse(res_conflict["ok"])
        self.assertEqual(res_conflict["checks"]["baseline_drift_kind"], "scope_conflict")
        self.assertTrue(any("scope conflict" in e for e in res_conflict["errors"]))
        # Sanity: matching baseline clears alignment check
        stale_conflict["baseline_sha256"] = live_sha
        res_aligned = factory_gate.evaluate_board(stale_conflict, [img_a, img_b], bundle_dir=bundle, strict=True)
        self.assertTrue(res_aligned["ok"], res_aligned["errors"])
        self.assertEqual(res_aligned["checks"]["baseline_drift_kind"], "aligned")

    def test_source_kind_preserved_validated_and_enforced_in_strict_gate(self) -> None:
        dest = self.tmp_path / "review_boards"
        scratch = self.tmp_path / "scratch"
        src_dir = self.tmp_path / "src"
        bundle = self.tmp_path / "Sample.yazeproj"
        bundle.mkdir(parents=True)
        live_rom = bundle / "rom"
        live_rom.write_bytes(b"LIVE-ROM-SOURCE-KIND")
        live_sha = hashlib.sha256(b"LIVE-ROM-SOURCE-KIND").hexdigest()
        img_a, sha_a = write_png(src_dir / "a.png", width=64, height=64)
        img_b, sha_b = write_png(src_dir / "b.png", width=64, height=64, rgb=(40, 140, 80))

        # 1. Valid source_kind tags preserve across CLI --media and inline media[]
        board = sample_v2_board("sk-preserve")
        board["readiness_tier"] = "playable_rom"
        board["baseline_sha256"] = live_sha
        board["media"] = [
            {"caption": "Landed vs candidate render", "source_kind": "rom_render"},
            {
                "path": "media/b.png",
                "source_path": str(img_b),
                "caption": "Concept sketch for future trim",
                "source_kind": "concept",
            },
        ]
        draft = src_dir / "sk_preserve.json"
        draft.write_text(json.dumps(board), encoding="utf-8")
        with contextlib.redirect_stderr(io.StringIO()):
            rc = publish_board.main([
                "--board", str(draft),
                "--media", str(img_a),
                "--dest", str(dest),
                "--scratch-root", str(scratch),
                "--bundle", str(bundle),
            ])
        self.assertEqual(rc, 0)
        pub = json.loads((dest / "sk-preserve" / "board.json").read_text(encoding="utf-8"))
        self.assertEqual(pub["media"][0]["source_kind"], "rom_render")
        self.assertEqual(pub["media"][0]["sha256"], sha_a)
        self.assertEqual(pub["media"][1]["source_kind"], "concept")
        self.assertEqual(pub["media"][1]["sha256"], sha_b)

        # 2. Unknown source_kind is rejected by publish_board
        bad_sk = sample_v2_board("sk-invalid")
        bad_sk["media"] = [{"caption": "A", "source_kind": "ai_mockup"}]
        bad_draft = src_dir / "sk_invalid.json"
        bad_draft.write_text(json.dumps(bad_sk), encoding="utf-8")
        with contextlib.redirect_stderr(io.StringIO()):
            rc_bad = publish_board.main([
                "--board", str(bad_draft),
                "--media", str(img_a),
                "--dest", str(dest),
                "--scratch-root", str(scratch),
                "--bundle", str(bundle),
            ])
        self.assertEqual(rc_bad, 1)

        # 3. playable_rom with concept-only media fails strict factory_gate
        concept_only = sample_v2_board("sk-concept-only")
        concept_only["readiness_tier"] = "playable_rom"
        concept_only["baseline_sha256"] = live_sha
        concept_only["media"] = [
            {"path": "media/a.png", "caption": "Direction A", "source_kind": "concept"},
            {"path": "media/b.png", "caption": "Direction B", "source_kind": "concept"},
        ]
        res_co = factory_gate.evaluate_board(
            concept_only, [img_a, img_b], bundle_dir=bundle, strict=True
        )
        self.assertFalse(res_co["ok"])
        self.assertTrue(any("concept-only" in e for e in res_co["errors"]))
        self.assertTrue(res_co["checks"]["source_kinds"]["playable_rom_concept_only"])

        # Same concept-only media on art_audition is allowed (when captions don't claim CURRENT/LIVE/PACKED)
        art_concepts = dict(concept_only)
        art_concepts["readiness_tier"] = "art_audition"
        res_art = factory_gate.evaluate_board(
            art_concepts, [img_a, img_b], bundle_dir=bundle, strict=True
        )
        self.assertTrue(res_art["ok"], res_art["errors"])

        # 4. Concept media whose caption claims CURRENT / LIVE / PACKED fails strict gate
        for bad_label in ("CURRENT facade", "LIVE shrine preview", "PACKED 3bpp sheet"):
            with self.subTest(bad_label=bad_label):
                mis = sample_v2_board("sk-mislabel")
                mis["readiness_tier"] = "art_audition"
                mis["baseline_sha256"] = live_sha
                mis["media"] = [
                    {"path": "media/a.png", "caption": bad_label, "source_kind": "concept"},
                    {"path": "media/b.png", "caption": "Donor sheet", "source_kind": "donor_sheet"},
                ]
                res_mis = factory_gate.evaluate_board(
                    mis, [img_a, img_b], bundle_dir=bundle, strict=True
                )
                self.assertFalse(res_mis["ok"])
                self.assertTrue(any("source_kind='concept'" in e for e in res_mis["errors"]))

    def test_factory_gate_playtest_sha256_and_build_receipt_lineage(self) -> None:
        src_dir = self.tmp_path / "src"
        bundle = self.tmp_path / "Sample.yazeproj"
        bundle.mkdir(parents=True)
        live_rom = bundle / "rom"
        live_rom.write_bytes(b"LIVE-BASE-ROM")
        live_sha = hashlib.sha256(b"LIVE-BASE-ROM").hexdigest()

        cand_bytes = b"CANDIDATE-AUTHORING-ROM"
        cand_sha = hashlib.sha256(cand_bytes).hexdigest()

        playtest_rom = src_dir / "candidate_playtest.sfc"
        playtest_rom.parent.mkdir(parents=True, exist_ok=True)
        playtest_rom.write_bytes(b"ASSEMBLED-PLAYTEST-ROM")
        playtest_sha = hashlib.sha256(b"ASSEMBLED-PLAYTEST-ROM").hexdigest()

        img_a, _ = write_png(src_dir / "a.png", width=64, height=64)
        img_b, _ = write_png(src_dir / "b.png", width=64, height=64, rgb=(40, 140, 80))

        def make_board() -> dict:
            b = sample_v2_board("pt-lineage")
            b["readiness_tier"] = "playable_rom"
            b["baseline_sha256"] = live_sha
            b["subject"] = {
                "kind": "region",
                "id": "$A6",
                "label": "Courage Island",
                "candidate_sha256": cand_sha,
            }
            b["media"] = [
                {"path": "media/a.png", "caption": "Live render", "source_kind": "rom_render"},
                {"path": "media/b.png", "caption": "Mesen replay", "source_kind": "mesen_capture"},
            ]
            return b

        # 1. Existing playtest.rom without playtest.rom_sha256 fails strict gate
        b_missing = make_board()
        b_missing["playtest"] = {"rom": str(playtest_rom)}
        res_missing = factory_gate.evaluate_board(
            b_missing, [img_a, img_b], bundle_dir=bundle, strict=True
        )
        self.assertFalse(res_missing["ok"])
        self.assertTrue(any("rom_sha256 is missing" in e for e in res_missing["errors"]))

        # 2. Mismatched playtest.rom_sha256 fails strict gate
        b_bad_sha = make_board()
        b_bad_sha["playtest"] = {"rom": str(playtest_rom), "rom_sha256": "f" * 64}
        res_bad_sha = factory_gate.evaluate_board(
            b_bad_sha, [img_a, img_b], bundle_dir=bundle, strict=True
        )
        self.assertFalse(res_bad_sha["ok"])
        self.assertTrue(any("rom_sha256 mismatch" in e for e in res_bad_sha["errors"]))

        # 3. Sibling .build.json with stale base_rom.sha256 fails strict gate
        receipt_path = Path(f"{playtest_rom}.build.json")
        receipt_path.write_text(
            json.dumps({
                "base_rom": {"sha256": live_sha},
                "artifacts": {"output_rom": {"sha256": playtest_sha}},
            }),
            encoding="utf-8",
        )
        b_stale_lineage = make_board()
        b_stale_lineage["playtest"] = {"rom": str(playtest_rom), "rom_sha256": playtest_sha}
        res_stale = factory_gate.evaluate_board(
            b_stale_lineage, [img_a, img_b], bundle_dir=bundle, strict=True
        )
        self.assertFalse(res_stale["ok"])
        self.assertTrue(any("Stale playtest build lineage" in e for e in res_stale["errors"]))

        # 4. Aligned sibling .build.json (base_rom == subject.candidate_sha256) passes strict gate
        receipt_path.write_text(
            json.dumps({
                "base_rom": {"sha256": cand_sha},
                "artifacts": {"output_rom": {"sha256": playtest_sha}},
            }),
            encoding="utf-8",
        )
        res_ok = factory_gate.evaluate_board(
            b_stale_lineage, [img_a, img_b], bundle_dir=bundle, strict=True
        )
        self.assertTrue(res_ok["ok"], res_ok["errors"])
        self.assertTrue(res_ok["checks"]["playtest_lineage"]["rom_sha256_match"])
        self.assertTrue(res_ok["checks"]["playtest_lineage"]["lineage_match"])

        # 5. Also supports <stem>.build.json naming convention and baseline_sha256 fallback
        receipt_path.unlink()
        stem_receipt = playtest_rom.with_suffix(".build.json")
        stem_receipt.write_text(
            json.dumps({
                "base_rom": {"sha256": live_sha},
                "artifacts": {"output_rom": {"sha256": playtest_sha}},
            }),
            encoding="utf-8",
        )
        b_asm_only = make_board()
        b_asm_only["subject"].pop("candidate_sha256", None)
        b_asm_only["playtest"] = {"rom": str(playtest_rom), "rom_sha256": playtest_sha}
        res_stem = factory_gate.evaluate_board(
            b_asm_only, [img_a, img_b], bundle_dir=bundle, strict=True
        )
        self.assertTrue(res_stem["ok"], res_stem["errors"])
        self.assertEqual(
            res_stem["checks"]["playtest_lineage"]["build_receipt_path"],
            str(stem_receipt),
        )

    def test_factory_gate_rejects_duplicate_pngs_and_supports_opt_out(self) -> None:
        src_dir = self.tmp_path / "src"
        bundle = self.tmp_path / "Sample.yazeproj"
        bundle.mkdir(parents=True)
        (bundle / "rom").write_bytes(b"LIVE-DUP-CHECK")

        img_before, _ = write_png(src_dir / "before.png", width=64, height=64, rgb=(20, 80, 160))
        img_after_same, _ = write_png(src_dir / "after.png", width=64, height=64, rgb=(20, 80, 160))
        img_after_diff, _ = write_png(src_dir / "after_diff.png", width=64, height=64, rgb=(160, 80, 20))

        board = sample_v2_board("dup-check")
        board["readiness_tier"] = "art_audition"
        board["media"] = [
            {"path": "media/before.png", "caption": "Current shore", "source_kind": "rom_render"},
            {"path": "media/after.png", "caption": "Proposed shore", "source_kind": "rom_render"},
        ]

        # 1. Identical PNGs fail strict mode, warn in non-strict mode
        res_strict = factory_gate.evaluate_board(
            board, [img_before, img_after_same], bundle_dir=bundle, strict=True
        )
        self.assertFalse(res_strict["ok"])
        self.assertTrue(any("Identical PNG pixels" in e for e in res_strict["errors"]))
        self.assertEqual(len(res_strict["checks"]["duplicate_media"]["duplicate_groups"]), 1)

        res_nonstrict = factory_gate.evaluate_board(
            board, [img_before, img_after_same], bundle_dir=bundle, strict=False
        )
        self.assertTrue(res_nonstrict["ok"], res_nonstrict["errors"])
        self.assertTrue(any("Identical PNG pixels" in w for w in res_nonstrict["warnings"]))

        # 2. Explicit allow_duplicate_media opt-out passes strict mode with warning
        opt_out_board = dict(board)
        opt_out_board["allow_duplicate_media"] = True
        res_opt = factory_gate.evaluate_board(
            opt_out_board, [img_before, img_after_same], bundle_dir=bundle, strict=True
        )
        self.assertTrue(res_opt["ok"], res_opt["errors"])
        self.assertTrue(res_opt["checks"]["duplicate_media"]["allowed"])
        self.assertTrue(any("Identical PNG pixels" in w for w in res_opt["warnings"]))

        # 3. Distinct pixels pass strict mode with empty duplicate_groups
        res_diff = factory_gate.evaluate_board(
            board, [img_before, img_after_diff], bundle_dir=bundle, strict=True
        )
        self.assertTrue(res_diff["ok"], res_diff["errors"])
        self.assertEqual(res_diff["checks"]["duplicate_media"]["duplicate_groups"], [])


if __name__ == "__main__":
    unittest.main()

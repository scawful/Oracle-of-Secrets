#!/usr/bin/env python3
"""Unit tests for Scripts/Review/reviewer_eval.py (synthetic fixtures, no ROM/network)."""

from __future__ import annotations

import json
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
import zlib
from pathlib import Path

_REVIEW_DIR = Path(__file__).resolve().parents[1]
if str(_REVIEW_DIR) not in sys.path:
    sys.path.insert(0, str(_REVIEW_DIR))

import blind_packet  # noqa: E402
import reviewer_eval  # noqa: E402


def _write_tiny_png(path: Path, rgb: tuple[int, int, int]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    w, h = 2, 2

    def _chunk(ctype: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(ctype + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + ctype + data + struct.pack(">I", crc)

    raw = b"".join(b"\x00" + bytes(rgb) * w for _ in range(h))
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    png = (
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", ihdr)
        + _chunk(b"IDAT", zlib.compress(raw))
        + _chunk(b"IEND", b"")
    )
    path.write_bytes(png)
    return path


def _make_synthetic_manifest(root: Path) -> Path:
    src_md = root / "NOTES.md"
    src_md.write_text(
        "Review log:\n"
        "- Quote 1: doesnt look like the shutter door\n"
        "- Quote 2: staircase sitting in the middle of the floor\n"
        "- Quote 3: redrawn ladder is misaligned\n"
        "- Accept 1: looks clean and landed\n"
        "- Accept 2: approved layout\n"
        "- Accept 3: annotated comparison approved\n",
        encoding="utf-8",
    )

    img1 = _write_tiny_png(root / "c1.png", (10, 20, 30))
    img2 = _write_tiny_png(root / "c2.png", (40, 50, 60))
    img3 = _write_tiny_png(root / "c3.png", (70, 80, 90))
    donor3 = _write_tiny_png(root / "d3.png", (75, 85, 95))
    img4 = _write_tiny_png(root / "a1.png", (100, 110, 120))
    img5 = _write_tiny_png(root / "a2.png", (130, 140, 150))
    img6 = _write_tiny_png(root / "a3.png", (160, 170, 180))

    manifest = {
        "schema": reviewer_eval.MANIFEST_SCHEMA,
        "version": 1,
        "defect_classes": {
            "door_readability": {
                "title": "Portal readability",
                "rubric_cues": ["Verify exits and portals have crisp framing and clear open/closed states."],
                "match_keywords": ["shutter", "door"],
            },
            "stray_object_placement": {
                "title": "Unanchored placement",
                "rubric_cues": ["Inspect walkable corridors for detached elements left in open space."],
                "match_keywords": ["stair", "floor"],
            },
            "donor_art_alignment": {
                "title": "Reference alignment",
                "rubric_cues": ["Verify pixel registration and edge joins match an attached visual reference."],
                "match_keywords": ["ladder", "aligned"],
            },
            "terrain_seam_and_entrance": {
                "title": "Elevation seams",
                "rubric_cues": ["Inspect elevation edges and entry points for abrupt truncation or broken joins."],
                "match_keywords": ["seam", "cliff"],
            },
        },
        "cases": [
            {
                "id": "rej_door",
                "label": "reject",
                "domain": "dungeon",
                "image_kind": "comparison_sheet",
                "baked_text": True,
                "whole_sheet_label": True,
                "image": {"path": str(img1), "sha256": blind_packet.sha256_file(img1)},
                "donor": None,
                "defect_class": "door_readability",
                "secondary_classes": [],
                "defect_box": None,
                "verbatim_quote": "doesnt look like the shutter door",
                "source_path": str(src_md),
                "date": "2026-12-05",
                "expected_signals": ["shutter", "door"],
            },
            {
                "id": "rej_stair",
                "label": "reject",
                "domain": "dungeon",
                "image_kind": "single_render",
                "baked_text": False,
                "whole_sheet_label": False,
                "image": {"path": str(img2), "sha256": blind_packet.sha256_file(img2)},
                "donor": None,
                "defect_class": "stray_object_placement",
                "secondary_classes": [],
                "defect_box": {"units": "room_tile_8px", "x0": 40, "y0": 41, "x1": 43, "y1": 44},
                "verbatim_quote": "staircase sitting in the middle of the floor",
                "source_path": str(src_md),
                "date": "2026-12-06",
                "expected_signals": ["stair", "floor"],
            },
            {
                "id": "rej_ladder",
                "label": "reject",
                "domain": "overworld",
                "image_kind": "single_render",
                "baked_text": False,
                "whole_sheet_label": False,
                "image": {"path": str(img3), "sha256": blind_packet.sha256_file(img3)},
                "donor": {"path": str(donor3), "sha256": blind_packet.sha256_file(donor3)},
                "defect_class": "donor_art_alignment",
                "secondary_classes": ["terrain_seam_and_entrance"],
                "defect_box": None,
                "verbatim_quote": "redrawn ladder is misaligned",
                "source_path": str(src_md),
                "date": "2026-12-04",
                "expected_signals": ["ladder", "misaligned"],
            },
            {
                "id": "acc_clean_dungeon",
                "label": "accept",
                "accept_scope": "whole_render",
                "domain": "dungeon",
                "image_kind": "single_render",
                "baked_text": False,
                "whole_sheet_label": False,
                "image": {"path": str(img4), "sha256": blind_packet.sha256_file(img4)},
                "donor": None,
                "defect_class": None,
                "secondary_classes": [],
                "defect_box": None,
                "verbatim_quote": "looks clean and landed",
                "source_path": str(src_md),
                "date": "2026-12-05",
                "expected_signals": [],
            },
            {
                "id": "acc_clean_ow",
                "label": "accept",
                "accept_scope": "aspect",
                "known_unrelated_defects": "Stray tiles on the east edge.",
                "domain": "overworld",
                "image_kind": "single_render",
                "baked_text": False,
                "whole_sheet_label": False,
                "image": {"path": str(img5), "sha256": blind_packet.sha256_file(img5)},
                "donor": None,
                "defect_class": None,
                "secondary_classes": [],
                "defect_box": None,
                "verbatim_quote": "approved layout",
                "source_path": str(src_md),
                "date": "2026-12-05",
                "expected_signals": [],
            },
            {
                "id": "acc_baked_sheet",
                "label": "accept",
                "accept_scope": "whole_render",
                "domain": "dungeon",
                "image_kind": "comparison_sheet",
                "baked_text": True,
                "whole_sheet_label": False,
                "image": {"path": str(img6), "sha256": blind_packet.sha256_file(img6)},
                "donor": None,
                "defect_class": None,
                "secondary_classes": [],
                "defect_box": None,
                "verbatim_quote": "annotated comparison approved",
                "source_path": str(src_md),
                "date": "2026-12-05",
                "expected_signals": [],
            },
        ],
    }
    manifest_path = root / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest_path


class TestReviewerEval(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.manifest_path = _make_synthetic_manifest(self.root)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_validate_manifest_passes_and_catches_mutations(self) -> None:
        ok, errors, summary = reviewer_eval.validate_manifest(self.manifest_path)
        self.assertTrue(ok, errors)
        self.assertEqual(summary["total_cases"], 6)
        self.assertEqual(summary["reject_cases"], 3)
        self.assertEqual(summary["accept_cases"], 3)
        self.assertEqual(summary["baked_text_false"], 4)
        self.assertEqual(summary["baked_text_true"], 2)
        self.assertEqual(summary["baked_text_unknown"], 0)
        self.assertEqual(summary["whole_sheet_label_true"], 1)
        self.assertEqual(summary["files_checked"], 7)
        self.assertEqual(summary["quotes_checked"], 6)

        # Mutate SHA-256, quote, baked_text, and whole_sheet_label -> must fail
        data = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        data["cases"][0]["image"]["sha256"] = "0" * 64
        data["cases"][1]["verbatim_quote"] = "totally invented quote not in file"
        data["cases"][2]["baked_text"] = "maybe"
        data["cases"][3]["whole_sheet_label"] = "yes"
        bad_path = self.root / "bad_manifest.json"
        bad_path.write_text(json.dumps(data), encoding="utf-8")

        ok_bad, errs_bad, _ = reviewer_eval.validate_manifest(bad_path)
        self.assertFalse(ok_bad)
        self.assertTrue(any("sha256 mismatch" in e for e in errs_bad))
        self.assertTrue(any("verbatim_quote not found" in e for e in errs_bad))
        self.assertTrue(any("invalid baked_text" in e for e in errs_bad))
        self.assertTrue(any("invalid whole_sheet_label" in e for e in errs_bad))

        # Fix schema fields; schema-only validation passes when verify_files=False, verify_quotes=False
        data["cases"][2]["baked_text"] = "unknown"
        data["cases"][3]["whole_sheet_label"] = False
        bad_path.write_text(json.dumps(data), encoding="utf-8")
        ok_schema, errs_schema, schema_summary = reviewer_eval.validate_manifest(
            bad_path, verify_files=False, verify_quotes=False
        )
        self.assertTrue(ok_schema, errs_schema)
        self.assertEqual(schema_summary["baked_text_unknown"], 1)

    def test_extract_json_object_variants(self) -> None:
        self.assertEqual(reviewer_eval.extract_json_object('{"verdict": "pass"}')["verdict"], "pass")
        fenced = 'Sure, here is the JSON:\n```json\n{"verdict": "reject", "defect_box": [10, 10, 40, 40], "defect_classes": ["door_readability"]}\n```'
        self.assertEqual(reviewer_eval.extract_json_object(fenced)["verdict"], "reject")
        prose = 'Analysis complete: {"verdict": "pass", "findings": []} done.'
        self.assertEqual(reviewer_eval.extract_json_object(prose)["verdict"], "pass")
        with self.assertRaises(ValueError):
            reviewer_eval.extract_json_object("no json here")

    def test_score_predictions_metrics_and_slices(self) -> None:
        manifest = reviewer_eval.load_manifest(self.manifest_path)
        preds = {
            # baked_text=True, whole_sheet_label=True: TP + exact class hit (EXCLUDED from headline!)
            "rej_door": {
                "verdict": "reject",
                "defect_box": [10, 10, 40, 40],
                "defect_classes": ["door_readability"],
                "findings": ["Shutter plate does not read as a real door."],
                "confidence": "high",
            },
            # baked_text=False: FN (missed rejection)
            "rej_stair": {
                "verdict": "pass",
                "defect_classes": [],
                "findings": ["Looks fine."],
                "confidence": "low",
            },
            # baked_text=False: TP + secondary class hit + keyword signal hit
            "rej_ladder": {
                "verdict": "reject",
                "defect_box": [10, 10, 40, 40],
                "defect_classes": ["terrain_seam_and_entrance"],
                "findings": ["The ladder rails look misaligned along the cliff seam."],
                "confidence": "medium",
            },
            # baked_text=False: TN (correctly passed accepted control)
            "acc_clean_dungeon": {
                "verdict": "pass",
                "defect_classes": [],
                "findings": [],
                "confidence": "high",
            },
            # baked_text=False: FP (falsely rejected accepted control)
            "acc_clean_ow": {
                "verdict": "reject",
                "defect_box": [10, 10, 40, 40],
                "defect_classes": ["terrain_seam_and_entrance"],
                "findings": ["False alarm on coastline."],
                "confidence": "low",
            },
            # baked_text=True: TN (EXCLUDED from headline!)
            "acc_baked_sheet": {
                "verdict": "pass",
                "defect_classes": [],
                "findings": [],
                "confidence": "high",
            },
        }
        report = reviewer_eval.score_predictions(manifest, preds, model="mock-tier-a")
        self.assertEqual(report["headline_scope"], "baked_text == false only")

        # Headline summary covers ONLY the 4 baked_text==False cases (rej_stair FN, rej_ladder TP, acc_clean_dungeon TN, acc_clean_ow FP)
        s = report["summary"]
        self.assertEqual(s["total_cases"], 4)
        self.assertEqual((s["tp"], s["fn"], s["tn"], s["fp"]), (1, 1, 1, 1))
        self.assertAlmostEqual(s["recall"], 0.5, places=3)
        self.assertAlmostEqual(s["precision"], 0.5, places=3)
        self.assertAlmostEqual(s["false_positive_rate"], 0.5, places=3)
        self.assertEqual(s["exact_class_hits"], 0)
        self.assertEqual(s["accepted_class_hits"], 1)
        self.assertEqual(s["signal_hits"], 1)

        # Separate slices isolate baked_text==True and whole_sheet_label==True
        bt = report["slices"]["baked_text_true"]
        self.assertEqual(bt["total_cases"], 2)
        self.assertEqual((bt["tp"], bt["fn"], bt["tn"], bt["fp"]), (1, 0, 1, 0))
        self.assertAlmostEqual(bt["recall"], 1.0, places=3)
        self.assertEqual(bt["exact_class_hits"], 1)

        ws = report["slices"]["whole_sheet_label_true"]
        self.assertEqual(ws["total_cases"], 1)
        self.assertEqual(ws["tp"], 1)

        # All-cases rollup still available separately
        all_s = report["all_cases_summary"]
        self.assertEqual(all_s["total_cases"], 6)
        self.assertEqual((all_s["tp"], all_s["fn"], all_s["tn"], all_s["fp"]), (2, 1, 2, 1))
        self.assertIn("single_render", report["all_cases_by_image_kind"])
        self.assertIn("comparison_sheet", report["all_cases_by_image_kind"])

        md = reviewer_eval.render_markdown_report(report)
        self.assertIn("mock-tier-a", md)
        self.assertIn("baked_text == false only", md)
        self.assertIn("Pixel-Leak & Multi-Option Slices", md)
        self.assertIn("False-Positive Rate", md)

    def test_run_agy_reviewer_writes_scoped_settings_and_uses_plan_mode(self) -> None:
        packet_dir = self.root / "pkt_deadbeef0001"
        (packet_dir / "media").mkdir(parents=True)
        (packet_dir / "prompt.md").write_text("# Blind Visual QA\n", encoding="utf-8")
        _write_tiny_png(packet_dir / "media/candidate_01.png", (12, 34, 56))

        captured: dict[str, object] = {}

        def _fake_run(cmd, *, cwd, capture_output, text, timeout, check):
            captured["cmd"] = list(cmd)
            captured["cwd"] = cwd
            settings_idx = cmd.index("--settings")
            settings_file = Path(cmd[settings_idx + 1])
            captured["settings_path"] = settings_file
            captured["settings_json"] = json.loads(settings_file.read_text(encoding="utf-8"))
            stdout = json.dumps(
                {
                    "status": "SUCCESS",
                    "result": json.dumps(
                        {
                            "packet_id": "pkt_deadbeef0001",
                            "verdict": "pass",
                            "defect_classes": [],
                            "findings": [],
                            "confidence": "high",
                        }
                    ),
                }
            )
            return subprocess.CompletedProcess(cmd, 0, stdout=stdout, stderr="")

        with mock.patch("shutil.which", return_value="/opt/homebrew/bin/agy"):
            with mock.patch("subprocess.run", side_effect=_fake_run):
                res = reviewer_eval.run_agy_reviewer("gemini-4-carbon-low", packet_dir, "ignored")

        self.assertEqual(res["verdict"], "pass")
        cmd = captured["cmd"]
        self.assertIsInstance(cmd, list)
        self.assertIn("--mode", cmd)
        self.assertEqual(cmd[cmd.index("--mode") + 1], "plan")
        self.assertIn("--settings", cmd)
        self.assertIn("--add-dir", cmd)
        self.assertEqual(cmd[cmd.index("--add-dir") + 1], str(packet_dir.resolve()))
        self.assertEqual(captured["cwd"], str(packet_dir.resolve()))

        # Per-run settings grants read_file(<packet_dir>) ONLY
        settings_json = captured["settings_json"]
        self.assertEqual(
            settings_json,
            {"permissions": {"allow": [f"read_file({packet_dir.resolve()})"]}},
        )
        # Temporary settings file is cleaned up after invocation
        self.assertFalse(Path(captured["settings_path"]).exists())

    def test_cli_dry_run_offline_responses_and_compare(self) -> None:
        dry_out = self.root / "dry.json"
        rc = reviewer_eval.main(
            [
                "--manifest",
                str(self.manifest_path),
                "--model",
                "gemini-4-hydrogen-high",
                "--dry-run",
                "--out",
                str(dry_out),
            ]
        )
        self.assertEqual(rc, 0)
        dry_data = json.loads(dry_out.read_text(encoding="utf-8"))
        self.assertEqual(dry_data["packets_built"], 6)
        self.assertEqual(dry_data["leaks_detected"], 0)

        # Offline responses for Tier A (weaker) vs Tier B (stronger)
        resp_a = self.root / "resp_a.json"
        resp_b = self.root / "resp_b.json"
        resp_a.write_text(
            json.dumps(
                {
                    "rej_door": {"verdict": "reject", "defect_box": [10, 10, 40, 40], "defect_classes": ["door_readability"], "findings": ["bad door"]},
                    "rej_stair": {"verdict": "pass", "defect_classes": [], "findings": []},
                    "rej_ladder": {"verdict": "pass", "defect_classes": [], "findings": []},
                    "acc_clean_dungeon": {"verdict": "pass", "defect_classes": [], "findings": []},
                    "acc_clean_ow": {"verdict": "reject", "defect_box": [10, 10, 40, 40], "defect_classes": ["terrain_seam_and_entrance"], "findings": ["fp"]},
                    "acc_baked_sheet": {"verdict": "pass", "defect_classes": [], "findings": []},
                }
            ),
            encoding="utf-8",
        )
        resp_b.write_text(
            json.dumps(
                {
                    "rej_door": {"verdict": "reject", "defect_box": [10, 10, 40, 40], "defect_classes": ["door_readability"], "findings": ["bad shutter"]},
                    "rej_stair": {"verdict": "reject", "defect_box": [10, 10, 40, 40], "defect_classes": ["stray_object_placement"], "findings": ["stray stair in floor"]},
                    "rej_ladder": {"verdict": "reject", "defect_box": [10, 10, 40, 40], "defect_classes": ["donor_art_alignment"], "findings": ["misaligned ladder"]},
                    "acc_clean_dungeon": {"verdict": "pass", "defect_classes": [], "findings": []},
                    "acc_clean_ow": {"verdict": "pass", "defect_classes": [], "findings": []},
                    "acc_baked_sheet": {"verdict": "pass", "defect_classes": [], "findings": []},
                }
            ),
            encoding="utf-8",
        )

        out_a = self.root / "eval_a.json"
        out_b = self.root / "eval_b.json"
        cmp_md = self.root / "compare.md"

        self.assertEqual(
            reviewer_eval.main(
                ["--manifest", str(self.manifest_path), "--model", "tier-a", "--responses", str(resp_a), "--out", str(out_a)]
            ),
            0,
        )
        self.assertEqual(
            reviewer_eval.main(
                ["--manifest", str(self.manifest_path), "--model", "tier-b", "--responses", str(resp_b), "--out", str(out_b)]
            ),
            0,
        )
        self.assertEqual(
            reviewer_eval.main(["--compare", str(out_a), str(out_b), "--out-md", str(cmp_md)]),
            0,
        )
        cmp_text = cmp_md.read_text(encoding="utf-8")
        self.assertIn("tier-a", cmp_text)
        self.assertIn("tier-b", cmp_text)
        self.assertIn("rej_stair", cmp_text)
        self.assertIn("acc_clean_ow", cmp_text)

    def test_located_reject_rule(self) -> None:
        classes = {"door_readability"}
        size = (256, 224)

        def norm(raw, **kw):
            return reviewer_eval.normalize_prediction(raw, classes, image_size=size, **kw)

        # Vague reject with prose only: scored pass, raw verdict kept.
        vague = norm({"verdict": "reject", "defect_classes": ["door_readability"], "findings": ["feels cluttered"]})
        self.assertEqual((vague["verdict"], vague["raw_verdict"]), ("pass", "reject"))
        self.assertTrue(vague["unlocated_reject_downgraded"])
        self.assertEqual(vague["findings"], ["feels cluttered"])

        # Boxed blocking finding: stays a reject; evidence text feeds keyword matching.
        located = norm(
            {
                "verdict": "reject",
                "findings": [
                    {"class": "door_readability", "box": [96, 40, 128, 72], "evidence": "shutter tiles torn", "severity": "blocking"}
                ],
            }
        )
        self.assertEqual(located["verdict"], "reject")
        self.assertFalse(located["unlocated_reject_downgraded"])
        self.assertEqual(located["located_findings"][0]["box"], [96, 40, 128, 72])
        self.assertEqual(located["findings"], ["shutter tiles torn"])

        # Not locations: whole-image box, degenerate box, off-image box, minor-only finding.
        for finding in (
            {"box": [0, 0, 256, 224], "evidence": "everything", "severity": "blocking"},
            {"box": [50, 50, 50, 90], "evidence": "line", "severity": "blocking"},
            {"box": [900, 900, 990, 990], "evidence": "off image", "severity": "blocking"},
            {"box": [96, 40, 128, 72], "evidence": "nitpick", "severity": "minor"},
            {"box": "upper left", "evidence": "words", "severity": "blocking"},
        ):
            got = norm({"verdict": "reject", "findings": [finding]})
            self.assertEqual(got["verdict"], "pass", finding)

        # Legacy top-level box and dict-shaped boxes still count.
        self.assertEqual(norm({"verdict": "reject", "defect_box": {"x0": 8, "y0": 8, "x1": 24, "y1": 24}})["verdict"], "reject")
        # Opt-out restores the old behaviour; pass verdicts are never upgraded.
        self.assertEqual(norm({"verdict": "reject", "findings": ["vague"]}, require_located=False)["verdict"], "reject")
        self.assertEqual(norm({"verdict": "pass", "findings": [{"box": [8, 8, 24, 24], "evidence": "x"}]})["verdict"], "pass")

    def test_score_reports_whole_render_and_raw_slices(self) -> None:
        manifest = reviewer_eval.load_manifest(self.manifest_path)
        box = [10, 10, 40, 40]
        preds = {
            "rej_stair": {"verdict": "reject", "defect_classes": ["stray_object_placement"], "defect_box": box},
            "rej_ladder": {"verdict": "reject", "defect_classes": ["donor_art_alignment"], "findings": ["looks off"]},
            "acc_clean_dungeon": {"verdict": "reject", "findings": ["not polished"]},
            "acc_clean_ow": {"verdict": "reject", "defect_box": box},
        }
        report = reviewer_eval.score_predictions(manifest, preds, model="mock")
        s = report["summary"]
        # rej_ladder and acc_clean_dungeon cite no location: both scored pass.
        self.assertEqual((s["tp"], s["fn"], s["tn"], s["fp"]), (1, 1, 1, 1))
        self.assertEqual(sorted(report["unlocated_rejects_downgraded"]), ["acc_clean_dungeon", "rej_ladder"])
        raw = report["slices"]["clean_raw_verdicts"]
        self.assertEqual((raw["tp"], raw["fn"], raw["tn"], raw["fp"]), (2, 0, 0, 2))
        # acc_clean_ow is an aspect-only accept, so it leaves the whole-render slice.
        whole = report["slices"]["clean_whole_render_accepts"]
        self.assertEqual((whole["accept_cases"], whole["fp"], whole["tn"]), (1, 0, 1))
        md = reviewer_eval.render_markdown_report(report)
        self.assertIn("Located-Reject Rule", md)
        self.assertIn("whole-render accepts only", md)
        legacy = reviewer_eval.score_predictions(manifest, preds, model="mock", require_located=False)
        self.assertEqual(legacy["summary"]["fp"], 2)

    def test_validate_manifest_requires_accept_scope(self) -> None:
        data = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        for case in data["cases"]:
            if case["id"] == "acc_clean_dungeon":
                del case["accept_scope"]
            if case["id"] == "acc_clean_ow":
                del case["known_unrelated_defects"]
        bad = self.manifest_path.parent / "bad_scope.json"
        bad.write_text(json.dumps(data), encoding="utf-8")
        ok, errors, _ = reviewer_eval.validate_manifest(bad)
        self.assertFalse(ok)
        self.assertTrue(any("accept_scope" in e and "acc_clean_dungeon" in e for e in errors), errors)
        self.assertTrue(any("known_unrelated_defects" in e for e in errors), errors)

    def test_repo_golden_manifest_schema_if_present(self) -> None:
        if not reviewer_eval.DEFAULT_MANIFEST.is_file():
            self.skipTest("Repo golden manifest not present in this checkout")
        ok, errors, summary = reviewer_eval.validate_manifest(
            reviewer_eval.DEFAULT_MANIFEST,
            verify_files=False,
            verify_quotes=False,
        )
        self.assertTrue(ok, errors)
        self.assertGreaterEqual(summary["reject_cases"], 10)
        self.assertGreaterEqual(summary["accept_cases"], 5)
        self.assertGreaterEqual(summary["baked_text_false"], 5)
        self.assertGreaterEqual(summary["baked_text_true"], 1)
        manifest = reviewer_eval.load_manifest(reviewer_eval.DEFAULT_MANIFEST)
        self.assertEqual(
            blind_packet.find_rubric_case_overlaps(manifest["defect_classes"], manifest["cases"]),
            [],
        )


if __name__ == "__main__":
    unittest.main()

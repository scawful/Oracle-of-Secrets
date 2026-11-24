"""Unit tests for Scripts/Review/verify_board_evidence.py."""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

from PIL import Image, ImageDraw

REVIEW_DIR = Path(__file__).resolve().parents[1]
if str(REVIEW_DIR) not in sys.path:
    sys.path.insert(0, str(REVIEW_DIR))

import verify_board_evidence as vbe  # noqa: E402


def _make_scene_png(path: Path, size: tuple[int, int], *, variant: str) -> Path:
    img = Image.new("RGB", size, (24, 60, 42))
    draw = ImageDraw.Draw(img)
    w, h = size
    # Shared landmark
    draw.rectangle((8, 8, min(w - 8, 40), min(h - 8, 40)), fill=(120, 140, 100))
    if variant == "landed":
        draw.rectangle((w // 2, 10, w - 6, h - 10), fill=(180, 90, 40))
    elif variant == "candidate":
        draw.rectangle((w // 2, 10, w - 6, h - 10), fill=(40, 130, 210))
        ex0, ey0, ex1, ey1 = w // 2 + 4, 12, w - 8, h - 12
        if ex1 > ex0 and ey1 > ey0:
            draw.ellipse((ex0, ey0, ex1, ey1), fill=(240, 220, 90))
    else:
        raise ValueError(variant)
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path, format="PNG")
    return path


class VerifyBoardEvidenceTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _write_board(self, board_id: str, payload: dict, *, bundle: Path | None = None) -> Path:
        if bundle is not None:
            bdir = bundle / ".workspace" / "yaze" / "review_boards" / board_id
        else:
            bdir = self.tmp / "boards" / board_id
        bdir.mkdir(parents=True, exist_ok=True)
        bpath = bdir / "board.json"
        bpath.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        return bpath

    def test_playtest_rom_exists_hash_and_build_receipt_lineage(self) -> None:
        cand_sha = hashlib.sha256(b"CAND-AUTHORING-ROM").hexdigest()
        stale_base_sha = hashlib.sha256(b"OLD-BASE-ROM").hexdigest()

        rom_path = self.tmp / "playtest_cand.sfc"
        rom_bytes = b"PLAYTEST-ASSEMBLED-V1"
        rom_path.write_bytes(rom_bytes)
        rom_sha = hashlib.sha256(rom_bytes).hexdigest()

        media_dir = self.tmp / "boards" / "pt-ok" / "media"
        _make_scene_png(media_dir / "render.png", (64, 64), variant="candidate")

        board_payload = {
            "schema": "yaze.review_board.v2",
            "id": "pt-ok",
            "title": "Playtest lineage check",
            "readiness_tier": "playable_rom",
            "baseline_sha256": stale_base_sha,
            "subject": {
                "kind": "region",
                "id": "$A6",
                "label": "Courage Island",
                "candidate_sha256": cand_sha,
            },
            "playtest": {
                "rom": str(rom_path),
                "rom_sha256": rom_sha,
            },
            "media": [
                {
                    "path": "media/render.png",
                    "kind": "image",
                    "caption": "Candidate ROM render",
                    "source_kind": "rom_render",
                }
            ],
        }
        bpath = self._write_board("pt-ok", board_payload)

        # 1. Valid playtest ROM + aligned .build.json receipt passes
        receipt = Path(f"{rom_path}.build.json")
        receipt.write_text(
            json.dumps({
                "base_rom": {"sha256": cand_sha},
                "artifacts": {"output_rom": {"sha256": rom_sha}},
            }),
            encoding="utf-8",
        )
        res = vbe.audit_board_evidence(bpath)
        self.assertEqual(res["schema"], "oos.board_evidence_audit.v1")
        self.assertTrue(res["ok"], res["errors"])
        self.assertTrue(res["playtest_lineage"]["rom_sha256_match"])
        self.assertTrue(res["playtest_lineage"]["lineage_match"])

        # 2. Stale sibling .build.json (built from old base instead of candidate) fails
        receipt.write_text(
            json.dumps({
                "base_rom": {"sha256": stale_base_sha},
                "artifacts": {"output_rom": {"sha256": rom_sha}},
            }),
            encoding="utf-8",
        )
        res_stale = vbe.audit_board_evidence(bpath)
        self.assertFalse(res_stale["ok"])
        self.assertFalse(res_stale["playtest_lineage"]["lineage_match"])
        self.assertTrue(any("Stale playtest build lineage" in e for e in res_stale["errors"]))

        # 3. Mismatched playtest.rom_sha256 fails
        board_payload["playtest"]["rom_sha256"] = "0" * 64
        bpath.write_text(json.dumps(board_payload), encoding="utf-8")
        res_hash = vbe.audit_board_evidence(bpath)
        self.assertFalse(res_hash["ok"])
        self.assertFalse(res_hash["playtest_lineage"]["rom_sha256_match"])
        self.assertTrue(any("rom_sha256 mismatch" in e for e in res_hash["errors"]))

        # 4. Missing local playtest.rom fails
        board_payload["playtest"]["rom"] = str(self.tmp / "does_not_exist.sfc")
        bpath.write_text(json.dumps(board_payload), encoding="utf-8")
        res_missing = vbe.audit_board_evidence(bpath)
        self.assertFalse(res_missing["ok"])
        self.assertFalse(res_missing["playtest_lineage"]["rom_exists"])
        self.assertTrue(any("not found locally" in e for e in res_missing["errors"]))

    def test_pixel_truth_catches_identical_renders_and_mislabeled_current_panels(self) -> None:
        landed = _make_scene_png(self.tmp / "renders" / "landed.png", (128, 96), variant="landed")
        candidate = _make_scene_png(self.tmp / "renders" / "candidate.png", (128, 96), variant="candidate")
        landed_copy = _make_scene_png(self.tmp / "renders" / "landed_copy.png", (128, 96), variant="landed")

        # Build a board with:
        # - panel 0: direct match of candidate labeled "CURRENT facade" (MUST FAIL!)
        # - panel 1: cropped sub-image of candidate labeled "BEFORE clearing" (MUST FAIL!)
        # - panel 2: genuine landed panel labeled "CURRENT live map" (MUST PASS)
        board_dir = self.tmp / "boards" / "px-test"
        mdir = board_dir / "media"
        mdir.mkdir(parents=True, exist_ok=True)

        cand_img = Image.open(candidate).convert("RGB")
        land_img = Image.open(landed).convert("RGB")
        cand_img.save(mdir / "panel_01_current_direct.png")
        cand_img.crop((64, 8, 120, 88)).save(mdir / "panel_02_before_crop.png")
        land_img.save(mdir / "panel_03_current_honest.png")

        bpath = self._write_board(
            "px-test",
            {
                "schema": "yaze.review_board.v2",
                "id": "px-test",
                "title": "Pixel truth test",
                "readiness_tier": "art_audition",
                "media": [
                    {
                        "path": "media/panel_01_current_direct.png",
                        "kind": "image",
                        "caption": "CURRENT shrine exterior",
                        "source_kind": "rom_render",
                    },
                    {
                        "path": "media/panel_02_before_crop.png",
                        "kind": "image",
                        "caption": "BEFORE clearing closeup",
                        "source_kind": "rom_render",
                    },
                    {
                        "path": "media/panel_03_current_honest.png",
                        "kind": "image",
                        "caption": "CURRENT honest render",
                        "source_kind": "rom_render",
                    },
                ],
            },
        )

        res = vbe.audit_board_evidence(
            bpath, landed_render=landed, candidate_render=candidate
        )
        self.assertFalse(res["ok"])
        self.assertGreater(res["pixel_checks"]["pixel_diff_count"], 0)
        self.assertTrue(res["pixel_checks"]["renders_differ"])
        self.assertEqual(
            res["pixel_checks"]["mislabeled_panels"],
            ["media/panel_01_current_direct.png", "media/panel_02_before_crop.png"],
        )

        # Identical renders with --crop on the unchanged left landmark -> pixel_diff_count == 0
        res_noop = vbe.audit_board_evidence(
            bpath,
            landed_render=landed,
            candidate_render=candidate,
            crop=(8, 8, 32, 32),
        )
        self.assertFalse(res_noop["ok"])
        self.assertEqual(res_noop["pixel_checks"]["pixel_diff_count"], 0)
        self.assertFalse(res_noop["pixel_checks"]["renders_differ"])
        self.assertTrue(any("pixel-identical" in e for e in res_noop["errors"]))

        # Identical full renders also fail
        res_same = vbe.audit_board_evidence(
            bpath, landed_render=landed, candidate_render=landed_copy
        )
        self.assertFalse(res_same["ok"])
        self.assertEqual(res_same["pixel_checks"]["pixel_diff_count"], 0)

    def test_pixel_truth_composite_board_embedding_candidate_crop(self) -> None:
        landed = _make_scene_png(self.tmp / "renders" / "landed.png", (128, 96), variant="landed")
        candidate = _make_scene_png(self.tmp / "renders" / "candidate.png", (128, 96), variant="candidate")
        crop = (64, 8, 56, 80)

        board_dir = self.tmp / "boards" / "px-composite"
        mdir = board_dir / "media"
        mdir.mkdir(parents=True, exist_ok=True)
        composite = Image.new("RGB", (200, 120), (15, 15, 25))
        cand_crop = Image.open(candidate).convert("RGB").crop((64, 8, 120, 88))
        composite.paste(cand_crop, (110, 20))
        composite.save(mdir / "board_05_current.png")

        bpath = self._write_board(
            "px-composite",
            {
                "schema": "yaze.review_board.v2",
                "id": "px-composite",
                "title": "Composite mislabel",
                "readiness_tier": "art_audition",
                "media": [
                    {
                        "path": "media/board_05_current.png",
                        "kind": "image",
                        "caption": "CURRENT facade panel",
                        "source_kind": "rom_render",
                    }
                ],
            },
        )
        res = vbe.audit_board_evidence(
            bpath, landed_render=landed, candidate_render=candidate, crop=crop
        )
        self.assertFalse(res["ok"])
        self.assertEqual(res["pixel_checks"]["mislabeled_panels"], ["media/board_05_current.png"])
        self.assertEqual(res["pixel_checks"]["panels"][0]["candidate_matches"], [[110, 20]])

    def test_concept_flags_and_cli_bundle_id_resolution(self) -> None:
        bundle = self.tmp / "Oracle.yazeproj"
        bundle.mkdir(parents=True)
        (bundle / "project.yaze").write_text("app_data_folder=.workspace/yaze\n", encoding="utf-8")
        (bundle / "rom").write_bytes(b"LIVE-BUNDLE-ROM")

        bdir = bundle / ".workspace" / "yaze" / "review_boards" / "concept-audit"
        _make_scene_png(bdir / "media" / "c1.png", (32, 32), variant="candidate")
        self._write_board(
            "concept-audit",
            {
                "schema": "yaze.review_board.v2",
                "id": "concept-audit",
                "title": "Concept audit board",
                "readiness_tier": "playable_rom",
                "media": [
                    {
                        "path": "media/c1.png",
                        "kind": "image",
                        "caption": "LIVE shrine concept mockup",
                        "source_kind": "concept",
                    }
                ],
            },
            bundle=bundle,
        )

        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            rc = vbe.main(["--board", "concept-audit", "--bundle", str(bundle), "--json"])
        self.assertEqual(rc, 1)
        payload = json.loads(stdout.getvalue())
        self.assertEqual(payload["schema"], "oos.board_evidence_audit.v1")
        self.assertFalse(payload["ok"])
        self.assertTrue(payload["concept_flags"]["playable_rom_concept_only"])
        self.assertEqual(len(payload["concept_flags"]["mislabeled_concepts"]), 1)
        self.assertEqual(payload["concept_flags"]["mislabeled_concepts"][0]["token"], "LIVE")

    def test_clean_board_passes_cli_with_renders(self) -> None:
        landed = _make_scene_png(self.tmp / "renders" / "landed.png", (96, 64), variant="landed")
        candidate = _make_scene_png(self.tmp / "renders" / "candidate.png", (96, 64), variant="candidate")

        board_dir = self.tmp / "boards" / "clean-board"
        mdir = board_dir / "media"
        mdir.mkdir(parents=True, exist_ok=True)
        Image.open(landed).save(mdir / "current.png")
        Image.open(candidate).save(mdir / "candidate.png")

        bpath = self._write_board(
            "clean-board",
            {
                "schema": "yaze.review_board.v2",
                "id": "clean-board",
                "title": "Honest board",
                "readiness_tier": "playable_rom",
                "media": [
                    {
                        "path": "media/current.png",
                        "kind": "image",
                        "caption": "CURRENT landed map",
                        "source_kind": "rom_render",
                    },
                    {
                        "path": "media/candidate.png",
                        "kind": "image",
                        "caption": "Candidate updated map",
                        "source_kind": "rom_render",
                    },
                ],
            },
        )
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            rc = vbe.main([
                "--board", str(bpath),
                "--landed-render", str(landed),
                "--candidate-render", str(candidate),
                "--json",
            ])
        self.assertEqual(rc, 0)
        payload = json.loads(stdout.getvalue())
        self.assertTrue(payload["ok"], payload["errors"])
        self.assertTrue(payload["pixel_checks"]["renders_differ"])
        self.assertEqual(payload["pixel_checks"]["mislabeled_panels"], [])


if __name__ == "__main__":
    unittest.main()

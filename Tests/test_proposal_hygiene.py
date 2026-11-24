"""Unit tests for Scripts/Review/proposal_hygiene.py using a stub z3ed executable."""
from __future__ import annotations

import hashlib
import json
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "Scripts" / "Review" / "proposal_hygiene.py"


class ProposalHygieneTests(unittest.TestCase):
    def _make_stub_z3ed(self, root: Path, log_file: Path) -> Path:
        stub = root / "z3ed"
        stub.write_text(
            f"""#!/usr/bin/env python3
import sys
from pathlib import Path

args = sys.argv[1:]
sub = args[0] if args else ""
Path({str(log_file)!r}).open("a", encoding="utf-8").write(" ".join(args) + "\\n")
out_path = ""
if sub == "dungeon-render":
    assert any(a.startswith("--output=") for a in args), f"missing --output= in {{args}}"
    assert not any(a.startswith("--out=") for a in args), f"unexpected --out= in {{args}}"
    for a in args:
        if a.startswith("--output="):
            out_path = a.split("=", 1)[1]
elif sub == "overworld-render":
    assert any(a.startswith("--out=") for a in args), f"missing --out= in {{args}}"
    assert not any(a.startswith("--output=") for a in args), f"unexpected --output= in {{args}}"
    for a in args:
        if a.startswith("--out="):
            out_path = a.split("=", 1)[1]
else:
    sys.exit(2)

Path(out_path).write_bytes(b"\\x89PNG\\r\\n\\x1a\\n" + sub.encode("utf-8"))
""",
            encoding="utf-8",
        )
        stub.chmod(stub.stat().st_mode | stat.S_IXUSR)
        return stub

    def test_audit_render_and_taste_extraction(self):
        with tempfile.TemporaryDirectory() as root_str:
            root = Path(root_str)
            proj = root / "Oracle.yazeproj"
            ws = proj / ".workspace"
            props = ws / "proposals"
            boards = ws / "yaze" / "review_boards"
            props.mkdir(parents=True)
            boards.mkdir(parents=True)
            (proj / "project.yaze").write_text("[project]\nname=Oracle\n", encoding="utf-8")
            live_rom = proj / "rom"
            live_rom.write_bytes(b"LIVE-ROM")
            live_sha = hashlib.sha256(b"LIVE-ROM").hexdigest()

            pkt_a = root / "pkt_a"
            (pkt_a / "Draft.yazeproj").mkdir(parents=True)
            cand_a = pkt_a / "Draft.yazeproj" / "rom"
            (pkt_a / "Draft.yazeproj" / "project.yaze").write_text("[project]\nname=DraftA\n", encoding="utf-8")
            (pkt_a / "proposal.json").write_text(json.dumps({"graphics_entrance_slot": 91}), encoding="utf-8")
            base_a = pkt_a / "baseline.rom"

            pkt_b = root / "pkt_b"
            (pkt_b / "Draft.yazeproj").mkdir(parents=True)
            cand_b = pkt_b / "Draft.yazeproj" / "rom"
            (pkt_b / "Draft.yazeproj" / "project.yaze").write_text("[project]\nname=DraftB\n", encoding="utf-8")

            cand_a.write_bytes(b"CAND-A")
            base_a.write_bytes(b"BASE-A")
            cand_b.write_bytes(b"CAND-B")

            rev_a = hashlib.sha256(b"rev-a").hexdigest()
            rev_b = hashlib.sha256(b"rev-b").hexdigest()
            rev_live = hashlib.sha256(b"rev-live").hexdigest()
            rev_priv = hashlib.sha256(b"rev-priv").hexdigest()

            (props / "proposal-queue.json").write_text(json.dumps({
                "entries": [
                    {
                        "id": "d4-room-026",
                        "kind": "workbench",
                        "state": "queued",
                        "target": "Room $026",
                        "packet_path": str(pkt_a),
                        "revision_sha256": rev_a,
                        "baseline_rom_path": str(base_a),
                        "baseline_sha256": hashlib.sha256(b"BASE-A").hexdigest(),
                        "candidate_rom_path": str(cand_a),
                        "candidate_sha256": hashlib.sha256(b"CAND-A").hexdigest(),
                    },
                    {
                        "id": "ow-map-030",
                        "kind": "workbench",
                        "state": "queued",
                        "target": "Map $030",
                        "packet_path": str(pkt_b),
                        "revision_sha256": rev_b,
                        "baseline_rom_path": str(cand_b),
                        "baseline_sha256": hashlib.sha256(b"CAND-B").hexdigest(),
                        "candidate_rom_path": str(cand_b),
                        "candidate_sha256": hashlib.sha256(b"CAND-B").hexdigest(),
                    },
                    {
                        "id": "live-rom-refused",
                        "kind": "workbench",
                        "state": "queued",
                        "target": "Room $027",
                        "revision_sha256": rev_live,
                        "candidate_rom_path": str(live_rom),
                        "baseline_sha256": live_sha,
                        "candidate_sha256": live_sha,
                    },
                    {
                        "id": "priv-unparseable",
                        "kind": "private_rom",
                        "state": "queued",
                        "target": "",
                        "revision_sha256": rev_priv,
                        "candidate_rom_path": str(cand_a),
                    },
                ],
            }), encoding="utf-8")

            (props / "feedback-ledger.jsonl").write_text(json.dumps({
                "id": "d4-room-026",
                "at": "2026-11-24T01:00:00Z",
                "decision": "needs_changes",
                "tags": ["clean-seam", "door-align"],
                "comment": "Align north doorframe",
            }) + "\n", encoding="utf-8")

            rb1 = boards / "rb-answered"
            rb1.mkdir()
            (rb1 / "board.json").write_text(json.dumps({"id": "rb-answered", "status": "current"}), encoding="utf-8")
            (rb1 / "feedback-rb-answered.json").write_text(json.dumps({
                "status": "looks_good",
                "history": [{"at": "2026-11-17T05:00:00Z", "decision": "looks_good", "comment": "Crisp tiles"}],
            }), encoding="utf-8")

            cmd_log = root / "z3ed.log"
            stub = self._make_stub_z3ed(root, cmd_log)

            # Audit + taste check
            res_audit = subprocess.run(
                [sys.executable, str(SCRIPT), "--project", str(proj / "project.yaze"), "--audit", "--extract-taste", "--json"],
                capture_output=True, text=True, check=True,
            )
            payload = json.loads(res_audit.stdout)
            audit = payload["audit"]
            self.assertEqual(audit["total"], 4)
            self.assertEqual(audit["waiting"], 4)
            self.assertEqual(audit["same_base_cand_ids"], ["ow-map-030", "live-rom-refused"])
            self.assertEqual(audit["current_answered_boards"]["looks_good"], ["rb-answered"])
            self.assertEqual(payload["taste"]["tag_counts"]["clean-seam"], 1)
            self.assertEqual(payload["taste"]["decision_counts"]["board:looks_good"], 1)

            # Dry-run render
            res_dry = subprocess.run(
                [
                    sys.executable, str(SCRIPT),
                    "--project", str(proj / "project.yaze"),
                    "--render-missing-previews",
                    "--z3ed", str(stub),
                    "--dry-run", "--json",
                ],
                capture_output=True, text=True, check=True,
            )
            dry_render = json.loads(res_dry.stdout)["render"]
            self.assertEqual([x["id"] for x in dry_render["planned"]], ["d4-room-026", "ow-map-030"])
            self.assertFalse(cmd_log.exists())

            # Real render
            res_real = subprocess.run(
                [
                    sys.executable, str(SCRIPT),
                    "--project", str(proj / "project.yaze"),
                    "--render-missing-previews",
                    "--z3ed", str(stub),
                    "--json",
                ],
                capture_output=True, text=True, check=True,
            )
            real_render = json.loads(res_real.stdout)["render"]
            self.assertEqual(len(real_render["rendered"]), 2)
            self.assertEqual(len(real_render["errors"]), 0)
            skipped_reasons = {s["id"]: s["reason"] for s in real_render["skipped"]}
            self.assertIn("live-rom-refused", skipped_reasons)
            self.assertIn("priv-unparseable", skipped_reasons)

            sidecar_a = json.loads((props / "previews" / f"{rev_a}.json").read_text(encoding="utf-8"))
            self.assertEqual(sidecar_a["schema"], "yaze.proposal-preview.v1")
            self.assertEqual(len(sidecar_a["images"]), 2)
            for img in sidecar_a["images"]:
                self.assertTrue((props / "previews" / img["file"]).is_file())

            sidecar_b = json.loads((props / "previews" / f"{rev_b}.json").read_text(encoding="utf-8"))
            self.assertEqual(len(sidecar_b["images"]), 1)

            invocations = cmd_log.read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(invocations), 3)  # baseline+cand for d4-room-026, cand only for ow-map-030
            self.assertNotIn("--project-context=", invocations[0])
            self.assertIn(f"--project-context={pkt_a / 'Draft.yazeproj' / 'project.yaze'}", invocations[1])
            self.assertIn("--graphics-entrance=0x5B", invocations[1])
            self.assertIn(f"--project-context={pkt_b / 'Draft.yazeproj' / 'project.yaze'}", invocations[2])

    def test_check_admission_enforces_live_base_distinct_cand_and_preview(self):
        with tempfile.TemporaryDirectory() as root_str:
            root = Path(root_str)
            proj = root / "Oracle.yazeproj"
            ws = proj / ".workspace"
            props = ws / "proposals"
            media = props / "previews" / "media"
            media.mkdir(parents=True)
            (proj / "project.yaze").write_text("[project]\nname=Oracle\n", encoding="utf-8")
            (proj / "rom").write_bytes(b"LIVE-ROM")
            live_sha = hashlib.sha256(b"LIVE-ROM").hexdigest()
            cand_sha = hashlib.sha256(b"CAND-ROM").hexdigest()
            png_sha = hashlib.sha256(b"PNG").hexdigest()
            (media / f"{png_sha}.png").write_bytes(b"PNG")
            rev_ok = hashlib.sha256(b"rev-ok").hexdigest()
            (props / "previews" / f"{rev_ok}.json").write_text(json.dumps({
                "schema": "yaze.proposal-preview.v1",
                "revision_sha256": rev_ok,
                "images": [{"file": f"media/{png_sha}.png", "sha256": png_sha}],
            }), encoding="utf-8")

            (props / "proposal-queue.json").write_text(json.dumps({
                "entries": [
                    {
                        "id": "good-entry",
                        "state": "queued",
                        "revision_sha256": rev_ok,
                        "baseline_sha256": live_sha,
                        "candidate_sha256": cand_sha,
                    },
                    {
                        "id": "bad-same-bc",
                        "state": "queued",
                        "revision_sha256": rev_ok,
                        "baseline_sha256": live_sha,
                        "candidate_sha256": live_sha,
                    },
                    {
                        "id": "bad-stale",
                        "state": "queued",
                        "revision_sha256": rev_ok,
                        "baseline_sha256": "0" * 64,
                        "candidate_sha256": cand_sha,
                    },
                ],
            }), encoding="utf-8")

            ok_res = subprocess.run(
                [sys.executable, str(SCRIPT), "--project", str(proj / "project.yaze"), "--check-admission", "good-entry", "--json"],
                capture_output=True, text=True,
            )
            self.assertEqual(ok_res.returncode, 0, ok_res.stdout + ok_res.stderr)
            self.assertTrue(json.loads(ok_res.stdout)["admission"]["ok"])

            bad_res = subprocess.run(
                [sys.executable, str(SCRIPT), "--project", str(proj / "project.yaze"), "--check-admission", "--json"],
                capture_output=True, text=True,
            )
            self.assertEqual(bad_res.returncode, 1)
            rej = {r["id"]: r["reasons"] for r in json.loads(bad_res.stdout)["admission"]["rejected"]}
            self.assertIn("bad-same-bc", rej)
            self.assertIn("bad-stale", rej)

            sketch_res = subprocess.run(
                [sys.executable, str(SCRIPT), "--project", str(proj / "project.yaze"), "--check-admission", "bad-same-bc", "--allow-blank-sketchpad", "--json"],
                capture_output=True, text=True,
            )
            self.assertEqual(sketch_res.returncode, 0)


if __name__ == "__main__":
    unittest.main()

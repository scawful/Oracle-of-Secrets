from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Scripts" / "QA"))
from campaign_consult import main, render
from campaign_report import STATE_FIELDS


class CampaignConsultTest(unittest.TestCase):
    def make_receipt(self, folder, mode="informed_control"):
        state = dict.fromkeys(STATE_FIELDS, 0)
        state.update(module=9, area=0x23, x=1560, y=2849)
        captures = []
        for index in range(8):
            image = f"frame-{index}.png"
            (folder / image).write_bytes(b"\x89PNG\r\n\x1a\n")
            captures.append({"image": image, "frame": index * 8, "state": state})
        steps = [{"step": index, "action": "left", "cue": "", "expectation": "",
                  "input": {"button": "left", "hold_frames": 6, "release_frames": 2},
                  "before": before, "after": after}
                 for index, (before, after) in enumerate(zip(captures, captures[1:]), 1)]
        receipt = folder / "fixture.json"
        receipt.write_text(json.dumps({"schema": "oracle.campaign-play.v1", "status": "complete",
                                      "mode": mode, "rom": {"source": "/fixture.sfc",
                                                           "bytes": 1, "sha256": "0" * 64},
                                      "start": {"kind": "cold_boot_blank_sram", "warmup_frames": 0},
                                      "limits": {}, "frames_run": 56, "stop_reason": "decision_limit",
                                      "steps": steps, "decision_count": len(steps), "initial": captures[0]}))
        return receipt

    def test_local_informed_packet_bounds_controls_and_links(self):
        with TemporaryDirectory() as directory:
            folder = Path(directory)
            receipt = self.make_receipt(folder)
            request = render(receipt, folder=folder, stake="Reach Farore",
                             question="Which route?", trigger="repeated_failure")
            self.assertEqual(request.count(" held 6 frames"), 6)
            self.assertEqual(request.count(".png)"), 2)
            self.assertIn("Wayward Village", request)
            self.assertIn("frame-7.png", request)
            self.assertIn("decision\\_limit", request)

    def test_blind_receipt_rejected(self):
        with TemporaryDirectory() as directory:
            folder = Path(directory)
            receipt = self.make_receipt(folder, "model_control")
            with self.assertRaisesRegex(ValueError, "require informed_control"):
                render(receipt, folder=folder, stake="Reach Farore",
                       question="Which route?", trigger="beat_start")
            self.assertFalse((folder / "campaign-consult.md").exists())

    def test_cli_preserves_an_existing_operator_packet(self):
        with TemporaryDirectory() as directory:
            folder = Path(directory)
            receipt = self.make_receipt(folder)
            args = [str(receipt), "--inbox", str(folder), "--trigger", "beat_start",
                    "--stake", "Reach Farore", "--question", "Which route?"]
            with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                self.assertEqual(main(args), 0)
                output = folder / "campaign-consult.md"
                first = output.read_bytes()
                with self.assertRaises(SystemExit) as raised:
                    main(args)
                self.assertEqual(raised.exception.code, 1)
                self.assertEqual(output.read_bytes(), first)


if __name__ == "__main__":
    unittest.main()

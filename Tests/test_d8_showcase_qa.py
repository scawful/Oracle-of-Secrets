"""D8 video evidence tests, independent of the compiled boss suite."""
import sys
import subprocess
import unittest
from unittest.mock import patch
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Scripts/QA"))
from d8_full_showcase_driver import (
    is_high_mother_hit,
    match_sky_beam_impact,
    measure_sky_beam_flashes,
    select_r6b_skybeam_hit_panels,
)


class TestShowcaseQA(unittest.TestCase):
    def test_hit_matches_only_its_owner(self) -> None:
        # Positive: struck owner matches only its own Manta state/puff/flash transitions
        self.assertTrue(
            match_sky_beam_impact(
                0, prev_pm0=7, prev_pm1=7, prev_st0=0, prev_st1=0, prev_flash0=0, prev_flash1=0,
                m={"pm0": 7, "pm1": 7, "st0": 2, "st1": 0, "flash0": 20, "flash1": 0},
            )
        )
        self.assertTrue(
            match_sky_beam_impact(
                1, prev_pm0=7, prev_pm1=7, prev_st0=0, prev_st1=0, prev_flash0=0, prev_flash1=0,
                m={"pm0": 7, "pm1": 3, "st0": 0, "st1": 0, "flash0": 0, "flash1": 0},
            )
        )
        # Negative controls: cross-Manta state change must NOT match fired slot owner
        self.assertFalse(
            match_sky_beam_impact(
                0, prev_pm0=7, prev_pm1=7, prev_st0=0, prev_st1=0, prev_flash0=0, prev_flash1=0,
                m={"pm0": 7, "pm1": 3, "st0": 0, "st1": 2, "flash0": 0, "flash1": 20},
            )
        )
        self.assertFalse(
            match_sky_beam_impact(
                1, prev_pm0=7, prev_pm1=7, prev_st0=0, prev_st1=0, prev_flash0=0, prev_flash1=0,
                m={"pm0": 3, "pm1": 7, "st0": 2, "st1": 0, "flash0": 20, "flash1": 0},
            )
        )

    def test_high_requires_mother_in_high_stance_at_impact(self):
        self.assertTrue(is_high_mother_hit("boss_aggro_mother", 0, 1))
        for phase, owner, stance in [("boss_aggro_mother", 0, 0), ("boss_aggro_mother", 1, 1),
                                     ("boss_calm_phase", 0, 1)]:
            self.assertFalse(is_high_mother_hit(phase, owner, stance))

    def test_hit_panels_require_observed_flash_for_same_impact(self):
        gale = {"vf": 2624, "owner": 1, "phase": "boss_calm_phase", "flash_vf": 2626}
        mother = {"vf": 5776, "owner": 0, "phase": "boss_aggro_mother", "stance": 1, "art_vf": 5777}
        audit = {"sky_beam_high_mother_hit_vfs": [5776], "sky_beam_hit_vfs": [2624, 5776],
                 "sky_beam_hit_events": [gale, mother]}
        self.assertEqual(select_r6b_skybeam_hit_panels(audit), [("M3: Hit State", 5776)])
        mother["flash_vf"] = 5778
        self.assertEqual(select_r6b_skybeam_hit_panels(audit),
                         [("M3: Hit State", 5776), ("M3: Hit Flash", 5778)])
        mother["stance"] = 0  # Older reports could mark a LOW hit as HIGH.
        self.assertEqual(select_r6b_skybeam_hit_panels(audit)[0], ("M3: Hit State", 2624))
        self.assertEqual(select_r6b_skybeam_hit_panels({"sky_beam_ray_vfs": [3315]}), [])

    def test_flash_requires_body_pixels_and_an_unarmored_live_timer(self):
        from PIL import Image

        normal = Image.new("RGB", (256, 224))
        flash = normal.copy()
        flash.paste((255, 255, 214), (50, 50, 56, 55))
        flash.paste((255, 255, 239), (56, 50, 62, 55))
        frames = (normal, normal, flash)
        decoded = subprocess.CompletedProcess([], 0, stdout=b"".join(im.tobytes() for im in frames))
        event = {"vf": 42, "phase": "boss_aggro_mother", "owner": 0}
        wr = {"manta_flash0": 20, "manta_pm0": 0, "manta_mx": 60, "manta_my": 64,
              "cam_x": 0, "cam_y": 0, "manta_stance": 1}
        rows = [{"video_frame": 42 + i, "phase": event["phase"], "wram": dict(wr)} for i in range(3)]
        with patch("d8_full_showcase_driver.subprocess.run", return_value=decoded):
            measure_sky_beam_flashes(Path("fixture.avi"), [event], rows)
            self.assertEqual(event["flash_vf"], 44)
            rows[2]["wram"]["manta_mx"] = 200  # Same colors elsewhere in the scene.
            measure_sky_beam_flashes(Path("fixture.avi"), [event], rows)
            self.assertIsNone(event["flash_vf"])
            rows[2]["wram"]["manta_mx"] = 60
            rows[2]["wram"]["manta_flash0"] = 0
            measure_sky_beam_flashes(Path("fixture.avi"), [event], rows)
            self.assertIsNone(event["flash_vf"])
            rows[0]["wram"]["manta_pm0"] = 3
            measure_sky_beam_flashes(Path("fixture.avi"), [event], rows)
            self.assertIsNone(event["flash_vf"])

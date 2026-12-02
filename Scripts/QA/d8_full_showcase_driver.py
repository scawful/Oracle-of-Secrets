#!/usr/bin/env python3
"""End-to-end D8 Fractured Spire walkup + Twin Cloud Mantas boss fight + ending showcase driver.

Runs inside an owned headless Mesen2-OOS session (invoke via
`Scripts/Agents/native_session.py run --lane mesen ...`) and produces:
  1. Smooth watchable 3x nearest-neighbor 768x672 @ 60fps AAC MP4 video
     (native Mesen 256x224 ZMBV AVI + 48kHz stereo WAV muxed via ffmpeg).
  2. SNES CPU profile (`cpu_profile.json` + `cpu_profile.md`): NMI lag frames &
     streaks, BossKit load/scanline peaks, and MLB-symbolized PC hotspots.
  3. Video pixel-inspection debugging report (`pixel_audit.json`, `pixel_audit.md`,
     `milestone_contact_sheet.png`, and annotated `anomaly_contact_sheet_*.png`)
     joined frame-accurately with OAM + WRAM + Farore + Boss telemetry.
  4. Milestone screenshots covering:
     - Walkup Farore 4-direction multi-pose follower + 16x16 ground shadow
     - Playable Farore L-swap -> natural sprite conversion + grounded plate sitting
     - $A6 summit walkup -> open-sky pit plunge -> $96 Manta intro cinematic
     - Twin Cloud Mantas fight: Gust Jar 4-dir puffs/minis, Mirror Shield orb &
       Eclipse Beam reflections, Roc's Cape glides over Gale & drifting Cloud Pad,
       Gale solo storm, Aggro Mother LOW gold + HIGH crimson flare + stagger crash
     - Full ending: Sanctuary Cloud, Heart Container, 8th Essence Ring Ceremony,
       Lyra Sea OW $A4 King of Red Lions catch + Loomi flying Farore down.

Always cleans up its private Mesen2 `profile/` directory after the run.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import shutil
import sys
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any

sys.dont_write_bytecode = True

REPO = Path(__file__).resolve().parents[2]
AGENTS_DIR = REPO / "Scripts" / "Agents"
QA_DIR = REPO / "Scripts" / "QA"
NATIVE_DIR = REPO / "Tests" / "native"
CLIENT_DIR = REPO / "Scripts" / "Mesen2"

if not os.environ.get("MESEN2_OOS_ROOT") and not (REPO.parent / "mesen2-oos").is_dir():
    os.environ["MESEN2_OOS_ROOT"] = str(Path.home() / "src/hobby/mesen2-oos")
for _p in (AGENTS_DIR, QA_DIR, NATIVE_DIR, CLIENT_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from scene_director import runner as sd_runner  # noqa: E402
import cpu_profiler as qa_cpu  # noqa: E402
import item_actions as qa_items  # noqa: E402
import video_pixel_inspector as qa_pix  # noqa: E402

DEFAULT_SEED_SRM = (
    Path.home()
    / ".context/projects/oracle-of-secrets/scratchpad/headless_runs"
    / "kd_live_recode_20261128_v6/inputs/oos168x.srm"
)

# WRAM constants
ADDR_MODULE = 0x7E0010
ADDR_SUB = 0x7E0011
ADDR_BRIGHT = 0x7E0013
ADDR_INDOORS = 0x7E001B
ADDR_LINK_Y = 0x7E0020
ADDR_LINK_X = 0x7E0022
ADDR_LINK_Z = 0x7E0024
ADDR_LINK_DIR = 0x7E002F
ADDR_LINK_STATE = 0x7E005D
ADDR_LINK_PIT = 0x7E005B
ADDR_AREA = 0x7E008A
ADDR_ROOM = 0x7E00A0
ADDR_CAM_X = 0x7E00E2
ADDR_CAM_Y = 0x7E00E8
ADDR_EQUIPPED_Y = 0x7E0202
ADDR_MENU_Y = 0x7E02B7
ADDR_CURRENT_MASK = 0x7E02B2
ADDR_GUST_STATE = 0x7E0273
ADDR_SHUTTER = 0x7E0468
ADDR_FLOOR_BANNER = 0x7E04A0
ADDR_SWITCH_FLAG = 0x7E0642
ADDR_BGSET1 = 0x7E0AA1
ADDR_IRQ_THREAD = 0x7E012A
ADDR_INT_SUBSUB = 0x7E0200
ADDR_POLY_1F00 = 0x7E1F00
ADDR_POLY_1F0C = 0x7E1F0C
ADDR_HUD_CACHE_CUR_HP = 0x7EC9C2
ADDR_HUD_CACHE_KEYS = 0x7EC9CB
ADDR_SRAM_MAX_HP = 0x7EF36C
ADDR_SRAM_CUR_HP = 0x7EF36D

ADDR_SPR_YL = 0x7E0D00
ADDR_SPR_XL = 0x7E0D10
ADDR_SPR_YH = 0x7E0D20
ADDR_SPR_XH = 0x7E0D30
ADDR_SPR_MISC_B = 0x7E0DB0
ADDR_SPR_STATE = 0x7E0DD0
ADDR_SPR_TYPE = 0x7E0E20
ADDR_SPR_SUBTYPE = 0x7E0E30
ADDR_SPR_HEIGHT = 0x7E0F70

ADDR_D8_HOLD_ACTIVE = 0x7F5F92
ADDR_RING_PHASE = 0x7F5F97
ADDR_RING_TIMER = 0x7F5F98
ADDR_ELEV_FLAGS = 0x7F5FB3
ADDR_ARRIVE_BASE = 0x7F5FBB
ADDR_KORL_MOUNTED = 0x7FF3D4
ADDR_MIRROR_LIGHT_MODE = 0x7ECFCF
ADDR_MIRROR_LIGHT_NMI = 0x7ECFDA
ADDR_MANTA_BASE = 0x7ED400
ADDR_MANTA_LEN = 0x100
ADDR_D8FX_GALE_PAL_STATE = 0x7FA1B0
ADDR_CGRAM_BG2_R5_LIVE = 0x7EC5A0
ADDR_CGRAM_OBJ_LIVE = 0x7EC600
EXPECTED_SP4_CF = ["$3B53", "$14A5", "$1F5F", "$1237"]

DIR_TO_BUTTON = {0: "Up", 2: "Down", 4: "Left", 6: "Right"}
BUTTON_TO_DIR = {"Up": 0, "Down": 2, "Left": 4, "Right": 6}


def log(msg: str) -> None:
    print(f"[d8-showcase] {msg}", file=sys.stderr, flush=True)


def _u16(buf: bytes, off: int) -> int:
    return buf[off] | (buf[off + 1] << 8)


def _s8(val: int) -> int:
    return val - 256 if val >= 128 else val


def read_manta_state(session: sd_runner.SceneSession) -> dict[str, Any]:
    """Read the entire $7ED400..$7ED4FF Twin Cloud Mantas block in one socket call."""
    b = session.block(ADDR_MANTA_BASE, ADDR_MANTA_LEN)
    orbs = []
    for i in range(3):
        st = b[0x3E + i]
        orbs.append({
            "slot": i,
            "state": st,
            "owner": b[0x41 + i],
            "x": _u16(b, 0x44 + i * 2),
            "y": _u16(b, 0x4A + i * 2),
            "vx": _s8(b[0x50 + i]),
            "vy": _s8(b[0x53 + i]),
        })
    minis = []
    for i in range(2):
        minis.append({
            "slot": i,
            "state": b[0x90 + i],
            "timer": b[0x92 + i],
            "x": _u16(b, 0x9E + i * 2),
            "y": _u16(b, 0xA2 + i * 2),
        })
    puffs = []
    for i in range(6):
        puffs.append({
            "slot": i,
            "owner": 0 if i < 3 else 1,
            "bit": 1 << (i if i < 3 else i - 3),
            "mode": b[0x20 + i],
            "x": _u16(b, 0x26 + i * 2),
            "y": _u16(b, 0x32 + i * 2),
        })
    return {
        "origin_x": _u16(b, 0x00),
        "origin_y": _u16(b, 0x02),
        "blow_timer": b[0x04],
        "phase2": b[0x05],
        "sanctuary": b[0x06],
        "mx": _u16(b, 0x08),
        "gx": _u16(b, 0x0A),
        "my": _u16(b, 0x0C),
        "gy": _u16(b, 0x0E),
        "st0": b[0x10],
        "st1": b[0x11],
        "hp0": b[0x12],
        "hp1": b[0x13],
        "pm0": b[0x14],
        "pm1": b[0x15],
        "flash0": b[0x1A],
        "flash1": b[0x1B],
        "orbs": orbs,
        "minis": minis,
        "puffs": puffs,
        "draft0": b[0x56],
        "draft1": b[0x57],
        "ride": b[0x89],
        "loomi_drop_tmr": b[0x8B],
        "pad_x": _u16(b, 0x8C),
        "pad_y": _u16(b, 0x8E),
        "fell": b[0xA8],
        "bolt_tmr": b[0xAE],
        "bolt_cool": b[0xAF],
        "vortex_tmr": b[0xB5],
        "vortex_cool": b[0xB6],
        "vortex_dir": _s8(b[0xB7]),
        "ecl_tmr": b[0xB8],
        "ecl_cool": b[0xB9],
        "ecl_x": _u16(b, 0xBA),
        "ecl_flags": b[0xBC],
        "mpat": b[0xC3],
        "pad_state": b[0xD1],
        "air_from": b[0xD5],
        "intro_step": b[0xD6],
        "dive_t": b[0xD8],
        "tink_tmr": b[0xDF],
        "ecl_mode": b[0xE4],
        "light_caster": b[0xEA],
        "shield_abs": b[0xEB],
        "shield_chg": b[0xEC],
        "shield_dir": b[0xED],
        "shield_tgt": b[0xEE],
        "gale_flip": b[0xF2],
        "withdraw": b[0xF5],
        "stance": b[0xF6],
        "stance_tmr": _u16(b, 0xF7),
        "stance_pal": b[0xF9],
        "breather": b[0xFC],
        "bank_slide": b[0xFD],
        "bank_throw": b[0xFE],
        "aggro_sep": b[0xFF],
    }


def read_arrive_state(session: sd_runner.SceneSession) -> dict[str, int]:
    """Read the 7-byte SkyD8 OW $A4 arrival choreography WRAM block ($7F5FBB..$7F5FC1)."""
    b = session.block(ADDR_ARRIVE_BASE, 7)
    boat_off = _u16(b, 3)
    if boat_off >= 0x8000:
        boat_off -= 0x10000
    return {
        "stage": b[0],
        "tmr": b[1],
        "link_drop_y": b[2],
        "boat_off_x": boat_off,
        "farore_off_y": b[5],
        "farore_sway": b[6],
    }


def read_obj_pal_cf(session: sd_runner.SceneSession) -> dict[str, list[str]]:
    """Read live CGRAM shadow OBJ SP-0 C..F ($7EC618..$7EC61F) & SP-4 C..F ($7EC698..$7EC69F)."""
    b = session.block(ADDR_CGRAM_OBJ_LIVE, 0xA0)
    sp0 = [f"${_u16(b, 0x18 + i * 2):04X}" for i in range(4)]
    sp3 = [f"${_u16(b, 0x60 + i * 2):04X}" for i in range(16)]
    sp4 = [f"${_u16(b, 0x98 + i * 2):04X}" for i in range(4)]
    return {"sp0_c_f": sp0, "sp3_2_11": sp3[2:12], "sp4_c_f": sp4}


def read_bg2_row5_pal(session: sd_runner.SceneSession) -> list[str]:
    """Read live CGRAM shadow BG2 Row 5 ($7EC5A0..$7EC5BF, 16 BGR555 words)."""
    b = session.block(ADDR_CGRAM_BG2_R5_LIVE, 32)
    return [f"${_u16(b, i * 2):04X}" for i in range(16)]


def read_farore_sprite(session: sd_runner.SceneSession) -> dict[str, int] | None:
    """Locate active D8 Farore companion sprite (type $73, subtype $D8, state $09, misc_b=1) in 1 READBLOCK."""
    # $7E0D00..$7E0F80 covers YL(+00), XL(+10), YH(+20), XH(+30), MiscB(+B0), State(+D0), Type(+120), Subtype(+130), Height(+270)
    buf = session.block(ADDR_SPR_YL, 0x280)
    for i in range(16):
        if buf[0xD0 + i] == 0x09 and buf[0x120 + i] == 0x73 and buf[0x130 + i] == 0xD8 and buf[0xB0 + i] == 1:
            return {
                "slot": i,
                "x": buf[0x10 + i] | (buf[0x30 + i] << 8),
                "y": buf[0x00 + i] | (buf[0x20 + i] << 8),
                "z": buf[0x270 + i],
            }
    return None


class ShowcaseContext:
    """Wraps SceneSession with dynamic Farore/Boss telemetry, milestones, and HP guard."""

    def __init__(
        self,
        session: sd_runner.SceneSession,
        telemetry: qa_pix.TelemetryRecorder,
        inspector: qa_pix.VideoPixelInspector,
        *,
        oam_monitor: qa_items.OamMonitor | None = None,
        telemetry_every: int = 4,
    ) -> None:
        self.s = session
        self.telemetry = telemetry
        self.inspector = inspector
        self.oam_monitor = oam_monitor
        self.telemetry_every = max(1, int(telemetry_every))
        self.tick_count = 0
        self.milestones: list[dict[str, Any]] = []
        self.hp_refills = 0
        self.bgset1_baseline: int | None = None
        self.bgset1_drift_events: list[dict[str, Any]] = []
        self.room96_floor_banner_events: list[dict[str, Any]] = []
        self.room96_intro_holewarp_banner_events: list[dict[str, Any]] = []
        self.action_log: list[dict[str, Any]] = []
        self.keep_alive = False
        # Round-4 & Round-5 Boss Feel & Visual FX event log
        self._prev_fell = 0
        self._prev_hp0 = 5
        self._prev_hp1 = 5
        self._prev_pm0 = 7
        self._prev_pm1 = 7
        self._prev_st0 = 0
        self._prev_ecl_tmr = 0
        self._prev_orb_states = [0, 0, 0]
        self._prev_puff_modes = [0, 0, 0, 0, 0, 0]
        self._prev_flash0 = 0
        self._prev_flash1 = 0
        self._prev_iframes = 0
        self._prev_bank_slide = 0
        self._prev_bank_throw = 0
        self._prev_ride = 0
        self._prev_shield_chg = 0
        self.v4_events: dict[str, Any] = {
            "combat_pit_falls": [],
            "combat_damage_spikes": [],
            "combat_ticks_total": 0,
            "combat_ride0_ticks": 0,
            "mother_flash_events": 0,
            "gale_flash_events": 0,
            "mother_flash_on_vfs": [],
            "mother_flash_off_vfs": [],
            "gale_flash_on_vfs": [],
            "gale_flash_off_vfs": [],
            "mother_pal_normal": None,
            "mother_pal_flash": None,
            "gale_pal_normal": None,
            "gale_pal_flash": None,
            "sp4_mutations": [],
            "stagger_mother_vfs": [],
            "stagger_gale_vfs": [],
            "withdraw_cue_vfs": [],
            "tink_vfs": [],
            "shield_chg_vfs": [],
            "eclipse_tell_vfs": [],
            "storm_bolt_warn_vfs": [],
            "storm_lightning_peak_vfs": [],
            "gale_dive_tell_vfs": [],
            "vortex_tell_vfs": [],
            "stance_windup_vfs": [],
            "gale_death_vf": None,
            "gale_death_link_ride": None,
            "mother_finale_start_vf": None,
            "mother_finale_samples": [],
        }
        self.v5_audit: dict[str, Any] = {
            "mother_puff_max_dist_from_eye": 0.0,
            "mother_puff_samples": 0,
            "gale_puff_max_dist_from_core": 0.0,
            "gale_puff_samples": 0,
            "armored_puff_pop_vfs": [],
            "mother_mouth_blasts_while_riding_mother": 0,
            "mother_mouth_blast_violations": [],
            "solo_aggro_casts": [],
            "solo_aggro_min_dist_on_cast": None,
            "solo_aggro_min_pad_dist_on_cast": None,
            "solo_aggro_high_cast_rel_y_range": None,
            "solo_aggro_high_cast_vfs": [],
            "solo_aggro_pad_reflect_vfs": [],
            "solo_aggro_pad_reflect_count": 0,
            "mother_flash_while_armored": 0,
            "mother_wram_flash_armored_arm_events": 0,
            "gale_flash_while_armored": 0,
            "gale_wram_flash_armored_arm_events": 0,
            "mother_flash_bare": 0,
            "gale_flash_bare": 0,
            "sp4_untouched": True,
            "gale_bank_slide_events": 0,
            "gale_bank_slide_vfs": [],
            "gale_bank_escape_vfs": [],
            "gale_bank_throw_events": 0,
            "gale_bank_throw_vfs": [],
            "mother_surge_slide_events": 0,
            "mother_surge_slide_vfs": [],
            "mother_surge_throw_events": 0,
            "mother_surge_throw_vfs": [],
            "gale_to_pad_glide_vfs": [],
            "gale_to_pad_land_vfs": [],
        }

    def _video_frame(self) -> int | None:
        rec = self.s.recorder
        if rec is None:
            return None
        start_f = rec.report.get("start_frame")
        if getattr(rec, "avi", None) is not None and start_f is not None and self.s.frame_count is not None:
            return max(0, int(self.s.frame_count) - int(start_f) - 1)
        return max(0, int(rec.count) - 1)

    def _build_targets_and_wram(self) -> tuple[list[dict[str, Any]] | None, list[dict[str, Any]] | None, dict[str, Any]]:
        room = self.s.last["room"]
        indoors = self.s.last["indoors"]
        mod = self.s.last["module"]
        sub = self.s.last["submodule"]
        npc_targets: list[dict[str, Any]] | None = None
        boss_targets: list[dict[str, Any]] | None = None
        extra_wram: dict[str, Any] = {
            "allow_hdma_column": False,
            "hud_height": 36,
        }
        if indoors and mod == 7 and sub == 0:
            if room in (0x0090, 0x0091, 0x00A6) and self.s.last["submodule"] == 0:
                far = read_farore_sprite(self.s)
                if far is not None and self.s.r8(ADDR_CURRENT_MASK) == 0:
                    cam_x = self.s.b.read_memory16(ADDR_CAM_X) & 0xFFFF
                    cam_y = self.s.b.read_memory16(ADDR_CAM_Y) & 0xFFFF
                    fx_scr = far["x"] - cam_x
                    fy_scr = far["y"] - cam_y
                    if 8 <= fx_scr <= 232 and 36 <= fy_scr <= 200:
                        npc_targets = [{
                            "name": "Farore",
                            "x": far["x"],
                            "y": far["y"],
                            "w": 16,
                            "h": 24,
                            "z": far["z"],
                            "expect_grounded": True,
                            "require_shadow": True,
                        }]
            elif room == 0x0096:
                m = read_manta_state(self.s)
                vf = self._video_frame()
                nmi_ctr = self.s.last.get("nmi", 0)
                extra_wram["allow_hdma_column"] = bool(m["ecl_tmr"] > 0)
                extra_wram["manta_hp0"] = m["hp0"]
                extra_wram["manta_hp1"] = m["hp1"]
                extra_wram["manta_st0"] = m["st0"]
                extra_wram["manta_st1"] = m["st1"]
                extra_wram["manta_pm0"] = m["pm0"]
                extra_wram["manta_pm1"] = m["pm1"]
                extra_wram["manta_flash0"] = m["flash0"]
                extra_wram["manta_flash1"] = m["flash1"]
                extra_wram["manta_blow_timer"] = m["blow_timer"]
                extra_wram["manta_sanctuary"] = m["sanctuary"]
                extra_wram["manta_fell"] = m["fell"]
                extra_wram["manta_ride"] = m["ride"]
                extra_wram["manta_stance"] = m["stance"]
                extra_wram["manta_withdraw"] = m["withdraw"]
                extra_wram["manta_ecl_tmr"] = m["ecl_tmr"]
                extra_wram["manta_bolt_tmr"] = m["bolt_tmr"]
                extra_wram["manta_vortex_tmr"] = m["vortex_tmr"]
                extra_wram["manta_dive_t"] = m["dive_t"]
                extra_wram["manta_tink_tmr"] = m["tink_tmr"]
                extra_wram["manta_shield_chg"] = m["shield_chg"]
                extra_wram["manta_breather"] = m["breather"]
                extra_wram["manta_mpat"] = m["mpat"]
                extra_wram["manta_bank_slide"] = m["bank_slide"]
                extra_wram["manta_bank_throw"] = m["bank_throw"]
                extra_wram["manta_aggro_sep"] = m["aggro_sep"]
                extra_wram["manta_mx"] = m["mx"]
                extra_wram["manta_my"] = m["my"]
                extra_wram["manta_gx"] = m["gx"]
                extra_wram["manta_gy"] = m["gy"]
                extra_wram["manta_pad_x"] = m["pad_x"]
                extra_wram["manta_pad_y"] = m["pad_y"]
                extra_wram["manta_pad_state"] = m["pad_state"]
                extra_wram["manta_origin_x"] = m["origin_x"]
                extra_wram["manta_origin_y"] = m["origin_y"]
                extra_wram["link_pit"] = self.s.last.get("pit", 0)
                # Track $7E0AA1 BGSET1 invariant and $7E04A0 floor-banner suppression in Room $96
                bgset1 = self.s.r8(ADDR_BGSET1)
                floor_banner = self.s.r8(ADDR_FLOOR_BANNER)
                extra_wram["floor_banner_04a0"] = floor_banner
                # Track Round-4 & Round-5 combat feel & FX events cleanly
                in_combat = self.s.phase in ("boss_calm_phase", "boss_storm_gale_solo", "boss_aggro_mother")
                ev = self.v4_events
                v5 = self.v5_audit
                if in_combat and vf is not None:
                    ev["combat_ticks_total"] += 1
                    if m["ride"] == 0:
                        ev["combat_ride0_ticks"] += 1
                    if m["fell"] != 0 and self._prev_fell == 0:
                        ev["combat_pit_falls"].append({"vf": vf, "emu": self.s.frame_count, "phase": self.s.phase})
                    self._prev_fell = m["fell"]
                    ifr = self.s.r8(0x7E031F)
                    if ifr > self._prev_iframes and ifr > 20:
                        ev["combat_damage_spikes"].append({"vf": vf, "phase": self.s.phase, "iframes": ifr})
                    self._prev_iframes = ifr

                    # Round-5: Weakspot puff clustering distances (steady-state orbiting mode==0, excluding 1f Gust release/recover snap-back)
                    if m["hp0"] > 0 and m["st0"] in (0, 1) and m["withdraw"] != 2 and m["mpat"] in (0, 1, 2) and m["pm0"] != 0:
                        for i in range(3):
                            p = m["puffs"][i]
                            if (m["pm0"] & p["bit"]) and p["mode"] == 0 and self._prev_puff_modes[i] == 0:
                                d = math.hypot(p["x"] - m["mx"], p["y"] - m["my"])
                                v5["mother_puff_samples"] += 1
                                if d > v5["mother_puff_max_dist_from_eye"]:
                                    v5["mother_puff_max_dist_from_eye"] = round(d, 2)
                    if m["hp1"] > 0 and m["st1"] in (0, 1) and m["pm1"] != 0:
                        for i in range(3, 6):
                            p = m["puffs"][i]
                            if (m["pm1"] & p["bit"]) and p["mode"] == 0 and self._prev_puff_modes[i] == 0:
                                d = math.hypot(p["x"] - m["gx"], p["y"] - m["gy"])
                                v5["gale_puff_samples"] += 1
                                if d > v5["gale_puff_max_dist_from_core"]:
                                    v5["gale_puff_max_dist_from_core"] = round(d, 2)
                    self._prev_puff_modes = [p["mode"] for p in m["puffs"]]
                    # Record armored puff pop moments (puff bit cleared while still >=1 puff or just cleared, with no flash)
                    if (
                        (m["pm0"] != self._prev_pm0 and (m["pm0"] & self._prev_pm0) == m["pm0"] and m["pm0"] != 0 and m["flash0"] == 0)
                        or (m["pm1"] != self._prev_pm1 and (m["pm1"] & self._prev_pm1) == m["pm1"] and m["pm1"] != 0 and m["flash1"] == 0)
                    ):
                        if len(v5["armored_puff_pop_vfs"]) < 16:
                            v5["armored_puff_pop_vfs"].append(vf)

                    # Round-5: Mother mouth blasts (Charge / Orb / Eclipse beam) while riding Mother + Solo Aggro cast distance
                    mother_charge_start = (self._prev_st0 != 1 and m["st0"] == 1)
                    mother_ecl_start = (self._prev_ecl_tmr == 0 and m["ecl_tmr"] > 0 and m["light_caster"] == 0)
                    mother_orb_start = any(
                        o["owner"] == 0 and o["state"] == 1 and self._prev_orb_states[o["slot"]] != 1
                        for o in m["orbs"]
                    )
                    if mother_charge_start or mother_ecl_start or mother_orb_start:
                        kind = "eclipse_beam" if mother_ecl_start else ("orb" if mother_orb_start else "charge")
                        if m["ride"] == 1:
                            v5["mother_mouth_blasts_while_riding_mother"] += 1
                            v5["mother_mouth_blast_violations"].append({
                                "vf": vf, "phase": self.s.phase, "kind": kind,
                                "st0": m["st0"], "ecl_tmr": m["ecl_tmr"],
                            })
                        if self.s.phase == "boss_aggro_mother" and m["hp1"] == 0 and m["withdraw"] == 3:
                            lx_c, ly_c = self.s.last["x"] + 8, self.s.last["y"] + 12
                            m_rel_y = m["my"] - m["origin_y"]
                            p_rel_y = m["pad_y"] - m["origin_y"]
                            d_pad = round(math.hypot(m["pad_x"] - m["mx"], (m["pad_y"] - 10) - m["my"]), 1)
                            d_link = round(math.hypot(lx_c - m["mx"], ly_c - m["my"]), 1)
                            v5["solo_aggro_casts"].append({
                                "vf": vf, "kind": kind, "stance": m["stance"],
                                "mother_rel_y": m_rel_y, "pad_rel_y": p_rel_y,
                                "dx_from_pad": abs(m["pad_x"] - m["mx"]),
                                "dy_from_pad": abs((m["pad_y"] - 10) - m["my"]),
                                "dist_from_pad": d_pad, "dist_from_link": d_link,
                                "link_ride": m["ride"],
                            })
                            if m["stance"] == 1 and len(v5["solo_aggro_high_cast_vfs"]) < 16:
                                v5["solo_aggro_high_cast_vfs"].append(vf)
                    # Track Solo Aggro reflects from Cloud Pad (Mirror Light absorb/fire or orb reflection on ride==3)
                    if self.s.phase == "boss_aggro_mother" and m["ride"] == 3:
                        orb_reflected_now = any(
                            o["state"] == 2 and self._prev_orb_states[o["slot"]] != 2
                            for o in m["orbs"]
                        )
                        shield_charged_now = (self._prev_shield_chg == 0 and m["shield_chg"] > 0)
                        if orb_reflected_now or shield_charged_now:
                            v5["solo_aggro_pad_reflect_count"] += 1
                            if len(v5["solo_aggro_pad_reflect_vfs"]) < 16:
                                v5["solo_aggro_pad_reflect_vfs"].append(vf)

                    # Round-5: Gale bank-toward-pad slide, throw-off & Mother HIGH surge tracking
                    bs = m["bank_slide"]
                    bt = m["bank_throw"]
                    bs_active = (bs & 0x3F) > 0
                    prev_bs_active = (self._prev_bank_slide & 0x3F) > 0
                    if bs_active:
                        if (bs & 0x40) == 0:
                            if not prev_bs_active or (self._prev_bank_slide & 0x40) != 0:
                                v5["gale_bank_slide_events"] += 1
                            if len(v5["gale_bank_slide_vfs"]) < 32:
                                v5["gale_bank_slide_vfs"].append(vf)
                        else:
                            if not prev_bs_active or (self._prev_bank_slide & 0x40) == 0:
                                v5["mother_surge_slide_events"] += 1
                            if len(v5["mother_surge_slide_vfs"]) < 32:
                                v5["mother_surge_slide_vfs"].append(vf)
                    bt_active = (bt & 0x7F) > 0
                    prev_bt_active = (self._prev_bank_throw & 0x7F) > 0
                    if bt_active and not prev_bt_active:
                        if self._prev_ride == 1 or (self._prev_bank_slide & 0x40) != 0:
                            v5["mother_surge_throw_events"] += 1
                            if len(v5["mother_surge_throw_vfs"]) < 16:
                                v5["mother_surge_throw_vfs"].append(vf)
                        else:
                            v5["gale_bank_throw_events"] += 1
                            if len(v5["gale_bank_throw_vfs"]) < 16:
                                v5["gale_bank_throw_vfs"].append(vf)
                    elif bt_active and len(v5["gale_bank_throw_vfs"]) < 24 and self.s.phase == "boss_storm_gale_solo":
                        v5["gale_bank_throw_vfs"].append(vf)

                    # Mother & Gale hit-flash events + CGRAM palette proof + STRICT R5 armor-gating audit
                    if m["pm0"] != 0 and m["blow_timer"] == 0 and m["stance_pal"] == 2:
                        v5["mother_flash_while_armored"] += 1
                    if m["flash0"] > 0:
                        if self._prev_flash0 == 0:
                            ev["mother_flash_events"] += 1
                            if m["pm0"] == 0:
                                v5["mother_flash_bare"] += 1
                            elif m["blow_timer"] == 0:
                                v5["mother_wram_flash_armored_arm_events"] += 1
                        if m["pm0"] == 0 and (nmi_ctr & 0x02) != 0:
                            if len(ev["mother_flash_on_vfs"]) < 24:
                                ev["mother_flash_on_vfs"].append(vf)
                            if ev["mother_pal_flash"] is None:
                                ev["mother_pal_flash"] = read_bg2_row5_pal(self.s)
                        elif m["pm0"] == 0 and len(ev["mother_flash_off_vfs"]) < 16:
                            ev["mother_flash_off_vfs"].append(vf)
                    elif m["hp0"] > 0 and m["withdraw"] != 2 and ev["mother_pal_normal"] is None:
                        ev["mother_pal_normal"] = read_bg2_row5_pal(self.s)
                    self._prev_flash0 = m["flash0"]

                    gale_pal_state = self.s.r8(ADDR_D8FX_GALE_PAL_STATE)
                    if m["pm1"] != 0 and m["hp1"] > 0 and gale_pal_state != 0:
                        v5["gale_flash_while_armored"] += 1
                    if m["flash1"] > 0:
                        if self._prev_flash1 == 0:
                            ev["gale_flash_events"] += 1
                            if m["pm1"] == 0:
                                v5["gale_flash_bare"] += 1
                            elif m["hp1"] > 0:
                                v5["gale_wram_flash_armored_arm_events"] += 1
                        if m["pm1"] == 0 and (nmi_ctr & 0x02) != 0:
                            if len(ev["gale_flash_on_vfs"]) < 24:
                                ev["gale_flash_on_vfs"].append(vf)
                            if ev["gale_pal_flash"] is None:
                                pals = read_obj_pal_cf(self.s)
                                ev["gale_pal_flash"] = pals["sp3_2_11"]
                                if pals["sp4_c_f"] != EXPECTED_SP4_CF:
                                    ev["sp4_mutations"].append({"vf": vf, "where": "gale_flash", "sp4": pals["sp4_c_f"]})
                        elif m["pm1"] == 0 and len(ev["gale_flash_off_vfs"]) < 16:
                            ev["gale_flash_off_vfs"].append(vf)
                    elif m["hp1"] > 0 and ev["gale_pal_normal"] is None:
                        pals = read_obj_pal_cf(self.s)
                        ev["gale_pal_normal"] = pals["sp3_2_11"]
                        if pals["sp4_c_f"] != EXPECTED_SP4_CF:
                            ev["sp4_mutations"].append({"vf": vf, "where": "gale_normal", "sp4": pals["sp4_c_f"]})
                    self._prev_flash1 = m["flash1"]

                    self._prev_pm0 = m["pm0"]
                    self._prev_pm1 = m["pm1"]
                    self._prev_st0 = m["st0"]
                    self._prev_ecl_tmr = m["ecl_tmr"]
                    self._prev_orb_states = [o["state"] for o in m["orbs"]]
                    self._prev_bank_slide = bs
                    self._prev_bank_throw = bt
                    self._prev_ride = m["ride"]
                    self._prev_shield_chg = m["shield_chg"]

                    # Target signifier & telegraph markers
                    if m["st0"] == 2 and len(ev["stagger_mother_vfs"]) < 32:
                        ev["stagger_mother_vfs"].append(vf)
                    if m["st1"] == 2 and len(ev["stagger_gale_vfs"]) < 32:
                        ev["stagger_gale_vfs"].append(vf)
                    if m["withdraw"] == 1 and len(ev["withdraw_cue_vfs"]) < 24:
                        ev["withdraw_cue_vfs"].append(vf)
                    if m["tink_tmr"] > 0 and len(ev["tink_vfs"]) < 16:
                        ev["tink_vfs"].append(vf)
                    if m["shield_chg"] > 0 and len(ev["shield_chg_vfs"]) < 24:
                        ev["shield_chg_vfs"].append(vf)
                    if 80 < m["ecl_tmr"] <= 120 and len(ev["eclipse_tell_vfs"]) < 24:
                        ev["eclipse_tell_vfs"].append(vf)
                    if 16 <= m["bolt_tmr"] <= 52 and len(ev["storm_bolt_warn_vfs"]) < 24:
                        ev["storm_bolt_warn_vfs"].append(vf)
                    if 1 <= m["bolt_tmr"] <= 6 and len(ev["storm_lightning_peak_vfs"]) < 16:
                        ev["storm_lightning_peak_vfs"].append(vf)
                    if m["dive_t"] > 24 and len(ev["gale_dive_tell_vfs"]) < 24:
                        ev["gale_dive_tell_vfs"].append(vf)
                    if m["vortex_tmr"] > 130 and len(ev["vortex_tell_vfs"]) < 16:
                        ev["vortex_tell_vfs"].append(vf)
                    if m["withdraw"] == 3 and 1 <= m["stance_tmr"] <= 20 and len(ev["stance_windup_vfs"]) < 24:
                        ev["stance_windup_vfs"].append(vf)
                    if self._prev_hp1 > 0 and m["hp1"] == 0 and ev["gale_death_vf"] is None:
                        ev["gale_death_vf"] = vf
                        ev["gale_death_link_ride"] = m["ride"]
                    if self._prev_hp0 > 0 and m["hp0"] == 0 and ev["mother_finale_start_vf"] is None:
                        ev["mother_finale_start_vf"] = vf
                    self._prev_hp0 = m["hp0"]
                    self._prev_hp1 = m["hp1"]

                if (in_combat or self.s.phase == "ending_sanctuary_and_essence") and vf is not None:
                    if m["hp0"] == 0 and (m["blow_timer"] > 0 or m["sanctuary"] != 0):
                        if ev["mother_finale_start_vf"] is None:
                            ev["mother_finale_start_vf"] = vf
                        if len(ev["mother_finale_samples"]) < 96:
                            ev["mother_finale_samples"].append({
                                "vf": vf,
                                "blow": m["blow_timer"],
                                "sanct": m["sanctuary"],
                            })
                if m["blow_timer"] == 0 and m["sanctuary"] == 0:
                    if floor_banner != 0:
                        ev = {
                            "emu_frame": self.s.frame_count,
                            "video_frame": self._video_frame(),
                            "phase": self.s.phase,
                            "floor_banner_04a0": floor_banner,
                            "pit": self.s.last["pit"],
                            "fell": m["fell"],
                        }
                        if self.s.phase == "boss_intro_cinematic":
                            self.room96_intro_holewarp_banner_events.append(ev)
                        else:
                            self.room96_floor_banner_events.append(ev)
                    if self.bgset1_baseline is None:
                        self.bgset1_baseline = bgset1
                    elif bgset1 != self.bgset1_baseline:
                        self.bgset1_drift_events.append({
                            "emu_frame": self.s.frame_count,
                            "video_frame": self._video_frame(),
                            "phase": self.s.phase,
                            "expected": self.bgset1_baseline,
                            "actual": bgset1,
                        })
                    targets: list[dict[str, Any]] = []
                    # Check Mother viewport containment only when actively on-stage
                    if (
                        m["hp0"] > 0
                        and m["st0"] != 5
                        and m["withdraw"] != 2
                        and m["mpat"] in (0, 1, 2)
                    ):
                        targets.append({
                            "name": "MotherManta",
                            "x": m["mx"] - 24,
                            "y": m["my"] - 14,
                            "w": 48,
                            "h": 28,
                        })
                    # Check Gale viewport containment only when actively on-stage & not diving off-edge
                    if m["hp1"] > 0 and m["st1"] not in (5, 6):
                        targets.append({
                            "name": "GaleManta",
                            "x": m["gx"] - 20,
                            "y": m["gy"] - 12,
                            "w": 40,
                            "h": 24,
                        })
                    if targets:
                        boss_targets = targets
        return npc_targets, boss_targets, extra_wram

    def sample_telemetry(self, *, label: str = "", force: bool = False) -> None:
        if self.s.recorder is None:
            return
        self.tick_count += 1
        if not force and self.tick_count > 1 and (self.tick_count - 1) % self.telemetry_every != 0:
            return
        npc_t, boss_t, extra_wram = self._build_targets_and_wram()
        row = self.telemetry.sample_session(
            self.s,
            video_frame=self._video_frame(),
            phase=self.s.phase,
            label=label,
            include_oam=True,
            include_cgram=False,
            npc_targets=npc_t,
            boss_targets=boss_t,
            extra_wram=extra_wram,
        )
        # Feed already-fetched OAM into OamMonitor in-memory (zero extra socket calls!)
        if self.oam_monitor is not None and row.get("oam_b64"):
            import base64
            oam_bytes = base64.b64decode(row["oam_b64"])
            wram = row.get("wram") or {}
            lsx = ((wram.get("link_x", 0) - wram.get("cam_x", 0)) & 0xFFFF)
            lsy = ((wram.get("link_y", 0) - wram.get("cam_y", 0)) & 0xFFFF)
            if lsx >= 0x8000:
                lsx -= 0x10000
            if lsy >= 0x8000:
                lsy -= 0x10000
            self.oam_monitor.check_oam(
                oam_bytes,
                label=label or self.s.phase,
                emu_frame=self.s.frame_count,
                room=wram.get("room"),
                module=wram.get("module"),
                link_screen_xy=(lsx, lsy),
                link_iframes=int(wram.get("link_iframes", 0) or 0),
                maingfx=wram.get("maingfx"),
                bgset1=wram.get("bgset1"),
                oam_region_b_cursor=wram.get("oam_region_b_cursor"),
                oam_region_c_cursor=wram.get("oam_region_c_cursor"),
            )

    def _fast_advance(self, button: str, count: int) -> dict[str, Any]:
        """Advance `count` emulated frames in one FRAME command (native AVI records all frames!)."""
        s = self.s
        self._owner_ticks = getattr(self, "_owner_ticks", 0) + 1
        if self._owner_ticks == 1 or self._owner_ticks % 80 == 0:
            s.check_owner()
        before = s.frame_count if s.frame_count is not None else sd_runner.native.number(s.b.get_rom_info()["frameCount"])
        last_btn = getattr(self, "_held_btn", None)
        if button != last_btn:
            s.input(button)
            self._held_btn = button
        sd_runner.require(s.b.send_command("FRAME", {"count": str(count)}).get("success"), "FRAME rejected")
        until = min(s.deadline, time.monotonic() + max(6.0, count * 0.25))
        while time.monotonic() < until:
            after = sd_runner.native.number(s.b.get_rom_info()["frameCount"])
            if after >= before + count:
                break
            time.sleep(0.005)
        else:
            raise RuntimeError(f"FRAME({count}) timeout at {before}")
        actual = after - before
        s.frame_count, s.last_advance = after, actual
        if s.recorder is not None:
            if s.recorder.first is None:
                s.recorder.first = after
            s.recorder.count += actual
        # Fast single-READBLOCK snap (only check HP every 4 ticks when keep_alive is on)
        low = s.block(0x7E0000, 0x100)
        s._last_low_wram = bytes(low)
        word = lambda o: low[o] | (low[o + 1] << 8)  # noqa: E731
        room = word(0xA0)
        bx, by = (room & 15) * 512, (room >> 4) * 512
        hp_val = s.last["hp"] if s.last is not None else 160
        if self.keep_alive and self._owner_ticks % 4 == 0:
            hp_val = s.r8(0x7EF36D)
        s.last = {
            "module": low[0x10], "submodule": low[0x11], "indoors": low[0x1B], "room": room,
            "x": word(0x22), "y": word(0x20), "lx": word(0x22) - bx, "ly": word(0x20) - by,
            "z": low[0x24], "pit": low[0x5B], "nmi": low[0x1A],
            "layer": low[0xEE], "dir": low[0x2F], "mounted": low[0x35], "hp": hp_val,
            "frame": s.frame_count,
        }
        s.last["sx"], s.last["sy"] = sd_runner.promo.screen_pos(low)
        if s.cpu_profiler is not None:
            s.cpu_profiler.sample_live(
                s.b, emu_frame=s.frame_count, phase=s.phase, low_wram=s._last_low_wram,
            )
        return s.last

    def step(self, button: str = "", frames: int = 1, *, step_size: int | None = None) -> dict[str, Any]:
        """Advance `frames` frames in chunks (`step_size` default 2 while recording, 4 for long holds)."""
        if self.keep_alive and self.s.last is not None and self.s.last["hp"] < 48:
            self.s.b.write_memory(0x7EF36D, 160)
            self.hp_refills += 1
        max_chunk = step_size if step_size is not None else (4 if frames >= 8 else 2)
        spent = 0
        out = self.s.last
        while spent < frames:
            chunk = min(max_chunk, frames - spent)
            out = self._fast_advance(button, chunk)
            spent += self.s.last_advance
            self.sample_telemetry()
        return out

    def tap(self, button: str, hold: int = 3, settle: int = 6) -> None:
        self.step(button, hold)
        if settle > 0:
            self.step("", settle)

    def milestone(self, name: str, caption: str) -> Path:
        """Capture a named milestone PNG, force a telemetry row, and register in milestone sheet."""
        if getattr(self, "_held_btn", ""):
            self.s.input("")
            self._held_btn = ""
        sd_runner._pause_settled(self.s.b)
        if self.s.r8(0x7E031F) >= 4:
            self.step("", 1, step_size=1)
            sd_runner._pause_settled(self.s.b)
        shot = self.s.b.screenshot()
        sd_runner.require(bool(shot), f"SCREENSHOT failed for milestone {name}")
        folder = self.s.work / "milestones"
        folder.mkdir(parents=True, exist_ok=True)
        idx = len(self.milestones) + 1
        path = folder / f"{idx:02d}_{name}.png"
        path.write_bytes(shot)
        vf = self._video_frame()
        self.sample_telemetry(label=f"milestone:{name}", force=True)
        self.inspector.add_milestone(name, shot, f"vf={vf if vf is not None else '-'} f={self.s.frame_count}")
        entry = {
            "index": idx,
            "name": name,
            "caption": caption,
            "path": str(path),
            "emu_frame": self.s.frame_count,
            "video_frame": vf,
            "room": f"${self.s.last['room']:04X}",
            "area": f"${self.s.r8(ADDR_AREA):02X}",
            "phase": self.s.phase,
        }
        self.milestones.append(entry)
        log(f"MILESTONE {idx:02d} {name} (vf={vf}, emu={self.s.frame_count}, room=${self.s.last['room']:04X}): {caption}")
        return path


def wait_playable(ctx: ShowcaseContext, *, indoors: int | None = None, room: int | None = None,
                  area: int | None = None, max_frames: int = 900) -> dict[str, Any]:
    spent = 0
    while spent < max_frames:
        s = ctx.s.last
        bright = ctx.s.r8(ADDR_BRIGHT)
        ok = s["module"] in (7, 9) and s["submodule"] == 0 and bright == 0x0F
        if indoors is not None:
            ok = ok and s["indoors"] == indoors
        if room is not None:
            ok = ok and s["room"] == room
        if area is not None:
            ok = ok and ctx.s.r8(ADDR_AREA) == area
        if ok:
            return s
        ctx.step("", 4, step_size=4)
        spent += 4
    raise RuntimeError(f"wait_playable timeout (indoors={indoors}, room={room}, area={area}): last={ctx.s.last}")


def steer_to_world(ctx: ShowcaseContext, tx: int, ty: int, *, tol: int = 3, max_frames: int = 420,
                   stop_fn=None) -> tuple[int, int]:
    """Closed-loop D-pad walker toward world (tx, ty)."""
    prev = (ctx.s.last["x"], ctx.s.last["y"])
    prefer_y = False
    stall = 0
    spent = 0
    while spent < max_frames:
        if stop_fn is not None and stop_fn():
            return ctx.s.last["x"], ctx.s.last["y"]
        lx, ly = ctx.s.last["x"], ctx.s.last["y"]
        dx, dy = tx - lx, ty - ly
        if abs(dx) <= tol and abs(dy) <= tol:
            return lx, ly
        if (abs(dx) > tol and not prefer_y) or abs(dy) <= tol:
            btn = "Right" if dx > 0 else "Left"
            dist = abs(dx)
        else:
            btn = "Down" if dy > 0 else "Up"
            dist = abs(dy)
        chunk = 1 if dist <= 4 else (4 if dist >= 16 else 2)
        ctx.step(btn, chunk, step_size=chunk)
        spent += chunk
        nx, ny = ctx.s.last["x"], ctx.s.last["y"]
        if (nx, ny) == prev:
            stall += 1
            if stall >= 2 and abs(dx) > tol and abs(dy) > tol:
                prefer_y = not prefer_y
                stall = 0
        else:
            stall = 0
            prefer_y = False
        prev = (nx, ny)
    return ctx.s.last["x"], ctx.s.last["y"]


def room_fade_warp(ctx: ShowcaseContext, room: int, local_x: int, local_y: int,
                   qx: int = 0, qy: int = 0, facing: int = 0) -> None:
    """Clean in-engine dungeon room transition via submodule $15 (smooth fade out/in)."""
    if getattr(ctx, "_held_btn", ""):
        ctx.s.input("")
        ctx._held_btn = ""
    sd_runner._pause_settled(ctx.s.b)
    bx = (room & 0x0F) << 9
    by = (room & 0xF0) << 5
    cx = bx + (qx << 8)
    cy = by + (qy << 8)
    writes = [
        (0x7E0022, "u16", bx + local_x),
        (0x7E0020, "u16", by + local_y),
        (0x7E0600, "u16", cy),
        (0x7E0602, "u16", cy),
        (0x7E0604, "u16", cy + 0x10),
        (0x7E0606, "u16", cy + 0x10),
        (0x7E0608, "u16", cx),
        (0x7E060A, "u16", cx),
        (0x7E060C, "u16", cx),
        (0x7E060E, "u16", cx),
        (0x7E0618, "u16", 120),
        (0x7E061A, "u16", 122),
        (0x7E061C, "u16", 126),
        (0x7E061E, "u16", 128),
        (0x7E00E0, "u16", cx),
        (0x7E00E2, "u16", cx),
        (0x7E00E6, "u16", cy),
        (0x7E00E8, "u16", cy),
        (0x7E00A6, "u8", qy * 2),
        (0x7E00A7, "u8", qx * 2),
        (0x7E00A9, "u8", qx),
        (0x7E00AA, "u8", qy * 2),
        (0x7E002F, "u8", facing),
        (0x7E00A2, "u8", room & 0xFF),
        (0x7E00A0, "u8", room & 0xFF),
        (0x7E00A1, "u8", room >> 8),
        (0x7E0011, "u8", 0x15),
        (0x7E00B0, "u8", 0),
    ]
    sd_runner._poke(ctx.s, writes, f"room_fade_${room:04X}")
    wait_playable(ctx, indoors=1, room=room, max_frames=900)


# ---------------------------------------------------------------------------
# Act 1: Walkup ($90 Farore 4-dir -> $91 L-swap/plate sitting -> $A6 drop)
# ---------------------------------------------------------------------------

def run_act1_walkup(ctx: ShowcaseContext) -> dict[str, Any]:
    report: dict[str, Any] = {}
    ctx.s.phase = "walkup_90_farore_4dir"
    log("Act 1A: Room $0090 — 45-deg ceiling skylight shaft + Farore breadcrumb 90-deg cornering & side_v11 GFX")

    # Walk Link North into $90 so Farore joins smoothly behind Link beneath the SE skylight shaft
    ctx.step("Up", 74)
    ctx.step("", 10)
    f90 = read_farore_sprite(ctx.s)
    sd_runner.require(f90 is not None, "Farore did not join in $0090")
    start_f = (f90["x"], f90["y"])
    report["room90_skylight"] = {
        "mode": ctx.s.r8(ADDR_MIRROR_LIGHT_MODE),
        "nmi_stage": ctx.s.r8(ADDR_MIRROR_LIGHT_NMI),
        "elev_flags": ctx.s.r8(ADDR_ELEV_FLAGS),
        "parallax_sky_bit": bool(ctx.s.r8(ADDR_ELEV_FLAGS) & 0x20),
    }

    # Walk crisp 90-deg East turn so Farore tracks the exact breadcrumb corner with side_v11 side-profile body GFX
    ctx.step("Right", 24)
    ctx.milestone("walkup_90_skylight_farore_side", "Room $90 golden skylight shaft and Farore side profile")
    ctx.step("Right", 12)
    ctx.step("", 6)
    for btn, dur in (("Up", 28), ("Left", 34), ("Down", 24)):
        ctx.step(btn, dur)
        ctx.step("", 6)
    f90_end = read_farore_sprite(ctx.s)
    sd_runner.require(f90_end is not None, "Farore disappeared in $0090")
    ctx.milestone("walkup_farore_follower_4dir", "Farore 4-dir breadcrumb follower and ground shadow")
    report["room90_farore_start"] = list(start_f)
    report["room90_farore_end"] = [f90_end["x"], f90_end["y"], f90_end["z"]]

    # Act 1B: Walk naturally East through $90 -> $91 SE
    ctx.s.phase = "walkup_91_lswap_sit"
    log("Act 1B: Room $0090 -> $0091 SE — natural door walk, skylight shaft, L-swap & grounded plate sitting")
    bx90, by90 = (0x90 & 0x0F) << 9, (0x90 & 0xF0) << 5
    steer_to_world(ctx, bx90 + 440, by90 + 376, tol=4, max_frames=360)
    for _ in range(70):
        ctx.step("Right", 4, step_size=4)
        if ctx.s.last["room"] == 0x0091:
            break
    wait_playable(ctx, indoors=1, room=0x0091, max_frames=400)

    bx91, by91 = (0x91 & 0x0F) << 9, (0x91 & 0xF0) << 5
    steer_to_world(ctx, bx91 + 368, by91 + 376, tol=4, max_frames=480)
    if ctx.s.last["submodule"] != 0:
        wait_playable(ctx, indoors=1, room=0x0091, max_frames=400)
    steer_to_world(ctx, bx91 + 368, by91 + 384, tol=4, max_frames=240)
    ctx.step("", 20)
    report["room91_skylight"] = {
        "mode": ctx.s.r8(ADDR_MIRROR_LIGHT_MODE),
        "nmi_stage": ctx.s.r8(ADDR_MIRROR_LIGHT_NMI),
        "elev_flags": ctx.s.r8(ADDR_ELEV_FLAGS),
        "parallax_sky_bit": bool(ctx.s.r8(ADDR_ELEV_FLAGS) & 0x20),
    }

    # L-swap into Playable Farore (leaving parked idle Link + shadow standing behind!)
    ctx.tap("L", hold=4, settle=32)
    mask_pf = ctx.s.r8(ADDR_CURRENT_MASK)
    sd_runner.require(mask_pf == 0x0A, f"L-swap to Playable Farore failed: mask={mask_pf:#02x}")
    # Step Playable Farore halfway toward the SE plate so BOTH Playable Farore and parked Link + shadow are clearly framed
    steer_to_world(ctx, bx91 + 398, by91 + 402, tol=3, max_frames=160)
    ctx.step("", 6)
    ctx.milestone("walkup_playable_farore", "Playable Farore with parked idle Link and shadow standing behind")

    # Walk Playable Farore onto the SE pressure plate
    steer_to_world(ctx, bx91 + 416, by91 + 412, tol=2, max_frames=240)
    ctx.step("Down", 2)  # face camera cleanly for sitting shot without stepping off plate
    # L-swap back to Link -> natural conversion to grounded sitting Farore sprite!
    ctx.tap("L", hold=4, settle=32)
    hold_active = ctx.s.r8(ADDR_D8_HOLD_ACTIVE)
    shutter = ctx.s.r8(ADDR_SHUTTER)
    f_sit = read_farore_sprite(ctx.s)
    sd_runner.require(
        ctx.s.r8(ADDR_CURRENT_MASK) == 0 and hold_active == 1 and f_sit is not None,
        f"Farore plate conversion failed: mask={ctx.s.r8(ADDR_CURRENT_MASK)} hold={hold_active} farore={f_sit}",
    )
    # Step Link slightly left & face Right so Link, seated Farore with shadow, and opened shutter frame cleanly
    ctx.step("Left", 10)
    ctx.step("Right", 4)
    ctx.step("", 20)
    ctx.milestone("walkup_farore_sitting_plate", "Farore grounded sitting with shadow on plate")
    report["room91_hold_active"] = hold_active
    report["room91_shutter"] = shutter
    report["room91_farore_sit"] = f_sit

    # Walk Link onto seated Farore to show natural release & re-follow
    steer_to_world(
        ctx, f_sit["x"], f_sit["y"], tol=2, max_frames=180,
        stop_fn=lambda: ctx.s.r8(ADDR_D8_HOLD_ACTIVE) == 0,
    )
    ctx.step("Left", 24)
    ctx.step("", 10)
    report["room91_released_hold"] = ctx.s.r8(ADDR_D8_HOLD_ACTIVE)

    # Act 1C: Clean fade to $A6 SW -> walk through North Big Key Door into $A6 NW ->
    #         Farore waits safely in $A6 NW while Link walks into the top-left hole -> $96 intro!
    ctx.s.phase = "walkup_a6_summit_drop"
    log("Act 1C: Room $00A6 SW -> Big Key Door -> $00A6 NW top-left hole (Farore waiting) -> $0096 intro")
    sd_runner._pause_settled(ctx.s.b)
    sd_runner._poke(
        ctx.s,
        [
            (0x7EF14C, "u16", 0xF000),
            (0x7E0402, "u16", 0xF000),
            (0x7EF366, "u8", 0xFF),
            (0x7EF367, "u8", 0xFF),
        ],
        "a6_boss_doors_open",
    )
    room_fade_warp(ctx, 0x00A6, local_x=88, local_y=392, qx=0, qy=1, facing=0)
    ctx.step("", 16, step_size=4)
    f_a6_sw = read_farore_sprite(ctx.s)
    report["roomA6_sw_farore"] = f_a6_sw

    # Walk North around the left torch to x=120, then straight through the North Big Key Door into $A6 NW!
    bx_a6, by_a6 = (0xA6 & 0x0F) << 9, (0xA6 & 0xF0) << 5
    steer_to_world(ctx, bx_a6 + 88, by_a6 + 356, tol=4, max_frames=160)
    steer_to_world(ctx, bx_a6 + 120, by_a6 + 356, tol=4, max_frames=160)
    for _ in range(48):
        ctx.step("Up", 4, step_size=4)
        if ctx.s.last["submodule"] != 0 or ctx.s.last["ly"] < 256 or ctx.s.last["room"] != 0x00A6:
            break
    wait_playable(ctx, indoors=1, room=0x00A6, max_frames=400)
    sd_runner.require(
        ctx.s.last["room"] == 0x00A6 and ctx.s.last["ly"] < 256,
        f"Expected $A6 NW top-left quadrant, got room=${ctx.s.last['room']:04X} lxy=({ctx.s.last['lx']},{ctx.s.last['ly']})",
    )

    # Walk slightly North into $A6 NW and pause so Farore joins & waits cleanly beside Link before the hole!
    ctx.step("Up", 28, step_size=2)
    ctx.step("", 48, step_size=4)
    f_a6_nw = read_farore_sprite(ctx.s)
    report["roomA6_nw_farore_before_drop"] = f_a6_nw
    sd_runner.require(
        f_a6_nw is not None and (f_a6_nw["y"] - by_a6) < 256,
        f"Farore did not join/wait in $A6 NW: farore={f_a6_nw}",
    )
    ctx.milestone("walkup_a6_nw_farore_waiting", "Room $A6 NW top-left hole with Farore waiting beside Link")

    # Walk Link genuinely North into the $A6 NW center hole (x=112..144, y=120..152) while Farore waits!
    fell_shot = False
    for _ in range(45):
        s_now = ctx.s.last
        btn = "Right" if s_now["lx"] < 116 else ("Left" if s_now["lx"] > 128 else "Up")
        ctx.step(btn, 2, step_size=2)
        if ctx.s.last["room"] == 0x0096:
            break
        if ctx.s.last["pit"] >= 2 and not fell_shot:
            report["roomA6_nw_farore_during_drop"] = read_farore_sprite(ctx.s)
            ctx.milestone("walkup_a6_nw_hole_drop", "Link dropping into $A6 NW top-left hole while Farore waits")
            fell_shot = True
            break
    # Wait for the natural holewarp fall transition into Boss Room $0096
    for _ in range(120):
        if ctx.s.last["room"] == 0x0096:
            break
        ctx.step("", 4, step_size=4)
    sd_runner.require(
        ctx.s.last["room"] == 0x0096,
        f"Did not enter $96 from $A6 NW top-left hole (room=${ctx.s.last['room']:04X}, lxy=({ctx.s.last['lx']},{ctx.s.last['ly']}))",
    )
    ctx.s.phase = "boss_intro_cinematic"
    wait_playable(ctx, indoors=1, room=0x0096, max_frames=600)

    # Wait out the Mother rise + Gale sweep-in + Link landing cinematic
    for _ in range(180):
        m = read_manta_state(ctx.s)
        if m["ride"] == 1 and m["blow_timer"] == 0 and m["intro_step"] in (0, 5):
            break
        ctx.step("", 4, step_size=4)
    ctx.step("", 12)
    m_start = read_manta_state(ctx.s)
    sd_runner.require(m_start["ride"] == 1 and m_start["blow_timer"] == 0,
                      f"Boss intro did not finish cleanly: ride={m_start['ride']} blow={m_start['blow_timer']}")
    ctx.milestone("boss_intro_manta_ride", "Twin Cloud Mantas intro complete riding Mother")
    report["boss_start_hp"] = [m_start["hp0"], m_start["hp1"]]
    return report


# ---------------------------------------------------------------------------
# Act 2: Twin Cloud Mantas Boss Fight ($0096)
# ---------------------------------------------------------------------------

def _carrier_center(m: dict[str, Any], ride_id: int) -> tuple[int, int] | None:
    if ride_id == 1 and m["hp0"] > 0 and m["withdraw"] != 2 and m["mpat"] in (0, 1, 2):
        return m["mx"], m["my"]
    if ride_id == 2 and m["hp1"] > 0 and m["st1"] != 5:
        return m["gx"], m["gy"]
    if ride_id == 3 and m["pad_state"] != 2:
        # Plush 4x2 Cloud Pad walkable deck spans PadY-24 .. PadY+4 -> center at PadY-10!
        return m["pad_x"], m["pad_y"] - 10
    return None


def _dir_toward(lx: int, ly: int, tx: int, ty: int) -> str:
    dx, dy = tx - lx, ty - ly
    if abs(dx) >= abs(dy):
        return "Right" if dx >= 0 else "Left"
    return "Down" if dy >= 0 else "Up"


def _button_to_keep_centered(ctx: ShowcaseContext, m: dict[str, Any], deadzone: int = 7) -> str:
    """Return D-pad nudge to stay centered on Link's current carrier (or dodge vortex)."""
    ride = m["ride"]
    if ride == 0:
        return ""
    # Counter storm vortex push while standing on carrier
    if m["vortex_tmr"] > 0 and m["vortex_tmr"] <= 140 and m["vortex_dir"] != 0:
        return "Left" if m["vortex_dir"] > 0 else "Right"
    pos = _carrier_center(m, ride)
    if pos is None:
        return ""
    lx, ly = ctx.s.last["x"] + 8, ctx.s.last["y"] + 12
    dx, dy = pos[0] - lx, pos[1] - ly
    if abs(dx) <= deadzone and abs(dy) <= deadzone:
        return ""
    if abs(dx) >= abs(dy):
        return "Right" if dx > 0 else "Left"
    return "Down" if dy > 0 else "Up"


def _face_dir(ctx: ShowcaseContext, btn: str) -> None:
    want = BUTTON_TO_DIR[btn]
    if (ctx.s.last["dir"] & 0x06) == want:
        return
    ctx.step(btn, 2)


def _find_incoming_orb(ctx: ShowcaseContext, m: dict[str, Any]) -> dict[str, Any] | None:
    lx, ly = ctx.s.last["x"] + 8, ctx.s.last["y"] + 12
    best = None
    best_d = 9999
    for orb in m["orbs"]:
        if orb["state"] != 1:
            continue
        d = abs(orb["x"] - lx) + abs(orb["y"] - ly)
        if d < best_d:
            best_d = d
            best = orb
    return best if best_d <= 120 else None


def _find_active_puff(m: dict[str, Any], owner: int) -> dict[str, Any] | None:
    mask = m["pm0"] if owner == 0 else m["pm1"]
    if mask == 0:
        return None
    start = 0 if owner == 0 else 3
    for i in range(start, start + 3):
        p = m["puffs"][i]
        if mask & p["bit"]:
            return p
    return None


def _do_cape_glide_to(
    ctx: ShowcaseContext,
    target_ride: int,
    *,
    label: str,
    max_frames: int = 80,
    max_dist: int | None = None,
) -> bool:
    """Use Roc's Cape (X) to leap/glide smoothly to target carrier (1=Mother, 2=Gale, 3=CloudPad)."""
    m = read_manta_state(ctx.s)
    pos = _carrier_center(m, target_ride)
    if pos is None:
        return False
    lx, ly = ctx.s.last["x"] + 8, ctx.s.last["y"] + 12
    if max_dist is not None and (abs(pos[0] - lx) + abs(pos[1] - ly)) > max_dist:
        return False
    start_ride = m["ride"]
    # Jump immediately on frame 0 (never walk off the carrier edge before pressing X!)
    btn = _dir_toward(lx, ly, pos[0], pos[1])
    _face_dir(ctx, btn)

    landed = False
    gliding_frames = 0
    mid_glide_recorded = False
    for f in range(max_frames):
        m = read_manta_state(ctx.s)
        pos = _carrier_center(m, target_ride)
        if m["ride"] == target_ride and f >= 6:
            landed = True
            if start_ride == 2 and target_ride == 3:
                vf_land = ctx._video_frame()
                if vf_land is not None and len(ctx.v5_audit["gale_to_pad_land_vfs"]) < 16:
                    ctx.v5_audit["gale_to_pad_land_vfs"].append(vf_land)
            break
        if ctx.s.last["pit"] != 0:
            break
        if pos is not None:
            lx, ly = ctx.s.last["x"] + 8, ctx.s.last["y"] + 12
            dx, dy = pos[0] - lx, pos[1] - ly
            steer_parts: list[str] = []
            if abs(dx) > 4:
                steer_parts.append("Right" if dx > 0 else "Left")
            if abs(dy) > 4:
                steer_parts.append("Down" if dy > 0 else "Up")
            # Hold X to stay aloft in glide until squarely over the target carrier (wider 4x2 Cloud Pad!)
            tol_x = 16 if target_ride == 3 else 11
            tol_y = 10 if target_ride == 3 else 10
            close = abs(dx) <= tol_x and abs(dy) <= tol_y
            if not close and gliding_frames < 52:
                steer_parts.insert(0, "X")
                gliding_frames += 1
            combo = ",".join(steer_parts) if steer_parts else ""
        else:
            combo = "X" if gliding_frames < 24 else ""
            gliding_frames += 1
        ctx.step(combo, 1)
        if not mid_glide_recorded and start_ride == 2 and target_ride == 3 and gliding_frames == 10:
            vf_mid = ctx._video_frame()
            if vf_mid is not None and len(ctx.v5_audit["gale_to_pad_glide_vfs"]) < 16:
                ctx.v5_audit["gale_to_pad_glide_vfs"].append(vf_mid)
                mid_glide_recorded = True

    ctx.action_log.append({
        "action": "rocs_cape_glide_to",
        "label": label,
        "target_ride": target_ride,
        "landed": landed,
        "end_ride": read_manta_state(ctx.s)["ride"],
        "glide_frames": gliding_frames,
    })
    return landed


def _do_gust_jar_burst(ctx: ShowcaseContext, direction: str, *, hold_frames: int = 24,
                       snap_name: str | None = None, snap_caption: str = "") -> None:
    """Face `direction`, inhale with Gust Jar (Y), optionally snap mid-inhale, and release blast."""
    _face_dir(ctx, direction)
    half = max(6, hold_frames // 2)
    ctx.step("Y", half)
    if snap_name:
        ctx.milestone(snap_name, snap_caption)
    ctx.step("Y", hold_frames - half)
    # Release Y to fire blast wave and let wave animate cleanly
    for _ in range(28):
        ctx.step("", 1)
        if ctx.s.r8(ADDR_GUST_STATE) == 0:
            break


def _handle_mirror_light_and_orbs(ctx: ShowcaseContext, m: dict[str, Any],
                                  *, preferred_target: int, milestones_seen: set[str]) -> bool:
    """Handle Eclipse Beam absorption/firing and orb reflection. Returns True if took action."""
    # 1. Already holding absorbed Mirror Light -> turn toward target Manta to fire!
    if m["shield_chg"] > 0:
        tgt = m["shield_tgt"]
        tx, ty = (m["mx"], m["my"]) if tgt == 0 else (m["gx"], m["gy"])
        lx, ly = ctx.s.last["x"] + 8, ctx.s.last["y"] + 12
        # Pick direction toward target that differs from shield_dir!
        dx, dy = tx - lx, ty - ly
        candidates = []
        if abs(dx) >= abs(dy):
            candidates.append("Right" if dx >= 0 else "Left")
            candidates.append("Down" if dy >= 0 else "Up")
        else:
            candidates.append("Down" if dy >= 0 else "Up")
            candidates.append("Right" if dx >= 0 else "Left")
        # Ensure we pick a facing != shield_dir
        fire_btn = candidates[0]
        if BUTTON_TO_DIR[fire_btn] == m["shield_dir"]:
            fire_btn = candidates[1]
        # Only fire once off target's back (otherwise Manta_ShieldFire won't home)
        if m["ride"] - 1 != tgt:
            ctx.step(fire_btn, 2)
            ctx.step("", 4)
            if "mirror_reflect" not in milestones_seen:
                milestones_seen.add("mirror_reflect")
                ctx.milestone("boss_mirror_shield_reflect", "Mirror Shield firing reflected light bolt")
            return True

    # 2. Active Eclipse Beam (`ecl_tmr` in tell/beam window): step into lane & face `ecl_mode`!
    if 32 < m["ecl_tmr"] <= 125 and (m["ecl_flags"] & 0x02) == 0 and m["shield_chg"] == 0:
        ecl_face = {0: "Up", 1: "Up", 2: "Left", 3: "Right"}.get(m["ecl_mode"], "Up")
        # Stay on carrier while facing beam
        lx, ly = ctx.s.last["x"] + 8, ctx.s.last["y"] + 12
        ride_pos = _carrier_center(m, m["ride"])
        if ride_pos is not None:
            if m["ecl_mode"] in (0, 1):
                # Column at X = ecl_x; move horizontally toward ecl_x while staying within +-20px of carrier
                want_x = max(ride_pos[0] - 18, min(ride_pos[0] + 18, m["ecl_x"]))
                if abs(want_x - lx) > 6:
                    ctx.step("Right" if want_x > lx else "Left", 1)
                    return True
            else:
                # Band at Y = ecl_x
                want_y = max(ride_pos[1] - 14, min(ride_pos[1] + 14, m["ecl_x"]))
                if abs(want_y - ly) > 6:
                    ctx.step("Down" if want_y > ly else "Up", 1)
                    return True
        _face_dir(ctx, ecl_face)
        ctx.step("", 1)
        return True

    # 3. Incoming enemy orb -> face toward the orb so Mirror Shield reflects it cleanly!
    orb = _find_incoming_orb(ctx, m)
    if orb is not None:
        lx, ly = ctx.s.last["x"] + 8, ctx.s.last["y"] + 12
        face = _dir_toward(lx, ly, orb["x"], orb["y"])
        _face_dir(ctx, face)
        ctx.step("", 1)
        # Check if orb just reflected (state == 2)
        m2 = read_manta_state(ctx.s)
        if "mirror_reflect" not in milestones_seen and any(o["state"] == 2 for o in m2["orbs"]):
            milestones_seen.add("mirror_reflect")
            ctx.milestone("boss_mirror_shield_reflect", "Mirror Shield reflecting Manta lightning orb")
        return True

    return False


def _sword_punish_staggered(ctx: ShowcaseContext, target_idx: int, *, milestones_seen: set[str] | None = None) -> bool:
    """If target Manta (0=Mother, 1=Gale) is staggered, board via Roc's Cape if needed and slash B!"""
    m = read_manta_state(ctx.s)
    st = m["st0"] if target_idx == 0 else m["st1"]
    if st != 2:
        return False
    if milestones_seen is not None and "stagger_reticle" not in milestones_seen:
        milestones_seen.add("stagger_reticle")
        who = "Mother" if target_idx == 0 else "Gale"
        ctx.milestone("boss_stagger_reticle", f"Pulsing 4-corner weak-spot target reticle on staggered {who}")
    want_ride = target_idx + 1
    if m["ride"] != want_ride:
        _do_cape_glide_to(ctx, want_ride, label=f"board_staggered_m{target_idx}")
        m = read_manta_state(ctx.s)
    if m["ride"] == want_ride:
        # Center quickly and slash B until hurt/recovered or dead (1f chunks catch exact hit-flash & death frames!)
        for _ in range(36):
            m = read_manta_state(ctx.s)
            st_now = m["st0"] if target_idx == 0 else m["st1"]
            if st_now != 2 or m["ride"] != want_ride:
                break
            flash = m["flash0"] if target_idx == 0 else m["flash1"]
            if flash == 0:
                ctx.step("B", 3, step_size=1)
                ctx.step("", 4, step_size=1)
                ctx.sample_telemetry(force=True)
            else:
                nudge = _button_to_keep_centered(ctx, m, deadzone=6)
                ctx.step(nudge, 1, step_size=1)
        return True
    return False


def run_act2_boss_fight(ctx: ShowcaseContext) -> dict[str, Any]:
    ctx.keep_alive = True
    milestones_seen: set[str] = set()
    option_a_stats: dict[str, Any] = {
        "breather_ticks": 0,
        "max_storm_minis_above_1hp": 0,
        "stagger_light_interrupts": 0,
        "midair_float_streak_max": 0,
    }
    _prev_ecl_tmr = 0
    _float_streak = 0

    def _record_boss_pacing(m: dict[str, Any]) -> None:
        nonlocal _prev_ecl_tmr, _float_streak
        if m["breather"] > 0:
            option_a_stats["breather_ticks"] += 1
        if m["phase2"] != 0 and m["hp1"] > 1:
            active_m = sum(1 for mn in m["minis"] if mn["state"] in (1, 2))
            if active_m > option_a_stats["max_storm_minis_above_1hp"]:
                option_a_stats["max_storm_minis_above_1hp"] = active_m
        if (m["st0"] == 2 or m["st1"] == 2) and _prev_ecl_tmr == 0 and m["ecl_tmr"] > 0:
            option_a_stats["stagger_light_interrupts"] += 1
        _prev_ecl_tmr = m["ecl_tmr"]
        if (
            m["blow_timer"] == 0
            and m["sanctuary"] == 0
            and m["ride"] == 0
            and m["fell"] == 0
            and ctx.s.last["z"] == 0
            and ctx.s.last["pit"] == 0
        ):
            _float_streak += 1
            if _float_streak > option_a_stats["midair_float_streak_max"]:
                option_a_stats["midair_float_streak_max"] = _float_streak
        else:
            _float_streak = 0

    report: dict[str, Any] = {
        "gust_dirs_tested": [],
        "cape_glides": 0,
        "phases_reached": [],
        "palette_check": {"boss_start": read_obj_pal_cf(ctx.s)},
        "option_a_pacing": option_a_stats,
    }

    # --- Stage 2A: Calm Twin Phase (Gust Jar 4-dir + puffs, Mirror Shield, Master Sword -> Mother Withdraw) ---
    ctx.s.phase = "boss_calm_phase"
    log("Act 2A: Calm Twin Phase — Gust Jar 4-dir OAM & emerald/gold SP-4 test, Mirror Shield, Master Sword")

    # Exercise Gust Jar across all 4 directions on Mother (strips Mother's puffs + proves @items-oam Region C & vanilla SP-4!)
    for d_idx, direction in enumerate(("Up", "Right", "Down", "Left")):
        m = read_manta_state(ctx.s)
        _record_boss_pacing(m)
        nudge = _button_to_keep_centered(ctx, m, deadzone=5)
        if nudge:
            ctx.step(nudge, 4)
        snap_n = "boss_gust_jar_puffs" if d_idx == 0 else None
        _do_gust_jar_burst(
            ctx,
            direction,
            hold_frames=26 if d_idx == 0 else 14,
            snap_name=snap_n,
            snap_caption="True emerald/gold Gust Jar and black shadow in $96",
        )
        report["gust_dirs_tested"].append(direction)
    report["palette_check"]["after_gust_jar"] = read_obj_pal_cf(ctx.s)

    # Also showcase an in-place Roc's Cape glide facing Down over Mother (Region B behind-Link mantle OAM test!)
    m = read_manta_state(ctx.s)
    if m["ride"] == 1:
        _face_dir(ctx, "Down")
        ctx.step("X", 20)
        ctx.milestone("boss_rocs_cape_glide", "Roc's Cape glide in D8 Room $96")
        for _ in range(30):
            ctx.step("", 1)
            if read_manta_state(ctx.s)["ride"] != 0 and ctx.s.last["z"] == 0:
                break
        report["cape_glides"] += 1

    # Calm combat loop until Mother enters Withdraw >= 1 (HP0 <= 2) or Phase2 == 1
    calm_budget = 2200
    for tick in range(calm_budget):
        m = read_manta_state(ctx.s)
        _record_boss_pacing(m)
        if m["sanctuary"] != 0 or m["withdraw"] >= 2 or m["phase2"] != 0:
            break
        # If Mother is departing (withdraw==1 or mpat==2), Roc's Cape over to Gale (or Cloud Pad if closer)!
        if m["withdraw"] == 1 or m["mpat"] in (2, 3):
            if m["ride"] == 1:
                lx, ly = ctx.s.last["x"] + 8, ctx.s.last["y"] + 12
                dg = abs(m["gx"] - lx) + abs(m["gy"] - ly)
                dp = abs(m["pad_x"] - lx) + abs(m["pad_y"] - ly) if m["pad_state"] == 0 else 999
                tgt_r = 2 if dg <= dp + 24 else 3
                if min(dg, dp) <= 96 or m["mpat"] == 3:
                    log(f"Mother departing (withdraw={m['withdraw']} mpat={m['mpat']}): Roc's Cape to ride={tgt_r}!")
                    _do_cape_glide_to(ctx, tgt_r, label="calm_mother_to_gale")
                    report["cape_glides"] += 1
                else:
                    nudge = _button_to_keep_centered(ctx, m, deadzone=6)
                    ctx.step(nudge, 2, step_size=2)
            else:
                nudge = _button_to_keep_centered(ctx, m, deadzone=6)
                ctx.step(nudge, 2, step_size=2)
            continue

        # If Link fell into sky pit, wait for respawn on carrier
        if m["fell"] != 0 or m["ride"] == 0:
            ctx.step("", 4, step_size=4)
            continue

        # Staggered Mother or Gale? Punish immediately!
        if m["st0"] == 2:
            _sword_punish_staggered(ctx, 0, milestones_seen=milestones_seen)
            continue
        if m["st1"] == 2:
            _sword_punish_staggered(ctx, 1, milestones_seen=milestones_seen)
            continue

        # Reflect orbs / absorb+fire Mirror Light!
        if _handle_mirror_light_and_orbs(ctx, m, preferred_target=0, milestones_seen=milestones_seen):
            continue

        # Strip remaining puffs on Mother (if riding Mother) or Gale (if riding Gale) with Gust Jar
        cur_owner = 0 if m["ride"] == 1 else (1 if m["ride"] == 2 else 0)
        puff = _find_active_puff(m, cur_owner)
        if puff is not None and tick % 10 == 0:
            lx, ly = ctx.s.last["x"] + 8, ctx.s.last["y"] + 12
            pdir = _dir_toward(lx, ly, puff["x"], puff["y"])
            _do_gust_jar_burst(ctx, pdir, hold_frames=22)
            continue

        # Otherwise stay centered on current carrier and face the other Manta so Mirror Shield is always ready
        nudge = _button_to_keep_centered(ctx, m, deadzone=6)
        if nudge:
            ctx.step(nudge, 2, step_size=2)
        else:
            other_x, other_y = (m["gx"], m["gy"]) if m["ride"] == 1 else (m["mx"], m["my"])
            lx, ly = ctx.s.last["x"] + 8, ctx.s.last["y"] + 12
            _face_dir(ctx, _dir_toward(lx, ly, other_x, other_y))
            ctx.step("", 2, step_size=2)

    m_mid = read_manta_state(ctx.s)
    log(f"After Stage 2A: hp=[{m_mid['hp0']},{m_mid['hp1']}] withdraw={m_mid['withdraw']} phase2={m_mid['phase2']} ride={m_mid['ride']}")
    report["phases_reached"].append({"stage": "2A_end", "hp": [m_mid["hp0"], m_mid["hp1"]], "withdraw": m_mid["withdraw"]})

    # --- Stage 2B: Gale Solo Storm + Drifting Cloud Pad ---
    ctx.s.phase = "boss_storm_gale_solo"
    log("Act 2B: Storm Gale Solo — 4x2 Cloud Pad, Gale Bank-Slide Escape & Throw-Off, Gust Jar, Mirror Light -> Defeat Gale")

    storm_gale_budget = 2600
    pad_visited = False
    gale_slide_escape_done = False
    gale_throw_showcase_done = False
    for tick in range(storm_gale_budget):
        m = read_manta_state(ctx.s)
        _record_boss_pacing(m)
        if m["sanctuary"] != 0 or m["hp1"] == 0:
            break
        if m["fell"] != 0 or m["ride"] == 0:
            # If Link was just thrown off Gale (`bank_throw != 0`), pop Roc's Cape midair onto the 4x2 Cloud Pad!
            if (m["bank_throw"] & 0x7F) > 0 and m["fell"] == 0 and m["pad_state"] == 0:
                if "gale_bank_throw" not in milestones_seen:
                    milestones_seen.add("gale_bank_throw")
                    ctx.milestone("boss_gale_bank_throw_reaction", "Gale side-roll throw-off launching Link airborne toward Cloud Pad")
                gale_throw_showcase_done = True
                if _do_cape_glide_to(ctx, 3, label="gale_throw_recovery_to_pad", max_frames=55):
                    pad_visited = True
                    report["cape_glides"] += 1
                continue
            ctx.step("", 4, step_size=4)
            continue

        # Round-5 Gale Bank-Toward-Pad Warning (`bank_slide` bit6==0) while riding Gale!
        gale_slide_rem = (m["bank_slide"] & 0x3F) if (m["bank_slide"] & 0x40) == 0 else 0
        if m["ride"] == 2 and gale_slide_rem > 0:
            if not gale_slide_escape_done:
                # 1st Gale bank-toward-pad warning: visibly feel slippery slide + directional chevron/ring, then Cape-glide to 4x2 Cloud Pad!
                if "gale_bank_slide" not in milestones_seen and gale_slide_rem <= 24:
                    milestones_seen.add("gale_bank_slide")
                    ctx.milestone("boss_gale_bank_slide_warning", "Gale banking toward 4x2 Cloud Pad with chevron and slippery slide")
                if gale_slide_rem <= 15 and m["pad_state"] == 0:
                    vf_esc = ctx._video_frame()
                    if vf_esc is not None and len(ctx.v5_audit["gale_bank_escape_vfs"]) < 16:
                        ctx.v5_audit["gale_bank_escape_vfs"].append(vf_esc)
                    if _do_cape_glide_to(ctx, 3, label="gale_bank_slide_escape", max_dist=112):
                        pad_visited = True
                        gale_slide_escape_done = True
                        report["cape_glides"] += 1
                        continue
                    gale_slide_escape_done = True
                ctx.step("", 2, step_size=2)
                continue
            elif not gale_throw_showcase_done:
                # 2nd Gale bank-toward-pad warning: deliberately stay on Gale through countdown to verify & showcase full throw-off reaction!
                nudge = _button_to_keep_centered(ctx, m, deadzone=8)
                ctx.step(nudge, 1, step_size=1)
                m_after = read_manta_state(ctx.s)
                if (m_after["bank_throw"] & 0x7F) > 0:
                    if "gale_bank_throw" not in milestones_seen:
                        milestones_seen.add("gale_bank_throw")
                        ctx.milestone("boss_gale_bank_throw_reaction", "Gale side-roll throw-off launching Link airborne toward Cloud Pad")
                    gale_throw_showcase_done = True
                    ctx.step("", 4, step_size=1)
                    if m_after["pad_state"] == 0:
                        if _do_cape_glide_to(ctx, 3, label="gale_throw_recovery_to_pad", max_frames=55):
                            pad_visited = True
                            report["cape_glides"] += 1
                continue
            elif gale_slide_rem <= 18 and m["pad_state"] == 0:
                # Subsequent Gale bank warnings: crisp slippery-slide Cape escape onto Cloud Pad!
                if _do_cape_glide_to(ctx, 3, label="gale_bank_slide_escape", max_dist=112):
                    pad_visited = True
                    report["cape_glides"] += 1
                    continue

        # If we still need to showcase Gale bank-slide escape OR throw-off reaction, board Gale while alive!
        if (
            (not gale_slide_escape_done or not gale_throw_showcase_done)
            and m["ride"] == 3
            and m["hp1"] >= 1
            and m["st1"] == 0
            and m["gale_flip"] == 0
            and m["bank_throw"] == 0
            and tick > 10
            and tick % 12 == 0
        ):
            lbl = "pad_to_gale_for_bank_slide" if not gale_slide_escape_done else "pad_to_gale_for_bank_throw"
            if _do_cape_glide_to(ctx, 2, label=lbl, max_dist=104):
                report["cape_glides"] += 1
                continue

        # Make sure we visibly showcase riding the wider 4x2 drifting Cloud Pad & gliding via Roc's Cape!
        if (
            not pad_visited
            and gale_slide_escape_done
            and m["pad_state"] == 0
            and m["ride"] != 3
            and m["st1"] != 2
            and tick > 20
        ):
            if _do_cape_glide_to(ctx, 3, label="gale_to_cloud_pad", max_dist=96):
                pad_visited = True
                report["cape_glides"] += 1
                ctx.step("", 8, step_size=4)
                for _ in range(10):
                    if not (1 <= read_manta_state(ctx.s)["bolt_tmr"] <= 8):
                        break
                    ctx.step("", 2, step_size=2)
                if "storm_gale_pad" not in milestones_seen:
                    milestones_seen.add("storm_gale_pad")
                    ctx.milestone("boss_storm_gale_cloud_pad", "Storm Gale solo from wider 4x2 drifting Cloud Pad")
                continue

        if m["ride"] == 3 and "storm_gale_pad" not in milestones_seen and tick > 15 and not (1 <= m["bolt_tmr"] <= 8):
            milestones_seen.add("storm_gale_pad")
            ctx.milestone("boss_storm_gale_cloud_pad", "Storm Gale solo from wider 4x2 drifting Cloud Pad")

        # If Gale is staggered: if we still need the Gale throw-off showcase & Gale is low HP, board Gale and wait for recover instead of killing her prematurely!
        if m["st1"] == 2:
            if gale_slide_escape_done and not gale_throw_showcase_done and m["hp1"] <= 3:
                if m["ride"] != 2:
                    if _do_cape_glide_to(ctx, 2, label="board_gale_for_bank_throw", max_dist=112):
                        report["cape_glides"] += 1
                else:
                    nudge = _button_to_keep_centered(ctx, m, deadzone=6)
                    ctx.step(nudge, 2, step_size=2)
                continue
            _sword_punish_staggered(ctx, 1, milestones_seen=milestones_seen)
            continue

        # Jump lightning bolt strikes (`bolt_tmr` <= 12) with a quick Roc's Cape hop!
        if 0 < m["bolt_tmr"] <= 14:
            ctx.step("X", 10, step_size=2)
            ctx.step("", 6, step_size=2)
            continue

        # Handle Eclipse Beam & orbs! (Hold off staggering Gale while actively waiting to board Gale for the throw-off showcase)
        if not (gale_slide_escape_done and not gale_throw_showcase_done and m["hp1"] <= 3 and tick < 1200):
            if _handle_mirror_light_and_orbs(ctx, m, preferred_target=1, milestones_seen=milestones_seen):
                continue

        # If riding Gale and Gale has puffs, strip with Gust Jar; if minis active, suck & blast!
        if m["pm1"] != 0 and tick % 12 == 0:
            puff = _find_active_puff(m, 1)
            if puff is not None:
                lx, ly = ctx.s.last["x"] + 8, ctx.s.last["y"] + 12
                _do_gust_jar_burst(ctx, _dir_toward(lx, ly, puff["x"], puff["y"]), hold_frames=20)
                continue
        active_mini = next((mn for mn in m["minis"] if mn["state"] in (1, 2)), None)
        if active_mini is not None and tick % 20 == 0:
            lx, ly = ctx.s.last["x"] + 8, ctx.s.last["y"] + 12
            if abs(active_mini["x"] - lx) + abs(active_mini["y"] - ly) <= 84:
                _do_gust_jar_burst(ctx, _dir_toward(lx, ly, active_mini["x"], active_mini["y"]), hold_frames=18)
                continue

        # Prefer standing on the Cloud Pad once Gale slide+throw showcases are done & within clean jump range!
        if (
            gale_slide_escape_done
            and gale_throw_showcase_done
            and m["ride"] == 2
            and m["pad_state"] == 0
            and m["pm1"] == 0
            and m["st1"] != 2
            and tick % 40 == 0
        ):
            if _do_cape_glide_to(ctx, 3, label="gale_to_pad_for_light", max_dist=96):
                report["cape_glides"] += 1
                continue

        nudge = _button_to_keep_centered(ctx, m, deadzone=6)
        if nudge:
            ctx.step(nudge, 2, step_size=2)
        else:
            lx, ly = ctx.s.last["x"] + 8, ctx.s.last["y"] + 12
            _face_dir(ctx, _dir_toward(lx, ly, m["gx"], m["gy"]))
            ctx.step("", 2, step_size=2)

    m_gale_down = read_manta_state(ctx.s)
    if m_gale_down["hp1"] == 0:
        # Capture Gale's multi-beat 48f radial death burst + Link safely bounced onto Cloud Pad!
        ctx.step("", 10, step_size=2)
        ctx.sample_telemetry(force=True)
        m_burst = read_manta_state(ctx.s)
        ctx.v4_events["gale_death_link_ride"] = m_burst["ride"]
        ctx.milestone("boss_gale_death_burst", "Gale multi-beat radial death burst with Link safe on Cloud Pad")
        ctx.step("", 26, step_size=2)
        m_gale_down = read_manta_state(ctx.s)
    log(f"After Stage 2B: hp=[{m_gale_down['hp0']},{m_gale_down['hp1']}] withdraw={m_gale_down['withdraw']} ride={m_gale_down['ride']}")
    report["phases_reached"].append({"stage": "2B_end", "hp": [m_gale_down["hp0"], m_gale_down["hp1"]]})

    # --- Stage 2C: Aggro Solo Mother (LOW Warm Gold -> HIGH Crimson Flare -> HIGH->LOW Stagger Crash -> Defeat) ---
    ctx.s.phase = "boss_aggro_mother"
    log("Act 2C: Aggro Solo Mother — LOW warm gold, HIGH crimson flare, stagger crash, finishing blows")

    aggro_budget = 2800
    low_seen = False
    high_seen = False
    crash_seen = False
    was_high_before_stagger = False

    for tick in range(aggro_budget):
        m = read_manta_state(ctx.s)
        _record_boss_pacing(m)
        if m["sanctuary"] != 0 or m["hp0"] == 0:
            break
        if m["fell"] != 0 or m["ride"] == 0:
            if (m["bank_throw"] & 0x7F) > 0 and m["fell"] == 0 and m["pad_state"] == 0:
                if _do_cape_glide_to(ctx, 3, label="mother_surge_throw_to_pad", max_frames=55):
                    report["cape_glides"] += 1
                continue
            ctx.step("", 4, step_size=4)
            continue

        # Round-5 Mother HIGH-surge warning (`bank_slide` bit6==1) while riding Mother: feel slide -> leap onto Cloud Pad!
        mother_surge_rem = (m["bank_slide"] & 0x3F) if (m["bank_slide"] & 0x40) != 0 else 0
        if m["ride"] == 1 and mother_surge_rem > 0:
            if "mother_surge_warn" not in milestones_seen and mother_surge_rem <= 24:
                milestones_seen.add("mother_surge_warn")
                ctx.milestone("boss_mother_surge_warning", "Mother pre-HIGH surge slippery slide warning toward Cloud Pad")
            if mother_surge_rem <= 16 and m["pad_state"] == 0:
                if _do_cape_glide_to(ctx, 3, label="mother_surge_to_pad", max_dist=128):
                    report["cape_glides"] += 1
                    continue
            ctx.step("", 2, step_size=2)
            continue

        # Wait for Mother's return animation (`mpat == 5`) to finish before stance captures
        mother_active = m["withdraw"] == 3 and m["mpat"] in (0, 1)
        if mother_active:
            if m["stance"] == 0 and m["st0"] == 0 and not low_seen and tick > 10:
                low_seen = True
                ctx.milestone("boss_aggro_mother_low", "Aggro Mother LOW warm gold stance spaced off 4x2 Cloud Pad")
            elif m["stance"] == 1 and m["st0"] == 0 and not high_seen:
                high_seen = True
                ctx.milestone("boss_aggro_mother_high", "Aggro Mother HIGH crimson flare at distant Y=$52..$60")
            if m["stance"] == 1:
                was_high_before_stagger = True

        # Detect stagger crash (especially from HIGH -> LOW!); hold the finishing blow if HIGH crimson flare hasn't been showcased yet
        if m["st0"] == 2:
            if not crash_seen and (high_seen or m["hp0"] > 1):
                crash_seen = True
                ctx.step("", 8, step_size=4)
                ctx.milestone("boss_aggro_stagger_crash", "Aggro Mother stagger crash down to LOW")
            if high_seen or m["hp0"] > 1:
                _sword_punish_staggered(ctx, 0, milestones_seen=milestones_seen)
                continue

        # Stay on drifting 4x2 Cloud Pad during Aggro Mother so Mirror Light homes cleanly onto distant HIGH/LOW Mother!
        # (Wait out Mother's Recover state if we haven't showcased her pre-HIGH surge warning yet so she triggers Manta_BankSlide bit6=1!)
        waiting_for_mother_surge = (
            not high_seen
            and m["ride"] == 1
            and m["hp0"] == 1
            and (m["st0"] in (3, 4) or (m["aggro_sep"] & 0x40) != 0)
        )
        if m["ride"] == 1 and m["pad_state"] == 0 and m["st0"] != 2 and not waiting_for_mother_surge and (not high_seen or m["pm0"] == 0):
            if _do_cape_glide_to(ctx, 3, label="aggro_mother_to_pad", max_dist=104):
                report["cape_glides"] += 1
                continue

        # Jump lightning strikes with Roc's Cape
        if 0 < m["bolt_tmr"] <= 14:
            ctx.step("X", 10, step_size=2)
            ctx.step("", 6, step_size=2)
            continue

        # Once Mother is down to 1 HP before HIGH stance, wait safely on Cloud Pad to showcase the 20f windup + distant HIGH blast!
        if high_seen or m["hp0"] > 1 or m["stance"] == 1:
            if _handle_mirror_light_and_orbs(ctx, m, preferred_target=0, milestones_seen=milestones_seen):
                if m["stance"] == 1 and m["ride"] == 3 and "aggro_high_pad_reflect" not in milestones_seen and m["shield_chg"] > 0:
                    milestones_seen.add("aggro_high_pad_reflect")
                    ctx.milestone("boss_aggro_high_pad_reflect", "Link reflecting distant HIGH Mother blast from 4x2 Cloud Pad")
                continue

        # Strip Mother's puffs with Gust Jar whenever she is LOW and close!
        if (high_seen or m["hp0"] > 1) and m["pm0"] != 0 and m["stance"] == 0 and tick % 12 == 0:
            puff = _find_active_puff(m, 0)
            if puff is not None:
                lx, ly = ctx.s.last["x"] + 8, ctx.s.last["y"] + 12
                if abs(puff["x"] - lx) + abs(puff["y"] - ly) <= 104:
                    _do_gust_jar_burst(ctx, _dir_toward(lx, ly, puff["x"], puff["y"]), hold_frames=20)
                    continue

        nudge = _button_to_keep_centered(ctx, m, deadzone=6)
        if nudge:
            ctx.step(nudge, 2, step_size=2)
        else:
            lx, ly = ctx.s.last["x"] + 8, ctx.s.last["y"] + 12
            _face_dir(ctx, _dir_toward(lx, ly, m["mx"], m["my"]))
            ctx.step("", 2, step_size=2)

    m_end = read_manta_state(ctx.s)
    log(f"After Stage 2C: hp=[{m_end['hp0']},{m_end['hp1']}] sanctuary={m_end['sanctuary']} low={low_seen} high={high_seen} crash={crash_seen}")
    sd_runner.require(m_end["hp0"] == 0 and m_end["hp1"] == 0,
                      f"Boss fight did not reach both Mantas defeated: hp=[{m_end['hp0']},{m_end['hp1']}]")
    report["phases_reached"].append({
        "stage": "2C_end",
        "hp": [m_end["hp0"], m_end["hp1"]],
        "sanctuary": m_end["sanctuary"],
        "low_seen": low_seen,
        "high_seen": high_seen,
        "crash_seen": crash_seen,
        "was_high_before_stagger": was_high_before_stagger,
    })
    ctx.keep_alive = False
    return report


# ---------------------------------------------------------------------------
# Act 3: Full Ending (Sanctuary Cloud -> 8th Essence Ring -> Lyra Sea $A4 KORL)
# ---------------------------------------------------------------------------

def run_act3_ending(ctx: ShowcaseContext) -> dict[str, Any]:
    ctx.s.phase = "ending_sanctuary_and_essence"
    log("Act 3: Sanctuary Cloud -> Heart Container -> 8th Essence Ring Ceremony -> Fast Lyra Sea $A4 Arrival")
    report: dict[str, Any] = {"ring_phases_seen": []}

    seen_ring: set[int] = set()
    seen_act4_finale = False
    mother_finale_snapped = False
    essence_ring_snapped = False
    farore_dialog_snapped = False
    plunge_snapped = False
    msg_hold = 0
    mod0e_hold = 0
    plunge_start_emu: int | None = None
    plunge_fadeout_emu: int | None = None

    for tick in range(1100):
        mod = ctx.s.last["module"]
        sub = ctx.s.last["submodule"]
        indoors = ctx.s.last["indoors"]
        area = ctx.s.r8(ADDR_AREA)
        bright = ctx.s.r8(ADDR_BRIGHT)

        # Arrived on Overworld $A4 Lyra Sea!
        if indoors == 0 and area == 0xA4:
            break

        # Capture Mother's 3-beat Action-4 death crescendo (160 -> 0) densely before Sanctuary Cloud!
        if indoors == 1 and ctx.s.last["room"] == 0x0096 and mod == 7 and sub == 0:
            blow_t = ctx.s.r8(ADDR_MANTA_BASE + 0x04)
            if blow_t > 0:
                if blow_t >= 100:
                    seen_act4_finale = True
                if seen_act4_finale and not mother_finale_snapped and 48 <= blow_t <= 92:
                    ctx.milestone("boss_mother_finale_burst", "Mother 3-beat Action-4 finale strobe and cascading explosions")
                    mother_finale_snapped = True
                ctx.step("", 2, step_size=2)
                continue

        # Track 8th Essence Ring Ceremony phases ($7F5F97)
        rphase = ctx.s.r8(ADDR_RING_PHASE)
        if rphase not in seen_ring and (rphase > 0 or mod == 0x16 or (mod == 7 and sub == 0x18)):
            seen_ring.add(rphase)
            report["ring_phases_seen"].append(rphase)
            log(f"Ending Ring Ceremony phase={rphase} mod=${mod:02X} sub=${sub:02X}")

        if mod == 7 and rphase == 4 and plunge_start_emu is None:
            plunge_start_emu = ctx.s.frame_count
        if plunge_start_emu is not None and plunge_fadeout_emu is None and bright == 0:
            plunge_fadeout_emu = ctx.s.frame_count

        if not essence_ring_snapped and rphase in (1, 2):
            ctx.step("", 16, step_size=4)
            ctx.milestone("ending_eighth_essence_ring", "8th Essence Ring Ceremony descending on Sanctuary Cloud")
            essence_ring_snapped = True
            continue

        if not plunge_snapped and mod == 7 and rphase == 4:
            ctx.step("", 10, step_size=2)
            ctx.milestone("ending_plunge_sky", "Sanctuary Cloud breaks as Link plunges toward Lyra Sea")
            plunge_snapped = True
            continue

        # Handle text boxes (Heart Container pickup or Farore ceremony hint): let viewer read, then tap A
        if mod == 0x0E or (rphase == 3 and ctx.s.r8(0x7E0200) != 0):
            msg_hold += 4
            if mod == 0x0E:
                mod0e_hold += 4
            else:
                mod0e_hold = 0
            if not farore_dialog_snapped and mod == 0x0E and rphase >= 3 and mod0e_hold >= 48:
                ctx.milestone("ending_farore_ceremony_msg", "8th Essence Fortress barrier message box on Sanctuary Cloud")
                farore_dialog_snapped = True
            if msg_hold >= 48 and (msg_hold % 20 == 0):
                ctx.step("A", 4, step_size=4)
            else:
                ctx.step("", 4, step_size=4)
            continue
        elif rphase == 3 and tick % 12 == 0:
            ctx.step("A", 4, step_size=4)
            continue
        else:
            msg_hold = 0
            mod0e_hold = 0

        # Before ceremony starts (module 7/0 on Sanctuary Cloud), steer smoothly toward any falling
        # Heart Container or 8th Essence ancilla ($29) if Link isn't already touching it
        if mod == 7 and sub == 0 and tick > 25:
            anc_types = ctx.s.block(0x7E0C4A, 10)
            anc_idx = next((i for i, t in enumerate(anc_types) if t == 0x29), None)
            if anc_idx is not None:
                ax = ctx.s.r8(0x7E0C04 + anc_idx) | (ctx.s.r8(0x7E0C18 + anc_idx) << 8)
                ay = ctx.s.r8(0x7E0BFA + anc_idx) | (ctx.s.r8(0x7E0C0E + anc_idx) << 8)
                lx, ly = ctx.s.last["x"], ctx.s.last["y"]
                if abs(ax - lx) > 6 or abs(ay - ly) > 6:
                    ctx.step(_dir_toward(lx, ly, ax, ay), 2, step_size=2)
                    continue

        ctx.step("", 4, step_size=4)

    sd_runner.require(
        ctx.s.last["indoors"] == 0 and ctx.s.r8(ADDR_AREA) == 0xA4,
        f"Did not reach OW $A4 Lyra Sea ending: indoors={ctx.s.last['indoors']} area=${ctx.s.r8(ADDR_AREA):02X}",
    )

    # OW $A4 Lyra Sea: measure fast transition + capture all 4 Round-2 arrival choreography stages!
    ctx.s.phase = "ending_lyra_sea_korl"
    log("Act 3B: OW $A4 Lyra Sea — Fast transition + Link splash + KoRL left approach + solo Farore glide & merge")

    a4_first_bright_emu: int | None = None
    a4_full_bright_emu: int | None = None
    stages_seen: list[int] = []
    splash_snapped = False
    boat_farore_snapped = False
    catch_land_snapped = False
    merge_snapped = False
    min_boat_off_x = 0
    max_farore_off_y = 0

    for _ in range(420):
        mod = ctx.s.last["module"]
        sub = ctx.s.last["submodule"]
        bright = ctx.s.r8(ADDR_BRIGHT)
        if mod == 9 and sub == 0 and bright > 0 and a4_first_bright_emu is None:
            a4_first_bright_emu = ctx.s.frame_count
        if mod == 9 and sub == 0 and bright == 0x0F and a4_full_bright_emu is None:
            a4_full_bright_emu = ctx.s.frame_count

        arr = read_arrive_state(ctx.s)
        st = arr["stage"]
        if st != 0 and (not stages_seen or stages_seen[-1] != st):
            stages_seen.append(st)
            log(f"OW $A4 arrival stage={st} tmr={arr['tmr']} dropY={arr['link_drop_y']} boatX={arr['boat_off_x']} farY={arr['farore_off_y']}")
        if arr["boat_off_x"] < min_boat_off_x:
            min_boat_off_x = arr["boat_off_x"]
        if arr["farore_off_y"] > max_farore_off_y:
            max_farore_off_y = arr["farore_off_y"]

        if mod == 9 and sub == 0 and bright == 0x0F:
            # Stage 1: Link splashed into Lyra Sea water (`link_drop_y == 0` right at splash)
            if st == 1 and not splash_snapped and arr["link_drop_y"] == 0:
                ctx.step("", 2, step_size=2)
                ctx.milestone("ending_a4_link_splash", "Link plunges into Lyra Sea with blue-white splash")
                splash_snapped = True
            # Stage 2: Empty KoRL hull sailing in from LEFT + solo Farore visibly descending below HUD with sparkles
            elif st == 2 and not boat_farore_snapped and arr["boat_off_x"] >= -24 and arr["farore_off_y"] <= 84:
                ctx.milestone("ending_a4_boat_farore_glide", "Empty KoRL hull approaches left as Farore glides down")
                boat_farore_snapped = True
            # Stage 4: KoRL caught Link facing RIGHT + Farore perched beside prow before sparkle-merge
            elif st == 4 and not catch_land_snapped and arr["tmr"] >= 12:
                ctx.milestone("ending_a4_korl_catch_farore", "KoRL catches Link right with Farore perched beside prow")
                catch_land_snapped = True
            # Stage 4 merge burst: Farore sparkle-merging cleanly aboard
            elif st == 4 and not merge_snapped and arr["tmr"] >= 35:
                ctx.milestone("ending_a4_farore_merge", "Farore sparkle-merges cleanly aboard King of Red Lions")
                merge_snapped = True

            # Choreography finished & released into full sailing control!
            if st == 0 and stages_seen:
                break

        step_n = 2 if (mod == 9 and sub == 0) else 4
        ctx.step("", step_n, step_size=step_n)

    # Verify immediate clean post-release sailing with zero enemy knock-off/clobber!
    sail_x0 = ctx.s.last["x"]
    ctx.step("Right", 24, step_size=2)
    sail_x1 = ctx.s.last["x"]
    ctx.step("", 18, step_size=2)
    ctx.milestone("ending_lyra_sea_korl", "Lyra Sea KoRL sailing freely after Farore merge")
    ctx.step("", 16, step_size=4)

    # Verify live OW $A4 HUD refresh + Polyhedral IRQ thread cleanup (#62)
    hud_irq = {
        "int_subsub_0200": ctx.s.r8(ADDR_INT_SUBSUB),
        "irq_thread_012a": ctx.s.r8(ADDR_IRQ_THREAD),
        "poly_1f00": ctx.s.r8(ADDR_POLY_1F00),
        "poly_1f0c": ctx.s.r8(ADDR_POLY_1F0C),
        "sram_max_hp": ctx.s.r8(ADDR_SRAM_MAX_HP),
        "sram_cur_hp": ctx.s.r8(ADDR_SRAM_CUR_HP),
        "hud_cache_cur_hp": ctx.s.r8(ADDR_HUD_CACHE_CUR_HP),
        "hud_cache_keys": ctx.s.r8(ADDR_HUD_CACHE_KEYS),
    }
    sd_runner.require(hud_irq["int_subsub_0200"] == 0, f"OW $A4 HUD frozen: $0200={hud_irq['int_subsub_0200']}")
    sd_runner.require(hud_irq["irq_thread_012a"] == 0, f"OW $A4 leaked IRQ thread: $012A={hud_irq['irq_thread_012a']}")
    sd_runner.require(hud_irq["poly_1f00"] == 0 and hud_irq["poly_1f0c"] == 0, f"OW $A4 leaked poly flags: {hud_irq}")
    sd_runner.require(
        hud_irq["sram_cur_hp"] == hud_irq["sram_max_hp"] and hud_irq["hud_cache_cur_hp"] == hud_irq["sram_max_hp"],
        f"OW $A4 hearts not refilled on HUD: {hud_irq}",
    )
    sd_runner.require(hud_irq["hud_cache_keys"] == 0xFF, f"OW $A4 dungeon key stuck on HUD: {hud_irq}")

    black_frames = (
        (a4_first_bright_emu - plunge_fadeout_emu)
        if (a4_first_bright_emu is not None and plunge_fadeout_emu is not None)
        else None
    )
    report["transition_timing"] = {
        "plunge_start_emu": plunge_start_emu,
        "plunge_fadeout_emu": plunge_fadeout_emu,
        "a4_first_bright_emu": a4_first_bright_emu,
        "a4_full_bright_emu": a4_full_bright_emu,
        "black_transition_frames": black_frames,
        "black_transition_seconds": round(black_frames / 60.0988, 3) if black_frames is not None else None,
    }
    report["a4_arrival"] = {
        "stages_seen": stages_seen,
        "min_boat_off_x": min_boat_off_x,
        "max_farore_off_y": max_farore_off_y,
        "post_release_dx": sail_x1 - sail_x0,
        "post_release_mounted": ctx.s.r8(ADDR_KORL_MOUNTED),
        "arrive_stage_end": read_arrive_state(ctx.s)["stage"],
    }
    report["a4_hud_and_irq"] = hud_irq
    report["final_area"] = f"${ctx.s.r8(ADDR_AREA):02X}"
    report["final_crystals"] = f"${ctx.s.r8(0x7EF37A):02X}"
    report["loomi_drop_tmr_end"] = ctx.s.r8(0x7ED48B)
    return report


# ---------------------------------------------------------------------------
# Main orchestration
# ---------------------------------------------------------------------------

def fast_cold_boot(session: sd_runner.SceneSession) -> None:
    """Fast title -> file select -> gameplay boot using 12-frame chunks (same pattern as d8_fractured_spire_ascent)."""
    def _step(count: int, btn: str = "") -> dict[str, Any]:
        info = session.b.get_rom_info()
        before = sd_runner.native.number(info["frameCount"])
        session.input(btn)
        try:
            sd_runner.require(session.b.send_command("FRAME", {"count": str(count)}).get("success"), "boot FRAME rejected")
            until = time.monotonic() + 12.0
            while time.monotonic() < until:
                after = sd_runner.native.number(session.b.get_rom_info()["frameCount"])
                if after >= before + count and session.paused():
                    break
                time.sleep(0.005)
            else:
                raise RuntimeError(f"boot FRAME({count}) timeout")
        finally:
            if btn:
                session.input("")
        session.frame_count = after
        session.last_advance = after - before
        return session.snap()

    session.frame_count = sd_runner.native.number(session.b.get_rom_info()["frameCount"])
    s = session.snap()
    for _ in range(260):
        bright = session.r8(ADDR_BRIGHT)
        if s["module"] in (7, 9) and s["submodule"] == 0 and bright == 0x0F:
            _step(8)
            return
        if s["module"] == 0x01:
            _step(4, "A")
            s = _step(8)
        elif s["module"] == 0x00:
            _step(4, "Start")
            s = _step(12)
        else:
            s = _step(12)
    raise RuntimeError(f"fast_cold_boot timed out: {s}")


def build_transition_audit_strip(video_src: Path, telemetry_path: Path, out_path: Path) -> Path | None:
    """Build a labeled contact sheet auditing TotT room transitions and Sanctuary Cloud plunge."""
    import subprocess as _sp
    from PIL import Image, ImageDraw

    if not video_src.is_file() or not telemetry_path.is_file():
        return None
    rows = [json.loads(line) for line in telemetry_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if not rows:
        return None

    # Locate exact transition anchors from telemetry
    anchors: list[tuple[str, list[int]]] = []

    def _first_vf(pred) -> int | None:
        for r in rows:
            vf = r.get("video_frame")
            if vf is not None and pred(r):
                return int(vf)
        return None

    # 1. $90 -> $91 arrival (end of sub=2 into sub=0)
    vf_91_scroll = _first_vf(lambda r: r["wram"].get("room") == 0x0091 and r["wram"].get("submodule") == 2)
    vf_91_land = _first_vf(lambda r: r["wram"].get("room") == 0x0091 and r["wram"].get("submodule") == 0)
    if vf_91_scroll is not None and vf_91_land is not None:
        anchors.append(("90->91", [vf_91_scroll - 2, vf_91_scroll + 4, vf_91_land - 4, vf_91_land - 1, vf_91_land, vf_91_land + 2, vf_91_land + 4, vf_91_land + 6]))

    # 2. $91 SW -> SE quad scroll (sub=1 -> sub=0)
    vf_q_start = _first_vf(lambda r: r["wram"].get("room") == 0x0091 and r["wram"].get("submodule") == 1)
    vf_q_end = _first_vf(lambda r: vf_q_start is not None and (r.get("video_frame") or 0) > vf_q_start and r["wram"].get("room") == 0x0091 and r["wram"].get("submodule") == 0)
    if vf_q_start is not None and vf_q_end is not None:
        mid = (vf_q_start + vf_q_end) // 2
        anchors.append(("91-quad", [vf_q_start - 2, vf_q_start + 8, mid, vf_q_end - 2, vf_q_end, vf_q_end + 4]))

    # 3. $A6 SW -> $A6 NW Big Key Door (sub=1 -> sub=0)
    vf_a6_nw = _first_vf(lambda r: r["wram"].get("room") == 0x00A6 and r["wram"].get("submodule") == 1)
    vf_a6_nw_end = _first_vf(lambda r: vf_a6_nw is not None and (r.get("video_frame") or 0) > vf_a6_nw and r["wram"].get("room") == 0x00A6 and r["wram"].get("submodule") == 0)
    if vf_a6_nw is not None and vf_a6_nw_end is not None:
        anchors.append(("A6-SW->NW", [vf_a6_nw - 2, vf_a6_nw + 8, vf_a6_nw_end, vf_a6_nw_end + 8]))

    # 4. $A6 NW hole drop -> $0096 holewarp fade-in & intro
    vf_drop_ms = _first_vf(lambda r: r.get("label") == "milestone:walkup_a6_nw_hole_drop")
    vf_96_start = _first_vf(lambda r: r["wram"].get("room") == 0x0096)
    vf_96_sub7 = _first_vf(lambda r: r["wram"].get("room") == 0x0096 and r["wram"].get("submodule") == 7)
    if vf_drop_ms is not None and vf_96_start is not None:
        anchors.append(("A6-hole->96", [vf_drop_ms - 6, vf_drop_ms, vf_drop_ms + 8, vf_96_start, vf_96_start + 12, vf_96_start + 32]))
    if vf_96_sub7 is not None:
        anchors.append(("A6->96-fade", [vf_96_sub7 + 16, vf_96_sub7 + 40, vf_96_sub7 + 64, vf_96_sub7 + 96, vf_96_sub7 + 120, vf_96_sub7 + 144]))

    # 5. Sanctuary Cloud plunge (around ending_plunge_sky milestone)
    vf_plunge = _first_vf(lambda r: r.get("label") == "milestone:ending_plunge_sky")
    if vf_plunge is not None:
        anchors.append(("Plunge", [vf_plunge - 10, vf_plunge - 6, vf_plunge - 2, vf_plunge, vf_plunge + 4, vf_plunge + 8, vf_plunge + 14, vf_plunge + 20]))

    wanted: list[tuple[str, int]] = []
    seen_vf: set[int] = set()
    for tag, vfs in anchors:
        for vf in vfs:
            if vf >= 0 and vf not in seen_vf:
                seen_vf.add(vf)
                wanted.append((tag, vf))
    if not wanted:
        return None

    tmp_dir = out_path.parent / "_trans_strip_tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    try:
        expr = "+".join(f"eq(n\\,{vf})" for _, vf in wanted)
        _sp.run(
            [
                "ffmpeg", "-y", "-v", "error", "-i", str(video_src),
                "-vf", f"select='{expr}'", "-fps_mode", "passthrough",
                str(tmp_dir / "f_%04d.png"),
            ],
            check=True,
        )
        extracted = sorted(tmp_dir.glob("f_*.png"))
        ordered = sorted(wanted, key=lambda x: x[1])
        pairs = list(zip(ordered, extracted))
        if not pairs:
            return None
        cols = 6
        tw, th, pad = 256, 224, 16
        nrows = (len(pairs) + cols - 1) // cols
        sheet = Image.new("RGB", (cols * tw, nrows * (th + pad)), (18, 20, 26))
        draw = ImageDraw.Draw(sheet)
        for idx, ((tag, vf), fp) in enumerate(pairs):
            r, c = divmod(idx, cols)
            im = Image.open(fp).convert("RGB")
            if im.size != (tw, th):
                im = im.resize((tw, th), Image.NEAREST)
            sheet.paste(im, (c * tw, r * (th + pad) + pad))
            draw.text((c * tw + 4, r * (th + pad) + 2), f"{tag} vf={vf}", fill=(255, 240, 120))
        sheet.save(out_path)
        return out_path
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def build_r5_mechanics_and_feel_strip(
    video_src: Path,
    telemetry_path: Path,
    v4_events: dict[str, Any],
    v5_audit: dict[str, Any],
    out_path: Path,
) -> Path | None:
    """Build a crisp native 256x224 contact strip showcasing Round-5 mechanics & feel:
    tight weakspot puffs on Mother's back, wider 4x2 plush Cloud Pad + clean Gale->Pad glide,
    Gale banking toward Cloud Pad with chevron/ring + slippery-slide + throw-off,
    Solo Aggro HIGH Mother distant mouth blast reflected from Cloud Pad, bare-only hit-flashes,
    Gale 48f burst, and Mother 3-beat finale."""
    import subprocess as _sp
    from PIL import Image, ImageDraw

    if not video_src.is_file() or not telemetry_path.is_file():
        return None
    rows = [json.loads(line) for line in telemetry_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if not rows:
        return None

    r96_rows = [r for r in rows if r.get("wram", {}).get("room") == 0x0096 and r.get("video_frame") is not None]

    wanted: list[tuple[str, int]] = []
    seen_vf: set[int] = set()

    def _first_vf(pred) -> int | None:
        for r in r96_rows:
            vf = int(r["video_frame"])
            if vf not in seen_vf and pred(r):
                return vf
        return None

    def _pick(lst: list[int], idx: int = 0) -> int | None:
        if not lst:
            return None
        # Try requested idx first, then any unused vf in the list so panels never collide!
        if len(lst) > idx and int(lst[idx]) not in seen_vf:
            return int(lst[idx])
        for v in lst:
            if int(v) not in seen_vf:
                return int(v)
        return None

    def _add(tag: str, vf: int | None) -> None:
        if vf is None or vf < 0 or vf in seen_vf:
            return
        seen_vf.add(vf)
        wanted.append((tag, int(vf)))

    # Row 1: Tight Weakspot Puffs, Armored Pop (No Flash), 4x2 Plush Cloud Pad & Clean Gale->Pad Glide
    _add(
        "Tight Eye Puffs",
        _first_vf(lambda r: r.get("phase") == "boss_calm_phase" and r["wram"].get("manta_pm0", 0) == 7 and r["wram"].get("manta_ride") == 1),
    )
    _add(
        "Armored Pop(NoFl)",
        _pick(v5_audit.get("armored_puff_pop_vfs", []), 0)
        or _first_vf(lambda r: r.get("phase") == "boss_calm_phase" and r["wram"].get("manta_pm0", 0) in (3, 5, 6)),
    )
    _add("Gale->Pad Glide", _pick(v5_audit.get("gale_to_pad_glide_vfs", []), 0))
    _add("Pad Touchdown", _pick(v5_audit.get("gale_to_pad_land_vfs", []), 0))
    _add(
        "4x2 Plush Pad",
        _first_vf(
            lambda r: r.get("phase") in ("boss_storm_gale_solo", "boss_aggro_mother")
            and r["wram"].get("manta_ride") == 3
            and not (1 <= r["wram"].get("manta_bolt_tmr", 0) <= 8)
        ),
    )
    _add(
        "Stagger Reticle",
        _pick(v4_events.get("stagger_mother_vfs", []), 1)
        or _pick(v4_events.get("stagger_gale_vfs", []), 1)
        or _pick(v4_events.get("stagger_mother_vfs", []), 0),
    )

    # Row 2: Gale Bank-Toward-Pad Chevron/Ring + Slippery Slide Escape + Throw-Off Reaction
    gale_slides = v5_audit.get("gale_bank_slide_vfs", [])
    _add("Gale Bank Cue", _pick(gale_slides, 1) or _pick(gale_slides, 0))
    _add("Slippery Slide", _pick(gale_slides, 4) or _pick(gale_slides, 2))
    _add("Slide->Pad Leap", _pick(v5_audit.get("gale_bank_escape_vfs", []), 0))
    gale_throws = v5_audit.get("gale_bank_throw_vfs", [])
    th0 = _pick(gale_throws, 0)
    if th0 is not None:
        _add("Gale Pre-Throw", max(0, th0 - 4))
        _add("Gale Throw-Off!", th0)
        _add("Throw Recovery", th0 + 10)
    else:
        _add("Gale Dive Tell", _pick(v4_events.get("gale_dive_tell_vfs", []), 0))
        _add("Floor->Gale Cue", _pick(v4_events.get("withdraw_cue_vfs", []), 1))
        _add("Storm Bolt Warn", _pick(v4_events.get("storm_bolt_warn_vfs", []), 0))

    # Row 3: Solo Aggro HIGH Mother Distant Mouth Blast, Cloud Pad Reflect & Bare-Only Hit-Flashes
    _add(
        "Mother HIGH Dist",
        _first_vf(
            lambda r: r.get("phase") == "boss_aggro_mother"
            and r["wram"].get("manta_stance") == 1
            and r["wram"].get("manta_st0") == 0
        ),
    )
    _add(
        "HIGH Mouth Blast",
        _pick(v5_audit.get("solo_aggro_high_cast_vfs", []), 0)
        or _first_vf(
            lambda r: r.get("phase") == "boss_aggro_mother"
            and r["wram"].get("manta_stance") == 1
            and r["wram"].get("manta_ecl_tmr", 0) > 20
        ),
    )
    _add(
        "Pad Reflect",
        _pick(v5_audit.get("solo_aggro_pad_reflect_vfs", []), 0)
        or _pick(v4_events.get("shield_chg_vfs", []), 0),
    )
    _add(
        "Mother Bare Flash",
        _pick(v4_events.get("mother_flash_on_vfs", []), 0)
        or _first_vf(lambda r: r["wram"].get("manta_pm0") == 0 and r["wram"].get("manta_flash0", 0) > 0),
    )
    _add(
        "Gale Bare Flash",
        _pick(v4_events.get("gale_flash_on_vfs", []), 1)
        or _pick(v4_events.get("gale_flash_on_vfs", []), 0)
        or _first_vf(lambda r: r["wram"].get("manta_pm1") == 0 and r["wram"].get("manta_flash1", 0) > 0),
    )
    _add(
        "Mother Surge Cue",
        _pick(v5_audit.get("mother_surge_slide_vfs", []), 1)
        or _pick(v5_audit.get("mother_surge_slide_vfs", []), 0)
        or _pick(v4_events.get("stance_windup_vfs", []), 1)
        or _pick(v4_events.get("withdraw_cue_vfs", []), 0),
    )

    # Row 4: Multi-Beat Death FX (Gale 48f radial bursts + Mother 3-beat Action-4 finale)
    gd_vf = v4_events.get("gale_death_vf")
    if gd_vf is not None:
        _add("Gale Death +4f", gd_vf + 4)
        _add("Gale Death +18f", gd_vf + 18)

    mf_samples = v4_events.get("mother_finale_samples") or []
    act4_vf = next((int(s["vf"]) for s in mf_samples if s.get("blow", 0) >= 100), None)
    act4_samples = [s for s in mf_samples if act4_vf is None or int(s["vf"]) >= act4_vf]

    def _near_blow(lo: int, hi: int) -> int | None:
        for s in act4_samples:
            if lo <= s.get("blow", 0) <= hi:
                return int(s["vf"])
        return None

    mf_base = act4_vf or v4_events.get("mother_finale_start_vf")
    _add("Mother Beat1", _near_blow(115, 155) or (mf_base + 20 if mf_base else None))
    _add("Mother Beat2", _near_blow(55, 95) or (mf_base + 80 if mf_base else None))
    _add("Mother Detonate", _near_blow(28, 41) or (mf_base + 122 if mf_base else None))
    _add("Sanctuary Cloud", _first_vf(lambda r: r["wram"].get("manta_hp0") == 0 and r["wram"].get("manta_blow_timer") == 0 and r["wram"].get("manta_sanctuary") == 1))

    if not wanted:
        return None

    tmp_dir = out_path.parent / "_r5_strip_tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    try:
        unique_sorted_vfs = sorted({vf for _, vf in wanted})
        expr = "+".join(f"eq(n\\,{vf})" for vf in unique_sorted_vfs)
        _sp.run(
            [
                "ffmpeg", "-y", "-v", "error", "-i", str(video_src),
                "-vf", f"select='{expr}'", "-fps_mode", "passthrough",
                str(tmp_dir / "f_%04d.png"),
            ],
            check=True,
        )
        extracted = sorted(tmp_dir.glob("f_*.png"))
        vf_to_path = {vf: fp for vf, fp in zip(unique_sorted_vfs, extracted)}
        panels = [(tag, vf, vf_to_path[vf]) for tag, vf in wanted if vf in vf_to_path]
        if not panels:
            return None
        cols = 6
        tw, th, pad = 256, 224, 16
        nrows = (len(panels) + cols - 1) // cols
        sheet = Image.new("RGB", (cols * tw, nrows * (th + pad)), (18, 20, 26))
        draw = ImageDraw.Draw(sheet)
        for idx, (tag, vf, fp) in enumerate(panels):
            r, c = divmod(idx, cols)
            im = Image.open(fp).convert("RGB")
            if im.size != (tw, th):
                im = im.resize((tw, th), Image.NEAREST)
            sheet.paste(im, (c * tw, r * (th + pad) + pad))
            draw.text((c * tw + 4, r * (th + pad) + 2), f"{tag} vf={vf}", fill=(120, 240, 255))
        sheet.save(out_path)
        return out_path
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--rom", type=Path, required=True, help="Path to combined private patched ROM (oos168x.sfc)")
    ap.add_argument("--seed-srm", type=Path, default=DEFAULT_SEED_SRM, help="8192-byte seed SRM")
    ap.add_argument("--load-state", type=Path, default=None, help="Optional pre-recording .mss checkpoint to skip boot")
    ap.add_argument("--out", type=Path, required=True, help="Primary run/work directory")
    ap.add_argument("--ready-dir", type=Path, default=None, help="ReadyToPost mirror directory")
    ap.add_argument("--afs-dir", type=Path, default=None, help="AFS headless_runs mirror directory")
    ap.add_argument("--brain-dir", type=Path, default=None, help="Artifact brain dir for milestone PNG copies")
    ap.add_argument("--brain-prefix", default="d8_v5_", help="Filename prefix for brain milestone PNG copies")
    ap.add_argument("--video-name", default="d8_farore_walkup_boss_ending_v5_3x.mp4", help="Output MP4 filename")
    ap.add_argument("--telemetry-every", type=int, default=2, help="Telemetry snapshot cadence in step chunks (default 2)")
    ap.add_argument("--cpu-sample-every", type=int, default=2, help="CPU PC hotspot sample cadence in step chunks (default 2)")
    args = ap.parse_args(argv)

    rom = args.rom.resolve()
    sd_runner.require(rom.is_file(), f"ROM not found: {rom}")
    sd_runner.require(args.seed_srm.is_file(), f"Seed SRM not found: {args.seed_srm}")

    work = args.out.resolve()
    work.mkdir(parents=True, exist_ok=True)
    mp4_path = work / args.video_name
    owner = f"d8-showcase-{os.getpid()}"
    owner_file = work / "owner"
    owner_file.write_text(json.dumps({"owner": owner}) + "\n", encoding="utf-8")

    t0 = time.monotonic()
    mesen: sd_runner.PrivateMesen | None = None
    session: sd_runner.SceneSession | None = None
    recorder: sd_runner.Recorder | None = None
    telemetry: qa_pix.TelemetryRecorder | None = None
    summary: dict[str, Any] = {
        "passed": False,
        "rom": str(rom),
        "rom_sha256": hashlib.sha256(rom.read_bytes()).hexdigest(),
        "seed_srm": str(args.seed_srm),
        "work": str(work),
        "video": str(mp4_path),
    }

    try:
        mesen = sd_runner.PrivateMesen(rom, work, args.seed_srm, owner)
        # Copy build receipt beside private scene.sfc if present so rom_guard stays happy
        receipt_src = rom.with_suffix(".build.json")
        if receipt_src.is_file():
            shutil.copy2(receipt_src, mesen.rom.with_suffix(".build.json"))

        log(f"Launching owned headless Mesen2-OOS ({mesen.name}, normal QoS without taskpolicy -b)...")
        mesen._launched = True
        launch_cmd = [
            "bash", str(sd_runner.LAUNCHER), "--headless",
            "--no-save-settings", "--no-copy-settings", "--no-register", "--no-seed-project-states",
            "--no-state-set", "--instance", mesen.name, "--owner", mesen.owner,
            "--home", str(mesen.profile), "--socket", mesen.socket,
            "--rom", str(mesen.rom), "--app", str(sd_runner.APP),
        ]
        with (mesen.work / "launch.log").open("w") as out_f:
            import subprocess as _sp
            _sp.run(launch_cmd, cwd=REPO, stdout=out_f, stderr=_sp.STDOUT, check=True, timeout=30)
        for _ in range(200):
            if mesen.status.exists():
                break
            time.sleep(0.1)
        else:
            raise RuntimeError(f"Mesen status file {mesen.status} never appeared")
        mesen.pid = int(json.loads(mesen.status.read_text())["pid"])
        sd_runner.require(sd_runner._owned(mesen.pid, mesen.rom), f"pid {mesen.pid} is not our headless Mesen")
        bridge, sha1 = sd_runner._connect(mesen)

        s_args = SimpleNamespace(
            socket=mesen.socket,
            pid=mesen.pid,
            status_file=mesen.status,
            owner_file=owner_file,
            owner=owner,
            rom_sha1=sha1,
            output=work,
        )
        session = sd_runner.SceneSession(s_args, bridge, work / "frames.jsonl")
        session.deadline = time.monotonic() + 860
        session.check_owner()

        if args.load_state is not None and args.load_state.is_file():
            log(f"Loading pre-recording checkpoint: {args.load_state}")
            sd_runner.require(bridge.load_state(path=str(args.load_state.resolve())), f"load_state failed: {args.load_state}")
            sd_runner._pause_settled(bridge)
            session.frame_count = sd_runner.native.number(bridge.get_rom_info()["frameCount"])
            session.snap()
        else:
            # Boot seed SRM -> D8 Entrance $29 -> Room $0090
            log("Fast cold booting seed SRM to gameplay...")
            fast_cold_boot(session)

            # Pre-recording setup: 7 essences ($7F), Roc's Cape Lv2 on X, Gust Jar on Y, Mirror Shield Lv3,
            # 20 hearts, full magic, fresh $90/$91/$96 room flags & $A6 doors unlocked
            log("Applying pre-recording D8 loadout (7 essences, Roc's Cape Lv2 on X, Gust Jar on Y, Mirror Shield Lv3)...")
            sd_runner._poke(
                session,
                [
                    (0x7EF34D, "u8", 2),       # Roc's Cape Lv2
                    (0x7EF3AE, "u8", 1),       # Gust Jar owned
                    (0x7EF35A, "u8", 3),       # Mirror Shield Lv3
                    (0x7EF3BB, "u8", 0x11),    # X button = Roc's Cape ($11)
                    (0x7EF3B9, "u8", 1),       # Item binding version
                    (0x7EF36C, "u8", 160),     # Max HP = 20 hearts
                    (0x7EF36D, "u8", 160),     # Current HP = 20 hearts
                    (0x7EF36E, "u8", 0x80),    # Full magic
                    (0x7EF37A, "u8", 0x7F),    # 7 prior essences (D8 8th Essence not yet earned)
                    (0x7EF3CC, "u8", 0),       # No legacy follower
                    (0x7EF3CA, "u8", 0),       # Light/Sky world
                    (0x7E0FFF, "u8", 0),
                    (0x7E02B2, "u8", 0),       # No mask equipped
                    (0x7E00BC, "u8", 0x10),    # Normal Link GFX bank
                    (0x7EF000 + 0x90 * 2, "u16", 0),
                    (0x7EF000 + 0x91 * 2, "u16", 0),
                    (0x7EF580 + 0x91 * 2, "u16", 0),
                    (0x7EF000 + 0x96 * 2, "u16", 0),
                    (0x7EF14C, "u16", 0xF000), # $A6 doors open
                    (0x7E0402, "u16", 0xF000),
                    (0x7EF366, "u8", 0xFF),    # Big Keys owned
                    (0x7EF367, "u8", 0xFF),
                ],
                "d8_loadout",
            )
            # Enter D8 Entrance $29 -> Room $0090
            sd_runner._load_entrance(session, 0x29)
            sd_runner.require(session.last["room"] == 0x0090, f"Expected room $0090, got ${session.last['room']:04X}")
            # Wait for full brightness & Mode $01 skylight NMI upload to settle before opening menu
            sd_runner._wait(session, lambda v: session.r8(ADDR_BRIGHT) == 0x0F, 180, "room $90 bright")
            session.hold("", 16)

            # Equip Gust Jar ($1D) cleanly onto Y (writing both $0202 & $02B7 and refreshing HUD via menu open/close)
            sd_runner._poke(session, [(ADDR_EQUIPPED_Y, "u8", 0x1D), (ADDR_MENU_Y, "u8", 0x1D)], "equip_gust_y")
            for _ in range(3):
                session.advance("Start", 4)
                session.hold("", 8)
                if session.last["module"] == 0x0E:
                    break
            sd_runner._wait(session, lambda v: v["module"] == 0x0E and session.r8(0x7E0200) == 4, 240, "Items menu")
            session.hold("", 10)
            session.advance("Start", 4)
            sd_runner._wait(session, lambda v: v["module"] == 7 and v["submodule"] == 0, 240, "Menu closed")
            session.hold("", 8)
            sd_runner.require(session.r8(ADDR_EQUIPPED_Y) == 0x1D, f"Gust Jar Y equip failed: ${session.r8(ADDR_EQUIPPED_Y):02X}")

            # Save pre-recording checkpoint so any re-takes skip cold boot in 1 second!
            ckpt_path = work / "pre_record_d8_ready.mss"
            if bridge.save_state(path=str(ckpt_path)):
                log(f"Saved pre-recording checkpoint: {ckpt_path}")

        # Attach CPU Profiler, OAM Monitor, Pixel Inspector, TelemetryRecorder, and 3x Native AVI+WAV Recorder!
        sym_tbl = qa_cpu.SymbolTable.discover(rom_path=rom, repo_root=REPO)
        log(f"Loaded {len(sym_tbl)} symbols for CPU hotspot resolution.")
        session.cpu_profiler = qa_cpu.CpuProfiler(symbols=sym_tbl, sample_cpu_every=args.cpu_sample_every)
        oam_monitor = qa_items.OamMonitor(every=1)
        pixel_inspector = qa_pix.VideoPixelInspector(hud_height=36)
        telemetry = qa_pix.TelemetryRecorder(work / "telemetry.jsonl")
        recorder = sd_runner.Recorder(work, mp4_path, scale=3)
        ctx = ShowcaseContext(
            session, telemetry, pixel_inspector,
            oam_monitor=oam_monitor, telemetry_every=args.telemetry_every,
        )

        log(f"Starting native 256x224 AVI+WAV recording -> {mp4_path.name} (3x 768x672 @ 60fps)")
        recorder.start(session)
        session.recorder = recorder

        # Execute full continuous take: Walkup -> Boss Fight -> Ending!
        summary["act1_walkup"] = run_act1_walkup(ctx)
        summary["act2_boss"] = run_act2_boss_fight(ctx)
        summary["act3_ending"] = run_act3_ending(ctx)

        # Stop recorder cleanly before shutting down Mesen2
        log("Stopping recording & shutting down headless Mesen2...")
        recorder.stop(session)
        session.recorder = None
        telemetry.close()
        telemetry = None
        mesen.stop()

        # Offline muxing (AVI + WAV -> 768x672 AAC MP4) + probe check
        log("Muxing 3x nearest-neighbor 768x672 @ 60fps AAC MP4...")
        rec_report = recorder.finish()
        summary["record"] = rec_report
        summary["mp4_probe"] = qa_pix.probe_video(mp4_path)

        # Write CPU Profile report
        log("Writing CPU profile report...")
        cpu_json, cpu_md = session.cpu_profiler.write_reports(work)
        cpu_summary = session.cpu_profiler.report(include_timeline=False)["summary"]
        summary["cpu_profile"] = {
            "json": str(cpu_json),
            "md": str(cpu_md),
            "summary": cpu_summary,
        }

        # Write OAM Monitor, $7E0AA1 BGSET1 invariant, & $7E04A0 floor-banner suppression summary
        summary["oam_monitor"] = oam_monitor.report()
        summary["bgset1_invariant"] = {
            "baseline": ctx.bgset1_baseline,
            "drift_count": len(ctx.bgset1_drift_events),
            "drifts": ctx.bgset1_drift_events[:20],
        }
        summary["room96_floor_banner_invariant"] = {
            "banner_events": len(ctx.room96_floor_banner_events),
            "events": ctx.room96_floor_banner_events[:20],
            "intro_holewarp_banner_events": len(ctx.room96_intro_holewarp_banner_events),
        }
        summary["hp_refills"] = ctx.hp_refills
        # Compute Round-4 & Round-5 combat feel, FX & audit summary metrics
        glide_acts = [a for a in ctx.action_log if a.get("action") == "rocs_cape_glide_to"]
        glide_landed = sum(1 for a in glide_acts if a.get("landed"))
        ct_tot = max(1, ctx.v4_events["combat_ticks_total"])
        ctx.v4_events["cape_glide_attempts"] = len(glide_acts)
        ctx.v4_events["cape_glide_landed"] = glide_landed
        ctx.v4_events["cape_glide_success_pct"] = round(100.0 * glide_landed / max(1, len(glide_acts)), 1)
        ctx.v4_events["combat_ride0_pct"] = round(100.0 * ctx.v4_events["combat_ride0_ticks"] / ct_tot, 1)
        ctx.v4_events["combat_pit_fall_count"] = len(ctx.v4_events["combat_pit_falls"])
        ctx.v4_events["combat_damage_spike_count"] = len(ctx.v4_events["combat_damage_spikes"])
        ctx.v4_events["sp4_untouched"] = len(ctx.v4_events["sp4_mutations"]) == 0
        summary["v4_feel_and_fx"] = ctx.v4_events

        v5 = ctx.v5_audit
        v5["sp4_untouched"] = ctx.v4_events["sp4_untouched"]
        v5["cape_glide_attempts"] = len(glide_acts)
        v5["cape_glide_landed"] = glide_landed
        v5["cape_glide_success_pct"] = ctx.v4_events["cape_glide_success_pct"]
        aggro_casts = v5.get("solo_aggro_casts", [])
        fire_casts = [c for c in aggro_casts if c["kind"] in ("eclipse_beam", "orb")]
        if fire_casts:
            v5["solo_aggro_min_dist_on_cast"] = min(c["dist_from_link"] for c in fire_casts)
            v5["solo_aggro_min_pad_dist_on_cast"] = min(c["dist_from_pad"] for c in fire_casts)
            hi_casts = [c for c in fire_casts if c["stance"] == 1]
            if hi_casts:
                v5["solo_aggro_high_min_dist_on_cast"] = min(c["dist_from_link"] for c in hi_casts)
                v5["solo_aggro_high_cast_rel_y_range"] = [
                    min(c["mother_rel_y"] for c in hi_casts),
                    max(c["mother_rel_y"] for c in hi_casts),
                ]
        elif aggro_casts:
            v5["solo_aggro_min_dist_on_cast"] = min(c["dist_from_link"] for c in aggro_casts)
            v5["solo_aggro_min_pad_dist_on_cast"] = min(c["dist_from_pad"] for c in aggro_casts)
        summary["v5_r5_audit"] = v5
        summary["milestones"] = ctx.milestones
        summary["actions"] = ctx.action_log

        # Run offline Video Pixel-Inspection Audit joined with full OAM/WRAM/Farore/Boss telemetry
        log("Running full-video pixel-inspection audit joined with telemetry.jsonl...")
        video_src = recorder.avi if recorder.avi.is_file() else mp4_path
        pa_rep = qa_pix.audit_video_with_telemetry(
            video_src,
            work / "telemetry.jsonl",
            work,
            sample_every=1,
            inspector=pixel_inspector,
        )
        summary["pixel_audit"] = {
            "passed": pa_rep["passed"],
            "json": pa_rep["json_path"],
            "md": pa_rep["md_path"],
            "summary": pa_rep["summary"],
            "contact_sheets": pa_rep.get("contact_sheets", []),
            "milestone_contact_sheet": pa_rep.get("milestone_contact_sheet"),
            "video_frames_decoded": pa_rep.get("video_frames_decoded"),
            "telemetry_frames_matched": pa_rep.get("telemetry_frames_matched"),
        }

        # Build labeled TotT transition & Sanctuary Cloud plunge audit strip
        log("Building TotT transition & plunge audit strip...")
        trans_strip = build_transition_audit_strip(
            video_src,
            work / "telemetry.jsonl",
            work / "transition_audit_strip.png",
        )
        summary["transition_audit_strip"] = str(trans_strip) if trans_strip else None

        # Build labeled Round-5 mechanics & feel contact strip
        log("Building Round-5 mechanics & feel contact strip...")
        r5_strip = build_r5_mechanics_and_feel_strip(
            video_src,
            work / "telemetry.jsonl",
            ctx.v4_events,
            ctx.v5_audit,
            work / "r5_mechanics_and_feel_strip.png",
        )
        summary["r5_mechanics_and_feel_strip"] = str(r5_strip) if r5_strip else None

        # Mirror deliverables to ReadyToPost, AFS headless_runs, and brain artifact dir
        artifacts_to_copy = [
            mp4_path,
            cpu_json,
            cpu_md,
            Path(pa_rep["json_path"]),
            Path(pa_rep["md_path"]),
        ]
        if pa_rep.get("milestone_contact_sheet"):
            artifacts_to_copy.append(Path(pa_rep["milestone_contact_sheet"]))
        if trans_strip is not None and trans_strip.is_file():
            artifacts_to_copy.append(trans_strip)
        if r5_strip is not None and r5_strip.is_file():
            artifacts_to_copy.append(r5_strip)
        for cs in pa_rep.get("contact_sheets", []):
            artifacts_to_copy.append(Path(cs))

        mirrored: dict[str, list[str]] = {}
        for key, dest_dir in (("ready_dir", args.ready_dir), ("afs_dir", args.afs_dir)):
            if dest_dir is None:
                continue
            dest = dest_dir.resolve()
            dest.mkdir(parents=True, exist_ok=True)
            copied: list[str] = []
            for src in artifacts_to_copy:
                if src.is_file():
                    dst = dest / src.name
                    if dst.resolve() != src.resolve():
                        shutil.copy2(src, dst)
                    copied.append(str(dst))
            mirrored[key] = copied

        brain_milestones: list[dict[str, str]] = []
        if args.brain_dir is not None:
            bdir = args.brain_dir.resolve()
            bdir.mkdir(parents=True, exist_ok=True)
            pfx = args.brain_prefix
            for ms in ctx.milestones:
                src = Path(ms["path"])
                if src.is_file():
                    dst = bdir / f"{pfx}{src.name}"
                    shutil.copy2(src, dst)
                    brain_milestones.append({"path": str(dst), "caption": ms["caption"]})
            if pa_rep.get("milestone_contact_sheet"):
                ms_sheet = Path(pa_rep["milestone_contact_sheet"])
                if ms_sheet.is_file():
                    dst = bdir / f"{pfx}milestone_contact_sheet.png"
                    shutil.copy2(ms_sheet, dst)
                    brain_milestones.append({"path": str(dst), "caption": "Milestone contact sheet"})
            if trans_strip is not None and trans_strip.is_file():
                dst = bdir / f"{pfx}transition_audit_strip.png"
                shutil.copy2(trans_strip, dst)
                brain_milestones.append({"path": str(dst), "caption": "TotT transition and plunge audit strip"})
            if r5_strip is not None and r5_strip.is_file():
                dst = bdir / f"{pfx}r5_mechanics_and_feel_strip.png"
                shutil.copy2(r5_strip, dst)
                brain_milestones.append({"path": str(dst), "caption": "Round-5 weakspot puffs, 4x2 pad, Gale bank/throw, HIGH Aggro, bare flashes & deaths"})
        summary["mirrored"] = mirrored
        summary["brain_milestones"] = brain_milestones
        summary["passed"] = True
        summary["duration_s"] = round(time.monotonic() - t0, 2)
        log(f"COMPLETE in {summary['duration_s']}s! frames={pa_rep.get('video_frames_decoded')}, "
            f"cpu_lag={cpu_summary.get('lag_frames')}, pixel_errors={pa_rep['summary'].get('errors')}, "
            f"pixel_warnings={pa_rep['summary'].get('warnings')}")
        return 0

    finally:
        if telemetry is not None:
            try:
                telemetry.close()
            except BaseException:
                pass
        if session is not None:
            try:
                session.input("")
            except BaseException:
                pass
            if recorder is not None and recorder.active:
                try:
                    recorder.stop(session)
                except BaseException:
                    pass
            try:
                session.log.close()
            except BaseException:
                pass
        if mesen is not None:
            try:
                mesen.stop()
            except BaseException:
                pass
            # Always clean up temporary Mesen2 profile/ directory after runs!
            if mesen.profile.exists():
                shutil.rmtree(mesen.profile, ignore_errors=True)
            # Clean up private scene.sfc copy to save disk space
            for tmp_file in (mesen.rom, mesen.rom.with_suffix(".build.json")):
                if tmp_file.exists():
                    tmp_file.unlink(missing_ok=True)
        summary["duration_s"] = round(time.monotonic() - t0, 2)
        summary_text = json.dumps(summary, indent=2, default=str) + "\n"
        (work / "summary.json").write_text(summary_text, encoding="utf-8")
        # Also mirror summary.json if ready/afs dirs were provided
        for dest_dir in (args.ready_dir, args.afs_dir):
            if dest_dir is not None and dest_dir.is_dir():
                shutil.copy2(work / "summary.json", dest_dir / "summary.json")


if __name__ == "__main__":
    raise SystemExit(main())

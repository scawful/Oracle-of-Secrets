#!/usr/bin/env python3
"""End-to-end D8 Fractured Spire walkup + Twin Cloud Mantas boss fight + ending showcase driver (v6).

Runs inside an owned headless Mesen2-OOS session (invoke via
`Scripts/Agents/native_session.py run --lane mesen ...`) and produces:
  1. Smooth watchable 3x nearest-neighbor 768x672 @ 60.099fps AAC MP4 video
     (native Mesen 256x224 ZMBV AVI + 48kHz stereo WAV muxed via ffmpeg).
  2. SNES CPU profile (`cpu_profile.json` + `cpu_profile.md`): NMI lag frames &
     streaks, BossKit load/scanline peaks, and MLB-symbolized PC hotspots.
  3. Video pixel-inspection debugging report (`pixel_audit.json`, `pixel_audit.md`,
     `milestone_contact_sheet.png`, and annotated `anomaly_contact_sheet_*.png`)
     joined frame-accurately with OAM + WRAM + Farore + Boss telemetry.
  4. Round-6 natural playstyle showcase & proof artifacts:
     - `r6_mechanics_and_feel_strip.png`
     - `transition_audit_strip.png`
     - `d8_fun_factor_comparison.md` (v3 -> v4 -> v5 -> v6 benchmark)
     - `v6_r6_audit` in `summary.json`

Always cleans up its private Mesen2 `profile/` directory after the run.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import math
import os
import shutil
import subprocess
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
ADDR_INC_VRAM_0412 = 0x7E0412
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
ADDR_CRYSTALS = 0x7EF37A

ADDR_SPR_YL = 0x7E0D00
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
ADDR_D8FX_BASE = 0x7FA1B0
ADDR_D8FX_LEN = 0x16  # $7FA1B0..$7FA1C5 (GalePalState .. BreakX/Y)
ADDR_CGRAM_BG2_R5_LIVE = 0x7EC5A0
ADDR_CGRAM_OBJ_LIVE = 0x7EC600
EXPECTED_SP4_CF = ["$3B53", "$14A5", "$1F5F", "$1237"]

# OAM tile constants (Sprites/Bosses/d8_boss_tables.asm)
PUFF_OAM_TILES = (0xA0, 0xA2, 0xA4)
PAD_OAM_TILES = (0xC0, 0xC2, 0xC4, 0xC6)
SANCTUARY_OAM_TILES = (0xC0, 0xC2, 0xC4, 0xC6, 0xCA, 0xCC)

DIR_TO_BUTTON = {0: "Up", 2: "Down", 4: "Left", 6: "Right"}
BUTTON_TO_DIR = {"Up": 0, "Down": 2, "Left": 4, "Right": 6}
DPAD_BUTTONS = ("Up", "Down", "Left", "Right")
COMBAT_PHASES = ("boss_calm_phase", "boss_storm_gale_solo", "boss_aggro_mother")


def log(msg: str) -> None:
    print(f"[d8-showcase] {msg}", file=sys.stderr, flush=True)


def _u16(buf: bytes, off: int) -> int:
    return buf[off] | (buf[off + 1] << 8)


def _s8(val: int) -> int:
    return val - 256 if val >= 128 else val


def _extract_dpad_tuple(button: str) -> tuple[str, ...]:
    if not button:
        return ()
    parts = [p.strip() for p in button.split(",") if p.strip() in DPAD_BUTTONS]
    return tuple(sorted(set(parts)))


def read_manta_state(session: sd_runner.SceneSession) -> dict[str, Any]:
    """Read the entire $7ED400..$7ED4FF Twin Cloud Mantas block in one socket call."""
    b = session.block(ADDR_MANTA_BASE, ADDR_MANTA_LEN)
    orbs = []
    for i in range(3):
        orbs.append({
            "slot": i,
            "state": b[0x3E + i],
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
        "mpos_x": _u16(b, 0xC6),
        "mpos_y": _u16(b, 0xC8),
        "gpos_x": _u16(b, 0xCA),
        "gpos_y": _u16(b, 0xCC),
        "pad_state": b[0xD1],
        "air_from": b[0xD5],
        "intro_step": b[0xD6],
        "dive_t": b[0xD8],
        "tink_tmr": b[0xDF],
        "tink_x": _u16(b, 0xE0),
        "tink_y": _u16(b, 0xE2),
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


def read_d8fx_state(session: sd_runner.SceneSession) -> dict[str, int]:
    """Read D8Fx WRAM slice ($7FA1B0..$7FA1C5) in one socket call."""
    b = session.block(ADDR_D8FX_BASE, ADDR_D8FX_LEN)
    return {
        "gale_pal_state": b[0x00],
        "gale_death_tmr": b[0x01],
        "pop_spark_tmr": b[0x06],
        "hit_spark_tmr": b[0x0B],
        "tink_kind": b[0x10],  # $7FA1C0: 0=metal clink, 1=armored cloud deflect
        "break_tmr": b[0x11],  # $7FA1C1: 16->0 radial shield break burst
        "break_x": _u16(b, 0x12),
        "break_y": _u16(b, 0x14),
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
    """Read live CGRAM shadow OBJ SP-0 C..F ($7EC618..$7EC61F), SP-3, & SP-4 C..F ($7EC698..$7EC69F)."""
    b = session.block(ADDR_CGRAM_OBJ_LIVE, 0xA0)
    sp0 = [f"${_u16(b, 0x18 + i * 2):04X}" for i in range(4)]
    sp3 = [f"${_u16(b, 0x60 + i * 2):04X}" for i in range(16)]
    sp4 = [f"${_u16(b, 0x98 + i * 2):04X}" for i in range(4)]
    return {"sp0_c_f": sp0, "sp3_2_11": sp3[2:12], "sp4_c_f": sp4}


def read_bg2_row5_pal(session: sd_runner.SceneSession) -> list[str]:
    """Read live CGRAM shadow BG2 Row 5 ($7EC5A0..$7EC5BF, 16 BGR555 words)."""
    b = session.block(ADDR_CGRAM_BG2_R5_LIVE, 32)
    return [f"${_u16(b, i * 2):04X}" for i in range(16)]


def match_sky_beam_impact(
    orb_owner: int,
    prev_pm0: int,
    prev_pm1: int,
    prev_st0: int,
    prev_st1: int,
    prev_flash0: int,
    prev_flash1: int,
    m: dict[str, Any],
) -> bool:
    """Match a cleared Sky Beam bolt (state 3->0) strictly against its own struck Manta owner."""
    if orb_owner == 0:
        return bool(
            m.get("pm0") != prev_pm0
            or (m.get("st0") == 2 and prev_st0 != 2)
            or ((m.get("flash0") or 0) > 0 and prev_flash0 == 0)
        )
    if orb_owner == 1:
        return bool(
            m.get("pm1") != prev_pm1
            or (m.get("st1") == 2 and prev_st1 != 2)
            or ((m.get("flash1") or 0) > 0 and prev_flash1 == 0)
        )
    return False


def is_high_mother_hit(phase: str, owner: int, stance: int | None) -> bool:
    return phase == "boss_aggro_mother" and owner == 0 and stance == 1


def measure_sky_beam_flashes(video: Path, events: list[dict], rows: list[dict]) -> None:
    """Verify each hit against the owner's rendered body during its flash timer."""
    from PIL import Image

    # Two non-white colors from each body's ASM flash ramp, in native RGB.
    # Requiring both inside the body excludes the white bolt, clouds and HUD.
    colors = (((255, 255, 214), (255, 255, 239)),   # Manta_FlashPal $6BFF, $77FF
              ((255, 255, 148), (255, 206, 90)))    # D8Fx_GaleFlashPal $4BFF, $2F3F
    by_frame = {r["video_frame"]: r for r in rows}
    frame_bytes = 256 * 224 * 3
    for event in events:
        hit, owner = event["vf"], event["owner"]
        event["flash_vf"] = None
        row = by_frame.get(hit, {})
        wr = row.get("wram", {})
        if "manta_stance" in wr:
            event["stance"] = wr["manta_stance"]
        timer = wr.get(f"manta_flash{owner}", 0)
        if owner not in (0, 1) or not timer or wr.get(f"manta_pm{owner}") != 0:
            continue
        # One flash timer, advanced by gameplay frames. Scan past the first
        # strobe cycle to allow for lag and sparse telemetry.
        count = min(timer + 1, 21)
        raw = subprocess.run([
            "ffmpeg", "-nostdin", "-v", "error", "-i", str(video), "-vf",
            f"trim=start_frame={hit}:end_frame={hit + count},scale=256:224:flags=neighbor",
            "-fps_mode", "passthrough", "-pix_fmt", "rgb24", "-f", "rawvideo", "-",
        ], check=True, stdout=subprocess.PIPE).stdout
        prefix = "m" if owner == 0 else "g"
        for offset in range(len(raw) // frame_bytes):
            vf = hit + offset
            sample = by_frame.get(vf)
            if sample is None:
                continue
            w = sample["wram"]
            if (sample["phase"] != event["phase"] or not w.get(f"manta_flash{owner}")
                    or w.get(f"manta_pm{owner}") != 0):
                break
            x = w[f"manta_{prefix}x"] - w["cam_x"]
            y = w[f"manta_{prefix}y"] - w["cam_y"]
            frame = Image.frombytes("RGB", (256, 224), raw[offset * frame_bytes:(offset + 1) * frame_bytes])
            # Both Manta coordinates track the body centre. Sample the torso.
            crop = frame.crop((x - 16, y - 20, x + 16, y + 4))
            histogram = {color: n for n, color in crop.getcolors(32 * 24)}
            if all(histogram.get(color, 0) >= 4 for color in colors[owner]):
                event["flash_vf"] = vf
                break


def select_r6b_skybeam_hit_panels(v6_audit: dict[str, Any]) -> list[tuple[str, int]]:
    """Select (label, vf) Sky Beam hit panels only from observed impact events (never fabricate frames)."""
    events = v6_audit.get("sky_beam_hit_events", [])
    high_vfs = [e["vf"] for e in events
                if is_high_mother_hit(e["phase"], e["owner"], e.get("stance"))]
    hit_vfs = high_vfs or v6_audit.get("sky_beam_hit_vfs") or []
    if not hit_vfs:
        return []
    hit_vf = int(hit_vfs[0])
    panels = [("M3: Hit State", hit_vf)]
    for event in events:
        if event["vf"] == hit_vf and event.get("flash_vf") is not None:
            if event["flash_vf"] == hit_vf:
                return [("M3: Hit State + Flash", hit_vf)]
            panels.append(("M3: Hit Flash", event["flash_vf"]))
            break
    return panels


def read_farore_sprite(session: sd_runner.SceneSession) -> dict[str, int] | None:
    """Locate active D8 Farore companion sprite (type $73, subtype $D8, state $09, misc_b=1) in 1 READBLOCK."""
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
    """Wraps SceneSession with dynamic Farore/Boss telemetry, milestones, input-cadence & R6 audits."""

    def __init__(
        self,
        session: sd_runner.SceneSession,
        telemetry: qa_pix.TelemetryRecorder,
        inspector: qa_pix.VideoPixelInspector,
        *,
        oam_monitor: qa_items.OamMonitor | None = None,
        telemetry_every: int = 2,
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

        # Input-feel & stall tracking across combat
        self._cur_move_dir: tuple[str, ...] = ()
        self._cur_move_frames: int = 0
        self.move_hold_lengths: list[int] = []
        self._cur_idle_stall: int = 0
        self.max_idle_stall_frames: int = 0
        self._cur_no_input: int = 0
        self.max_no_input_frames: int = 0
        self._active_combat_action_flag: bool = False
        self._last_combat_progress_snap: tuple[int, int, int, int, int] | None = None

        # Round-4, Round-5 & Round-6 state edge trackers
        self._prev_fell = 0
        self._prev_hp0 = 5
        self._prev_hp1 = 5
        self._prev_pm0 = 7
        self._prev_pm1 = 7
        self._prev_st0 = 0
        self._prev_st1 = 0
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
        self._prev_tink_tmr = 0
        self._prev_break_tmr = 0
        self._sanctuary_started = False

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
        self.v6_audit: dict[str, Any] = {
            "cloud_shield_3_puff_oam_max": 0,
            "mother_3_puff_oam_max": 0,
            "gale_3_puff_oam_max": 0,
            "shield_break_events": 0,
            "shield_break_vfs": [],
            "armored_cloud_tink_events": 0,
            "armored_cloud_tink_vfs": [],
            "metal_clink_events": 0,
            "bare_core_sword_hits": 0,
            "bare_core_hit_vfs": [],
            "stagger_sword_hits": 0,
            "stagger_sword_hit_vfs": [],
            "pad_descent_front_of_link_frames": 0,
            "pad_descent_front_of_link_samples": [],
            "pad_descent_clean_vfs": [],
            "solo_aggro_charge_start_min_dx": None,
            "solo_aggro_low_charge_start_min_dx": None,
            "solo_aggro_high_charge_start_min_dist": None,
            "solo_aggro_charge_starts": [],
            "sanctuary_cloud_upload_blink_frames": 0,
            "sanctuary_cloud_upload_blink_samples": [],
            "sanctuary_cloud_upload_vfs": [],
            "mean_move_hold_frames": 0.0,
            "min_move_hold_frames": 0,
            "short_nudge_holds_le2": 0,
            "max_idle_stall_frames": 0,
            "max_no_input_frames": 0,
            "hp_refills": 0,
            "mother_aggro_high_min_y": None,
            "mother_aggro_high_min_x": None,
            "mother_aggro_high_max_x": None,
            "mother_aggro_high_x_span": 0,
            "mother_aggro_high_min_x_vf": None,
            "mother_aggro_high_max_x_vf": None,
            "mother_aggro_high_perch_samples": [],
            "mother_puff_face_anchor_dy": None,
            "gale_puff_face_anchor_dy": None,
            "_mother_puff_dy_sum": 0.0,
            "_mother_puff_dy_cnt": 0,
            "_gale_puff_dy_sum": 0.0,
            "_gale_puff_dy_cnt": 0,
            "dome_3_vfs": [],
            "dome_2_vfs": [],
            "dome_1_vfs": [],
            "bare_mother_eye_vfs": [],
            "bare_gale_core_vfs": [],
            "mother_orb_while_riding_count": 0,
            "mother_orb_while_riding_samples": [],
            "gale_orb_while_riding_count": 0,
            "gale_boarded_armored_samples": 0,
            "gale_boarded_armored_min_puffs": None,
            "gale_boarded_armored_vfs": [],
            "mother_aggro_high_vfs": [],
            "sanctuary_cloud_upload_observed": False,
            "sanctuary_cloud_upload_states_seen": [],
            "sky_beam_tap_a_shots": 0,
            "sky_beam_overhead_up_a_shots": 0,
            "sky_beam_overhead_up_a_vfs": [],
            "sky_beam_high_mother_up_a_shots": 0,
            "sky_beam_high_mother_up_a_vfs": [],
            "sky_beam_warning_vfs": [],
            "sky_beam_pulse_vfs": [],
            "sky_beam_glint_vfs": [],
            "sky_beam_ray_vfs": [],
            "sky_beam_hit_vfs": [],
            "sky_beam_high_mother_hit_vfs": [],
            "sky_beam_hit_events": [],
        }

    def flush_move_hold(self) -> None:
        if self._cur_move_dir and self._cur_move_frames > 0:
            self.move_hold_lengths.append(self._cur_move_frames)
        self._cur_move_dir = ()
        self._cur_move_frames = 0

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
        if indoors and mod == 7 and (sub == 0 or (room == 0x0096 and sub == 0x18)):
            if room in (0x0090, 0x0091, 0x00A6):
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
                d8fx = read_d8fx_state(self.s)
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
                extra_wram["manta_ecl_x"] = m["ecl_x"]
                extra_wram["manta_ecl_mode"] = m["ecl_mode"]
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
                extra_wram["manta_mpos_x"] = m["mpos_x"]
                extra_wram["manta_mpos_y"] = m["mpos_y"]
                extra_wram["manta_gx"] = m["gx"]
                extra_wram["manta_gy"] = m["gy"]
                extra_wram["manta_pad_x"] = m["pad_x"]
                extra_wram["manta_pad_y"] = m["pad_y"]
                extra_wram["manta_pad_state"] = m["pad_state"]
                extra_wram["manta_origin_x"] = m["origin_x"]
                extra_wram["manta_origin_y"] = m["origin_y"]
                extra_wram["d8fx_tink_kind"] = d8fx["tink_kind"]
                extra_wram["d8fx_break_tmr"] = d8fx["break_tmr"]
                extra_wram["d8fx_break_x"] = d8fx["break_x"]
                extra_wram["d8fx_break_y"] = d8fx["break_y"]
                extra_wram["d8fx_gale_death_tmr"] = d8fx["gale_death_tmr"]
                extra_wram["bossfx_col_bot"] = self.s.r8(0x7FA403)
                extra_wram["bossfx_col_mode"] = self.s.r8(0x7FA405)
                extra_wram["bossfx_col_pulse"] = self.s.r8(0x7FA406)
                extra_wram["link_pit"] = self.s.last.get("pit", 0)

                if self.s.phase == "ending_sanctuary_and_essence":
                    extra_wram["vram_0412"] = self.s.r8(ADDR_INC_VRAM_0412)
                    extra_wram["crystals_7a"] = self.s.r8(ADDR_CRYSTALS)
                    extra_wram["ring_phase"] = self.s.r8(ADDR_RING_PHASE)
                    extra_wram["ring_timer"] = self.s.r8(ADDR_RING_TIMER)
                    if m["sanctuary"] != 0:
                        self._sanctuary_started = True

                bgset1 = self.s.r8(ADDR_BGSET1)
                floor_banner = self.s.r8(ADDR_FLOOR_BANNER)
                extra_wram["floor_banner_04a0"] = floor_banner

                in_combat = self.s.phase in COMBAT_PHASES
                ev = self.v4_events
                v5 = self.v5_audit
                v6 = self.v6_audit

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

                    # Track Option A Solo Aggro HIGH altitude (Y=$5F => 92..97, <= 99, clear below HUD) and L/C/R perch span
                    if (
                        self.s.phase == "boss_aggro_mother"
                        and m["hp1"] == 0
                        and m["hp0"] > 0
                        and m["withdraw"] == 3
                        and m["mpat"] in (0, 1)
                        and m["stance"] == 1
                        and m["st0"] in (0, 1)
                    ):
                        rel_y = m["my"] - m["origin_y"]
                        rel_x = m["mx"] - m["origin_x"]
                        if v6["mother_aggro_high_min_y"] is None or rel_y < v6["mother_aggro_high_min_y"]:
                            v6["mother_aggro_high_min_y"] = rel_y
                        if rel_y <= 99:
                            if len(v6["mother_aggro_high_vfs"]) < 16:
                                v6["mother_aggro_high_vfs"].append(vf)
                            if len(v6["mother_aggro_high_perch_samples"]) < 48:
                                v6["mother_aggro_high_perch_samples"].append({"vf": vf, "mx": rel_x, "my": rel_y})
                            if v6["mother_aggro_high_min_x"] is None or rel_x < v6["mother_aggro_high_min_x"]:
                                v6["mother_aggro_high_min_x"] = rel_x
                                v6["mother_aggro_high_min_x_vf"] = vf if m["ride"] == 3 else None
                            elif (
                                m["ride"] == 3
                                and v6["mother_aggro_high_min_x_vf"] is None
                                and rel_x <= v6["mother_aggro_high_min_x"] + 2
                            ):
                                v6["mother_aggro_high_min_x_vf"] = vf
                            if v6["mother_aggro_high_max_x"] is None or rel_x > v6["mother_aggro_high_max_x"]:
                                v6["mother_aggro_high_max_x"] = rel_x
                                v6["mother_aggro_high_max_x_vf"] = vf if m["ride"] == 3 else None
                            elif (
                                m["ride"] == 3
                                and v6["mother_aggro_high_max_x_vf"] is None
                                and rel_x >= v6["mother_aggro_high_max_x"] - 2
                            ):
                                v6["mother_aggro_high_max_x_vf"] = vf
                            v6["mother_aggro_high_x_span"] = (
                                v6["mother_aggro_high_max_x"] - v6["mother_aggro_high_min_x"]
                            )

                    # Track Dome 3->2->1 & Bare visual timestamps for R6 strip
                    if m["blow_timer"] == 0 and m["hp0"] > 0 and m["st0"] in (0, 1) and m["withdraw"] != 2 and m["mpat"] in (0, 1, 2):
                        if m["pm0"] == 7 and m["ride"] == 1 and len(v6["dome_3_vfs"]) < 8:
                            v6["dome_3_vfs"].append(vf)
                        elif m["pm0"] in (3, 5, 6) and len(v6["dome_2_vfs"]) < 8:
                            v6["dome_2_vfs"].append(vf)
                        elif m["pm0"] in (1, 2, 4) and len(v6["dome_1_vfs"]) < 8:
                            v6["dome_1_vfs"].append(vf)
                        elif m["pm0"] == 0 and m["flash0"] == 0 and len(v6["bare_mother_eye_vfs"]) < 12:
                            v6["bare_mother_eye_vfs"].append(vf)

                    if m["blow_timer"] == 0 and m["hp1"] > 0 and m["st1"] in (0, 1) and m["pm1"] == 0 and m["flash1"] == 0:
                        if len(v6["bare_gale_core_vfs"]) < 12:
                            v6["bare_gale_core_vfs"].append(vf)

                    # Round-6 Shield Break event ($7FA1C1 D8Fx_BreakTmr rising or PuffMask -> 0 transition)
                    if d8fx["break_tmr"] > self._prev_break_tmr:
                        v6["shield_break_events"] += 1
                        if len(v6["shield_break_vfs"]) < 16:
                            v6["shield_break_vfs"].append(vf)
                    elif d8fx["break_tmr"] > 0 and len(v6["shield_break_vfs"]) < 16 and vf not in v6["shield_break_vfs"]:
                        if d8fx["break_tmr"] >= 10:
                            v6["shield_break_vfs"].append(vf)
                    self._prev_break_tmr = d8fx["break_tmr"]

                    # Round-6 Armored Cloud Deflect vs Metal Clink ($7FA1C0 D8Fx_TinkKind)
                    if m["tink_tmr"] > self._prev_tink_tmr:
                        if d8fx["tink_kind"] == 1:
                            v6["armored_cloud_tink_events"] += 1
                            if len(v6["armored_cloud_tink_vfs"]) < 16:
                                v6["armored_cloud_tink_vfs"].append(vf)
                        else:
                            v6["metal_clink_events"] += 1
                    elif m["tink_tmr"] >= 14 and d8fx["tink_kind"] == 1 and len(v6["armored_cloud_tink_vfs"]) < 16:
                        if vf not in v6["armored_cloud_tink_vfs"]:
                            v6["armored_cloud_tink_vfs"].append(vf)
                    self._prev_tink_tmr = m["tink_tmr"]

                    # Round-6 Bare-Core Sword Hit vs Stagger Punish Sword Hit (exact state-before-HP-drop)
                    if m["hp0"] < self._prev_hp0:
                        if self._prev_st0 == 2:
                            v6["stagger_sword_hits"] += 1
                            if len(v6["stagger_sword_hit_vfs"]) < 16:
                                v6["stagger_sword_hit_vfs"].append(vf)
                        elif self._prev_st0 in (0, 1):
                            v6["bare_core_sword_hits"] += 1
                            if len(v6["bare_core_hit_vfs"]) < 16:
                                v6["bare_core_hit_vfs"].append(vf)
                    if m["hp1"] < self._prev_hp1:
                        if self._prev_st1 == 2:
                            v6["stagger_sword_hits"] += 1
                            if len(v6["stagger_sword_hit_vfs"]) < 16:
                                v6["stagger_sword_hit_vfs"].append(vf)
                        elif self._prev_st1 in (0, 1):
                            v6["bare_core_sword_hits"] += 1
                            if len(v6["bare_core_hit_vfs"]) < 16:
                                v6["bare_core_hit_vfs"].append(vf)

                    # Round-5/6 weakspot puff clustering distances anchored at front face (dy=-22 Mother, dy=-10 Gale)
                    if m["hp0"] > 0 and m["st0"] in (0, 1) and m["withdraw"] != 2 and m["mpat"] in (0, 1, 2) and m["pm0"] != 0:
                        for i in range(3):
                            p = m["puffs"][i]
                            if (m["pm0"] & p["bit"]) and p["mode"] == 0 and self._prev_puff_modes[i] == 0:
                                d = math.hypot(p["x"] - m["mx"], p["y"] - (m["my"] - 22))
                                v5["mother_puff_samples"] += 1
                                if d > v5["mother_puff_max_dist_from_eye"]:
                                    v5["mother_puff_max_dist_from_eye"] = round(d, 2)
                                v6["_mother_puff_dy_sum"] += (p["y"] - m["my"])
                                v6["_mother_puff_dy_cnt"] += 1
                    if m["hp1"] > 0 and m["st1"] in (0, 1) and m["pm1"] != 0:
                        for i in range(3, 6):
                            p = m["puffs"][i]
                            if (m["pm1"] & p["bit"]) and p["mode"] == 0 and self._prev_puff_modes[i] == 0:
                                d = math.hypot(p["x"] - m["gx"], p["y"] - (m["gy"] - 10))
                                v5["gale_puff_samples"] += 1
                                if d > v5["gale_puff_max_dist_from_core"]:
                                    v5["gale_puff_max_dist_from_core"] = round(d, 2)
                                v6["_gale_puff_dy_sum"] += (p["y"] - m["gy"])
                                v6["_gale_puff_dy_cnt"] += 1
                    self._prev_puff_modes = [p["mode"] for p in m["puffs"]]

                    if (
                        (m["pm0"] != self._prev_pm0 and (m["pm0"] & self._prev_pm0) == m["pm0"] and m["pm0"] != 0 and m["flash0"] == 0)
                        or (m["pm1"] != self._prev_pm1 and (m["pm1"] & self._prev_pm1) == m["pm1"] and m["pm1"] != 0 and m["flash1"] == 0)
                    ):
                        if len(v5["armored_puff_pop_vfs"]) < 16:
                            v5["armored_puff_pop_vfs"].append(vf)

                    # Mother mouth blasts, P2#1 orb-on-ride check, Sky Beam & Solo Aggro charge-start spacing audit
                    mother_charge_start = (self._prev_st0 != 1 and m["st0"] == 1)
                    mother_ecl_start = (self._prev_ecl_tmr == 0 and m["ecl_tmr"] > 0 and m["light_caster"] == 0)
                    mother_orb_start = False
                    for orb in m["orbs"]:
                        prev_s = self._prev_orb_states[orb["slot"]]
                        if orb["state"] == 1 and prev_s != 1:
                            if orb["owner"] == 0:
                                mother_orb_start = True
                                if m["ride"] == 1:
                                    v6["mother_orb_while_riding_count"] += 1
                                    if len(v6["mother_orb_while_riding_samples"]) < 12:
                                        v6["mother_orb_while_riding_samples"].append({
                                            "vf": vf, "phase": self.s.phase, "slot": orb["slot"],
                                            "st0": m["st0"], "ox": orb["x"], "oy": orb["y"],
                                        })
                            elif orb["owner"] == 1 and m["ride"] == 2:
                                v6["gale_orb_while_riding_count"] += 1
                        elif orb["state"] == 3:
                            if len(v6["sky_beam_ray_vfs"]) < 24 and vf not in v6["sky_beam_ray_vfs"]:
                                v6["sky_beam_ray_vfs"].append(vf)
                            if prev_s != 3:
                                v6["sky_beam_tap_a_shots"] += 1
                                if (self.s.last["dir"] & 0x06) == 0:
                                    lx_c, ly_c = self.s.last["x"] + 8, self.s.last["y"] + 12
                                    tx, ty = (
                                        (m["gx"], m["gy"] - 10)
                                        if orb["owner"] == 1
                                        else (m["mx"], m["my"] - 22)
                                    )
                                    if ty < ly_c and abs(tx - lx_c) <= 64:
                                        v6["sky_beam_overhead_up_a_shots"] += 1
                                        if len(v6["sky_beam_overhead_up_a_vfs"]) < 16:
                                            v6["sky_beam_overhead_up_a_vfs"].append(vf)
                                        if (
                                            self.s.phase == "boss_aggro_mother"
                                            and orb["owner"] == 0
                                            and m["ride"] == 3
                                            and m["stance"] == 1
                                            and m["ecl_mode"] in (0, 1)
                                        ):
                                            v6["sky_beam_high_mother_up_a_shots"] += 1
                                            if len(v6["sky_beam_high_mother_up_a_vfs"]) < 16:
                                                v6["sky_beam_high_mother_up_a_vfs"].append(vf)
                        elif prev_s == 3 and orb["state"] == 0 and orb["owner"] in (0, 1):
                            impact_now = match_sky_beam_impact(
                                orb["owner"],
                                self._prev_pm0,
                                self._prev_pm1,
                                self._prev_st0,
                                self._prev_st1,
                                self._prev_flash0,
                                self._prev_flash1,
                                m,
                            )
                            if impact_now:
                                v6["sky_beam_hit_events"].append({
                                    "vf": vf,
                                    "stance": m["stance"],
                                    "slot": orb["slot"],
                                    "owner": orb["owner"],
                                    "phase": self.s.phase,
                                })
                                if len(v6["sky_beam_hit_vfs"]) < 16 and vf not in v6["sky_beam_hit_vfs"]:
                                    v6["sky_beam_hit_vfs"].append(vf)
                                if (
                                    is_high_mother_hit(self.s.phase, orb["owner"], m["stance"])
                                    and len(v6["sky_beam_high_mother_hit_vfs"]) < 16
                                    and vf not in v6["sky_beam_high_mother_hit_vfs"]
                                ):
                                    v6["sky_beam_high_mother_hit_vfs"].append(vf)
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
                            dx_mpos = abs(lx_c - m["mpos_x"])
                            dx_mx = abs(lx_c - m["mx"])
                            v5["solo_aggro_casts"].append({
                                "vf": vf, "kind": kind, "stance": m["stance"],
                                "mother_rel_y": m_rel_y, "pad_rel_y": p_rel_y,
                                "dx_from_pad": abs(m["pad_x"] - m["mx"]),
                                "dy_from_pad": abs((m["pad_y"] - 10) - m["my"]),
                                "dx_from_link": dx_mx,
                                "dx_from_mpos": dx_mpos,
                                "dist_from_pad": d_pad, "dist_from_link": d_link,
                                "link_ride": m["ride"],
                            })
                            if mother_charge_start:
                                eff_dx = min(dx_mx, dx_mpos) if dx_mpos > 0 else dx_mx
                                dist_round = round(d_link, 1)
                                v6["solo_aggro_charge_starts"].append({
                                    "vf": vf,
                                    "stance": m["stance"],
                                    "dx_mx": dx_mx,
                                    "dx_mpos": dx_mpos,
                                    "dist": dist_round,
                                })
                                cur_min = v6["solo_aggro_charge_start_min_dx"]
                                v6["solo_aggro_charge_start_min_dx"] = eff_dx if cur_min is None else min(cur_min, eff_dx)
                                if m["stance"] == 0:
                                    cur_low = v6["solo_aggro_low_charge_start_min_dx"]
                                    v6["solo_aggro_low_charge_start_min_dx"] = eff_dx if cur_low is None else min(cur_low, eff_dx)
                                else:
                                    cur_hi = v6["solo_aggro_high_charge_start_min_dist"]
                                    v6["solo_aggro_high_charge_start_min_dist"] = dist_round if cur_hi is None else min(cur_hi, dist_round)
                            if m["stance"] == 1 and len(v5["solo_aggro_high_cast_vfs"]) < 16:
                                v5["solo_aggro_high_cast_vfs"].append(vf)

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

                    # Gale bank-slide, throw-off & Mother HIGH surge tracking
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

                    # Armor-gated hit-flash checks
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

                    gale_pal_state = d8fx["gale_pal_state"]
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
                    self._prev_st1 = m["st1"]
                    self._prev_ecl_tmr = m["ecl_tmr"]
                    self._prev_orb_states = [o["state"] for o in m["orbs"]]
                    self._prev_bank_slide = bs
                    self._prev_bank_throw = bt
                    self._prev_ride = m["ride"]
                    self._prev_shield_chg = m["shield_chg"]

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
                    col_mode = int(extra_wram.get("bossfx_col_mode", 0))
                    if 80 < m["ecl_tmr"] <= 116 and col_mode == 0 and len(v6["sky_beam_warning_vfs"]) < 24:
                        v6["sky_beam_warning_vfs"].append(vf)
                    elif 0 < m["ecl_tmr"] <= 80 and col_mode in (1, 2) and m["shield_chg"] == 0 and len(v6["sky_beam_pulse_vfs"]) < 24:
                        v6["sky_beam_pulse_vfs"].append(vf)
                    if m["shield_chg"] > 0 and len(v6["sky_beam_glint_vfs"]) < 24:
                        v6["sky_beam_glint_vfs"].append(vf)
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
                        bev = {
                            "emu_frame": self.s.frame_count,
                            "video_frame": vf,
                            "phase": self.s.phase,
                            "floor_banner_04a0": floor_banner,
                            "pit": self.s.last["pit"],
                            "fell": m["fell"],
                        }
                        if self.s.phase == "boss_intro_cinematic":
                            self.room96_intro_holewarp_banner_events.append(bev)
                        else:
                            self.room96_floor_banner_events.append(bev)
                    if self.bgset1_baseline is None:
                        self.bgset1_baseline = bgset1
                    elif bgset1 != self.bgset1_baseline:
                        self.bgset1_drift_events.append({
                            "emu_frame": self.s.frame_count,
                            "video_frame": vf,
                            "phase": self.s.phase,
                            "expected": self.bgset1_baseline,
                            "actual": bgset1,
                        })
                    targets: list[dict[str, Any]] = []
                    if sub == 0:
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

    def _update_r6_oam_audits(self, oam_bytes: bytes, wram: dict[str, Any], vf: int | None) -> None:
        """Compute Round-6 OAM audits in-memory from already-fetched OAM buffer."""
        if wram.get("room") != 0x0096 or wram.get("module") != 7 or wram.get("submodule") not in (0, 0x18):
            return
        entries = qa_pix.decode_oam(oam_bytes)
        v6 = self.v6_audit

        # 1. Combat OAM checks: 3/3 dense cloud dome OAM count, Gale boarded shield, Cloud Pad descent priority
        if (
            wram.get("submodule") == 0
            and self.s.phase in COMBAT_PHASES
            and wram.get("manta_blow_timer", 0) == 0
            and wram.get("manta_sanctuary", 0) == 0
        ):
            cam_x = int(wram.get("cam_x", 0))
            cam_y = int(wram.get("cam_y", 0))

            # 1a. 3/3 Cloud Puff OAM density (when Mantas are separated >= 56px or withdrawn/down, and no shatter FX near target)
            if wram.get("d8fx_gale_death_tmr", 0) == 0:
                brk_tmr = int(wram.get("d8fx_break_tmr", 0))
                brk_x = int(wram.get("d8fx_break_x", 0))
                brk_y = int(wram.get("d8fx_break_y", 0))
                puff_entries = [
                    e for e in entries
                    if e.visible and e.region in ("A", "B") and e.name_table == 1 and e.tile in PUFF_OAM_TILES
                ]
                sep_ok = (
                    wram.get("manta_hp1", 0) == 0
                    or math.hypot(wram.get("manta_mx", 0) - wram.get("manta_gx", 0),
                                  wram.get("manta_my", 0) - wram.get("manta_gy", 0)) >= 56
                )
                m_away_or_sep = sep_ok or wram.get("manta_withdraw", 0) == 2 or wram.get("manta_hp0", 0) == 0
                if sep_ok:
                    m_brk_clear = brk_tmr == 0 or math.hypot(brk_x - wram.get("manta_mx", 0), brk_y - (wram.get("manta_my", 0) - 22)) >= 48
                    if (
                        m_brk_clear
                        and wram.get("manta_hp0", 0) > 0
                        and wram.get("manta_pm0", 0) == 7
                        and wram.get("manta_st0", 0) in (0, 1)
                        and wram.get("manta_withdraw", 0) != 2
                        and wram.get("manta_mpat", 0) in (0, 1, 2)
                    ):
                        # Option A: Mother cloud canopy anchors on her front face (dy ~ -22)
                        msx = wram.get("manta_mx", 0) - cam_x
                        msy = (wram.get("manta_my", 0) - 22) - cam_y
                        cnt = sum(1 for e in puff_entries if abs((e.x + 8) - msx) <= 32 and abs((e.y + 8) - msy) <= 28)
                        if cnt > v6["mother_3_puff_oam_max"]:
                            v6["mother_3_puff_oam_max"] = cnt
                        if cnt > v6["cloud_shield_3_puff_oam_max"]:
                            v6["cloud_shield_3_puff_oam_max"] = cnt
                g_brk_clear = brk_tmr == 0 or math.hypot(brk_x - wram.get("manta_gx", 0), brk_y - (wram.get("manta_gy", 0) - 10)) >= 48
                if (
                    m_away_or_sep
                    and g_brk_clear
                    and wram.get("manta_hp1", 0) > 0
                    and wram.get("manta_pm1", 0) == 7
                    and wram.get("manta_st1", 0) in (0, 1, 4)
                ):
                    # Option A: Gale cloud canopy anchors on her front head (dy ~ -10)
                    gsx = wram.get("manta_gx", 0) - cam_x
                    gsy = (wram.get("manta_gy", 0) - 10) - cam_y
                    cnt = sum(1 for e in puff_entries if abs((e.x + 8) - gsx) <= 30 and abs((e.y + 8) - gsy) <= 26)
                    if cnt > v6["gale_3_puff_oam_max"]:
                        v6["gale_3_puff_oam_max"] = cnt
                    if cnt > v6["cloud_shield_3_puff_oam_max"]:
                        v6["cloud_shield_3_puff_oam_max"] = cnt
                    # P2#2: When Link is actively riding armored Gale (`ride == 2`, `pm1 == 7`), Region-A overflow must preserve full canopy
                    if wram.get("manta_ride", 0) == 2:
                        bcnt = sum(1 for e in puff_entries if abs((e.x + 8) - gsx) <= 34 and abs((e.y + 8) - gsy) <= 30)
                        v6["gale_boarded_armored_samples"] += 1
                        cur_min = v6["gale_boarded_armored_min_puffs"]
                        v6["gale_boarded_armored_min_puffs"] = bcnt if cur_min is None else min(cur_min, bcnt)
                        if vf is not None:
                            if bcnt >= 5 and len(v6["gale_boarded_armored_vfs"]) < 16:
                                v6["gale_boarded_armored_vfs"].append(vf)
                            elif len(v6["gale_boarded_armored_vfs"]) < 4:
                                v6["gale_boarded_armored_vfs"].append(vf)

            # 1b. Cloud Pad descent priority check: while airborne (0 < z < $80) on ride in (0, 1, 3), Pad must NOT
            # draw in Region A in front of Link. Region B holds 12 slots ($30 bytes), which holds Gale (10 slots)
            # whenever Link is actively riding Gale (ride == 2), so Pad cannot share Region B during a 1f takeoff graze.
            link_z = int(wram.get("link_z", 0))
            if 0 < link_z < 0x80 and int(wram.get("manta_ride", 0)) != 2:
                lsx = int(wram.get("link_x", 0)) - cam_x
                lsy = int(wram.get("link_y", 0)) - cam_y
                link_e = qa_pix._identify_link_oam(entries, (lsx, lsy))
                pad_a = [
                    e for e in entries
                    if e.visible and e.region == "A" and e.name_table == 1 and e.tile in PAD_OAM_TILES
                ]
                pad_b = [
                    e for e in entries
                    if e.visible and e.region == "B" and e.name_table == 1 and e.tile in PAD_OAM_TILES
                ]
                hit_front = any(
                    qa_pix._rect_intersect(pe.bbox, le.bbox) is not None
                    for pe in pad_a for le in link_e
                )
                if hit_front:
                    v6["pad_descent_front_of_link_frames"] += 1
                    if len(v6["pad_descent_front_of_link_samples"]) < 16:
                        v6["pad_descent_front_of_link_samples"].append({
                            "vf": vf, "phase": self.s.phase, "z": link_z,
                            "lx": wram.get("link_x", 0) + 8, "ly": wram.get("link_y", 0) + 12,
                            "pad_x": wram.get("manta_pad_x"), "pad_y": wram.get("manta_pad_y"),
                            "pad_a": len(pad_a), "pad_b": len(pad_b),
                        })
                elif pad_b and link_e and wram.get("manta_pad_state", 2) < 2:
                    lx_c = int(wram.get("link_x", 0)) + 8
                    ly_c = int(wram.get("link_y", 0)) + 12
                    px = int(wram.get("manta_pad_x", 0))
                    py = int(wram.get("manta_pad_y", 0))
                    if abs(lx_c - px) <= 36 and (py - 34) <= ly_c <= (py + 8):
                        if any(qa_pix._rect_intersect(pe.bbox, le.bbox) is not None for pe in pad_b for le in link_e):
                            if vf is not None and len(v6["pad_descent_clean_vfs"]) < 24:
                                v6["pad_descent_clean_vfs"].append(vf)

        # 2. Sanctuary Cloud Sheet-$55 upload zero-blink check
        if self.s.phase == "ending_sanctuary_and_essence" and self._sanctuary_started:
            bright = int(wram.get("brightness", 0))
            rphase = int(wram.get("ring_phase", 0))
            vram_0412 = int(wram.get("vram_0412", 0))
            crystals_7a = int(wram.get("crystals_7a", 0))
            if bright == 0x0F and rphase < 4:
                sanc_b = [
                    e for e in entries
                    if e.visible and e.region == "B" and e.name_table == 1 and e.tile in SANCTUARY_OAM_TILES
                ]
                in_upload_win = (crystals_7a & 0x80) != 0 and (0x0C <= vram_0412 < 0x10)
                if in_upload_win:
                    if vram_0412 not in v6["sanctuary_cloud_upload_states_seen"]:
                        v6["sanctuary_cloud_upload_states_seen"].append(vram_0412)
                        v6["sanctuary_cloud_upload_states_seen"].sort()
                    v6["sanctuary_cloud_upload_observed"] = (
                        {0x0C, 0x0D, 0x0E, 0x0F} <= set(v6["sanctuary_cloud_upload_states_seen"])
                    )
                    if vf is not None and len(v6["sanctuary_cloud_upload_vfs"]) < 16:
                        v6["sanctuary_cloud_upload_vfs"].append(vf)
                # Blink check during Sheet-$55 upload window or any pre-plunge growth frame
                if in_upload_win or (wram.get("manta_hp0", 1) == 0 and wram.get("manta_blow_timer", 1) == 0):
                    if len(sanc_b) == 0:
                        v6["sanctuary_cloud_upload_blink_frames"] += 1
                        if len(v6["sanctuary_cloud_upload_blink_samples"]) < 16:
                            v6["sanctuary_cloud_upload_blink_samples"].append({
                                "vf": vf, "vram_0412": vram_0412, "rphase": rphase,
                                "crystals": crystals_7a, "sanc_b": len(sanc_b),
                            })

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
        if row.get("oam_b64"):
            oam_bytes = base64.b64decode(row["oam_b64"])
            wram = row.get("wram") or {}
            self._update_r6_oam_audits(oam_bytes, wram, row.get("video_frame"))
            if self.oam_monitor is not None:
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

    def _record_combat_cadence(self, button: str, actual: int) -> None:
        if self.s.phase not in COMBAT_PHASES:
            return
        if self.s.last is not None and self.s.last.get("pit", 0) != 0:
            self.flush_move_hold()
            self._cur_idle_stall = 0
            self._cur_no_input = 0
            return
        dirs = _extract_dpad_tuple(button)
        if dirs == self._cur_move_dir:
            if dirs:
                self._cur_move_frames += actual
        else:
            if self._cur_move_dir and self._cur_move_frames > 0:
                self.move_hold_lengths.append(self._cur_move_frames)
            self._cur_move_dir = dirs
            self._cur_move_frames = actual if dirs else 0

        if not button:
            self._cur_no_input += actual
            if self._cur_no_input > self.max_no_input_frames:
                self.max_no_input_frames = self._cur_no_input
        else:
            self._cur_no_input = 0

        if button or self._active_combat_action_flag:
            self._cur_idle_stall = 0
        else:
            self._cur_idle_stall += actual
            if self._cur_idle_stall > self.max_idle_stall_frames:
                self.max_idle_stall_frames = self._cur_idle_stall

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
        self._record_combat_cadence(button, actual)
        if s.cpu_profiler is not None:
            s.cpu_profiler.sample_live(
                s.b, emu_frame=s.frame_count, phase=s.phase, low_wram=s._last_low_wram,
            )
        return s.last

    def step(
        self,
        button: str = "",
        frames: int = 1,
        *,
        step_size: int | None = None,
        force_telemetry: bool = False,
    ) -> dict[str, Any]:
        """Advance `frames` frames in smooth chunks without dropping held controller buttons."""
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
            self.sample_telemetry(force=force_telemetry)
        return out

    def tap(self, button: str, hold: int = 4, settle: int = 8) -> None:
        self.step(button, hold)
        if settle > 0:
            self.step("", settle)

    def milestone(self, name: str, caption: str) -> Path:
        """Capture a named milestone PNG, force a telemetry row, and register in milestone sheet."""
        sd_runner._pause_settled(self.s.b)
        if self.s.r8(0x7E031F) >= 4:
            self.step(getattr(self, "_held_btn", "") or "", 1, step_size=1, force_telemetry=True)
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


def _diag_toward(lx: int, ly: int, tx: int, ty: int, *, diag_thresh: int = 6) -> str:
    dx, dy = tx - lx, ty - ly
    parts: list[str] = []
    if abs(dy) > diag_thresh or abs(dx) <= diag_thresh:
        if dy < -2:
            parts.append("Up")
        elif dy > 2:
            parts.append("Down")
    if abs(dx) > diag_thresh or abs(dy) <= diag_thresh:
        if dx < -2:
            parts.append("Left")
        elif dx > 2:
            parts.append("Right")
    if not parts:
        return ("Right" if dx >= 0 else "Left") if abs(dx) >= abs(dy) else ("Down" if dy >= 0 else "Up")
    return ",".join(parts)


def _dir_toward(lx: int, ly: int, tx: int, ty: int) -> str:
    dx, dy = tx - lx, ty - ly
    if abs(dx) >= abs(dy):
        return "Right" if dx >= 0 else "Left"
    return "Down" if dy >= 0 else "Up"


def steer_to_world(ctx: ShowcaseContext, tx: int, ty: int, *, tol: int = 4, max_frames: int = 420,
                   stop_fn=None) -> tuple[int, int]:
    """Smooth human D-pad walker toward world (tx, ty) using diagonal holds (6..12f when far)."""
    prev = (ctx.s.last["x"], ctx.s.last["y"])
    prefer_axis = False
    stall = 0
    spent = 0
    while spent < max_frames:
        if stop_fn is not None and stop_fn():
            return ctx.s.last["x"], ctx.s.last["y"]
        lx, ly = ctx.s.last["x"], ctx.s.last["y"]
        dx, dy = tx - lx, ty - ly
        if abs(dx) <= tol and abs(dy) <= tol:
            return lx, ly
        dist = max(abs(dx), abs(dy))
        if prefer_axis:
            # Sidestep using secondary axis first on corner stall if non-negligible.
            if abs(dy) >= abs(dx) and abs(dx) > 2:
                btn = "Right" if dx > 0 else "Left"
            elif abs(dx) > abs(dy) and abs(dy) > 2:
                btn = "Down" if dy > 0 else "Up"
            else:
                btn = ("Down" if dy > 0 else "Up") if abs(dy) >= abs(dx) else ("Right" if dx > 0 else "Left")
        else:
            btn = _diag_toward(lx, ly, tx, ty, diag_thresh=max(4, tol))
        hold = min(12, max(6, dist // 2)) if dist >= 10 else min(4, max(2, dist))
        ctx.step(btn, hold, step_size=min(4, hold))
        spent += hold
        nx, ny = ctx.s.last["x"], ctx.s.last["y"]
        if (nx, ny) == prev:
            stall += 1
            if stall >= 2:
                prefer_axis = not prefer_axis
                stall = 0
        else:
            stall = 0
            prefer_axis = False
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

    ctx.tap("L", hold=4, settle=32)
    mask_pf = ctx.s.r8(ADDR_CURRENT_MASK)
    sd_runner.require(mask_pf == 0x0A, f"L-swap to Playable Farore failed: mask={mask_pf:#02x}")
    steer_to_world(ctx, bx91 + 398, by91 + 402, tol=4, max_frames=160)
    ctx.step("", 6)
    ctx.milestone("walkup_playable_farore", "Playable Farore with parked idle Link and shadow standing behind")

    steer_to_world(ctx, bx91 + 416, by91 + 412, tol=2, max_frames=240)
    ctx.step("Down", 4)
    ctx.tap("L", hold=4, settle=32)
    hold_active = ctx.s.r8(ADDR_D8_HOLD_ACTIVE)
    shutter = ctx.s.r8(ADDR_SHUTTER)
    f_sit = read_farore_sprite(ctx.s)
    sd_runner.require(
        ctx.s.r8(ADDR_CURRENT_MASK) == 0 and hold_active == 1 and f_sit is not None,
        f"Farore plate conversion failed: mask={ctx.s.r8(ADDR_CURRENT_MASK)} hold={hold_active} farore={f_sit}",
    )
    ctx.step("Left", 12)
    ctx.step("Right", 4)
    ctx.step("", 20)
    ctx.milestone("walkup_farore_sitting_plate", "Farore grounded sitting with shadow on plate")
    report["room91_hold_active"] = hold_active
    report["room91_shutter"] = shutter
    report["room91_farore_sit"] = f_sit

    steer_to_world(
        ctx, f_sit["x"], f_sit["y"], tol=3, max_frames=180,
        stop_fn=lambda: ctx.s.r8(ADDR_D8_HOLD_ACTIVE) == 0,
    )
    ctx.step("Left", 24)
    ctx.step("", 10)
    report["room91_released_hold"] = ctx.s.r8(ADDR_D8_HOLD_ACTIVE)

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
    report["roomA6_sw_farore"] = read_farore_sprite(ctx.s)

    bx_a6, by_a6 = (0xA6 & 0x0F) << 9, (0xA6 & 0xF0) << 5
    steer_to_world(ctx, bx_a6 + 88, by_a6 + 344, tol=4, max_frames=160)
    steer_to_world(ctx, bx_a6 + 120, by_a6 + 344, tol=4, max_frames=160)
    for _ in range(48):
        ctx.step("Up", 4, step_size=4)
        if ctx.s.last["submodule"] != 0 or ctx.s.last["ly"] < 256 or ctx.s.last["room"] != 0x00A6:
            break
    wait_playable(ctx, indoors=1, room=0x00A6, max_frames=400)
    sd_runner.require(
        ctx.s.last["room"] == 0x00A6 and ctx.s.last["ly"] < 256,
        f"Expected $A6 NW top-left quadrant, got room=${ctx.s.last['room']:04X} lxy=({ctx.s.last['lx']},{ctx.s.last['ly']})",
    )

    ctx.step("Up", 28, step_size=4)
    ctx.step("", 48, step_size=4)
    f_a6_nw = read_farore_sprite(ctx.s)
    report["roomA6_nw_farore_before_drop"] = f_a6_nw
    sd_runner.require(
        f_a6_nw is not None and (f_a6_nw["y"] - by_a6) < 256,
        f"Farore did not join/wait in $A6 NW: farore={f_a6_nw}",
    )
    ctx.milestone("walkup_a6_nw_farore_waiting", "Room $A6 NW top-left hole with Farore waiting beside Link")

    fell_shot = False
    for _ in range(28):
        s_now = ctx.s.last
        if s_now["room"] == 0x0096:
            break
        btn = "" if s_now["pit"] >= 3 else _diag_toward(s_now["lx"], s_now["ly"], 120, 118, diag_thresh=4)
        ctx.step(btn, 4, step_size=2)
        if ctx.s.last["room"] == 0x0096:
            break
        if ctx.s.last["pit"] >= 2 and not fell_shot:
            report["roomA6_nw_farore_during_drop"] = read_farore_sprite(ctx.s)
            ctx.milestone("walkup_a6_nw_hole_drop", "Link dropping into $A6 NW top-left hole while Farore waits")
            fell_shot = True
    for _ in range(120):
        s_now = ctx.s.last
        if s_now["room"] == 0x0096:
            break
        btn = "" if s_now["pit"] >= 2 else _diag_toward(s_now["lx"], s_now["ly"], 120, 118, diag_thresh=4)
        ctx.step(btn, 4, step_size=4)
    sd_runner.require(
        ctx.s.last["room"] == 0x0096,
        f"Did not enter $96 from $A6 NW top-left hole (room=${ctx.s.last['room']:04X}, lxy=({ctx.s.last['lx']},{ctx.s.last['ly']}))",
    )
    ctx.s.phase = "boss_intro_cinematic"
    wait_playable(ctx, indoors=1, room=0x0096, max_frames=600)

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
# Act 2: Human Playstyle Helpers & Twin Cloud Mantas Boss Fight ($0096)
# ---------------------------------------------------------------------------

def _carrier_center(m: dict[str, Any], ride_id: int) -> tuple[int, int] | None:
    if ride_id == 1 and m["hp0"] > 0 and m["withdraw"] != 2 and m["mpat"] in (0, 1, 2):
        return m["mx"], m["my"]
    if ride_id == 2 and m["hp1"] > 0 and m["st1"] != 5:
        return m["gx"], m["gy"]
    if ride_id == 3 and m["pad_state"] != 2:
        return m["pad_x"], m["pad_y"] - 10
    return None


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


def _find_active_puff(ctx: ShowcaseContext, m: dict[str, Any], owner: int) -> dict[str, Any] | None:
    mask = m["pm0"] if owner == 0 else m["pm1"]
    if mask == 0:
        return None
    lx, ly = ctx.s.last["x"] + 8, ctx.s.last["y"] + 12
    start = 0 if owner == 0 else 3
    candidates = [m["puffs"][i] for i in range(start, start + 3) if mask & m["puffs"][i]["bit"]]
    if not candidates:
        return None
    return min(candidates, key=lambda p: abs(p["x"] - lx) + abs(p["y"] - ly))


class _HumanPilot:
    """Models natural SNES player footing, reaction beats (6..10f), Mirror Shield cadence, and sword timing."""

    def __init__(self, ctx: ShowcaseContext, report: dict[str, Any], milestones_seen: set[str]) -> None:
        self.ctx = ctx
        self.report = report
        self.milestones_seen = milestones_seen
        self.orb_ready_at: dict[int, int] = {}
        self.ecl_ready_at: int | None = None
        self.bolt_ready_at: int | None = None
        self.bank_ready_at: int | None = None
        self.shield_chg_seen_at: int | None = None
        self.shield_orb_hold_until: int = 0

    def now_f(self) -> int:
        return int(self.ctx.s.frame_count or 0)

    def _reaction_frames(self, salt: int) -> int:
        """Deterministic 6..10f human reaction latency computed once on threat onset."""
        return 6 + ((self.now_f() + salt) % 5)

    def update_threat_clocks(self, m: dict[str, Any]) -> None:
        now = self.now_f()
        for o in m["orbs"]:
            s = o["slot"]
            if o["state"] == 1:
                if s not in self.orb_ready_at:
                    self.orb_ready_at[s] = now + self._reaction_frames(s * 3)
            else:
                self.orb_ready_at.pop(s, None)

        if 32 < m["ecl_tmr"] <= 125 and (m["ecl_flags"] & 0x02) == 0:
            if self.ecl_ready_at is None:
                self.ecl_ready_at = now + self._reaction_frames(1)
        else:
            self.ecl_ready_at = None

        if m["bolt_tmr"] > 0:
            if self.bolt_ready_at is None:
                self.bolt_ready_at = now + self._reaction_frames(2)
        else:
            self.bolt_ready_at = None

        if (m["bank_slide"] & 0x3F) > 0:
            if self.bank_ready_at is None:
                self.bank_ready_at = now + self._reaction_frames(4)
        else:
            self.bank_ready_at = None

        if m["shield_chg"] > 0:
            if self.shield_chg_seen_at is None:
                self.shield_chg_seen_at = now
        else:
            self.shield_chg_seen_at = None

    def face_dir(self, btn: str, *, hold: int = 4) -> None:
        want = BUTTON_TO_DIR[btn]
        if (self.ctx.s.last["dir"] & 0x06) == want:
            return
        self.ctx.step(btn, hold, step_size=min(2, hold))

    def move_hold(self, btn: str, frames: int, *, stop_fn=None) -> None:
        """Commit to a smooth 6..14f D-pad hold, breaking early only on pit/throw/interrupt."""
        if not btn:
            self.ctx.step("", frames, step_size=2)
            return
        spent = 0
        while spent < frames:
            chunk = min(2, frames - spent)
            self.ctx.step(btn, chunk, step_size=chunk)
            spent += chunk
            if self.ctx.s.last["pit"] != 0:
                break
            if (self.ctx.s.r8(ADDR_MANTA_BASE + 0xFE) & 0x7F) != 0:
                break
            if stop_fn is not None and stop_fn():
                break

    def comfort_center_step(self, m: dict[str, Any]) -> str | None:
        """Return smooth diagonal centering vector only outside wide human comfort zone."""
        ride = m["ride"]
        if ride == 0:
            return None
        if 0 < m["vortex_tmr"] <= 140 and m["vortex_dir"] != 0:
            return "Left" if m["vortex_dir"] > 0 else "Right"
        pos = _carrier_center(m, ride)
        if pos is None:
            return None
        deadzone = 14 if ride == 1 else 10
        lx, ly = self.ctx.s.last["x"] + 8, self.ctx.s.last["y"] + 12
        dx, dy = pos[0] - lx, pos[1] - ly
        if abs(dx) <= deadzone and abs(dy) <= deadzone:
            return None
        return _diag_toward(lx, ly, pos[0], pos[1], diag_thresh=6)

    def _wait_action_ready(self, max_frames: int = 14) -> None:
        """Wait for sword timer ($3C), airborne recoil ($5D/$4D), or mid-hop Z to settle before fresh B/X/Y press."""
        for _ in range(max_frames):
            sw = self.ctx.s.r8(0x7E003C)
            st5d = self.ctx.s.r8(ADDR_LINK_STATE)
            st4d = self.ctx.s.r8(0x7E004D)
            z = self.ctx.s.last["z"]
            if sw == 0 and st5d == 0 and st4d == 0 and z in (0, 255):
                return
            self.ctx.step("", 1, step_size=1)

    def swing_sword(self, *, follow_frames: int = 10) -> None:
        """Natural human sword cadence: wait idle, B held 4f + follow-through until $3C clears (1f telemetry on hit frames)."""
        self.ctx._active_combat_action_flag = True
        try:
            self._wait_action_ready(max_frames=14)
            self.ctx.step("B", 4, step_size=1, force_telemetry=True)
            first = min(6, follow_frames)
            self.ctx.step("", first, step_size=1, force_telemetry=True)
            if follow_frames > first:
                self.ctx.step("", follow_frames - first, step_size=2)
            for _ in range(8):
                if self.ctx.s.r8(0x7E003C) == 0:
                    break
                self.ctx.step("", 1, step_size=1)
        finally:
            self.ctx._active_combat_action_flag = False

    def gust_jar_burst(self, direction: str, *, hold_frames: int = 22, owner_hint: int | None = None) -> None:
        """Face `direction`, inhale with Gust Jar (Y), release blast, and track `gust_dirs_tested` organically."""
        if direction not in self.report["gust_dirs_tested"]:
            self.report["gust_dirs_tested"].append(direction)
        self.ctx._active_combat_action_flag = True
        try:
            if (self.ctx.s.r8(ADDR_MANTA_BASE + 0xFE) & 0x7F) == 0:
                self._wait_action_ready(max_frames=10)
            self.face_dir(direction, hold=4)
            m_now = read_manta_state(self.ctx.s)
            near_break = (
                self.ctx.s.phase == "boss_calm_phase"
                or (owner_hint == 0 and bin(m_now["pm0"]).count("1") <= 1)
                or (owner_hint == 1 and bin(m_now["pm1"]).count("1") <= 1)
                or (bin(m_now["pm0"]).count("1") <= 1)
                or (bin(m_now["pm1"]).count("1") <= 1)
            )
            step_sz = 1 if near_break else 2
            spent = 0
            while spent < hold_frames:
                chunk = min(step_sz, hold_frames - spent)
                self.ctx.step("Y", chunk, step_size=chunk, force_telemetry=near_break)
                spent += chunk
                if (
                    spent >= 4
                    and self.ctx.s.phase == "boss_calm_phase"
                    and "gust_jar_puffs" not in self.milestones_seen
                ):
                    m_pull = read_manta_state(self.ctx.s)
                    if m_pull["pm0"] != 0:
                        self.milestones_seen.add("gust_jar_puffs")
                        self.ctx.milestone("boss_gust_jar_puffs", "Gust Jar stripping face clouds with SP-4 intact")
                        if "after_gust_jar" not in self.report["palette_check"]:
                            self.report["palette_check"]["after_gust_jar"] = read_obj_pal_cf(self.ctx.s)
                if (self.ctx.s.r8(ADDR_MANTA_BASE + 0xFE) & 0x7F) != 0:
                    return
            for _ in range(28):
                self.ctx.step("", 1, step_size=1, force_telemetry=True)
                if self.ctx.s.r8(ADDR_GUST_STATE) == 0:
                    break
                if (self.ctx.s.r8(ADDR_MANTA_BASE + 0xFE) & 0x7F) != 0:
                    break
        finally:
            self.ctx._active_combat_action_flag = False

    def cape_glide_to(
        self,
        target_ride: int,
        *,
        label: str,
        max_frames: int = 62,
        max_dist: int | None = None,
    ) -> bool:
        """Roc's Cape leap with carrier-edge pre-approach, velocity-lead steering & clean drop-in touchdown."""
        m = read_manta_state(self.ctx.s)
        pos = _carrier_center(m, target_ride)
        if pos is None:
            return False
        lx, ly = self.ctx.s.last["x"] + 8, self.ctx.s.last["y"] + 12
        if max_dist is not None and (abs(pos[0] - lx) + abs(pos[1] - ly)) > max_dist:
            return False
        start_ride = m["ride"]
        self.ctx._active_combat_action_flag = True
        landed = False
        gliding_frames = 0
        mid_glide_recorded = False
        steer_x = 0
        steer_y = 0
        hold_rem = 0
        cur_combo = ""
        prev_pos = pos
        vel_x = 0.0
        vel_y = 0.0

        try:
            if start_ride != 0:
                self._wait_action_ready(max_frames=12)
                m = read_manta_state(self.ctx.s)
                pos = _carrier_center(m, target_ride)
                if pos is None:
                    return False
                lx, ly = self.ctx.s.last["x"] + 8, self.ctx.s.last["y"] + 12
                # Step cleanly toward a safe inner margin of current carrier before jumping when far away.
                if start_ride != target_ride and (abs(pos[0] - lx) > 34 or abs(pos[1] - ly) > 24):
                    cur_c = _carrier_center(m, start_ride)
                    if cur_c is not None:
                        step_dx = 8 if start_ride == 3 else 10
                        step_dy = 3 if start_ride == 3 else 4
                        edge_x = cur_c[0] + (step_dx if pos[0] > cur_c[0] + 10 else (-step_dx if pos[0] < cur_c[0] - 10 else 0))
                        edge_y = cur_c[1] + (step_dy if pos[1] > cur_c[1] + 10 else (-step_dy if pos[1] < cur_c[1] - 10 else 0))
                        if abs(edge_x - lx) > 6 or abs(edge_y - ly) > 4:
                            self.move_hold(_diag_toward(lx, ly, edge_x, edge_y), 5)
                            m = read_manta_state(self.ctx.s)
                            if m["ride"] != start_ride or self.ctx.s.last["pit"] != 0:
                                return False
                            pos = _carrier_center(m, target_ride)
                            if pos is None:
                                return False
                            if max_dist is not None:
                                lx, ly = self.ctx.s.last["x"] + 8, self.ctx.s.last["y"] + 12
                                if (abs(pos[0] - lx) + abs(pos[1] - ly)) > max_dist:
                                    return False
                            lx, ly = self.ctx.s.last["x"] + 8, self.ctx.s.last["y"] + 12
                prev_pos = pos
            self.face_dir(_dir_toward(lx, ly, pos[0], pos[1]), hold=3)
            for f in range(max_frames):
                m = read_manta_state(self.ctx.s)
                pos = _carrier_center(m, target_ride)
                if pos is not None:
                    vel_x = 0.6 * vel_x + 0.4 * (pos[0] - prev_pos[0])
                    vel_y = 0.6 * vel_y + 0.4 * (pos[1] - prev_pos[1])
                    prev_pos = pos
                if m["ride"] == target_ride and f >= 6:
                    # Wait briefly for airborne Z/$5D to settle cleanly on target deck (so immediate B/Y never gets eaten).
                    for _ in range(8):
                        m_settle = read_manta_state(self.ctx.s)
                        if m_settle["ride"] != target_ride:
                            break
                        if self.ctx.s.last["z"] in (0, 255) and self.ctx.s.r8(ADDR_LINK_STATE) == 0:
                            break
                        self.ctx.step("", 1, step_size=1, force_telemetry=True)
                    landed = True
                    if start_ride == 2 and target_ride == 3:
                        vf_land = self.ctx._video_frame()
                        if vf_land is not None and len(self.ctx.v5_audit["gale_to_pad_land_vfs"]) < 16:
                            self.ctx.v5_audit["gale_to_pad_land_vfs"].append(vf_land)
                    break
                if self.ctx.s.last["pit"] != 0:
                    break

                if hold_rem <= 0 or pos is None:
                    if pos is not None:
                        lx, ly = self.ctx.s.last["x"] + 8, self.ctx.s.last["y"] + 12
                        raw_dx, raw_dy = pos[0] - lx, pos[1] - ly
                        dist_raw = abs(raw_dx) + abs(raw_dy)
                        if dist_raw > 26 and f < 34:
                            lead = min(7.0, dist_raw / 12.0)
                            aim_x = pos[0] + int(round(vel_x * lead))
                            aim_y = pos[1] + int(round(vel_y * lead))
                        else:
                            aim_x, aim_y = pos[0], pos[1]
                        dx, dy = aim_x - lx, aim_y - ly
                        # Hysteresis with neutral drop-in window inside +/-7 px so Link lands instead of overshooting
                        if abs(dx) <= 7:
                            steer_x = 0
                        elif steer_x == 0 or (steer_x > 0 and dx < -4) or (steer_x < 0 and dx > 4):
                            steer_x = 1 if dx > 7 else -1
                        if abs(dy) <= 6:
                            steer_y = 0
                        elif steer_y == 0 or (steer_y > 0 and dy < -4) or (steer_y < 0 and dy > 4):
                            steer_y = 1 if dy > 6 else -1

                        steer_parts: list[str] = []
                        if steer_x > 0:
                            steer_parts.append("Right")
                        elif steer_x < 0:
                            steer_parts.append("Left")
                        if steer_y > 0:
                            steer_parts.append("Down")
                        elif steer_y < 0:
                            steer_parts.append("Up")

                        tol_x = 14 if target_ride == 3 else 11
                        tol_y = 10
                        close = abs(raw_dx) <= tol_x and abs(raw_dy) <= tol_y
                        if (not close or gliding_frames < 10) and gliding_frames < 38:
                            steer_parts.insert(0, "X")
                        cur_combo = ",".join(steer_parts)
                        hold_rem = 3 if dist_raw <= 26 else 5
                    else:
                        cur_combo = "X" if gliding_frames < 22 else ""
                        hold_rem = 4

                if "X" in cur_combo:
                    gliding_frames += 1
                self.ctx.step(cur_combo, 1, step_size=1, force_telemetry=True)
                hold_rem -= 1

                if not mid_glide_recorded and gliding_frames == 9:
                    if "rocs_cape" not in self.milestones_seen and start_ride != target_ride:
                        self.milestones_seen.add("rocs_cape")
                        self.ctx.milestone("boss_rocs_cape_glide", "Roc's Cape combat glide between carriers")
                    if start_ride == 2 and target_ride == 3:
                        vf_mid = self.ctx._video_frame()
                        if vf_mid is not None and len(self.ctx.v5_audit["gale_to_pad_glide_vfs"]) < 16:
                            self.ctx.v5_audit["gale_to_pad_glide_vfs"].append(vf_mid)
                    mid_glide_recorded = True

            self.ctx.action_log.append({
                "action": "rocs_cape_glide_to",
                "label": label,
                "target_ride": target_ride,
                "landed": landed,
                "end_ride": read_manta_state(self.ctx.s)["ride"],
                "glide_frames": gliding_frames,
            })
            return landed
        finally:
            self.ctx._active_combat_action_flag = False

    def handle_mirror_light_and_orbs(
        self,
        m: dict[str, Any],
        *,
        preferred_target: int,
        delay_fire: bool = False,
    ) -> bool:
        """Deliberate Mirror Shield cadence:
        - Walk smoothly into beam lane after 6..10f reaction beat, hold shield steady
        - Hold absorbed charge visibly for 8..12f, then pivot cleanly and fire
        - Hold shield steady 8..14f toward incoming orbs (no 2f twitch-turning)
        """
        now = self.now_f()

        # 1. Holding absorbed light: hold visibly 10f (steady glint), then keep UP if overhead or aim, and tap A!
        if m["shield_chg"] > 0:
            held_for = now - (self.shield_chg_seen_at if self.shield_chg_seen_at is not None else now)
            tgt = m["shield_tgt"]
            if held_for < 10 or (delay_fire and m["shield_chg"] > 24):
                self.ctx._active_combat_action_flag = True
                self.ctx.step("", 2, step_size=2)
                self.ctx._active_combat_action_flag = False
                return True
            if m["ride"] - 1 != tgt:
                tx, ty = (m["mx"], m["my"] - 22) if tgt == 0 else (m["gx"], m["gy"] - 10)
                lx, ly = self.ctx.s.last["x"] + 8, self.ctx.s.last["y"] + 12
                dx, dy = tx - lx, ty - ly
                overhead_cone = 64 if (tgt == 0 and m["stance"] == 1) else 56
                if dy < -16 and abs(dx) <= overhead_cone:
                    want_btn = "Up"
                else:
                    y_thresh = (abs(dy) // 2) if (tgt == 0 and m["stance"] == 1) else abs(dy)
                    if abs(dx) >= y_thresh:
                        want_btn = "Right" if dx >= 0 else "Left"
                    else:
                        want_btn = "Down" if dy >= 0 else "Up"
                self.ctx._active_combat_action_flag = True
                try:
                    if (self.ctx.s.last["dir"] & 0x06) != BUTTON_TO_DIR[want_btn]:
                        self.face_dir(want_btn, hold=3)
                        self.ctx.step("", 2, step_size=1, force_telemetry=True)
                    if read_manta_state(self.ctx.s)["shield_chg"] > 0:
                        self.ctx.step("A", 2, step_size=1, force_telemetry=True)
                        self.ctx.step("", 6, step_size=1, force_telemetry=True)
                        if "mirror_reflect" not in self.milestones_seen:
                            self.milestones_seen.add("mirror_reflect")
                            self.ctx.milestone("boss_mirror_shield_reflect", "Mirror Shield firing reflected light bolt")
                finally:
                    self.ctx._active_combat_action_flag = False
                return True
            if m["pad_state"] < 2:
                self.cape_glide_to(3, label="off_target_to_fire_light", max_dist=112)
                return True

        # 2. Eclipse beam active -> wait human reaction beat, stand calmly in lane facing beam, hold steady
        if self.ecl_ready_at is not None and now >= self.ecl_ready_at:
            ecl_face = {0: "Up", 1: "Up", 2: "Left", 3: "Right"}.get(m["ecl_mode"], "Up")
            lx, ly = self.ctx.s.last["x"] + 8, self.ctx.s.last["y"] + 12
            ride_pos = _carrier_center(m, m["ride"])
            self.ctx._active_combat_action_flag = True
            try:
                if ride_pos is not None:
                    if m["ecl_mode"] == 0:
                        want_x = max(ride_pos[0] - 20, min(ride_pos[0] + 20, m["ecl_x"]))
                        dx = want_x - lx
                        if abs(dx) > 7:
                            hold = min(10, max(6, abs(dx)))
                            self.move_hold("Right" if dx > 0 else "Left", hold)
                            self.face_dir("Up", hold=2)
                            return True
                    elif m["ecl_mode"] == 1:
                        # Sweeping vertical column: position calmly near carrier center during warning, then hold UP!
                        if m["ecl_tmr"] > 80:
                            dx = ride_pos[0] - lx
                            if abs(dx) > 8:
                                hold = min(10, max(6, abs(dx)))
                                self.move_hold("Right" if dx > 0 else "Left", hold)
                                self.face_dir("Up", hold=2)
                                return True
                    else:
                        want_y = max(ride_pos[1] - 14, min(ride_pos[1] + 14, m["ecl_x"]))
                        dy = want_y - ly
                        if abs(dy) > 7:
                            hold = min(10, max(6, abs(dy)))
                            self.move_hold("Down" if dy > 0 else "Up", hold)
                            self.face_dir(ecl_face, hold=2)
                            return True
                self.face_dir(ecl_face, hold=4)
                self.ctx.step("", 4, step_size=2)
                return True
            finally:
                self.ctx._active_combat_action_flag = False

        # 3. Incoming enemy orb -> after reaction beat, face orb and hold steady 8..14f
        orb = _find_incoming_orb(self.ctx, m)
        if orb is not None:
            ready_at = self.orb_ready_at.get(orb["slot"], now)
            if now >= ready_at:
                self.ctx._active_combat_action_flag = True
                try:
                    if now >= self.shield_orb_hold_until:
                        lx, ly = self.ctx.s.last["x"] + 8, self.ctx.s.last["y"] + 12
                        face = _dir_toward(lx, ly, orb["x"], orb["y"])
                        self.face_dir(face, hold=4)
                        self.shield_orb_hold_until = self.now_f() + 10
                    self.ctx.step("", 4, step_size=2)
                    m2 = read_manta_state(self.ctx.s)
                    if "mirror_reflect" not in self.milestones_seen and any(o["state"] == 2 for o in m2["orbs"]):
                        self.milestones_seen.add("mirror_reflect")
                        self.ctx.milestone("boss_mirror_shield_reflect", "Mirror Shield reflecting Manta lightning orb")
                    return True
                finally:
                    self.ctx._active_combat_action_flag = False
        return False

    def punish_staggered(self, target_idx: int, *, max_hits: int = 2) -> bool:
        """Punish staggered Manta strictly during !MState_Staggered:
        - Mother (0): glide onto Mother's back (`ride == 1`) if needed and slash.
        - Gale (1): if on Cloud Pad (`ride == 3`), slash from Pad edge (`Manta_GaleStaggerSpot_Long` places Gale 30 px beside Link);
          if already on Gale (`ride == 2`), wait grounded idle and slash in place.
        """
        m = read_manta_state(self.ctx.s)
        st = m["st0"] if target_idx == 0 else m["st1"]
        if st != 2:
            return False
        if "stagger_reticle" not in self.milestones_seen:
            self.milestones_seen.add("stagger_reticle")
            who = "Mother" if target_idx == 0 else "Gale"
            self.ctx.milestone("boss_stagger_reticle", f"Pulsing 4-corner reticle on staggered {who}")

        if target_idx == 0:
            if m["ride"] == 0:
                for _ in range(10):
                    self.ctx.step("", 2, step_size=1)
                    m = read_manta_state(self.ctx.s)
                    if m["ride"] != 0:
                        break
            for _ in range(8):
                if m["my"] - m["origin_y"] >= 118 or m["st0"] != 2:
                    break
                self.ctx.step("", 2, step_size=1)
                m = read_manta_state(self.ctx.s)
            if m["ride"] != 1 and m["st0"] == 2:
                self.cape_glide_to(1, label="board_staggered_m0", max_dist=128)
                m = read_manta_state(self.ctx.s)
            if m["ride"] != 1:
                return False
            allowed_rides = (1,)
        else:
            if m["ride"] == 0:
                for _ in range(10):
                    self.ctx.step("", 2, step_size=1)
                    m = read_manta_state(self.ctx.s)
                    if m["ride"] != 0:
                        break
            if m["ride"] == 1 and m["pad_state"] == 0:
                self.cape_glide_to(3, label="mother_to_pad_for_gale_punish")
                m = read_manta_state(self.ctx.s)
            if m["ride"] not in (2, 3):
                return False
            allowed_rides = (m["ride"],)

        hits_landed = 0
        for _ in range(14):
            m = read_manta_state(self.ctx.s)
            st_now = m["st0"] if target_idx == 0 else m["st1"]
            if st_now == 5 or m["ride"] not in allowed_rides or hits_landed >= max_hits:
                break
            if st_now in (0, 4):
                break
            flash = m["flash0"] if target_idx == 0 else m["flash1"]
            if st_now == 2 and flash == 0:
                self._wait_action_ready(max_frames=14)
                m = read_manta_state(self.ctx.s)
                if (m["st0"] if target_idx == 0 else m["st1"]) != 2:
                    break
                tx, ty = (m["mx"], m["my"]) if target_idx == 0 else (m["gx"], m["gy"])
                lx, ly = self.ctx.s.last["x"] + 8, self.ctx.s.last["y"] + 12
                if target_idx == 0 and (abs(tx - lx) > 18 or abs(ty - ly) > 18):
                    self.move_hold(_diag_toward(lx, ly, tx, ty), 6)
                    lx, ly = self.ctx.s.last["x"] + 8, self.ctx.s.last["y"] + 12
                elif target_idx == 1 and m["ride"] == 3 and abs(tx - lx) > 36:
                    self.move_hold("Right" if tx > lx else "Left", 6)
                    lx, ly = self.ctx.s.last["x"] + 8, self.ctx.s.last["y"] + 12
                self.face_dir(_dir_toward(lx, ly, tx, ty), hold=2)
                hp_before = m["hp0"] if target_idx == 0 else m["hp1"]
                self.swing_sword(follow_frames=10)
                m_after = read_manta_state(self.ctx.s)
                hp_after = m_after["hp0"] if target_idx == 0 else m_after["hp1"]
                if hp_after < hp_before:
                    hits_landed += 1
            else:
                self.ctx.step("", 4, step_size=2)
        return True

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
    pilot = _HumanPilot(ctx, report, milestones_seen)

    # --- Stage 2A: Calm Twin Phase (Option A: Clouded Face Tink -> Gust Jar Up 3->2->1->Shatter -> Leap Off & Mirror Stagger -> 2-Hit Punish) ---
    ctx.s.phase = "boss_calm_phase"
    log("Act 2A: Calm Twin Phase — Exploratory face slash -> Gust Jar Up on front face -> leap to Pad/Gale -> Mirror stagger -> 2-hit punish")

    # Initial natural orientation beat on Mother's 3/3 dense face cloud dome
    ctx.step("", 8, step_size=2)
    m = read_manta_state(ctx.s)
    pilot.update_threat_clocks(m)
    if m["ride"] == 1 and m["pm0"] == 7:
        ctx.milestone("boss_mother_cloud_dome", "Mother dense 3/3 billowing cloud canopy over front face")
        # Step onto open mid-back & swing Up at clouded front face -> captures armored cloud-deflect wind-swirl cue!
        lx, ly = ctx.s.last["x"] + 8, ctx.s.last["y"] + 12
        if abs(m["mx"] - lx) > 14 or abs((m["my"] + 4) - ly) > 10:
            pilot.move_hold(_diag_toward(lx, ly, m["mx"], m["my"] + 4), 8)
        pilot.face_dir("Up", hold=4)
        pilot.swing_sword(follow_frames=8)
        m_tink = read_manta_state(ctx.s)
        if m_tink["tink_tmr"] > 0:
            ctx.milestone("boss_armored_cloud_tink", "Armored cloud-deflect wind swirl with zero body flash")

    # Organic calm combat loop: vacuum clouds off Mother's face, leap to Pad/Gale when bare so Mother casts/fires, stagger & punish to HP floor 2
    calm_budget = 1100
    gust_cooldown = 0
    board_cooldown = 0
    for tick in range(calm_budget):
        m = read_manta_state(ctx.s)
        _record_boss_pacing(m)
        pilot.update_threat_clocks(m)
        if m["sanctuary"] != 0 or m["withdraw"] >= 2 or m["phase2"] != 0:
            break
        if gust_cooldown > 0:
            gust_cooldown -= 1
        if board_cooldown > 0:
            board_cooldown -= 1

        if m["withdraw"] == 1 or m["mpat"] in (2, 3):
            if m["ride"] == 1:
                lx, ly = ctx.s.last["x"] + 8, ctx.s.last["y"] + 12
                dg = abs(m["gx"] - lx) + abs(m["gy"] - ly)
                dp = abs(m["pad_x"] - lx) + abs(m["pad_y"] - ly) if m["pad_state"] == 0 else 999
                tgt_r = 2 if dg <= dp + 24 else 3
                if min(dg, dp) <= 104 or m["mpat"] == 3:
                    log(f"Mother departing (withdraw={m['withdraw']} mpat={m['mpat']}): Roc's Cape to ride={tgt_r}!")
                    pilot.cape_glide_to(tgt_r, label="calm_mother_to_gale")
                    report["cape_glides"] += 1
                    continue
            ctx.step("", 6, step_size=2)
            continue

        if m["fell"] != 0 or m["ride"] == 0:
            ctx.step("", 4, step_size=4)
            continue

        # Staggered Mother or Gale? Punish strictly during !MState_Staggered!
        if m["st0"] == 2:
            pilot.punish_staggered(0, max_hits=2)
            continue
        if m["st1"] == 2:
            pilot.punish_staggered(1, max_hits=2)
            continue

        # React cleanly to Eclipse Beam / incoming orbs (after human reaction beat)
        if pilot.handle_mirror_light_and_orbs(m, preferred_target=0):
            continue

        # When Mother is bare on her back (`pm0 == 0`), capture her bare glowing face & leap to Pad/Gale so SHE fires orbs/light to stagger!
        if m["ride"] == 1 and m["pm0"] == 0 and m["st0"] in (0, 1):
            if "bare_eye" not in milestones_seen and m["flash0"] == 0:
                if read_d8fx_state(ctx.s)["break_tmr"] > 0:
                    ctx.step("", 4, step_size=2)
                    m = read_manta_state(ctx.s)
                if m["pm0"] == 0 and m["flash0"] == 0:
                    milestones_seen.add("bare_eye")
                    ctx.milestone("boss_bare_dorsal_eye", "Mother bare glowing front face uncovered for Mirror stagger")
            if board_cooldown == 0:
                lx, ly = ctx.s.last["x"] + 8, ctx.s.last["y"] + 12
                dp = abs(m["pad_x"] - lx) + abs((m["pad_y"] - 10) - ly) if m["pad_state"] == 0 else 999
                dg = abs(m["gx"] - lx) + abs(m["gy"] - ly) if m["hp1"] > 0 else 999
                tgt_r = 3 if (m["pad_state"] == 0 and dp <= dg + 16 and dp <= 104) else (2 if dg <= 100 else 3)
                if min(dp, dg) <= 104 and pilot.cape_glide_to(tgt_r, label="calm_bare_mother_to_vantage", max_dist=104):
                    report["cape_glides"] += 1
                    board_cooldown = 20
                    continue
                board_cooldown = 10

        # If on Pad/Gale while Mother has regrown clouds (pm0 != 0) and is active, leap back onto Mother's open mid-back to vacuum her face!
        if m["ride"] != 1 and m["pm0"] != 0 and m["st0"] == 0 and m["mpat"] in (0, 1) and board_cooldown == 0:
            if pilot.cape_glide_to(1, label="calm_board_mother_for_puffs", max_dist=108):
                report["cape_glides"] += 1
                board_cooldown = 18
                continue

        # Strip active face puffs on current carrier: walk onto Mother's mid-back & aim Up at front face (dy ~ -22)
        cur_owner = 0 if m["ride"] == 1 else (1 if m["ride"] == 2 else 0)
        puff = _find_active_puff(ctx, m, cur_owner)
        if puff is not None and gust_cooldown == 0:
            lx, ly = ctx.s.last["x"] + 8, ctx.s.last["y"] + 12
            if m["ride"] == 1:
                if abs(m["mx"] - lx) > 16 or ly < m["my"] - 6 or ly > m["my"] + 18:
                    pilot.move_hold(_diag_toward(lx, ly, m["mx"], m["my"] + 4), 8)
                    lx, ly = ctx.s.last["x"] + 8, ctx.s.last["y"] + 12
                pdir = _dir_toward(lx, ly, puff["x"], puff["y"])
                pilot.gust_jar_burst(pdir if puff["y"] < ly else "Up", hold_frames=22, owner_hint=0)
            else:
                pdir = _dir_toward(lx, ly, puff["x"], puff["y"])
                pilot.gust_jar_burst(pdir, hold_frames=22, owner_hint=cur_owner)
            gust_cooldown = 4
            if "gust_jar_puffs" not in milestones_seen:
                milestones_seen.add("gust_jar_puffs")
                ctx.milestone("boss_gust_jar_puffs", "Gust Jar stripping face clouds with SP-4 intact")
                ctx.step("", 4, step_size=2)
            if "after_gust_jar" not in report["palette_check"]:
                report["palette_check"]["after_gust_jar"] = read_obj_pal_cf(ctx.s)
            continue

        # Comfort-zone movement (deadzone=14 on Mother, 10 on Gale/Pad) + smooth 6..14f holds
        move_btn = pilot.comfort_center_step(m)
        if move_btn:
            lx, ly = ctx.s.last["x"] + 8, ctx.s.last["y"] + 12
            pos = _carrier_center(m, m["ride"])
            dist = int(math.hypot(pos[0] - lx, pos[1] - ly)) if pos else 16
            pilot.move_hold(move_btn, min(14, max(6, dist // 2)))
        else:
            # Watch the active caster (Mother when off her back, Gale when riding Mother)
            tgt_x, tgt_y = (m["gx"], m["gy"]) if m["ride"] == 1 else (m["mx"], m["my"])
            lx, ly = ctx.s.last["x"] + 8, ctx.s.last["y"] + 12
            want_dir = _dir_toward(lx, ly, tgt_x, tgt_y)
            if (ctx.s.last["dir"] & 0x06) != BUTTON_TO_DIR[want_dir]:
                pilot.face_dir(want_dir, hold=4)
            if (ctx._cur_idle_stall >= 48 or tick % 8 == 0) and m["ride"] != 0:
                sh_btn = "Left" if ((tick // 8) % 2 == 0) else "Right"
                pilot.move_hold(sh_btn, 8)
            else:
                ctx.step("", 8, step_size=2)

    if "after_gust_jar" not in report["palette_check"]:
        report["palette_check"]["after_gust_jar"] = read_obj_pal_cf(ctx.s)
    m_mid = read_manta_state(ctx.s)
    log(f"After Stage 2A: hp=[{m_mid['hp0']},{m_mid['hp1']}] withdraw={m_mid['withdraw']} phase2={m_mid['phase2']} ride={m_mid['ride']}")
    report["phases_reached"].append({"stage": "2A_end", "hp": [m_mid["hp0"], m_mid["hp1"]], "withdraw": m_mid["withdraw"]})

    # --- Stage 2B: Gale Solo Storm (Stall-Free Proactive Fight + Natural Bank Slide & Throw-Off) ---
    ctx.s.phase = "boss_storm_gale_solo"
    log("Act 2B: Storm Gale Solo — Stall-free proactive combat, Cape glides, Gust Jar, Mirror Light -> Stagger -> Sword finish")

    storm_gale_budget = 1500
    gale_slide_escape_done = False
    gale_throw_showcase_done = False
    gust_cooldown = 0
    board_cooldown = 0
    for tick in range(storm_gale_budget):
        m = read_manta_state(ctx.s)
        _record_boss_pacing(m)
        pilot.update_threat_clocks(m)
        if m["sanctuary"] != 0 or m["hp1"] == 0:
            break
        if gust_cooldown > 0:
            gust_cooldown -= 1
        if board_cooldown > 0:
            board_cooldown -= 1

        if m["fell"] != 0 or m["ride"] == 0:
            bt_rem = m["bank_throw"] & 0x7F
            if bt_rem > 0 and m["fell"] == 0 and m["pad_state"] == 0:
                if "gale_bank_throw" not in milestones_seen:
                    milestones_seen.add("gale_bank_throw")
                    ctx.milestone("boss_gale_bank_throw_reaction", "Gale natural throw-off launching Link toward Cloud Pad")
                gale_throw_showcase_done = True
                if bt_rem > 5:
                    lx, ly = ctx.s.last["x"] + 8, ctx.s.last["y"] + 12
                    steer = _diag_toward(lx, ly, m["pad_x"], m["pad_y"] - 10, diag_thresh=8)
                    ctx.step(steer, 2, step_size=1, force_telemetry=True)
                elif pilot.cape_glide_to(3, label="gale_throw_recovery_to_pad", max_frames=44, max_dist=120):
                    report["cape_glides"] += 1
                continue
            ctx.step("", 4, step_size=4)
            continue

        # 1. React to Gale bank-toward-pad warning (`bank_slide` bit 6 == 0)
        gale_slide_rem = (m["bank_slide"] & 0x3F) if (m["bank_slide"] & 0x40) == 0 else 0
        if m["ride"] == 2 and gale_slide_rem > 0:
            if not gale_slide_escape_done:
                if pilot.bank_ready_at is not None and pilot.now_f() >= pilot.bank_ready_at:
                    if "gale_bank_slide" not in milestones_seen:
                        milestones_seen.add("gale_bank_slide")
                        ctx.milestone("boss_gale_bank_slide_warning", "Gale banking toward Cloud Pad with chevron and slide")
                    if m["pad_state"] == 0 and gale_slide_rem <= 18:
                        vf_esc = ctx._video_frame()
                        if vf_esc is not None and len(ctx.v5_audit["gale_bank_escape_vfs"]) < 16:
                            ctx.v5_audit["gale_bank_escape_vfs"].append(vf_esc)
                        if pilot.cape_glide_to(3, label="gale_bank_slide_escape", max_dist=118):
                            gale_slide_escape_done = True
                            report["cape_glides"] += 1
                            if "storm_gale_pad" not in milestones_seen:
                                milestones_seen.add("storm_gale_pad")
                                ctx.milestone("boss_storm_gale_cloud_pad", "Storm Gale solo from 4x2 drifting Cloud Pad")
                            continue
                        gale_slide_escape_done = True
                ctx.step("", 4, step_size=2)
                continue
            elif not gale_throw_showcase_done:
                # 2nd bank cue: Link keeps footing near Gale's center while vacuuming/watching until Gale commits throw-off!
                lx, ly = ctx.s.last["x"] + 8, ctx.s.last["y"] + 12
                if abs(m["gx"] - lx) > 10 or abs(m["gy"] - ly) > 8:
                    pilot.move_hold(_diag_toward(lx, ly, m["gx"], m["gy"]), 6)
                else:
                    puff = _find_active_puff(ctx, m, 1)
                    if puff is not None and gust_cooldown == 0:
                        pilot.gust_jar_burst(_dir_toward(lx, ly, puff["x"], puff["y"]), hold_frames=14, owner_hint=1)
                        gust_cooldown = 4
                    else:
                        pilot.face_dir(_dir_toward(lx, ly, m["gx"], m["gy"] - 10), hold=4)
                        ctx.step("", 4, step_size=2)
                m_after = read_manta_state(ctx.s)
                if (m_after["bank_throw"] & 0x7F) > 0:
                    if "gale_bank_throw" not in milestones_seen:
                        milestones_seen.add("gale_bank_throw")
                        ctx.milestone("boss_gale_bank_throw_reaction", "Gale natural throw-off launching Link toward Cloud Pad")
                    gale_throw_showcase_done = True
                    ctx.step("", 4, step_size=1, force_telemetry=True)
                    if m_after["pad_state"] == 0 and pilot.cape_glide_to(3, label="gale_throw_recovery_to_pad", max_frames=55):
                        report["cape_glides"] += 1
                continue
            elif gale_slide_rem <= 18 and m["pad_state"] == 0:
                if pilot.cape_glide_to(3, label="gale_bank_slide_escape", max_dist=118):
                    report["cape_glides"] += 1
                    continue

        if m["ride"] == 3 and "storm_gale_pad" not in milestones_seen and tick > 12 and not (1 <= m["bolt_tmr"] <= 8):
            milestones_seen.add("storm_gale_pad")
            ctx.milestone("boss_storm_gale_cloud_pad", "Storm Gale solo from 4x2 drifting Cloud Pad")

        # 2. Always punish staggered Gale immediately (Mirror-stagger-only sword rule, ZERO stall!)
        if m["st1"] == 2:
            pilot.punish_staggered(1, max_hits=2)
            continue

        # 3. Hop lightning strikes cleanly after reaction beat
        if (
            0 < m["bolt_tmr"] <= 13
            and pilot.bolt_ready_at is not None
            and pilot.now_f() >= pilot.bolt_ready_at
        ):
            ctx._active_combat_action_flag = True
            ctx.step("X", 10, step_size=1, force_telemetry=True)
            ctx.step("", 6, step_size=1, force_telemetry=True)
            ctx._active_combat_action_flag = False
            continue

        # 4. Handle Mirror Light & incoming orbs proactively (never reflect-kill Gale while slide/throw/armored-board showcases remain!)
        if m["ride"] == 2 and m["pm1"] == 7 and ctx.v6_audit["gale_boarded_armored_samples"] < 3:
            ctx.step("", 2, step_size=1, force_telemetry=True)
            continue
        want_gale_board = (
            not gale_slide_escape_done
            or not gale_throw_showcase_done
            or (ctx.v6_audit["gale_boarded_armored_samples"] == 0 and m["pm1"] == 7)
        )
        if (m["hp1"] <= 2 or (ctx.v6_audit["gale_boarded_armored_samples"] == 0 and m["pm1"] == 7)) and want_gale_board and m["ride"] == 3:
            orb = _find_incoming_orb(ctx, m)
            if orb is not None:
                lx, ly = ctx.s.last["x"] + 8, ctx.s.last["y"] + 12
                dodge_x = "Left" if orb["x"] >= lx else "Right"
                pilot.move_hold(dodge_x, 8)
                pilot.face_dir("Down", hold=2)
                continue
        elif pilot.handle_mirror_light_and_orbs(m, preferred_target=1):
            continue

        # 5. Strip Gale front-head puffs or inhale nearby Mini Gyorgs with Gust Jar (hold off stripping from Pad until armored Gale has been boarded once)
        if m["pm1"] == 7 and m["st1"] in (0, 1) and ctx.v6_audit["gale_3_puff_oam_max"] < 5:
            ctx.step("", 2, step_size=1, force_telemetry=True)
            m = read_manta_state(ctx.s)
        wait_armored_board = want_gale_board and m["ride"] == 3 and ctx.v6_audit["gale_boarded_armored_samples"] == 0
        if m["pm1"] != 0 and gust_cooldown == 0 and not wait_armored_board:
            puff = _find_active_puff(ctx, m, 1)
            if puff is not None:
                lx, ly = ctx.s.last["x"] + 8, ctx.s.last["y"] + 12
                if abs(puff["x"] - lx) + abs(puff["y"] - ly) <= 104:
                    pilot.gust_jar_burst(_dir_toward(lx, ly, puff["x"], puff["y"]), hold_frames=20, owner_hint=1)
                    gust_cooldown = 4
                    continue
        active_mini = next((mn for mn in m["minis"] if mn["state"] in (1, 2)), None)
        if active_mini is not None and gust_cooldown == 0:
            lx, ly = ctx.s.last["x"] + 8, ctx.s.last["y"] + 12
            if abs(active_mini["x"] - lx) + abs(active_mini["y"] - ly) <= 92:
                pilot.gust_jar_burst(_dir_toward(lx, ly, active_mini["x"], active_mini["y"]), hold_frames=18)
                gust_cooldown = 8
                continue

        # 6. Once bare Gale is ready to reflect-stagger, return cleanly to Cloud Pad if riding Gale (unless waiting for 2nd bank throw)
        if (
            m["ride"] == 2
            and m["pm1"] == 0
            and gale_slide_escape_done
            and gale_throw_showcase_done
            and m["pad_state"] == 0
            and board_cooldown == 0
        ):
            if pilot.cape_glide_to(3, label="gale_to_pad_for_reflect", max_dist=112):
                report["cape_glides"] += 1
                board_cooldown = 16
                continue

        # 7. Proactively board Gale via Roc's Cape to showcase bank slide & throw-off when Gale sweeps near Cloud Pad
        if (
            m["ride"] == 3
            and m["hp1"] >= 1
            and m["st1"] == 0
            and m["gale_flip"] == 0
            and m["dive_t"] == 0
            and m["bank_throw"] == 0
            and (m["bank_slide"] & 0x3F) == 0
            and m["ecl_tmr"] == 0
            and m["bolt_tmr"] == 0
            and board_cooldown == 0
            and want_gale_board
        ):
            lx, ly = ctx.s.last["x"] + 8, ctx.s.last["y"] + 12
            gdx = abs(m["gx"] - lx)
            gdy = abs(m["gy"] - ly)
            if gdx <= 68 and gdy <= 42 and (gdx + gdy) <= 92:
                ctx.step("", 2, step_size=2)
                m2 = read_manta_state(ctx.s)
                lx2, ly2 = ctx.s.last["x"] + 8, ctx.s.last["y"] + 12
                if (abs(m2["gx"] - lx2) + abs(m2["gy"] - ly2)) <= (gdx + gdy) + 4:
                    lbl = "pad_to_gale_slide" if not gale_slide_escape_done else "pad_to_gale_combat"
                    if pilot.cape_glide_to(2, label=lbl, max_dist=94):
                        report["cape_glides"] += 1
                        board_cooldown = 22
                        continue
                    board_cooldown = 14
            else:
                # Shift gently inside Cloud Pad's safe center-half toward Gale while waiting for her orbit pass
                edge_x = m["pad_x"] + (8 if m["gx"] > m["pad_x"] + 14 else (-8 if m["gx"] < m["pad_x"] - 14 else 0))
                edge_y = (m["pad_y"] - 10) + (2 if m["gy"] > m["pad_y"] else (-2 if m["gy"] < m["pad_y"] - 20 else 0))
                if abs(edge_x - lx) > 6 or abs(edge_y - ly) > 5:
                    pilot.move_hold(_diag_toward(lx, ly, edge_x, edge_y), 6)
                    continue

        # 8. Comfort-zone movement + steady watch toward Gale
        move_btn = pilot.comfort_center_step(m)
        if move_btn:
            lx, ly = ctx.s.last["x"] + 8, ctx.s.last["y"] + 12
            pos = _carrier_center(m, m["ride"])
            dist = int(math.hypot(pos[0] - lx, pos[1] - ly)) if pos else 14
            pilot.move_hold(move_btn, min(12, max(6, dist // 2)))
        else:
            lx, ly = ctx.s.last["x"] + 8, ctx.s.last["y"] + 12
            want_dir = "Down" if (m["hp1"] <= 2 and want_gale_board and m["ride"] == 3) else _dir_toward(lx, ly, m["gx"], m["gy"])
            if (ctx.s.last["dir"] & 0x06) != BUTTON_TO_DIR[want_dir]:
                pilot.face_dir(want_dir, hold=4)
            if (ctx._cur_idle_stall >= 48 or tick % 8 == 0) and m["ride"] != 0:
                sh_btn = "Left" if ((tick // 8) % 2 == 0) else "Right"
                pilot.move_hold(sh_btn, 8)
            else:
                ctx.step("", 8, step_size=2)

    m_gale_down = read_manta_state(ctx.s)
    if m_gale_down["hp1"] == 0:
        ctx.step("", 10, step_size=2)
        ctx.sample_telemetry(force=True)
        m_burst = read_manta_state(ctx.s)
        ctx.v4_events["gale_death_link_ride"] = m_burst["ride"]
        ctx.milestone("boss_gale_death_burst", "Gale 48f radial death burst with Link safe on Cloud Pad")
        ctx.step("", 26, step_size=2)
        m_gale_down = read_manta_state(ctx.s)
    log(f"After Stage 2B: hp=[{m_gale_down['hp0']},{m_gale_down['hp1']}] withdraw={m_gale_down['withdraw']} ride={m_gale_down['ride']}")
    report["phases_reached"].append({"stage": "2B_end", "hp": [m_gale_down["hp0"], m_gale_down["hp1"]]})

    # --- Stage 2C: Aggro Solo Mother (LOW Face Strip -> Strip-Then-Surge -> Upper Screen Y=$5F L/C/R Perches -> Pad Reflect -> Crash & Finish) ---
    ctx.s.phase = "boss_aggro_mother"
    log("Act 2C: Aggro Solo Mother — LOW face strip -> Strip-Then-Surge -> Y=$5F L/C/R perches -> Pad reflect -> crash & finish")

    aggro_budget = 1600
    low_seen = False
    high_seen = False
    crash_seen = False
    was_high_before_stagger = False
    gust_cooldown = 0
    board_cooldown = 0
    high_ticks = 0

    for tick in range(aggro_budget):
        m = read_manta_state(ctx.s)
        _record_boss_pacing(m)
        pilot.update_threat_clocks(m)
        if m["sanctuary"] != 0 or m["hp0"] == 0:
            break
        if gust_cooldown > 0:
            gust_cooldown -= 1
        if board_cooldown > 0:
            board_cooldown -= 1

        if m["fell"] != 0 or m["ride"] == 0:
            bt_rem = m["bank_throw"] & 0x7F
            if bt_rem > 0 and m["fell"] == 0 and m["pad_state"] == 0:
                if bt_rem > 5:
                    lx, ly = ctx.s.last["x"] + 8, ctx.s.last["y"] + 12
                    steer = _diag_toward(lx, ly, m["pad_x"], m["pad_y"] - 10, diag_thresh=8)
                    ctx.step(steer, 2, step_size=1, force_telemetry=True)
                elif pilot.cape_glide_to(3, label="mother_surge_throw_to_pad", max_frames=44, max_dist=120):
                    report["cape_glides"] += 1
                continue
            ctx.step("", 4, step_size=4)
            continue

        # 1. Mother pre-HIGH surge warning (`bank_slide` bit 6 == 1) while riding Mother: feel slide -> leap back to Cloud Pad!
        mother_surge_rem = (m["bank_slide"] & 0x3F) if (m["bank_slide"] & 0x40) != 0 else 0
        if m["ride"] == 1 and mother_surge_rem > 0:
            if "mother_surge_warn" not in milestones_seen and mother_surge_rem <= 22:
                milestones_seen.add("mother_surge_warn")
                ctx.milestone("boss_mother_surge_warning", "Mother pre-HIGH surge warning toward Cloud Pad")
            if (
                mother_surge_rem <= 18
                and m["pad_state"] == 0
                and pilot.bank_ready_at is not None
                and pilot.now_f() >= pilot.bank_ready_at
            ):
                if pilot.cape_glide_to(3, label="mother_surge_to_pad", max_dist=132):
                    report["cape_glides"] += 1
                    board_cooldown = 20
                    continue
            ctx.step("", 4, step_size=2)
            continue

        mother_active = m["withdraw"] == 3 and m["mpat"] in (0, 1)
        if mother_active:
            if m["stance"] == 0 and m["st0"] == 0 and not low_seen and tick >= 1:
                low_seen = True
                ctx.milestone("boss_aggro_mother_low", "Aggro Mother LOW stance with face clouds off Cloud Pad")
            elif m["stance"] == 1 and m["st0"] == 0 and (m["my"] - m["origin_y"]) <= 99:
                high_ticks += 1
                if not high_seen:
                    high_seen = True
                    ctx.milestone("boss_aggro_mother_high", "Aggro Mother HIGH crimson flare at upper sky Y=$5F")
            if m["stance"] == 1:
                was_high_before_stagger = True

        # 2. Stagger crash handling: punish strictly after HIGH stance (never kill LOW before Y=$5F HIGH!)
        if m["st0"] == 2 and high_seen:
            if not crash_seen:
                crash_seen = True
                ctx.step("", 6, step_size=2)
                ctx.milestone("boss_aggro_stagger_crash", "Aggro Mother stagger crash from upper sky to LOW")
            pilot.punish_staggered(0, max_hits=2)
            continue

        # 3. Leap onto LOW Mother's open mid-back when she has face cloud cover -> aim Up to strip clouds -> triggers Strip-Then-Surge!
        if (
            m["ride"] == 3
            and m["stance"] == 0
            and m["pm0"] != 0
            and m["st0"] == 0
            and m["mpat"] in (0, 1)
            and m["withdraw"] == 3
            and m["ecl_tmr"] == 0
            and m["bolt_tmr"] == 0
            and board_cooldown == 0
        ):
            if pilot.cape_glide_to(1, label="aggro_pad_to_low_mother", max_dist=132):
                report["cape_glides"] += 1
                board_cooldown = 16
                continue
            board_cooldown = 8

        # While riding LOW Mother with face clouds, aim Up with Gust Jar to vacuum clouds off her front face!
        if m["ride"] == 1 and m["stance"] == 0 and m["pm0"] != 0 and gust_cooldown == 0:
            puff = _find_active_puff(ctx, m, 0)
            if puff is not None:
                lx, ly = ctx.s.last["x"] + 8, ctx.s.last["y"] + 12
                if abs(m["mx"] - lx) > 16 or ly < m["my"] - 6 or ly > m["my"] + 18:
                    pilot.move_hold(_diag_toward(lx, ly, m["mx"], m["my"] + 4), 8)
                    lx, ly = ctx.s.last["x"] + 8, ctx.s.last["y"] + 12
                pdir = _dir_toward(lx, ly, puff["x"], puff["y"])
                pilot.gust_jar_burst(pdir if puff["y"] < ly else "Up", hold_frames=22, owner_hint=0)
                gust_cooldown = 4
                continue

        # Once bare on LOW Mother (waiting for Strip-Then-Surge <= 32f), wait calmly for surge slide; return to Pad only on HIGH/withdraw
        if m["ride"] == 1 and m["pad_state"] == 0 and m["st0"] != 2:
            if m["stance"] == 1 or m["withdraw"] != 3:
                if pilot.cape_glide_to(3, label="aggro_mother_to_pad", max_dist=116):
                    report["cape_glides"] += 1
                    board_cooldown = 18
                    continue
            elif m["pm0"] == 0 and m["stance"] == 0 and (m["stance_tmr"] > 48 or m["st0"] == 0):
                # Strip-Then-Surge clamps StanceTmr <= 32 -> wait calmly 6f for surge slide!
                ctx.step("", 6, step_size=2)
                continue

        # 4. Hop lightning strikes cleanly
        if (
            0 < m["bolt_tmr"] <= 13
            and pilot.bolt_ready_at is not None
            and pilot.now_f() >= pilot.bolt_ready_at
        ):
            ctx._active_combat_action_flag = True
            ctx.step("X", 10, step_size=1, force_telemetry=True)
            ctx.step("", 6, step_size=1, force_telemetry=True)
            ctx._active_combat_action_flag = False
            continue

        def _dodge_or_hop_orb_facing_down(orb_obj: dict[str, Any]) -> None:
            lx_o, ly_o = ctx.s.last["x"] + 8, ctx.s.last["y"] + 12
            pilot.face_dir("Down", hold=1)
            if abs(orb_obj["x"] - lx_o) <= 44 and abs(orb_obj["y"] - ly_o) <= 44:
                ctx._active_combat_action_flag = True
                ctx.step("X", 10, step_size=1, force_telemetry=True)
                ctx.step("", 4, step_size=1, force_telemetry=True)
                ctx._active_combat_action_flag = False
                pilot.face_dir("Down", hold=1)
            else:
                if orb_obj["x"] < lx_o and lx_o < m["pad_x"] + 12:
                    pilot.move_hold("Right", 4)
                    pilot.face_dir("Down", hold=1)
                elif orb_obj["x"] > lx_o and lx_o > m["pad_x"] - 12:
                    pilot.move_hold("Left", 4)
                    pilot.face_dir("Down", hold=1)
                else:
                    ctx.step("", 4, step_size=2)

        # 5. Wait for HIGH Y=$5F + L/C/R perch cycling (high_x_span >= 44) and HIGH Mother UP+A beam!
        high_x_span = ctx.v6_audit.get("mother_aggro_high_x_span", 0)
        wait_for_perch_shift = (
            m["stance"] == 1
            and high_seen
            and high_x_span < 44
            and high_ticks < 240
        )
        need_overhead_beam = (
            ctx.v6_audit.get("sky_beam_high_mother_up_a_shots", 0) == 0
            and m["stance"] == 1
            and m["hp0"] <= 3
            and high_ticks < 640
        )
        if not high_seen and m["ride"] == 3:
            lx, ly = ctx.s.last["x"] + 8, ctx.s.last["y"] + 12
            if m["ecl_tmr"] > 0 and m["ecl_mode"] in (0, 1):
                want_x = m["pad_x"] + (-20 if m["ecl_x"] >= m["pad_x"] else 20)
                if abs(want_x - lx) > 6:
                    pilot.face_dir("Down", hold=1)
                    pilot.move_hold("Right" if want_x > lx else "Left", 8)
                    pilot.face_dir("Down", hold=1)
                    continue
            orb = _find_incoming_orb(ctx, m)
            if orb is not None:
                _dodge_or_hop_orb_facing_down(orb)
                continue
        elif wait_for_perch_shift and m["ride"] == 3 and m["ecl_tmr"] > 0 and m["ecl_mode"] in (0, 1):
            lx, ly = ctx.s.last["x"] + 8, ctx.s.last["y"] + 12
            want_x = m["pad_x"] + (-16 if m["ecl_x"] >= m["pad_x"] else 16)
            pilot.face_dir("Down", hold=1)
            if abs(want_x - lx) > 6:
                pilot.move_hold("Right" if want_x > lx else "Left", 6)
                pilot.face_dir("Down", hold=1)
            else:
                ctx.step("", 4, step_size=2)
            continue
        elif (wait_for_perch_shift or need_overhead_beam) and m["ecl_tmr"] == 0 and m["shield_chg"] == 0:
            orb = _find_incoming_orb(ctx, m)
            if orb is not None:
                _dodge_or_hop_orb_facing_down(orb)
                continue
        elif high_seen or m["stance"] == 1:
            delay_high_fire = (
                m["stance"] == 1
                and abs(m["mx"] - (ctx.s.last["x"] + 8)) > 64
                and m["shield_chg"] > 24
            )
            if pilot.handle_mirror_light_and_orbs(m, preferred_target=0, delay_fire=delay_high_fire):
                if m["stance"] == 1 and m["ride"] == 3 and "aggro_high_pad_reflect" not in milestones_seen and m["shield_chg"] > 0:
                    milestones_seen.add("aggro_high_pad_reflect")
                    ctx.milestone("boss_aggro_high_pad_reflect", "Link reflecting HIGH Mother blast from 4x2 Cloud Pad")
                continue

        # 6. Comfort-zone movement + steady watch toward Mother (face Down while dodging perch/beam wait)
        hold_down_wait = (
            (m["ecl_tmr"] == 0 and m["shield_chg"] == 0 and (wait_for_perch_shift or need_overhead_beam))
            or (not high_seen and m["ride"] == 3)
        )
        orb_active = any(o["state"] == 1 for o in m["orbs"])
        lx, ly = ctx.s.last["x"] + 8, ctx.s.last["y"] + 12
        if m["ride"] == 3:
            dx_pad = m["pad_x"] - lx
            dy_pad = (m["pad_y"] - 12) - ly
            if abs(dy_pad) > 6:
                step_btn = "Down" if dy_pad > 0 else "Up"
                step_hold = min(8, max(3, abs(dy_pad)))
                pilot.move_hold(step_btn, step_hold)
                if hold_down_wait:
                    pilot.face_dir("Down", hold=1)
                continue
            elif abs(dx_pad) > 10 and not (hold_down_wait and orb_active):
                step_btn = "Right" if dx_pad > 0 else "Left"
                step_hold = min(8, max(3, abs(dx_pad)))
                pilot.move_hold(step_btn, step_hold)
                if hold_down_wait:
                    pilot.face_dir("Down", hold=1)
                continue
        move_btn = pilot.comfort_center_step(m)
        if move_btn:
            pos = _carrier_center(m, m["ride"])
            dist = int(math.hypot(pos[0] - lx, pos[1] - ly)) if pos else 14
            pilot.move_hold(move_btn, min(12, max(6, dist // 2)))
            if hold_down_wait:
                pilot.face_dir("Down", hold=1)
        else:
            want_dir = "Down" if hold_down_wait else _dir_toward(lx, ly, m["mx"], m["my"])
            if (ctx.s.last["dir"] & 0x06) != BUTTON_TO_DIR[want_dir]:
                pilot.face_dir(want_dir, hold=1 if want_dir == "Down" else 4)
            if (ctx._cur_idle_stall >= 48 or tick % 8 == 0) and m["ride"] != 0:
                if hold_down_wait and orb_active:
                    ctx.step("", 4, step_size=2)
                    pilot.face_dir("Down", hold=1)
                elif m["ride"] == 3:
                    sh_btn = "Right" if m["pad_x"] >= lx else "Left"
                    pilot.move_hold(sh_btn, 4)
                else:
                    sh_btn = "Left" if ((tick // 8) % 2 == 0) else "Right"
                    pilot.move_hold(sh_btn, 8)
                if hold_down_wait and not orb_active:
                    pilot.face_dir("Down", hold=1)
            else:
                ctx.step("", 8, step_size=2)

    ctx.flush_move_hold()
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
    seen_0412_low = False
    upload_wait_frames = 0
    upload_done_frames = 0

    for tick in range(1100):
        mod = ctx.s.last["module"]
        sub = ctx.s.last["submodule"]
        indoors = ctx.s.last["indoors"]
        area = ctx.s.r8(ADDR_AREA)
        bright = ctx.s.r8(ADDR_BRIGHT)

        if indoors == 0 and area == 0xA4:
            break

        if indoors == 1 and ctx.s.last["room"] == 0x0096 and mod == 7 and sub == 0:
            blow_t = ctx.s.r8(ADDR_MANTA_BASE + 0x04)
            if blow_t > 0:
                if blow_t >= 100:
                    seen_act4_finale = True
                if seen_act4_finale and not mother_finale_snapped and 48 <= blow_t <= 92:
                    ctx.milestone("boss_mother_finale_burst", "Mother 3-beat Action-4 finale strobe and explosions")
                    mother_finale_snapped = True
                if blow_t <= 10:
                    ctx.step("", 1, step_size=1, force_telemetry=True)
                else:
                    ctx.step("", 2, step_size=2)
                continue

        rphase = ctx.s.r8(ADDR_RING_PHASE)
        crystals_7a = ctx.s.r8(ADDR_CRYSTALS)
        vram_0412 = ctx.s.r8(ADDR_INC_VRAM_0412)
        if rphase not in seen_ring and (rphase > 0 or mod == 0x16 or (mod == 7 and sub == 0x18)):
            seen_ring.add(rphase)
            report["ring_phases_seen"].append(rphase)
            log(f"Ending Ring Ceremony phase={rphase} mod=${mod:02X} sub=${sub:02X}")

        if mod == 7 and rphase == 4 and plunge_start_emu is None:
            plunge_start_emu = ctx.s.frame_count
        if plunge_start_emu is not None and plunge_fadeout_emu is None and bright == 0:
            plunge_fadeout_emu = ctx.s.frame_count

        # Step 1f with force_telemetry from Essence pickup submodule $18 through all $0412=$0C..$0F upload states
        if 0x0C <= vram_0412 < 0x10:
            seen_0412_low = True
        if (
            (mod == 7 and sub == 0x18)
            or (0x0C <= vram_0412 < 0x10)
            or (seen_0412_low and (vram_0412 < 0x10 or (rphase <= 1 and upload_done_frames < 12)))
        ):
            if seen_0412_low and vram_0412 >= 0x10:
                upload_done_frames += 1
            ctx.step("", 1, step_size=1, force_telemetry=True)
            continue

        if not essence_ring_snapped and rphase in (1, 2) and (vram_0412 >= 0x10 or rphase >= 2):
            ctx.step("", 16, step_size=4)
            ctx.milestone("ending_eighth_essence_ring", "8th Essence Ring Ceremony descending on Sanctuary Cloud")
            essence_ring_snapped = True
            continue

        if not plunge_snapped and mod == 7 and rphase == 4:
            ctx.step("", 10, step_size=2)
            ctx.milestone("ending_plunge_sky", "Sanctuary Cloud breaks as Link plunges toward Lyra Sea")
            plunge_snapped = True
            continue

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

        if mod == 7 and sub == 0 and tick > 25:
            anc_types = ctx.s.block(0x7E0C4A, 10)
            anc_idx = next((i for i, t in enumerate(anc_types) if t == 0x29), None)
            if anc_idx is not None:
                ax = ctx.s.r8(0x7E0C04 + anc_idx) | (ctx.s.r8(0x7E0C18 + anc_idx) << 8)
                ay = ctx.s.r8(0x7E0BFA + anc_idx) | (ctx.s.r8(0x7E0C0E + anc_idx) << 8)
                lx, ly = ctx.s.last["x"], ctx.s.last["y"]
                near_pendant = abs(ax - lx) <= 36 and abs(ay - ly) <= 36
                if abs(ax - lx) > 6 or abs(ay - ly) > 6:
                    if near_pendant:
                        ctx.step(_diag_toward(lx, ly, ax, ay, diag_thresh=4), 1, step_size=1, force_telemetry=True)
                    else:
                        ctx.step(_diag_toward(lx, ly, ax, ay, diag_thresh=4), 4, step_size=2)
                    continue
                if not seen_0412_low and upload_wait_frames < 120:
                    upload_wait_frames += 1
                    ctx.step("", 1, step_size=1, force_telemetry=True)
                    continue
        if (crystals_7a & 0x80) != 0 and not seen_0412_low and rphase == 0 and upload_wait_frames < 120:
            upload_wait_frames += 1
            ctx.step("", 1, step_size=1, force_telemetry=True)
            continue

        ctx.step("", 4, step_size=4)

    sd_runner.require(
        ctx.s.last["indoors"] == 0 and ctx.s.r8(ADDR_AREA) == 0xA4,
        f"Did not reach OW $A4 Lyra Sea ending: indoors={ctx.s.last['indoors']} area=${ctx.s.r8(ADDR_AREA):02X}",
    )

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
            if st == 1 and not splash_snapped and arr["link_drop_y"] == 0:
                ctx.step("", 2, step_size=2)
                ctx.milestone("ending_a4_link_splash", "Link plunges into Lyra Sea with blue-white splash")
                splash_snapped = True
            elif st == 2 and not boat_farore_snapped and arr["boat_off_x"] >= -24 and arr["farore_off_y"] <= 84:
                ctx.milestone("ending_a4_boat_farore_glide", "Empty KoRL hull approaches left as Farore glides down")
                boat_farore_snapped = True
            elif st == 4 and not catch_land_snapped and arr["tmr"] >= 12:
                ctx.milestone("ending_a4_korl_catch_farore", "KoRL catches Link right with Farore perched beside prow")
                catch_land_snapped = True
            elif st == 4 and not merge_snapped and arr["tmr"] >= 35:
                ctx.milestone("ending_a4_farore_merge", "Farore sparkle-merges cleanly aboard King of Red Lions")
                merge_snapped = True
            if st == 0 and stages_seen:
                break

        step_n = 2 if (mod == 9 and sub == 0) else 4
        ctx.step("", step_n, step_size=step_n)

    sail_x0 = ctx.s.last["x"]
    ctx.step("Right", 24, step_size=4)
    sail_x1 = ctx.s.last["x"]
    ctx.step("", 18, step_size=4)
    ctx.milestone("ending_lyra_sea_korl", "Lyra Sea KoRL sailing freely after Farore merge")
    ctx.step("", 16, step_size=4)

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
    report["final_crystals"] = f"${ctx.s.r8(ADDR_CRYSTALS):02X}"
    report["loomi_drop_tmr_end"] = ctx.s.r8(0x7ED48B)
    return report


# ---------------------------------------------------------------------------
# Boot, Strip Renderers & Fun-Factor Report
# ---------------------------------------------------------------------------

def fast_cold_boot(session: sd_runner.SceneSession) -> None:
    """Fast title -> file select -> gameplay boot using 12-frame chunks."""
    sd_runner._pause_settled(session.b)

    def _step(count: int, btn: str = "") -> dict[str, Any]:
        info = session.b.get_rom_info()
        before = sd_runner.native.number(info["frameCount"])
        session.input(btn)
        try:
            resp = session.b.send_command("FRAME", {"count": str(count)})
            if not resp.get("success"):
                sd_runner._pause_settled(session.b)
                time.sleep(0.05)
                resp = session.b.send_command("FRAME", {"count": str(count)})
            sd_runner.require(resp.get("success"), f"boot FRAME rejected: {resp}")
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


def _render_labeled_strip(
    video_src: Path,
    panels: list[tuple[str, int]],
    out_path: Path,
    *,
    cols: int = 6,
    label_rgb: tuple[int, int, int] = (120, 240, 255),
) -> Path | None:
    from PIL import Image, ImageDraw

    if not panels or not video_src.is_file():
        return None
    unique_sorted = sorted({vf for _, vf in panels if vf >= 0})
    if not unique_sorted:
        return None
    tmp_dir = out_path.parent / f"_{out_path.stem}_tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    try:
        expr = "+".join(f"eq(n\\,{vf})" for vf in unique_sorted)
        subprocess.run(
            [
                "ffmpeg", "-y", "-v", "error", "-i", str(video_src),
                "-vf", f"select='{expr}'", "-fps_mode", "passthrough",
                str(tmp_dir / "f_%04d.png"),
            ],
            check=True,
        )
        extracted = sorted(tmp_dir.glob("f_*.png"))
        vf_to_path = {vf: fp for vf, fp in zip(unique_sorted, extracted)}
        resolved = [(tag, vf, vf_to_path[vf]) for tag, vf in panels if vf in vf_to_path]
        if not resolved:
            return None
        tw, th, pad = 256, 224, 16
        nrows = (len(resolved) + cols - 1) // cols
        sheet = Image.new("RGB", (cols * tw, nrows * (th + pad)), (18, 20, 26))
        draw = ImageDraw.Draw(sheet)
        for idx, (tag, vf, fp) in enumerate(resolved):
            r, c = divmod(idx, cols)
            im = Image.open(fp).convert("RGB")
            if im.size != (tw, th):
                im = im.resize((tw, th), Image.NEAREST)
            sheet.paste(im, (c * tw, r * (th + pad) + pad))
            draw.text((c * tw + 4, r * (th + pad) + 2), f"{tag} vf={vf}", fill=label_rgb)
        sheet.save(out_path)
        return out_path
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def build_transition_audit_strip(video_src: Path, telemetry_path: Path, out_path: Path) -> Path | None:
    """Build a labeled contact sheet auditing TotT room transitions and Sanctuary Cloud plunge."""
    if not video_src.is_file() or not telemetry_path.is_file():
        return None
    rows = [json.loads(line) for line in telemetry_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if not rows:
        return None

    anchors: list[tuple[str, list[int]]] = []

    def _first_vf(pred) -> int | None:
        for r in rows:
            vf = r.get("video_frame")
            if vf is not None and pred(r):
                return int(vf)
        return None

    vf_91_scroll = _first_vf(lambda r: r["wram"].get("room") == 0x0091 and r["wram"].get("submodule") == 2)
    vf_91_land = _first_vf(lambda r: r["wram"].get("room") == 0x0091 and r["wram"].get("submodule") == 0)
    if vf_91_scroll is not None and vf_91_land is not None:
        anchors.append(("90->91", [vf_91_scroll - 2, vf_91_scroll + 4, vf_91_land - 4, vf_91_land - 1, vf_91_land, vf_91_land + 2, vf_91_land + 4, vf_91_land + 6]))

    vf_q_start = _first_vf(lambda r: r["wram"].get("room") == 0x0091 and r["wram"].get("submodule") == 1)
    vf_q_end = _first_vf(lambda r: vf_q_start is not None and (r.get("video_frame") or 0) > vf_q_start and r["wram"].get("room") == 0x0091 and r["wram"].get("submodule") == 0)
    if vf_q_start is not None and vf_q_end is not None:
        mid = (vf_q_start + vf_q_end) // 2
        anchors.append(("91-quad", [vf_q_start - 2, vf_q_start + 8, mid, vf_q_end - 2, vf_q_end, vf_q_end + 4]))

    vf_a6_nw = _first_vf(lambda r: r["wram"].get("room") == 0x00A6 and r["wram"].get("submodule") == 1)
    vf_a6_nw_end = _first_vf(lambda r: vf_a6_nw is not None and (r.get("video_frame") or 0) > vf_a6_nw and r["wram"].get("room") == 0x00A6 and r["wram"].get("submodule") == 0)
    if vf_a6_nw is not None and vf_a6_nw_end is not None:
        anchors.append(("A6-SW->NW", [vf_a6_nw - 2, vf_a6_nw + 8, vf_a6_nw_end, vf_a6_nw_end + 8]))

    vf_drop_ms = _first_vf(lambda r: r.get("label") == "milestone:walkup_a6_nw_hole_drop")
    vf_96_start = _first_vf(lambda r: r["wram"].get("room") == 0x0096)
    vf_96_sub7 = _first_vf(lambda r: r["wram"].get("room") == 0x0096 and r["wram"].get("submodule") == 7)
    if vf_drop_ms is not None and vf_96_start is not None:
        anchors.append(("A6-hole->96", [vf_drop_ms - 6, vf_drop_ms, vf_drop_ms + 8, vf_96_start, vf_96_start + 12, vf_96_start + 32]))
    if vf_96_sub7 is not None:
        anchors.append(("A6->96-fade", [vf_96_sub7 + 16, vf_96_sub7 + 40, vf_96_sub7 + 64, vf_96_sub7 + 96, vf_96_sub7 + 120, vf_96_sub7 + 144]))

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
    return _render_labeled_strip(video_src, sorted(wanted, key=lambda x: x[1]), out_path, cols=6, label_rgb=(255, 240, 120))


def build_r6_mechanics_and_feel_strip(
    video_src: Path,
    telemetry_path: Path,
    v4_events: dict[str, Any],
    v5_audit: dict[str, Any],
    v6_audit: dict[str, Any],
    out_path: Path,
) -> Path | None:
    """Build native 256x224 24-panel Round-6 mechanics & feel proof strip."""
    if not video_src.is_file() or not telemetry_path.is_file():
        return None
    rows = [json.loads(line) for line in telemetry_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if not rows:
        return None

    r96_rows = [r for r in rows if r.get("wram", {}).get("room") == 0x0096 and r.get("video_frame") is not None]
    a4_rows = [r for r in rows if r.get("phase") == "ending_lyra_sea_korl" and r.get("video_frame") is not None]
    wanted: list[tuple[str, int]] = []
    seen_vf: set[int] = set()

    def _first_vf(src_rows: list[dict[str, Any]], pred) -> int | None:
        for r in src_rows:
            vf = int(r["video_frame"])
            if vf not in seen_vf and pred(r):
                return vf
        return None

    def _pick(lst: list[int], idx: int = 0) -> int | None:
        if not lst:
            return None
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

    # Row 1: 3/3 Face Dome -> Cloud Deflect Cue -> 2/3 -> 1/3 -> Shatter -> Bare Glowing Front Face
    _add("3/3 Face Dome", _pick(v6_audit.get("dome_3_vfs", []), 0)
         or _first_vf(r96_rows, lambda r: r.get("phase") == "boss_calm_phase" and r["wram"].get("manta_pm0") == 7))
    _add("Cloud Deflect Cue", _pick(v6_audit.get("armored_cloud_tink_vfs", []), 0))
    _add("2/3 Face Dome", _pick(v6_audit.get("dome_2_vfs", []), 0)
         or _first_vf(r96_rows, lambda r: r["wram"].get("manta_pm0") in (3, 5, 6)))
    _add("1/3 Face Dome", _pick(v6_audit.get("dome_1_vfs", []), 0)
         or _first_vf(r96_rows, lambda r: r["wram"].get("manta_pm0") in (1, 2, 4)))
    _add("Face Shield Shatter", _pick(v6_audit.get("shield_break_vfs", []), 0))
    _add("Bare Glowing Face", _pick(v6_audit.get("bare_mother_eye_vfs", []), 0)
         or _first_vf(r96_rows, lambda r: r["wram"].get("manta_pm0") == 0 and r["wram"].get("manta_st0") in (0, 1) and r["wram"].get("manta_flash0", 0) == 0))

    # Row 2: Stagger Punish, Gale Bare Core, Stagger Reticle, Clean Pad Descent Behind Link, Touchdown, 4x2 Pad
    _add("Stagger Sword Hit", _pick(v6_audit.get("stagger_sword_hit_vfs", []), 0))
    _add("Gale Bare Face", _pick(v6_audit.get("bare_gale_core_vfs", []), 0)
         or _first_vf(r96_rows, lambda r: r["wram"].get("manta_pm1") == 0 and r["wram"].get("manta_st1") in (0, 1)))
    _add("Stagger Reticle", _pick(v4_events.get("stagger_mother_vfs", []), 1)
         or _pick(v4_events.get("stagger_gale_vfs", []), 1)
         or _pick(v4_events.get("stagger_mother_vfs", []), 0))
    _add("Pad Descent Behind", _pick(v6_audit.get("pad_descent_clean_vfs", []), 0)
         or _pick(v5_audit.get("gale_to_pad_glide_vfs", []), 0))
    _add("Pad Touchdown", _pick(v5_audit.get("gale_to_pad_land_vfs", []), 0)
         or _first_vf(
             r96_rows,
             lambda r: r.get("phase") == "boss_storm_gale_solo"
             and r["wram"].get("manta_ride") == 3
             and r["wram"].get("link_z") == 0,
         ))
    _add("4x2 Plush Pad", _first_vf(
        r96_rows,
        lambda r: r.get("phase") in ("boss_storm_gale_solo", "boss_aggro_mother")
        and r["wram"].get("manta_ride") == 3
        and not (1 <= r["wram"].get("manta_bolt_tmr", 0) <= 8),
    ))

    # Row 3: Gale Bank Slide + Natural Throw-Off, Strip->Surge & Upper-Sky HIGH Perches / Pad Reflect
    gale_slides = v5_audit.get("gale_bank_slide_vfs", [])
    _add("Gale Bank Cue", _pick(gale_slides, 1) or _pick(gale_slides, 0))
    _add("Slide->Pad Leap", _pick(v5_audit.get("gale_bank_escape_vfs", []), 0))
    th0 = _pick(v5_audit.get("gale_bank_throw_vfs", []), 0)
    if th0 is not None:
        _add("Gale Throw-Off!", th0)
        _add("Throw Recovery", th0 + 10)
    else:
        _add("Gale Dive Tell", _pick(v4_events.get("gale_dive_tell_vfs", []), 0))
        _add("Storm Bolt Warn", _pick(v4_events.get("storm_bolt_warn_vfs", []), 0))
    _add("Upper Sky Y=$5F", _pick(v6_audit.get("mother_aggro_high_vfs", []), 0)
         or _pick(v5_audit.get("solo_aggro_high_cast_vfs", []), 0)
         or _first_vf(r96_rows, lambda r: r.get("phase") == "boss_aggro_mother" and r["wram"].get("manta_stance") == 1))
    _add("HIGH Pad Reflect", _pick(v5_audit.get("solo_aggro_pad_reflect_vfs", []), 0)
         or _pick(v4_events.get("shield_chg_vfs", []), 0))

    # Row 4: Zero-Blink Sanctuary Cloud Upload, Multi-Beat Finale & Ending
    _add("Mother Bare Flash", _pick(v4_events.get("mother_flash_on_vfs", []), 0)
         or _first_vf(r96_rows, lambda r: r["wram"].get("manta_pm0") == 0 and r["wram"].get("manta_flash0", 0) > 0))
    gd_vf = v4_events.get("gale_death_vf")
    if gd_vf is not None:
        _add("Gale Death Burst", gd_vf + 4)

    mf_samples = v4_events.get("mother_finale_samples") or []
    act4_vf = next((int(s["vf"]) for s in mf_samples if s.get("blow", 0) >= 100), None)
    act4_samples = [s for s in mf_samples if act4_vf is None or int(s["vf"]) >= act4_vf]

    def _near_blow(lo: int, hi: int) -> int | None:
        for s in act4_samples:
            if lo <= s.get("blow", 0) <= hi:
                return int(s["vf"])
        return None

    mf_base = act4_vf or v4_events.get("mother_finale_start_vf")
    _add("Mother Finale B2", _near_blow(55, 95) or (mf_base + 80 if mf_base else None))
    _add("Mother Detonate", _near_blow(28, 41) or (mf_base + 122 if mf_base else None))
    _add("Sanc Upload ($55)", _pick(v6_audit.get("sanctuary_cloud_upload_vfs", []), 0))
    _add("Lyra Sea Finale", _first_vf(a4_rows, lambda r: r.get("label") == "milestone:ending_a4_korl_catch_farore")
         or _first_vf(a4_rows, lambda r: r.get("label") == "milestone:ending_a4_farore_merge"))

    return _render_labeled_strip(video_src, wanted, out_path, cols=6, label_rgb=(120, 240, 255))


def build_r6b_review_and_skybeam_strip(
    video_src: Path,
    telemetry_path: Path,
    v4_events: dict[str, Any],
    v6_audit: dict[str, Any],
    out_path: Path,
) -> Path | None:
    """Build native 256x224 2x6 contact sheet proving all 4 P2 fixes + 3 Sky Beam moments + overhead UP+A."""
    if not video_src.is_file() or not telemetry_path.is_file():
        return None
    rows = [json.loads(line) for line in telemetry_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if not rows:
        return None
    r96_rows = [r for r in rows if r.get("wram", {}).get("room") == 0x0096 and r.get("video_frame") is not None]
    labels: dict[int, str] = {}

    def _pick(lst: list[int], idx: int = 0) -> int | None:
        if not lst:
            return None
        if -len(lst) <= idx < len(lst) and int(lst[idx]) not in labels:
            return int(lst[idx])
        for v in lst:
            if int(v) not in labels:
                return int(v)
        return None

    def _first_vf(src_rows: list[dict[str, Any]], pred) -> int | None:
        for r in src_rows:
            vf = int(r["video_frame"])
            if vf not in labels and pred(r):
                return vf
        return None

    def _add(tag: str, vf: int | None) -> None:
        if vf is not None and vf >= 0:
            labels.setdefault(vf, tag)

    _add("P2#1 BoardNoOrb", _first_vf(
        r96_rows,
        lambda r: r["wram"].get("manta_ride") == 1 and r.get("phase") == "boss_aggro_mother",
    ) or _first_vf(r96_rows, lambda r: r["wram"].get("manta_ride") == 1 and r["wram"].get("manta_hp0", 0) > 0))
    _add("P2#2 Gale 5-Puff", _pick(v6_audit.get("gale_boarded_armored_vfs", []), 0)
         or _first_vf(r96_rows, lambda r: r["wram"].get("manta_ride") == 2 and r["wram"].get("manta_pm1") == 7))
    p1_vf = v6_audit.get("mother_aggro_high_min_x_vf")
    p2_vf = v6_audit.get("mother_aggro_high_max_x_vf")
    if p1_vf is not None and p2_vf is not None and p2_vf != p1_vf:
        _add("P2#3 Y=$5F Perch1", p1_vf)
        _add("P2#3 Y=$5F Perch2", p2_vf)
    else:
        perches = v6_audit.get("mother_aggro_high_perch_samples", [])
        if len(perches) >= 2:
            p_min = min(perches, key=lambda d: (d["mx"], d["vf"]))
            p_max = max(perches, key=lambda d: (d["mx"], d["vf"]))
            _add("P2#3 Y=$5F Perch1", p_min["vf"])
            _add("P2#3 Y=$5F Perch2", p_max["vf"] if p_max["vf"] != p_min["vf"] else perches[-1]["vf"])
        else:
            hi_vfs = v6_audit.get("mother_aggro_high_vfs", [])
            _add("P2#3 Y=$5F Perch1", _pick(hi_vfs, 0))
            _add("P2#3 Y=$5F Perch2", _pick(hi_vfs, len(hi_vfs) - 1) if len(hi_vfs) > 1 else None)
    _add("P2#4 Sanc $0412", _pick(v6_audit.get("sanctuary_cloud_upload_vfs", []), 0))
    _add("M1: Thin Warning", _pick(v6_audit.get("sky_beam_warning_vfs", []), 0))
    _add("M1: Pulse+Fringe", _pick(v6_audit.get("sky_beam_pulse_vfs", []), 0))
    _add("M2: Shield Glint", _pick(v6_audit.get("sky_beam_glint_vfs", []), 0))
    ray_vfs = v6_audit.get("sky_beam_ray_vfs", [])
    up_vfs = v6_audit.get("sky_beam_high_mother_up_a_vfs", []) or v6_audit.get("sky_beam_overhead_up_a_vfs", [])
    ray_vf = _pick(ray_vfs, min(3, len(ray_vfs) - 1)) if ray_vfs else None
    up_vf = _pick(up_vfs, 0)
    _add("M3: Tap-A Ray", ray_vf)
    _add("M3: Overhead UP+A", (up_vf + 1) if up_vf is not None else None)
    measure_sky_beam_flashes(video_src, v6_audit.get("sky_beam_hit_events", []), r96_rows)
    for hit_tag, hit_panel_vf in select_r6b_skybeam_hit_panels(v6_audit):
        # A one-frame flight can share its impact panel with the UP+A release art.
        if hit_panel_vf in labels:
            labels[hit_panel_vf] += " / " + hit_tag.removeprefix("M3: ")
        else:
            labels[hit_panel_vf] = hit_tag
    _add("M3: Sky Restored", (ray_vf + 45) if ray_vf is not None else None)

    wanted = [(tag, vf) for vf, tag in labels.items()]
    return _render_labeled_strip(video_src, wanted, out_path, cols=6, label_rgb=(255, 230, 120))


def build_d8_fun_factor_comparison_md(summary: dict[str, Any], out_path: Path) -> Path:
    """Generate `d8_fun_factor_comparison.md` (v3 -> v4 -> v5 -> v6) directly from measured telemetry."""
    rec = summary.get("record", {})
    cpu_root = summary.get("cpu_profile", {})
    cpu = cpu_root.get("summary", {})
    by_phase = cpu_root.get("phases") or cpu.get("by_phase") or {}
    if not by_phase and cpu_root.get("json"):
        cp_path = Path(cpu_root["json"])
        if cp_path.is_file():
            try:
                cp_data = json.loads(cp_path.read_text(encoding="utf-8"))
                by_phase = cp_data.get("phases", {})
                if not cpu:
                    cpu = cp_data.get("summary", {})
            except (OSError, ValueError):
                pass
    pa_root = summary.get("pixel_audit", {})
    pa = pa_root.get("summary", {})
    pa_passed = bool(pa_root.get("passed"))
    pa_errs = int(pa.get("errors", 0))
    oam = summary.get("oam_monitor", {})
    v4 = summary.get("v4_feel_and_fx", {})
    v5 = summary.get("v5_r5_audit", {})
    v6 = summary.get("v6_r6_audit", {})
    act2 = summary.get("act2_boss", {})
    act3 = summary.get("act3_ending", {})

    def _p_lag(name: str) -> tuple[int, int, str]:
        d = by_phase.get(name, {})
        lf = int(d.get("lag_frames", 0))
        fr = int(d.get("emu_frames", d.get("frames", 0)))
        pct = f"{(100.0 * lf / fr):.2f}%" if fr else "0.00%"
        return lf, fr, pct

    c_lf, c_fr, c_pct = _p_lag("boss_calm_phase")
    s_lf, s_fr, s_pct = _p_lag("boss_storm_gale_solo")
    a_lf, a_fr, a_pct = _p_lag("boss_aggro_mother")
    comb_lf = c_lf + s_lf + a_lf
    comb_fr = max(1, c_fr + s_fr + a_fr)
    comb_pct = f"{(100.0 * comb_lf / comb_fr):.2f}%"

    tot_fr = int(rec.get("captured_frames", 0))
    tot_s = float(rec.get("video_seconds", 0.0))
    tot_lag = int(cpu.get("total_lag_frames", cpu.get("lag_frames", 0)))
    emu_fr = max(1, int(cpu.get("total_emu_frames", cpu.get("total_frames", 1))))
    tot_lag_pct = f"{float(cpu.get('lag_pct', 100.0 * tot_lag / emu_fr)):.2f}%"
    eff_fps = f"{float(cpu.get('effective_fps', 60.0 * (1.0 - tot_lag / emu_fr))):.2f}"
    bk_legacy = cpu.get("bosskit", {})
    bk_mean = cpu.get("bosskit_load_mean", bk_legacy.get("mean", 0))
    bk_p95 = cpu.get("bosskit_load_p95", bk_legacy.get("p95", 0))
    bk_max = cpu.get("bosskit_load_max", bk_legacy.get("max", 0))
    bk_over = cpu.get("bosskit_over_soft_frames", bk_legacy.get("over_soft", 0))
    bk_wrap = cpu.get("bosskit_wrapped_frames", bk_legacy.get("wrapped", 0))

    solo_hi_dist = v5.get("solo_aggro_high_min_dist_on_cast")
    solo_all_dist = v5.get("solo_aggro_min_dist_on_cast")
    by_kind = pa.get("by_kind", {})
    bk_str = ", ".join(f"{k}={v}" for k, v in sorted(by_kind.items())) or "none"
    vclip = int(by_kind.get("viewport_clip", 0))
    oam_ovf = int(by_kind.get("oam_overflow", 0))
    oam_hole = int(by_kind.get("oam_hole", 0))
    banners = int(summary.get("room96_floor_banner_invariant", {}).get("banner_events", 0))
    bg_drift = int(summary.get("bgset1_invariant", {}).get("drift_count", 0))
    a4 = act3.get("a4_arrival", {})
    tr = act3.get("transition_timing", {})

    lines = [
        "# D8 Tower of the Triforce & Twin Cloud Mantas — v3 vs. v4 vs. v5 vs. v6 Zelda Fun-Factor & CPU Benchmark",
        "",
        f"- **ROM SHA-256:** `{summary.get('rom_sha256', '')}`",
        f"- **Video:** `{Path(summary.get('video', '')).name}` (`{rec.get('mp4_size', '768x672')}` @ `60.099 fps`, `{tot_fr:,}` frames, `{tot_s:.2f}s`)",
        f"- **Natural Playstyle & Round-6/6b Fixes:** Face-anchored `5`-OAM 3/3 Cloud Canopy (`dy=-22/-10`, `3->2->1->shatter`), armored cloud-deflect wind-swirl cue, Mirror-stagger-only Master Sword loop, upper-sky Solo Aggro `Y=$5F` L/C/R perches (horns clear below HUD), P2#1 boarded-caster orb cancel, P2#2 Gale boarded 5-puff Region-A overflow, Region-B Cloud Pad descent behind Link, translucent pulsing Sky Beam + steady shield glint + Tap-`A` / overhead `UP+A` fire, honest `$0412` Sanctuary Cloud upload check, and stall-free human controller rhythm.",
        "",
        "## 1. SNES CPU Lag & Hardware Budget (v3 -> v4 -> v5 -> v6)",
        "",
        "| CPU Metric / Phase | v3 (`11d3158a`) | v4 (`644196d4`) | v5 (`e92e3d67`) | v6 (`Round-6`) |",
        "|---|---:|---:|---:|---:|",
        f"| **Total Lag % (`eff. fps`)** | `5.63%` (`56.62`) | `9.46%` (`54.32`) | `6.51%` (`56.09`) | **`{tot_lag_pct}` (`{eff_fps}`)** |",
        f"| **BossKit Load Line (mean / p95 / max)** | `173.8 / 208.0 / 242` | `178.8 / 224.0 / 253` | `168.5 / 215.0 / 254` | **`{bk_mean} / {bk_p95} / {bk_max}`** |",
        f"| **BossKit Over-Soft (>205) / Wrapped** | `429 / 0` | `1,346 / 0` | `632 / 0` | **`{bk_over} / {bk_wrap}`** |",
        f"| `boss_calm_phase` Lag % | `1.41%` (`31/2206`) | `15.37%` (`146/950`) | `2.90%` (`41/1412`) | **`{c_pct}` (`{c_lf}/{c_fr}`)** |",
        f"| `boss_storm_gale_solo` Lag % | `1.44%` (`24/1662`) | `6.99%` (`109/1559`) | `1.35%` (`26/1925`) | **`{s_pct}` (`{s_lf}/{s_fr}`)** |",
        f"| `boss_aggro_mother` Lag % | `1.79%` (`12/669`) | `5.22%` (`63/1206`) | `5.43%` (`45/828`) | **`{a_pct}` (`{a_lf}/{a_fr}`)** |",
        f"| **Combined Combat Lag (`Calm+Storm+Aggro`)** | `1.48%` (`67/4537`) | `8.56%` (`318/3715`) | `2.69%` (`112/4165`) | **`{comb_pct}` (`{comb_lf}/{comb_fr}`)** |",
        "",
        "## 2. Round-6 Mechanics, Playstyle Feel & Visual Invariants",
        "",
        "| Metric | v3 | v4 | v5 | v6 (Measured) | Target / Notes |",
        "|---|---:|---:|---:|---:|---|",
        f"| Video Duration | `145.73s` (`8,758` f) | `131.95s` (`7,930` f) | `139.30s` (`8,372` f) | **`{tot_s:.2f}s` (`{tot_fr:,}` f)** | Stall-free natural full run |",
        f"| `cloud_shield_3_puff_oam_max` | `3` | `3` | `3` | **`{v6.get('cloud_shield_3_puff_oam_max')}` (`M={v6.get('mother_3_puff_oam_max')}, G={v6.get('gale_3_puff_oam_max')}`)** | `>= 5` (`5` OAMs face-anchored `dy={v6.get('mother_puff_face_anchor_dy')}/{v6.get('gale_puff_face_anchor_dy')}`) |",
        f"| `shield_break_events` | — | — | — | **`{v6.get('shield_break_events')}`** | Radial cloud shatter (`D8Fx_BreakTmr`), 0 flash |",
        f"| `armored_cloud_tink_events` | — | — | — | **`{v6.get('armored_cloud_tink_events')}`** | Cloud-bounce wind-swirl cue on armored sword hit |",
        f"| `stagger_sword_hits` / `bare_core_sword_hits` | `0 / 0` | `— / 0` | `— / 0` | **`{v6.get('stagger_sword_hits')} / {v6.get('bare_core_sword_hits')}`** | Mirror-stagger-only Master Sword (`>= 4` stagger, `0` bare-orbit) |",
        f"| `mother_aggro_high_min_y` / `x_span` | — | — | `84 / -` | **`{v6.get('mother_aggro_high_min_y')}` / `{v6.get('mother_aggro_high_x_span')}` px** | Upper-sky `Y=$5F` (`91..98`, horns below HUD) + L/C/R (`>=40`) |",
        f"| `pad_descent_front_of_link_frames` | — | — | `>0` (Region A) | **`{v6.get('pad_descent_front_of_link_frames')}`** | `0` frames: Region-B Pad stays behind Link |",
        f"| `solo_aggro_charge_start` (all / LOW dx / HIGH dist) | — | — | `32` px | **`{v6.get('solo_aggro_charge_start_min_dx')}` / `{v6.get('solo_aggro_low_charge_start_min_dx')}` px / `{v6.get('solo_aggro_high_charge_start_min_dist')}`** | LOW `dx >= 48` px; HIGH `dy >= 40` from perches |",
        f"| `sanctuary_cloud_upload` (`observed` / `states` / `blink`) | `unobs / 3` | `unobs / 3` | `unobs / 3` | **`{v6.get('sanctuary_cloud_upload_observed')}` / `{[hex(x) for x in v6.get('sanctuary_cloud_upload_states_seen', [])]}` / `{v6.get('sanctuary_cloud_upload_blink_frames')}`** | All `$0412=$0C..$0F` observed (`0` blink) |",
        f"| `mother_orb_while_riding` / `gale_boarded_min_puffs` | — | — | `>0 / 1` | **`{v6.get('mother_orb_while_riding_count')}` / `{v6.get('gale_boarded_armored_min_puffs')}`** | `0` mid-charge boarded orbs; `>=4` puffs when riding armored Gale |",
        f"| `sky_beam_tap_a` / `up_a` / `high_mother_up_a` | turn-fire | turn-fire | turn-fire | **`{v6.get('sky_beam_tap_a_shots')}` / `{v6.get('sky_beam_overhead_up_a_shots')}` / `{v6.get('sky_beam_high_mother_up_a_shots')}`** | Tap-`A` release + overhead `UP+A` on HIGH Mother |",
        f"| `mean_move_hold_frames` | ~2f TAS | ~2f TAS | ~2f TAS | **`{v6.get('mean_move_hold_frames')} f`** | Smooth human 6..14f directional holds |",
        f"| `max_idle_stall_frames` | — | — | ~1,150f stall | **`{v6.get('max_idle_stall_frames')} f`** | No artificial 1,150f stall (`no_input={v6.get('max_no_input_frames')}f`) |",
        f"| `hp_refills` / pit falls / damage spikes | `3 / 18 / 17` | `0 / 9 / 11` | `1 / 9 / 14` | **`{v6.get('hp_refills')}` / `{v4.get('combat_pit_fall_count')}` / `{v4.get('combat_damage_spike_count')}`** | `hp_refills == 0` |",
        f"| `cape_glide_landed / attempts` | — | `2/11 (18.2%)` | `8/12 (66.7%)` | **`{v4.get('cape_glide_landed')}/{v4.get('cape_glide_attempts')} ({v4.get('cape_glide_success_pct')}%)`** | Real combat carrier-to-carrier glides |",
        f"| `gust_dirs_tested` (organic) | forced 4-spin | forced 4-spin | forced 4-spin | **`{', '.join(act2.get('gust_dirs_tested', []))}`** | Earned organically from combat pulls |",
        f"| `solo_aggro_min_dist_on_cast` (all / HIGH) | — | crowded | `63.4 / 88.5` | **`{solo_all_dist} / {solo_hi_dist}` px** | Pad reflects: `{v5.get('solo_aggro_pad_reflect_count')}` |",
        f"| `gale_bank_slide_events` / `gale_bank_throw_events` | `0 / 0` | `0 / 0` | `3 / 1` | **`{v5.get('gale_bank_slide_events')} / {v5.get('gale_bank_throw_events')}`** | Natural slide escape + mid-exchange throw recovery |",
        f"| Armored body flashes (Mother / Gale) | — | flashed | `0 / 0` | **`{v5.get('mother_flash_while_armored')} / {v5.get('gale_flash_while_armored')}`** | Bare flashes: M=`{v5.get('mother_flash_bare')}`, G=`{v5.get('gale_flash_bare')}` |",
        f"| `sp4_untouched` | `True` | `True` | `True` | **`{v5.get('sp4_untouched')}`** | Shadow & emerald/gold Gust Jar 100% intact |",
        f"| `pixel_audit` `clip / ovf / hole / 1F-B1 / bgset1` | `2 / 0 / 0 / 1 / 0` | `0 / 0 / 0 / 0 / 0` | `0 / 0 / 0 / 0 / 0` | **`{vclip} / {oam_ovf} / {oam_hole} / {banners} / {bg_drift}`** | Zero clipping, OAM ovf/hole, banners, or BGSET1 drift |",
        f"| `pixel_audit.json` overall | — | — | `passed=False, errors=614` | **`passed={pa_passed}, errors={pa_errs}`** | `{bk_str}` |",
        f"| `oam_monitor` (`issues / max_vis / line_spr / slv`) | `1 / 31` | `0 / 34 / 18 / 26` | `0 / 35 / 18 / 28` | **`{oam.get('issue_count', 0)} / {oam.get('max_visible_oam', 0)} / {oam.get('max_scanline_sprites', 0)} / {oam.get('max_scanline_slivers', 0)}`** | Zero OAM holes or overflow |",
        f"| Lyra Sea `$A4` arrival | `2.463s` | `2.429s` | `2.363s` | **`{tr.get('black_transition_seconds')}s`**, `{a4.get('stages_seen')}`, `dx={a4.get('post_release_dx')}` | KoRL mounted=`{a4.get('post_release_mounted')}` |",
        "",
    ]
    out_path.write_text("\n".join(lines), encoding="utf-8")
    return out_path


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--rom", type=Path, required=True, help="Path to combined private patched ROM (oos168x.sfc)")
    ap.add_argument("--seed-srm", type=Path, default=DEFAULT_SEED_SRM, help="8192-byte seed SRM")
    ap.add_argument("--load-state", type=Path, default=None, help="Optional pre-recording .mss checkpoint to skip boot")
    ap.add_argument("--out", type=Path, required=True, help="Primary run/work directory")
    ap.add_argument("--ready-dir", type=Path, default=None, help="ReadyToPost mirror directory")
    ap.add_argument("--afs-dir", type=Path, default=None, help="AFS headless_runs mirror directory")
    ap.add_argument("--brain-dir", type=Path, default=None, help="Artifact brain dir for milestone PNG copies")
    ap.add_argument("--brain-prefix", default="d8_v6_", help="Filename prefix for brain milestone PNG copies")
    ap.add_argument("--video-name", default="d8_farore_walkup_boss_ending_v6_3x.mp4", help="Output MP4 filename")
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
            subprocess.run(launch_cmd, cwd=REPO, stdout=out_f, stderr=subprocess.STDOUT, check=True, timeout=30)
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
            import savestate_guard as _sg
            _sg.require_matching_savestate(args.load_state, rom_sha1=sha1)
            log(f"Loading pre-recording checkpoint: {args.load_state}")
            sd_runner.require(bridge.load_state(path=str(args.load_state.resolve())), f"load_state failed: {args.load_state}")
            sd_runner._pause_settled(bridge)
            session.frame_count = sd_runner.native.number(bridge.get_rom_info()["frameCount"])
            session.snap()
        else:
            log("Fast cold booting seed SRM to gameplay...")
            fast_cold_boot(session)
            log("Applying pre-recording D8 loadout (7 essences, Roc's Cape Lv2 on X, Gust Jar on Y, Mirror Shield Lv3)...")
            sd_runner._poke(
                session,
                [
                    (0x7EF34D, "u8", 2),
                    (0x7EF3AE, "u8", 1),
                    (0x7EF35A, "u8", 3),
                    (0x7EF3BB, "u8", 0x11),
                    (0x7EF3B9, "u8", 1),
                    (0x7EF36C, "u8", 160),
                    (0x7EF36D, "u8", 160),
                    (0x7EF36E, "u8", 0x80),
                    (0x7EF37A, "u8", 0x7F),
                    (0x7EF3CC, "u8", 0),
                    (0x7EF3CA, "u8", 0),
                    (0x7E0FFF, "u8", 0),
                    (0x7E02B2, "u8", 0),
                    (0x7E00BC, "u8", 0x10),
                    (0x7EF000 + 0x90 * 2, "u16", 0),
                    (0x7EF000 + 0x91 * 2, "u16", 0),
                    (0x7EF580 + 0x91 * 2, "u16", 0),
                    (0x7EF000 + 0x96 * 2, "u16", 0),
                    (0x7EF14C, "u16", 0xF000),
                    (0x7E0402, "u16", 0xF000),
                    (0x7EF366, "u8", 0xFF),
                    (0x7EF367, "u8", 0xFF),
                ],
                "d8_loadout",
            )
            sd_runner._load_entrance(session, 0x29)
            sd_runner.require(session.last["room"] == 0x0090, f"Expected room $0090, got ${session.last['room']:04X}")
            sd_runner._wait(session, lambda v: session.r8(ADDR_BRIGHT) == 0x0F, 180, "room $90 bright")
            session.hold("", 16)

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

            ckpt_path = work / "pre_record_d8_ready.mss"
            if bridge.save_state(path=str(ckpt_path)):
                log(f"Saved pre-recording checkpoint: {ckpt_path}")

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

        summary["act1_walkup"] = run_act1_walkup(ctx)
        summary["act2_boss"] = run_act2_boss_fight(ctx)
        summary["act3_ending"] = run_act3_ending(ctx)

        log("Stopping recording & shutting down headless Mesen2...")
        recorder.stop(session)
        session.recorder = None
        telemetry.close()
        telemetry = None
        mesen.stop()

        log("Muxing 3x nearest-neighbor 768x672 @ 60fps AAC MP4...")
        summary["record"] = recorder.finish()
        summary["mp4_probe"] = qa_pix.probe_video(mp4_path)

        log("Writing CPU profile report...")
        cpu_json, cpu_md = session.cpu_profiler.write_reports(work)
        cpu_rep = session.cpu_profiler.report(include_timeline=False)
        cpu_summary = cpu_rep["summary"]
        summary["cpu_profile"] = {
            "json": str(cpu_json),
            "md": str(cpu_md),
            "summary": cpu_summary,
            "phases": cpu_rep.get("phases", {}),
        }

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

        ctx.flush_move_hold()
        holds = ctx.move_hold_lengths
        v6 = ctx.v6_audit
        if v6.get("_mother_puff_dy_cnt", 0) > 0:
            v6["mother_puff_face_anchor_dy"] = round(v6["_mother_puff_dy_sum"] / v6["_mother_puff_dy_cnt"], 2)
        if v6.get("_gale_puff_dy_cnt", 0) > 0:
            v6["gale_puff_face_anchor_dy"] = round(v6["_gale_puff_dy_sum"] / v6["_gale_puff_dy_cnt"], 2)
        for priv_k in ("_mother_puff_dy_sum", "_mother_puff_dy_cnt", "_gale_puff_dy_sum", "_gale_puff_dy_cnt"):
            v6.pop(priv_k, None)
        v6["mean_move_hold_frames"] = round(sum(holds) / max(1, len(holds)), 2) if holds else 0.0
        v6["min_move_hold_frames"] = min(holds) if holds else 0
        v6["short_nudge_holds_le2"] = sum(1 for h in holds if h <= 2)
        v6["max_idle_stall_frames"] = ctx.max_idle_stall_frames
        v6["max_no_input_frames"] = ctx.max_no_input_frames
        v6["hp_refills"] = ctx.hp_refills
        summary["v6_r6_audit"] = v6

        summary["milestones"] = ctx.milestones
        summary["actions"] = ctx.action_log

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

        log("Building TotT transition & plunge audit strip...")
        trans_strip = build_transition_audit_strip(
            video_src,
            work / "telemetry.jsonl",
            work / "transition_audit_strip.png",
        )
        summary["transition_audit_strip"] = str(trans_strip) if trans_strip else None

        log("Building Round-6 mechanics & feel contact strip...")
        r6_strip = build_r6_mechanics_and_feel_strip(
            video_src,
            work / "telemetry.jsonl",
            ctx.v4_events,
            ctx.v5_audit,
            ctx.v6_audit,
            work / "r6_mechanics_and_feel_strip.png",
        )
        summary["r6_mechanics_and_feel_strip"] = str(r6_strip) if r6_strip else None

        log("Building Round-6b review P2 & Sky Beam contact strip...")
        r6b_strip = build_r6b_review_and_skybeam_strip(
            video_src,
            work / "telemetry.jsonl",
            ctx.v4_events,
            ctx.v6_audit,
            work / "r6b_review_and_skybeam_strip.png",
        )
        summary["r6b_review_and_skybeam_strip"] = str(r6b_strip) if r6b_strip else None

        log("Writing d8_fun_factor_comparison.md (v3 -> v4 -> v5 -> v6)...")
        fun_md = build_d8_fun_factor_comparison_md(summary, work / "d8_fun_factor_comparison.md")
        summary["d8_fun_factor_comparison"] = str(fun_md)

        artifacts_to_copy = [
            mp4_path,
            cpu_json,
            cpu_md,
            fun_md,
            Path(pa_rep["json_path"]),
            Path(pa_rep["md_path"]),
        ]
        if pa_rep.get("milestone_contact_sheet"):
            artifacts_to_copy.append(Path(pa_rep["milestone_contact_sheet"]))
        if trans_strip is not None and trans_strip.is_file():
            artifacts_to_copy.append(trans_strip)
        if r6_strip is not None and r6_strip.is_file():
            artifacts_to_copy.append(r6_strip)
        if r6b_strip is not None and r6b_strip.is_file():
            artifacts_to_copy.append(r6b_strip)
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
            for extra_path, cap in (
                (pa_rep.get("milestone_contact_sheet"), "Milestone contact sheet"),
                (trans_strip, "TotT transition and plunge audit strip"),
                (r6_strip, "Round-6 cloud dome, bare hit, Pad descent, HIGH Aggro & zero-blink Sanctuary strip"),
                (r6b_strip, "Round-6b P2 fixes (orb cancel, Gale 5-puff, Y=$5F HUD clear, $0412 upload) & Sky Beam 3-moment strip"),
            ):
                if extra_path is not None and Path(extra_path).is_file():
                    ep = Path(extra_path)
                    dst = bdir / f"{pfx}{ep.name}"
                    shutil.copy2(ep, dst)
                    brain_milestones.append({"path": str(dst), "caption": cap})
        oam_report = summary["oam_monitor"]
        summary["showcase_completed"] = True
        summary["oam_monitor_passed"] = bool(oam_report.get("passed"))
        summary["pixel_audit_passed"] = bool(pa_rep.get("passed"))
        summary["pixel_audit_errors"] = int(pa_rep["summary"].get("errors", 0))
        summary["pixel_audit_by_kind"] = dict(pa_rep["summary"].get("by_kind", {}))
        summary["mirrored"] = mirrored
        summary["brain_milestones"] = brain_milestones
        summary["passed"] = bool(oam_report.get("passed")) and bool(pa_rep.get("passed"))
        summary["duration_s"] = round(time.monotonic() - t0, 2)
        log(f"COMPLETE in {summary['duration_s']}s! frames={pa_rep.get('video_frames_decoded')}, "
            f"cpu_lag={cpu_summary.get('total_lag_frames')}, pixel_audit_passed={summary['pixel_audit_passed']}, "
            f"pixel_errors={pa_rep['summary'].get('errors')}, mean_move_hold={v6['mean_move_hold_frames']}, "
            f"max_idle_stall={v6['max_idle_stall_frames']}")
        return 0 if summary["passed"] else 1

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
            if mesen.profile.exists():
                shutil.rmtree(mesen.profile, ignore_errors=True)
            for tmp_file in (mesen.rom, mesen.rom.with_suffix(".build.json")):
                if tmp_file.exists():
                    tmp_file.unlink(missing_ok=True)
        summary["duration_s"] = round(time.monotonic() - t0, 2)
        summary_text = json.dumps(summary, indent=2, default=str) + "\n"
        (work / "summary.json").write_text(summary_text, encoding="utf-8")
        for dest_dir in (args.ready_dir, args.afs_dir):
            if dest_dir is not None and dest_dir.is_dir():
                src_sum = (work / "summary.json").resolve()
                dst_sum = (dest_dir / "summary.json").resolve()
                if dst_sum != src_sum:
                    shutil.copy2(src_sum, dst_sum)


if __name__ == "__main__":
    raise SystemExit(main())

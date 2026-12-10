"""Offline unit tests for Roc's Cape / Gust Jar playtest primitives, SNES CPU
profiler, 3x 768x672 MP4 export, and video pixel-inspection debugger.

No emulator required: all Mesen2 bridge, WRAM, OAM, CGRAM, MLB/SYM, and 256x224
RGB frame inputs are synthetic and deterministic.
"""
from __future__ import annotations

import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from PIL import Image, ImageDraw

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "Scripts" / "QA"))
sys.path.insert(0, str(REPO / "Scripts" / "Agents"))

import cpu_profiler as cp  # noqa: E402
import item_actions as ia  # noqa: E402
import video_pixel_inspector as vpi  # noqa: E402
from scene_director import detectors, runner  # noqa: E402
from scene_director.scenefile import Expr, SceneError, parse_scene  # noqa: E402


# ---------------------------------------------------------------------------
# Synthetic helpers: 544B OAM, 512B CGRAM, 256x224 textured SNES frames
# ---------------------------------------------------------------------------

def make_oam(entries: list[dict], *, default_y: int = 0xF0) -> bytearray:
    """Build a 544-byte SnesSpriteRam buffer (512B low + 32B packed high table)."""
    buf = bytearray(544)
    for i in range(128):
        buf[i * 4 + 1] = default_y
    for item in entries:
        idx = int(item["index"])
        x = int(item.get("x", 0))
        y = int(item.get("y", 0x60)) & 0xFF
        tile = int(item.get("tile", 0x00)) & 0xFF
        props = int(item.get("props", 0x20)) & 0xFF
        large = bool(item.get("large", True))
        x_msb = item.get("x_msb")
        if x_msb is None:
            x_msb = x < 0
        raw_x = (x + 256) & 0xFF if x < 0 else (x & 0xFF)
        buf[idx * 4 + 0] = raw_x
        buf[idx * 4 + 1] = y
        buf[idx * 4 + 2] = tile
        buf[idx * 4 + 3] = props
        bits = (1 if x_msb else 0) | (2 if large else 0)
        hi_off = 512 + (idx >> 2)
        shift = (idx & 3) * 2
        buf[hi_off] = (buf[hi_off] & ~(3 << shift)) | (bits << shift)
    return buf


def make_cgram(*, blank_obj_palettes: set[int] | None = None) -> bytearray:
    """Build a valid 512-byte SNES CGRAM (256 RGB555 words)."""
    blank = blank_obj_palettes or set()
    buf = bytearray(512)
    for idx in range(256):
        pal_slot = (idx - 128) // 16 if idx >= 128 else -1
        if pal_slot in blank:
            word = 0
        else:
            word = 0x3DEF if (idx % 16) != 0 else 0x0000
        buf[idx * 2] = word & 0xFF
        buf[idx * 2 + 1] = (word >> 8) & 0xFF
    return buf


def make_textured_frame(seed: int = 0, *, hud_height: int = 40) -> Image.Image:
    """Build a realistic non-flat 256x224 RGB frame with HUD and textured sky/ground."""
    img = Image.new("RGB", (256, 224), (20, 30, 50))
    draw = ImageDraw.Draw(img)
    # Dark HUD bar with bright hearts/rupees
    draw.rectangle([0, 0, 255, hud_height - 1], fill=(16, 16, 24))
    for i in range(6):
        draw.rectangle([16 + i * 10, 12, 22 + i * 10, 18], fill=(220, 40, 40))
    # Textured gameplay field (varying horizontal & vertical stripes/clouds so not flat)
    for y in range(hud_height, 224, 8):
        for x in range(0, 256, 16):
            shade = ((x + y + seed * 7) // 8) % 4
            color = (48 + shade * 18, 86 + shade * 16, 132 + shade * 14)
            draw.rectangle([x, y, x + 15, y + 7], fill=color)
    # Subtle animated cloud highlight moving with seed
    cx = (32 + seed * 5) % 200
    draw.ellipse([cx, 80, cx + 36, 100], fill=(225, 232, 245))
    return img


def img_to_png_bytes(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


# ---------------------------------------------------------------------------
# Fake deterministic SceneSession for offline item & boss action testing
# ---------------------------------------------------------------------------

class FakeSession:
    """Deterministic WRAM + OAM + input physics mock for item_actions & runner."""

    def __init__(self, *, cape_level: int = 2, room: int = 0x0096) -> None:
        self.mem: dict[int, int] = {}
        self.oam = make_oam([
            {"index": 40, "x": 120, "y": 110, "tile": 0x00, "props": 0x20, "large": True},
        ])
        self.frame_count = 100
        self.last_advance = 1
        self.phase = "test"
        self.button_log: list[str] = []
        self.result: dict = {"checks": [], "steps": [], "walks": [], "writes": [], "actions": []}

        # Default gameplay state in Room $96
        self._w8(ia.GAME_MODULE, 0x07)
        self._w8(ia.GAME_SUBMODULE, 0x00)
        self._w8(0x7E001B, 1)  # indoors
        self._w16(ia.ROOM_ID, room)
        self._w16(ia.LINK_X, 0x0C80)
        self._w16(ia.LINK_Y, 0x1280)
        self._w16(ia.CAM_X, 0x0C00)
        self._w16(ia.CAM_Y, 0x1200)
        self._w8(ia.LINK_DIR, 2)  # Down
        self._w8(ia.LINK_HP, 0xA0)
        self._w8(ia.NMI_FRAME, 1)
        self._w8(ia.ROCS_FEATHER_OWNED, cape_level)
        self._w8(ia.GUST_JAR_OWNED, 1)
        self._w8(ia.EQUIPPED_Y, ia.ITEM_GUST_JAR)
        self._w8(ia.ITEM_BINDING_VERSION, 1)
        self._w8(ia.ITEM_BINDING_SAVED_Y, ia.ITEM_GUST_JAR)
        self._w8(ia.ITEM_BINDING_SAVED_X, ia.ITEM_ROCS_CAPE)
        self._w8(0x7E0AA0, 0x10)
        self._w8(0x7E0AA1, 0x23)
        self._w16(vpi.OAM_REGION_B_CURSOR_ADDR, 0x01E0)
        self._w16(vpi.OAM_REGION_C_CURSOR_ADDR, 0x0018)

        # D8 carriers
        self._w16(0x7ED408, 0x0C80)  # Mother X
        self._w16(0x7ED40C, 0x1280)  # Mother Y
        self._w16(0x7ED40A, 0x0CC0)  # Gale X
        self._w16(0x7ED40E, 0x1280)  # Gale Y
        self._w16(0x7ED48C, 0x0C60)  # Pad X
        self._w16(0x7ED48E, 0x12A0)  # Pad Y
        self._w8(0x7ED489, 1)        # Riding Mother
        self._w8(0x7ED414, 0x07)     # Mother puffs (3 bits)

        # Simulation controls
        self.pit_on_air_frame: int | None = None
        self.updraft_on_glide: bool = False
        self.freeze_nmi: bool = False
        self.kill_on_frame: int | None = None
        self.gust_capture_on_frame: int | None = None
        self.gust_strip_puff_on_frame: int | None = None
        self.menu_items = [0x01, 0x07, ia.ITEM_ROCS_CAPE, 0x1C, ia.ITEM_GUST_JAR]
        self._menu_idx = 4
        self._prev_buttons: set[str] = set()
        self._air_tick = 0
        self._glide_ticks = 0
        self._suck_ticks = 0
        self._wave_ticks = 0
        self._frames_run = 0
        self.oam_monitor = None

        self.b = SimpleNamespace(
            write_memory=self._bridge_write_memory,
            read_block=self._bridge_read_block,
        )
        self.last = self._make_last()

    def _w8(self, addr: int, val: int) -> None:
        self.mem[addr] = int(val) & 0xFF

    def _w16(self, addr: int, val: int) -> None:
        v = int(val) & 0xFFFF
        self.mem[addr] = v & 0xFF
        self.mem[addr + 1] = (v >> 8) & 0xFF

    def _bridge_write_memory(self, addr: int, val: int) -> bool:
        self._w8(addr, val)
        return True

    def _bridge_read_block(self, addr: int, length: int, memtype: str | None = None) -> bytes:
        if memtype == "SnesSpriteRam":
            return bytes(self.oam[addr : addr + length])
        return self.block(addr, length)

    def r8(self, addr: int) -> int:
        return self.mem.get(addr, 0)

    def read(self, addr: int, size: int) -> int:
        return int.from_bytes(self.block(addr, size), "little")

    def block(self, addr: int, length: int) -> bytes:
        return bytes(self.mem.get(addr + i, 0) for i in range(length))

    def _make_last(self) -> dict:
        room = self.read(ia.ROOM_ID, 2)
        x = self.read(ia.LINK_X, 2)
        y = self.read(ia.LINK_Y, 2)
        cx = self.read(ia.CAM_X, 2)
        cy = self.read(ia.CAM_Y, 2)
        return {
            "module": self.r8(ia.GAME_MODULE),
            "submodule": self.r8(ia.GAME_SUBMODULE),
            "indoors": self.r8(0x7E001B),
            "room": room,
            "x": x,
            "y": y,
            "lx": x - (room & 15) * 512,
            "ly": y - (room >> 4) * 512,
            "z": self.r8(ia.LINK_Z),
            "pit": self.r8(ia.LINK_FALL_STATE),
            "nmi": self.r8(ia.NMI_FRAME),
            "dir": self.r8(ia.LINK_DIR),
            "hp": self.r8(ia.LINK_HP),
            "sx": (x - cx) & 0xFFFF,
            "sy": (y - cy) & 0xFFFF,
            "frame": self.frame_count,
        }

    def advance(self, button: str = "", frames: int = 1) -> dict:
        for _ in range(frames):
            self._step_one(button)
        self.last_advance = frames
        self.last = self._make_last()
        return self.last

    def _step_one(self, button: str) -> None:
        self.frame_count += 1
        self._frames_run += 1
        self.button_log.append(button)
        btns = {b.strip() for b in button.split(",") if b.strip()}
        new_press = btns - self._prev_buttons
        self._prev_buttons = set(btns)

        if not self.freeze_nmi:
            self._w8(ia.NMI_FRAME, (self.r8(ia.NMI_FRAME) + 1) & 0xFF)

        if self.kill_on_frame is not None and self._frames_run >= self.kill_on_frame:
            self._w8(ia.LINK_HP, 0)
            self._w8(ia.GAME_MODULE, 0x12)
            return

        # Menu simulation matching Oracle Menu v5 (Menu/menu_item_bindings.asm):
        # Open copies $0202 -> ItemBindingMenuY ($7E02B7); Right moves $0202 cursor only;
        # Y binds $0202 -> $7E02B7; X binds $7EF3BB; Close restores $7E02B7 -> $0202.
        mod = self.r8(ia.GAME_MODULE)
        if "Start" in new_press:
            if mod in (7, 9):
                self._w8(ia.GAME_MODULE, 0x0E)
                self._w8(ia.MENU_SUB, 4)
                cur = self.r8(ia.EQUIPPED_Y)
                self._w8(ia.ITEM_BINDING_MENU_Y, cur)
                if cur in self.menu_items:
                    self._menu_idx = self.menu_items.index(cur)
                return
            if mod == 0x0E:
                self._w8(ia.GAME_MODULE, 0x07)
                self._w8(ia.GAME_SUBMODULE, 0)
                menu_y = self.r8(ia.ITEM_BINDING_MENU_Y)
                if menu_y:
                    self._w8(ia.EQUIPPED_Y, menu_y)
                    self._w8(ia.ITEM_BINDING_SAVED_Y, menu_y)
                return

        if mod == 0x0E:
            if "Right" in new_press:
                self._menu_idx = (self._menu_idx + 1) % len(self.menu_items)
                self._w8(ia.EQUIPPED_Y, self.menu_items[self._menu_idx])
            if "Y" in new_press:
                self._w8(ia.ITEM_BINDING_MENU_Y, self.r8(ia.EQUIPPED_Y))
            if "X" in new_press:
                cur = self.r8(ia.EQUIPPED_Y)
                if self.r8(ia.ITEM_BINDING_SAVED_X) == cur:
                    self._w8(ia.ITEM_BINDING_SAVED_X, 0)
                else:
                    self._w8(ia.ITEM_BINDING_SAVED_X, cur)
                    self._w8(ia.ITEM_BINDING_VERSION, 1)
            return

        # Direction / movement
        dx = (2 if "Right" in btns else 0) - (2 if "Left" in btns else 0)
        dy = (2 if "Down" in btns else 0) - (2 if "Up" in btns else 0)
        if dx or dy:
            self._w16(ia.LINK_X, self.read(ia.LINK_X, 2) + dx)
            self._w16(ia.LINK_Y, self.read(ia.LINK_Y, 2) + dy)
            if "Right" in btns:
                self._w8(ia.LINK_DIR, 6)
            elif "Left" in btns:
                self._w8(ia.LINK_DIR, 4)
            elif "Down" in btns:
                self._w8(ia.LINK_DIR, 2)
            elif "Up" in btns:
                self._w8(ia.LINK_DIR, 0)

        # Which button holds Roc's Cape / Gust Jar?
        cape_btn = "X" if self.r8(ia.ITEM_BINDING_SAVED_X) == ia.ITEM_ROCS_CAPE else (
            "Y" if self.r8(ia.EQUIPPED_Y) == ia.ITEM_ROCS_CAPE else None
        )
        gust_btn = "Y" if self.r8(ia.EQUIPPED_Y) == ia.ITEM_GUST_JAR else (
            "X" if self.r8(ia.ITEM_BINDING_SAVED_X) == ia.ITEM_GUST_JAR else None
        )

        # Roc's Cape jump/glide physics
        if cape_btn and cape_btn in new_press and self._air_tick == 0:
            self._air_tick = 1
            self._glide_ticks = 0
            self._w8(ia.LINK_JUMP_TIMER, 0x10)
            self._w8(ia.LINK_JUMP_STATE, 2)
            self._w8(ia.FEATHER_FLIP_ACTIVE, 1)
            if self.r8(ia.ROCS_FEATHER_OWNED) >= 2:
                self._w8(ia.ROCS_CAPE_STATE, 0x01 | (0x10 if cape_btn == "X" else 0))

        if self._air_tick > 0:
            if self.pit_on_air_frame is not None and self._air_tick == self.pit_on_air_frame:
                self._w8(ia.LINK_FALL_STATE, 1)
                self._air_tick = 0
                self._w8(ia.LINK_Z, 0)
                self._w8(ia.ROCS_CAPE_STATE, 0)
                return

            if self._air_tick <= 8:
                self._w8(ia.LINK_Z, self._air_tick * 3)
                self._w8(ia.FEATHER_FLIP_ACTIVE, 1)
                self._air_tick += 1
            elif cape_btn and cape_btn in btns and self.r8(ia.ROCS_FEATHER_OWNED) >= 2 and self._glide_ticks < 34:
                self._glide_ticks += 1
                state = 0x03 | (0x08 if self.updraft_on_glide else 0)
                self._w8(ia.ROCS_CAPE_STATE, state)
                self._w8(ia.ROCS_CAPE_TIMER, max(0, 34 - self._glide_ticks))
                self._w8(ia.ROCS_CAPE_TICK, self._glide_ticks)
                self._w8(ia.FEATHER_FLIP_ACTIVE, 0)
                self._w8(ia.LINK_Z, 22)
                self._air_tick += 1
            else:
                z = max(0, self.r8(ia.LINK_Z) - 4)
                self._w8(ia.LINK_Z, z)
                self._w8(ia.ROCS_CAPE_STATE, 0x04 if self._glide_ticks else 0)
                self._w8(ia.ROCS_CAPE_TIMER, 0)
                if z == 0:
                    self._air_tick = 0
                    self._w8(ia.LINK_JUMP_TIMER, 0)
                    self._w8(ia.LINK_JUMP_STATE, 0)
                    self._w8(ia.FEATHER_FLIP_ACTIVE, 0)
                    # Check if landed near Gale or Pad carrier
                    lx = self.read(ia.LINK_X, 2) + 8
                    ly = self.read(ia.LINK_Y, 2) + 12
                    gx, gy = self.read(0x7ED40A, 2), self.read(0x7ED40E, 2)
                    if abs(lx - gx) <= 20 and abs(ly - gy) <= 20:
                        self._w8(0x7ED489, 2)
                else:
                    self._air_tick += 1

        # Gust Jar inhale / capture / blast wave simulation
        if gust_btn and gust_btn in btns:
            self._suck_ticks += 1
            self._w8(ia.GUST_JAR_STATE, 1)
            self._w8(ia.GUST_JAR_BUTTON, 1 if gust_btn == "Y" else 2)
            self._w8(ia.GUST_JAR_CHARGE, min(0x60, self._suck_ticks * 2))
            tier = 3 if self._suck_ticks >= 30 else (2 if self._suck_ticks >= 14 else 1)
            self._w8(ia.GUST_JAR_TIER, tier)
            self._w8(ia.GUST_JAR_FLAGS, 0x01)
            if self.gust_capture_on_frame is not None and self._suck_ticks == self.gust_capture_on_frame:
                self._w8(ia.GUST_JAR_CAP_KIND, 1)
                self._w8(ia.GUST_JAR_CAP_SLOT, 4)
            if self.gust_strip_puff_on_frame is not None and self._suck_ticks == self.gust_strip_puff_on_frame:
                self._w8(0x7ED414, self.r8(0x7ED414) & 0x03)
        elif self._suck_ticks > 0:
            # Released button -> trigger blast wave!
            had_cap = self.r8(ia.GUST_JAR_CAP_KIND) != 0
            self._suck_ticks = 0
            self._wave_ticks = 12
            self._w8(ia.GUST_JAR_STATE, 2)
            self._w8(ia.GUST_JAR_WAVE_TMR, self._wave_ticks)
            self._w16(ia.GUST_JAR_WAVE_X, self.read(ia.LINK_X, 2) + 16)
            self._w16(ia.GUST_JAR_WAVE_Y, self.read(ia.LINK_Y, 2))
            self._w8(ia.GUST_JAR_FLAGS, 0x02 if had_cap else 0x00)
            self._w8(ia.GUST_JAR_CAP_KIND, 0)
        elif self._wave_ticks > 0:
            self._wave_ticks -= 1
            self._w8(ia.GUST_JAR_WAVE_TMR, self._wave_ticks)
            self._w16(ia.GUST_JAR_WAVE_X, self.read(ia.GUST_JAR_WAVE_X, 2) + 6)
            if self._wave_ticks == 0:
                self._w8(ia.GUST_JAR_STATE, 0)
                self._w8(ia.GUST_JAR_FLAGS, 0)


# ---------------------------------------------------------------------------
# 1. CPU Profiler & Symbol Table tests
# ---------------------------------------------------------------------------

class TestCpuProfilerAndSymbols(unittest.TestCase):
    def test_mlb_and_sym_parsing_and_fastrom_mirror(self):
        tbl = cp.SymbolTable()
        tbl.load_mlb_text(
            "; sample\n"
            "SnesPrgRom:2CDB58:Oracle_Collectible_IsGustJarArea\n"
            "SnesPrgRom:328017:Oracle_BossKit_CanSpend\n"
            "SnesPrgRom:65B000:RocsCape_Bank65Start\n"
            "SnesWorkRam:7E0273:GustJarState\n"
            "PRG:00040A:ResetEntry\n"
        )
        tbl.load_sym_text(
            "[labels]\n"
            "39:F000 GustJar_CodeStart\n"
            "39:F010 :macro_0001_skip\n"
            "39:F040 GustJar_Main\n"
        )
        # Exact + offset resolution
        r1 = tbl.resolve(0x2CDB60)
        self.assertEqual(r1.name, "Oracle_Collectible_IsGustJarArea")
        self.assertEqual(r1.offset, 8)
        self.assertEqual(r1.formatted, "Oracle_Collectible_IsGustJarArea+0x8")

        # FastROM mirror ($B2:8020 -> $32:8020)
        r2 = tbl.resolve(0xB28020)
        self.assertEqual(r2.name, "Oracle_BossKit_CanSpend")
        self.assertEqual(r2.offset, 9)

        # Macro sub-label ignored; resolves to enclosing GustJar_CodeStart
        r3 = tbl.resolve(0x39F014)
        self.assertEqual(r3.name, "GustJar_CodeStart")
        self.assertEqual(r3.offset, 0x14)

        # Never crosses 64KB bank boundary
        r4 = tbl.resolve(0x2D8000)
        self.assertEqual(r4.name, "bank_2D_$8000")

        # WRAM resolution
        r5 = tbl.resolve(0x7E0273)
        self.assertEqual(r5.name, "GustJarState")

        # LoROM PC offset conversion from PRG:00040A -> $00:840A
        r6 = tbl.resolve(0x00840A)
        self.assertEqual(r6.name, "ResetEntry")

    def test_lag_streaks_nmi_wrap_bosskit_and_reports(self):
        tbl = cp.SymbolTable()
        tbl.load_mlb_text(
            "SnesPrgRom:39F040:GustJar_Main\n"
            "SnesPrgRom:65B100:RocsCape_Update\n"
            "SnesPrgRom:328100:D8Boss_Draw\n"
        )
        prof = cp.CpuProfiler(symbols=tbl)

        # Baseline + clean NMI wrap (254 -> 255 -> 0 -> 1) -> 0 lag!
        prof.record_sample(emu_frame=100, nmi_counter=254, phase="walkup", pc=0x65B108, scanline=140, bosskit_load_line=110)
        prof.record_sample(emu_frame=101, nmi_counter=255, phase="walkup", pc=0x65B110, scanline=145, bosskit_load_line=115)
        prof.record_sample(emu_frame=102, nmi_counter=0, phase="walkup", pc=0x65B112, scanline=148, bosskit_load_line=120)
        prof.record_sample(emu_frame=103, nmi_counter=1, phase="walkup", pc=0x65B114, scanline=150, bosskit_load_line=122)
        self.assertEqual(prof.total_lag_frames, 0)

        # 2-frame consecutive lag streak during boss phase (NMI stalls at 1)
        prof.record_sample(
            emu_frame=104, nmi_counter=1, phase="boss_p2", room=0x96, pc=0x328140,
            scanline=240, bosskit_bytes=bytes([220, 220, 24, 1, 8]), oam_visible=118,
        )
        prof.record_sample(
            emu_frame=105, nmi_counter=1, phase="boss_p2", room=0x96, pc=0x328148,
            scanline=255, bosskit_bytes=bytes([255, 255, 24, 2, 7]), oam_visible=124,
            trace_pcs=[0x328148, 0x32814A, 0x39F050],
        )
        # Recovery frame
        prof.record_sample(emu_frame=106, nmi_counter=2, phase="boss_p2", room=0x96, pc=0x39F055, scanline=160, bosskit_load_line=140)

        rep = prof.report(include_timeline=True)
        s = rep["summary"]
        self.assertEqual(s["total_emu_frames"], 6)
        self.assertEqual(s["total_lag_frames"], 2)
        self.assertEqual(s["max_lag_streak"], 2)
        self.assertEqual(s["bosskit_load_peak_reg"], 255)
        self.assertEqual(s["bosskit_over_soft_frames"], 2)
        self.assertEqual(s["bosskit_wrapped_frames"], 1)
        self.assertEqual(s["bosskit_shed_frames"], 2)
        self.assertEqual(rep["lag_hotspots"][0]["symbol"], "D8Boss_Draw")
        self.assertEqual(rep["phases"]["walkup"]["lag_frames"], 0)
        self.assertEqual(rep["phases"]["boss_p2"]["lag_frames"], 2)

        with tempfile.TemporaryDirectory() as tmp:
            jpath, mpath = prof.write_reports(tmp)
            self.assertTrue(jpath.is_file() and mpath.is_file())
            loaded = json.loads(jpath.read_text())
            self.assertEqual(loaded["summary"]["total_lag_frames"], 2)
            md = mpath.read_text()
            self.assertIn("D8Boss_Draw", md)
            self.assertIn("boss_p2", md)

    def test_live_sampler_stateinspect_and_cpu_fallback(self):
        class MockBridge:
            def __init__(self, support_stateinspect=True):
                self.support = support_stateinspect
                self.nmi = 10
                self.frame = 500

            def send_command(self, cmd, params=None):
                if cmd == "STATEINSPECT":
                    if not self.support:
                        return {"success": False, "error": "unknown"}
                    return {
                        "success": True,
                        "data": {
                            "cpu": {"pc": "0x328110"},
                            "ppu": {"scanline": 190, "cycle": 500, "frame": self.frame, "forcedBlank": False},
                            "system": {"frameCount": self.frame, "cycleCount": self.frame * 357368},
                        },
                    }
                if cmd == "TRACE":
                    return {"success": True, "data": {"entries": [{"pc": "0x328114"}, {"pc": "0x328118"}]}}
                return {"success": False}

            def get_cpu_state(self):
                return {"pc": "0x39F042", "cycles": self.frame * 357368}

            def read_block(self, addr, length):
                if addr == 0x7E0000:
                    b = bytearray(length)
                    b[0x10] = 0x07
                    b[0x1A] = self.nmi
                    b[0x1B] = 1
                    b[0xA0] = 0x96
                    return bytes(b)
                if addr == cp.BOSSKIT_BASE:
                    return bytes([180, 190, 0, 0, 0])
                return bytes(length)

        tbl = cp.SymbolTable()
        tbl.add(0x328100, "D8Boss_Main")
        tbl.add(0x39F040, "GustJar_Main")

        # STATEINSPECT path + TRACE burst on lag
        b1 = MockBridge(support_stateinspect=True)
        p1 = cp.CpuProfiler(symbols=tbl, sample_trace_on_lag=True)
        p1.sample_live(b1, emu_frame=500, phase="p1")
        b1.frame = 501  # nmi stays 10 -> lag frame!
        s_lag = p1.sample_live(b1, emu_frame=501, phase="p1")
        assert s_lag is not None
        self.assertEqual(s_lag.lag_frames, 1)
        self.assertEqual(s_lag.scanline, 190)
        self.assertEqual(len(s_lag.trace_pcs), 2)

        # Fallback CPU path when STATEINSPECT unavailable
        b2 = MockBridge(support_stateinspect=False)
        p2 = cp.CpuProfiler(symbols=tbl)
        s_fb = p2.sample_live(b2, emu_frame=500, phase="p2")
        assert s_fb is not None
        self.assertEqual(s_fb.pc, 0x39F042)
        self.assertIn("GustJar_Main", s_fb.symbol or "")

    def test_cli_resolve_parses_numeric_only_hex_tokens(self):
        with tempfile.TemporaryDirectory() as tmp:
            mlb = Path(tmp) / "test.mlb"
            mlb.write_text("SnesPrgRom:008040:NMI_Main\n", encoding="utf-8")
            proc = subprocess.run(
                [sys.executable, str(REPO / "Scripts" / "QA" / "cpu_profiler.py"),
                 "resolve", "808042", "$008040", "0x808042", "--mlb", str(mlb)],
                capture_output=True, text=True, check=True,
            )
            rows = json.loads(proc.stdout)
            self.assertEqual(rows[0]["pc"], "0x808042")
            self.assertEqual(rows[0]["symbol"], "NMI_Main")
            self.assertEqual(rows[0]["offset"], 2)
            self.assertEqual(rows[1]["pc"], "0x008040")
            self.assertEqual(rows[2]["pc"], "0x808042")


# ---------------------------------------------------------------------------
# 2. Video MP4 Export (3x 768x672 @ 60fps) & Paired Telemetry Audit
# ---------------------------------------------------------------------------

class TestVideoExportAndTelemetryAudit(unittest.TestCase):
    def test_export_mp4_3x_768x672_and_probe(self):
        frames = [make_textured_frame(seed=i) for i in range(18)]
        with tempfile.TemporaryDirectory() as tmp:
            out_mp4 = Path(tmp) / "clip.mp4"
            rep = vpi.export_mp4_from_frames(frames, out_mp4, fps=60, scale=3, verify=True)
            self.assertTrue(out_mp4.is_file())
            self.assertEqual(rep["mp4_size"], "768x672")
            self.assertEqual(rep["probe"]["width"], 768)
            self.assertEqual(rep["probe"]["height"], 672)
            self.assertEqual(rep["probe"]["nb_frames"], 18)
            self.assertEqual(rep["probe"]["fps"], 60.0)
            self.assertTrue(rep["probe"]["playable"])

    def test_streaming_video_recorder_pipe(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_mp4 = Path(tmp) / "stream.mp4"
            rec = vpi.StreamingVideoRecorder(out_mp4, fps=60, scale=3)
            rec.start()
            for i in range(12):
                rec.write_frame(make_textured_frame(seed=i), emu_frame=100 + i)
            rep = rec.finish(verify=True)
            self.assertEqual(rep["captured_frames"], 12)
            self.assertEqual(rep["mp4_size"], "768x672")
            self.assertEqual(rep["probe"]["nb_frames"], 12)
            self.assertTrue(rep["probe"]["playable"])

    def test_paired_telemetry_audit_video_and_contact_sheet(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)
            frames = [make_textured_frame(seed=i) for i in range(6)]
            # Punch background hole into Link's area on frame 3
            draw = ImageDraw.Draw(frames[3])
            draw.rectangle([112, 104, 127, 127], fill=(20, 30, 50))
            mp4 = tmp_p / "boss.mp4"
            vpi.export_mp4_from_frames(frames, mp4, fps=60, scale=3, verify=False)

            tlog_path = tmp_p / "telemetry.jsonl"
            with vpi.TelemetryRecorder(tlog_path) as tr:
                for i in range(6):
                    entries = [{"index": 40, "x": 112, "y": 104, "tile": 0x00, "props": 0x20, "large": True}]
                    if i == 3:
                        # Inject low-priority lower-index OAM sprite overlapping Link!
                        entries.append({"index": 12, "x": 112, "y": 104, "tile": 0x42, "props": 0x11, "large": True})
                    tr.write_snapshot(
                        video_frame=i,
                        emu_frame=500 + i,
                        phase="boss_calm",
                        label=f"f{i}",
                        oam=make_oam(entries),
                        wram={"module": 7, "submodule": 0, "brightness": 15, "room": 0x96,
                              "link_sx": 112, "link_sy": 104, "maingfx": 0x10, "bgset1": 0x23},
                    )

            rep = vpi.audit_video_with_telemetry(mp4, tlog_path, tmp_p / "audit")
            self.assertFalse(rep["passed"])
            self.assertEqual(rep["telemetry_frames_matched"], 6)
            self.assertEqual(rep["summary"]["by_kind"].get("oam_hole"), 1)
            self.assertEqual(len(rep["contact_sheets"]), 1)
            sheet_path = Path(rep["contact_sheets"][0])
            self.assertTrue(sheet_path.is_file())
            with Image.open(sheet_path) as sheet_img:
                self.assertGreaterEqual(sheet_img.width, 256)
                self.assertGreaterEqual(sheet_img.height, 224)

    def test_sparse_telemetry_carries_transition_context_without_false_positives(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)
            # 6 frames: frames 0..2 are black door-transition frames, frames 3..5 have intentional HDMA beam
            black = Image.new("RGB", (256, 224), (0, 0, 0))
            beam = make_textured_frame(seed=3)
            ImageDraw.Draw(beam).rectangle([110, 40, 127, 223], fill=(245, 250, 255))
            frames = [black, black, black, beam, beam, beam]
            mp4 = tmp_p / "fade_beam.mp4"
            vpi.export_mp4_from_frames(frames, mp4, fps=60, scale=3, verify=False)

            # Sparse telemetry (every 3 frames): tag frame 0 as transition & frame 3 as intentional HDMA beam
            tlog_path = tmp_p / "sparse.jsonl"
            with vpi.TelemetryRecorder(tlog_path) as tr:
                tr.write_snapshot(
                    video_frame=0, emu_frame=100, phase="door_fade",
                    wram={"module": 7, "submodule": 1, "brightness": 0, "room": 0xA6},
                )
                tr.write_snapshot(
                    video_frame=3, emu_frame=103, phase="eclipse_beam",
                    wram={"module": 7, "submodule": 0, "brightness": 15, "room": 0x96, "allow_hdma_column": True},
                )

            rep = vpi.audit_video_with_telemetry(mp4, tlog_path, tmp_p / "audit")
            self.assertTrue(rep["passed"], f"unexpected false positives on untagged frames: {rep['anomalies']}")
            self.assertEqual(rep["summary"]["errors"], 0)
            self.assertEqual(rep["telemetry_frames_matched"], 2)

    def test_corrupt_video_fails_instead_of_passing(self):
        """Review 2026-12-02 HIGH 7: an undecodable video must not report passed."""
        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)
            bad = tmp_p / "corrupt.mp4"
            bad.write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"garbage" * 64)
            rep = vpi.audit_video_file(bad, tmp_p / "audit")
            self.assertFalse(rep["passed"])
            self.assertEqual(rep["video_frames_decoded"], 0)
            self.assertTrue(any("ffmpeg exited" in e for e in rep["decode_errors"]), rep["decode_errors"])
            on_disk = json.loads(Path(rep["json_path"]).read_text())
            self.assertFalse(on_disk["passed"])
            self.assertEqual(vpi._cli(["audit-video", str(bad), "--out", str(tmp_p / "cli")]), 1)

    def test_telemetry_with_zero_matches_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)
            mp4 = tmp_p / "clip.mp4"
            vpi.export_mp4_from_frames([make_textured_frame(seed=i) for i in range(3)], mp4,
                                       fps=60, scale=3, verify=False)
            tlog = tmp_p / "t.jsonl"
            with vpi.TelemetryRecorder(tlog) as tr:
                tr.write_snapshot(video_frame=500, emu_frame=500, phase="x", wram={"module": 7})
            rep = vpi.audit_video_with_telemetry(mp4, tlog, tmp_p / "audit")
            self.assertEqual(rep["video_frames_decoded"], 3)
            self.assertEqual(rep["telemetry_frames_matched"], 0)
            self.assertFalse(rep["passed"])

    def test_oam_region_matches_alttp_0dba9e_bands(self):
        entries = vpi.decode_oam(make_oam([
            {"index": 0, "x": 10, "y": 10},
            {"index": 11, "x": 20, "y": 10},
            {"index": 12, "x": 30, "y": 60},
            {"index": 91, "x": 40, "y": 60},
            {"index": 92, "x": 50, "y": 80},
            {"index": 115, "x": 60, "y": 80},
            {"index": 116, "x": 70, "y": 80},
            {"index": 127, "x": 80, "y": 80},
        ]))
        self.assertEqual(entries[0].region, "C")
        self.assertEqual(entries[11].region, "C")
        self.assertEqual(entries[12].region, "A")
        self.assertEqual(entries[91].region, "A")
        self.assertEqual(entries[92].region, "Link")
        self.assertEqual(entries[115].region, "Link")
        self.assertEqual(entries[116].region, "B")
        self.assertEqual(entries[127].region, "B")


# ---------------------------------------------------------------------------
# 3. Video / Frame Pixel-Inspection Detectors (all 5 anomaly categories)
# ---------------------------------------------------------------------------

class TestPixelInspectionDetectors(unittest.TestCase):
    def test_hud_frame_distinguishes_stale_bottom_tiles_and_records_selected_input(self):
        low = bytearray(0x2000)
        low[0x219:0x21B] = (0x6040).to_bytes(2, "little")
        low[0x10] = 9
        low[0x13] = 15
        low[0x24] = 12
        save = bytearray(0x500)
        save[0x3B9] = 1
        save[0x3BB] = 0x11  # selected Feather
        buffer = bytes(range(0xBA))
        vram = bytearray(0x10000)
        vram[0xC080:0xC080 + len(buffer)] = buffer
        vram[0xC130:0xC134] = bytes(4)  # stale X bottom at VRAM word $6098
        img = Image.new("RGBA", (256, 224), "black")
        ImageDraw.Draw(img).rectangle((192, 31, 207, 38), fill="red")
        ppu = dict(mode=1, brightness=15, forced_blank=False, bg_tilemap_adr=[0, 0, 0x6000, 0], tm=4)
        scene = dict(rgba=img.tobytes(), ppu=ppu, wram=low, save=save,
                     vram=vram, oam=bytes(544), cgram=bytes(512))

        def read_buffer(addr, size):
            self.assertEqual((addr, size), (0x7EC700, len(buffer)))
            return buffer

        runtime = SimpleNamespace(scene_dump=lambda: scene, read_wram_block=read_buffer,
                                  frames_run=75, rom_sha256="a" * 64)
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "hud.jsonl"
            with vpi.TelemetryRecorder(path) as recorder:
                recorder.sample_lakesnes_hud(runtime, buttons="X", label="synthetic jump")
            row = json.loads(path.read_text())
        slots = row["hud"]["slots"]
        self.assertTrue(slots["X"]["top"]["matches"])
        self.assertFalse(slots["X"]["bottom"]["matches"])
        self.assertEqual(slots["X"]["bottom"]["vram_word"], 0x6098)
        self.assertTrue(all(half["matches"] for half in slots["Y"].values()))
        self.assertNotEqual(slots["X"]["top"]["rgba_sha256"], slots["X"]["bottom"]["rgba_sha256"])
        self.assertEqual(row["hud"]["buttons"], "X")
        self.assertEqual((row["emu_frame"], row["wram"]["saved_x"], row["wram"]["link_z"]),
                         (75, 0x11, 12))
        self.assertIn("oam_b64", row)
        detector = vpi.VideoPixelInspector()
        findings = detector.inspect_frame(75, img, hud=row["hud"])
        mismatches = [f for f in findings if f.kind == "hud_item_tilemap_mismatch"]
        self.assertEqual([f.bbox for f in mismatches], [(192, 31, 208, 39)])
        low[0x23A] = 0x12  # transient difference while the lower row awaits its turn
        with tempfile.TemporaryDirectory() as td:
            with vpi.TelemetryRecorder(Path(td) / "staged.jsonl") as recorder:
                staged = recorder.sample_lakesnes_hud(runtime, buttons="")
        self.assertFalse(staged["hud"]["idle_gameplay"])
        self.assertFalse(staged["hud"]["slots"]["X"]["bottom"]["matches"])
        findings = detector.inspect_frame(76, img, hud=staged["hud"])
        self.assertFalse(any(f.kind == "hud_item_tilemap_mismatch" for f in findings))


    def test_duplicate_item_report_uses_logical_bindings_in_settled_gameplay(self):
        inspector = vpi.VideoPixelInspector()
        img = make_textured_frame()
        base = {"binding_version": 1, "saved_x": 8, "equipped_y": 8}
        cases = [
            (base, True, "equipped_y"),  # Previous format, settled Lamp on both buttons.
            ({**base, "saved_y": 8}, True, "saved_y"),
            ({**base, "saved_y": 0}, True, None),
            ({**base, "saved_x": 0, "saved_y": 0}, True, None),
            ({**base, "saved_x": 6, "saved_y": 12}, True, None),  # Two distinct bottles.
            ({**base, "binding_version": 0}, True, None),
            (base, False, None),  # Menu cursor may be over the X item.
        ]
        for wram, idle, expected in cases:
            with self.subTest(wram=wram, idle=idle):
                findings = inspector.inspect_frame(1, img, wram=wram,
                                                   hud={"slots": {}, "idle_gameplay": idle})
                matches = [f.details["y_field"] for f in findings if f.kind == "duplicate_item_binding"]
                self.assertEqual(matches, [expected] if expected else [])

    def test_clean_frame_passes_all_detectors(self):
        img = make_textured_frame(seed=1)
        draw = ImageDraw.Draw(img)
        # Draw grounded NPC Farore at (80, 120, 16x24) with darkened ground shadow under feet (y=142..146)
        draw.rectangle([80, 120, 95, 143], fill=(40, 190, 90))
        draw.rectangle([82, 143, 93, 145], fill=(12, 18, 24))
        oam = make_oam([
            {"index": 40, "x": 120, "y": 110, "tile": 0x00, "props": 0x20, "large": True},
            {"index": 64, "x": 160, "y": 70, "tile": 0x40, "props": 0x21, "large": True},
            {"index": 70, "x": 80, "y": 120, "tile": 0x60, "props": 0x21, "large": True},
            {"index": 71, "x": 84, "y": 142, "tile": 0x28, "props": 0x11, "large": False},  # shadow
        ])
        insp = vpi.VideoPixelInspector()
        anoms = insp.inspect_frame(
            0, img, oam=oam, cgram=make_cgram(),
            wram={"module": 7, "submodule": 0, "brightness": 15, "room": 0xA6,
                  "link_sx": 120, "link_sy": 110, "maingfx": 0x10, "bgset1": 0x23,
                  "oam_region_b_cursor": 0x01E0, "oam_region_c_cursor": 0x0018},
            boss_targets=[{"name": "mother", "bbox": [140, 60, 200, 110]}],
            npc_targets=[{"name": "farore", "sx": 80, "sy": 120, "w": 16, "h": 24, "z": 0, "ground_y": 144}],
        )
        self.assertEqual(anoms, [])
        self.assertTrue(insp.report()["passed"])

    def test_detector1_oam_hole_with_pixel_diff_confirmation(self):
        base = make_textured_frame(seed=2)
        bdraw = ImageDraw.Draw(base)
        bdraw.rectangle([100, 100, 115, 115], fill=(40, 200, 60))  # healthy Link tunic

        buggy = base.copy()
        gdraw = ImageDraw.Draw(buggy)
        gdraw.rectangle([100, 100, 115, 115], fill=(48, 86, 132))  # BG punched through Link!

        oam = make_oam([
            {"index": 10, "x": 100, "y": 100, "tile": 0x55, "props": 0x11, "large": True},  # prio 1, idx 10
            {"index": 40, "x": 100, "y": 100, "tile": 0x00, "props": 0x20, "large": True},  # Link prio 2, idx 40
        ])
        insp = vpi.VideoPixelInspector()
        anoms = insp.inspect_frame(
            0, buggy, oam=oam, baseline_image=base,
            wram={"link_sx": 100, "link_sy": 100},
        )
        holes = [a for a in anoms if a.kind == "oam_hole"]
        self.assertEqual(len(holes), 1)
        self.assertTrue(holes[0].details["pixel_confirmed"])
        self.assertEqual(holes[0].bbox, (100, 100, 116, 116))

        # No false positive when sprite has higher index than Link (index 80 > 40)
        safe_oam = make_oam([
            {"index": 40, "x": 100, "y": 100, "tile": 0x00, "props": 0x20, "large": True},
            {"index": 80, "x": 100, "y": 100, "tile": 0x55, "props": 0x11, "large": True},
        ])
        self.assertEqual(vpi.analyze_oam_frame(safe_oam, link_screen_xy=(100, 100))["hole_risks"], [])

    def test_detector2_oam_overflow_0aa1_region_and_scanline_limits(self):
        img = make_textured_frame(seed=3)
        insp = vpi.VideoPixelInspector()
        # Frame 0 establishes room $96 baseline $0AA1 = 0x23
        insp.inspect_frame(0, img, oam=make_oam([]), wram={"room": 0x96, "module": 7, "bgset1": 0x23, "maingfx": 0x10})

        # Frame 1: $0AA1 clobbered + Region B/C cursor spillover + 34 sprites on y=100 (Range Over!)
        crowded = [{"index": i, "x": (i * 6) % 240, "y": 100, "tile": 0x10, "props": 0x21, "large": False}
                   for i in range(34)]
        anoms = insp.inspect_frame(
            1, make_textured_frame(seed=4), oam=make_oam(crowded),
            wram={"room": 0x96, "module": 7, "bgset1": 0x02, "maingfx": 0x10,
                  "oam_region_b_cursor": 0x0204, "oam_region_c_cursor": 0x0034},
        )
        msgs = [a.message for a in anoms if a.kind == "oam_overflow"]
        self.assertTrue(any("0AA1" in m for m in msgs), msgs)
        self.assertTrue(any("0FE2" in m for m in msgs), msgs)
        self.assertTrue(any("0FE4" in m for m in msgs), msgs)
        self.assertTrue(any("Range Over" in m for m in msgs), msgs)

        # Time Over: 18 large 16x16 sprites = 36 tile slivers > 34 (<= 32 sprites)
        slivers = [{"index": i, "x": i * 12, "y": 80, "tile": 0x20, "props": 0x21, "large": True} for i in range(18)]
        anoms2 = insp.inspect_frame(2, make_textured_frame(seed=5), oam=make_oam(slivers))
        self.assertTrue(any("Time Over" in a.message for a in anoms2 if a.kind == "oam_overflow"))

    def test_detector3_viewport_clip_hud_occlusion_and_x_wrap(self):
        img = make_textured_frame(seed=6)
        # Sprite at world_x=0x0BF8 with cam_x=0x0C00 -> expected sx=-8, drawn at x=248 without X-MSB!
        oam = make_oam([
            {"index": 70, "x": 248, "y": 100, "tile": 0x44, "props": 0x21, "large": True, "x_msb": False},
        ])
        insp = vpi.VideoPixelInspector()
        anoms = insp.inspect_frame(
            0, img, oam=oam,
            wram={
                "cam_x": 0x0C00, "cam_y": 0x1200,
                "sprites": [{"slot": 3, "x": 0x0BF8, "y": 0x1264}],
            },
            boss_targets=[
                {"name": "mother", "bbox": [230, 80, 276, 120]},  # clipped right
                {"name": "gale", "bbox": [100, 22, 148, 56]},     # overlaps HUD y < 40
            ],
        )
        kinds = {a.kind for a in anoms}
        self.assertIn("viewport_clip", kinds)
        self.assertIn("hud_occlusion", kinds)
        self.assertIn("oam_x_wrap", kinds)

    def test_detector4_floating_npc_and_missing_shadow(self):
        # Uniform bright floor at y=140..160 so no shadow pixels exist; NPC hovers 10px above ground_y=150
        img = make_textured_frame(seed=7)
        draw = ImageDraw.Draw(img)
        draw.rectangle([60, 110, 120, 165], fill=(160, 175, 190))  # bright cloud platform
        draw.rectangle([80, 116, 95, 139], fill=(30, 180, 80))     # Farore ends at y=139, 11px above ground_y=150!

        oam_no_shadow = make_oam([
            {"index": 70, "x": 80, "y": 116, "tile": 0x60, "props": 0x21, "large": True},
        ])
        insp = vpi.VideoPixelInspector()
        anoms = insp.inspect_frame(
            0, img, oam=oam_no_shadow,
            npc_targets=[{"name": "farore", "sx": 80, "sy": 116, "w": 16, "h": 24, "z": 6, "ground_y": 150}],
        )
        kinds = [a.kind for a in anoms]
        self.assertIn("missing_shadow", kinds)
        self.assertGreaterEqual(kinds.count("floating_npc"), 2)  # both z=6 and pixel_gap=11!

        # Shadow OAM far below feet (gap 12px > 4px)
        oam_far_shadow = make_oam([
            {"index": 70, "x": 80, "y": 116, "tile": 0x60, "props": 0x21, "large": True},
            {"index": 71, "x": 84, "y": 152, "tile": 0x28, "props": 0x11, "large": False},
        ])
        anoms2 = vpi.VideoPixelInspector().inspect_frame(
            0, img, oam=oam_far_shadow,
            npc_targets=[{"name": "farore", "sx": 80, "sy": 116, "w": 16, "h": 24, "z": 0}],
        )
        self.assertTrue(any(a.kind == "floating_npc" and a.details.get("gap_px") == 12 for a in anoms2))

    def test_detector5_black_frozen_palette_and_stuck_hdma_column(self):
        # 5a) Black frame & leading black scanlines
        insp = vpi.VideoPixelInspector()
        black = Image.new("RGB", (256, 224), (0, 0, 0))
        a_blk = insp.inspect_frame(0, black, wram={"module": 7, "submodule": 0, "brightness": 15})
        self.assertTrue(any(a.kind == "black_frame" and a.details["all_black"] for a in a_blk))

        bar = make_textured_frame(seed=1)
        ImageDraw.Draw(bar).rectangle([0, 0, 255, 5], fill=(0, 0, 0))
        a_bar = insp.inspect_frame(1, bar, wram={"module": 7, "submodule": 0, "brightness": 15})
        self.assertTrue(any(a.kind == "black_frame" and a.details["leading_black_scanlines"] == 6 for a in a_bar))

        # 5b) Frozen frame streak
        insp_f = vpi.VideoPixelInspector(max_frozen_frames=3)
        same = make_textured_frame(seed=9)
        found_frozen = []
        for idx in range(5):
            found_frozen.extend(insp_f.inspect_frame(idx, same))
        self.assertEqual(len([a for a in found_frozen if a.kind == "frozen_frame"]), 1)

        # 5c) Palette corruption: blank OBJ palette in CGRAM + magenta screen blowout
        oam_p2 = make_oam([{"index": 64, "x": 90, "y": 90, "tile": 0x10, "props": 0x25, "large": True}])  # pal 2
        blowout = Image.new("RGB", (256, 224), (255, 0, 255))
        a_pal = vpi.VideoPixelInspector().inspect_frame(
            0, blowout, oam=oam_p2, cgram=make_cgram(blank_obj_palettes={2}),
            wram={"module": 7, "submodule": 0, "brightness": 15},
        )
        self.assertGreaterEqual(len([a for a in a_pal if a.kind == "palette_corrupt"]), 2)

        # 5d) Stuck HDMA vertical column bar (bright flat 18px strip across playfield)
        hdma_img = make_textured_frame(seed=2)
        ImageDraw.Draw(hdma_img).rectangle([110, 40, 127, 223], fill=(245, 250, 255))
        insp_h = vpi.VideoPixelInspector(stuck_hdma_min_frames=3)
        # Immediate flag when hdmaen == 0
        a_h0 = insp_h.inspect_frame(0, hdma_img, wram={"hdmaen": 0})
        self.assertTrue(any(a.kind == "stuck_hdma_column" for a in a_h0))
        # Suppressed when allow_hdma_column=True (active intentional Eclipse beam)
        a_ok = vpi.VideoPixelInspector().inspect_frame(0, hdma_img, wram={"allow_hdma_column": True})
        self.assertFalse(any(a.kind == "stuck_hdma_column" for a in a_ok))

        # Contact sheet rendering
        with tempfile.TemporaryDirectory() as tmp:
            insp_h.add_milestone("hdma_check", hdma_img, "test")
            out = insp_h.write_reports(tmp)
            self.assertTrue(Path(out["json_path"]).is_file())
            self.assertTrue(Path(out["contact_sheets"][0]).is_file())
            self.assertTrue(Path(out["milestone_contact_sheet"]).is_file())


# ---------------------------------------------------------------------------
# 4. Roc's Cape, Gust Jar, & Boss Driver Primitives
# ---------------------------------------------------------------------------

class TestItemActionsAndBossHelpers(unittest.TestCase):
    def test_equip_item_menu_and_poke_for_y_and_x(self):
        s = FakeSession()
        # Menu equip Y -> Hammer ($07): must tap Y to latch $7E02B7 so Menu_Bindings_Close keeps it!
        r_y = ia.equip_item(s, "hammer", button="Y", method="menu")
        self.assertEqual(r_y["equipped"], 0x07)
        self.assertEqual(s.r8(ia.ITEM_BINDING_MENU_Y), 0x07)
        self.assertEqual(s.r8(ia.EQUIPPED_Y), 0x07)
        self.assertIn("Y", s.button_log)

        # Menu equip X -> Bombchu ($1C), preserving Y ($07) via Menu_Bindings_Close
        r_x = ia.equip_item(s, "bombchu", button="X", method="menu")
        self.assertEqual(r_x["equipped"], 0x1C)
        self.assertEqual(s.r8(ia.ITEM_BINDING_SAVED_X), 0x1C)
        self.assertEqual(s.r8(ia.EQUIPPED_Y), 0x07)

        # Poke equip back to Roc's Cape on X & Gust Jar on Y (also updates $7E02B7)
        r_px = ia.equip_item(s, "rocs_cape", button="X", method="poke")
        r_py = ia.equip_item(s, "gust_jar", button="Y", method="poke")
        self.assertEqual(r_px["equipped"], ia.ITEM_ROCS_CAPE)
        self.assertEqual(r_py["equipped"], ia.ITEM_GUST_JAR)
        self.assertEqual(s.r8(ia.ITEM_BINDING_MENU_Y), ia.ITEM_GUST_JAR)

        # Verify ActionFailed is raised if Y-bind does not stick (e.g. menu refuses bind)
        class StuckMenuSession(FakeSession):
            def _step_one(self, button: str) -> None:
                super()._step_one(button)
                if self.r8(ia.GAME_MODULE) == 0x0E:
                    self._w8(ia.ITEM_BINDING_MENU_Y, 0x1D)  # refuse changing Y

        s_bad = StuckMenuSession()
        with self.assertRaises(ia.ActionFailed):
            ia.equip_item(s_bad, "hammer", button="Y", method="menu")

    def test_rocs_cape_jump_and_pit_safe_abort(self):
        s = FakeSession()
        res = ia.rocs_cape_jump(s, button="X", direction="right", hold_frames=6, require_safe_landing=True)
        self.assertTrue(res["airborne_seen"])
        self.assertGreaterEqual(res["max_z"], 18)
        self.assertGreater(res["flip_frames"], 0)
        self.assertTrue(res["landed"])
        self.assertTrue(res["pit_safe_ok"])
        self.assertGreater(res["end_pos"][0], res["start_pos"][0])

        # Pit fall detection & abort
        s_pit = FakeSession()
        s_pit.pit_on_air_frame = 5
        with self.assertRaises(ia.ActionFailed):
            ia.rocs_cape_jump(s_pit, button="X", direction="right", require_safe_landing=True)

    def test_rocs_cape_glide_steering_and_carrier_jump(self):
        s = FakeSession()
        s.updraft_on_glide = True
        res = ia.rocs_cape_glide(
            s, button="X", direction="right", glide_frames=20,
            steer=[{"frame": 0, "dir": "right"}, {"frame": 14, "dir": "up"}],
            require_glide=True, require_safe_landing=True,
        )
        self.assertTrue(res["glide_engaged"])
        self.assertTrue(res["updraft_boost_seen"])
        self.assertGreaterEqual(res["glide_frames"], 20)
        self.assertTrue(res["landed"])
        self.assertLess(res["end_pos"][1], res["start_pos"][1])  # steered up mid-glide!

        # Boss-carrier jump from Mother -> Gale
        s_boss = FakeSession()
        res_c = ia.jump_to_carrier(s_boss, "gale", button="X", use_glide=True, glide_frames=30)
        self.assertTrue(res_c["landed"])
        self.assertTrue(res_c["carrier_landed"])
        self.assertEqual(s_boss.r8(0x7ED489), 2)

    def test_gust_jar_suck_puff_strip_capture_and_fire(self):
        # 1) Strip a boss puff watched at $7ED414
        s = FakeSession()
        s.gust_strip_puff_on_frame = 15
        res_puff = ia.gust_jar_suck(
            s, button="Y", target="gale", max_frames=40, min_frames=6,
            puff_watch_addr=0x7ED414, release_after=True,
        )
        self.assertTrue(res_puff["inhale_seen"])
        self.assertTrue(res_puff["puff_stripped"])
        self.assertEqual(res_puff["stop_reason"], "puff_stripped")
        self.assertEqual(res_puff["puff_before"], 0x07)
        self.assertEqual(res_puff["puff_after"], 0x03)
        self.assertTrue(res_puff["fire"]["blast_seen"])

        # 2) Capture sprite slot 4 and launch via gust_jar_fire
        s2 = FakeSession()
        s2.gust_capture_on_frame = 12
        suck = ia.gust_jar_suck(s2, button="Y", direction="right", max_frames=40, stop_on_capture=True)
        self.assertTrue(suck["captured"])
        self.assertEqual(suck["cap_kind"], 1)
        self.assertEqual(suck["cap_slot"], 4)
        fire = ia.gust_jar_fire(s2, button="Y", direction="up", wait_wave_end=True)
        self.assertTrue(fire["was_inhaling"])
        self.assertTrue(fire["had_capture"])
        self.assertTrue(fire["blast_seen"])
        self.assertTrue(fire["launched_entity"])
        self.assertGreater(len(fire["wave_positions"]), 4)

    def test_wait_until_safe_guards_and_oam_monitor(self):
        # Death abort
        s_die = FakeSession()
        s_die.kill_on_frame = 4
        with self.assertRaises(ia.SafetyAbort) as ctx:
            ia.wait_until_safe(s_die, lambda _: False, 20, abort_on_death=True)
        self.assertEqual(ctx.exception.reason, "death")

        # Softlock NMI-freeze abort
        s_lock = FakeSession()
        s_lock.freeze_nmi = True
        with self.assertRaises(ia.SafetyAbort) as ctx2:
            ia.wait_until_safe(s_lock, lambda _: False, 20, abort_on_softlock_frames=5)
        self.assertEqual(ctx2.exception.reason, "softlock")

        # OamMonitor catches hole + $0AA1 overflow
        s_mon = FakeSession()
        mon = ia.OamMonitor()
        r0 = mon.sample_session(s_mon, label="clean", force=True)
        assert r0 is not None
        self.assertEqual(r0["issues"], [])
        s_mon.oam = make_oam([
            {"index": 8, "x": 128, "y": 128, "tile": 0x42, "props": 0x11, "large": True},
            {"index": 40, "x": 128, "y": 128, "tile": 0x00, "props": 0x20, "large": True},
        ])
        s_mon._w8(0x7E0AA1, 0x02)  # mid-room clobber!
        r1 = mon.sample_session(s_mon, label="glitch", force=True)
        assert r1 is not None
        kinds = {i["kind"] for i in r1["issues"]}
        self.assertIn("oam_hole", kinds)
        self.assertIn("oam_overflow_0aa1", kinds)
        self.assertFalse(mon.report()["passed"])


# ---------------------------------------------------------------------------
# 5. Scene Director JSON Schema, Expressions, Detectors, & CLI Integration
# ---------------------------------------------------------------------------

class TestSceneDirectorIntegration(unittest.TestCase):
    def test_new_scene_steps_parse_and_repro_roundtrip(self):
        raw = {
            "scene": "d8-items-qa",
            "steps": [
                {"load": {"srm": "seed.srm", "entrance": "0x29"}},
                {"equip": {"item": "rocs_cape", "button": "X", "method": "poke"}},
                {"equip": {"item": "gust_jar", "button": "Y", "method": "poke"}},
                {"face_target": {"carrier": "gale"}},
                {"rocs_cape_jump": {"button": "X", "dir": "right", "hold_frames": 6, "pit_safe": True}},
                {"rocs_cape_glide": {
                    "button": "X", "dir": "right", "glide_frames": 30,
                    "steer": [{"frame": 0, "dir": "right"}, {"frame": 12, "dir": "up"}],
                    "carrier": "gale", "require_glide": True,
                }},
                {"gust_jar_suck": {
                    "button": "Y", "target": "mother", "max_frames": 70,
                    "puff_watch_addr": "0x7ED414", "stop_on_capture": True,
                }},
                {"gust_jar_fire": {"button": "Y", "target": "mother", "wait_wave_end": True}},
                {"wait_until": {
                    "expr": "z == 0 and pit == 0 and cape_state == 0 and gust_state == 0",
                    "max_frames": 60, "abort_on_death": True, "abort_on_softlock_frames": 30,
                }},
            ],
        }
        scene = parse_scene(raw, Path("/tmp/d8.json"))
        self.assertEqual([s.kind for s in scene.steps], [
            "load", "equip", "equip", "face_target", "rocs_cape_jump",
            "rocs_cape_glide", "gust_jar_suck", "gust_jar_fire", "wait_until",
        ])
        self.assertEqual(scene.steps[1].args, {"item": 0x11, "button": "X", "method": "poke"})
        self.assertEqual(scene.steps[6].args["puff_watch_addr"], 0x7ED414)

        # New expression names evaluate cleanly
        expr = Expr("z == 16 and pit == 0 and nmi > 0 and (cape_state & 2) != 0 and gust_state == 0")
        self.assertTrue(expr.evaluate(lambda a, n: 0, {"z": 16, "pit": 0, "nmi": 5, "cape_state": 3, "gust_state": 0}))

        # Repro emitter round-trips new step kinds cleanly through parse_scene
        with tempfile.TemporaryDirectory() as tmp:
            repro = detectors.emit_scene_repro(
                "d8-repro", scene.load.args, scene.steps[1:], "synthetic check", Path(tmp) / "repro.json"
            )
            self.assertTrue(repro.is_file())
            cli = [sys.executable, str(REPO / "Scripts" / "Agents" / "scene.py"), "check", str(repro)]
            rc = subprocess.run(cli, capture_output=True, text=True)
            self.assertEqual(rc.returncode, 0, rc.stderr)

    def test_promoted_scene_detectors_oam_hole_and_overflow(self):
        bad_oam = make_oam([
            {"index": 10, "x": 100, "y": 100, "tile": 0x42, "props": 0x11, "large": True},
            {"index": 40, "x": 100, "y": 100, "tile": 0x00, "props": 0x20, "large": True},
        ])
        r_hole = detectors.oam_hole_detector(bytes(bad_oam), link_screen_xy=(100, 100))
        self.assertTrue(r_hole["anomaly"])

        r_ovf = detectors.oam_overflow_detector(
            bytes(bad_oam), bgset1=0x02, prev_bgset1=0x23,
            oam_region_b_cursor=0x0204, same_room=True,
        )
        self.assertTrue(r_ovf["anomaly"])
        self.assertIn("0AA1", r_ovf["reason"])
        self.assertIn("0FE2", r_ovf["reason"])

    def test_runner_make_recorder_selects_scale_and_mode(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            mp4 = work / "take.mp4"
            rec_frames = runner.make_recorder(work, mp4, scale=3, mode="frames")
            self.assertIsInstance(rec_frames, runner.FrameRecorder)
            self.assertEqual(rec_frames.scale, 3)

            rec_avi = runner.make_recorder(work, work / "take2.mp4", scale=3, mode="avi")
            self.assertIsInstance(rec_avi, runner.Recorder)
            self.assertEqual(rec_avi.scale, 3)

            # Native AVI telemetry_video_frame derives index from frame_count - start_frame - 1
            # so multi-frame advances never desync from Mesen's native AVI stream.
            rec_avi.report["start_frame"] = 200
            rec_avi.count = 3  # e.g. 3 advance() calls covering 10 emulated frames
            self.assertEqual(runner.telemetry_video_frame(rec_avi, 210), 9)

            # FrameRecorder uses exact written PNG count - 1
            rec_frames.count = 5
            self.assertEqual(runner.telemetry_video_frame(rec_frames, 210), 4)
            self.assertIsNone(runner.telemetry_video_frame(None, 210))


if __name__ == "__main__":
    unittest.main()

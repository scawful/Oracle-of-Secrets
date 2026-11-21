#!/usr/bin/env python3
"""Hermetic unit tests for Tests/native/beta1_gauntlet.py (no Mesen2)."""

from __future__ import annotations

import io
import json
import sys
import tempfile
import unittest
import zlib
from contextlib import redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Tests" / "native"))

import beta1_gauntlet as bg  # noqa: E402
import suite_runner as suite  # noqa: E402


def _make_valid_sram(*, flute: int = 0x05, sword: int = 0x02, hammer: int = 0x01) -> bytes:
    slot = bytearray(0x500)
    slot[bg.FLUTE - suite.SRAM_BASE] = flute
    slot[bg.SWORD_LEVEL - suite.SRAM_BASE] = sword
    slot[bg.HAMMER - suite.SRAM_BASE] = hammer
    slot[suite.GAME_STATE - suite.SRAM_BASE] = 0x01
    slot[suite.SAVED_WORLD - suite.SRAM_BASE] = 0x00
    slot[0x3E5] = 0xAA
    slot[0x3E6] = 0x55
    suite.seal_checksum(slot)
    sram = bytearray(8192)
    sram[0:0x500] = slot
    sram[0xF00:0x1400] = slot
    return bytes(sram)


def _encode_bps_vlv(val: int) -> bytes:
    out = bytearray()
    while True:
        x = val & 0x7F
        val >>= 7
        if val == 0:
            out.append(x | 0x80)
            return bytes(out)
        out.append(x)
        val -= 1


def _build_minimal_bps(source: bytes, target: bytes) -> bytes:
    patch = bytearray(b"BPS1")
    patch.extend(_encode_bps_vlv(len(source)))
    patch.extend(_encode_bps_vlv(len(target)))
    patch.extend(_encode_bps_vlv(0))
    # Emit a single TargetRead command covering the full target.
    patch.extend(_encode_bps_vlv(((len(target) - 1) << 2) | 1))
    patch.extend(target)
    patch.extend((zlib.crc32(source) & 0xFFFFFFFF).to_bytes(4, "little"))
    patch.extend((zlib.crc32(target) & 0xFFFFFFFF).to_bytes(4, "little"))
    patch.extend((zlib.crc32(bytes(patch)) & 0xFFFFFFFF).to_bytes(4, "little"))
    return bytes(patch)


class ScriptedGauntletRuntime:
    """In-memory mock of GauntletRuntime for hermetic Option 1 gauntlet testing."""

    def __init__(self, *, artifacts_dir: Path | None = None):
        self.mem: dict[int, int] = {}
        self.sram = _make_valid_sram(flute=0x01, sword=0x01, hammer=0x00)
        self.vram_shadow = bytes(range(bg.VRAM_SHADOW_6C_LEN))
        self.tile16_grid: dict[tuple[int, int], int] = {}
        self.artifacts_dir = artifacts_dir
        self.artifacts_saved: list[str] = []
        self.cold_reopens: list[str] = []
        self.step_trace: list[tuple[str, int]] = []

        self.module = 0x09
        self.sub = 0x00
        self.bright = 0x0F
        self.indoors = 0
        self.area = 0x33
        self.room = 0x0104
        self.x = 0x07B8
        self.y = 0x0D78
        self.bg2h = 0x0740
        self.black = 0
        self.forced_blank = False

        # Failure injection knobs for negative tests
        self.fail_bush_black = False
        self.fail_bush_unchanged = False
        self.fail_church_room = False
        self.fail_church_stuck = False
        self.fail_d3_0032 = False
        self.fail_shadow_clobber = False
        self.fail_b58_sky_pin = False
        self.fail_b58_sword = False
        self.fail_b58_persist = False
        self.fail_epona_drift = False
        self.omit_sfx_val: int | None = None

        self._active_watches: list[dict[int, list[dict]]] = []

    def open(self):
        return self

    def close(self):
        return None

    def u8(self, addr: int) -> int:
        if addr == bg.MODULE:
            return self.module
        if addr == bg.SUB:
            return self.sub
        if addr == bg.BRIGHT:
            return self.bright
        if addr == bg.INDOORS:
            return self.indoors
        if addr == bg.AREA:
            return self.area
        if addr == bg.ROOM:
            return self.room & 0xFF
        if addr == bg.ROOM + 1:
            return (self.room >> 8) & 0xFF
        if addr == bg.LINK_X:
            return self.x & 0xFF
        if addr == bg.LINK_X + 1:
            return (self.x >> 8) & 0xFF
        if addr == bg.LINK_Y:
            return self.y & 0xFF
        if addr == bg.LINK_Y + 1:
            return (self.y >> 8) & 0xFF
        if addr == bg.BG2H:
            return self.bg2h & 0xFF
        if addr == bg.BG2H + 1:
            return (self.bg2h >> 8) & 0xFF
        return self.mem.get(addr, 0) & 0xFF

    def u16(self, addr: int) -> int:
        return self.u8(addr) | (self.u8(addr + 1) << 8)

    def w8(self, addr: int, value: int) -> None:
        val = value & 0xFF
        self.mem[addr] = val
        if suite.SRAM_BASE <= addr < suite.SRAM_BASE + 0x500:
            buf = bytearray(self.sram)
            buf[addr - suite.SRAM_BASE] = val
            self.sram = bytes(buf)

    def w16(self, addr: int, value: int) -> None:
        self.w8(addr, value & 0xFF)
        self.w8(addr + 1, (value >> 8) & 0xFF)

    def _record_watch(self, addr: int, val: int) -> None:
        if self.omit_sfx_val == val:
            return
        for bucket in self._active_watches:
            if addr in bucket:
                bucket[addr].append({"pc": 0x2B8000, "addr": addr, "value": val})

    def set_link_pos(self, x: int, y: int, direction: int | None = None) -> None:
        self.x = x
        self.y = y
        self.bg2h = max(0, x - 120)
        if direction is not None:
            self.w8(bg.LINK_DIR, direction)

    def _populate_screen_bushes(self) -> None:
        self.tile16_grid = {(10, 12): bg.BUSH_TILE16}

    def boot(self) -> dict:
        self.module, self.sub, self.bright, self.indoors = 0x09, 0x00, 0x0F, 0
        self.area = 0x33
        self._populate_screen_bushes()
        return self.probe(shot=True)

    def boot_new_game(self, slot: int = 1) -> dict:
        self.module, self.sub, self.bright, self.indoors = 0x07, 0x00, 0x0F, 1
        self.area, self.room = 0x33, 0x0104
        self.x, self.y = 0x0778, 0x0D40
        return self.probe(shot=True)

    def load_overworld(self, via_room: int, area: int) -> dict:
        self.indoors = 0
        self.area = area
        self.room = via_room
        self.module = 0x0B if 0x80 <= area < 0xC0 else 0x09
        self.sub = 0
        self.bright = 0x0F
        self._populate_screen_bushes()
        if area == 0x30:
            self.w8(bg.KORL_HAS_ANCHOR, 1)
            self.w8(bg.KORL_ANCHOR_AREA, 0x30)
            self.w16(bg.KORL_ANCHOR_X, 0x00E4)
            self.w16(bg.KORL_ANCHOR_Y, 0x0D40)
            self.w8(bg.KORL_ANCHOR_DIR, 0x02)
            self.w8(bg.KORL_UNLOCKED, 0x01)
        elif area == 0x23:
            if self.u8(bg.FLUTE) >= 0x04 and not self.fail_b58_sky_pin:
                self.w8(bg.SKY_SOARING_LEARNED, bg.SKY_SOARING_TOKEN)
                if self.u8(bg.FLUTE) < 0x06:
                    self.w8(bg.FLUTE, 0x06)
        elif area == 0x00:
            self.x = 0x01C8
            self.bg2h = self.x - 120
        return self.probe(shot=True)

    def enter_entrance(self, entrance: int, room: int) -> dict:
        self.indoors = 1
        self.module = 0x07
        self.sub = 0
        self.room = room
        self.bright = 0x0F
        if room == 0x0121 and not self.fail_b58_sword:
            self.w8(bg.SWORD_SLOT_FLAGS, bg.SWORD_FLAG_HEAVY_OWNED | bg.SWORD_FLAG_HEAVY_REFORGED)
            self.w8(bg.SWORD_STORY_BLADE, 0x02)
        return self.probe(shot=True)

    def exit_overworld(self, room: int, parent_map: int) -> dict:
        if room == 0x0032 and self.fail_d3_0032:
            self.module, self.area, self.indoors = 0x07, 0x00, 1
            return self.probe(shot=True)
        self.indoors = 0
        self.area = parent_map
        self.room = room
        self.module = 0x0B if 0x80 <= parent_map < 0xC0 else 0x09
        self.sub = 0
        self.bright = 0x0F
        return self.probe(shot=True)

    def save_and_quit(self) -> dict:
        slot = bytearray(self.sram[:0x500])
        for addr in (bg.FLUTE, bg.SKY_SOARING_LEARNED, bg.SWORD_SLOT_FLAGS, bg.SWORD_STORY_BLADE):
            if addr in self.mem:
                slot[addr - suite.SRAM_BASE] = self.mem[addr]
        slot[0x3C5] = 0x01
        slot[0x3E5] = 0xAA
        slot[0x3E6] = 0x55
        suite.seal_checksum(slot)
        buf = bytearray(8192)
        buf[0:0x500] = slot
        buf[0xF00:0x1400] = slot
        self.sram = bytes(buf)
        self.module, self.sub = 0x01, 0x05
        return self.probe(shot=False)

    def read_sram(self) -> bytes:
        return self.sram

    def cold_reopen(
        self,
        seed_sram: bytes | None = None,
        *,
        label: str = "reopen",
        slot: int = 1,
        choice: int = 0,
    ) -> tuple[dict, bytes]:
        self.cold_reopens.append(label)
        if seed_sram is not None:
            self.sram = seed_sram
        for off in range(0x500):
            self.mem[suite.SRAM_BASE + off] = self.sram[off]
        if label == "b58_cold_persist" and self.fail_b58_persist:
            self.w8(bg.SKY_SOARING_LEARNED, 0x00)
        self.module, self.sub, self.bright, self.indoors = 0x09, 0x00, 0x0F, 0
        return self.probe(shot=True), self.sram

    def step(self, count: int = 1, buttons: str = "") -> None:
        self.step_trace.append((buttons, count))
        if "Up" in buttons:
            if self.indoors == 0 and self.area == 0x50:
                self.y -= count * 3
            elif self.indoors == 0 and self.area == 0x30 and self.x >= 43 * 16:
                self.indoors = 1
                self.module = 0x07
                self.room = 0x00AB if self.y < 21 * 16 else 0x00E9
            elif self.indoors == 0 and self.area == 0x0E and self.x == 0x0CF8:
                self.indoors = 1
                self.module = 0x07
                self.room = 0x0012 if self.fail_church_room else 0x011A
            elif self.indoors == 0 and self.area == 0x23:
                self.area = 0x1B
                self.y = 0x07E0
                self._populate_screen_bushes()
        elif "Down" in buttons:
            if self.indoors == 1 and self.room == 0x0104:
                self.indoors, self.module, self.area = 0, 0x09, 0x33
            elif self.indoors == 1 and self.room == 0x011A:
                self.indoors, self.module, self.area = 0, 0x09, 0x0E
            elif not self.fail_church_stuck:
                self.y += count * 2
        elif "Right" in buttons:
            if self.module == 0x0E and self.sub == 0x0A:
                self.w8(bg.FLUTE_CURSOR, 7)
            elif self.area == 0x00 and self.u8(bg.MASK) == 0x09:
                self.x += count * 4
                if self.x >= 512 and self.fail_epona_drift:
                    self.bg2h = self.x - 4  # screen X = 4 -> drifts out of [16, 224]
                else:
                    self.bg2h = self.x - 120
            elif self.u8(bg.KORL_MOUNTED) == 1:
                self._record_watch(bg.SFX2, 0x20)

    def tap(self, button: str, hold: int = 6, settle: int = 12) -> None:
        if button == "B" and self.indoors == 0 and self.area in (0x1B, 0x23):
            if self.fail_bush_black:
                self.black = 224
                self.forced_blank = True
            elif not self.fail_bush_unchanged:
                self.tile16_grid[(10, 12)] = bg.BUSH_REVEALED_TILE16
            return
        if button == "R":
            if self.module == 0x0E and self.sub == 0x0A:
                self.w8(bg.SOARING_VIEW_WORLD, 2)
                return
            if self.area == 0x30:
                if self.u8(bg.KORL_MOUNTED) == 0:
                    self.w8(bg.KORL_MOUNTED, 1)
                    self._record_watch(bg.SFX2, 0x25)
                elif self.x > 0x00F8 and self.u8(bg.FLIPPERS) == 0:
                    self._record_watch(bg.SFX2, 0x3C)
                else:
                    self.w8(bg.KORL_MOUNTED, 0)
                    self._record_watch(bg.SFX2, 0x21)
                return
        if button == "Y":
            song = self.u8(bg.CURRENT_SONG)
            if self.u8(bg.SKY_SOARING_LEARNED) == bg.SKY_SOARING_TOKEN and song == 3 and not self._active_watches:
                self.module, self.sub = 0x0E, 0x0A
                return
            self._record_watch(bg.SFX_BGM, 0xF2)
            song_map = {
                1: (bg.SFX2, 0x13),
                2: (bg.SFX2, 0x2F),
                3: (bg.SFX2, 0x3E),
                4: (bg.SFX3, 0x27),
                5: (bg.SFX1, 0x19),
                6: (bg.SFX1, 0x1B),
            }
            if song in song_map:
                q_addr, sfx_val = song_map[song]
                self._record_watch(q_addr, sfx_val)
            return
        if button == "A" and self.module == 0x0E and self.sub == 0x0A:
            self.module, self.sub, self.area, self.indoors = 0x09, 0x00, 0x8C, 0
            return
        self.step(hold, button)

    def hold(self, buttons: str, frames: int) -> dict:
        self.step(frames, buttons)
        return {"frames_advanced": frames, "overruns": 0, "black": self.black, "probe": self.probe(shot=True)}

    def nudge(self, buttons: str, frames: int) -> dict:
        self.step(frames, buttons)
        return self.probe(shot=False)

    def _until(self, pred, max_frames: int, step: int = 8) -> None:
        return None

    def probe(self, shot: bool = False) -> dict:
        return {
            "module": self.module,
            "sub": self.sub,
            "bright": self.bright,
            "indoors": self.indoors,
            "area": self.area,
            "room": self.room,
            "x": self.x,
            "y": self.y,
            "mask": self.u8(suite.MASK),
            "black": self.black,
            "forced_blank": self.forced_blank,
        }

    def read_vram(self, byte_addr: int, length: int) -> bytes:
        if self.fail_shadow_clobber and self.room == 0x00DB:
            return bytes([0xFF] * length)
        return self.vram_shadow[:length]

    def read_oam(self) -> bytes:
        return bytes(bg.OAM_BYTES)

    def read_tilemap_16(self, tx: int, ty: int) -> int:
        return self.tile16_grid.get((tx, ty), 0x0000)

    def find_map16_tiles(self, target_tile: int, limit: int = 8) -> list[tuple[int, int]]:
        return [pos for pos, tile in self.tile16_grid.items() if tile == target_tile][:limit]

    def capture_watch_writes(self, addrs: list[int], action_fn, *, depth: int = 512) -> dict[int, list[dict]]:
        bucket: dict[int, list[dict]] = {a: [] for a in addrs}
        self._active_watches.append(bucket)
        try:
            action_fn()
        finally:
            self._active_watches.remove(bucket)
        return bucket

    def save_artifact(self, name: str, png_bytes: bytes | None = None) -> Path | None:
        self.artifacts_saved.append(name)
        return None


class Beta1GauntletTests(unittest.TestCase):
    def test_dry_run_cli_and_report_schema(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = bg.main(["--dry-run", "--format", "json"])
        self.assertEqual(rc, 0)
        report = json.loads(buf.getvalue())
        self.assertEqual(set(report.keys()), set(suite.REPORT_KEYS) | {"scenarios"})
        self.assertEqual(report["total_scenarios"], len(bg.GAUNTLET_SCENARIOS))
        self.assertEqual(report["error_count"], 0)

    def test_apply_bps_patch_roundtrip_and_crc_checks(self) -> None:
        vanilla = bytearray(64)
        vanilla[0:8] = b"ALTTP_US"
        target = bytearray(vanilla)
        target[16:24] = b"ORACLE_1"
        patch = _build_minimal_bps(bytes(vanilla), bytes(target))
        self.assertEqual(bg.apply_bps_patch(bytes(vanilla), patch), bytes(target))

        with self.assertRaises(ValueError):
            bg.apply_bps_patch(b"\x00" * 64, patch)
        bad_patch = bytearray(patch)
        bad_patch[-1] ^= 0xFF
        with self.assertRaises(ValueError):
            bg.apply_bps_patch(bytes(vanilla), bytes(bad_patch))

    def test_check_rom_static_contracts_bush_and_lilypad(self) -> None:
        rom = bytearray(0x200000)
        jsl_pc = bg.snes_lorom_to_pc(bg.BANK1B_SELECT_BUSH_JSL_PC)
        # Valid JSL $34:B800 (opcode 22, 00 B8 34) pointing to RTS ($60)
        rom[jsl_pc:jsl_pc + 4] = bytes([0x22, 0x00, 0xB8, 0x34])
        rom[bg.snes_lorom_to_pc(0x34B800)] = 0x60
        lp_pc = bg.snes_lorom_to_pc(0x2B9000)
        rom[lp_pc:lp_pc + 6] = bytes.fromhex("A92044A92045")
        syms = {"LilyPad_UploadTiles": 0x2B9000}
        self.assertEqual(bg.check_rom_static_contracts(bytes(rom), syms), [])

        bad_bush = bytearray(rom)
        bad_bush[jsl_pc:jsl_pc + 4] = bytes([0x22, 0x10, 0xBC, 0x34])  # >= $34BC00
        findings = bg.check_rom_static_contracts(bytes(bad_bush), syms)
        self.assertTrue(any("bush_target_bank34_overlap" in f["id"] for f in findings))

        bad_lp = bytearray(rom)
        bad_lp[lp_pc:lp_pc + 3] = bytes.fromhex("A9C047")  # LDA.w #$47C0
        findings = bg.check_rom_static_contracts(bytes(bad_lp), syms)
        self.assertTrue(any("lilypad_vram_47c0_overlap" in f["id"] for f in findings))

    def test_full_gauntlet_all_seven_scenarios_pass(self) -> None:
        rt = ScriptedGauntletRuntime()
        rom = bytearray(0x200000)
        jsl_pc = bg.snes_lorom_to_pc(bg.BANK1B_SELECT_BUSH_JSL_PC)
        rom[jsl_pc:jsl_pc + 4] = bytes([0x22, 0x00, 0xB8, 0x34])
        rom[bg.snes_lorom_to_pc(0x34B800)] = 0x60

        with tempfile.TemporaryDirectory() as tmp:
            b58 = Path(tmp) / "Oracle - Main b58.srm"
            b58.write_bytes(_make_valid_sram(flute=0x05, sword=0x02, hammer=0x01))
            orig_sha = bg.B58_EXPECTED_SHA256
            bg.B58_EXPECTED_SHA256 = suite.sha256_file(b58)
            try:
                report = bg.run_gauntlet(
                    rt,
                    selected=list(bg.GAUNTLET_SCENARIOS.keys()),
                    rom_bytes=bytes(rom),
                    symbols={"LilyPad_UploadTiles": 0x2B9000},
                    b58_save=b58,
                    rom_sha="deadbeef",
                )
            finally:
                bg.B58_EXPECTED_SHA256 = orig_sha

        self.assertEqual(report["total_scenarios"], 7)
        self.assertEqual(report["passed"], 7, report["findings"])
        self.assertEqual(report["failed"], 0)
        self.assertEqual(report["error_count"], 0)
        self.assertGreaterEqual(len(rt.cold_reopens), 8)
        self.assertIn("uw_shadow_6c_d5.png", rt.artifacts_saved)
        self.assertIn("epona_ow00_x512.png", rt.artifacts_saved)

    def test_bush_cut_p0_catches_black_screen_and_unchanged_tile(self) -> None:
        rt1 = ScriptedGauntletRuntime()
        rt1.fail_bush_black = True
        f1 = bg.run_ow_bush_cut_p0(rt1)
        self.assertTrue(any("black_scanlines" in f["id"] or "forced_blank" in f["id"] for f in f1))

        rt2 = ScriptedGauntletRuntime()
        rt2.fail_bush_unchanged = True
        f2 = bg.run_ow_bush_cut_p0(rt2)
        self.assertTrue(any("tile_unchanged" in f["id"] for f in f2))

    def test_church_walkin_catches_wrong_room_and_stuck_exit(self) -> None:
        rt1 = ScriptedGauntletRuntime()
        rt1.fail_church_room = True
        self.assertTrue(any("church_walkin_room" in f["id"] for f in bg.run_church_walkin_0e_011a(rt1)))

        rt2 = ScriptedGauntletRuntime()
        rt2.fail_church_stuck = True
        self.assertTrue(any("church_exit_stuck" in f["id"] for f in bg.run_church_walkin_0e_011a(rt2)))

    def test_cold_reopen_matrix_catches_d3_0032_unsafe_exit(self) -> None:
        rt = ScriptedGauntletRuntime()
        rt.fail_d3_0032 = True
        findings = bg.run_save_quit_cold_reopen_matrix(rt)
        self.assertTrue(any("d3_room_0032_safe_exit" in f["id"] for f in findings))

    def test_uw_shadow_6c_catches_vram_47c0_clobber(self) -> None:
        rt = ScriptedGauntletRuntime()
        rt.fail_shadow_clobber = True
        findings = bg.run_uw_shadow_6c_visual(rt)
        self.assertTrue(any("shadow_vram_47c0_clobbered" in f["id"] for f in findings))

    def test_returning_b58_catches_missing_sky_sword_and_persist(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            b58 = Path(tmp) / "b58.srm"
            b58.write_bytes(_make_valid_sram(flute=0x05, sword=0x02, hammer=0x01))

            for attr, expect_id in (
                ("fail_b58_sky_pin", "b58_sky_pin8_grant"),
                ("fail_b58_sword", "b58_dual_swords"),
                ("fail_b58_persist", "b58_cold_persist"),
            ):
                rt = ScriptedGauntletRuntime()
                setattr(rt, attr, True)
                findings = bg.run_returning_b58_handheld(rt, b58)
                self.assertTrue(any(expect_id in f["id"] for f in findings), (attr, findings))

    def test_epona_x512_drift_and_missing_sfx_writes(self) -> None:
        rt1 = ScriptedGauntletRuntime()
        rt1.fail_epona_drift = True
        f1 = bg.run_epona_x512_and_sfx_checklist(rt1)
        self.assertTrue(any("epona_x512_camera_drift" in f["id"] for f in f1))

        for val, expect_id in (
            (0x25, "korl_sfx_board"),
            (0x19, "ocarina_sfx_secrets"),
            (0x1B, "ocarina_sfx_epona"),
        ):
            rt2 = ScriptedGauntletRuntime()
            rt2.omit_sfx_val = val
            f2 = bg.run_epona_x512_and_sfx_checklist(rt2)
            self.assertTrue(any(expect_id in f["id"] for f in f2), (hex(val), f2))


if __name__ == "__main__":
    unittest.main()

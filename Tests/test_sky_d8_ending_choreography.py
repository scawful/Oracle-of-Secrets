#!/usr/bin/env python3
"""Compiled 65816 (LakeSnes) tests for D8 Ending Choreography, Black-Pause Fix,
KORL Deep-Water Recoil Fix, and Bank $4D Resident FastROM Optimization.

Tests real assembled ASM across:
  - Dungeons/sky_d8_award.asm + Dungeons/sky_d8_eighth_essence.asm (Bank $6A)
  - Masks/korl_mount.asm (Bank $60)
  - Overworld/special_overworld_resident.asm (Bank $4D vs master)
  - Core/symbols.asm ($7F5FBB..$7F5FC1)
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "Tests") not in sys.path:
    sys.path.insert(0, str(ROOT / "Tests"))
if str(ROOT / "Scripts" / "Build" / "tests") not in sys.path:
    sys.path.insert(0, str(ROOT / "Scripts" / "Build" / "tests"))

from test_midframe_nmi_uploads import (  # noqa: E402
    MidframeDmaHarness,
    find_asar,
    lorom_pc,
)
import test_special_overworld_resident_kernel as ResKernel  # noqa: E402

# WRAM / SRAM addresses matching Core/symbols.asm & Masks/korl_mount.asm
IN_CUTSCENE = 0x7EF303
LASTSPRSET3 = 0x7EC2FF
MAX_HP = 0x7EF36C
CUR_HP = 0x7EF36D
CUR_MAGIC = 0x7EF36E
KORL_UNLOCKED = 0x7EF439

SKYD8_RING_PHASE = 0x7F5F97
SKYD8_RING_TIMER = 0x7F5F98
SKYD8_SAVED99 = 0x7F5F9A
SKYD8_FLASH_SAVED = 0x7F5F9F
SKYD8_LYRA_DROP_PENDING = 0x7F5F36
SKYD8_LOOMI_DROP_TMR = 0x7ED48B

SKYD8_ARRIVE_STAGE = 0x7F5FBB
SKYD8_ARRIVE_TMR = 0x7F5FBC
SKYD8_LINK_DROP_Y = 0x7F5FBD
SKYD8_BOAT_OFF_X = 0x7F5FBE
SKYD8_FARORE_OFF_Y = 0x7F5FC0
SKYD8_FARORE_SWAY = 0x7F5FC1

KORL_MOUNTED = 0x7FF3D4
KORL_HAS_ANCHOR = 0x7FF3DB
KORL_ANCHOR_AREA = 0x7FF3DC
KORL_ANCHOR_DIR = 0x7FF3DD
KORL_ANCHOR_X = 0x7FF3DE
KORL_ANCHOR_Y = 0x7FF3E0
KORL_DOCK_STATE = 0x7FF3EC
KORL_DOCK_SHEET = 0x7FF3ED
KORL_DOCK_FRAME = 0x7FF3EE
KORL_DOCK_UPLOADED = 0x7FF3EF
KORL_DOCK_CLEAR = 0x7FF3F0

# Core WRAM zero-page / low-RAM mirrors
GAMEMODE = 0x0010
SUBMODULE = 0x0011
BRIGHTNESS = 0x0013
CGRAM_FLAG = 0x0015
FRAME_CTR = 0x001A
INDOORS = 0x001B
TM_MIRROR = 0x001C
LINK_Y = 0x0020
LINK_X = 0x0022
LINK_Z_LO = 0x0024
LINK_Z_HI = 0x0025
LINK_FACING = 0x002F
LINK_HIDDEN = 0x004B
LINK_RECOIL = 0x004D
LINK_STATE = 0x005D
OW_AREA = 0x008A
COLDATA_R = 0x009C
COLDATA_G = 0x009D
COLDATA_B = 0x009E
ROOM_LO = 0x00A0
SUBSUBMODULE = 0x00B0
CAM_X = 0x00E2
CAM_Y = 0x00E8

NEXT_MODULE = 0x010C
QUAKE_X = 0x011A
QUAKE_Y = 0x011C
MUSIC_CMD = 0x012C
SFX1 = 0x012D
SFX2 = 0x012E
SFX3 = 0x012F
MUSIC_CUR = 0x0130
QUEUED_MUSIC = 0x0132
PLAYER_LOCK = 0x02E4
IN_WATER = 0x0345
VRAM_INCR = 0x0412
OAM_BUF = 0x0800
OAM_EXT = 0x0A20
SPR_STATE = 0x0DD0


def _build_ending_test_rom() -> tuple[bytes, dict[str, int]]:
    asar = find_asar()
    asm_source = """
lorom
!DISABLE_DUNGEON = 0
!DISABLE_ITEMS   = 0
!DISABLE_SPRITES = 0
!DISABLE_MASKS   = 0
incsrc "Config/feature_flags.asm"
incsrc "Core/sram.asm"
incsrc "Core/symbols.asm"
!ENABLE_HORSE_FORM = 0

InCutScene                                = $7EF303
LASTSPRSET3                               = $7EC2FF
FeatherFlip_LinkDmaPrefix                 = $5FA000
HorseItemRestore                          = $539000
LoadDayNightPaletteEffect                 = $30FE50
Palette_ArmorAndGloves                    = $30FE60
Horse_IsSafeOverlay                       = $30FE90
!ZoraDiving                               = $0AAB
!CurrentMask                              = $02B2

Test_VanillaIrisCount                     = $7F5F42
Test_SplashCount                          = $7F5F43
Test_LastSplashX                          = $7F5F44
Test_PalAux1Calls                         = $7F5F46

; Engine stubs (M=8/X=8 unless noted)
org $00E33A : RTL
org $00E772 : RTS
org $00DFB8 : RTS
org $00DEFF : PHP : SEP #$20 : INC.w $0412 : PLP : RTL
org $00F295
  PHP : SEP #$20
  LDA.l Test_VanillaIrisCount : INC : STA.l Test_VanillaIrisCount
  PLP : RTL
org $0998FC
  PHP : SEP #$20
  LDA.l Test_SplashCount : INC : STA.l Test_SplashCount
  REP #$20
  LDA.b $22 : STA.l Test_LastSplashX
  PLP : CLC : RTL
org $1BECC5
  PHP : REP #$30 : PHX
  LDA.l Test_PalAux1Calls : INC : STA.l Test_PalAux1Calls
  LDX.w #$001E
  .fill_sp5
    LDA.w #$27A5 : STA.l $7EC4A0, X
    DEX #2 : BPL .fill_sp5
  PLX : PLP : RTL
org $0DBA80 : REP #$20 : LDA.w #$0800 : STA.b $90 : LDA.w #$0A20 : STA.b $92 : SEP #$20 : RTL
org $0DBA84 : REP #$20 : LDA.w #$09D0 : STA.b $90 : LDA.w #$0A94 : STA.b $92 : SEP #$20 : RTL
org $05E219 : RTL
org $07983A : RTL
org $0DBB67 : LDA.b #$00 : RTL
org $0DA120 : dw $0000, $0030, $0060
org $0DA126 : dw $2020, $2020, $2020, $2020
org $30FE50 : RTL
org $30FE60 : RTL
org $30FE90 : CLC : RTL
org FeatherFlip_LinkDmaPrefix : RTL
org HorseItemRestore : fillbyte $00 : fill 512

; Real Dungeons Sky D8 Award + 8th Essence + OW $A4 Arrival Choreography
org $2C8000
incsrc "Dungeons/sky_d8_award.asm"
org $2CE000
incsrc "Dungeons/sky_d8_eighth_essence.asm"
incsrc "Dungeons/d7_cove_ship.asm"

; Real KORL Mount (Bank $60)
org $608000
!KORL_MOUNT_DEFINED = 1
KORL_Graphics:
  incbin "Data/graphics/mounts/korl_sparse.4bpp"
KORL_Graphics_End:
KORL_Palette:
  incbin "Data/graphics/mounts/korl_palette.bin"
  incsrc "Data/graphics/mounts/korl_sparse_tables.asm"
  incsrc "Masks/korl_mount.asm"

; Test entry trampolines in Bank $2E
org $2E8000
Test_BossExitDispatch:
  JSL .tramp
  RTL
.tramp:
  JML SkyD8_BossExit

Test_Module10OpenCall:
  ; Simulates $029AE6 (JSL SkyD8_Module10OpenGate) + $029AEA (INC $11)
  JSL SkyD8_Module10OpenGate
  INC.b $11
  RTL

Test_PlungeInit:
  PHB : PEA $0000 : PLB : PLB
  JSL .bank6a_init
  PLB : RTL
.bank6a_init:
  JML Test_PlungeInit_6A

Test_PlungeStep:
  PHB : PEA $0000 : PLB : PLB
  JSL .bank6a_step
  PLB : RTL
.bank6a_step:
  JML Test_PlungeStep_6A

Test_DrawSanctCloud:
  PHB : PEA $0000 : PLB : PLB
  JSL .bank6a_cloud
  PLB : RTL
.bank6a_cloud:
  JML Test_DrawSanctCloud_6A

Test_CallSlotsBusy:
  JSL KORL_SlotsBusy
  LDA.b #$00 : BCC + : LDA.b #$01 : +
  STA.l $7F5F48
  RTL

incsrc "Items/korl_unlock.asm"

; Tiny Bank $6A local JSR->RTL wrappers right inside free space before $6AF000
org $6AEFC0
Test_PlungeInit_6A:
  JSR SkyD8_PlungeInit_6A
  RTL
Test_PlungeStep_6A:
  JSR SkyD8_PlungeStep_6A
  RTL
Test_DrawSanctCloud_6A:
  JSR SkyD8_DrawSanctuaryCloud
  RTL
assert pc() <= $6AF000
"""
    with tempfile.TemporaryDirectory(prefix="oos-d8-ending-") as td:
        tmp = Path(td)
        rom_path = tmp / "ending_test.sfc"
        rom = bytearray(0x400000)

        def seed(addr: int, data: bytes) -> None:
            pc = lorom_pc(addr)
            rom[pc : pc + len(data)] = data

        # Vanilla ROM preimages asserted by sky_d8_award.asm, sky_d8_eighth_essence.asm, korl_mount.asm
        seed(0x00E33A, bytes.fromhex("6B"))
        seed(0x00E772, bytes.fromhex("B90000"))
        seed(0x00DFB8, bytes.fromhex("840C"))
        seed(0x00DEFF, bytes.fromhex("AE1204"))
        seed(0x1BECC5, bytes.fromhex("C231"))
        seed(0x0DBA80, bytes.fromhex("A0"))
        seed(0x05E219, bytes.fromhex("8D"))
        seed(0x00F959, bytes.fromhex("A20CA5A0CA"))
        seed(0x00F96A, bytes.fromhex("C920"))
        seed(0x01C508, bytes.fromhex("AD0C044AAAAFCAF37E"))
        seed(0x01C529, bytes.fromhex("C230"))
        seed(0x01C53E, bytes.fromhex("E23060"))
        seed(0x01C709, bytes.fromhex("AD03042980F03D"))
        seed(0x01C742, bytes.fromhex("22"))
        seed(0x01C749, bytes.fromhex("A60E74AE60"))
        seed(0x029895, bytes.fromhex("C220A20EA5A0CACA"))
        seed(0x0298A7, bytes.fromhex("8508"))
        seed(0x029AE6, bytes.fromhex("2295F200"))  # Real Module10_00_OpenIris preimage!
        seed(0x08CC3A, bytes.fromhex("DAAD0C044AAAAF7AF37E1FA4A1028F"))
        seed(0x08C453, bytes.fromhex("9E4A0C9CC10F60"))
        seed(0x1ECD8B, bytes.fromhex("AD0C04C918D009"))
        seed(0x1ECDAD, bytes.fromhex("9C28"))
        seed(0x1ECE1B, bytes.fromhex("BD800DC9039004"))
        seed(0x1ECE26, bytes.fromhex("A901"))
        seed(0x1ECECE, bytes.fromhex("AD0C0438E90A"))
        seed(0x1ECF17, bytes.fromhex("60"))
        seed(0x02DD8A + 0x84, bytes.fromhex("9000"))
        seed(0x02DE28 + 0x42, bytes.fromhex("87"))
        seed(0x079665, bytes.fromhex("AF56F37E"))
        seed(0x07E42A, bytes.fromhex("64276428"))
        seed(0x0ED293, bytes.fromhex("BD91D3"))
        rom_path.write_bytes(rom)

        asm_path = tmp / "ending_test.asm"
        sym_path = tmp / "ending_test.sym"
        asm_path.write_text(asm_source, encoding="utf-8")

        res = subprocess.run(
            [
                asar,
                "--no-title-check",
                "--fix-checksum=off",
                "--symbols=wla",
                f"--symbols-path={sym_path}",
                f"-I{ROOT}",
                str(asm_path),
                str(rom_path),
            ],
            capture_output=True,
            text=True,
            cwd=str(ROOT),
        )
        if res.returncode != 0:
            raise AssertionError(f"Asar compile failed:\n{res.stdout}\n{res.stderr}")

        labels: dict[str, int] = {}
        for line in sym_path.read_text(encoding="utf-8").splitlines():
            parts = line.strip().split()
            if len(parts) == 2 and ":" in parts[0]:
                bank_s, addr_s = parts[0].split(":")
                labels[parts[1]] = (int(bank_s, 16) << 16) | int(addr_s, 16)
        return rom_path.read_bytes(), labels


class TestSkyD8EndingChoreography(unittest.TestCase):
    rom: bytes
    labels: dict[str, int]

    @classmethod
    def setUpClass(cls) -> None:
        cls.rom, cls.labels = _build_ending_test_rom()

    def make(self) -> MidframeDmaHarness:
        h = MidframeDmaHarness(self.rom, self.labels)
        self.addCleanup(h.close)
        return h

    @staticmethod
    def _put16(h: MidframeDmaHarness, addr: int, val: int) -> None:
        h.put(addr, val & 0xFF)
        h.put(addr + 1, (val >> 8) & 0xFF)

    @staticmethod
    def _get16(h: MidframeDmaHarness, addr: int) -> int:
        return h.get(addr) | (h.get(addr + 1) << 8)

    @staticmethod
    def _get_s16(h: MidframeDmaHarness, addr: int) -> int:
        v = h.get(addr) | (h.get(addr + 1) << 8)
        return v - 0x10000 if v & 0x8000 else v

    @staticmethod
    def _clear_oam(h: MidframeDmaHarness) -> None:
        for slot in range(128):
            h.put(OAM_BUF + slot * 4 + 1, 0xF0)
            h.put(OAM_EXT + slot, 0x01)

    @staticmethod
    def _visible_oam(h: MidframeDmaHarness) -> list[tuple[int, int, int, int, int, int]]:
        """Returns (slot, sx, y, tile, props, ext) for all visible OAM slots."""
        out = []
        for slot in range(128):
            y = h.get(OAM_BUF + slot * 4 + 1)
            if y == 0xF0:
                continue
            x_lo = h.get(OAM_BUF + slot * 4 + 0)
            tile = h.get(OAM_BUF + slot * 4 + 2)
            props = h.get(OAM_BUF + slot * 4 + 3)
            ext = h.get(OAM_EXT + slot)
            sx = x_lo - 256 if (ext & 1) else x_lo
            out.append((slot, sx, y, tile, props, ext))
        return out

    def test_01_bank6a_plunge_hides_crystal_bursts_cloud_and_fades_to_zero(self) -> None:
        h = self.make()
        h.put(TM_MIRROR, 0x17)  # BG1+BG2+BG3+OBJ enabled
        h.put(0x001D, 0x01)     # BG1 crystal on subscreen
        h.put(0x0099, 0x02)
        h.put(0x009A, 0x00)
        h.put(COLDATA_R, 0x20)
        h.put(COLDATA_G, 0x40)
        h.put(COLDATA_B, 0x80)
        h.put(BRIGHTNESS, 0x0F)
        self._put16(h, LINK_X, 0x0C80)
        self._put16(h, LINK_Y, 0x1260)
        self._put16(h, CAM_X, 0x0C00)
        self._put16(h, CAM_Y, 0x1200)
        # Seed non-zero collision in Link's column to prove plunge floors it
        h.put(0x7F2000 + 0x0F, 0x01)
        h.put(0x7F3000 + 0x0F, 0x01)

        h.call_jsl("Test_PlungeInit")
        self.assertEqual(h.get(TM_MIRROR), 0x16, "Plunge init must hide BG1 crystal on main screen")
        self.assertEqual(h.get(0x001D), 0x00, "Plunge init must hide BG1 crystal on subscreen")
        self.assertEqual(h.get(PLAYER_LOCK), 0x01)
        self.assertEqual(h.get(SKYD8_FLASH_SAVED), 0x01)
        self.assertEqual(h.get(0x7F2000 + 0x0F), 0x00, "Collision column must be floored")
        self.assertEqual(h.get(0x7F3000 + 0x0F), 0x00)

        h.put(SKYD8_RING_PHASE, 0x04)
        h.put(LINK_FACING, 0x00)
        start_y = self._get16(h, LINK_Y)
        brightness_curve = []
        rumble_sfx_frame = None
        leap_sfx_frame = None
        first_drop_frame = None
        hidden_frame = None
        for t in range(1, 65):
            h.put(SKYD8_RING_TIMER, t)
            h.put(SFX2, 0x00)
            h.call_jsl("Test_PlungeStep")
            if h.get(SFX2) == 0x2D and rumble_sfx_frame is None:
                rumble_sfx_frame = t
            if h.get(SFX2) == 0x20 and leap_sfx_frame is None:
                leap_sfx_frame = t
            cur_y = self._get16(h, LINK_Y)
            if cur_y > start_y and first_drop_frame is None:
                first_drop_frame = t
            if t < 8:
                self.assertEqual(cur_y, start_y, f"Link must stay grounded during rumble t={t}")
            if t == 8:
                self.assertEqual(h.get(LINK_FACING), 0x02, "Link must visibly turn DOWN on drop frame t=8")
            if h.get(LINK_HIDDEN) == 0x0C and hidden_frame is None:
                hidden_frame = t
                self.assertGreaterEqual(cur_y - self._get16(h, CAM_Y), 186)
            brightness_curve.append(h.get(BRIGHTNESS))

        self.assertEqual(rumble_sfx_frame, 1, "Low wind rumble SFX2.2D must trigger at t=1")
        self.assertEqual(leap_sfx_frame, 8, "Leap SFX2.20 must trigger at t=8")
        self.assertEqual(first_drop_frame, 8, "Link must start dropping at exact frame t=8")
        self.assertIsNotNone(hidden_frame, "Link must hide cleanly above bottom status bar during plunge")
        self.assertLess(hidden_frame, 48, "Link must vanish off-bottom before fade-out begins")
        self.assertEqual(h.get(COLDATA_B), 0x9F, "Backdrop must deepen into full ocean blue")
        self.assertEqual(brightness_curve[47], 0x0F, "Brightness starts fade from 15 at t=48")
        self.assertEqual(brightness_curve[62], 0x00, "Brightness must reach exact 0 (not 1) at t=63")
        self.assertEqual(brightness_curve[63], 0x00, "Brightness stays 0 at t=64")

        # Regression: Sanctuary Cloud MUST stay 100% solid & closed across t=0..7 (no premature split!),
        # burst into 12 cumulus puffs ($C8) at exact drop frame t=8, shrink into wisps ($E0), and
        # monotonically evaporate with 0 pieces by t=28.
        intact_tiles = {0xC0, 0xC2, 0xC4, 0xC6, 0xCA, 0xCC}
        burst_tiles = {0xC8, 0xE0}
        for t in range(0, 8):
            self._clear_oam(h)
            self._put16(h, 0x0090, 0x09D0)
            self._put16(h, 0x0092, 0x0A94)
            self._put16(h, 0x0000, 0x0080)
            self._put16(h, 0x0002, 0x0080)
            h.put(SKYD8_RING_TIMER, t)
            h.call_jsl("Test_DrawSanctCloud")
            self.assertEqual(self._get16(h, 0x0000), 0x0080, f"Base screen X $00 must be preserved at t={t}")
            vis = self._visible_oam(h)
            self.assertEqual(len(vis), 12, f"Expected all 12 intact Sanctuary Cloud pieces at t={t}")
            self.assertTrue(all(e[3] in intact_tiles for e in vis), f"Only intact cloud tiles allowed before drop t={t}")
            # Verify all 3 rows stay tightly locked at exact 16px column pitch (zero center crack!)
            for row_idx, expected_y in enumerate((0x80 + 4, 0x80 + 20, 0x80 + 36)):
                row = vis[row_idx * 4 : row_idx * 4 + 4]
                xs = [e[1] for e in row]
                ys = [e[2] for e in row]
                self.assertEqual(ys, [expected_y] * 4, f"Row {row_idx} Y must stay flat at t={t}")
                self.assertEqual(
                    [xs[1] - xs[0], xs[2] - xs[1], xs[3] - xs[2]],
                    [16, 16, 16],
                    f"Premature cloud split detected in row {row_idx} at t={t}: xs={xs}",
                )
            # Whole-cloud shudder offset stays within [-1, +1] (0 at t=0)
            shudder = vis[0][1] - (0x80 - 24)
            if t == 0:
                self.assertEqual(shudder, 0, "t=0 (speech open) must have zero shudder")
            else:
                self.assertIn(shudder, (-1, 0, 1), f"Shudder must stay subtle +/-1px at t={t}")

        prev_count = 12
        saw_wisp = False
        center_gap_t8 = None
        center_gap_t15 = None
        for t in range(8, 30):
            self._clear_oam(h)
            self._put16(h, 0x0090, 0x09D0)
            self._put16(h, 0x0092, 0x0A94)
            self._put16(h, 0x0000, 0x0080)
            self._put16(h, 0x0002, 0x0080)
            h.put(SKYD8_RING_TIMER, t)
            h.call_jsl("Test_DrawSanctCloud")
            vis = self._visible_oam(h)
            self.assertTrue(all(e[3] in burst_tiles for e in vis), f"Only soft puff/wisp tiles allowed during burst t={t}")
            self.assertLessEqual(len(vis), prev_count, f"Cloud puff count must never flicker back up at t={t}")
            prev_count = len(vis)
            if any(e[3] == 0xE0 for e in vis):
                saw_wisp = True
            if t == 8:
                self.assertEqual(len(vis), 12, "All 12 puffs must emit on drop onset t=8")
                self.assertTrue(all(e[3] == 0xC8 for e in vis), "All 12 pieces start as full cumulus puffs ($C8) at t=8")
                # Center gap between mid-left (#5) and mid-right (#6) starts tight (<=14px) right under Link
                center_gap_t8 = vis[6][1] - vis[5][1]
                self.assertLessEqual(center_gap_t8, 14, f"Cloud should open gently at t=8 (got gap={center_gap_t8})")
            if t == 15:
                # Outer puffs still billowing wider apart than at t=8
                left_x = min(e[1] for e in vis)
                right_x = max(e[1] for e in vis)
                center_gap_t15 = right_x - left_x
                self.assertGreater(center_gap_t15, 64, f"Puffs must billow outward smoothly by t=15 (span={center_gap_t15})")
            if t >= 28:
                self.assertEqual(len(vis), 0, f"Sanctuary Cloud must be 100% dissolved by t={t}")
        self.assertTrue(saw_wisp, "Burst puffs must shrink into soft wisps ($E0) before disappearing")

        # Verify boss->ceremony art & palette parity (prevents stale tile/row-swap regressions!)
        gyorg_4bpp = (ROOT / "Sprites" / "Bosses" / "d8_gyorg_obj.4bpp").read_bytes()
        gale_pal = (ROOT / "Sprites" / "Bosses" / "d8_gyorg_obj_gale_sp3.pal").read_bytes()
        top_pc = lorom_pc(self.labels["SkyD8_SanctCloudTop"])
        bot_pc = lorom_pc(self.labels["SkyD8_SanctCloudBot"])
        pal_pc = lorom_pc(self.labels["SkyD8_SanctCloudPal"])
        self.assertEqual(self.rom[pal_pc : pal_pc + 32], gale_pal, "SkyD8_SanctCloudPal must match D8Boss_GalePal")
        for tile_idx in (0, 1, 2, 3, 4, 5, 6, 7, 10, 11, 12, 13):  # $C0..$C7, $CA..$CD ($C8/$C9 is cumulus puff)
            off = tile_idx * 32
            self.assertEqual(
                self.rom[top_pc + off : top_pc + off + 32],
                gyorg_4bpp[(0xC0 + tile_idx) * 32 : (0xC0 + tile_idx + 1) * 32],
                f"SkyD8_SanctCloudTop tile ${0xC0 + tile_idx:02X} must match d8_gyorg_obj.4bpp",
            )
            self.assertEqual(
                self.rom[bot_pc + off : bot_pc + off + 32],
                gyorg_4bpp[(0xD0 + tile_idx) * 32 : (0xD0 + tile_idx + 1) * 32],
                f"SkyD8_SanctCloudBot tile ${0xD0 + tile_idx:02X} must match d8_gyorg_obj.4bpp",
            )

    def test_02_lyra_sea_drop_exit_heals_and_enters_module16_sub04_1f_teardown(self) -> None:
        h = self.make()
        h.put(ROOM_LO, 0x96)
        h.put(ROOM_LO + 1, 0x00)
        h.put(MAX_HP, 0x50)
        h.put(CUR_HP, 0x18)
        h.put(CUR_MAGIC, 0x10)
        h.put(0x7EF372, 0x08)  # pending heart refill counter
        h.put(0x7EF373, 0x10)  # pending magic refill counter
        h.put(0x0200, 0x01)    # ITEMGET $20 HUD-lock (blocks RefillLogic_long!)
        h.put(0x020A, 0x02)    # HUD animation counter
        h.put(0x012A, 0x01)    # CrystalMaiden 3D Polyhedral IRQ thread active
        h.put(0x1F0C, 0x01)    # Polyhedral DMA flag
        h.put(0x1F00, 0x01)    # Polyhedral thread run flag
        h.put(0x003A, 0x01)
        h.put(0x003C, 0x04)
        h.put(0x0372, 0x02)

        h.call_jsl("Test_BossExitDispatch")

        self.assertEqual(h.get(SKYD8_LYRA_DROP_PENDING), 0xA4)
        self.assertEqual(self._get16(h, ROOM_LO), 0x017F)
        self.assertEqual(self._get16(h, 0x7EC140), 0x00A4)
        self.assertEqual(self._get16(h, 0x7EC148), 0x0990)
        self.assertEqual(self._get16(h, 0x7EC14A), 0x08E0)
        self.assertEqual(h.get(CUR_HP), 0x50, "Hearts must refill instantly")
        self.assertEqual(h.get(CUR_MAGIC), 0x80, "Magic must refill instantly")
        self.assertEqual(h.get(0x7EF372), 0x00, "Pending heart refill must clear")
        self.assertEqual(h.get(0x7EF373), 0x00, "Pending magic refill must clear")
        self.assertEqual(h.get(0x0200), 0x00, "ITEMGET $0200 HUD-lock must clear so OW HUD updates")
        self.assertEqual(h.get(0x020A), 0x00, "$020A HUD counter must clear")
        self.assertEqual(h.get(0x012A), 0x00, "Polyhedral IRQ thread $012A must shut down before Module $08")
        self.assertEqual(h.get(0x1F0C), 0x00, "Polyhedral DMA flag $1F0C must clear")
        self.assertEqual(h.get(0x1F00), 0x00, "Polyhedral thread flag $1F00 must clear")
        self.assertEqual(h.get(MUSIC_CMD), 0xF1)
        self.assertEqual(h.get(MUSIC_CUR), 0xF1)
        self.assertEqual(h.get(GAMEMODE), 0x16, "Must enter Module $16")
        self.assertEqual(h.get(NEXT_MODULE), 0x08, "Next module must be $08 OverworldLoad")
        self.assertEqual(h.get(SUBMODULE), 0x04, "Must jump straight to Module16_04_FadeAndEnd")
        self.assertEqual(h.get(SUBSUBMODULE), 0x00)
        self.assertEqual(h.get(BRIGHTNESS), 0x01, "$13=1 completes teardown on very next frame")
        self.assertEqual(h.get(0x003A), 0x00)
        self.assertEqual(h.get(0x003C), 0x00)
        self.assertEqual(h.get(0x0372), 0x00)

    def test_03_module10_open_gate_vanilla_passthrough_and_owa4_intercept(self) -> None:
        h = self.make()
        # 1) Vanilla passthrough when SkyD8_LyraDropPending == 0
        h.put(SKYD8_LYRA_DROP_PENDING, 0x00)
        h.put(INDOORS, 0x00)
        h.put(OW_AREA, 0xA4)
        h.put(GAMEMODE, 0x10)
        h.put(SUBMODULE, 0x00)
        h.put(SPR_STATE + 3, 0x09)
        h.put(0x012A, 0x01)
        h.put(0x0200, 0x01)
        h.call_jsl("Test_Module10OpenCall")
        self.assertEqual(h.get(self.labels["Test_VanillaIrisCount"]), 1)
        self.assertEqual(h.get(SUBMODULE), 0x01, "Vanilla path must advance Module10 sub 0->1")
        self.assertEqual(h.get(SKYD8_ARRIVE_STAGE), 0x00)
        self.assertEqual(h.get(SPR_STATE + 3), 0x09, "Vanilla path must not clear sprites")
        self.assertEqual(h.get(0x012A), 0x01, "Vanilla passthrough must not touch $012A")
        self.assertEqual(h.get(0x0200), 0x01, "Vanilla passthrough must not touch $0200")

        # 2) Vanilla passthrough on wrong area ($A5) even if flag armed
        h.put(SKYD8_LYRA_DROP_PENDING, 0xA4)
        h.put(OW_AREA, 0xA5)
        h.put(SUBMODULE, 0x00)
        h.call_jsl("Test_Module10OpenCall")
        self.assertEqual(h.get(self.labels["Test_VanillaIrisCount"]), 2)
        self.assertEqual(h.get(SKYD8_LYRA_DROP_PENDING), 0xA4)

        # 3) OW $A4 D8 Sky Plunge intercept!
        h.put(OW_AREA, 0xA4)
        h.put(INDOORS, 0x00)
        h.put(GAMEMODE, 0x10)
        h.put(SUBMODULE, 0x00)
        h.put(0x012A, 0x01)    # ensure Polyhedral IRQ thread cleared on OW $A4 entry
        h.put(0x1F0C, 0x01)    # ensure Polyhedral DMA flag cleared
        h.put(0x1F00, 0x01)    # trailing $1ECE35 write after CrystalMaiden_KickOutOfDungeon
        h.put(0x0200, 0x01)    # ensure HUD-lock cleared
        h.put(0x020A, 0x03)
        h.put(0x7EC900 + 0xA4, 0x30)  # !OverworldMusicCache ambiance high nibble -> 0x03
        h.put(0x7F5B00 + 0xA4, 0xF0)  # poison TEXTDECOMP so stale $7F5B00 read would fail!
        h.put(QUEUED_MUSIC, 0x1C)
        # Seed hostile OW $A4 sprites + sentinel SP-4 / SP-6 palettes
        for i in range(16):
            h.put(SPR_STATE + i, 0x09)
        for off in range(0, 32, 2):
            self._put16(h, 0x7EC480 + off, 0x1234)
            self._put16(h, 0x7EC680 + off, 0x1234)
            self._put16(h, 0x7EC4C0 + off, 0x5678)
            self._put16(h, 0x7EC6C0 + off, 0x5678)

        h.call_jsl("Test_Module10OpenCall")

        self.assertEqual(h.get(self.labels["Test_VanillaIrisCount"]), 2, "Must skip IrisSpotlight_open")
        self.assertEqual(h.get(SKYD8_LYRA_DROP_PENDING), 0x00)
        self.assertEqual(h.get(0x012A), 0x00, "Must clear $012A Polyhedral IRQ flag")
        self.assertEqual(h.get(0x1F0C), 0x00, "Must clear $1F0C Polyhedral DMA flag")
        self.assertEqual(h.get(0x1F00), 0x00, "Must clear trailing $1F00 from $1ECE35")
        self.assertEqual(h.get(0x0200), 0x00, "Must clear $0200 HUD-lock")
        self.assertEqual(h.get(0x020A), 0x00, "Must clear $020A HUD anim counter")
        self.assertEqual(h.get(GAMEMODE), 0x09, "Must enter Module $09 directly")
        self.assertEqual(h.get(SUBMODULE), 0x00, "$FF + INC $11 must wrap to sub $00 (skipping sub $0A!)")
        self.assertEqual(h.get(BRIGHTNESS), 0x00, "Must start dark for crisp Stage 1 fade-in")
        self.assertEqual(h.get(SFX1), 0x03, "Must start Lyra Sea OW ambiance")
        self.assertEqual(h.get(MUSIC_CMD), 0x1C, "Must start Lyra Sea OW music")
        self.assertEqual(h.get(LINK_HIDDEN), 0x0C)
        self.assertEqual(h.get(LINK_STATE), 0x00, "Full-body Link state for sky drop")
        self.assertEqual(h.get(LINK_Z_LO), 116)
        self.assertEqual(h.get(PLAYER_LOCK), 0x01)
        self.assertEqual(h.get(IN_CUTSCENE), 0x01)
        self.assertEqual(h.get(SKYD8_ARRIVE_STAGE), 0x01)
        self.assertEqual(h.get(SKYD8_LINK_DROP_Y), 116)
        self.assertEqual(self._get_s16(h, SKYD8_BOAT_OFF_X), -160)
        self.assertEqual(h.get(SKYD8_FARORE_OFF_Y), 160)
        self.assertEqual(h.get(VRAM_INCR), 0x0C)
        self.assertEqual(h.get(LASTSPRSET3), 0x55)
        for i in range(16):
            self.assertEqual(h.get(SPR_STATE + i), 0x00, f"OW sprite slot {i} must be cleared")
        # Farore SP-5 target+live loaded; SP-4 and SP-6 100% untouched!
        self.assertEqual(self._get16(h, 0x7EC6A2), 0x27A5, "Farore SP-5 must be copied live")
        self.assertEqual(self._get16(h, 0x7EC480), 0x1234, "SP-4 target must NEVER be clobbered")
        self.assertEqual(self._get16(h, 0x7EC680), 0x1234, "SP-4 live (water splash!) must NEVER be clobbered")
        self.assertEqual(self._get16(h, 0x7EC4C0), 0x5678, "SP-6 target must NEVER be clobbered")
        self.assertEqual(self._get16(h, 0x7EC6C0), 0x5678, "SP-6 live must NEVER be clobbered")

    def test_04_full_four_stage_ending_choreography_link_drop_boat_left_solo_farore_merge(self) -> None:
        h = self.make()
        # Boot through Module10 gate into OW $A4 Stage 1
        h.put(SKYD8_LYRA_DROP_PENDING, 0xA4)
        h.put(INDOORS, 0x00)
        h.put(OW_AREA, 0xA4)
        h.put(GAMEMODE, 0x10)
        h.put(SUBMODULE, 0x00)
        self._put16(h, LINK_X, 0x08E0)
        self._put16(h, LINK_Y, 0x0990)
        self._put16(h, CAM_X, 0x0868)
        self._put16(h, CAM_Y, 0x0918)
        h.call_jsl("Test_Module10OpenCall")

        # --- Stage 1 (56f): Fade-in + Pre-arm KoRL + Link drop + Splash! ---
        saw_visible_drop = False
        saw_splash_frame = None
        saw_prearm = False
        for f in range(56):
            h.put(FRAME_CTR, f & 0xFF)
            h.call_jsl("KORL_FrameTick")
            # Simulate Stage 1 docked OAM & NMI VRAM upload readiness
            self._clear_oam(h)
            h.call_jsl("KORL_FrameEndDockedOam")
            if h.get(KORL_HAS_ANCHOR) == 1:
                saw_prearm = True
                # Boat MUST stay invisible in Stage 1 while NMI pre-loads $5C00/$5D00
                hull = [e for e in self._visible_oam(h) if e[3] in (0xC0, 0xC2, 0xC4, 0xC6)]
                self.assertEqual(len(hull), 0, f"Empty KoRL hull must stay hidden during Stage 1 f={f}")
                self.assertGreaterEqual(h.get(KORL_DOCK_CLEAR), 2)
                # Simulate NMI completing $5C00/$5D00 empty-hull upload
                h.put(KORL_DOCK_STATE, 0xA2)
                h.put(KORL_DOCK_SHEET, 0x55)
                h.put(KORL_DOCK_UPLOADED, 4)
            if f >= 14 and h.get(SKYD8_LINK_DROP_Y) > 0:
                self.assertEqual(h.get(LINK_HIDDEN), 0x00)
                self.assertEqual(h.get(LINK_STATE), 0x00)
                self.assertEqual(h.get(LINK_Z_LO), h.get(SKYD8_LINK_DROP_Y))
                saw_visible_drop = True
            if h.get(self.labels["Test_SplashCount"]) == 1 and saw_splash_frame is None:
                saw_splash_frame = f
                self.assertEqual(h.get(LINK_STATE), 0x04, "Link must submerge on splash")
                self.assertEqual(h.get(IN_WATER), 0x01)
                self.assertEqual(h.get(LINK_Z_LO), 0x00)
                self.assertEqual(self._get16(h, self.labels["Test_LastSplashX"]), 0x08E0)

        self.assertTrue(saw_prearm, "Stage 1 must pre-arm empty KoRL hull after $0412 >= $10")
        self.assertTrue(saw_visible_drop, "Link must visibly fall from top in Stage 1")
        self.assertEqual(saw_splash_frame, 39, "Link splash must fire cleanly at f=39")
        self.assertEqual(h.get(BRIGHTNESS), 0x0F)
        self.assertEqual(self._get16(h, QUAKE_Y), 0x0000, "Impact quake must be 0 before Stage 2")
        self.assertEqual(h.get(SKYD8_ARRIVE_STAGE), 2, "Must enter Stage 2 after f=55")

        # --- Stage 2 (~70f): KoRL sails from off-screen LEFT + Solo Farore from TOP ---
        boat_xs: list[int] = []
        farore_ys_stage2: list[int] = []
        wake_xs: list[int] = []
        prev_splashes = h.get(self.labels["Test_SplashCount"])
        stage2_frames = 0
        while h.get(SKYD8_ARRIVE_STAGE) == 2 and stage2_frames < 100:
            h.put(FRAME_CTR, (56 + stage2_frames) & 0xFF)
            h.call_jsl("KORL_FrameTick")
            cur_splashes = h.get(self.labels["Test_SplashCount"])
            if cur_splashes > prev_splashes:
                wake_xs.append(self._get16(h, self.labels["Test_LastSplashX"]))
                prev_splashes = cur_splashes
            if h.get(SKYD8_ARRIVE_STAGE) == 2:
                self._clear_oam(h)
                h.call_jsl("KORL_FrameEndDockedOam")
                vis = self._visible_oam(h)
                # Verify empty KoRL hull slides smoothly LEFT -> RIGHT
                hull = [e for e in vis if e[3] in (0xC0, 0xC2, 0xC4, 0xC6) and (e[4] & 0x0F) == 0x07]
                if hull:
                    boat_xs.append(min(e[1] for e in hull))
                # Verify Solo Farore ($E8/$EA, SP-5 $3B) descends in Stage 2 (t >= 22)
                farore_upper = [e for e in vis if e[3] == 0xE8 and e[4] == 0x3B]
                if farore_upper:
                    farore_ys_stage2.append(farore_upper[0][2])
                # Verify ZERO Loomi ($C0 SP-6 $3D) or cloud ($C2 SP-4 $39/$79) sprites!
                bad_loomi = [e for e in vis if e[4] in (0x3D, 0x39, 0x79)]
                self.assertEqual(bad_loomi, [], "Stage 2 must emit SOLO Farore, never Loomi/cloud")
            stage2_frames += 1

        self.assertEqual(h.get(SKYD8_ARRIVE_STAGE), 3, "Stage 2 must transition to Stage 3 on catch")
        self.assertGreater(len(boat_xs), 40, "Empty KoRL hull must render continuously as it sails in")
        self.assertLess(boat_xs[0], 10, f"KoRL must enter from left edge (got first min X={boat_xs[0]})")
        self.assertGreater(boat_xs[-1], 80, f"KoRL must reach center near Link (got last min X={boat_xs[-1]})")
        self.assertEqual(len(wake_xs), 3, "Stage 2 must spawn 3 bow-wake splashes")
        self.assertTrue(wake_xs[0] < wake_xs[1] < wake_xs[2], f"Bow wake X must move left->center: {wake_xs}")
        self.assertGreater(len(farore_ys_stage2), 10, "Solo Farore must enter from TOP during Stage 2")

        # Catch check: Link mounted on KoRL facing RIGHT despite InCutScene == 1!
        self.assertEqual(h.get(KORL_MOUNTED), 1, "Stage 2->3 must mount Link aboard KoRL")
        self.assertEqual(h.get(KORL_UNLOCKED) & 1, 1, "KoRL must be persistently unlocked")
        self.assertEqual(h.get(LINK_FACING), 0x06, "Link + KoRL must face RIGHT")
        h.call_jsl("Test_CallSlotsBusy")
        self.assertEqual(h.get(0x7F5F48), 0, "KORL_SlotsBusy must allow arrival cutscene Stages 3-4")

        # --- Stage 3 (~46f): Mounted KoRL + Solo Farore lands beside boat ---
        farore_ys_stage3: list[int] = []
        saw_sparkles = False
        stage3_frames = 0
        while h.get(SKYD8_ARRIVE_STAGE) == 3 and stage3_frames < 80:
            h.put(FRAME_CTR, (130 + stage3_frames) & 0xFF)
            h.put(SFX3, 0x00)
            h.call_jsl("KORL_FrameTick")
            self._clear_oam(h)
            h.call_jsl("KORL_DrawPlayerOam_Long")
            vis = self._visible_oam(h)
            f_up = [e for e in vis if e[3] == 0xE8 and e[4] == 0x3B]
            if f_up:
                farore_ys_stage3.append(f_up[0][2])
            sp = [e for e in vis if e[3] in (0x8D, 0xB7) and e[4] == 0x3A]
            if sp:
                saw_sparkles = True
            stage3_frames += 1

        self.assertEqual(h.get(SKYD8_ARRIVE_STAGE), 4, "Stage 3 must advance to Stage 4 when Farore lands")
        self.assertEqual(h.get(SFX3), 0x2B, "Farore landing must play SFX3.2B sparkle chime")
        self.assertTrue(saw_sparkles, "Solo Farore descent must emit Page 0 SP-5 sparkle trail")
        self.assertGreater(len(farore_ys_stage3), 30)
        self.assertLess(farore_ys_stage3[0], farore_ys_stage3[-1], "Farore Y must descend smoothly downward")

        # --- Stage 4 (46f): Framed beat -> inward sparkle-merge -> full control release ---
        merge_xs: list[int] = []
        stage4_frames = 0
        while h.get(SKYD8_ARRIVE_STAGE) == 4 and stage4_frames < 80:
            h.put(FRAME_CTR, (180 + stage4_frames) & 0xFF)
            h.call_jsl("KORL_FrameTick")
            if h.get(SKYD8_ARRIVE_STAGE) == 4 and h.get(SKYD8_ARRIVE_TMR) >= 34:
                self._clear_oam(h)
                h.call_jsl("KORL_DrawPlayerOam_Long")
                vis = self._visible_oam(h)
                f_up = [e for e in vis if e[3] == 0xE8 and e[4] == 0x3B]
                if f_up:
                    merge_xs.append(f_up[0][1])
            stage4_frames += 1

        self.assertEqual(h.get(SKYD8_ARRIVE_STAGE), 0, "Stage 4 must finish cleanly to idle (0)")
        self.assertEqual(h.get(SKYD8_LOOMI_DROP_TMR), 0, "Compat QA timer must clear to 0 on release")
        self.assertEqual(h.get(IN_CUTSCENE), 0, "InCutScene must release cleanly")
        self.assertEqual(h.get(PLAYER_LOCK), 0, "Player input $02E4 must unlock cleanly")
        self.assertEqual(h.get(KORL_MOUNTED), 1, "Link must remain sailing KoRL after release")
        self.assertGreater(len(merge_xs), 2)
        self.assertGreater(merge_xs[0], merge_xs[-1], "Stage 4 merge must glide Farore inward toward KoRL")

    def test_05_korl_deep_water_recoil_4d01_stays_mounted_and_shore_hop_4d02_docks(self) -> None:
        h = self.make()
        h.put(INDOORS, 0x00)
        h.put(OW_AREA, 0xA4)
        h.put(GAMEMODE, 0x09)
        h.put(SUBMODULE, 0x00)
        h.put(LINK_STATE, 0x04)
        h.put(IN_WATER, 0x01)
        h.put(LINK_FACING, 0x06)
        self._put16(h, LINK_X, 0x08E0)
        self._put16(h, LINK_Y, 0x0990)
        h.put(KORL_UNLOCKED, 0x01)
        h.call_jsl("KORL_Mount")
        self.assertEqual(h.get(KORL_MOUNTED), 1)

        # Enemy hit knockback recoil ($4D == $01) while still in deep water ($5D == $04): MUST stay mounted!
        h.put(LINK_RECOIL, 0x01)
        h.call_jsl("KORL_FrameTick")
        self.assertEqual(h.get(KORL_MOUNTED), 1, "Deep-water recoil ($4D=$01) must NOT dismount KoRL!")
        self.assertEqual(h.get(KORL_HAS_ANCHOR), 0)

        # Shore/ledge hop ($4D == $02): MUST still cleanly dock at shore!
        h.put(LINK_RECOIL, 0x02)
        h.call_jsl("KORL_FrameTick")
        self.assertEqual(h.get(KORL_MOUNTED), 0, "Shore hop ($4D=$02) must dock KoRL cleanly")
        self.assertEqual(h.get(KORL_HAS_ANCHOR), 1)

    def test_07_arrive_failsafe_abort_on_area_or_module_exit(self) -> None:
        h = self.make()
        h.put(SKYD8_ARRIVE_STAGE, 0x02)
        h.put(SKYD8_LOOMI_DROP_TMR, 0xFF)
        h.put(IN_CUTSCENE, 0x01)
        h.put(PLAYER_LOCK, 0x01)
        h.put(LINK_Z_LO, 0x40)
        h.put(LINK_HIDDEN, 0x0C)
        # Simulate unexpected area change away from OW $A4
        h.put(INDOORS, 0x00)
        h.put(OW_AREA, 0xA5)
        h.put(GAMEMODE, 0x09)
        h.call_jsl("KORL_FrameTick")

        self.assertEqual(h.get(SKYD8_ARRIVE_STAGE), 0x00)
        self.assertEqual(h.get(SKYD8_LOOMI_DROP_TMR), 0x00)
        self.assertEqual(h.get(IN_CUTSCENE), 0x00)
        self.assertEqual(h.get(PLAYER_LOCK), 0x00)
        self.assertEqual(h.get(LINK_Z_LO), 0x00)
        self.assertEqual(h.get(LINK_HIDDEN), 0x00)

    def test_06_bank4d_resident_fastrom_small32_bit_exact_and_faster_than_master(self) -> None:
        """Compare optimized Bank $4D resident kernel against pre-FastROM baseline (9ef125a1b) in LakeSnes:
        100% bit-exact outputs + measurable master-cycle speedup on OW $A4 Small 32x32!
        """
        master_asm = subprocess.check_output(
            ["git", "show", "9ef125a1b:Overworld/special_overworld_resident.asm"],
            cwd=str(ROOT),
            text=True,
        )
        new_asm = (ROOT / "Overworld" / "special_overworld_resident.asm").read_text(encoding="utf-8")

        def build_res_rom(src_text: str) -> tuple[bytes, dict[str, int]]:
            asar = find_asar()
            vals = ResKernel.constants(192)
            vals["ENABLE_SKY_OVERWORLD_ROUTE"] = 1
            vals["LYRA_CURRENT_RESIDENT_OVERLAY_DIRECTORY"] = 0x4E9000
            with tempfile.TemporaryDirectory(prefix="oos-res-cmp-") as td:
                p = Path(td)
                rom_path = p / "res.sfc"
                asm_path = p / "res.asm"
                sym_path = p / "res.sym"
                mod_path = p / "special_overworld_resident.asm"
                sem_path = p / "special_overworld_semantic.asm"
                mod_path.write_text(src_text, encoding="utf-8")
                sem_path.write_text("; stub semantic\n", encoding="utf-8")
                rom = bytearray(ResKernel.source_fixture())

                # Populate synthetic parent & area_size tables + resident directory at $4E8000
                # Area $A4: Small 32x32 (size=0), parent=$A4, 2 remap rows (tile 0x0045 -> row 1)
                # Area $A5: Small 32x32 (size=0), parent=$A5, 0 remap rows (untouched native)
                # Area $80: Large 64x64 (size=1), parent=$80, 1 remap row on quadrant $89 (tile 0x0012 -> row 1)
                def put_bytes(snes: int, data: bytes) -> None:
                    pc = lorom_pc(snes)
                    rom[pc : pc + len(data)] = data

                put_bytes(vals["LYRA_CURRENT_TABLE_parent"] + 0xA4, bytes([0xA4]))
                put_bytes(vals["LYRA_CURRENT_TABLE_area_size"] + 0xA4, bytes([0x00]))
                put_bytes(vals["LYRA_CURRENT_TABLE_parent"] + 0xA5, bytes([0xA5]))
                put_bytes(vals["LYRA_CURRENT_TABLE_area_size"] + 0xA5, bytes([0x00]))
                put_bytes(vals["LYRA_CURRENT_TABLE_parent"] + 0x80, bytes([0x80]))
                put_bytes(vals["LYRA_CURRENT_TABLE_area_size"] + 0x80, bytes([0x01]))

                # Directory at $4E8000: 8B/page for $80..$BF
                # Page $A4 (idx 0x24 -> off 0x120): index=$4EA000, words=$4EB000, area=$A4, rowCount=2
                put_bytes(0x4E8000 + (0xA4 - 0x80) * 8, bytes([0x00, 0xA0, 0x4E, 0x00, 0xB0, 0x4E, 0xA4, 0x02]))
                # Index $4EA000: Tile16=0x0045 -> block=0x45>>5=2 -> block_id=1; row=0x45&0x1F=5 -> row_id=1
                put_bytes(0x4EA000 + 2, bytes([1]))
                put_bytes(0x4EA000 + 0x80 + 5, bytes([1]))
                # Words $4EB000 row 1 (offset 8): TL=$1122, TR=$3344, BL=$5566, BR=$7788
                put_bytes(0x4EB000 + 8, bytes([0x22, 0x11, 0x44, 0x33, 0x66, 0x55, 0x88, 0x77]))

                # Page $89 (BR quadrant of Large $80): index=$4EA400, words=$4EB100, area=$89, rowCount=1
                put_bytes(0x4E8000 + (0x89 - 0x80) * 8, bytes([0x00, 0xA4, 0x4E, 0x00, 0xB1, 0x4E, 0x89, 0x01]))
                put_bytes(0x4EA400 + 0, bytes([1]))
                put_bytes(0x4EA400 + 0x80 + 0x12, bytes([1]))
                put_bytes(0x4EB100 + 8, bytes([0xAA, 0xBB, 0xCC, 0xDD, 0xEE, 0xFF, 0x12, 0x34]))

                # Native $3D8000 fallback words for Tile16=0x0045 and 0x0046
                put_bytes(0x3D8000 + 0x0045 * 8, bytes([0x01, 0x02, 0x03, 0x04, 0x05, 0x06, 0x07, 0x08]))
                put_bytes(0x3D8000 + 0x0046 * 8, bytes([0x11, 0x12, 0x13, 0x14, 0x15, 0x16, 0x17, 0x18]))
                put_bytes(0x3D8000 + 0x0012 * 8, bytes([0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28]))

                rom_path.write_bytes(rom)
                header = "lorom\n" + "".join(f"!{k} = ${v:X}\n" for k, v in vals.items())
                harness = """
org $308000
Test_RunFull0:
  REP #$30
  PHB : LDA.w #$003D : SEP #$20 : PHA : PLB : REP #$20
  LDA.w #$2000 : STA.b $04
  LDA.w #$007E : STA.b $06
  JSL Lyra_ResidentFull0
  PLB
  RTL
"""
                asm_path.write_text(header + f'incsrc "{mod_path}"\n' + harness, encoding="utf-8")
                res = subprocess.run(
                    [asar, "--no-title-check", "--fix-checksum=off",
                     "--symbols=wla", f"--symbols-path={sym_path}", str(asm_path), str(rom_path)],
                    capture_output=True, text=True,
                )
                self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
                lbls: dict[str, int] = {}
                for line in sym_path.read_text(encoding="utf-8").splitlines():
                    parts = line.strip().split()
                    if len(parts) == 2 and ":" in parts[0]:
                        b, o = parts[0].split(":")
                        lbls[parts[1]] = (int(b, 16) << 16) | int(o, 16)
                return rom_path.read_bytes(), lbls

        rom_old, lbl_old = build_res_rom(master_asm)
        rom_new, lbl_new = build_res_rom(new_asm)

        def probe(rom_bytes: bytes, lbls: dict[str, int], area: int, tile16: int,
                  buf84: int = 0x0410, buf86: int = 0x0000, ptr02: int = 0x0002) -> tuple[int, int, int]:
            h = MidframeDmaHarness(rom_bytes, lbls)
            try:
                self._put16(h, 0x008A, area)
                self._put16(h, 0x0084, buf84)
                self._put16(h, 0x0086, buf86)
                self._put16(h, 0x0002, ptr02)
                self._put16(h, 0x0000, 0xCAFE)
                entry = h.addr("Test_RunFull0")
                sp = h.cpu.sp
                h.ram[sp] = 0x00
                h.ram[sp - 1] = 0x6F
                h.ram[sp - 2] = 0xFF
                h.cpu.sp = sp - 3
                h.cpu.k = (entry >> 16) & 0xFF
                h.cpu.pc = entry & 0xFFFF
                h.cpu.db = 0x7E
                h.cpu.dp = 0
                h.cpu.mf = False
                h.cpu.xf = False
                h.cpu.a = 0
                h.cpu.x = 0x0010
                h.cpu.y = (tile16 * 8) & 0xFFFF
                opcodes = 0
                fast_bank_ops = 0
                for _ in range(20000):
                    pc = (h.cpu.k << 16) | h.cpu.pc
                    if pc == 0x007000:
                        break
                    if (pc >> 16) == 0xCD:
                        fast_bank_ops += 1
                    h.lib.cpu_runOpcode(h.p)
                    opcodes += 1
                else:
                    raise AssertionError("Instruction ceiling in Test_RunFull0")
                stored = self._get16(h, 0x7F2000 + 0x0010)
                self.assertEqual(self._get16(h, 0x0000), 0xCAFE, "$00 scratch must be preserved")
                self.assertEqual(self._get16(h, 0x0002), ptr02, "$02 scratch must be preserved")
                return stored, opcodes, fast_bank_ops
            finally:
                h.close()

        # 1) OW $A4 Small 32x32 HIT (tile 0x0045 -> $1122)
        v_old, ops_old_hit, fast_old_hit = probe(rom_old, lbl_old, 0xA4, 0x0045)
        v_new, ops_new_hit, fast_new_hit = probe(rom_new, lbl_new, 0xA4, 0x0045)
        self.assertEqual(v_old, 0x1122)
        self.assertEqual(v_new, v_old, "Small 32x32 HIT must be bit-exact")
        self.assertEqual(fast_old_hit, 0)
        self.assertGreater(fast_new_hit, 30, "Optimized kernel must execute in FastROM bank $CD")
        self.assertLess(ops_new_hit, ops_old_hit, f"Small 32x32 HIT must execute fewer ops ({ops_new_hit} vs {ops_old_hit})")

        # 2) OW $A4 Small 32x32 MISS (tile 0x0046 -> native $1211)
        v_old, ops_old_miss, _ = probe(rom_old, lbl_old, 0xA4, 0x0046)
        v_new, ops_new_miss, fast_new_miss = probe(rom_new, lbl_new, 0xA4, 0x0046)
        self.assertEqual(v_old, 0x1211)
        self.assertEqual(v_new, v_old, "Small 32x32 MISS must be bit-exact")
        self.assertGreater(fast_new_miss, 20)
        self.assertLess(ops_new_miss, ops_old_miss, f"Small 32x32 MISS must execute fewer ops ({ops_new_miss} vs {ops_old_miss})")

        # 3) OW $A5 Small 32x32 untouched native (rowCount == 0 -> native $1211)
        v_old, ops_old_empty, _ = probe(rom_old, lbl_old, 0xA5, 0x0046)
        v_new, ops_new_empty, _ = probe(rom_new, lbl_new, 0xA5, 0x0046)
        self.assertEqual(v_new, v_old, "Small 32x32 rowCount==0 must be bit-exact")
        self.assertLess(ops_new_empty, ops_old_empty, f"Small 32x32 empty must execute fewer ops ({ops_new_empty} vs {ops_old_empty})")

        # 4) Large 64x64 ($80, BR quadrant $89: offset $1040 -> buf84=$1450) HIT ($BBAA)
        v_old, ops_old_lg, _ = probe(rom_old, lbl_old, 0x80, 0x0012, buf84=0x1450, buf86=0x0000, ptr02=0x0002)
        v_new, ops_new_lg, fast_new_lg = probe(rom_new, lbl_new, 0x80, 0x0012, buf84=0x1450, buf86=0x0000, ptr02=0x0002)
        self.assertEqual(v_old, 0xBBAA)
        self.assertEqual(v_new, v_old, "Large 64x64 multi-quadrant HIT must be bit-exact")
        self.assertGreater(fast_new_lg, 50)
        self.assertLess(ops_new_lg, ops_old_lg, f"Large 64x64 HIT must execute fewer ops ({ops_new_lg} vs {ops_old_lg})")

        # 5) Normal LW area ($00) fast bypass
        v_old, _, _ = probe(rom_old, lbl_old, 0x00, 0x0045)
        v_new, _, _ = probe(rom_new, lbl_new, 0x00, 0x0045)
        self.assertEqual(v_old, 0x0201)
        self.assertEqual(v_new, v_old, "LW fast bypass must be bit-exact")

    def test_08_compiled_rom_clears_hud_lock_and_polyhedral_irq_and_uses_music_cache(self) -> None:
        rom_env = os.environ.get("OOS_SKY_AWARD_ROM")
        if not rom_env:
            self.skipTest("Set OOS_SKY_AWARD_ROM to verify compiled ROM opcodes")
        rom_path = Path(rom_env)
        sym_path = rom_path.with_suffix(".sym")
        if not rom_path.exists() or not sym_path.exists():
            self.skipTest(f"Missing ROM or sym alongside {rom_path}")
        rom = rom_path.read_bytes()
        sym = sym_path.read_text()

        def sym_slice(name: str, length: int = 0xA0) -> bytes:
            m = re.search(rf"([0-9A-Fa-f]{{2}}):([0-9A-Fa-f]{{4}})\s+.*{re.escape(name)}\b", sym)
            self.assertIsNotNone(m, f"Symbol {name} not found in {sym_path}")
            bank, addr = int(m.group(1), 16), int(m.group(2), 16)
            pc = lorom_pc((bank << 16) | addr)
            return rom[pc : pc + length]

        exit_bytes = sym_slice("SkyD8_LyraSeaDropExit", 0x90)
        gate_bytes = sym_slice("SkyD8_Module10OpenGate", 0xA0)

        # SkyD8_LyraSeaDropExit clears refill counters, HUD-lock ($0200/$020A), and Polyhedral IRQ ($012A/$1F0C/$1F00 + $4200/$4211)
        for label, seq in (
            ("STA.l $7EF372 + STA.l $7EF373", bytes([0xA9, 0x00, 0x8F, 0x72, 0xF3, 0x7E, 0x8F, 0x73, 0xF3, 0x7E])),
            ("STZ.w $0200 : STZ.w $020A", bytes([0x9C, 0x00, 0x02, 0x9C, 0x0A, 0x02])),
            ("STZ.w $012A : STZ.w $1F0C : STZ.w $1F00", bytes([0x9C, 0x2A, 0x01, 0x9C, 0x0C, 0x1F, 0x9C, 0x00, 0x1F])),
            ("LDA #$81 : STA $4200 : LDA $4211", bytes([0xA9, 0x81, 0x8D, 0x00, 0x42, 0xAD, 0x11, 0x42])),
        ):
            self.assertIn(seq, exit_bytes, f"SkyD8_LyraSeaDropExit missing {label}")
        self.assertLess(
            exit_bytes.index(bytes([0x9C, 0x2A, 0x01])),
            exit_bytes.index(bytes([0xA9, 0x81, 0x8D, 0x00, 0x42])),
            "$012A must clear BEFORE NMITIMEN=$81 to avoid NMI re-arming V-IRQ",
        )

        # SkyD8_Module10OpenGate clears Polyhedral/HUD locks AND reads !OverworldMusicCache ($7EC900, never $7F5B00)
        for label, seq in (
            ("STZ.w $012A : STZ.w $1F0C : STZ.w $1F00", bytes([0x9C, 0x2A, 0x01, 0x9C, 0x0C, 0x1F, 0x9C, 0x00, 0x1F])),
            ("STZ.w $0200 : STZ.w $020A", bytes([0x9C, 0x00, 0x02, 0x9C, 0x0A, 0x02])),
            ("LDA #$81 : STA $4200 : LDA $4211", bytes([0xA9, 0x81, 0x8D, 0x00, 0x42, 0xAD, 0x11, 0x42])),
            ("LDA.l $7EC900, X", bytes([0xBF, 0x00, 0xC9, 0x7E])),
        ):
            self.assertIn(seq, gate_bytes, f"SkyD8_Module10OpenGate missing {label}")
        self.assertNotIn(
            bytes([0xBF, 0x00, 0x5B, 0x7F]),
            gate_bytes,
            "SkyD8_Module10OpenGate must NEVER read stale $7F5B00 (TEXTDECOMP)",
        )


if __name__ == "__main__":
    unittest.main()

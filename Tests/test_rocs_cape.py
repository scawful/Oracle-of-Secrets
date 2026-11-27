#!/usr/bin/env python3
"""Compiled 65816 LakeSNES tests for real Roc's Cape ($7EF34D == 2)."""
from __future__ import annotations

import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parent
ROOT = TESTS_DIR.parent
for p in (TESTS_DIR, ROOT / "Scripts/Generate"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from _lakesnes_cache import find_lakesnes, load_lakesnes_lib  # noqa: E402
from d4_compiled_fight_check import Cpu, Fixture  # noqa: E402

ROCS_TIMER = 0x7FF3FA
ROCS_TICK = 0x7FF3FB
ROCS_STATE = 0x7FF3FC
ROCS_DIR = 0x7FF3FD
ROCS_FRAME = 0x7FF3FE
ROCS_UPDRAFT_TMR = 0x7FF3FF

FEATHER_MARKER = 0x7FF3F4
FEATHER_TIMER = 0x7FF3F6
FEATHER_FRAME = 0x7FF3F7
FEATHER_DIR = 0x7FF3F8
FEATHER_ACTIVE = 0x7FF3F9
FLIP_ROLL_TAG = 0x7FF3BB

STUB_RESET_SWIM = 0x07983A
STUB_FINAL_ADJ = 0x0DAA18
STUB_VANILLA_DMA = 0x008A12
STUB_AUX_DMA = 0x008A5C


def _assemble(folder: Path) -> tuple[bytes, dict[str, int]]:
    image = bytearray(0x400000)
    # Seed LinkOAM_ElfBufferOffsetPointers ($0DA114 -> PC 0x06A114) pointing to $0DA000 -> offset $00
    image[0x06A114:0x06A116] = bytes([0x00, 0xA0])
    image[0x06A136:0x06A138] = bytes([0x00, 0xA0])
    image[0x06A000] = 0x20  # Head slot at $0820, Body slot at $0824
    # Stub returns at $07983A, $0DAA18, $008A12, $008A5C
    for pc in (0x03983A, 0x06AA18, 0x000A12, 0x000A5C):
        image[pc] = 0x6B  # RTL
    # Seed $008A0C hook region so jump_feather.asm asserts pass
    image[0x000A0C:0x000A12] = bytes.fromhex("A000418C1621")
    # Seed $0DA94B & $07AFF8 hooks
    image[0x06A94B:0x06A94F] = bytes.fromhex("C230A672")
    image[0x03AFF8:0x03AFFC] = bytes.fromhex("A9288D0303")[:4]
    # Note $07AFF8 in jump_feather.asm checks what bytes? Let's just stub jump_feather constants cleanly!
    # Wait: assemble rocs_cape.asm directly plus minimal jump_feather / test harness if jump_feather has many vanilla asserts!
    rom_path = folder / "rocs_cape.sfc"
    rom_path.write_bytes(image)
    asm = folder / "rocs_cape_test.asm"
    asm.write_text(f"""lorom
!DISABLE_ITEMS = 0
!DISABLE_MENU = 0
!DISABLE_SPRITES = 1
!FeatherJumpSpeed = $18
KORL_Mounted = $7FF3D4
!FlipRoll_UploadedTag = $7FF3BB
!FEATHER_FLIP_WRAM_DEFINED = 1
FeatherFlip_Marker = $7FF3F4
FeatherFlip_Timer = $7FF3F6
FeatherFlip_Frame = $7FF3F7
FeatherFlip_Dir = $7FF3F8
FeatherFlip_Active = $7FF3F9

RocsCape_Timer = $7FF3FA
RocsCape_Tick = $7FF3FB
RocsCape_State = $7FF3FC
RocsCape_Dir = $7FF3FD
RocsCape_Frame = $7FF3FE
RocsCape_UpdraftTmr = $7FF3FF

ItemBindingAction = $7FF5C1
ItemBindingButton = $7FF5C2
HudChrCache = $7EC87A
NmiArbiter_ForceSpend = $008000

; Minimal stubs for FeatherFlip / TapRoll / Link_ResetSwimmingState / OAM_AllocateFromRegionA & B
org $008000 : RTL
org $07983A : RTL
org $0DBA80
  JML Test_StubRegionA
org $0DBA84
  JML Test_StubRegionB
org $5F8000
Test_StubRegionA:
  REP #$20
  LDA.w #$0810 : STA.b $90
  LDA.w #$0A24 : STA.b $92
  SEP #$20
  RTL
Test_StubRegionB:
  REP #$20
  LDA.w #$0830 : STA.b $90
  LDA.w #$0A2C : STA.b $92
  SEP #$20
  RTL
TapRoll_IsActive: CLC : RTL
TapRoll_LinkDmaPrefix:
  LDA.b #$FF : STA.l !FlipRoll_UploadedTag
  JML $008A12
MmDekuCast_BankEnd:

incsrc "{(ROOT / 'Items/rocs_cape.asm').as_posix()}"

; Test driver wrapper simulating LinkItem_JumpFeather + FeatherFlip integration
org $5FC000
Test_JumpFeatherWithCape:
  JSL RocsCape_OnTakeoff
  LDA.b #$02 : STA.b $5D : STA.b $4D
  LDA.b #$20 : STA.b $46
  LDA.b #$24 : STA.b $29 : STA.b $02C7
  LDA.b #$03 : STA.w $02C6
  LDA.b #$1D : STA.l FeatherFlip_Timer
  LDA.b #$01 : STA.l FeatherFlip_Active
  RTL

Test_FrameTickWithFlip:
  LDA.l FeatherFlip_Timer : BEQ +
    DEC A : STA.l FeatherFlip_Timer : BNE +
      LDA.b #$00 : STA.l FeatherFlip_Active
  +
  JSL RocsCape_FrameTick
  RTL

Test_DrawPoseOuter:
  JSL Test_DrawPoseInner
  RTL

Test_DrawPoseInner:
  JSL RocsCape_DrawPose
  RTL
""", encoding="utf-8")

    res = subprocess.run(
        ["asar", "--no-title-check", "--fix-checksum=off", "--symbols=wla",
         f"-I{ROOT}", str(asm), str(rom_path)],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
    )
    assert res.returncode == 0, f"asar failed:\n{res.stdout}\n{res.stderr}"
    labels = {
        m[3]: int(m[1] + m[2], 16)
        for m in re.finditer(r"(?m)^([\da-fA-F]{2}):([\da-fA-F]{4}) (\S+)$", rom_path.with_suffix(".sym").read_text())
    }
    return rom_path.read_bytes(), labels


class CapeFixture(Fixture):
    def __init__(self, lib, rom: bytes, labels: dict[str, int]):
        super().__init__(lib, rom, labels)
        self.hw_regs = {0x2115: 0, 0x2116: 0, 0x2117: 0, 0x4302: 0, 0x4303: 0, 0x4304: 0x7E, 0x4305: 0, 0x4306: 0}
        self.vram = bytearray(0x10000)
        self.dma_transfers: list[tuple[int, int, int, bytes]] = []
        self.restored_native = False

    def write(self, a: int, v: int):
        bank = a >> 16
        lo = a & 0xFFFF
        if (bank & 0x7F) < 0x40 and lo in (0x2115, 0x2116, 0x2117, 0x4302, 0x4303, 0x4304, 0x4305, 0x4306, 0x420B):
            if lo == 0x420B and (v & 0x01):
                vw = self.hw_regs[0x2116] | (self.hw_regs[0x2117] << 8)
                src = (self.hw_regs[0x4304] << 16) | self.hw_regs[0x4302] | (self.hw_regs[0x4303] << 8)
                ln = (self.hw_regs[0x4305] | (self.hw_regs[0x4306] << 8)) or 0x10000
                payload = bytes(self.read(src + i) for i in range(ln))
                self.vram[(vw * 2) & 0xFFFF:((vw * 2) & 0xFFFF) + ln] = payload
                self.dma_transfers.append((vw, src, ln, payload))
            else:
                self.hw_regs[lo] = v & 0xFF
            return
        super().write(a, v)

    def run_jsl(self, label: str, db: int = 0x07, a: int = 0, x: int = 0, y: int = 0, mf: bool = True, xf: bool = True, limit: int = 60000):
        c = self.cpu
        c.mf = mf; c.xf = xf
        c.a = a; c.x = x; c.y = y
        c.db = db; c.dp = 0
        entry = self.labels[label]
        c.k, c.pc = entry >> 16, entry & 0xFFFF
        sp = c.sp
        self.put(sp, c.k); self.put(sp - 1, 0x6F); self.put(sp - 2, 0xFF)
        c.sp -= 3
        sentinel = (entry & 0xFF0000) | 0x7000
        for _ in range(limit):
            pc = (c.k << 16) | c.pc
            if pc == sentinel:
                assert c.sp == sp
                return
            self.lib.cpu_runOpcode(self.p)
        raise AssertionError(f"{label} timeout at {pc:#08x}")

    def run_nmi_prefix(self) -> None:
        self.dma_transfers.clear()
        self.restored_native = False
        c = self.cpu
        c.mf = True; c.xf = False
        c.db = 0x00; c.dp = 0
        entry = self.labels["RocsCape_LinkDmaPrefix"]
        c.k, c.pc = entry >> 16, entry & 0xFFFF
        for _ in range(60000):
            pc = (c.k << 16) | c.pc
            if pc == STUB_VANILLA_DMA:
                self.restored_native = True
                return
            if pc == STUB_AUX_DMA:
                return
            self.lib.cpu_runOpcode(self.p)
        raise AssertionError("RocsCape_LinkDmaPrefix timeout")

    def setup_link(self, facing: int = 6, mask: int = 0x00):
        self.put(0x10, 0x07); self.put(0x11, 0x00); self.put(0x6C, 0x00)
        self.put(0x2F, facing); self.put(0x02B2, mask)
        self.word(0x22, 0x0100); self.word(0x20, 0x0100)
        self.word(0xE2, 0x0080); self.word(0xE8, 0x0080)
        self.put(0x7EF34D, 0x02)  # Roc's Cape Level 2 owned!
        self.put(FLIP_ROLL_TAG, 0xFF)
        self.put(0x02E0, 0x00); self.put(KORL_Mounted := 0x7FF3D4, 0x00)
        self.put(0x55, 0x00); self.put(0x0FFC, 0x00); self.put(0x02E4, 0x00)
        self.put(0x0372, 0x00)
        self.put(0x7FF5C1, 0x00); self.put(0x7FF5C2, 0x00)

    def signed8(self, a: int) -> int:
        v = self.get(a)
        return v - 256 if v >= 128 else v

    def step_recoil(self):
        if self.get(0x5D) != 2:
            return
        z = self.signed8(0x24)
        vz = self.signed8(0x29)
        if vz < 0 and z <= 0:
            self.put(0x24, 0xFF); self.put(0x25, 0xFF); self.put(0x29, 0xFF)
        else:
            self.put(0x29, (vz - 2) & 0xFF)
        t = (self.get(0x46) - 1) & 0xFF
        self.put(0x46, t)
        if t == 0:
            self.put(0x46, 1)
            if self.signed8(0x24) <= 1 and self.signed8(0x29) < 0:
                self.put(0x5D, 0); self.put(0x4D, 0); self.put(0x46, 0)
                self.put(0x24, 0); self.put(0x25, 0)
                return
        for vel_a, sub_a, pos_a in ((0x27, 0x2A, 0x20), (0x28, 0x2B, 0x22), (0x29, 0x2C, 0x24)):
            v = self.signed8(vel_a)
            raw = self.get(sub_a) + v * 16
            carry = raw >> 8
            self.put(sub_a, raw & 0xFF)
            pos = (self.get(pos_a) | (self.get(pos_a + 1) << 8)) + carry
            self.word(pos_a, pos & 0xFFFF)


class TestRocsCape(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = tempfile.TemporaryDirectory()
        cls.lib = load_lakesnes_lib(lakesnes=find_lakesnes(), root=ROOT, cpu_cls=Cpu)
        cls.rom, cls.labels = _assemble(Path(cls.tmp.name))

    @classmethod
    def tearDownClass(cls) -> None:
        cls.tmp.cleanup()

    def make_fx(self) -> CapeFixture:
        fx = CapeFixture(self.lib, self.rom, self.labels)
        self.addCleanup(fx.close)
        return fx

    def test_tap_stays_feather_flip_hold_enters_34f_medium_glide(self) -> None:
        # 1. Tap Y (released before apex) -> 0 glide, FeatherFlip runs uninterrupted
        fx = self.make_fx()
        fx.setup_link(facing=6)
        fx.put(0xF0, 0x40)
        fx.run_jsl("Test_JumpFeatherWithCape")
        fx.put(0xF0, 0x00)
        for _ in range(15):
            fx.run_jsl("Test_FrameTickWithFlip")
            fx.step_recoil()
            self.assertEqual(fx.get(ROCS_STATE) & 0x02, 0)
            self.assertEqual(fx.get(ROCS_TIMER), 0)

        # 2. Hold Y past apex -> engages 34f medium glide, cancels FeatherFlip, cycles frames
        fx2 = self.make_fx()
        fx2.setup_link(facing=6)
        fx2.put(0xF0, 0x40)
        fx2.run_jsl("Test_JumpFeatherWithCape")
        glide_ticks = 0
        seen_frames = set()
        for _ in range(90):
            fx2.put(0xF0, 0x40)
            fx2.run_jsl("Test_FrameTickWithFlip")
            if fx2.get(ROCS_STATE) & 0x02:
                glide_ticks += 1
                self.assertEqual(fx2.get(FEATHER_ACTIVE), 0)
                seen_frames.add(fx2.get(ROCS_FRAME))
            fx2.step_recoil()
            if fx2.get(0x5D) == 0:
                break
        self.assertEqual(glide_ticks, 34, f"Expected 34 tick iterations of 34f glide, got {glide_ticks}")
        self.assertGreaterEqual(len(seen_frames), 4, f"Expected unfurl+cruise+taper frames, got {seen_frames}")
        dx = (fx2.get(0x22) | (fx2.get(0x23) << 8)) - 0x0100
        self.assertGreaterEqual(dx, 50)
        self.assertLessEqual(dx, 92)

    def test_dash_takeoff_and_deku_flower_updraft_extend_to_52f(self) -> None:
        fx = self.make_fx()
        fx.setup_link(facing=6)
        fx.put(0x0372, 0x01)  # Dash state active at takeoff
        fx.put(0xF0, 0x40)
        fx.run_jsl("Test_JumpFeatherWithCape")
        self.assertEqual(fx.get(ROCS_STATE) & 0x09, 0x09)
        fx.put(0x24, 0x10); fx.put(0x29, 0x02)
        fx.run_jsl("RocsCape_FrameTick")
        self.assertEqual(fx.get(ROCS_STATE) & 0x02, 0x02)
        self.assertEqual(fx.get(ROCS_TIMER), 52)
        self.assertEqual(fx.signed8(0x28), 0x1C)

        # Normal glide + Deku Flower updraft boosts timer to 52f & sets $29=$04 with cooldown $18
        fx2 = self.make_fx()
        fx2.setup_link(facing=6)
        fx2.put(0xF0, 0x40)
        fx2.run_jsl("Test_JumpFeatherWithCape")
        fx2.put(0x24, 0x10); fx2.put(0x29, 0x02)
        fx2.run_jsl("RocsCape_FrameTick")
        self.assertEqual(fx2.get(ROCS_TIMER), 34)
        fx2.run_jsl("RocsCape_TryDekuFlowerUpdraft")
        self.assertEqual(fx2.get(ROCS_TIMER), 52)
        self.assertEqual(fx2.get(0x29), 0x04)
        self.assertEqual(fx2.get(ROCS_UPDRAFT_TMR), 0x18)

    def test_x_button_hold_fierce_deity_gbc_mc_nmi_streaming_and_restore(self) -> None:
        mc_bin = (ROOT / "Data/graphics/link/cape_glide_mc.4bpp").read_bytes()
        fd_bin = (ROOT / "Data/graphics/link/cape_glide_fd.4bpp").read_bytes()
        gbc_bin = (ROOT / "Data/graphics/link/cape_glide_gbc.4bpp").read_bytes()

        cases = [
            (0x00, 0x10, 0x40, mc_bin, 2),   # Human MC -> $40+frame
            (0x0D, 0x7D, 0x50, fd_bin, 7),   # Fierce Deity on X -> $50+frame
            (0x06, 0x3B, 0x60, gbc_bin, 12), # Eon Abyss GBC -> $60+frame
        ]
        for mask, bc_val, tag_base, sheet, frame_idx in cases:
            with self.subTest(mask=hex(mask)):
                fx = self.make_fx()
                fx.setup_link(facing=6, mask=mask)
                fx.put(0xBC, bc_val)
                fx.put(0x7FF5C1, 0x11); fx.put(0x7FF5C2, 0x02)  # X-bound Feather
                fx.put(0xF2, 0x40)
                fx.run_jsl("Test_JumpFeatherWithCape")
                self.assertEqual(fx.get(ROCS_STATE) & 0x10, 0x10)
                fx.put(0x5D, 0x02); fx.put(0x4D, 0x02)
                fx.put(0x24, 0x10); fx.put(0x29, 0x02)
                fx.run_jsl("RocsCape_FrameTick")
                fx.put(ROCS_FRAME, frame_idx)

                fx.run_nmi_prefix()
                self.assertEqual(fx.get(FLIP_ROLL_TAG), tag_base | frame_idx)
                self.assertEqual([(t[0], t[2]) for t in fx.dma_transfers], [(0x4000, 128), (0x4100, 128)])
                self.assertEqual(fx.dma_transfers[0][3] + fx.dma_transfers[1][3], sheet[frame_idx * 256:(frame_idx + 1) * 256])

                # Repeat same frame -> 0 DMA cache hit
                fx.run_nmi_prefix()
                self.assertEqual(fx.dma_transfers, [])

                # Release X -> early cancel blocks reglide and NMI restores native Link DMA
                fx.put(0xF2, 0x00)
                fx.run_jsl("RocsCape_FrameTick")
                self.assertEqual(fx.get(ROCS_STATE), 0x04)
                fx.put(0xF2, 0x40)
                fx.run_jsl("RocsCape_FrameTick")
                self.assertEqual(fx.get(ROCS_STATE), 0x04)  # no reglide!
                fx.run_nmi_prefix()
                self.assertTrue(fx.restored_native)
                self.assertEqual(fx.get(FLIP_ROLL_TAG), 0xFF)

    def test_hud_icon_2bpp_nmi_upload_to_7200_and_l1_restore(self) -> None:
        icon_bin = (ROOT / "Data/graphics/items/rocs_cape.2bpp").read_bytes()
        l1_bin = bytes.fromhex(
            "fffffffffffffffe fefffcfffdfef9fe"
            "ffffffdfff1fff1f ff1fff1f3fff3fff"
            "fafdfafdfafdfafd fff9fffdfffdfffd"
            "3fff3fff7fffffff ffffffffffffffff"
        )
        fx = self.make_fx()
        fx.put(0x7EC87A, 0x00)  # HudChrCache = 0

        # Level 1 Feather ($7EF34D = 1) with bit 3 clear -> 0 DMA transfers, preserves A/X/Y
        fx.put(0x7EF34D, 0x01)
        fx.run_jsl("RocsCape_HudIconNmiUpload", db=0x00, mf=True, xf=False, a=0x5A3C, x=0x1234, y=0x5678)
        self.assertEqual(fx.cpu.a & 0xFFFF, 0x5A3C)
        self.assertEqual(fx.cpu.x & 0xFFFF, 0x1234)
        self.assertEqual(fx.cpu.y & 0xFFFF, 0x5678)
        self.assertEqual(fx.get(0x7EC87A) & 0x08, 0x00)
        self.assertEqual(fx.dma_transfers, [])

        # Upgrade to Level 2 Cape ($7EF34D = 2) -> uploads 64 B to VRAM $7200 & sets bit 3, preserves A/X/Y
        fx.put(0x7EF34D, 0x02)
        fx.run_jsl("RocsCape_HudIconNmiUpload", db=0x00, mf=True, xf=False, a=0xA55A, x=0x1234, y=0x5678)
        self.assertEqual(fx.cpu.a & 0xFFFF, 0xA55A)
        self.assertEqual(fx.cpu.x & 0xFFFF, 0x1234)
        self.assertEqual(fx.cpu.y & 0xFFFF, 0x5678)
        self.assertEqual(fx.get(0x7EC87A) & 0x08, 0x08)
        self.assertEqual([(t[0], t[2]) for t in fx.dma_transfers], [(0x7200, 64)])
        self.assertEqual(fx.dma_transfers[0][3], icon_bin)

        # Steady frame -> 0 DMA!
        fx.dma_transfers.clear()
        fx.run_jsl("RocsCape_HudIconNmiUpload", db=0x00, mf=True, xf=False, a=0x3377)
        self.assertEqual(fx.cpu.a & 0xFFFF, 0x3377)
        self.assertEqual(fx.dma_transfers, [])

        # Downgrade to Level 1 Feather -> restores L1 bytes to VRAM $7200 & clears bit 3, preserves A
        fx.put(0x7EF34D, 0x01)
        fx.run_jsl("RocsCape_HudIconNmiUpload", db=0x00, mf=True, xf=False, a=0x9911)
        self.assertEqual(fx.cpu.a & 0xFFFF, 0x9911)
        self.assertEqual(fx.get(0x7EC87A) & 0x08, 0x00)
        self.assertEqual([(t[0], t[2]) for t in fx.dma_transfers], [(0x7200, 64)])
        self.assertEqual(fx.dma_transfers[0][3], l1_bin)

        # Verify compiled $0DF731 L2 entry + JumpFeatherGFX use $2C40..$2C43 (Pal 3 Blue/White/Black)
        txt_hud = (ROOT / "Menu/menu_hud.asm").read_text(encoding="utf-8")
        txt_tbl = (ROOT / "Menu/menu_gfx_table.asm").read_text(encoding="utf-8")
        self.assertIn("dw $2C40, $2C41, $2C42, $2C43", txt_hud)
        self.assertIn("dw $2C40, $2C41, $2C42, $2C43", txt_tbl)
        import build_rocs_cape_art as br
        self.assertEqual(icon_bin, br.build_all_bytes()[4])
        receipt_bin = (ROOT / "Data/graphics/item_receipts/rocs_cape.4bpp").read_bytes()
        self.assertEqual(receipt_bin, br.build_receipt_bytes())

    def test_mantle_nmi_upload_for_mc_and_fd_skips_gbc_and_restores_4304(self) -> None:
        mantle_bin = (ROOT / "Data/graphics/link/cape_mantle.4bpp").read_bytes()
        self.assertEqual(len(mantle_bin), 9 * 128)
        # Verify SP-2 OAM wiring + strict high-half index invariance (no indices 1..8/10)
        cape_asm = (ROOT / "Items/rocs_cape.asm").read_text(encoding="utf-8")
        self.assertIn("ORA.b #$04 : STA.b $04", cape_asm)
        for t in range(len(mantle_bin) // 32):
            off = t * 32
            for y in range(8):
                b0, b1 = mantle_bin[off + 2 * y], mantle_bin[off + 2 * y + 1]
                b2, b3 = mantle_bin[off + 16 + 2 * y], mantle_bin[off + 16 + 2 * y + 1]
                for x in range(8):
                    bit = 7 - x
                    px = ((b0 >> bit) & 1) | (((b1 >> bit) & 1) << 1) | (((b2 >> bit) & 1) << 2) | (((b3 >> bit) & 1) << 3)
                    self.assertIn(px, {0, 9, 11, 12, 13, 14, 15})

        # Inactive -> 0 DMA transfers
        fx0 = self.make_fx()
        fx0.setup_link(facing=6, mask=0x00)
        fx0.put(ROCS_STATE, 0x00)
        fx0.put(ROCS_TIMER, 0x00)
        fx0.run_jsl("RocsCape_MantleNmiUpload", db=0x00, mf=True, xf=False)
        self.assertEqual(fx0.dma_transfers, [])

        # GBC ($06 / $3B) -> skipped (0 DMA) even while gliding
        fx_gbc = self.make_fx()
        fx_gbc.setup_link(facing=6, mask=0x06)
        fx_gbc.put(0xBC, 0x3B)
        fx_gbc.put(ROCS_STATE, 0x03)
        fx_gbc.put(ROCS_TIMER, 20)
        fx_gbc.put(ROCS_DIR, 0x06)
        fx_gbc.run_jsl("RocsCape_MantleNmiUpload", db=0x00, mf=True, xf=False)
        self.assertEqual(fx_gbc.dma_transfers, [])

        # Side, Down, and Up -> 2 x 64B DMA into $4070 & $4170 matching directional cape_mantle.4bpp + restores $4304=$7E
        for mask, bc_val, rdir, rtick, exp_frame in (
            (0x00, 0x10, 0x04, 4, 1),  # Side Left tick=4 -> wave 1 -> frame 1
            (0x0D, 0x7D, 0x02, 8, 5),  # Down FD tick=8 -> wave 2 -> frame 3+2 = 5
            (0x00, 0x10, 0x00, 0, 6),  # Up MC tick=0 -> wave 0 -> frame 6+0 = 6
            (0x0D, 0x7D, 0x00, 8, 8),  # Up FD tick=8 -> wave 2 -> frame 6+2 = 8
        ):
            with self.subTest(mask=hex(mask), rdir=hex(rdir), exp_frame=exp_frame):
                fx = self.make_fx()
                fx.setup_link(facing=rdir, mask=mask)
                fx.put(0xBC, bc_val)
                fx.put(ROCS_STATE, 0x03)
                fx.put(ROCS_TIMER, 20)
                fx.put(ROCS_DIR, rdir)
                fx.put(ROCS_TICK, rtick)
                fx.put(0x0ADC, 0x34); fx.put(0x0ADD, 0x12)
                fx.hw_regs[0x4304] = 0x7E
                fx.run_jsl("RocsCape_MantleNmiUpload", db=0x00, mf=True, xf=False)
                self.assertEqual([(t[0], t[2]) for t in fx.dma_transfers], [(0x4070, 64), (0x4170, 64)])
                self.assertEqual(
                    fx.dma_transfers[0][3] + fx.dma_transfers[1][3],
                    mantle_bin[exp_frame * 128:(exp_frame + 1) * 128],
                )
                self.assertEqual(fx.hw_regs[0x4304], 0x7E)
                self.assertEqual(fx.hw_regs[0x4302] | (fx.hw_regs[0x4303] << 8), 0x1234)
                # Steady frame (same tick / wave) must still re-upload $4070/$4170 because
                # vanilla $008A5C/$008AA2 overwrite $4070/$4170 every NMI with Shield/aux tiles.
                fx.dma_transfers.clear()
                fx.put(ROCS_TICK, rtick + 1)
                fx.run_jsl("RocsCape_MantleNmiUpload", db=0x00, mf=True, xf=False)
                self.assertEqual([(t[0], t[2]) for t in fx.dma_transfers], [(0x4070, 64), (0x4170, 64)])

    def test_is_active_preserves_m16_accumulator_and_shield_wire(self) -> None:
        fx = self.make_fx()
        fx.setup_link(facing=6, mask=0x06)
        fx.put(ROCS_STATE, 0x03)
        fx.put(ROCS_TIMER, 15)
        fx.run_jsl("RocsCape_IsActive", db=0x0D, a=0x1234, mf=False, xf=False)
        self.assertEqual(fx.cpu.a, 0x1234)
        self.assertTrue(fx.cpu.c)

        fx.put(ROCS_STATE, 0x00)
        fx.run_jsl("RocsCape_IsActive", db=0x0D, a=0xABCD, mf=False, xf=False)
        self.assertEqual(fx.cpu.a, 0xABCD)
        self.assertFalse(fx.cpu.c)

        mask_txt = (ROOT / "Masks/mask_routines.asm").read_text(encoding="utf-8")
        self.assertIn("JSL RocsCape_IsActive    : BCS .no_shield", mask_txt)

    def test_farore_and_wardrobe_glide_preserve_native_zspr_dma_and_oam(self) -> None:
        native_cases = [
            ("farore_61", 0x0A, 0x61),
            ("farore_bc10", 0x0A, 0x10),
        ] + [(f"wardrobe_{bc:02X}", 0x00, bc) for bc in (0x75, 0x76, 0x77, 0x78, 0x79, 0x7A, 0xFE, 0xFF)]

        for label, mask, bc_val in native_cases:
            with self.subTest(case=label):
                fx = self.make_fx()
                fx.setup_link(facing=6, mask=mask)
                fx.put(0xBC, bc_val)
                fx.put(0xF0, 0x40)
                fx.run_jsl("Test_JumpFeatherWithCape")
                fx.put(0x24, 0x10); fx.put(0x29, 0x02)
                fx.run_jsl("RocsCape_FrameTick")
                self.assertEqual(fx.get(ROCS_STATE) & 0x02, 0x02)
                self.assertEqual(fx.get(ROCS_TIMER), 34)
                self.assertEqual(fx.get(FEATHER_ACTIVE), 0)

                fx.run_jsl("RocsCape_IsActive", db=0x0D, mf=False, xf=False)
                self.assertTrue(fx.cpu.c, "Shield suppression must remain active while gliding")

                # Native DMA fallback regardless of whether FlipRoll tag started $FF or stale $40
                for start_tag in (0xFF, 0x43):
                    fx.put(FLIP_ROLL_TAG, start_tag)
                    fx.run_nmi_prefix()
                    self.assertTrue(fx.restored_native)
                    self.assertEqual(fx.dma_transfers, [])
                    self.assertEqual(fx.get(FLIP_ROLL_TAG), 0xFF)

                # Mantle NMI upload must skip native forms completely
                fx.dma_transfers.clear()
                fx.run_jsl("RocsCape_MantleNmiUpload", db=0x00, mf=True, xf=False)
                self.assertEqual(fx.dma_transfers, [])

                # DrawPose must fall back to native LinkOAM even if stale tag $40 is lingering
                for tag in (0xFF, 0x40):
                    for i in range(8):
                        fx.put(0x0820 + i, 0xAA)
                    fx.put(FLIP_ROLL_TAG, tag)
                    fx.put(0x72, 0x22)
                    fx.put(0x04, 0x00)
                    fx.word(0x0352, 0x0000)
                    fx.run_jsl("Test_DrawPoseOuter", db=0x0D, mf=True, xf=True)
                    self.assertEqual(fx.cpu.x & 0xFFFF, 0x0022)
                    for i in range(8):
                        self.assertEqual(fx.get(0x0820 + i), 0xAA, f"{label} morphed OAM byte {i}")

        # Positive control: MC Link ($00 / $BC=$10) with ready tag $40 DOES emit 2-tile glide OAM
        fx_mc = self.make_fx()
        fx_mc.setup_link(facing=6, mask=0x00)
        fx_mc.put(0xBC, 0x10)
        fx_mc.put(0xF0, 0x40)
        fx_mc.run_jsl("Test_JumpFeatherWithCape")
        fx_mc.put(0x24, 0x10); fx_mc.put(0x29, 0x02)
        fx_mc.run_jsl("RocsCape_FrameTick")
        fx_mc.put(FLIP_ROLL_TAG, 0x40)
        for i in range(8):
            fx_mc.put(0x0820 + i, 0xAA)
        fx_mc.put(0x72, 0x22); fx_mc.put(0x04, 0x00); fx_mc.word(0x0352, 0x0000)
        fx_mc.run_jsl("Test_DrawPoseOuter", db=0x0D, mf=True, xf=True)
        self.assertNotEqual([fx_mc.get(0x0820 + i) for i in range(8)], [0xAA] * 8)

    def test_draw_pose_mantle_priority_and_side_offsets(self) -> None:
        # Test directional OAM priority across MC Link:
        #   - Down ($02): Region B ($0DBA84 -> $0830) strictly BEHIND Link ($0820/$0824)
        #   - Up ($00) & Side ($04/$06): Region A ($0DBA80 -> $0810) strictly IN FRONT OF Link ($0820/$0824)
        #   - All directions inherit Link's BG priority ($0C & $30)
        #   - Side L/R wrap snugly over Link's shoulder/torso at (0, +1) (mirrored around x=+7.5)
        cases = [
            # (facing, frame, expected_m_base, behind_link, expected_mantle_coords) -> BaseSX=120, BaseSY=98
            (0x00, 12, 0x10, False, [(112, 105), (128, 105)]),  # Up: Region A IN FRONT at (-8,+7) / (+8,+7)
            (0x02, 7,  0x30, True,  [(112, 99),  (128, 99)]),   # Down: Region B BEHIND at (-8,+1) / (+8,+1)
            (0x04, 2,  0x10, False, [(120, 99)]),               # Side Left: Region A IN FRONT at (0, +1)
            (0x06, 2,  0x10, False, [(120, 99)]),               # Side Right: Region A IN FRONT at (0, +1) H-flipped
        ]
        for facing, frame, m_base, behind_link, exp_coords in cases:
            with self.subTest(facing=hex(facing)):
                fx = self.make_fx()
                fx.setup_link(facing=facing, mask=0x00)
                fx.put(0xBC, 0x10)
                fx.put(0x5D, 0x02); fx.put(0x4D, 0x02)
                fx.put(ROCS_STATE, 0x02); fx.put(ROCS_TIMER, 30); fx.put(ROCS_TICK, 0)
                fx.put(ROCS_DIR, facing); fx.put(ROCS_FRAME, frame)
                fx.put(FLIP_ROLL_TAG, 0x40)
                fx.word(0x22, 120); fx.word(0x20, 98); fx.word(0xE2, 0); fx.word(0xE8, 0); fx.put(0x24, 0); fx.put(0x25, 0)
                # Verify $0347 priority bits propagate cleanly to Mantle ($10 | $20 = $30)
                fx.put(0x65, 0x20); fx.put(0x0347, 0x1E)
                fx.put(0x72, 0x00); fx.put(0x04, 0x00); fx.word(0x0352, 0x0000)

                fx.run_jsl("Test_DrawPoseOuter", db=0x0D, mf=True, xf=True)

                link_off = 0x20  # seeded in $06A000 + $0352=0
                link_attr0 = fx.get(0x0800 + link_off + 3)
                self.assertEqual(link_attr0 & 0x30, 0x30)

                for i, (mx, my) in enumerate(exp_coords):
                    m_off = m_base + i * 4
                    if behind_link:
                        self.assertGreater(m_off, link_off + 4, "Down mantle must follow Link Tile0/Tile1")
                    else:
                        self.assertLess(m_off, link_off, "Up/Side mantle must precede Link Tile0/Tile1")
                    self.assertEqual(fx.get(0x0800 + m_off), mx)
                    self.assertEqual(fx.get(0x0800 + m_off + 1), my)
                    self.assertEqual(fx.get(0x0800 + m_off + 2), 0x07)
                    m_attr = fx.get(0x0800 + m_off + 3)
                    self.assertEqual(m_attr & 0x3F, 0x34)  # matching prio $30 | SP-2 ($04)
                    expected_hflip = 0x40 if (facing == 0x06 or i == 1) else 0x00
                    self.assertEqual(m_attr & 0x40, expected_hflip)

        # Verify side mantle frames (0..2) wrap Link's torso (min occupied col <= 5) with 0 enclosed pinholes
        mantle_bin = (ROOT / "Data/graphics/link/cape_mantle.4bpp").read_bytes()
        for mf in range(3):
            tiles = []
            for ti in range(4):
                off = mf * 128 + ti * 32
                t = [[0] * 8 for _ in range(8)]
                for y in range(8):
                    b0, b1 = mantle_bin[off + 2 * y], mantle_bin[off + 2 * y + 1]
                    b2, b3 = mantle_bin[off + 16 + 2 * y], mantle_bin[off + 16 + 2 * y + 1]
                    for x in range(8):
                        bit = 7 - x
                        t[y][x] = ((b0 >> bit) & 1) | (((b1 >> bit) & 1) << 1) | (((b2 >> bit) & 1) << 2) | (((b3 >> bit) & 1) << 3)
                tiles.append(t)
            grid16 = [[0] * 16 for _ in range(16)]
            for y in range(8):
                for x in range(8):
                    grid16[y][x] = tiles[0][y][x]
                    grid16[y][x + 8] = tiles[1][y][x]
                    grid16[y + 8][x] = tiles[2][y][x]
                    grid16[y + 8][x + 8] = tiles[3][y][x]
            min_col = min(x for y in range(16) for x in range(16) if grid16[y][x] != 0)
            self.assertLessEqual(min_col, 5, f"Side mantle frame {mf} starts too far right (col {min_col})")
            for y in range(1, 15):
                for x in range(1, 15):
                    if grid16[y][x] == 0:
                        nbrs = (grid16[y - 1][x], grid16[y + 1][x], grid16[y][x - 1], grid16[y][x + 1])
                        self.assertFalse(all(n != 0 for n in nbrs), f"Side mantle frame {mf} has 1px pinhole at ({x},{y})")


if __name__ == "__main__":
    unittest.main()

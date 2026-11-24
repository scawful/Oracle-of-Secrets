#!/usr/bin/env python3
"""Compiled 65816 LakeSNES verification for Mermaid Link Form ($0E).

Assembles real Core/Generated/mermaid_link_data.asm + Masks/mermaid_form.asm
in Bank $71 ($71E000..$71FFFF) and verifies:
  - Mermaid_IsUnderwaterArea ($70..$75 and $78..$7D overworld only, M8/M16 safe)
  - Mermaid_ClearState resets Mermaid_UploadedFrame ($7ECF31) & BubbleTimer ($7ECF32)
  - Mermaid_Maintain auto-activates $0E from $00/$06 underwater, never hijacks
    Zora ($02) / Fierce Deity ($0D) / other masks, and cleanly restores GBC ($06)
    on Abyss dry land ($40..$7F) or Human ($00) on Light World / indoors
  - Mermaid_LinkDmaPrefix NMI burst DMA transfers exact 2 x 128 B slices from
    Mermaid_GfxData (frames 0..5 seabed Tile 1, frames 6..11 deep swim Tile 0),
    honors frame cache hits (0 B DMA), clears both tags on non-Mermaid fallback
    ($008A12, VMADDR=$4100), and preserves $008A5C exit invariants (VMADDR=$4050, X=$0040)
  - Generator --check parity and static wiring invariants across Masks/ & Items/
"""
from __future__ import annotations

import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TESTS_DIR = ROOT / "Tests"
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))

from _lakesnes_cache import find_lakesnes, load_lakesnes_lib  # noqa: E402
from d4_compiled_fight_check import Cpu, Fixture  # noqa: E402

CURRENT_MASK = 0x7E02B2
LINK_GFX = 0x7E00BC
INDOORS_FLAG = 0x7E001B
OW_AREA = 0x7E008A
LINK_DIR = 0x7E002F
FRAME_COUNTER = 0x7E001A
LINK_STATE = 0x7E005D

MERMAID_FRAME_CACHE = 0x7ECF31
MERMAID_BUBBLE_TIMER = 0x7ECF32
FLIP_ROLL_TAG = 0x7FF3BB

STUB_UPDATE_GBC_PAL = 0x3BF000
STUB_PAL_ARMOR = 0x3A8131

TEST_NATIVE_8A12 = 0x7E1F93
TEST_CONT_8A5C = 0x7E1F94
TEST_CAPTURED_X = 0x7E1F96


def _assemble_mermaid_rom(folder: Path) -> tuple[bytes, dict[str, int]]:
    folder.mkdir(parents=True, exist_ok=True)
    image = bytearray(b"\xFF" * 0x400000)
    rom_path = folder / "mermaid_fixture.sfc"
    rom_path.write_bytes(image)

    asm_path = folder / "mermaid_fixture.asm"
    asm_path.write_text(
        f"""lorom
!CurrentMask = $02B2
!MERMAID_FORM_DEFINED = 1
!MERMAID_FORM_WRAM_DEFINED = 1
Mermaid_UploadedFrame = $7ECF31
Mermaid_BubbleTimer   = $7ECF32
!FlipRoll_UploadedTag = $7FF3BB

org ${STUB_UPDATE_GBC_PAL:06X}
UpdateGbcPalette:
  RTL

org ${STUB_PAL_ARMOR:06X}
Palette_ArmorAndGloves:
  RTL

org $008A12
  LDA.b #$01 : STA.l ${TEST_NATIVE_8A12:06X}
  RTL

org $008A5C
  LDA.b #$01 : STA.l ${TEST_CONT_8A5C:06X}
  STX.w ${TEST_CAPTURED_X & 0xFFFF:04X}
  RTL

incsrc "{(ROOT / 'Core/Generated/mermaid_link_data.asm').as_posix()}"
incsrc "{(ROOT / 'Masks/mermaid_form.asm').as_posix()}"
"""
    )

    res = subprocess.run(
        [
            "asar",
            "--no-title-check",
            "--fix-checksum=off",
            "--symbols=wla",
            f"-I{ROOT}",
            f"-I{ROOT / 'Masks'}",
            str(asm_path),
            str(rom_path),
        ],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
    )
    assert res.returncode == 0, f"asar failed:\n{res.stdout}\n{res.stderr}"
    labels = {
        m[3]: int(m[1] + m[2], 16)
        for m in re.finditer(
            r"(?m)^([\da-fA-F]{2}):([\da-fA-F]{4}) (\S+)$",
            rom_path.with_suffix(".sym").read_text(),
        )
    }
    return rom_path.read_bytes(), labels


class MermaidFixture(Fixture):
    def __init__(self, lib, rom: bytes, labels: dict[str, int]):
        super().__init__(lib, rom, labels)
        self.stubs = {
            STUB_UPDATE_GBC_PAL: "update_gbc_pal",
            STUB_PAL_ARMOR: "pal_armor",
        }
        self.gbc_pal_calls = 0
        self.armor_pal_calls = 0
        self.hw_regs: dict[int, int] = {
            0x2116: 0,
            0x2117: 0,
            0x4302: 0,
            0x4303: 0,
            0x4304: 0x7E,
            0x4305: 0,
            0x4306: 0,
        }
        self.vram = bytearray(0x10000)
        self.dma_transfers: list[tuple[int, int, int, bytes]] = []
        self.cpu.db = 0x07

    def write(self, addr: int, val: int) -> None:
        bank = (addr >> 16) & 0xFF
        off = addr & 0xFFFF
        if bank in (0x00, 0x7E) or (bank < 0x40 and off < 0x6000):
            if off in (0x2116, 0x2117, 0x4302, 0x4303, 0x4304, 0x4305, 0x4306):
                self.hw_regs[off] = val & 0xFF
                return
            if off == 0x420B:
                if val & 0x01:
                    vm = self.hw_regs[0x2116] | (self.hw_regs[0x2117] << 8)
                    src_lo = self.hw_regs[0x4302] | (self.hw_regs[0x4303] << 8)
                    src_bank = self.hw_regs[0x4304]
                    size = self.hw_regs[0x4305] | (self.hw_regs[0x4306] << 8)
                    if size == 0:
                        size = 0x10000
                    payload = bytes(self.read((src_bank << 16) | ((src_lo + i) & 0xFFFF)) for i in range(size))
                    vbyte = (vm * 2) & 0xFFFF
                    self.vram[vbyte : vbyte + size] = payload
                    self.dma_transfers.append((vm, (src_bank << 16) | src_lo, size, payload))
                    new_src = (src_lo + size) & 0xFFFF
                    self.hw_regs[0x4302] = new_src & 0xFF
                    self.hw_regs[0x4303] = (new_src >> 8) & 0xFF
                    new_vm = (vm + (size // 2)) & 0xFFFF
                    self.hw_regs[0x2116] = new_vm & 0xFF
                    self.hw_regs[0x2117] = (new_vm >> 8) & 0xFF
                    self.hw_regs[0x4305] = 0
                    self.hw_regs[0x4306] = 0
                return
        super().write(addr, val)

    def stub(self, name: str) -> None:
        if name == "update_gbc_pal":
            self.gbc_pal_calls += 1
        elif name == "pal_armor":
            self.armor_pal_calls += 1

    def get_vmaddr(self) -> int:
        return self.hw_regs[0x2116] | (self.hw_regs[0x2117] << 8)

    def get_word(self, addr: int) -> int:
        return self.get(addr) | (self.get(addr + 1) << 8)

    def run_jsl(
        self,
        label: str,
        *,
        db: int = 0x07,
        m16: bool = False,
        x16: bool = False,
        a: int = 0,
        x: int = 0,
        y: int = 0,
        limit: int = 20000,
    ) -> Cpu:
        c = self.cpu
        c.db = db
        c.dp = 0
        c.mf = not m16
        c.xf = not x16
        c.a = a & (0xFFFF if m16 else 0xFF)
        c.x = x & (0xFFFF if x16 else 0xFF)
        c.y = y & (0xFFFF if x16 else 0xFF)
        c.c = False
        target = self.labels[label]
        c.k, c.pc = target >> 16, target & 0xFFFF
        sp = c.sp
        self.put(sp, c.k)
        self.put(sp - 1, 0x6F)
        self.put(sp - 2, 0xFF)
        c.sp -= 3
        sentinel = (target & 0xFF0000) | 0x7000
        for _ in range(limit):
            pc = (c.k << 16) | c.pc
            if pc == sentinel:
                assert c.sp == sp, f"{label}: stack imbalance {c.sp:#x} != {sp:#x}"
                assert not self.bad_writes, f"{label}: bad writes {self.bad_writes}"
                return c
            if pc in self.stubs:
                self.stub(self.stubs[pc])
            self.lib.cpu_runOpcode(self.p)
        raise AssertionError(f"{label}: exceeded {limit} opcodes at {pc:#08x}")

    def run_dma_prefix(self) -> tuple[bool, bool, list[tuple[int, int, int, bytes]], int, int]:
        self.dma_transfers.clear()
        self.put(TEST_NATIVE_8A12, 0)
        self.put(TEST_CONT_8A5C, 0)
        self.put(TEST_CAPTURED_X, 0)
        self.put(TEST_CAPTURED_X + 1, 0)
        self.run_jsl("Mermaid_LinkDmaPrefix", db=0x00, m16=False, x16=True)
        return (
            self.get(TEST_CONT_8A5C) == 1,
            self.get(TEST_NATIVE_8A12) == 1,
            list(self.dma_transfers),
            self.get_word(TEST_CAPTURED_X),
            self.get_vmaddr(),
        )


class MermaidLinkTests(unittest.TestCase):
    lib = None
    rom: bytes = b""
    labels: dict[str, int] = {}
    _tmp: tempfile.TemporaryDirectory[str] | None = None

    @classmethod
    def setUpClass(cls) -> None:
        lakesnes = find_lakesnes(root=ROOT)
        if lakesnes is None:
            raise unittest.SkipTest("LakeSNES shared library unavailable")
        cls.lib = load_lakesnes_lib(lakesnes=lakesnes, root=ROOT, cpu_cls=Cpu)
        cls._tmp = tempfile.TemporaryDirectory()
        cls.rom, cls.labels = _assemble_mermaid_rom(Path(cls._tmp.name))

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def make_fx(self) -> MermaidFixture:
        fx = MermaidFixture(self.lib, self.rom, self.labels)
        fx.put(MERMAID_FRAME_CACHE, 0xFF)
        fx.put(MERMAID_BUBBLE_TIMER, 0x00)
        fx.put(FLIP_ROLL_TAG, 0x00)
        return fx

    def test_is_underwater_area_all_abyss_slots_and_preserves_flags(self) -> None:
        fx = self.make_fx()
        underwater_areas = tuple(range(0x70, 0x76)) + tuple(range(0x78, 0x7E))
        non_underwater = (0x00, 0x1B, 0x40, 0x5A, 0x68, 0x6F, 0x76, 0x77, 0x7E, 0x7F)

        for area in underwater_areas:
            fx.put(INDOORS_FLAG, 0x00)
            fx.put(OW_AREA, area)
            cpu = fx.run_jsl("Mermaid_IsUnderwaterArea", m16=False, x16=True)
            self.assertTrue(cpu.c, f"Overworld area ${area:02X} should be Mermaid underwater")
            self.assertTrue(cpu.mf and not cpu.xf)

            cpu16 = fx.run_jsl("Mermaid_IsUnderwaterArea", m16=True, x16=True)
            self.assertTrue(cpu16.c, f"M=16 call failed for area ${area:02X}")
            self.assertTrue(not cpu16.mf and not cpu16.xf)

            # Indoors must never report Abyss underwater even on $70..$7D
            fx.put(INDOORS_FLAG, 0x01)
            cpu_in = fx.run_jsl("Mermaid_IsUnderwaterArea")
            self.assertFalse(cpu_in.c, f"Indoors with $8A=${area:02X} must return C=0")

        fx.put(INDOORS_FLAG, 0x00)
        for area in non_underwater:
            fx.put(OW_AREA, area)
            cpu = fx.run_jsl("Mermaid_IsUnderwaterArea")
            self.assertFalse(cpu.c, f"Area ${area:02X} must not be Mermaid underwater")

    def test_clear_state_resets_cache_and_timer(self) -> None:
        fx = self.make_fx()
        fx.put(MERMAID_FRAME_CACHE, 0x07)
        fx.put(MERMAID_BUBBLE_TIMER, 0x42)
        fx.run_jsl("Mermaid_ClearState", m16=True, x16=True)
        self.assertEqual(fx.get(MERMAID_FRAME_CACHE), 0xFF)
        self.assertEqual(fx.get(MERMAID_BUBBLE_TIMER), 0x00)

    def test_maintain_activation_restoration_and_mask_non_hijack(self) -> None:
        fx = self.make_fx()

        # 1. Entering $7A from GBC $06 activates Mermaid $0E and sets SP-7 palette
        fx.put(INDOORS_FLAG, 0x00)
        fx.put(OW_AREA, 0x7A)
        fx.put(CURRENT_MASK, 0x06)
        fx.put(LINK_GFX, 0x3B)
        fx.put(MERMAID_FRAME_CACHE, 0x03)
        fx.run_jsl("Mermaid_Maintain")
        self.assertEqual(fx.get(CURRENT_MASK), 0x0E)
        self.assertEqual(fx.get(LINK_GFX), 0x3B)
        self.assertEqual(fx.get(MERMAID_FRAME_CACHE), 0xFF)
        self.assertEqual(fx.gbc_pal_calls, 1)

        # 2. Steady frame underwater does NOT spam UpdateGbcPalette or wipe cache
        fx.put(MERMAID_FRAME_CACHE, 0x04)
        fx.run_jsl("Mermaid_Maintain")
        self.assertEqual(fx.gbc_pal_calls, 1)
        self.assertEqual(fx.get(MERMAID_FRAME_CACHE), 0x04)

        # 3. Auto-activates from $00 on Octobos arena $75 as well
        fx.put(OW_AREA, 0x75)
        fx.put(CURRENT_MASK, 0x00)
        fx.put(LINK_GFX, 0x10)
        fx.run_jsl("Mermaid_Maintain")
        self.assertEqual(fx.get(CURRENT_MASK), 0x0E)
        self.assertEqual(fx.get(LINK_GFX), 0x3B)
        self.assertEqual(fx.gbc_pal_calls, 2)

        # 4. Never hijacks explicit masks/forms ($02 Zora, $0D Fierce Deity, $01 Deku, $08 Garo)
        for explicit_mask in (0x02, 0x0D, 0x01, 0x08):
            fx.put(OW_AREA, 0x7A)
            fx.put(CURRENT_MASK, explicit_mask)
            pal_before = fx.gbc_pal_calls
            fx.run_jsl("Mermaid_Maintain")
            self.assertEqual(fx.get(CURRENT_MASK), explicit_mask, f"Hijacked mask ${explicit_mask:02X}")
            self.assertEqual(fx.gbc_pal_calls, pal_before)

        # 5. Moving to Abyss dry land ($5A) restores GBC Link $06
        fx.put(CURRENT_MASK, 0x0E)
        fx.put(OW_AREA, 0x5A)
        fx.run_jsl("Mermaid_Maintain")
        self.assertEqual(fx.get(CURRENT_MASK), 0x06)
        self.assertEqual(fx.get(LINK_GFX), 0x3B)
        self.assertEqual(fx.get(MERMAID_FRAME_CACHE), 0xFF)
        self.assertEqual(fx.gbc_pal_calls, 3)

        # 6. Leaving to Light World ($00) or indoors ($1B=1) restores Human Link $00 / $10
        fx.put(CURRENT_MASK, 0x0E)
        fx.put(OW_AREA, 0x00)
        fx.run_jsl("Mermaid_Maintain")
        self.assertEqual(fx.get(CURRENT_MASK), 0x00)
        self.assertEqual(fx.get(LINK_GFX), 0x10)
        self.assertEqual(fx.armor_pal_calls, 1)

        fx.put(CURRENT_MASK, 0x0E)
        fx.put(INDOORS_FLAG, 0x01)
        fx.put(OW_AREA, 0x7A)
        fx.run_jsl("Mermaid_Maintain")
        self.assertEqual(fx.get(CURRENT_MASK), 0x00)
        self.assertEqual(fx.get(LINK_GFX), 0x10)
        self.assertEqual(fx.armor_pal_calls, 2)

    def test_dma_prefix_all_frames_cache_hits_and_native_fallback(self) -> None:
        fx = self.make_fx()
        gfx = (ROOT / "Data/graphics/editable/mermaid_link/mermaid_link_sparse.4bpp").read_bytes()
        self.assertEqual(len(gfx), 12 * 256)

        # Non-Mermaid ($06) invalidates cache and exits via $008A12 with VMADDR=$4100
        fx.put(CURRENT_MASK, 0x06)
        fx.put(MERMAID_FRAME_CACHE, 0x02)
        fx.put(FLIP_ROLL_TAG, 0x80)
        cont, nat, dmas, _, vm = fx.run_dma_prefix()
        self.assertFalse(cont)
        self.assertTrue(nat)
        self.assertEqual(dmas, [])
        self.assertEqual(vm, 0x4100)
        self.assertEqual(fx.get(MERMAID_FRAME_CACHE), 0xFF)
        self.assertEqual(fx.get(FLIP_ROLL_TAG), 0xFF)

        # Mermaid active: verify all 12 frames (seabed $5D=$00 -> 0..5, swim $5D=$04 -> 6..11)
        fx.put(CURRENT_MASK, 0x0E)
        cases = [
            (0x00, 0x00, 0x00, 0),
            (0x00, 0x00, 0x08, 1),
            (0x00, 0x02, 0x00, 2),
            (0x00, 0x02, 0x08, 3),
            (0x00, 0x04, 0x00, 4),
            (0x00, 0x04, 0x08, 5),
            (0x00, 0x06, 0x00, 4),  # Right shares Side frame base; LinkOAM H-flips
            (0x00, 0x06, 0x08, 5),
            (0x04, 0x00, 0x00, 6),
            (0x04, 0x00, 0x08, 7),
            (0x04, 0x02, 0x00, 8),
            (0x04, 0x02, 0x08, 9),
            (0x04, 0x04, 0x00, 10),
            (0x04, 0x06, 0x08, 11),
        ]
        prev_frame: int | None = None
        for link_state, dir_val, frame_ctr, exp_frame in cases:
            fx.put(LINK_STATE, link_state)
            fx.put(LINK_DIR, dir_val)
            fx.put(FRAME_COUNTER, frame_ctr)
            fx.put(FLIP_ROLL_TAG, 0x81)
            cont, nat, dmas, cap_x, vm = fx.run_dma_prefix()
            self.assertTrue(cont, f"Case ({link_state}, {dir_val}, {frame_ctr}) did not exit $008A5C")
            self.assertFalse(nat)
            self.assertEqual((cap_x, vm), (0x0040, 0x4050))
            self.assertEqual(fx.get(MERMAID_FRAME_CACHE), exp_frame)

            # Frame 4 repeated on Right ($2F=$06, $1A=$00) matches Left ($2F=$04, $1A=$00) -> 0 B cache hit!
            if prev_frame == exp_frame:
                self.assertEqual(len(dmas), 0)
                continue

            self.assertEqual(len(dmas), 2)
            self.assertEqual(dmas[0][0], 0x4000)
            self.assertEqual(dmas[0][2], 128)
            self.assertEqual(dmas[1][0], 0x4100)
            self.assertEqual(dmas[1][2], 128)
            slice_bytes = gfx[exp_frame * 256 : (exp_frame + 1) * 256]
            self.assertEqual(bytes(fx.vram[0x8000:0x8080]), slice_bytes[0:128])
            self.assertEqual(bytes(fx.vram[0x8200:0x8280]), slice_bytes[128:256])
            self.assertEqual(fx.get(FLIP_ROLL_TAG), 0xFF)
            prev_frame = exp_frame

            # Immediate second frame at same pose must be a 0 B cache hit
            cont2, nat2, dmas2, cap_x2, vm2 = fx.run_dma_prefix()
            self.assertTrue(cont2 and not nat2)
            self.assertEqual(dmas2, [])
            self.assertEqual((cap_x2, vm2), (0x0040, 0x4050))

    def test_generator_check_and_repo_hooks(self) -> None:
        res = subprocess.run(
            ["python3", "Scripts/Generate/build_mermaid_link.py", "--check"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
        )
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

        tap_txt = (ROOT / "Items/tap_roll.asm").read_text()
        masks_txt = (ROOT / "Masks/all_masks.asm").read_text()
        routines_txt = (ROOT / "Masks/mask_routines.asm").read_text()
        gbc_txt = (ROOT / "Masks/gbc_form.asm").read_text()
        self.assertIn('JML Mermaid_LinkDmaPrefix', tap_txt)
        self.assertIn('!MERMAID_FORM_DEFINED = 1', masks_txt)
        self.assertIn('incsrc "Masks/mermaid_form.asm"', masks_txt)
        self.assertIn('JSL Mermaid_Maintain', routines_txt)
        shield_fn = routines_txt.split('LinkOAM_CheckForDrawShield:', 1)[1].split('\n}', 1)[0]
        self.assertIn('CMP.w #$000E : BEQ .no_shield', shield_fn)
        self.assertIn('JSL Mermaid_IsUnderwaterArea', gbc_txt)


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""Compiled 65816 (Asar + LakeSnes CPU) checks for Dream 3 staging.

Covers Sprites/NPCs/dream_power.asm (OpHeads, OpBlade, .courage script) and
Sprites/NPCs/hyrule_dream.asm (frames 14-16, Kydreeok's two heads):
  * the heads' OAM entries (position, char, palette, flip, size),
  * the VRAM upload (slot 1 of OBJ name table 1 only, bytes of kydreeok.bin),
  * the palette words, Link's pose bytes, and the script order,
  * the Ocarina still (OpOcarina, frame 17): its OAM piece, the 2bpp -> 4bpp
    VRAM copy of the four HUD tiles (pixel indices identical to the HUD
    sheet), the palette words, and that no SRAM byte changes,
  * the C1 scene is unchanged: frames 0-13 draw the same OAM, and the first
    script ops (OpFall, Wait, C1) are byte-identical, against the base
    commit 241f6b517 assembled by the same harness.
"""
from __future__ import annotations

import ctypes as C
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Tests"))

from _lakesnes_cache import load_lakesnes_lib  # noqa: E402
from d4_compiled_fight_check import Cpu  # noqa: E402
from test_dream_and_warp_fixes import TraceFixture, _parse_wla_symbols  # noqa: E402

BASE_COMMIT = "241f6b517"
SprFrame, SprState, SprType, SprSubtype = 0x0D90, 0x0DD0, 0x0E20, 0x0E30
APPROVED = {
    0x2C4: "I am still in here. The / prison only wears my shape.",
    0x2C5: "Bring both heads down at once. / When I stop fighting, lower / your sword.",
    0x2C6: "Then play the Song of Healing. / Let me hear it.",
}


def _assemble(root: Path, folder: Path, ops: bool = True) -> tuple[bytes, dict[str, int]]:
    folder.mkdir(parents=True, exist_ok=True)
    rom_path = folder / "dream.sfc"
    rom_path.write_bytes(b"\xFF" * 0x400000)
    asm_path = folder / "dream_harness.asm"
    asm_path.write_text(
        "lorom\n"
        'incsrc "Util/macros.asm"\n'
        'incsrc "Core/ram.asm"\n'
        "namespace Oracle\n"
        "{\n"
        'incsrc "Core/link.asm"\n'
        'incsrc "Core/sram.asm"\n'
        'incsrc "Core/symbols.asm"\n'
        "Sprite_Farore = $73\n"
        "Sprite_Impa = $76\n"
        'incsrc "Core/sprite_macros.asm"\n'
        "org $008781 : RTL\n"
        "org $00D337 : RTL\n"
        "org $00D4ED : RTL\n"
        "org $00E19B : RTL\n"
        "org $00EEF1\n"
        "Trap_PaletteFilter_StartBlindingWhite:\n"
        "  RTL\n"
        "org $05E219 : RTL\n"
        "org $078000 : RTL\n"
        "org $098091 : LDX.b #$00 : RTL\n"
        "org $09C2D4 : RTS\n"
        "org $1EF4F3 : RTL\n"
        "org $08B000\n"
        "Sprite_MoveHoriz: RTL\n"
        "Sprite_MoveVert: RTL\n"
        "D4Water_PlayerControl: RTL\n"
        "Ganondorf_DoorGate: CLC : RTL\n"
        "WallSel_RowToMain: RTL\n"
        "DreamFX_Run: SEC : RTL\n"
        "DreamFX_RoomLoaded: RTL\n"
        "D3Prison_PlayerControl: RTL\n"
        "BossFx_RoomLoaded: RTL\n"
        "D8Farore_Stage: RTL\n"
        "D3Prison_BladeStage: RTL\n"
        "D3Prison_ThiefStage: RTL\n"
        "org $578000\n"
        "KydreeokGraphics:\n"
        f'  incbin "{(root / "Sprites/Bosses/kydreeok.bin").as_posix()}"\n'
        "org $308000\n"
        'incsrc "Sprites/NPCs/hyrule_dream.asm"\n'
        'incsrc "Sprites/NPCs/maple.asm"\n'
        'incsrc "Sprites/NPCs/dream_wisdom.asm"\n'
        'incsrc "Sprites/NPCs/dream_power.asm"\n'
        'incsrc "Sprites/NPCs/dream_rooms.asm"\n'
        "Call_Draw:\n"
        "  PHB : PHK : PLB : JSR Sprite_HyruleDream_Draw : PLB : RTL\n"
        + ("Call_OpHeads:\n"
        "  PHB : PHK : PLB : JSR DreamPower_OpHeads : PLB : RTL\n"
        "Call_OpBlade:\n"
        "  PHB : PHK : PLB : JSR DreamPower_OpBlade : PLB : RTL\n"
        "Call_OpOcarina:\n"
        "  PHB : PHK : PLB : JSR DreamPower_OpOcarina : PLB : RTL\n" if ops else "")
        +
        "}\n"
        "namespace off\n",
        encoding="utf-8",
    )
    proc = subprocess.run(
        ["asar", "--no-title-check", "--fix-checksum=off", "--symbols=wla",
         f"-I{root.as_posix()}", str(asm_path), str(rom_path)],
        capture_output=True, text=True, cwd=str(root),
    )
    if proc.returncode != 0:
        raise AssertionError(f"Asar failed:\n{proc.stdout}\n{proc.stderr}")
    return rom_path.read_bytes(), _parse_wla_symbols(rom_path.with_suffix(".sym"))


class PpuFixture(TraceFixture):
    """TraceFixture that records PPU/DMA register writes and runs channel-0 DMAs
    into a 64 KB-word VRAM model."""

    def __init__(self, *args, **kw):
        super().__init__(*args, **kw)
        self.regs: dict[int, int] = {}
        self.reg_log: list[tuple[int, int]] = []
        self.vram = bytearray(b"\xEE" * 0x20000)
        self.vmadd = 0
        self.vmain = 0
        self.prefetch = 0

    def _load_prefetch(self) -> None:
        a = (self.vmadd * 2) & 0x1FFFE
        self.prefetch = self.vram[a] | self.vram[a + 1] << 8

    def read(self, adr: int) -> int:
        bank, lo = (adr >> 16) & 0x7F, adr & 0xFFFF
        if bank < 0x40 and lo in (0x2139, 0x213A):  # VMDATAL/H read (prefetch model)
            if lo == 0x2139:
                v = self.prefetch & 0xFF
                if not self.vmain & 0x80:
                    self.vmadd = (self.vmadd + 1) & 0xFFFF
                    self._load_prefetch()
            else:
                v = self.prefetch >> 8
                if self.vmain & 0x80:
                    self.vmadd = (self.vmadd + 1) & 0xFFFF
                    self._load_prefetch()
            return v
        return super().read(adr)

    def write(self, adr: int, val: int) -> None:
        bank, lo = (adr >> 16) & 0x7F, adr & 0xFFFF
        if bank < 0x40 and (0x2100 <= lo <= 0x21FF or 0x4200 <= lo <= 0x43FF):
            self.regs[lo] = val & 0xFF
            self.reg_log.append((lo, val & 0xFF))
            if lo == 0x2115:
                self.vmain = val & 0xFF
            elif lo in (0x2116, 0x2117):
                self.vmadd = self.regs.get(0x2116, 0) | self.regs.get(0x2117, 0) << 8
                self._load_prefetch()
            elif lo in (0x2118, 0x2119):
                self.vram[((self.vmadd * 2) & 0x1FFFE) + (lo - 0x2118)] = val & 0xFF
                if (lo == 0x2119) == bool(self.vmain & 0x80):
                    self.vmadd = (self.vmadd + 1) & 0xFFFF
            if lo == 0x420B and val & 1:
                self._dma0()
            return
        super().write(adr, val)

    def _dma0(self) -> None:
        src = self.regs[0x4302] | self.regs[0x4303] << 8 | self.regs[0x4304] << 16
        size = self.regs[0x4305] | self.regs[0x4306] << 8
        size = size or 0x10000
        dst = (self.regs[0x2116] | self.regs[0x2117] << 8) * 2
        assert self.regs[0x4300] == 0x01 and self.regs[0x4301] == 0x18, "VRAM write DMA mode"
        assert self.regs[0x2100] & 0x80, "DMA outside forced blank"
        for i in range(size):
            self.vram[dst + i] = self.read(src + i)


def _oam(fx: PpuFixture, n: int) -> list[tuple[int, int, int, int, int]]:
    """OAM entries 0..n-1 as (x, y, chr, prop, size/x9 byte)."""
    out = []
    for i in range(n):
        x, y, c, p = fx.ram[0x800 + i * 4: 0x804 + i * 4]
        hi = fx.ram[0xA00 + i]
        out.append((x, y, c, p, hi))
    return out


class DreamThreeHeadsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = tempfile.TemporaryDirectory(prefix="oos-dream3-")
        base = Path(cls.tmp.name)
        cls.lib = load_lakesnes_lib(root=ROOT, cpu_cls=Cpu)
        assert cls.lib is not None
        cls.rom, cls.labels = _assemble(ROOT, base / "new")
        old = base / "old_tree"
        old.mkdir()
        tar = subprocess.run(["git", "archive", BASE_COMMIT], cwd=ROOT, capture_output=True, check=True)
        subprocess.run(["tar", "-x", "-C", str(old)], input=tar.stdout, check=True)
        cls.old_rom, cls.old_labels = _assemble(old, base / "old", ops=False)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.tmp.cleanup()

    # -- helpers ------------------------------------------------------------
    def _fixture(self, new: bool = True) -> PpuFixture:
        rom, labels = (self.rom, self.labels) if new else (self.old_rom, self.old_labels)
        fx = PpuFixture(self.lib, rom, labels)

        def prep(f: PpuFixture) -> None:  # Sprite_PrepOamCoord: actor at screen (120, 80)
            f.write_w(0x00, 120)
            f.write_w(0x02, 80)

        def alloc(f: PpuFixture) -> None:  # Sprite_OAM_AllocateDeferToPlayer
            f.write_w(0x90, 0x0800)
            f.write_w(0x92, 0x0A00)

        fx.stubs[0x06E416] = ("Sprite_PrepOamCoord", prep)
        fx.stubs[0x06F864] = ("Sprite_OAM_AllocateDeferToPlayer", alloc)
        fx.stubs[0x05E219] = ("Sprite_ShowMessageUnconditional", lambda f: None)
        return fx

    def _draw(self, frame: int, new: bool = True):
        fx = self._fixture(new)
        labels = self.labels if new else self.old_labels
        fx.put(SprFrame + 5, frame)
        fx.call_jsl(labels["Call_Draw"], x=5, db=0x30)
        n = {14: 4, 15: 4, 16: 4}.get(frame)
        oam = _oam(fx, n if n else 8)
        fx.close()
        return oam

    # -- tests ---------------------------------------------------------------
    def test_heads_oam_up_mid_down(self) -> None:
        # Actor at screen (120, 80). Left head x 92, right head x 148.
        spec = {14: (-36, -20, 0x40, 0x60), 15: (-16, 0, 0x42, 0x62), 16: (4, 20, 0x44, 0x64)}
        for frame, (ytop, ybot, ctop, cbot) in spec.items():
            oam = self._draw(frame)
            got = {(e[0], e[1], e[2], e[3]) for e in oam}
            want = {
                (92, 80 + ytop, ctop, 0x3D), (92, 80 + ybot, cbot, 0x3D),
                (148, 80 + ytop, ctop, 0x7D), (148, 80 + ybot, cbot, 0x7D),
            }
            self.assertEqual(got, want, f"frame {frame}")
            for e in oam:
                self.assertEqual(e[4] & 0x02, 0x02, "16x16 size bit")
                self.assertEqual(e[4] & 0x01, 0, "x < 256")
            for e in oam:
                self.assertTrue(0 <= e[1] <= 208, f"frame {frame}: y {e[1]} on screen")

    def test_heads_tiles_are_slot_one_only(self) -> None:
        # Chars $40-$7F with the name-table bit = slot 1 of OBJ table 1; the
        # Captain's slot 2 (chars $80-$BF) and slot 3 stay as staged.
        for frame in (14, 15, 16):
            for e in self._draw(frame):
                self.assertTrue(0x40 <= e[2] <= 0x7F, hex(e[2]))
                self.assertEqual(e[3] & 0x01, 0x01, "name table 1")
                self.assertEqual((e[3] >> 1) & 7, 6, "OBJ palette 6")

    def test_c1_scene_frames_unchanged(self) -> None:
        # The C1 scene draws frames 3 (Captain) and 12 (silhouette); the whole
        # table 0-13 must draw exactly as on the base commit.
        counts = {0: 3, 1: 4, 2: 3, 3: 3, 4: 2, 5: 2, 6: 3, 7: 2, 8: 2, 9: 2, 10: 2, 11: 1, 12: 6, 13: 2}
        for frame, n in counts.items():
            outs = []
            for new in (True, False):
                fx = self._fixture(new)
                labels = self.labels if new else self.old_labels
                fx.put(SprFrame + 5, frame)
                fx.call_jsl(labels["Call_Draw"], x=5, db=0x30)
                outs.append((_oam(fx, n), bytes(fx.ram[0x800:0x800 + 4 * n])))
                fx.close()
            self.assertEqual(outs[0], outs[1], f"frame {frame} drawn differently than at {BASE_COMMIT}")

    def test_op_heads_uploads_slot_one_only(self) -> None:
        fx = self._fixture()
        try:
            L = self.labels
            slot = 6
            fx.put(SprState + slot, 0x08)
            fx.put(SprType + slot, 0x73)
            fx.put(SprSubtype + slot, 0xD8)  # silhouette
            fx.put(SprFrame + slot, 12)
            fx.put(0x0E40 + slot, 0x05)
            fx.ram[0x13] = 0x0F
            fx.ram[0x05] = 0x00
            vram_before = bytes(fx.vram)
            fx.call_jsl(L["Call_OpHeads"], x=2, db=0x30)
            self.assertEqual(fx.get(SprFrame + slot), 14)
            self.assertEqual(fx.get(0x0E40 + slot) & 0x1F, 3, "4 OAM pieces")
            self.assertEqual(fx.regs[0x2116] | fx.regs[0x2117] << 8, 0x5400)
            self.assertEqual(fx.regs[0x4305] | fx.regs[0x4306] << 8, 0x0800)
            self.assertEqual(fx.regs[0x4302] | fx.regs[0x4303] << 8 | fx.regs[0x4304] << 16, 0x578800)
            self.assertEqual(fx.regs[0x2100], 0x0F, "INIDISP restored from $13")
            b = (ROOT / "Sprites/Bosses/kydreeok.bin").read_bytes()
            self.assertEqual(bytes(fx.vram[0xA800:0xB000]), b[0x800:0x1000])
            changed = [i for i in range(len(vram_before)) if vram_before[i] != fx.vram[i]]
            self.assertEqual((min(changed), max(changed)), (0xA800, 0xAFFF))
            # Palette 6 colors 1-7, current and fade target; color 0 and 8-15 left alone.
            want = [0x7FFF, 0x319B, 0x1596, 0x369E, 0x14A5, 0x7E56, 0x65CA]
            for i, w in enumerate(want):
                self.assertEqual(fx.read_w(0x7EC6C2 + 2 * i), w)
                self.assertEqual(fx.read_w(0x7EC4C2 + 2 * i), w)
            self.assertEqual(fx.read_w(0x7EC6C0), 0)
            self.assertEqual(fx.ram[0x15], 0x01)
            fx.reg_log.clear()
            fx.ram[0x05] = 0x01
            fx.call_jsl(L["Call_OpHeads"], x=2, db=0x30)
            self.assertEqual(fx.get(SprFrame + slot), 15)
            fx.ram[0x05] = 0x02
            fx.call_jsl(L["Call_OpHeads"], x=2, db=0x30)
            self.assertEqual(fx.get(SprFrame + slot), 16)
            self.assertEqual(fx.reg_log, [], "mid and down frames touch no PPU/DMA register")
        finally:
            fx.close()

    def test_op_heads_without_scene_is_a_noop(self) -> None:
        fx = self._fixture()
        try:
            fx.ram[0x05] = 0x00
            fx.call_jsl(self.labels["Call_OpHeads"], x=2, db=0x30)
            self.assertEqual(fx.reg_log, [])
        finally:
            fx.close()

    def test_op_blade_pose(self) -> None:
        fx = self._fixture()
        try:
            L = self.labels
            fx.write_w(0xE8, 0x0600)
            fx.ram[0x4B] = 0x0C
            fx.ram[0x2F] = 0x06
            fx.ram[0x05] = 0x01
            fx.call_jsl(L["Call_OpBlade"], db=0x30)
            self.assertEqual(fx.ram[0x4B], 0x00)
            self.assertEqual(fx.ram[0x2F], 0x00)
            self.assertEqual(fx.get(0x03EF), 0x01)
            self.assertEqual(fx.read_w(0x20), 0x0600 + 0x8C)
            fx.ram[0x05] = 0x00
            fx.call_jsl(L["Call_OpBlade"], db=0x30)
            self.assertEqual(fx.get(0x03EF), 0x00)
            self.assertEqual(fx.ram[0x4B], 0x00, "Link stays on screen, blade down")
            fx.ram[0x05] = 0x02
            fx.call_jsl(L["Call_OpBlade"], db=0x30)
            self.assertEqual(fx.ram[0x4B], 0x0C, "hidden again before the return")
            self.assertEqual(fx.get(0x03EF), 0x00)
            self.assertEqual(fx.read_w(0x20), 0x0600 + 0x30, "back at hidden y $30: C3 box at the bottom")
            self.assertLess(fx.read_w(0x20) - fx.read_w(0xE8), 0x78)
        finally:
            fx.close()

    # -- Ocarina still -------------------------------------------------------
    @staticmethod
    def _hud_sheet_6b() -> bytes:
        sys.path.insert(0, str(ROOT / "Scripts/Generate"))
        import lz2  # noqa: E402  (repo LC-LZ2 reader, test oracle only)
        out = lz2.decompress((ROOT / "Core/Generated/menu_icons/sheets/spr6B.bin").read_bytes(), 0)
        return bytes(out[0] if isinstance(out, tuple) else out)

    @staticmethod
    def _pixels_2bpp(t: bytes) -> list[list[int]]:
        return [[((t[2 * r] >> (7 - x)) & 1) | (((t[2 * r + 1] >> (7 - x)) & 1) << 1) for x in range(8)] for r in range(8)]

    @staticmethod
    def _pixels_4bpp(t: bytes) -> list[list[int]]:
        return [[sum(((t[(0 if p < 2 else 16) + 2 * r + (p & 1)] >> (7 - x)) & 1) << p for p in range(4))
                 for x in range(8)] for r in range(8)]

    def test_ocarina_frame_17_oam(self) -> None:
        fx = self._fixture()
        fx.put(SprFrame + 5, 17)
        fx.call_jsl(self.labels["Call_Draw"], x=5, db=0x30)
        got = _oam(fx, 1)[0]
        fx.close()
        self.assertEqual(got[:4], (120, 80 - 24, 0xC0, 0x3D))   # slot 3 char $C0, name table 1, palette 6
        self.assertEqual(got[4] & 0x03, 0x02, "16x16, x < 256")

    def test_op_ocarina_still_vram_palette_and_no_sram(self) -> None:
        sheet = self._hud_sheet_6b()
        self.assertEqual(len(sheet), 0x800)
        fx = self._fixture()
        try:
            slot = 6
            fx.put(SprState + slot, 0x08)
            fx.put(SprType + slot, 0x73)
            fx.put(SprSubtype + slot, 0xD8)
            fx.put(SprFrame + slot, 16)             # heads down
            fx.put(0x0E40 + slot, 0x03)
            fx.ram[0x13] = 0x0F
            fx.vram[0xE800:0xF000] = sheet          # HUD sheet $6B at word $7400 (6A, 6B, 69 from $7000)
            vram_before = bytes(fx.vram)
            sram_before = bytes(fx.ram[0xF000:0x10000])
            palette_6_c4 = fx.read_w(0x7EC6CA)
            fx.ram[0x05] = 0x01
            fx.call_jsl(self.labels["Call_OpOcarina"], x=2, db=0x30)
            self.assertEqual(fx.get(SprFrame + slot), 17)
            self.assertEqual(fx.get(0x0E40 + slot) & 0x1F, 0, "1 OAM piece")
            self.assertEqual(fx.regs[0x2100], 0x0F, "INIDISP restored from $13")
            self.assertEqual(fx.ram[0x15], 0x01)
            # Source tiles: sheet $6B bytes $540 $550 $640 $650 (HUD tiles $D4 $D5 $E4 $E5).
            src = [0x540, 0x550, 0x640, 0x650]
            dst_bytes = [0xB800, 0xB820, 0xBA00, 0xBA20]   # words $5C00 $5C10 $5D00 $5D10
            touched = set()
            for s0, d0 in zip(src, dst_bytes):
                tile2 = sheet[s0:s0 + 16]
                tile4 = bytes(fx.vram[d0:d0 + 32])
                self.assertEqual(tile4, tile2 + bytes(16), f"4bpp = 2bpp planes + zero planes ({s0:#x})")
                self.assertEqual(self._pixels_4bpp(tile4), self._pixels_2bpp(tile2), "same pixel indices")
                touched.update(range(d0, d0 + 32))
            changed = {i for i in range(len(vram_before)) if vram_before[i] != fx.vram[i]}
            self.assertTrue(changed <= touched, "only the four tiles changed")
            self.assertEqual(bytes(fx.vram[0xE800:0xF000]), sheet, "HUD source tiles untouched")
            self.assertTrue(any(any(r) for r in self._pixels_2bpp(sheet[0x540:0x550])), "icon tile is not blank")
            # Palette 6 colors 1-3: HUD palette 3 (blue, white, black); color 4 and up left alone.
            for i, w in enumerate((0x720B, 0x7FFF, 0x0000)):
                self.assertEqual(fx.read_w(0x7EC6C2 + 2 * i), w)
                self.assertEqual(fx.read_w(0x7EC4C2 + 2 * i), w)
            self.assertEqual(fx.read_w(0x7EC6CA), palette_6_c4)
            self.assertEqual(bytes(fx.ram[0xF000:0x10000]), sram_before, "no SRAM write, no item")
            # Hide: frame back to empty, no PPU register touched.
            fx.reg_log.clear()
            fx.ram[0x05] = 0x00
            fx.call_jsl(self.labels["Call_OpOcarina"], x=2, db=0x30)
            self.assertEqual(fx.get(SprFrame + slot), 0x0B)
            self.assertEqual(fx.reg_log, [])
        finally:
            fx.close()

    def test_ocarina_pixel_art_is_the_menu_icon(self) -> None:
        # The converted tiles are the menu icon's: OcarinaGFX entry 0 names
        # tiles $0D4 $0D5 $0E4 $0E5 (HUD sheets 6A,6B,69 -> tile 0x80+n = sheet 6B).
        text = (ROOT / "Menu/menu_gfx_table.asm").read_text()
        m = re.search(r"OcarinaGFX:\s*(?:;.*\n\s*)?dw \$2CD4, \$2CD5, \$2CE4, \$2CE5", text)
        self.assertIsNotNone(m, "menu icon tiles changed: re-derive the offsets")
        for tile, off in ((0xD4, 0x540), (0xD5, 0x550), (0xE4, 0x640), (0xE5, 0x650)):
            self.assertEqual((tile - 0x80) * 16, off)

    def test_op_ocarina_without_scene_is_a_noop(self) -> None:
        fx = self._fixture()
        try:
            fx.ram[0x05] = 0x01
            fx.call_jsl(self.labels["Call_OpOcarina"], x=2, db=0x30)
            self.assertEqual(fx.reg_log, [])
        finally:
            fx.close()

    def _script(self, labels: dict[str, int], rom: bytes) -> bytes:
        start = labels["DreamPower_Script_courage"]
        end = labels["DreamPower_Script_end"]
        pc = ((start >> 16) & 0x7F) * 0x8000 + (start & 0x7FFF)
        return rom[pc:pc + (end - start)]

    def test_courage_script_order_and_prefix(self) -> None:
        new = self._script(self.labels, self.rom)
        old = self._script(self.old_labels, self.old_rom)
        # C1 scene: OpFall, Wait $40, Line C1 are byte-identical.
        self.assertEqual(new[:6], old[:6])
        ops = [(new[i], new[i + 1]) for i in range(0, len(new), 2)]
        names = [o for o, _ in ops]
        first = 0xBE  # C1 = $2C4 - $206
        self.assertEqual(ops[0], (0x0B, 0x00))
        self.assertEqual([a for o, a in ops if o == 0x02], [first, first + 1, first + 2], "C1, C2, C3 in order")
        order = [(o, a) for o, a in ops if o in (0x02, 0x0C, 0x0D, 0x0E)]
        self.assertEqual(
            order,
            [(2, first), (2, first + 1), (0x0C, 0), (0x0D, 1), (0x0C, 1), (0x0C, 2),
             (0x0D, 0), (0x0D, 2), (0x0E, 1), (2, first + 2), (0x0E, 0)],
        )
        # Link is hidden (OpBlade 2 puts him back at screen y $30) before the
        # C3 line, so its box opens at the bottom like C1/C2 (vanilla
        # $0ED287: Link y >= $78 puts the box at the top).
        self.assertLess(ops.index((0x0D, 2)), ops.index((2, first + 2)), "Link hidden before C3")
        self.assertEqual(names[-1], 0x04, "single exit last")
        self.assertLess(self.labels["DreamPower_Script_end"] - self.labels["DreamPower_Script"], 0xFF)

    def test_approved_text_verbatim(self) -> None:
        text = (ROOT / "Core/Generated/expanded_messages.asm").read_text()
        table = {i: chr(ord("A") + i) for i in range(26)}
        table.update({0x1A + i: chr(ord("a") + i) for i in range(26)})
        table.update({0x41: ".", 0x42: ",", 0x59: " ", 0x75: " / ", 0x76: " / "})
        for mid, want in APPROVED.items():
            m = re.search(rf"Message_{mid:X}:\n((?:  db .*\n)+)", text)
            self.assertIsNotNone(m, mid)
            data = [int(h, 16) for h in re.findall(r"\$([0-9A-Fa-f]{2})", m.group(1))]
            body = data[4:]  # $6B $02 $7A $03 header
            self.assertEqual(body[-2:], [0x7E, 0x7F])
            s = "".join(table[b] for b in body[:-2])
            self.assertEqual(s, want, hex(mid))


if __name__ == "__main__":
    unittest.main()

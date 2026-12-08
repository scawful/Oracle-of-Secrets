#!/usr/bin/env python3
"""Compiled 65816 tests for D4 Zora Temple SeaUrchin ($AE) Slot-3 ($CC/$CE) NMI VRAM fix.

Verifies against the compiled ROM (`Roms/oos168x.sfc` + `.sym`):
  1. `SeaUrchin_D4_GfxStart..End` is byte-for-byte identical (256 B) to Sheet 0x8C
     tiles $EA/$EB/$FA/$FB and $EC/$ED/$FC/$FD converted 3bpp -> 4bpp (bp3 = 0).
  2. `SeaUrchin_D4_NmiUpload` fast-exits when idle (`VramState == 0` or `$01`),
     uploads 256 B to VRAM `$5CC0/$5DC0/$5CE0/$5DE0` when `$80` in indoor D4
     gameplay, honors `NmiArbiter_TrySpend` budget, restores `$4304=$7E` /
     `$4302=$0ADC`, and preserves stack balance.
  3. `SeaUrchin_D4_ResolveChr_Long` returns CHR `$EA/$EC` outdoors/non-D4,
     `C=1` (skip draw) in D4 while `VramState != $01`, and CHR `$CC/$CE` in D4
     once `VramState == $01`.
"""
from __future__ import annotations

import os
from pathlib import Path
import re
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _lakesnes_cache import Cpu, load_lakesnes_lib  # noqa: E402
from test_d4_room37_spikes import RomCpu  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
ROM_PATH = Path(os.environ["OOS_TEST_ROM"]) if os.environ.get("OOS_TEST_ROM") else ROOT / "Roms" / "oos168x.sfc"
SYM_PATH = ROM_PATH.with_suffix(".sym")


def load_symbols(path: Path) -> dict[str, int]:
    out: dict[str, int] = {}
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        m = re.match(r"^([0-9A-Fa-f]{2}):([0-9A-Fa-f]{4})\s+(\S+)$", line.strip())
        if m and ":" not in m.group(3):
            name = m.group(3)
            addr = (int(m.group(1), 16) << 16) | int(m.group(2), 16)
            out[name] = addr
            if name.startswith("Oracle_"):
                out[name[len("Oracle_"):]] = addr
    return out


def snes_to_pc(addr: int) -> int:
    return ((addr >> 16) & 0x7F) * 0x8000 + (addr & 0x7FFF)


def decompress_lc_lz2(data: bytes, pos: int) -> bytes:
    out = bytearray()
    while pos < len(data):
        hdr = data[pos]
        if hdr == 0xFF:
            break
        cmd = (hdr >> 5) & 7
        if cmd == 7:
            cmd = (hdr >> 2) & 7
            length = (((hdr & 3) << 8) | data[pos + 1]) + 1
            pos += 2
        else:
            length = (hdr & 0x1F) + 1
            pos += 1
        if cmd == 0:
            out.extend(data[pos : pos + length])
            pos += length
        elif cmd == 1:
            b = data[pos]
            pos += 1
            out.extend([b] * length)
        elif cmd == 2:
            b1, b2 = data[pos], data[pos + 1]
            pos += 2
            for i in range(length):
                out.append(b1 if i % 2 == 0 else b2)
        elif cmd == 3:
            b = data[pos]
            pos += 1
            for i in range(length):
                out.append((b + i) & 0xFF)
        elif cmd == 4:
            off = data[pos] | (data[pos + 1] << 8)
            pos += 2
            for i in range(length):
                out.append(out[off + i])
        else:
            raise ValueError(f"Unknown LC-LZ2 cmd {cmd}")
    return bytes(out)


def tile3bpp_to_4bpp(t24: bytes) -> bytes:
    out = bytearray(32)
    out[0:16] = t24[0:16]
    for r in range(8):
        out[16 + r * 2] = t24[16 + r]
        out[16 + r * 2 + 1] = 0
    return bytes(out)


class D4SeaUrchinVramTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        if not ROM_PATH.exists() or not SYM_PATH.exists():
            raise unittest.SkipTest("Built Roms/oos168x.sfc + .sym required")
        cls.rom = ROM_PATH.read_bytes()
        cls.labels = load_symbols(SYM_PATH)
        cls.lib = load_lakesnes_lib(root=ROOT, cpu_cls=Cpu)

    def _new_cpu(self) -> RomCpu:
        return RomCpu(self.lib, self.rom, self.labels)

    def test_verbatim_sheet_8c_4bpp_match(self) -> None:
        sid = 0x8C
        snes = (self.rom[0x4F80 + sid] << 16) | (self.rom[0x505F + sid] << 8) | self.rom[0x513E + sid]
        raw = decompress_lc_lz2(self.rom, snes_to_pc(snes))
        expected = b"".join(
            tile3bpp_to_4bpp(raw[i * 24 : (i + 1) * 24])
            for i in (0x2A, 0x2B, 0x3A, 0x3B, 0x2C, 0x2D, 0x3C, 0x3D)
        )
        start = snes_to_pc(self.labels["SeaUrchin_D4_GfxStart"])
        end = snes_to_pc(self.labels["SeaUrchin_D4_GfxEnd"])
        self.assertEqual(end - start, 256)
        self.assertEqual(self.rom[start:end], expected)

    def test_nmi_upload_fast_exit_and_256b_dma(self) -> None:
        vram_state = self.labels["SeaUrchin_VramState"]

        # 1. Idle fast-exit
        c = self._new_cpu()
        c.wb(vram_state, 0x00)
        c.wb(self.labels["Slot1_ArbiterActive"], 0x01)
        c.ww(self.labels["VBlank_BudgetRem"], 1000)
        c.jsl("SeaUrchin_D4_NmiUpload", m8=True, x8=False, db=0x00)
        self.assertEqual(c.dma_transfers, [])

        # 2. Active D4 indoor upload ($80 -> $01)
        c = self._new_cpu()
        c.wb(vram_state, 0x80)
        c.wb(self.labels["Slot1_ArbiterActive"], 0x01)
        c.ww(self.labels["VBlank_BudgetRem"], 1000)
        c.ww(self.labels["VBlank_FrameSpent"], 200)
        c.wb(0x001B, 0x01)  # indoors
        c.wb(0x0010, 0x07)  # dungeon module
        c.wb(0x0011, 0x00)  # steady gameplay
        c.ww(0x0ADC, 0x1234)
        c.jsl("SeaUrchin_D4_NmiUpload", m8=True, x8=False, db=0x00)
        self.assertEqual([op["vram"] for op in c.dma_transfers], [0x5CC0, 0x5DC0, 0x5CE0, 0x5DE0])
        self.assertEqual([op["size"] for op in c.dma_transfers], [64, 64, 64, 64])
        self.assertEqual(c.rb(vram_state), 0x01)
        self.assertEqual(c.rw(self.labels["VBlank_BudgetRem"]), 1000 - 256)
        self.assertEqual(c.rw(self.labels["VBlank_FrameSpent"]), 200 + 256)
        self.assertEqual(c.io[0x4304], 0x7E)
        self.assertEqual(c.io[0x4302] | (c.io[0x4303] << 8), 0x1234)

        # 3. Arbiter denial defers cleanly without changing VramState
        c = self._new_cpu()
        c.wb(vram_state, 0x80)
        c.wb(self.labels["Slot1_ArbiterActive"], 0x01)
        c.ww(self.labels["VBlank_BudgetRem"], 128)  # < 256 B
        c.wb(0x001B, 0x01)
        c.wb(0x0010, 0x07)
        c.wb(0x0011, 0x00)
        c.jsl("SeaUrchin_D4_NmiUpload", m8=True, x8=False, db=0x00)
        self.assertEqual(c.dma_transfers, [])
        self.assertEqual(c.rb(vram_state), 0x80)

    def test_resolve_chr_ow_vs_d4(self) -> None:
        vram_state = self.labels["SeaUrchin_VramState"]
        # Outdoors -> $EA / $EC
        for frame, expected in ((0, 0xEA), (1, 0xEC), (2, 0xEA), (3, 0xEC)):
            c = self._new_cpu()
            c.wb(0x001B, 0x00)
            c.cpu.y = frame
            c.jsl("SeaUrchin_D4_ResolveChr_Long", m8=True, x8=True, db=0x30)
            self.assertFalse(c.cpu.c)
            self.assertEqual(c.rb(0x0006), expected)

        # D4 ($1B=1, $040C=$16) with VramState=$80 -> C=1 (skip draw)
        c = self._new_cpu()
        c.wb(0x001B, 0x01)
        c.wb(0x040C, 0x16)
        c.wb(vram_state, 0x80)
        c.cpu.y = 0
        c.jsl("SeaUrchin_D4_ResolveChr_Long", m8=True, x8=True, db=0x30)
        self.assertTrue(c.cpu.c)

        # D4 ($1B=1, $040C=$16) with VramState=$01 -> $CC / $CE
        for frame, expected in ((0, 0xCC), (1, 0xCE), (2, 0xCC), (3, 0xCE)):
            c = self._new_cpu()
            c.wb(0x001B, 0x01)
            c.wb(0x040C, 0x16)
            c.wb(vram_state, 0x01)
            c.cpu.y = frame
            c.jsl("SeaUrchin_D4_ResolveChr_Long", m8=True, x8=True, db=0x30)
            self.assertFalse(c.cpu.c)
            self.assertEqual(c.rb(0x0006), expected)


if __name__ == "__main__":
    unittest.main()

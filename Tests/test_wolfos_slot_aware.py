#!/usr/bin/env python3
"""Compiled-cart check (LakeSnes CPU + DMA/VRAM model): Wolfos art vs the Shrine of Courage switch tiles.

The Courage rooms keep the crystal-switch sheet ($C5) in Slot 3. It needs OAM tiles $E4/$E5/$F4/$F5,
which Wolfos frame 1's body used (art tiles $64/$65/$74/$75 of Data/graphics/sprites/ice_wolfos.4bpp,
VRAM bytes $BC80/$BCC0 and $BE80/$BEC0). The fix skips those four tiles in both Wolfos uploads
(blanked fast path and the 16-stage NMI stream) and copies the same ROM bytes to the free block
$8C/$8D/$9C/$9D, which frame 1 now draws.

Runs the compiled Wolfos_ApplyGraphics, Wolfos_NmiUpload (through the $008B25 NMI hook) and
Sprite_Wolfos_Draw of the cart named by OOS_TEST_ROM / OOS_TEST_SYM, with VRAM pre-filled with a
sentinel standing in for the Slot-3 sheet.

  test_switch_tiles_survive_*   FAILS on a master cart (the upload overwrites $E4/$E5/$F4/$F5)
  test_every_frame_draws_*      pixel check: each frame draws the same 8x8 pixels as the original art
  test_no_frame_draws_*         FAILS on a master cart (frame 1 draws the $E4 block)
Set OOS_WOLFOS_DUMP=<dir> to write the fast-path VRAM slice and the frame OAM for rendering.
"""
from __future__ import annotations

import os
import re
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from _test_rom import selected_rom  # noqa: E402
from test_midframe_nmi_uploads import (  # noqa: E402
    ADDR_NMI_8B50, INDOORS, INIDISPQ, ROOM_ID_HI, ROOM_ID_LO, WOLFOS_VRAM_STATE, MidframeDmaHarness,
)

ART = (REPO_ROOT / "Data/graphics/sprites/ice_wolfos.4bpp").read_bytes()
VRAM_BASE = 0xB000          # VRAM word $5800 -> OAM tile $80
SWITCH_TILES = (0xE4, 0xE5, 0xF4, 0xF5)
COPY_DEST = {0x8C: 0xE4, 0x8D: 0xE5, 0x9C: 0xF4, 0x9D: 0xF5}  # new OAM tile -> original OAM tile
RETURN_PC = 0x7000

# Original (pre-fix) .chr table of Sprite_Wolfos_Draw, per frame, in table order.
ORIGINAL_CHR = [
    [0xE0, 0xC0], [0xE4, 0xC4], [0xE6, 0xC6], [0xE2, 0xC2], [0xE8, 0xC8], [0xEA, 0xCA],
    [0xA2, 0xA0, 0x80, 0x82], [0xA4, 0xA6, 0x86, 0x84], [0x8A, 0xA8, 0xAA],
    [0xA2, 0xA0, 0x80, 0x82], [0xA4, 0xA6, 0x86, 0x84], [0x8A, 0xA8, 0xAA],
    [0xAC, 0xAE, 0x8E], [0xEC, 0xEE, 0xCE], [0xAC, 0xAE, 0x8E], [0xEC, 0xEE, 0xCE], [0xCC],
]


def parse_sym(path: Path) -> dict[str, int]:
    labels: dict[str, int] = {}
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        m = re.match(r"^([0-9A-Fa-f]{2}):([0-9A-Fa-f]{4})\s+(\S+)$", line.strip())
        if m:
            addr = (int(m.group(1), 16) << 16) | int(m.group(2), 16)
            name = m.group(3)
            labels[name] = addr
            if name.startswith("Oracle_"):
                labels.setdefault(name[len("Oracle_"):], addr)
    return labels


def tile_off(oam_tile: int) -> int:
    return VRAM_BASE + (oam_tile - 0x80) * 32


def block(vram: bytes, tile: int) -> bytes:
    """The 4 8x8 tiles of a 16x16 OAM object whose base tile is `tile`."""
    return b"".join(vram[tile_off(t):tile_off(t) + 32] for t in (tile, tile + 1, tile + 16, tile + 17))


def sentinel_vram() -> bytes:
    v = bytearray(0x10000)
    for i in range(0x1000):
        v[VRAM_BASE + i] = 0xA0 | ((i >> 5) & 0x0F) ^ (i & 0x1F)  # per-tile, never equals art by accident
    return bytes(v)


class WolfosSlotAwareTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        rom_path = selected_rom()
        if rom_path is None:
            raise unittest.SkipTest("OOS_TEST_ROM is not set")
        sym = Path(os.environ.get("OOS_TEST_SYM") or rom_path.with_suffix(".sym"))
        if not sym.is_file():
            raise unittest.SkipTest(f"symbol file missing: {sym}")
        cls.rom = rom_path.read_bytes()
        cls.labels = parse_sym(sym)
        pc = ((cls.labels["Wolfos_Art4bpp"] >> 16) & 0x7F) * 0x8000 + (cls.labels["Wolfos_Art4bpp"] & 0x7FFF)
        assert cls.rom[pc:pc + 4096] == ART, "cart Wolfos_Art4bpp differs from ice_wolfos.4bpp"
        cls.fast_vram = cls.load_fast()
        cls.stream_vram, cls.stream_dmas = cls.load_stream()

    # -- harness helpers -------------------------------------------------------------------
    @classmethod
    def harness(cls) -> MidframeDmaHarness:
        h = MidframeDmaHarness(cls.rom, cls.labels)
        h.vram[:] = sentinel_vram()
        h.put(INDOORS, 1)          # Shrine of Courage is a dungeon room
        h.put(ROOM_ID_LO, 0x32)
        h.put(ROOM_ID_HI, 0x00)
        return h

    @staticmethod
    def call_rts(h: MidframeDmaHarness, label: str, x: int = 4) -> None:
        entry = h.addr(label)
        sp = 0x01FF
        h.ram[sp], h.ram[sp - 1] = (RETURN_PC - 1) >> 8, (RETURN_PC - 1) & 0xFF
        c = h.cpu
        c.sp, c.x, c.y, c.a = sp - 2, x, 0, 0
        c.k, c.pc, c.db, c.dp = entry >> 16, entry & 0xFFFF, entry >> 16, 0
        c.mf = c.xf = True
        c.c = False
        for _ in range(200000):
            if c.pc == RETURN_PC and c.sp == sp:
                assert c.mf and c.xf, f"{label}: exit M/X changed"
                assert c.x == x, f"{label}: X not preserved ({c.x:04X})"
                if h.bad_hw_accesses:
                    raise AssertionError(f"bad hardware access {h.bad_hw_accesses}")
                return
            addr = (c.k << 16) | c.pc
            if addr in h.stubs:
                h.stubs[addr](h)
            h.lib.cpu_runOpcode(h.p)
        raise AssertionError(f"{label}: step limit")

    @classmethod
    def load_fast(cls) -> bytes:
        h = cls.harness()
        h.put(INIDISPQ, 0x80)
        cls.call_rts(h, "Wolfos_ApplyGraphics")
        assert h.get(WOLFOS_VRAM_STATE) == 0x01
        out = bytes(h.vram)
        h.close()
        return out

    @classmethod
    def load_stream(cls):
        h = cls.harness()
        h.put(INIDISPQ, 0x0F)
        cls.call_rts(h, "Wolfos_ApplyGraphics")
        assert h.get(WOLFOS_VRAM_STATE) == 0x80
        per_frame = []
        for _ in range(16):
            h.clear_monitors()
            cont = h.run_nmi_8b25(gamemode=0x09)
            assert cont == ADDR_NMI_8B50
            per_frame.append(list(h.dma_transfers))
        assert h.get(WOLFOS_VRAM_STATE) == 0x01
        out = bytes(h.vram)
        h.close()
        return out, per_frame

    @classmethod
    def draw_oam(cls, frame: int) -> list[tuple[int, int, int, int]]:
        h = cls.harness()
        prep, alloc = h.labels["Sprite_PrepOamCoord"], h.labels["Sprite_OAM_AllocateDeferToPlayer"]

        def prep_fn(hh):
            for a, v in ((0x00, 0x80), (0x01, 0), (0x02, 0x70), (0x03, 0)):
                hh.ram[a] = v
            hh.cpu.c = False

        def alloc_fn(hh):
            hh.ram[0x90], hh.ram[0x91], hh.ram[0x92], hh.ram[0x93] = 0x00, 0x08, 0x20, 0x0A

        h.stubs[prep], h.stubs[alloc] = prep_fn, alloc_fn
        x = 4
        h.ram[0x0DD0 + x] = 0x09
        h.ram[0x0D90 + x] = frame      # SprFrame (SprGfx = 0)
        h.ram[0x0DC0 + x] = 0
        cls.call_rts(h, "Sprite_Wolfos_Draw", x=x)
        out = []
        for i in range(8):
            b = h.ram[0x0800 + i * 4:0x0800 + i * 4 + 4]
            if b != bytes(4):
                out.append(tuple(b))
        h.close()
        return out

    # -- checks ----------------------------------------------------------------------------
    def assert_switch_tiles_kept(self, vram: bytes, how: str) -> None:
        sentinel = sentinel_vram()
        bad = [f"${t:02X}" for t in SWITCH_TILES
               if vram[tile_off(t):tile_off(t) + 32] != sentinel[tile_off(t):tile_off(t) + 32]]
        self.assertEqual(bad, [], f"{how}: Wolfos upload overwrote crystal-switch tiles {bad}")

    def test_switch_tiles_survive_blanked_fast_path(self) -> None:
        self.assert_switch_tiles_kept(self.fast_vram, "fast path")

    def test_switch_tiles_survive_nmi_stream(self) -> None:
        self.assert_switch_tiles_kept(self.stream_vram, "NMI stream")

    def test_fast_path_and_stream_leave_identical_vram(self) -> None:
        self.assertEqual(self.fast_vram, self.stream_vram)

    def test_other_art_tiles_uploaded_unchanged(self) -> None:
        skipped = {t - 0x80 for t in SWITCH_TILES}
        for i in range(128):
            got = self.fast_vram[VRAM_BASE + i * 32:VRAM_BASE + i * 32 + 32]
            if i in skipped:
                continue
            want = ART[i * 32:i * 32 + 32]
            if (i + 0x80) in COPY_DEST:  # copy destinations hold the moved tiles when the fix is present
                want = ART[(COPY_DEST[i + 0x80] - 0x80) * 32:][:32]
                if got != want and got == ART[i * 32:i * 32 + 32]:
                    continue  # legacy cart: destination block is plain (blank) art
            self.assertEqual(got, want, f"art tile ${i:02X} (OAM ${i + 0x80:02X})")

    def test_stream_budget_per_frame(self) -> None:
        for n, dmas in enumerate(self.stream_dmas):
            # Wolfos_NmiUpload asks NmiArbiter_TrySpend for 256 B; no stage may move more.
            self.assertEqual(sum(c for (_, _, c) in dmas), 256, f"stage {n}: {dmas}")

    def test_every_frame_draws_the_original_pixels(self) -> None:
        for frame, orig in enumerate(ORIGINAL_CHR):
            oam = self.draw_oam(frame)
            self.assertEqual(len(oam), len(orig), f"frame {frame} tile count")
            for vram, how in ((self.fast_vram, "fast"), (self.stream_vram, "stream")):
                got = sorted(block(vram, c) for (_, _, c, _) in oam)
                want = sorted(block(self.fast_vram_original(), c) for c in orig)
                self.assertEqual(got, want, f"frame {frame} ({how}): drawn pixels differ from the original art")

    def test_no_frame_draws_the_switch_tiles(self) -> None:
        protected = set(SWITCH_TILES)
        for frame in range(len(ORIGINAL_CHR)):
            for (_, _, c, _) in self.draw_oam(frame):
                covered = {c, c + 1, c + 16, c + 17}
                self.assertFalse(covered & protected, f"frame {frame} draws OAM ${c:02X} over switch tiles")

    @classmethod
    def fast_vram_original(cls) -> bytes:
        """VRAM as the unmodified art upload leaves it (every art tile at its own number)."""
        v = bytearray(0x10000)
        v[VRAM_BASE:VRAM_BASE + 0x1000] = ART
        return bytes(v)

    def test_dump_for_render(self) -> None:
        d = os.environ.get("OOS_WOLFOS_DUMP")
        if not d:
            self.skipTest("OOS_WOLFOS_DUMP not set")
        out = Path(d)
        out.mkdir(parents=True, exist_ok=True)
        (out / "vram_fast.bin").write_bytes(self.fast_vram[VRAM_BASE:VRAM_BASE + 0x1000])
        (out / "vram_sentinel.bin").write_bytes(sentinel_vram()[VRAM_BASE:VRAM_BASE + 0x1000])
        lines = []
        for f in (0, 1, 2):
            lines.append(f"frame {f}: " + " ".join(f"{x:02X},{y:02X},{c:02X},{p:02X}" for (x, y, c, p) in self.draw_oam(f)))
        (out / "oam.txt").write_text("\n".join(lines) + "\n")


if __name__ == "__main__":
    unittest.main()

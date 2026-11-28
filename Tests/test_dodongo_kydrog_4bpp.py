#!/usr/bin/env python3
"""Verification suite for King Dodongo ($92) & Captain Kydrog ($7B / $CB) 4BPP.

Covers:
  1. Generator & Yaze-editable parity (`build_king_dodongo_4bpp.py --check`,
     `build_kydrog_4bpp.py --check`) plus art invariants:
       - King Dodongo uses unified ALTTP donor poses across all phases with
         Volcanic Earth SP-5 palette (no loud orange / blue / purple), clean
         2,048 B Slot-2 pack (`$8C` zeroed, crimson maw `$AA`), 14,048 B master sheet.
       - Captain Kydrog uses all 15 SP-4 colors and has 0 detached small speck
         components (<=6 px, 4-connected) across all 18 `Sprite_KydrogBoss_Draw` frames.
  2. Manifest registration in `Data/graphics/yaze_editable_manifest.json`.
  3. Isolated ROM bank & WRAM bounds (`$70B400..$70FFFF`, `$719800..$71DFFF`,
     `$7F5AF0..$7F5AFF`, Bank `$34 <= $34BC00`, Bank `$69 <= $69C000`).
  4. Real 65816 CPU execution via LakeSNES (`Tests/_lakesnes_cache.py`):
       - Room `$00C8` King Dodongo NMI 256B/f DMA -> Slot 2 (`$5800..$5BFF`),
         SP-5 CGRAM sync, NmiArbiter yield/budget, sparkle hooks (`$1E:856B`, `$1E:86AE`),
         and clean SP-5 restore on room exit.
       - D7 Room `$00A4` KydrogBoss (24 stages -> Slots 2/1/3), SW `$80` KydrogNPC
         (8 stages -> Slot 1), SP-4 CGRAM load, and zero leftover palette bleed on restore.
"""
from __future__ import annotations

from collections import deque
import ctypes as C
import json
import os
from pathlib import Path
import re
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
TESTS_DIR = ROOT / "Tests"
GEN_DIR = ROOT / "Scripts" / "Generate"
for p in (TESTS_DIR, GEN_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from _lakesnes_cache import load_lakesnes_lib  # noqa: E402
import build_king_dodongo_4bpp as bkd  # noqa: E402
import build_kydrog_4bpp as bk  # noqa: E402


def _snes_to_pc(addr: int) -> int:
    bank, offset = (addr >> 16) & 0x7F, addr & 0xFFFF
    assert offset >= 0x8000, f"Not LoROM upper bank: ${addr:06X}"
    return (bank << 15) | (offset & 0x7FFF)


def _parse_symbols(path: Path) -> dict[str, int]:
    labels: dict[str, int] = {}
    for m in re.finditer(r"(?m)^([0-9A-Fa-f]{2}):([0-9A-Fa-f]{4})\s+(\S+)\s*$", path.read_text("utf-8")):
        labels[m[3]] = int(m[1] + m[2], 16)
    return labels


def _resolve_test_rom_and_sym() -> tuple[Path | None, Path | None]:
    env_rom = os.environ.get("OOS_TEST_ROM")
    env_sym = os.environ.get("OOS_TEST_SYM")
    if env_rom:
        rp = Path(env_rom)
        sp = Path(env_sym) if env_sym else rp.with_suffix(".sym")
        if rp.is_file() and sp.is_file():
            return rp, sp
    for rp, sp in (
        (Path("/tmp/oos-dodongo-kydrog-verify/candidate.sfc"), Path("/tmp/oos-dodongo-kydrog-verify/candidate.sym")),
        (ROOT / "Roms" / "oos168x.sfc", ROOT / "Roms" / "oos168x.sym"),
    ):
        if rp.is_file() and sp.is_file():
            labels = _parse_symbols(sp)
            if "Oracle_KingDodongo_Bank70Start" in labels and "Oracle_Kydrog_Bank71Start" in labels:
                return rp, sp
    return None, None


class Boss4bppCpuHarness:
    """LakeSNES 65816 CPU harness capturing PPU VRAM DMA and NmiArbiter calls."""

    def __init__(self, rom: bytes, labels: dict[str, int], lib):
        self.rom = rom
        self.labels = labels
        self.lib = lib
        self.ram = bytearray(0x20000)
        self.vram = bytearray(0x10000)
        self.vram_addr = 0
        self.vmain = 0x80
        self.ppu_regs: dict[int, int] = {}
        self.dma_src = 0
        self.dma_len = 0
        self.dma_count = 0
        self.stub_rtl: dict[int, object | None] = {}
        self.calls: list[str] = []

        self.read_cb = C.CFUNCTYPE(C.c_uint8, C.c_void_p, C.c_uint32)(lambda _, a: self.read(a))
        self.write_cb = C.CFUNCTYPE(None, C.c_void_p, C.c_uint32, C.c_uint8)(lambda _, a, v: self.write(a, v))
        self.idle_cb = C.CFUNCTYPE(None, C.c_void_p, C.c_bool)(lambda *_: None)
        self.p = lib.cpu_init(None, self.read_cb, self.write_cb, self.idle_cb)
        self.cpu = self.p.contents

        self._install_stubs()

    def addr(self, name: str) -> int:
        if name in self.labels:
            return self.labels[name]
        pref = f"Oracle_{name}"
        if pref in self.labels:
            return self.labels[pref]
        raise KeyError(name)

    def _install_stubs(self) -> None:
        self.arbiter_deny = False

        def try_spend(h):
            h.calls.append("NmiArbiter_TrySpend")
            h.cpu.c = self.arbiter_deny

        for sym_name in ("NmiArbiter_TrySpend",):
            if f"Oracle_{sym_name}" in self.labels or sym_name in self.labels:
                a = self.addr(sym_name)
                self.stub_rtl[a] = try_spend
                self.stub_rtl[a | 0x800000] = try_spend

        def pal_main_spr(h):
            h.calls.append("Palette_MainSpr")
            # Simulate vanilla SP-4 C1..C7 write into $7EC482..$7EC48E
            for idx in range(7):
                off = 0x7EC482 - 0x7E0000 + idx * 2
                val = 0x2100 + idx
                h.ram[off] = val & 0xFF
                h.ram[off + 1] = (val >> 8) & 0xFF
            h.cpu.mf = True
            h.cpu.xf = True

        def pal_aux3(h):
            h.calls.append("Palette_SpriteAux3")
            # Simulate vanilla SP-5 C1..C7 write into $7EC4A2..$7EC4AE
            for idx in range(7):
                off = 0x7EC4A2 - 0x7E0000 + idx * 2
                val = 0x1100 + idx
                h.ram[off] = val & 0xFF
                h.ram[off + 1] = (val >> 8) & 0xFF
            h.cpu.mf = True
            h.cpu.xf = True

        self.stub_rtl[0x1BEC9E] = pal_main_spr
        self.stub_rtl[0x9BEC9E] = pal_main_spr
        self.stub_rtl[0x1BEC77] = pal_aux3
        self.stub_rtl[0x9BEC77] = pal_aux3

        if "Oracle_Slot1_InvalidateAll" in self.labels:
            a = self.labels["Oracle_Slot1_InvalidateAll"]
            self.stub_rtl[a] = lambda h: h.calls.append("Slot1_InvalidateAll")
            self.stub_rtl[a | 0x800000] = lambda h: h.calls.append("Slot1_InvalidateAll")

    @staticmethod
    def _ram_off(a: int) -> int | None:
        bank = (a >> 16) & 0xFF
        lo = a & 0xFFFF
        if bank in (0x7E, 0x7F):
            return a - 0x7E0000
        if (bank & 0x7F) < 0x40 and lo < 0x2000:
            return lo
        return None

    def read(self, a: int) -> int:
        if a in self.stub_rtl:
            cb = self.stub_rtl[a]
            if cb is not None:
                cb(self)
            return 0x6B  # RTL
        off = self._ram_off(a)
        if off is not None:
            return self.ram[off]
        bank, lo = (a >> 16) & 0x7F, a & 0xFFFF
        if lo >= 0x8000:
            return self.rom[(bank << 15) | (lo & 0x7FFF)]
        return self.ppu_regs.get(lo, 0)

    def write(self, a: int, v: int) -> None:
        off = self._ram_off(a)
        if off is not None:
            self.ram[off] = v
            return
        bank, lo = (a >> 16) & 0x7F, a & 0xFFFF
        if bank < 0x40:
            self.ppu_regs[lo] = v
            if lo == 0x2115:
                self.vmain = v
            elif lo == 0x2116:
                self.vram_addr = (self.vram_addr & 0xFF00) | v
            elif lo == 0x2117:
                self.vram_addr = (self.vram_addr & 0x00FF) | (v << 8)
            elif lo == 0x4302:
                self.dma_src = (self.dma_src & 0xFFFF00) | v
            elif lo == 0x4303:
                self.dma_src = (self.dma_src & 0xFF00FF) | (v << 8)
            elif lo == 0x4304:
                self.dma_src = (self.dma_src & 0x00FFFF) | (v << 16)
            elif lo == 0x4305:
                self.dma_len = (self.dma_len & 0xFF00) | v
            elif lo == 0x4306:
                self.dma_len = (self.dma_len & 0x00FF) | (v << 8)
            elif lo == 0x420B and (v & 0x01):
                count = 0x10000 if self.dma_len == 0 else self.dma_len
                src_pc = _snes_to_pc(self.dma_src)
                dest_byte = (self.vram_addr & 0x7FFF) * 2
                self.vram[dest_byte : dest_byte + count] = self.rom[src_pc : src_pc + count]
                self.dma_count += 1

    def write_wram(self, addr: int, val: int) -> None:
        off = self._ram_off(addr)
        assert off is not None
        self.ram[off] = val & 0xFF

    def write_wram16(self, addr: int, val: int) -> None:
        self.write_wram(addr, val & 0xFF)
        self.write_wram(addr + 1, (val >> 8) & 0xFF)

    def read_wram(self, addr: int) -> int:
        off = self._ram_off(addr)
        assert off is not None
        return self.ram[off]

    def read_wram16(self, addr: int) -> int:
        return self.read_wram(addr) | (self.read_wram(addr + 1) << 8)

    def call_jsl(
        self,
        target: int,
        *,
        db: int = 0x30,
        m_flag: bool = True,
        x_flag: bool = True,
        a_reg: int = 0,
        x_reg: int = 0,
        y_reg: int = 0,
        max_steps: int = 12000,
    ) -> None:
        for flag in ("c", "z", "v", "n", "i", "d", "e", "waiting", "stopped", "irqWanted", "nmiWanted", "intWanted", "resetWanted"):
            setattr(self.cpu, flag, False)
        self.cpu.mf = m_flag
        self.cpu.xf = x_flag
        self.cpu.dp = 0
        self.cpu.db = db
        self.cpu.a = a_reg
        self.cpu.x = x_reg
        self.cpu.y = y_reg
        self.ram[0x01FF] = 0x06
        self.ram[0x01FE] = 0x70
        self.ram[0x01FD] = 0x00
        self.cpu.sp = 0x01FC
        self.cpu.k = (target >> 16) & 0xFF
        self.cpu.pc = target & 0xFFFF
        for _ in range(max_steps):
            if ((self.cpu.k << 16) | self.cpu.pc) == 0x067001:
                return
            self.lib.cpu_runOpcode(self.p)
        raise AssertionError(f"Exceeded {max_steps} steps at ${(self.cpu.k << 16) | self.cpu.pc:06X}")


class TestDodongoKydrog4bpp(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        rom_path, sym_path = _resolve_test_rom_and_sym()
        cls.rom = rom_path.read_bytes() if rom_path else None
        cls.labels = _parse_symbols(sym_path) if sym_path else {}
        cls.lib = load_lakesnes_lib(optional=True) if cls.rom is not None and cls.labels else None

    def test_01_dodongo_unified_source_and_volcanic_palette(self) -> None:
        bkd.check_all()

        raw_4bpp = bkd.OUT_4BPP.read_bytes()
        raw_slot2 = bkd.OUT_SLOT2.read_bytes()
        raw_pal = bkd.OUT_PAL.read_bytes()

        self.assertEqual(len(raw_4bpp), 14048)
        self.assertEqual(len(raw_slot2), 2048)
        self.assertEqual(len(raw_pal), 32)

        # Ensure accidental orange/blue/violet legacy words were completely replaced
        pal_words = [int.from_bytes(raw_pal[i : i + 2], "little") for i in range(0, 32, 2)]
        self.assertEqual(pal_words[0], 0x0000)
        for bad in (0x7B14, 0x5C92, 0x791A, 0x02BF, 0x11BD):
            self.assertNotIn(bad, pal_words, f"Accidental legacy color ${bad:04X} lingered in king_dodongo.pal")

        # Verify $8C in Slot 2 is 100% zero (no Helmasaur sparkles) and $AA has ember maw pixels
        s2_grid = bkd.build_slot2_grid()
        nonzero_8c = sum(1 for y in range(16) for x in range(96, 112) if s2_grid[y][x] != 0)
        self.assertEqual(nonzero_8c, 0, "Slot 2 tile $8C must be empty/sparkle-free")
        ember_aa = sum(1 for y in range(16, 32) for x in range(80, 96) if s2_grid[y][x] in (11, 12))
        self.assertGreater(ember_aa, 20, "Slot 2 tile $AA must contain crimson roaring maw pixels")

        # Verify sel-out warm umber/bone outline accents exist in sheet
        sheet = bkd.build_sheet_grid()
        used = {v for r in sheet for v in r if v != 0}
        self.assertEqual(used, set(range(1, 16)), "All 15 non-zero Volcanic palette indices should be active")

        # Verify kd_down_jaw (Down Roar) preserves upper skull dome, glowing eyes, & curved snout bridge above maw
        jaw_blk = next(b for b in bkd.DODONGO_BLOCKS if b.name == "kd_down_jaw")
        jaw_rows = [
            sheet[jaw_blk.sheet_y + dy][jaw_blk.sheet_x : jaw_blk.sheet_x + jaw_blk.width]
            for dy in range(jaw_blk.height)
        ]
        jaw_eye_px = sum(1 for dy in range(15, 18) for v in jaw_rows[dy] if v in (10, 12))
        jaw_snout_armor = sum(1 for dy in range(17, 21) for v in jaw_rows[dy][10:22] if v in (6, 7, 8))
        self.assertGreaterEqual(jaw_eye_px, 6, "Down Roar head must keep both glowing eyes visible")
        self.assertGreaterEqual(jaw_snout_armor, 16, "Down Roar must keep curved armored snout bridge over maw")
        # Slot 2 $8A bottom row (y=15, x=80..95) matches upper head seam row 15
        self.assertEqual(s2_grid[15][80:96], jaw_rows[15][:16])

    def test_02_kydrog_polish_all_15_colors_and_zero_specks(self) -> None:
        bk.check_all()

        raw_4bpp = bk.OUT_4BPP.read_bytes()
        raw_pal = bk.OUT_PAL.read_bytes()
        self.assertEqual(len(raw_4bpp), 6144)
        self.assertEqual(len(raw_pal), 32)

        _, _, after = bk.build_kydrog_grids()
        used = {v for r in after for v in r if v != 0}
        self.assertEqual(used, set(range(1, 16)), "All 15 non-zero Kydrog SP-4 colors must be used")

        # Parse all 18 OAM frames from kydrog_boss.asm and ensure zero small 4-connected specks
        txt = (ROOT / "Sprites" / "Bosses" / "kydrog_boss.asm").read_text("utf-8")
        m_body = txt[txt.index("Sprite_KydrogBoss_Draw:") :]

        def parse_vals(label: str) -> list[int]:
            part = m_body.split(label + "\n")[1]
            vals: list[int] = []
            for line in part.splitlines():
                s = line.split(";")[0].strip()
                if not s:
                    continue
                if s.startswith(".") or s == "}":
                    break
                if s.startswith("dw ") or s.startswith("db "):
                    for tok in s[3:].split(","):
                        tok = tok.strip()
                        v = int(tok[1:], 16) if tok.startswith("$") else int(tok)
                        if label in (".x_offsets", ".y_offsets") and tok.startswith("$") and v >= 0x8000:
                            v -= 0x10000
                        vals.append(v)
            return vals

        starts = parse_vals(".start_index")
        counts = parse_vals(".nbr_of_tiles")
        xs = parse_vals(".x_offsets")
        ys = parse_vals(".y_offsets")
        chrs = parse_vals(".chr")
        props = parse_vals(".properties")
        sizes = parse_vals(".sizes")
        self.assertEqual(len(starts), 18)

        for fid in range(18):
            st, n = starts[fid], counts[fid] + 1
            canvas = [[0] * 64 for _ in range(64)]
            for i in reversed(range(st, st + n)):
                ox, oy, cid, prop, sz = xs[i], ys[i], chrs[i], props[i], sizes[i]
                hf = bool(prop & 0x40)
                rel = cid - 0x40
                tx, ty = (rel & 0x0F) * 8, (rel >> 4) * 8
                tw = 16 if sz == 2 else 8
                for yy in range(tw):
                    for xx in range(tw):
                        sx = tx + (tw - 1 - xx if hf else xx)
                        sy = ty + yy
                        if 0 <= sy < 96 and 0 <= sx < 128 and after[sy][sx]:
                            canvas[32 + oy + yy][24 + ox + xx] = after[sy][sx]

            seen = [[False] * 64 for _ in range(64)]
            for y in range(64):
                for x in range(64):
                    if canvas[y][x] and not seen[y][x]:
                        q = deque([(x, y)])
                        seen[y][x] = True
                        cnt = 0
                        while q:
                            cx, cy = q.popleft()
                            cnt += 1
                            for nx, ny in ((cx + 1, cy), (cx - 1, cy), (cx, cy + 1), (cx, cy - 1)):
                                if 0 <= nx < 64 and 0 <= ny < 64 and canvas[ny][nx] and not seen[ny][nx]:
                                    seen[ny][nx] = True
                                    q.append((nx, ny))
                        self.assertGreater(cnt, 6, f"Kydrog frame {fid} still has a detached <=6px speck at ({x-24},{y-32})")

    def test_03_manifest_entries_registered(self) -> None:
        manifest = json.loads((ROOT / "Data" / "graphics" / "yaze_editable_manifest.json").read_text("utf-8"))
        entries = {e["id"]: e for e in manifest["assets"]}
        self.assertIn("king_dodongo", entries)
        self.assertIn("kydrog", entries)
        self.assertEqual(entries["king_dodongo"]["tile_layout"]["kind"], "block_map")
        self.assertEqual(entries["king_dodongo"]["tile_layout"]["compiled_bytes"], 14048)
        self.assertEqual(entries["king_dodongo"]["palette_spec"]["pal_file"], "Data/graphics/bosses/king_dodongo.pal")
        self.assertEqual(entries["kydrog"]["tile_layout"]["kind"], "linear_4bpp")
        self.assertEqual(entries["kydrog"]["tile_layout"]["compiled_bytes"], 6144)
        self.assertEqual(entries["kydrog"]["palette_spec"]["pal_file"], "Data/graphics/bosses/kydrog.pal")

    def test_04_rom_bank_and_wram_partitions(self) -> None:
        if not self.labels:
            self.skipTest("No candidate .sym found (set OOS_TEST_ROM / OOS_TEST_SYM)")

        # King Dodongo strictly in Bank $70 tail ($70B400..$70FFFF)
        self.assertEqual(self.labels["Oracle_KingDodongo_Bank70Start"], 0x70B400)
        self.assertLessEqual(self.labels["Oracle_KingDodongo_Bank70End"], 0x710000)

        # Captain Kydrog strictly in Bank $71 ($719800..$71DFFF) before Mermaid ($71E000)
        self.assertGreaterEqual(self.labels["Oracle_Kydrog_Bank71Start"], 0x719800)
        self.assertLessEqual(self.labels["Oracle_Kydrog_Bank71End"], 0x71E000)

        # Bank $34 and Bank $69 limits preserved
        self.assertLessEqual(self.labels["Oracle_Overworld_Bank34CodeEnd"], 0x34BC00)
        self.assertLessEqual(self.labels["Oracle_MidframeGuards_Bank69End"], 0x69C000)

        # WRAM strictly inside $7F5AF0..$7F5AFF
        wram_syms = (
            "Oracle_KingDodongo_VramState",
            "Oracle_KingDodongo_LastRoomLo",
            "Oracle_KingDodongo_LastRoomHi",
            "Oracle_KingDodongo_PalApplied",
            "Oracle_Kydrog4bpp_VramState",
            "Oracle_Kydrog4bpp_Mode",
            "Oracle_Kydrog4bpp_LastLocLo",
            "Oracle_Kydrog4bpp_LastLocHi",
            "Oracle_Kydrog4bpp_PalApplied",
            "Oracle_Kydrog4bpp_StageEnd",
        )
        addrs = [self.labels[s] for s in wram_syms]
        self.assertEqual(len(addrs), len(set(addrs)))
        for a in addrs:
            self.assertGreaterEqual(a, 0x7F5AF0)
            self.assertLessEqual(a, 0x7F5AFF)

    def test_05_lakesnes_king_dodongo_vram_palette_and_sparkles(self) -> None:
        if self.lib is None or self.rom is None:
            self.skipTest("LakeSNES or candidate ROM unavailable")

        h = Boss4bppCpuHarness(self.rom, self.labels, self.lib)

        # Enter Room $00C8 active dungeon gameplay
        h.write_wram(0x1B, 0x01)
        h.write_wram(0xA0, 0xC8)
        h.write_wram(0xA1, 0x00)
        h.write_wram(0x10, 0x07)
        h.write_wram(0x11, 0x00)

        h.call_jsl(h.addr("KingDodongo_EnsureLoaded"), a_reg=0x5A, x_reg=0x13, y_reg=0x27)
        # Verify register preservation
        self.assertEqual(h.cpu.a & 0xFF, 0x5A)
        self.assertEqual(h.cpu.x & 0xFF, 0x13)
        self.assertEqual(h.cpu.y & 0xFF, 0x27)

        self.assertEqual(h.read_wram(h.addr("KingDodongo_VramState")), 0x80)
        self.assertEqual(h.read_wram(h.addr("KingDodongo_PalApplied")), 0x01)
        self.assertGreater(h.read_wram(0x15), 0)

        expected_pal = bkd.OUT_PAL.read_bytes()[2:32]
        got_backup_pal = bytes(h.ram[0x7EC4A2 - 0x7E0000 : 0x7EC4A2 - 0x7E0000 + 30])
        got_live_pal = bytes(h.ram[0x7EC6A2 - 0x7E0000 : 0x7EC6A2 - 0x7E0000 + 30])
        self.assertEqual(got_backup_pal, expected_pal)
        self.assertEqual(got_live_pal, expected_pal)

        # Test NmiArbiter denial yields without advancing stage
        h.arbiter_deny = True
        h.call_jsl(h.addr("KingDodongo_NmiUpload"))
        self.assertFalse(h.cpu.c)
        self.assertEqual(h.read_wram(h.addr("KingDodongo_VramState")), 0x80)
        self.assertEqual(h.dma_count, 0)

        # Stream all 8 x 256B stages
        h.arbiter_deny = False
        for expected_stage in range(8):
            h.call_jsl(h.addr("KingDodongo_NmiUpload"))
            self.assertTrue(h.cpu.c, f"Stage {expected_stage} must execute DMA and return SEC")
        self.assertEqual(h.read_wram(h.addr("KingDodongo_VramState")), 0x01)
        self.assertEqual(h.dma_count, 8)
        self.assertEqual(h.ppu_regs[0x4304], 0x7E)
        self.assertEqual(h.ppu_regs[0x4302] | (h.ppu_regs[0x4303] << 8), 0x0ADC)

        # VRAM $5800..$5BFF word = byte offset 0xB000..0xB800
        self.assertEqual(bytes(h.vram[0xB000:0xB800]), bkd.OUT_SLOT2.read_bytes())

        # Sparkle hook checks in Room $00C8
        h.write_wram16(0x90, 0x0800)
        h.write_wram16(0x92, 0x0A20)
        h.call_jsl(h.addr("KingDodongo4bpp_EyeSparkleHook"))
        self.assertTrue(h.cpu.c, "EyeSparkleHook must return C=1 in Room $00C8")
        self.assertEqual(h.read_wram16(0x90), 0x0840)
        self.assertEqual(h.read_wram16(0x92), 0x0A30)

        h.call_jsl(h.addr("KingDodongo4bpp_CheckRoomC8"))
        self.assertTrue(h.cpu.c)

        # Outside Room $00C8: vanilla fallback & clean palette restore
        h.write_wram(0xA0, 0x25)
        h.call_jsl(h.addr("KingDodongo4bpp_CheckRoomC8"))
        self.assertFalse(h.cpu.c)
        h.call_jsl(h.addr("KingDodongo_RestorePalette"))
        self.assertEqual(h.read_wram(h.addr("KingDodongo_VramState")), 0x00)
        self.assertEqual(h.read_wram(h.addr("KingDodongo_PalApplied")), 0x00)
        # Upper 4BPP rows C8..C15 must be zeroed cleanly
        self.assertEqual(bytes(h.ram[0x7EC4B0 - 0x7E0000 : 0x7EC4B0 - 0x7E0000 + 16]), b"\x00" * 16)
        self.assertEqual(bytes(h.ram[0x7EC6B0 - 0x7E0000 : 0x7EC6B0 - 0x7E0000 + 16]), b"\x00" * 16)

    def test_06_lakesnes_kydrog_boss_npc_vram_and_zero_bleed(self) -> None:
        if self.lib is None or self.rom is None:
            self.skipTest("LakeSNES or candidate ROM unavailable")

        h = Boss4bppCpuHarness(self.rom, self.labels, self.lib)

        # 1. D7 Boss in Room $00A4 (Mode 2: 24 stages across Slots 2/1/3)
        h.write_wram(0x1B, 0x01)
        h.write_wram(0xA0, 0xA4)
        h.write_wram(0xA1, 0x00)
        h.write_wram(0x10, 0x07)
        h.write_wram(0x11, 0x00)

        h.call_jsl(h.addr("Kydrog4bpp_EnsureBossLoaded"))
        self.assertEqual(h.read_wram(h.addr("Kydrog4bpp_VramState")), 0x80)
        self.assertEqual(h.read_wram(h.addr("Kydrog4bpp_Mode")), 0x02)
        self.assertEqual(h.read_wram(h.addr("Kydrog4bpp_StageEnd")), 0x98)
        self.assertEqual(h.read_wram(h.addr("Kydrog4bpp_PalApplied")), 0x01)

        kydrog_pal = bk.OUT_PAL.read_bytes()[2:32]
        self.assertEqual(bytes(h.ram[0x7EC482 - 0x7E0000 : 0x7EC482 - 0x7E0000 + 30]), kydrog_pal)
        self.assertEqual(bytes(h.ram[0x7EC682 - 0x7E0000 : 0x7EC682 - 0x7E0000 + 30]), kydrog_pal)

        for _ in range(24):
            h.call_jsl(h.addr("Kydrog4bpp_NmiUpload"))
            self.assertTrue(h.cpu.c)
        self.assertEqual(h.read_wram(h.addr("Kydrog4bpp_VramState")), 0x01)
        self.assertEqual(h.dma_count, 24)
        self.assertEqual(h.ppu_regs[0x4304], 0x7E)
        self.assertEqual(h.ppu_regs[0x4302] | (h.ppu_regs[0x4303] << 8), 0x0ADC)

        kydrog_4bpp = bk.OUT_4BPP.read_bytes()
        # Slot 1 ($5400 -> 0xA800) = spr40, Slot 2 ($5800 -> 0xB000) = spr43, Slot 3 ($5C00 -> 0xB800) = spr47
        self.assertEqual(bytes(h.vram[0xA800:0xB000]), kydrog_4bpp[0x0000:0x0800])
        self.assertEqual(bytes(h.vram[0xB000:0xB800]), kydrog_4bpp[0x0800:0x1000])
        self.assertEqual(bytes(h.vram[0xB800:0xC000]), kydrog_4bpp[0x1000:0x1800])

        # Verify SP-4 restore preserves zero-page $00..$02 and zeroes C8..C15 with zero bleed
        h.write_wram(0x00, 0xAA)
        h.write_wram(0x01, 0xBB)
        h.write_wram(0x02, 0xCC)
        h.call_jsl(h.addr("Kydrog4bpp_RestorePalette"))
        self.assertEqual(h.read_wram(0x00), 0xAA)
        self.assertEqual(h.read_wram(0x01), 0xBB)
        self.assertEqual(h.read_wram(0x02), 0xCC)
        self.assertEqual(h.read_wram(h.addr("Kydrog4bpp_PalApplied")), 0x00)
        self.assertEqual(bytes(h.ram[0x7EC490 - 0x7E0000 : 0x7EC490 - 0x7E0000 + 16]), b"\x00" * 16)
        self.assertEqual(bytes(h.ram[0x7EC690 - 0x7E0000 : 0x7EC690 - 0x7E0000 + 16]), b"\x00" * 16)

        # 2. SW $80 Glade NPC (Mode 1: 8 stages spr43 -> Slot 1 $5400)
        h.vram = bytearray(0x10000)
        h.dma_count = 0
        h.write_wram(0x1B, 0x00)
        h.write_wram(0x8A, 0x80)
        h.write_wram(0x10, 0x09)
        h.write_wram(0x11, 0x00)
        h.write_wram(0x7EF300, 0x00)  # $7EF300 == 0 (encounter active)

        h.call_jsl(h.addr("Kydrog4bpp_EnsureNpcLoaded"), a_reg=0x01)
        self.assertEqual(h.read_wram(h.addr("Kydrog4bpp_Mode")), 0x01)
        self.assertEqual(h.read_wram(h.addr("Kydrog4bpp_StageEnd")), 0x88)
        for _ in range(8):
            h.call_jsl(h.addr("Kydrog4bpp_NmiUpload"))
            self.assertTrue(h.cpu.c)
        self.assertEqual(h.read_wram(h.addr("Kydrog4bpp_VramState")), 0x01)
        self.assertEqual(bytes(h.vram[0xA800:0xB000]), kydrog_4bpp[0x0800:0x1000])

        # Despawn ($7EF300 = 1) restores SP-4 cleanly
        h.write_wram(0x7EF300, 0x01)
        h.call_jsl(h.addr("Kydrog4bpp_EnsureNpcLoaded"), a_reg=0x01)
        self.assertEqual(h.read_wram(h.addr("Kydrog4bpp_PalApplied")), 0x00)
        self.assertEqual(bytes(h.ram[0x7EC690 - 0x7E0000 : 0x7EC690 - 0x7E0000 + 16]), b"\x00" * 16)


if __name__ == "__main__":
    unittest.main()

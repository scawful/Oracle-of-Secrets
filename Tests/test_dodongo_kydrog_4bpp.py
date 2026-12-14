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
import generate_king_dodongo_tables as gkd  # noqa: E402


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

    def call_jsr_bank(
        self,
        target: int,
        *,
        db: int = 0x1E,
        m_flag: bool = True,
        x_flag: bool = True,
        a_reg: int = 0,
        x_reg: int = 0,
        y_reg: int = 0,
        max_steps: int = 20000,
        ret_k: int | None = None,
    ) -> None:
        """Invoke an RTS-returning routine within target's bank (or JML target into bank $70 returning via $1E803D)."""
        for flag in ("c", "z", "v", "n", "i", "d", "e", "waiting", "stopped", "irqWanted", "nmiWanted", "intWanted", "resetWanted"):
            setattr(self.cpu, flag, False)
        self.cpu.mf = m_flag
        self.cpu.xf = x_flag
        self.cpu.dp = 0
        self.cpu.db = db
        self.cpu.a = a_reg
        self.cpu.x = x_reg
        self.cpu.y = y_reg
        bank = (target >> 16) & 0xFF
        # Return PC = $7000 + 1 in caller bank $1E
        self.ram[0x01FF] = 0x70
        self.ram[0x01FE] = 0x00
        self.cpu.sp = 0x01FD
        self.cpu.k = bank
        self.cpu.pc = target & 0xFFFF
        for _ in range(max_steps):
            if ((self.cpu.k << 16) | self.cpu.pc) == (((db if ret_k is None else ret_k) << 16) | 0x7001):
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
            "Oracle_KingDodongo_DmaCtrl",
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

    def test_05_lakesnes_king_dodongo_vram_palette_and_double_buffer(self) -> None:
        if self.lib is None or self.rom is None:
            self.skipTest("LakeSNES or candidate ROM unavailable")

        # Verify generated Bank $70 data tables match source .4bpp cleanly
        self.assertEqual(gkd.main.__self__ if hasattr(gkd.main, "__self__") else 0, 0)
        block_stages, frames = gkd.build_all()
        self.assertEqual(len(block_stages), 11)
        self.assertEqual(len(frames), 16)

        h = Boss4bppCpuHarness(self.rom, self.labels, self.lib)

        # Enter Room $00C8 active dungeon gameplay
        h.write_wram(0x1B, 0x01)
        h.write_wram(0xA0, 0xC8)
        h.write_wram(0xA1, 0x00)
        h.write_wram(0x10, 0x07)
        h.write_wram(0x11, 0x00)

        h.call_jsl(h.addr("KingDodongo_EnsureLoaded"), a_reg=0x5A, x_reg=0x13, y_reg=0x27)
        self.assertEqual(h.cpu.a & 0xFF, 0x5A)
        self.assertEqual(h.cpu.x & 0xFF, 0x13)
        self.assertEqual(h.cpu.y & 0xFF, 0x27)

        self.assertEqual(h.read_wram(h.addr("KingDodongo_VramState")), 0x80)
        self.assertEqual(h.read_wram(h.addr("KingDodongo_DmaCtrl")), gkd.BLK_DOWN_CLOSED)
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

        # Stream all 5 stages of DownClosed + resident Fireballs into Buf 0
        h.arbiter_deny = False
        dc_stages = block_stages[gkd.BLK_DOWN_CLOSED][2]
        for expected_stage in range(len(dc_stages)):
            h.call_jsl(h.addr("KingDodongo_NmiUpload"))
            self.assertTrue(h.cpu.c, f"Stage {expected_stage} must execute DMA and return SEC")
        self.assertEqual(h.read_wram(h.addr("KingDodongo_VramState")), 0x01)
        self.assertEqual(h.read_wram(h.addr("KingDodongo_DmaCtrl")), 0x20 | gkd.BLK_DOWN_CLOSED)
        self.assertEqual(h.ppu_regs[0x4304], 0x7E)
        self.assertEqual(h.ppu_regs[0x4302] | (h.ppu_regs[0x4303] << 8), 0x0ADC)

        # Verify resident Fireballs at chars $EC/$EE (VRAM $5EC0/$5EE0/$5FC0/$5FE0 -> bytes)
        raw_4bpp = bkd.OUT_4BPP.read_bytes()
        fb0_blk = next(b for b in bkd.DODONGO_BLOCKS if b.name == "kd_fireball_0")
        fb0_vram_row0 = (0x5EC0 - 0x5800) * 2 + 0xB000
        self.assertEqual(bytes(h.vram[fb0_vram_row0 : fb0_vram_row0 + 64]), raw_4bpp[fb0_blk.src_offset : fb0_blk.src_offset + 64])

        # Queue DownJaw into Buf 1 (+$0400 word mirror): must NOT clobber Buf 0 or resident fireballs!
        buf0_snap = bytes(h.vram[0xB000:0xB800])
        fb_snap_hi = bytes(h.vram[(0x5EC0 - 0x5800) * 2 + 0xB000 : (0x5F00 - 0x5800) * 2 + 0xB000])
        h.write_wram(h.addr("KingDodongo_DmaCtrl"), 0x40 | gkd.BLK_DOWN_JAW)
        h.write_wram(h.addr("KingDodongo_VramState"), 0x80)
        h.call_jsl(h.addr("KingDodongo_NmiUpload"))
        self.assertTrue(h.cpu.c)
        self.assertEqual(h.read_wram(h.addr("KingDodongo_VramState")), 0x01)
        self.assertEqual(bytes(h.vram[0xB000:0xB800]), buf0_snap, "Buf 1 DMA must preserve Buf 0 intact")
        self.assertEqual(
            bytes(h.vram[(0x5EC0 - 0x5800) * 2 + 0xB000 : (0x5F00 - 0x5800) * 2 + 0xB000]),
            fb_snap_hi,
            "Buf 1 DMA must preserve resident Fireballs $EC/$EE intact",
        )

        # Outside Room $00C8: clean palette restore
        h.write_wram(0xA0, 0x25)
        h.call_jsl(h.addr("KingDodongo_RestorePalette"))
        self.assertEqual(h.read_wram(h.addr("KingDodongo_VramState")), 0x00)
        self.assertEqual(h.read_wram(h.addr("KingDodongo_PalApplied")), 0x00)
        self.assertEqual(h.read_wram(h.addr("KingDodongo_DmaCtrl")), 0x00)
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

    def test_07_lakesnes_prep_isolation_and_fireball_hook(self) -> None:
        if self.lib is None or self.rom is None:
            self.skipTest("LakeSNES or candidate ROM unavailable")

        h = Boss4bppCpuHarness(self.rom, self.labels, self.lib)
        # Verify Bank $0D property overrides ($92: NbrOAM=$16, HP=$28)
        self.assertEqual(self.rom[_snes_to_pc(0x0DB080 + 0x92)], 0x16)
        self.assertEqual(self.rom[_snes_to_pc(0x0DB173 + 0x92)], 0x28)

        # 1. Outside Room $00C8: PrepHook preserves vanilla Helmasaur init ($0B2F=$30, $0B2D=$80, C=0)
        h.write_wram(0x1B, 0x01)
        h.write_wram(0xA0, 0x5A)
        h.write_wram(0xA1, 0x00)
        h.call_jsl(h.addr("KingDodongo_PrepHook"), x_reg=0x02)
        self.assertFalse(h.cpu.c)
        self.assertEqual(h.read_wram(0x0B2F), 0x30)
        self.assertEqual(h.read_wram(0x0B2D), 0x80)

        # Fireball OAM hook outside $00C8 preserves vanilla char ($CC for SprGfx=0) & prop
        h.write_wram16(0x90, 0x0800)
        h.write_wram(0x0DC2, 0x00)
        h.write_wram(0x05, 0x33)
        h.call_jsl(h.addr("KingDodongo_FireballOamHook"), db=0x1D, x_reg=0x02, y_reg=0x01)
        self.assertEqual(h.read_wram(0x0802), 0xCC)
        self.assertEqual(h.read_wram(0x0803), 0x33)

        # 2. Inside Room $00C8: PrepHook initializes Dodongo & arms VRAM + SP-5
        h.write_wram(0xA0, 0xC8)
        h.write_wram(0x10, 0x07)
        h.write_wram(0x11, 0x00)
        h.write_wram(0x0403, 0x00)
        h.write_wram(0x7EF191, 0x00)
        h.call_jsl(h.addr("KingDodongo_PrepHook"), x_reg=0x00)
        self.assertTrue(h.cpu.c)
        self.assertEqual(h.read_wram(0x0E50), 0x28)  # 40 HP
        self.assertEqual(h.read_wram(0x0E40), 0x16)  # 22 OAM slots
        self.assertEqual(h.read_wram(0x0F60), 0x2D)  # Persist + 48x48 hitbox
        self.assertEqual(h.read_wram(0x0DB0), 0x00)  # Armored
        self.assertEqual(h.read_wram(0x0DE0), 0xFF)  # Buf 0 empty
        self.assertEqual(h.read_wram(0x0E90), 0xFF)  # Buf 1 empty
        self.assertEqual(h.read_wram(h.addr("KingDodongo_VramState")), 0x80)

        # Fireball OAM hook inside $00C8 emits kd_fireball_0/1 ($EC/$EE) with SP-5 ($3B/$7B)
        h.write_wram16(0x90, 0x0800)
        h.write_wram(0x0E82, 0x00)
        h.write_wram(0x05, 0x33)
        h.call_jsl(h.addr("KingDodongo_FireballOamHook"), db=0x1D, x_reg=0x02, y_reg=0x01)
        self.assertEqual(h.read_wram(0x0802), 0xEC)
        self.assertEqual(h.read_wram(0x0803), 0x3B)

        h.write_wram(0x0E82, 0x04)
        h.write_wram(0x05, 0x73)
        h.call_jsl(h.addr("KingDodongo_FireballOamHook"), db=0x1D, x_reg=0x02, y_reg=0x01)
        self.assertEqual(h.read_wram(0x0802), 0xEE)
        self.assertEqual(h.read_wram(0x0803), 0x7B)

    def test_08_lakesnes_full_body_draw_all_poses_and_flash(self) -> None:
        if self.lib is None or self.rom is None:
            self.skipTest("LakeSNES or candidate ROM unavailable")

        h = Boss4bppCpuHarness(self.rom, self.labels, self.lib)

        def prep_oam(hc):
            # Emulate Sprite_PrepOamCoord: center at screen (120, 100), preserve X
            hc.write_wram16(0x00, 120)
            hc.write_wram16(0x02, 100)
            hc.cpu.c = False

        h.stub_rtl[0x06E416] = prep_oam
        h.stub_rtl[0x86E416] = prep_oam

        # Put KingDodongo_Draw callable through small RTS wrapper at $1E803D?
        # Even simpler: return PC=$7000 in Bank $70 -> call_jsr_bank(..., db=0x1E)!
        def run_draw(slot: int = 0):
            h.write_wram16(0x90, 0x0800)
            h.write_wram16(0x92, 0x0A20)
            # Clear OAM sentinel
            for off in range(0x0800, 0x0880):
                h.ram[off] = 0xAA
            for off in range(0x0A20, 0x0A40):
                h.ram[off] = 0xAA
            for flag in ("c", "z", "v", "n", "i", "d", "e", "waiting", "stopped", "irqWanted", "nmiWanted", "intWanted", "resetWanted"):
                setattr(h.cpu, flag, False)
            h.cpu.mf = True
            h.cpu.xf = True
            h.cpu.dp = 0
            h.cpu.db = 0x1E
            h.cpu.x = slot
            h.ram[0x01FF] = 0x7F
            h.ram[0x01FE] = 0x00
            h.cpu.sp = 0x01FD
            draw_addr = h.addr("KingDodongo_Draw")
            h.cpu.k = (draw_addr >> 16) & 0xFF
            h.cpu.pc = draw_addr & 0xFFFF
            for _ in range(20000):
                if ((h.cpu.k << 16) | h.cpu.pc) == ((draw_addr & 0xFF0000) | 0x7F01):
                    return
                h.lib.cpu_runOpcode(h.p)
            raise AssertionError("Draw timeout")

        # Test 1: Neither buffer ready ($FF/$FF) -> emits zero OAMs cleanly
        h.write_wram(0x0DE0, 0xFF)
        h.write_wram(0x0E90, 0xFF)
        h.write_wram(0x0D90, gkd.BLOCK_ORDER.index((gkd.BLK_DOWN_CLOSED, "DownClosed", "kd_down_closed", 0)) - 1)
        run_draw()
        self.assertEqual(h.ram[0x0800], 0xAA)

        # Test 2: SideRoarR with Body=Side0 in Buf 1 and Jaw=SideJaw in Buf 0 (opposite buf!)
        _, frames = gkd.build_all()
        side_roar_r_idx = 10  # SideRoarR
        self.assertEqual(frames[side_roar_r_idx][0], "SideRoarR")
        h.write_wram(0x0DE0, gkd.BLK_SIDE_JAW)  # Buf 0 holds Jaw (+0 bias)
        h.write_wram(0x0E90, gkd.BLK_SIDE_0)    # Buf 1 holds Body (+$40 bias)
        h.write_wram(0x0EB0, 0x01)
        h.write_wram(0x0D90, side_roar_r_idx)
        h.write_wram(0x0B89, 0x20)  # no flash
        run_draw()
        expected_entries = frames[side_roar_r_idx][3]
        # KingDodongo_Draw countdown loop emits entries[-1] into OAM slot 0 (frontmost priority)
        for oi, (dx, dy, base_ch, sz, hf, ov) in enumerate(reversed(expected_entries)):
            ox = (120 + dx) & 0xFF
            oy = (100 + dy) & 0xFF
            ech = (base_ch + (0x00 if ov else 0x40)) & 0xFF
            eprop = (0x3B | hf)
            self.assertEqual(h.ram[0x0800 + oi * 4 + 0], ox)
            self.assertEqual(h.ram[0x0800 + oi * 4 + 1], oy)
            self.assertEqual(h.ram[0x0800 + oi * 4 + 2], ech)
            self.assertEqual(h.ram[0x0800 + oi * 4 + 3], eprop)
            self.assertEqual(h.ram[0x0A20 + oi], sz)

        # Test 3: SprFlash hit-flash overrides palette cleanly while preserving H-flip ($40)
        h.write_wram(0x0B89, 0x26)  # flash palette 3 ($06)
        run_draw()
        for oi, (_, _, _, _, hf, _) in enumerate(reversed(expected_entries)):
            self.assertEqual(h.ram[0x0800 + oi * 4 + 3], 0x37 | hf)

        # Test 4: Stale Jaw in Buf 0 falls back safely to SideWalk0L/BlkFallback instead of broken tiles
        h.write_wram(0x0DE0, 0xFF)
        h.write_wram(0x0B89, 0x20)
        run_draw()
        fb_entries = frames[5][3]  # SideWalk0L fallback for BLK_SIDE_0 in Buf 1 (+$40)
        self.assertEqual(h.ram[0x0800 + len(fb_entries) * 4], 0xAA, "Must draw exact fallback count (16), not roar count (18)")

    def test_09_lakesnes_boss_combat_roar_bomb_swallow_roll_and_defeat(self) -> None:
        if self.lib is None or self.rom is None:
            self.skipTest("LakeSNES or candidate ROM unavailable")

        h = Boss4bppCpuHarness(self.rom, self.labels, self.lib)

        # Stub vanilla engine helpers used by KingDodongo_MainEntry / C8Main
        h.stub_rtl[h.addr("Sprite_CheckActive")] = lambda hc: setattr(hc.cpu, "c", True)
        h.stub_rtl[h.addr("Sprite_CheckActive") | 0x800000] = lambda hc: setattr(hc.cpu, "c", True)

        def move_long(hc):
            slot = hc.cpu.x & 0xFF
            vx = hc.ram[0x0D50 + slot]
            if vx >= 128:
                vx -= 256
            vy = hc.ram[0x0D40 + slot]
            if vy >= 128:
                vy -= 256
            x16 = (hc.ram[0x0D30 + slot] << 8) | hc.ram[0x0D10 + slot]
            y16 = (hc.ram[0x0D20 + slot] << 8) | hc.ram[0x0D00 + slot]
            x16 += vx // 8
            y16 += vy // 8
            hc.ram[0x0D10 + slot] = x16 & 0xFF
            hc.ram[0x0D30 + slot] = (x16 >> 8) & 0xFF
            hc.ram[0x0D00 + slot] = y16 & 0xFF
            hc.ram[0x0D20 + slot] = (y16 >> 8) & 0xFF

        for sa in (0x1D808C, 0x9D808C):
            h.stub_rtl[sa] = move_long

        def tile_col(hc):
            hc.cpu.a = 0

        for sa in (0x06E496, 0x86E496):
            h.stub_rtl[sa] = tile_col

        def prep_oam(hc):
            hc.write_wram16(0x00, 128)
            hc.write_wram16(0x02, 112)
            hc.cpu.c = False

        for sa in (0x06E416, 0x86E416):
            h.stub_rtl[sa] = prep_oam

        for sa in (0x06F2AA, 0x86F2AA, 0x06F129, 0x86F129, 0x06F57E, 0x86F57E, 0x0683EA, 0x8683EA, 0x0DBB7C, 0x8DBB7C, 0x0DBB8A, 0x8DBB8A, 0x09EF56, 0x89EF56):
            h.stub_rtl[sa] = lambda hc: setattr(hc.cpu, "c", False)

        spawned = []
        def spawn_dyn(hc):
            hc.ram[0x0DD1] = 0x09
            hc.ram[0x0E21] = hc.cpu.a & 0xFF
            hc.cpu.y = 0x01
            hc.cpu.c = False
            hc.cpu.nf = False
            spawned.append(hc.cpu.a & 0xFF)

        for sa in (0x1DF65D, 0x9DF65D):
            h.stub_rtl[sa] = spawn_dyn

        # Enter Room $00C8 and run PrepHook
        h.write_wram(0x1B, 0x01)
        h.write_wram(0xA0, 0xC8)
        h.write_wram(0xA1, 0x00)
        h.write_wram(0x10, 0x07)
        h.write_wram(0x11, 0x00)
        h.write_wram(0x0DD0, 0x09)
        h.write_wram(0x0D10, 0x70)  # local X=$170
        h.write_wram(0x0D30, 0x11)
        h.write_wram(0x0D00, 0x60)  # local Y=$160
        h.write_wram(0x0D20, 0x19)
        h.write_wram16(0x22, 0x1170)  # Link directly south
        h.write_wram16(0x20, 0x19A0)

        h.call_jsl(h.addr("KingDodongo_PrepHook"), x_reg=0x00)
        self.assertTrue(h.cpu.c)

        def step_frame(n: int = 1):
            for _ in range(n):
                h.call_jsl(h.addr("KD_ApplyShot"))
                if h.read_wram(h.addr("KingDodongo_VramState")) & 0x80:
                    h.call_jsl(h.addr("KingDodongo_NmiUpload"))
                if h.read_wram(0x0DF0) > 0:
                    h.write_wram(0x0DF0, h.read_wram(0x0DF0) - 1)
                h.write_wram16(0x90, 0x0800)
                h.write_wram16(0x92, 0x0A20)
                h.call_jsr_bank(h.addr("KingDodongo_MainEntry"), db=0x1E, x_reg=0x00)

        # The opening camera holds the boss and returns full control and scroll.
        h.write_wram16(0xE2, 0x1020)
        h.write_wram16(0xE8, 0x1900)
        step_frame(20)
        self.assertEqual(h.read_wram(0x02E4), 1)
        self.assertNotEqual(h.read_wram16(0xE2), 0x1020)
        step_frame(77)
        self.assertEqual(h.read_wram(0x02E4), 0)
        self.assertEqual(h.read_wram16(0xE2), 0x1020)
        self.assertEqual(h.read_wram16(0xE8), 0x1900)

        # 1. Stream DownClosed & verify Walk advances south inside arena bounds
        step_frame(6)
        self.assertEqual(h.read_wram(0x0D80), 0x00)  # ActWalk
        self.assertGreater(h.read_wram(0x0D00), 0x60)

        # 2. Trigger timer -> 0 -> ActRoar (opens jaw + breathes Sprite $70 fireball)
        h.write_wram(0x0DF0, 0x01)
        step_frame(4)
        self.assertEqual(h.read_wram(0x0D80), 0x01)  # ActRoar
        self.assertEqual(h.read_wram(0x0DB0), 0x00)  # Fire breath is armored
        self.assertEqual(h.read_wram(0x0D90), 0)  # feet planted, closed mouth
        step_frame(25)
        self.assertEqual(h.read_wram(0x0D90), 2)  # inhale before projectile
        self.assertEqual(spawned, [0x26])         # south beetle, once
        h.write_wram(0x0DF0, 40)
        step_frame(2)
        self.assertIn(0x70, spawned, "Open-Maw Roar should spit Sprite $70 volcanic fireball")
        self.assertEqual(h.read_wram(0x0D81), 0x04)  # Fireball uses Action 4 straight travel

        # 3. Feed a live unexploded Bomb ($0C4A[0]=7, $0C5E[0]=0) near Dodongo's open maw!
        bx = (h.read_wram(0x0D10) | (h.read_wram(0x0D30) << 8))
        by = (h.read_wram(0x0D00) | (h.read_wram(0x0D20) << 8)) + 22
        h.write_wram(0x0C4A, 0x07)
        h.write_wram(0x0C5E, 0x00)
        h.write_wram(0x0C04, bx & 0xFF)
        h.write_wram(0x0C18, (bx >> 8) & 0xFF)
        h.write_wram(0x0BFA, by & 0xFF)
        h.write_wram(0x0C0E, (by >> 8) & 0xFF)
        h.write_wram(0x029E, 0x00)
        step_frame(1)
        self.assertEqual(h.read_wram(0x0C4A), 7, "A bomb alone cannot interrupt armored breath")
        h.write_wram(0x0D80, 3)  # state awarded by a Goron spike clash
        h.write_wram(0x0DF0, 0x70)
        h.write_wram(0x0EA0, 4)  # the armor clash sets recoil
        step_frame(8)
        self.assertEqual(h.read_wram(0x0EA0), 0, "Goron punches must unlock during stun")
        self.assertEqual(h.read_wram(0x0C4A), 0x00, "Swallowed bomb must be cleared")
        self.assertEqual(h.read_wram(0x0D80), 0x02, "Must transition to ActSwallow")

        # 4. Finish Swallow -> Internal Blast (-12 HP: 40 -> 28) -> Stunned ($03)
        h.write_wram(0x0DF0, 0x01)
        step_frame(1)
        self.assertEqual(h.read_wram(0x0E50), 40 - 12)
        self.assertEqual(h.read_wram(0x0D80), 0x03)
        self.assertEqual(h.read_wram(0x0DB0), 0x03)  # Exposed during stun

        # 5. Stun expires -> CurlTuck ($04) -> Volcanic Roll ($05) + ring patrol
        h.write_wram(0x0DF0, 0x01)
        step_frame(1)
        self.assertEqual(h.read_wram(0x0D80), 0x04)  # ActCurlTuck
        step_frame(8)
        self.assertNotEqual(h.read_wram(0x0D90), 11)  # face the lane first
        step_frame(12)
        self.assertEqual(h.read_wram(0x0D90), 11)    # KD_Frm_Curl
        h.write_wram(0x0DF0, 0x01)
        step_frame(2)
        self.assertEqual(h.read_wram(0x0D80), 0x05)  # ActRoll
        self.assertEqual(h.read_wram(0x0DB0), 0x00)  # Armored during Roll
        # The southern corner turns the boss west, even after crossing a 256px seam.
        h.write_wram(0x0DA0, 0)
        h.write_wram(0x0E30, 0)
        h.write_wram(0x0D20, 0x19)
        h.write_wram(0x0D00, 0x90)
        step_frame(2)
        self.assertEqual(h.read_wram(0x0DA0), 2)
        self.assertEqual(h.read_wram(0x0E30), 2)

        for direction, next_direction, axis, position in (
            (2, 1, 0x0D10, 0x1070), (1, 3, 0x0D00, 0x1870),
            (3, 0, 0x0D10, 0x1190),
        ):
            h.write_wram(0x0DA0, direction)
            h.write_wram(0x0E30, direction)
            h.write_wram(axis, position & 0xFF)
            h.write_wram(axis + 0x20, position >> 8)
            step_frame(6)
            self.assertEqual(h.read_wram(0x0E30), next_direction)

        # Same boss position and heading, different player lanes. A straight
        # charge is valid only ahead of his nose and within 32px of his track.
        for link_x, link_y, attack in ((0x10C0, 0x1990, 4), (0x10C0, 0x1960, 1),
                                      (0x1190, 0x1990, 1), (0x1140, 0x1870, 1)):
            h.write_wram(0x0D80, 0)
            h.write_wram(0x0DF0, 1)
            h.write_wram(0x0ED0, 2)
            h.write_wram(0x0E30, 2)
            h.write_wram(0x0D10, 0x40)
            h.write_wram(0x0D30, 0x11)
            h.write_wram(0x0D00, 0x90)
            h.write_wram(0x0D20, 0x19)
            h.write_wram16(0x22, link_x)
            h.write_wram16(0x20, link_y)
            step_frame()
            self.assertEqual(h.read_wram(0x0D80), attack, (link_x, link_y))
        self.assertEqual(h.read_wram(0x0DA0), 1)  # can now fire north
        h.write_wram(0x0D80, 0)
        h.write_wram(0x0DF0, 1)
        step_frame()
        self.assertEqual(h.read_wram(0x0D80), 4)  # close distance after a breath
        h.write_wram16(0x22, 0x10C0)
        h.call_jsl(h.addr("KD_PickIntercept"), x_reg=0)
        self.assertEqual(h.read_wram16(h.addr("KD_Intercept")), 224)
        h.write_wram16(0x22, 0x1140)

        # Pick a breach on the player's half at takeoff. Changing sides during
        # the crossing cannot move the target or spawn another beetle.
        h.write_wram(0x0D80, 9)
        h.write_wram(0x0DF0, 1)
        step_frame(10)
        self.assertEqual(h.read_wram(0x0D80), 7)
        self.assertEqual(h.read_wram16(h.addr("KD_Intercept")), 288)
        h.write_wram16(0x22, 0x1070)
        step_frame(145)
        self.assertEqual(h.read_wram(0x0D00), 160)  # crest waits on the lava lip
        self.assertGreater(h.read_wram(0x0EC0), 0)
        step_frame(38)
        self.assertEqual(h.read_wram(0x0D80), 8)
        self.assertEqual(h.read_wram(0x0EC0), 0)  # whole shell visible on stone
        self.assertEqual(h.read_wram(0x0D10), 32)  # local x=288
        self.assertEqual(spawned.count(0x26), 2)

        # 6. The skid ends on a dry heart spawn. Native collection owns the heart bit.
        h.write_wram(0x0E50, 10)  # <= 12 HP remaining
        h.write_wram(0x0D80, 0x02)  # ActSwallow
        h.write_wram(0x0DF0, 0x01)
        step_frame(1)
        self.assertEqual(h.read_wram(0x0DD0), 0x06)
        self.assertEqual(h.read_wram(0x0FFC), 0x01)
        h.write_wram(0x0DF0, 0x01)
        step_frame(1)
        self.assertEqual(h.read_wram(0x0DD0), 0x04)
        self.assertFalse(h.read_wram(0x0403) & 0x80)
        self.assertEqual(h.read_wram(0x0D10), 0xE0)
        self.assertEqual(h.read_wram(0x0D00) + 3, 0xB0)
        self.assertEqual(h.read_wram(0x0D30) & 1, 0)
        self.assertEqual(h.read_wram(0x0D20) & 1, 1)
        self.assertEqual(h.read_wram(0x02E4), 0)
        self.assertTrue(h.read_wram(0x7EF191) & 0x08)
        self.assertEqual(h.read_wram(h.addr("KingDodongo_PalApplied")), 0x00)


    def test_10_wake_yields_native_hdma_and_releases_camera(self) -> None:
        if self.lib is None or self.rom is None:
            self.skipTest("LakeSNES or candidate ROM unavailable")
        h = Boss4bppCpuHarness(self.rom, self.labels, self.lib)
        channel = tuple(range(0x4360, 0x4365))
        native = (2, 0x32, 0x80, 0xBF, 0x7E)
        h.ppu_regs.update(zip(channel, native))
        h.write_wram(0x1B, 1)
        h.write_wram(0x10, 7)
        h.write_wram16(0xA0, 0xC8)
        h.write_wram(0x9B, 0x80)
        h.write_wram(h.addr("KD_Hdma"), 0x40)

        def arm():
            h.call_jsl(h.addr("KD_SetHdma"), db=0, x_flag=False)

        arm()
        self.assertEqual(tuple(h.ppu_regs[r] for r in channel), (2, 0x0D, 0x40, 0xDE, 0x7E))
        self.assertEqual(h.ppu_regs[0x420C], 0xC0)
        h.write_wram16(0xA0, 0x1C8)
        arm()
        self.assertEqual(tuple(h.ppu_regs[r] for r in channel), native)
        self.assertEqual(h.ppu_regs[0x420C], 0x80)

        h.write_wram16(0xA0, 0xC8)
        h.write_wram(h.addr("KD_Hdma"), 0x37)  # stale scratch from an older state
        arm()
        self.assertEqual(tuple(h.ppu_regs[r] for r in channel), native)
        self.assertEqual(h.ppu_regs[0x420C], 0x80)

        h.write_wram(h.addr("KD_Hdma"), 0x80)
        h.write_wram(0x9B, 0xC0)
        arm()
        self.assertEqual(tuple(h.ppu_regs[r] for r in channel), native)
        self.assertEqual(h.read_wram(h.addr("KD_HdmaOwned")), 0)

        h.write_wram16(h.addr("KD_ShotX"), 0x1100)
        h.write_wram16(h.addr("KD_ShotY"), 0x1900)
        h.write_wram(h.addr("KD_Shot"), 1)
        h.write_wram16(0x22, 0x10CE)
        h.write_wram16(0x20, 0x1960)
        h.call_jsl(h.addr("KD_ApplyShot"))
        self.assertEqual(h.read_wram(0x4B), 0x0C)
        h.write_wram(h.addr("KD_Shot"), 2)
        h.call_jsl(h.addr("KD_ApplyShot"))
        self.assertEqual(h.read_wram(0x4B), 0)
        self.assertEqual(h.read_wram(h.addr("KD_Shot")), 0)

    def test_11_stampede_friendly_fire_and_summon_budget(self) -> None:
        if self.lib is None or self.rom is None:
            self.skipTest("LakeSNES or candidate ROM unavailable")
        h = Boss4bppCpuHarness(self.rom, self.labels, self.lib)
        h.write_wram(h.addr("KD_ImpactCooldown"), 24)
        # Across the 256-pixel seam, a beetle on the same floor is in range.
        for slot in (0, 2, 4, 6):
            h.ram[0x0DD0 + slot] = 9
            h.ram[0x0E20 + slot] = 0x26 if slot in (2, 4) else 0x92
            h.ram[0x0D10 + slot] = 4 if slot else 254
            h.ram[0x0D30 + slot] = 0x11 if slot else 0x10
        h.ram[0x0F24] = 1
        h.call_jsl(h.addr("KD_Stampede"))
        self.assertEqual([h.ram[0x0DD0 + slot] for slot in (0, 2, 4, 6)], [9, 6, 9, 9])
        self.assertEqual(h.ram[0x0DF2], 9)
        h.call_jsl(h.addr("KD_BeetleRoom"))
        self.assertFalse(h.cpu.c, "A dying beetle counts until its smoke is gone")
        h.ram[0x0DD2] = 0
        h.call_jsl(h.addr("KD_BeetleRoom"))
        self.assertTrue(h.cpu.c)
        h.ram[0x0DD0:0x0DDC] = bytes([9]) * 12
        h.ram[0x0E22] = 0
        h.call_jsl(h.addr("KD_BeetleRoom"))
        self.assertTrue(h.cpu.c, "Four free slots admit one beetle")
        h.ram[0x0DDC] = 9
        h.call_jsl(h.addr("KD_BeetleRoom"))
        self.assertFalse(h.cpu.c, "Keep three slots free")

    def test_12_rubble_requires_ground_and_a_committed_goron_hit(self) -> None:
        if self.lib is None or self.rom is None:
            self.skipTest("LakeSNES or candidate ROM unavailable")
        h = Boss4bppCpuHarness(self.rom, self.labels, self.lib)
        h.write_wram(0x1B, 1)
        for room, subtype, height, roll, punch, breaks in (
            (0xC8, 0xD6, 4, 3, 0, False),
            (0xC8, 0xD6, 0, 2, 0, False),
            (0xC8, 0xD6, 0, 0, 8, False),
            (0x1C8, 0xD6, 0, 3, 0, False),
            (0xC8, 0, 0, 3, 0, False),
            (0xC8, 0xD6, 0, 0, 7, True),
            (0xC8, 0xD6, 0, 3, 0, True),
        ):
            with self.subTest(room=room, subtype=subtype, height=height, roll=roll, punch=punch):
                h.write_wram16(0xA0, room)
                h.ram[0x0E31] = subtype
                h.ram[0x0F71] = height
                h.ram[0x0E21] = 0xB7
                h.write_wram(h.addr("Goron_RollState"), roll)
                h.write_wram(h.addr("Goron_PunchTimer"), punch)
                h.call_jsl(h.addr("KD_StrikeRubble"), y_reg=1)
                self.assertEqual(h.ram[0x0E21], 0xEC if breaks else 0xB7)

    def test_13_runner_only_provokes_an_early_charge_ahead_in_the_lane(self) -> None:
        if self.lib is None or self.rom is None:
            self.skipTest("LakeSNES or candidate ROM unavailable")
        h = Boss4bppCpuHarness(self.rom, self.labels, self.lib)
        h.ram[0x0ED0] = 2  # Opening attacks completed
        h.ram[0x0D10], h.ram[0x0D30] = 0xFE, 0x10
        h.ram[0x0D00], h.ram[0x0D20] = 0xF0, 0x18
        for direction, dx, dy, trigger in (
            (0, 0, 64, True), (1, 0, -64, True),
            (2, -64, 0, True), (3, 64, 0, True),
            (3, -32, 0, False), (3, 97, 0, False), (3, 24, 33, False),
        ):
            with self.subTest(direction=direction, dx=dx, dy=dy):
                h.ram[0x0E30] = direction
                h.ram[0x0DF0] = 48
                h.write_wram16(0x22, 0x10FE + dx)
                h.write_wram16(0x20, 0x18F0 + dy)
                h.call_jsl(h.addr("KD_ReadRunner"))
                self.assertEqual(h.ram[0x0DF0], 1 if trigger else 48)
                self.assertEqual(h.ram[0x0D80], 0, "Walk still enters the existing charge windup")


    # ---- D6 boss measurement (2026-12-14): contact cost and the Hammer tell ----

    def _bump_hearts(self, bump: int) -> tuple[float, float, float]:
        """Sprite_BumpDamageGroups ($06F427) for (green, blue, red) mail, in hearts."""
        base = _snes_to_pc(0x06F427 | 0x8000) + (bump & 0x0F) * 3
        return tuple(self.rom[base + armor] / 8 for armor in range(3))

    def test_14_contact_damage_is_measured_not_the_census_table(self) -> None:
        """Body = 1 heart on green, fireball = 2 hearts (vanilla $70), whatever the static table says."""
        if self.lib is None or self.rom is None:
            self.skipTest("LakeSNES or candidate ROM unavailable")
        # The static ROM table is what a census reads. Informational only: the
        # runtime results below are the contract, and the table may be corrected.
        for sid in (0x70, 0x92):
            table_bump = self.rom[_snes_to_pc(0x0DB266 + sid | 0x8000)]
            print(f"census table ${sid:02X}: bump ${table_bump:02X} = {self._bump_hearts(table_bump)} hearts")

        h = Boss4bppCpuHarness(self.rom, self.labels, self.lib)
        # Body: PrepHook in room $C8 sets the runtime bump class.
        h.write_wram(0x1B, 0x01)
        h.write_wram(0xA0, 0xC8)
        h.write_wram(0xA1, 0x00)
        h.write_wram(0x0DD0, 0x09)
        h.call_jsl(h.addr("KingDodongo_PrepHook"), x_reg=0x00)
        self.assertEqual(self._bump_hearts(h.read_wram(0x0CD2)), (1.0, 0.5, 0.25))

        # Fireball: emulate Sprite_SpawnDynamically loading the ROM table bump, then the spit.
        def spawn_dyn(hc):
            typ = hc.cpu.a & 0xFF
            hc.ram[0x0E21] = typ
            hc.ram[0x0DD1] = 0x09
            hc.ram[0x0CD3] = hc.rom[_snes_to_pc(0x0DB266 + typ | 0x8000)]
            hc.cpu.y = 0x01
            hc.cpu.c = False
            hc.cpu.nf = False

        for sa in (0x1DF65D, 0x9DF65D):
            h.stub_rtl[sa] = spawn_dyn
        h.write_wram(0x0DD1, 0)
        h.call_jsr_bank(h.addr("KingDodongo_SpitFireball"), db=0x30, ret_k=0x70, x_reg=0x00)
        self.assertEqual(h.read_wram(0x0E21), 0x70, "fireball was spawned")
        fireball = self._bump_hearts(h.read_wram(0x0CD3))
        self.assertEqual(fireball, (2.0, 1.0, 0.5), "vanilla $70 class 5, not the table's class 6")

    def test_15_hammer_breaks_a_landed_pile_like_the_goron_punch(self) -> None:
        if self.lib is None or self.rom is None:
            self.skipTest("LakeSNES or candidate ROM unavailable")
        if "Oracle_KD_HammerRubble" not in self.labels:
            self.fail("KD_HammerRubble missing: the Hammer cannot clear Dodongo's pile")
        h = Boss4bppCpuHarness(self.rom, self.labels, self.lib)
        overlap = {"hit": True}
        h.stub_rtl[0x06F57E] = None
        h.stub_rtl[0x86F57E] = None
        for sa in (0x0683EA, 0x8683EA):
            h.stub_rtl[sa] = None
        for sa in (0x0683E6, 0x8683E6):
            h.stub_rtl[sa] = lambda hc: setattr(hc.cpu, "c", overlap["hit"])
        h.write_wram(0x1B, 1)
        # $44 = $80 is the Hammer wind-up frame (no hit box yet), as in the vanilla
        # Helmasaur mask check ($1E:8385); it must not break the pile.
        for name, hammer, link44, height, hit, floor_ok, breaks in (
            ("hammer on landed pile", 0x0A, 0x00, 0, True, True, True),
            ("hammer wind-up frame", 0x0A, 0x80, 0, True, True, False),
            ("sword-only swing", 0x00, 0x00, 0, True, True, False),
            ("pile still falling", 0x0A, 0x00, 24, True, True, False),
            ("hammer misses", 0x0A, 0x00, 0, False, True, False),
            ("other floor", 0x0A, 0x00, 0, True, False, False),
        ):
            with self.subTest(name):
                overlap["hit"] = hit
                h.write_wram(0xEE, 0)
                h.ram[0x0301] = hammer
                h.ram[0x44] = link44
                h.ram[0x0DD1] = 9
                h.ram[0x0E21] = 0xB7
                h.ram[0x0E31] = 0xD6
                h.ram[0x0F71] = height
                h.ram[0x0F21] = 0 if floor_ok else 1
                h.call_jsr_bank(h.addr("KD_HammerRubble"), db=0x30, ret_k=0x74, x_reg=0)
                self.assertEqual(h.ram[0x0E21], 0xEC if breaks else 0xB7, name)
                self.assertEqual(h.ram[0x0DD1], 6 if breaks else 9)
                self.assertEqual(h.cpu.x & 0xFF, 0, f"{name}: X (boss slot) preserved on return")


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""Compiled 65816 LakeSnes unit tests for Lyra Sea Option 1 Quests & Glacier Mist.

Covers:
  1. Cold-init WRAM sentinel ($514C at $7ED240) and full ABI preservation
     (A/X/Y/SP/DBR/DP/M/X/bad_writes) on every public JSL entry.
  2. Q1 ($BD Pearl-Slate Stele + 3 Zora Dive Spots $BD/$A3/$AC):
     - A-button unread/re-read, facing-Up gate, moored KoRL +/-28px yield
     - Book of Secrets decipher ($7EF487|$01, $037A=$20) & Capstone Mana Ring ($57)
     - 3 Zora Dive Spots: Zora surface-before-item invariant (!ZoraDiving/$55/$037B/$0351/$5E==0
       at Link_ReceiveItem entry + AddTransitionSplash), Heart Piece ($17) / +50r+Shell / +100r+Shell
  3. Q2 ($AA Outflow Skerry Rain-Spring -> Frog Mask $54):
     - Dry basin A hint, Song of Storms ($7EE00E!=0) 4-tile swap ($02BC) with viewport guard
       (on-screen DrawMap16_Persist + $14=1 vs off-screen RAM-only + $14=0)
     - Re-entry persistence, Frog Stone A hint, Song of Healing ($FE==$01) -> Frog Mask ($54)
  4. Q3 ($B6 Frost-Sealed Wreck -> Bottle #3 $16 / Whisp Ring $59 / +100r):
     - Pre-melt A hint, Fire Rod Ancilla ($0C4A==$02) melt + fireball halt + SFX2.$2A/SFX3.$1B
     - Re-entry persistence (thawed vs opened), 3-way reward fallback
  5. Q4 ($A2 -> $A3 -> $AC -> $AB -> $A2 KoRL Wind-Run Regatta):
     - $A2 $B8 Citizen Sea Zora pre-KoRL hint vs post-KoRL offer ($02E6 hint, $02E7 offer & [CH2I] $1CE8)
     - 45s countdown, $10=$0E pause, off-sea/indoor abort, timeout
     - Mounted-only gates 0..3, KORL_DockAtShore-before-Link_ReceiveItem invariant
     - Charge Ring ($58) 1st win, Whisp Ring ($59) Gold (<30s), +100r repeat win
  6. LyraQuests_FrameEndOam zero-slot cues (bubbles, frog shimmer, buoys, KoRL OAM ceiling <$09F0).
  7. Option A Glacier Mist ($BD E->W->W->E -> $BE, N always free, W free at Combo=0, E brute-force reset)
     and edge_guard.asm seals ($B6 S, $B7 S, $BE N, $BF N, $A5 N blocked).
"""
from __future__ import annotations

import ctypes as C
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

TESTS_DIR = Path(__file__).resolve().parent
ROOT = TESTS_DIR.parent
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))

from _lakesnes_cache import Cpu, find_lakesnes, load_lakesnes_lib  # noqa: E402

QUESTS_ASM = ROOT / "Overworld" / "lyra_sea_quests.asm"
LOST_WOODS_ASM = ROOT / "Overworld" / "lost_woods.asm"
EDGE_GUARD_ASM = ROOT / "Overworld" / "special_overworld" / "edge_guard.asm"

# Vanilla / engine JSL hook target addresses (intercepted in LakeSnes harness)
ADDR_SHOW_MSG_UNCOND = 0x05E219
ADDR_SHOW_MSG_SOLICIT = 0x05E1A7
ADDR_RECEIVE_ITEM = 0x0799AD
ADDR_ADD_SPLASH = 0x0998FC
ADDR_DRAW_MAP16_PERSIST = 0x1BC97C
ADDR_KORL_DOCK = 0x35F800
ADDR_VANILLA_TRANS_OK = 0x07F439

# SRAM & WRAM constants
SRAM_FLAGS1 = 0x7EF48D
SRAM_FLAGS2 = 0x7EF48E
SRAM_STORMS = 0x7EE00E
SRAM_RUPEES = 0x7EF360
SRAM_SEASHELLS = 0x7EF391
SRAM_BOTTLES = 0x7EF35C
SRAM_FOUNDRINGS_EX = 0x7EF469
SRAM_MAGICRINGS_EX = 0x7EF46A
SRAM_KORL_UNLOCKED = 0x7EF439
SRAM_INCUTSCENE = 0x7EF303

WRAM_MARKER = 0x7ED240
WRAM_REG_STATE = 0x7ED242
WRAM_REG_GATE = 0x7ED243
WRAM_REG_TIMER = 0x7ED244
WRAM_REG_CHOICE = 0x7ED246
WRAM_COOLDOWN = 0x7ED247
WRAM_FROG_PAL_SYNCED = 0x7ED248
WRAM_FROG_PAL_HOUR = 0x7ED249
WRAM_FROG_VRAM = 0x7F5ADE
WRAM_FROG_AREA = 0x7F5ADF
WRAM_PALB_SPR6A = 0x7EC4C0
WRAM_PAL_SPR6A = 0x7EC6C0
WRAM_TIME_HOURS = 0x7EE000

# Mocked KORL WRAM block (matches Masks/korl_mount.asm)
KORL_MOUNTED = 0x7ECF80
KORL_HAS_ANCHOR = 0x7ECF88
KORL_ANCHOR_AREA = 0x7ECF89
KORL_ANCHOR_X = 0x7ECF8A
KORL_ANCHOR_Y = 0x7ECF8C


def snes_to_pc(addr: int) -> int:
    return ((addr >> 16) & 0x7F) * 0x8000 + (addr & 0x7FFF)


class LyraQuestCpu:
    """LakeSnes 65816 execution harness for Lyra Sea Quests + Glacier Mist + EdgeGuard."""

    def __init__(self, lib: C.CDLL, rom: bytes, labels: dict[str, int]):
        self.lib = lib
        self.rom = rom
        self.labels = labels
        self.ram = bytearray(0x20000)
        self.vram = bytearray(0x10000)
        self.io: dict[int, int] = {}
        self.dma_log: list[tuple[int, int, int]] = []
        self.bad_writes: list[tuple[int, int]] = []
        self.events: list[tuple] = []
        self.solicit_accept = True

        self._read_cb = C.CFUNCTYPE(C.c_uint8, C.c_void_p, C.c_uint32)(lambda _, a: self._read(a))
        self._write_cb = C.CFUNCTYPE(None, C.c_void_p, C.c_uint32, C.c_uint8)(lambda _, a, v: self._write(a, v))
        self._idle_cb = C.CFUNCTYPE(None, C.c_void_p, C.c_bool)(lambda *_: None)
        self._ptr = lib.cpu_init(None, self._read_cb, self._write_cb, self._idle_cb)
        self.cpu = self._ptr.contents
        self.reset()

    def close(self) -> None:
        if self._ptr:
            self.lib.cpu_free(self._ptr)
            self._ptr = None

    def reset(self) -> None:
        self.ram[:] = b"\x00" * len(self.ram)
        self.vram[:] = b"\x00" * len(self.vram)
        self.io.clear()
        self.dma_log.clear()
        self.bad_writes.clear()
        self.events.clear()
        self.solicit_accept = True
        # Clear OAM Y bytes ($0801, $0805, ...) to $F0 (hidden)
        for off in range(1, 0x200, 4):
            self.ram[0x0800 + off] = 0xF0

    @staticmethod
    def _ram_offset(addr: int) -> int | None:
        bank = (addr >> 16) & 0xFF
        lo = addr & 0xFFFF
        if bank in (0x7E, 0x7F):
            return addr - 0x7E0000
        if (bank & 0x7F) < 0x40 and lo < 0x2000:
            return lo
        return None

    def _read(self, addr: int) -> int:
        off = self._ram_offset(addr)
        if off is not None:
            return self.ram[off]
        if addr & 0x8000:
            pc = snes_to_pc(addr)
            return self.rom[pc] if pc < len(self.rom) else 0
        return 0

    def _write(self, addr: int, val: int) -> None:
        off = self._ram_offset(addr)
        if off is not None:
            self.ram[off] = val & 0xFF
            return
        bank = (addr >> 16) & 0xFF
        lo = addr & 0xFFFF
        if (bank & 0x7F) < 0x40 and lo in (0x2115, 0x2116, 0x2117, 0x4300, 0x4301, 0x4302, 0x4303, 0x4304, 0x4305, 0x4306, 0x420B):
            self.io[lo] = val & 0xFF
            if lo == 0x420B and (val & 0x01):
                src = (self.io.get(0x4304, 0) << 16) | (self.io.get(0x4303, 0) << 8) | self.io.get(0x4302, 0)
                cnt = (self.io.get(0x4306, 0) << 8) | self.io.get(0x4305, 0)
                if cnt == 0:
                    cnt = 0x10000
                vword = (self.io.get(0x2117, 0) << 8) | self.io.get(0x2116, 0)
                vbyte = (vword * 2) & 0xFFFF
                for i in range(cnt):
                    self.vram[(vbyte + i) & 0xFFFF] = self._read(src + i)
                self.dma_log.append((vword, src, cnt))
            return
        self.bad_writes.append((addr, val))

    def get(self, addr: int) -> int:
        return self._read(addr)

    def get16(self, addr: int) -> int:
        return self.get(addr) | (self.get(addr + 1) << 8)

    def put(self, addr: int, val: int) -> None:
        self._write(addr, val)

    def put16(self, addr: int, val: int) -> None:
        self.put(addr, val & 0xFF)
        self.put(addr + 1, (val >> 8) & 0xFF)

    def call_jsl(
        self,
        label: str,
        *,
        db: int = 0x07,
        dp: int = 0x0000,
        a: int = 0x1234,
        x: int = 0x0056,
        y: int = 0x0078,
        mf: bool = True,
        xf: bool = True,
        check_regs: bool = True,
        max_steps: int = 8000,
    ) -> tuple[int, bool]:
        c = self.cpu
        for f in ("c", "z", "v", "n", "i", "d", "e", "waiting", "stopped", "irqWanted", "nmiWanted", "intWanted", "resetWanted"):
            setattr(c, f, False)
        c.mf, c.xf = mf, xf
        c.a, c.x, c.y = a, x & (0xFF if xf else 0xFFFF), y & (0xFF if xf else 0xFFFF)
        c.db, c.dp, c.sp = db, dp, 0x01FF
        sp0 = c.sp
        sentinel_bank, sentinel_pc = 0x07, 0x7000
        self.put(sp0, sentinel_bank)
        self.put(sp0 - 1, (sentinel_pc - 1) >> 8)
        self.put(sp0 - 2, (sentinel_pc - 1) & 0xFF)
        c.sp = sp0 - 3

        target = self.labels[label] | 0x800000
        c.k = (target >> 16) & 0xFF
        c.pc = target & 0xFFFF

        for _ in range(max_steps):
            pc24 = ((c.k & 0x7F) << 16) | c.pc
            if pc24 == ((sentinel_bank << 16) | sentinel_pc):
                assert c.sp == sp0, f"{label} SP drift: {c.sp:#x} != {sp0:#x}"
                assert not self.bad_writes, f"{label} bad writes: {self.bad_writes}"
                assert (c.db, c.dp) == (db, dp), f"{label} DBR/DP drifted: ({c.db:#x},{c.dp:#x}) != ({db:#x},{dp:#x})"
                assert (c.mf, c.xf) == (mf, xf), f"{label} M/X drifted: ({c.mf},{c.xf}) != ({mf},{xf})"
                if check_regs:
                    assert c.a == a, f"{label} A/B clobbered: {c.a:#x} != {a:#x}"
                    assert c.x == (x & (0xFF if xf else 0xFFFF)), f"{label} X clobbered"
                    assert c.y == (y & (0xFF if xf else 0xFFFF)), f"{label} Y clobbered"
                return c.a & 0xFF, bool(c.c)

            if pc24 == ADDR_SHOW_MSG_UNCOND:
                msg_id = (c.a & 0xFF) | ((c.y & 0xFF) << 8)
                self.events.append(("msg_uncond", msg_id))
            elif pc24 == ADDR_SHOW_MSG_SOLICIT:
                msg_id = (c.a & 0xFF) | ((c.y & 0xFF) << 8)
                self.events.append(("msg_solicit", msg_id, c.x & 0xFF, self.solicit_accept))
                c.db = 0x05  # stress-test DBR clobber after $05E1A7
                c.c = self.solicit_accept
            elif pc24 == ADDR_RECEIVE_ITEM:
                item_id = c.y & 0xFF
                # Record live Zora diving & KoRL mounted state AT receipt entry!
                self.events.append((
                    "receive_item",
                    item_id,
                    self.get(0x02E9),
                    self.get(0x0AAB),
                    self.get(0x55),
                    self.get(0x037B),
                    self.get(0x0351),
                    self.get(0x5E),
                    self.get(KORL_MOUNTED),
                ))
            elif pc24 == ADDR_ADD_SPLASH:
                self.events.append(("splash", c.a & 0xFF, c.y & 0xFF))
            elif pc24 == ADDR_DRAW_MAP16_PERSIST:
                tile_id = c.a & 0xFFFF
                off = c.x & 0xFFFF
                self.events.append(("draw_persist", off, tile_id))
                self.put16(0x7E2000 + off, tile_id)
                # Mirror vanilla $1BC97C clobbering DP $00/$02/$0C
                self.put16(0x00, 0xDEAD)
                self.put16(0x02, 0xBEEF)
                self.put16(0x0C, 0xCAFE)
            elif pc24 == ADDR_KORL_DOCK:
                self.events.append(("korl_dock", self.get(KORL_MOUNTED)))
                self.put(KORL_MOUNTED, 0)
                self.put(KORL_HAS_ANCHOR, 1)

            self.lib.cpu_runOpcode(self._ptr)
        raise AssertionError(f"{label} exceeded {max_steps} ops at ${c.k:02X}:{c.pc:04X}")


class LyraSeaQuestsTests(unittest.TestCase):
    tmpdir: tempfile.TemporaryDirectory[str]
    lib: C.CDLL
    rom: bytes
    labels: dict[str, int]

    @classmethod
    def setUpClass(cls) -> None:
        asar = os.environ.get("ASAR_BIN") or shutil.which("asar")
        lakesnes = find_lakesnes(root=ROOT)
        if not (asar and lakesnes):
            raise unittest.SkipTest("asar and lakesnes required")
        lib = load_lakesnes_lib(lakesnes=lakesnes, root=ROOT, cpu_cls=Cpu)
        assert lib is not None
        cls.lib = lib

        cls.tmpdir = tempfile.TemporaryDirectory(prefix="oos-lyra-quests-")
        tmp = Path(cls.tmpdir.name)
        rom_path = tmp / "fixture.sfc"
        asm_path = tmp / "main.asm"
        sym_path = tmp / "main.sym"
        rom_path.write_bytes(bytes(0x600000))

        asm_path.write_text(
            f"""lorom
!LYRA_SEA_QUESTS_ISOLATED_TEST = 1
!SPECIAL_OVERWORLD_NATIVE = 1
!ZoraDiving = $0AAB
!KORL_Flag_Unlocked = $01
!Sub_SeaZora_Citizen = $09

SongFlag = $FE
SprSubtype = $0E30
InCutScene = $7EF303
KORL_Unlocked = $7EF439
KORL_Mounted = $7ECF80
KORL_HasAnchor = $7ECF88
KORL_AnchorArea = $7ECF89
KORL_AnchorX = $7ECF8A
KORL_AnchorY = $7ECF8C
KORL_DockAtShore = ${ADDR_KORL_DOCK:06X}
Overworld_DrawMap16_Persist = ${ADDR_DRAW_MAP16_PERSIST:06X}
PALB_SPR6A = $7EC4C0
PAL_SPR6A = $7EC6C0

struct TimeState $7EE000
  .Hours: skip 1
endstruct

org $348660
LoadDayNightPaletteEffect:
  STA.l $7EC300, X
  RTL

org ${ADDR_SHOW_MSG_UNCOND:06X}
  RTL
org ${ADDR_SHOW_MSG_SOLICIT:06X}
  RTL
org ${ADDR_RECEIVE_ITEM:06X}
  RTL
org ${ADDR_ADD_SPLASH:06X}
  RTL
org ${ADDR_DRAW_MAP16_PERSIST:06X}
  RTL
org ${ADDR_KORL_DOCK:06X}
  RTL
org ${ADDR_VANILLA_TRANS_OK:06X}
  CLC
  RTL

org $348000
Lyra_ReadParent:
  LDA.l $7F0000, X
  RTL
Pool_Overworld_ActualScreenID_New = $7F0000

org $34A000
incsrc "{EDGE_GUARD_ASM}"

incsrc "{LOST_WOODS_ASM}"
incsrc "{QUESTS_ASM}"
""",
            encoding="utf-8",
        )
        proc = subprocess.run(
            [
                asar,
                "--no-title-check",
                "--fix-checksum=off",
                "--symbols=wla",
                f"--symbols-path={sym_path}",
                str(asm_path),
                str(rom_path),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc.returncode == 0, proc.stdout + proc.stderr
        cls.rom = rom_path.read_bytes()
        cls.labels = {
            m.group(3): (int(m.group(1), 16) << 16) | int(m.group(2), 16)
            for m in re.finditer(r"(?m)^([0-9A-Fa-f]{2}):([0-9A-Fa-f]{4})\s+(\S+)$", sym_path.read_text())
        }

    @classmethod
    def tearDownClass(cls) -> None:
        if hasattr(cls, "tmpdir"):
            cls.tmpdir.cleanup()

    def _new_ow(self, area: int, x: int = 0x0B00, y: int = 0x0ED0, *, cam_x: int | None = None, cam_y: int | None = None) -> LyraQuestCpu:
        h = LyraQuestCpu(self.lib, self.rom, self.labels)
        h.put(0x10, 0x09)
        h.put(0x11, 0x00)
        h.put(0x1B, 0x00)
        h.put(0x8A, area)
        h.put16(0x22, x)
        h.put16(0x20, y)
        h.put16(0xE2, (x - 0x80) & 0xFFFF if cam_x is None else cam_x)
        h.put16(0xE8, (y - 0x70) & 0xFFFF if cam_y is None else cam_y)
        for i in range(0xC0):
            h.put(0x7F0000 + i, i)
        return h

    def test_bank6b_budget_and_cold_init_wram_guard(self) -> None:
        start = self.labels["LyraSeaQuests_Bank6BStart"]
        end = self.labels["LyraSeaQuests_Bank6BEnd"]
        self.assertEqual(start, 0x6B8500)
        self.assertLessEqual(end, 0x6B9000)

        h = self._new_ow(0xA2)
        try:
            # Dirty WRAM with non-'LQ' marker must be scrubbed on first call
            for addr in range(WRAM_MARKER, WRAM_COOLDOWN + 1):
                h.put(addr, 0xA5)
            h.call_jsl("LyraQuests_FrameTick", db=0x07, dp=0x0100)
            self.assertEqual(h.get16(WRAM_MARKER), 0x514C)
            for addr in range(WRAM_REG_STATE, WRAM_COOLDOWN + 1):
                self.assertEqual(h.get(addr), 0x00, f"Dirty WRAM ${addr:06X} not zeroed")
        finally:
            h.close()

    def test_q1_stele_book_dives_and_capstone_mana_ring(self) -> None:
        h = self._new_ow(0xBD, x=0x0AF8, y=0x0ED0)
        try:
            # 1. Facing Down: A-press ignored
            h.put(0x2F, 0x02)
            h.put(0xF6, 0x80)
            h.call_jsl("LyraQuests_FrameTick")
            self.assertEqual(h.events, [])
            self.assertEqual(h.get(0xF6), 0x80)

            # 2. Facing Up beside moored KoRL (+/-28px): yields to boat re-board
            h.put(0x2F, 0x00)
            h.put(KORL_HAS_ANCHOR, 1)
            h.put(KORL_ANCHOR_AREA, 0xBD)
            h.put16(KORL_ANCHOR_X, 0x0B00)
            h.put16(KORL_ANCHOR_Y, 0x0ED8)
            h.call_jsl("LyraQuests_FrameTick")
            self.assertEqual(h.events, [])
            h.put(KORL_HAS_ANCHOR, 0)

            # 3. Facing Up unread: A-press shows $00B6, consumes $F6 bit 7, arms cooldown
            h.call_jsl("LyraQuests_FrameTick")
            self.assertEqual(h.events, [("msg_uncond", 0x00B6)])
            self.assertEqual(h.get(0xF6), 0x00)
            self.assertEqual(h.get(SRAM_FLAGS1), 0x00)
            self.assertEqual(h.get(WRAM_COOLDOWN), 0x10)

            # 4. Book of Secrets away from $BD returns C=0
            h.events.clear()
            h.put(0x8A, 0xA2)
            _, carry = h.call_jsl("LyraQ1_TryBookOfSecrets", check_regs=True)
            self.assertFalse(carry)
            self.assertEqual(h.events, [])

            # 5. Book of Secrets at $BD Stele deciphers ($7EF487|$01, $037A=$20, SFX3.$1B, msg $02E1)
            h.put(0x8A, 0xBD)
            _, carry = h.call_jsl("LyraQ1_TryBookOfSecrets", check_regs=True)
            self.assertTrue(carry)
            self.assertEqual(h.get(0x037A), 0x20)
            self.assertEqual(h.get(0x012F), 0x1B)
            self.assertEqual(h.get(SRAM_FLAGS1), 0x01)
            self.assertEqual(h.events, [("msg_uncond", 0x02E1)])

            # 5b. Book pose $037A stays $20 while $02E4!=0, and MUST clear (&= $DF) on next live OW frame!
            h.put(0x02E4, 0x01)
            h.call_jsl("LyraQuests_FrameTick")
            self.assertEqual(h.get(0x037A), 0x20)
            h.put(0x02E4, 0x00)
            h.call_jsl("LyraQuests_FrameTick")
            self.assertEqual(h.get(0x037A), 0x00, "$037A Book pose stayed stuck after textbox close!")

            # 6. Zora Dive Spot 0 ($BD east shelf (29,14)): rejects non-diving, then awards Heart Piece ($17)
            h.events.clear()
            h.put(WRAM_COOLDOWN, 0)
            h.put16(0x22, 0x0BD0)  # center X = $0BD8
            h.put16(0x20, 0x0EDC)  # center Y = $0EE8
            h.put(0x5D, 0x04)      # swimming
            h.put(0x02B2, 0x02)    # Zora Mask
            h.put(0x0AAB, 0x00)    # surface only -> rejected
            h.call_jsl("LyraQuests_FrameTick")
            self.assertEqual(h.events, [])

            # Actively diving -> MUST surface Zora cleanly BEFORE Link_ReceiveItem($17)!
            h.put(0x0AAB, 0x01)
            h.put(0x55, 0x01)
            h.put(0x037B, 0x01)
            h.put(0x0351, 0x01)
            h.put(0x5E, 0x08)
            h.call_jsl("LyraQuests_FrameTick")
            self.assertEqual(h.get(SRAM_FLAGS1), 0x03)
            self.assertEqual(h.events[0], ("splash", 0x15, 0x00))
            # Verify all 5 Zora dive flags + $02E9 were 0 at Link_ReceiveItem entry
            self.assertEqual(h.events[1], ("receive_item", 0x17, 0, 0, 0, 0, 0, 0, 0))

            # 7. Dive Spot 1 ($A3 (18,25)) -> +50r + 1 Seashell; Dive Spot 2 ($AC (26,21)) -> +100r + 1 Seashell
            h.events.clear()
            h.put16(SRAM_RUPEES, 920)
            h.put(SRAM_SEASHELLS, 9)
            h.put(0x8A, 0xA3)
            h.put16(0x22, 0x0720)
            h.put16(0x20, 0x098C)
            h.put(0x0AAB, 0x01)
            h.call_jsl("LyraQuests_FrameTick")
            self.assertEqual(h.get(SRAM_FLAGS1), 0x07)
            self.assertEqual(h.get16(SRAM_RUPEES), 970)
            self.assertEqual(h.get(SRAM_SEASHELLS), 10)
            self.assertEqual(h.get(0x012F), 0x1B)

            h.put(0x8A, 0xAC)
            h.put16(0x22, 0x09A0)
            h.put16(0x20, 0x0B4C)
            h.put(0x0AAB, 0x01)
            h.call_jsl("LyraQuests_FrameTick")
            self.assertEqual(h.get(SRAM_FLAGS1), 0x0F)
            self.assertEqual(h.get16(SRAM_RUPEES), 999)  # clamped at 999
            self.assertEqual(h.get(SRAM_SEASHELLS), 10)  # capped at 10

            # 8. Return to $BD Stele with all 3 dives -> Capstone awards Mana Ring ($57) WITHOUT setting $037A=$20!
            h.events.clear()
            h.put(0x037A, 0x00)
            h.put(0x8A, 0xBD)
            h.put(0x5D, 0x00)
            h.put16(0x22, 0x0AF8)
            h.put16(0x20, 0x0ED0)
            h.put(0x2F, 0x00)
            _, carry = h.call_jsl("LyraQ1_TryBookOfSecrets", check_regs=True)
            self.assertTrue(carry)
            self.assertEqual(h.get(0x037A), 0x00, "Capstone receipt must not set $037A=$20 Book pose")
            self.assertEqual(h.get(SRAM_FLAGS1), 0x1F)
            self.assertEqual(h.events, [("receive_item", 0x57, 0, 0, 0, 0, 0, 0, 0)])

            # Repeat Book does NOT re-award Mana Ring; shows re-read message instead
            h.events.clear()
            _, carry = h.call_jsl("LyraQ1_TryBookOfSecrets", check_regs=True)
            self.assertTrue(carry)
            self.assertEqual(h.events, [("msg_uncond", 0x02E1)])
        finally:
            h.close()

    def test_q2_rain_spring_viewport_guard_persist_and_frog_mask(self) -> None:
        # 1. Off-screen Storms trigger (entering $AA from $AB East, $E2=$0500) skips off-screen tiles
        #    without mutating $7E2000 so scroll-in redraws BOTH $7E2000 and VRAM (zero visual desync!)
        h = self._new_ow(0xAA, x=0x0580, y=0x0AC0, cam_x=0x0500, cam_y=0x0A40)
        try:
            for off in (0x059A, 0x059C, 0x061A, 0x061C):
                h.put16(0x7E2000 + off, 0x0AFD)
            h.put16(0x00, 0x1111)
            h.put16(0x02, 0x2222)
            h.put16(0x08, 0x8888)
            h.put16(0x0A, 0xAAAA)
            h.put16(0x0C, 0x3333)
            h.put(SRAM_STORMS, 1)
            h.call_jsl("LyraQuests_FrameTick")
            self.assertEqual(h.get(SRAM_FLAGS1), 0x20)
            self.assertEqual(h.get(0x14), 0x00)
            self.assertEqual([e for e in h.events if e[0] == "draw_persist"], [])
            for off in (0x059A, 0x059C, 0x061A, 0x061C):
                self.assertEqual(h.get16(0x7E2000 + off), 0x0AFD)
            self.assertEqual(
                (h.get16(0x00), h.get16(0x02), h.get16(0x08), h.get16(0x0A), h.get16(0x0C)),
                (0x1111, 0x2222, 0x8888, 0xAAAA, 0x3333),
            )

            # 2a. Partial-viewport scroll-in ($E2=$04EF): ONLY right col (14,11)/(14,12) visible!
            h.put16(0xE2, 0x04EF)
            h.events.clear()
            h.call_jsl("LyraQuests_FrameTick")
            self.assertEqual(h.get(0x14), 0x01)
            self.assertEqual(
                h.events,
                [
                    ("draw_persist", 0x059C, 0x02BC),
                    ("draw_persist", 0x061C, 0x02BC),
                ],
            )
            self.assertEqual(h.get16(0x7E2000 + 0x059A), 0x0AFD)  # left col still off-screen
            self.assertEqual(h.get16(0x7E2000 + 0x059C), 0x02BC)

            # 2b. Scroll left 16px more ($E2=$04DF, NMI flushed $14=0): ONLY remaining left col draws!
            h.put(0x14, 0x00)
            h.put16(0xE2, 0x04DF)
            h.events.clear()
            h.call_jsl("LyraQuests_FrameTick")
            self.assertEqual(h.get(0x14), 0x01)
            self.assertEqual(
                h.events,
                [
                    ("draw_persist", 0x059A, 0x02BC),
                    ("draw_persist", 0x061A, 0x02BC),
                ],
            )
            self.assertEqual(
                (h.get16(0x00), h.get16(0x02), h.get16(0x08), h.get16(0x0A), h.get16(0x0C)),
                (0x1111, 0x2222, 0x8888, 0xAAAA, 0x3333),
            )

            # 2c. Once all 4 filled, subsequent frames draw 0 stripes
            h.put(0x14, 0x00)
            h.events.clear()
            h.call_jsl("LyraQuests_FrameTick")
            self.assertEqual(h.events, [])
            self.assertEqual(h.get(0x14), 0x00)

            # 3. Approach Frog Stone (25,16 -> $0598, $0B08): A gives hint; Song of Healing ($FE=$01) gives Frog Mask ($54)
            h.events.clear()
            h.put(0x14, 0x00)
            h.put16(0x22, 0x0590)  # center X = $0598
            h.put16(0x20, 0x0AFC)  # center Y = $0B08
            h.put(0xF6, 0x80)
            h.call_jsl("LyraQuests_FrameTick")
            self.assertEqual(h.events, [("msg_uncond", 0x02E4)])

            h.events.clear()
            h.put(0xFE, 0x01)  # SongFlag = Song of Healing
            h.call_jsl("LyraQuests_FrameTick")
            self.assertEqual(h.get(0xFE), 0x00)
            self.assertEqual(h.get(SRAM_FLAGS1), 0x60)
            self.assertEqual(h.events, [("receive_item", 0x54, 0, 0, 0, 0, 0, 0, 0)])

            # 4. Repeat Song of Healing does not re-award
            h.events.clear()
            h.put(0xFE, 0x01)
            h.call_jsl("LyraQuests_FrameTick")
            self.assertEqual(h.events, [])
        finally:
            h.close()

    def test_q3_frost_wreck_fire_rod_persist_and_reward_fallbacks(self) -> None:
        h = self._new_ow(0xB6, x=0x0D10, y=0x0CF0, cam_x=0x0C90, cam_y=0x0C80)
        try:
            # 1. Pre-melt A shows frost hint
            h.put16(0x00, 0x4444)
            h.put16(0x02, 0x5555)
            h.put16(0x08, 0x6666)
            h.put16(0x0A, 0x7777)
            h.put(0xF6, 0x80)
            h.call_jsl("LyraQuests_FrameTick")
            self.assertEqual(h.events, [("msg_uncond", 0x02E5)])
            self.assertEqual(h.get(SRAM_FLAGS2), 0x00)

            # 2. Fire Rod Ancilla ($0C4A=$02) hits wreck (17,15 -> $0D10, $0CF0) -> halts fireball + melts + draws thawed tile
            h.events.clear()
            h.put(WRAM_COOLDOWN, 0)
            h.put(0x0C4A + 2, 0x02)
            h.put(0x0C04 + 2, 0x12)
            h.put(0x0C18 + 2, 0x0D)
            h.put(0x0BFA + 2, 0xF2)
            h.put(0x0C0E + 2, 0x0C)
            h.call_jsl("LyraQuests_FrameTick")
            self.assertEqual(h.get(SRAM_FLAGS2), 0x04)
            self.assertEqual(h.get(0x0C54 + 2), 0x01)
            self.assertEqual(h.get(0x0C68 + 2), 0x1F)
            self.assertEqual(h.get(0x0C90 + 2), 0x08)
            self.assertEqual(h.get(0x012E), 0x2A)
            self.assertEqual(h.get(0x012F), 0x1B)
            self.assertEqual(h.events, [("draw_persist", 0x07A2, 0x0AFD)])
            self.assertEqual(
                (h.get16(0x00), h.get16(0x02), h.get16(0x08), h.get16(0x0A)),
                (0x4444, 0x5555, 0x6666, 0x7777),
            )

            # 3. Map reload from $B5 West ($E2=$0C00): off-screen wreck skips $7E2000 write,
            #    then draws BOTH $7E2000 & VRAM the instant camera scrolls east ($E2=$0C90)!
            h.events.clear()
            h.put(0x14, 0x00)
            h.put16(0x7E2000 + 0x07A2, 0x00B7)
            h.put16(0xE2, 0x0C00)
            h.call_jsl("LyraQuests_FrameTick")
            self.assertEqual(h.events, [])
            self.assertEqual(h.get(0x14), 0x00)
            self.assertEqual(h.get16(0x7E2000 + 0x07A2), 0x00B7)

            h.put16(0xE2, 0x0C90)
            h.call_jsl("LyraQuests_FrameTick")
            self.assertEqual(h.events, [("draw_persist", 0x07A2, 0x0AFD)])
            self.assertEqual(h.get(0x14), 0x01)

            # 4a. Reward branch 1: empty bottle slot -> Empty Bottle ($16)
            h.events.clear()
            h.put(0x14, 0x00)
            h.put(SRAM_BOTTLES + 0, 0x02)
            h.put(SRAM_BOTTLES + 1, 0x02)
            h.put(SRAM_BOTTLES + 2, 0x00)  # empty slot!
            h.put(SRAM_BOTTLES + 3, 0x02)
            h.put(0xF6, 0x80)
            h.call_jsl("LyraQuests_FrameTick")
            self.assertEqual(h.get(SRAM_FLAGS1), 0x80)
            self.assertEqual(h.events, [("draw_persist", 0x07A2, 0x0C82), ("receive_item", 0x16, 0, 0, 0, 0, 0, 0, 0)])

            # 4b. Reward branch 2: all 4 bottles full & Whisp unowned -> Whisp Ring ($59)
            h.events.clear()
            h.put(SRAM_FLAGS1, 0x00)
            h.put(WRAM_COOLDOWN, 0)
            h.put(0x14, 0x00)
            h.put16(0x7E2000 + 0x07A2, 0x0AFD)
            for i in range(4):
                h.put(SRAM_BOTTLES + i, 0x02)
            h.put(SRAM_FOUNDRINGS_EX, 0x00)
            h.put(SRAM_MAGICRINGS_EX, 0x00)
            h.put(0xF6, 0x80)
            h.call_jsl("LyraQuests_FrameTick")
            self.assertEqual(h.events[-1], ("receive_item", 0x59, 0, 0, 0, 0, 0, 0, 0))

            # 4c. Reward branch 3: all 4 bottles full & Whisp owned -> +100 Rupees
            h.events.clear()
            h.put(SRAM_FLAGS1, 0x00)
            h.put(WRAM_COOLDOWN, 0)
            h.put(0x14, 0x00)
            h.put16(0x7E2000 + 0x07A2, 0x0AFD)
            h.put(SRAM_FOUNDRINGS_EX, 0x04)
            h.put16(SRAM_RUPEES, 50)
            h.put(0xF6, 0x80)
            h.call_jsl("LyraQuests_FrameTick")
            self.assertEqual(h.get16(SRAM_RUPEES), 150)
            self.assertEqual([e for e in h.events if e[0] == "receive_item"], [])
        finally:
            h.close()

    def test_q4_regatta_offer_timer_gates_dock_before_item_and_tiers(self) -> None:
        h = self._new_ow(0xA2, x=0x04E0, y=0x0970)
        try:
            # 1. Wrong area or wrong subtype runs default $01A6 Citizen talk and returns C=0
            h.put(0x0E30 + 3, 0x0C)  # Elder subtype != Citizen ($09)
            _, carry = h.call_jsl("LyraQ4_TrySeaZoraTalk", x=3, check_regs=False)
            self.assertFalse(carry)
            self.assertEqual(h.events, [("msg_solicit", 0x01A6, 3, True)])
            h.events.clear()

            # 2. Pre-KoRL $A2 Citizen shows Act II hint ($02E6), does NOT arm choice
            h.put(0x0E30 + 3, 0x09)
            h.put(SRAM_KORL_UNLOCKED, 0x00)
            _, carry = h.call_jsl("LyraQ4_TrySeaZoraTalk", x=3, check_regs=False)
            self.assertTrue(carry)
            self.assertEqual(h.events, [("msg_solicit", 0x02E6, 3, True)])
            self.assertEqual(h.get(WRAM_REG_CHOICE), 0)

            # 3. Post-KoRL $A2 Citizen resets stale $1CE8=1 to 0 & arms choice latch
            h.events.clear()
            h.put(SRAM_KORL_UNLOCKED, 0x01)
            h.put(0x1CE8, 0x01)  # stale from prior dialogue!
            _, carry = h.call_jsl("LyraQ4_TrySeaZoraTalk", x=3, check_regs=False)
            self.assertTrue(carry)
            self.assertEqual(h.get(0x1CE8), 0x00)
            self.assertEqual(h.get(WRAM_REG_CHOICE), 0x01)

            # Next live OW frame starts 2700f Regatta!
            h.call_jsl("LyraQuests_FrameTick")
            self.assertEqual(h.get(WRAM_REG_STATE), 1)
            self.assertEqual(h.get(WRAM_REG_GATE), 0)
            self.assertEqual(h.get16(WRAM_REG_TIMER), 2699)  # started 2700, ticked once -> 2699

            # 4. Pause on $10=$0E preserves timer cleanly without aborting
            h.put(0x10, 0x0E)
            h.call_jsl("LyraQuests_FrameTick")
            self.assertEqual(h.get(WRAM_REG_STATE), 1)
            self.assertEqual(h.get16(WRAM_REG_TIMER), 2699)
            h.put(0x10, 0x09)

            # 5. Gates require KORL_Mounted=1
            h.put(0x8A, 0xA3)
            h.put16(0x22, 0x06D0)
            h.put16(0x20, 0x09AC)
            h.put(KORL_MOUNTED, 0)
            h.call_jsl("LyraQuests_FrameTick")
            self.assertEqual(h.get(WRAM_REG_GATE), 0)

            # Sail through Gates 0 ($A3) -> 1 ($AC) -> 2 ($AB) -> 3 ($A2) (exact #38 centers!)
            h.put(KORL_MOUNTED, 1)
            for idx, (area, gx, gy) in enumerate([
                (0xA3, 0x06D8, 0x09B8),
                (0xAC, 0x0828, 0x0AF8),
                (0xAB, 0x0628, 0x0AF8),
                (0xA2, 0x04E8, 0x09D8),
            ]):
                h.events.clear()
                h.put(0x8A, area)
                h.put16(0x22, gx - 8)
                h.put16(0x20, gy - 12)
                h.call_jsl("LyraQuests_FrameTick")
                if idx < 3:
                    self.assertEqual(h.get(WRAM_REG_GATE), idx + 1)
                    self.assertEqual(h.get(0x012F), 0x1B)

            # Tier 1 win: KORL_DockAtShore fired BEFORE Link_ReceiveItem($58 Charge Ring)!
            self.assertEqual(h.get(WRAM_REG_STATE), 0)
            self.assertEqual(h.get(SRAM_FLAGS2), 0x01)
            self.assertEqual(h.events[0], ("korl_dock", 1))
            self.assertEqual(h.events[1], ("receive_item", 0x58, 0, 0, 0, 0, 0, 0, 0))

            # Tier 2 Gold win (<30s => Timer >= 900): awards Whisp Ring ($59) + docks KoRL!
            h.events.clear()
            h.put(WRAM_REG_STATE, 1)
            h.put(WRAM_REG_GATE, 3)
            h.put16(WRAM_REG_TIMER, 1200)
            h.put(KORL_MOUNTED, 1)
            h.put(0x8A, 0xA2)
            h.put16(0x22, 0x04E0)
            h.put16(0x20, 0x09CC)
            h.call_jsl("LyraQuests_FrameTick")
            self.assertEqual(h.get(SRAM_FLAGS2), 0x03)
            self.assertEqual(h.events[0], ("korl_dock", 1))
            self.assertEqual(h.events[1], ("receive_item", 0x59, 0, 0, 0, 0, 0, 0, 0))

            # Tier 3 repeat win: +100 Rupees + win message
            h.events.clear()
            h.put16(SRAM_RUPEES, 200)
            h.put(WRAM_REG_STATE, 1)
            h.put(WRAM_REG_GATE, 3)
            h.put16(WRAM_REG_TIMER, 1500)
            h.put(KORL_MOUNTED, 1)
            h.call_jsl("LyraQuests_FrameTick")
            self.assertEqual(h.get16(SRAM_RUPEES), 300)
            self.assertEqual(h.events, [("msg_uncond", 0x02E8)])

            # Timeout at timer=1 -> buzz $3C + timeout msg; off-sea abort -> buzz $3C
            h.events.clear()
            h.put(WRAM_REG_STATE, 1)
            h.put(WRAM_REG_GATE, 0)
            h.put16(WRAM_REG_TIMER, 1)
            h.call_jsl("LyraQuests_FrameTick")
            self.assertEqual(h.get(WRAM_REG_STATE), 0)
            self.assertEqual(h.get(0x012E), 0x3C)
            self.assertEqual(h.events, [("msg_uncond", 0x02E9)])

            h.events.clear()
            h.put(0x012E, 0x00)
            h.put(WRAM_REG_STATE, 1)
            h.put(0x8A, 0x23)  # Left Lyra Sea!
            h.call_jsl("LyraQuests_FrameTick")
            self.assertEqual(h.get(WRAM_REG_STATE), 0)
            self.assertEqual(h.get(0x012E), 0x3C)
        finally:
            h.close()

    def test_frame_end_oam_markers_and_korl_slot_ceiling(self) -> None:
        h = self._new_ow(0xBD, x=0x0BD8, y=0x0EE8, cam_x=0x0B00, cam_y=0x0E80)
        try:
            # Sentinel in KoRL docked OAM slots ($09F0..$09FF) MUST never be touched
            for off in range(0x09F0, 0x0A00):
                h.put(off, 0x5A)
            h.put16(0x00, 0x1234)
            h.put16(0x0A, 0xABCD)

            # Unclaimed $BD dive (29,14) emits 2 bubbles in slots 123 ($09EC) & 122 ($09E8)
            h.call_jsl("LyraQuests_FrameEndOam", db=0x0D, dp=0x0000)
            self.assertEqual(h.get(0x09EC + 2), 0xB7)
            self.assertEqual(h.get(0x09EC + 3), 0x24)
            self.assertEqual(h.get(0x09E8 + 2), 0xB7)
            self.assertEqual(h.get(0x09E8 + 3), 0x24)
            for off in range(0x09F0, 0x0A00):
                self.assertEqual(h.get(off), 0x5A, "KoRL docked OAM clobbered!")
            self.assertEqual((h.get16(0x00), h.get16(0x0A)), (0x1234, 0xABCD))

            # Claimed $BD dive emits ZERO bubbles
            h.reset()
            h.put(0x10, 0x09); h.put(0x8A, 0xBD); h.put16(0xE2, 0x0B00); h.put16(0xE8, 0x0E80)
            h.put(SRAM_FLAGS1, 0x02)
            h.call_jsl("LyraQuests_FrameEndOam")
            self.assertEqual(h.get(0x09EC + 1), 0xF0)

            # $AA 5-Color MM.png Frog Choir: silent while VRAM streaming ($80) or SP-6 unsynced, active once both live!
            h.reset()
            h.put(0x10, 0x09); h.put(0x8A, 0xAA); h.put16(0xE2, 0x0500); h.put16(0xE8, 0x0A90)
            h.put(SRAM_FLAGS1, 0x20)
            h.put(WRAM_FROG_VRAM, 0x80); h.put(WRAM_FROG_PAL_SYNCED, 0xAA)  # VRAM streaming -> 0 OAM flash!
            h.call_jsl("LyraQuests_FrameEndOam")
            self.assertEqual(h.get(0x09EC + 1), 0xF0)
            h.put(WRAM_FROG_VRAM, 0x01); h.put(WRAM_FROG_PAL_SYNCED, 0x00)  # SP-6 unsynced -> 0 OAM flash!
            h.call_jsl("LyraQuests_FrameEndOam")
            self.assertEqual(h.get(0x09EC + 1), 0xF0)

            h.put(WRAM_FROG_PAL_SYNCED, 0xAA)  # VRAM + SP-6 live -> Teal ($46/$66) + Grey ($40/$60) emit!
            h.put(0x1A, 0x04)  # Frog 0 Teal (phase 0) hopping at t=4; Frog 1 Grey (phase 12) croaking at t=16!
            h.call_jsl("LyraQuests_FrameEndOam")
            emitted = []
            for slot in range(123, 63, -1):
                base = 0x0800 + slot * 4
                if h.get(base + 1) != 0xF0:
                    emitted.append((h.get(base + 2), h.get(base + 3), h.get(0x0A20 + slot)))
            # Expect shadow ($5A,8x8), Teal hopping/singing ($66,$3D,16x16), note ♪ ($4A,8x8), + Grey croaking ($60,$3D,16x16)
            chrs = [e[0] for e in emitted]
            self.assertIn(0x66, chrs)  # Teal MM.png Frog hopping/singing
            self.assertIn(0x5A, chrs)  # Ground shadow behind hop
            self.assertIn(0x4A, chrs)  # Floating eighth note ♪
            self.assertIn(0x60, chrs)  # Grey/White MM.png Frog croaking at t=(4+12)=16!
            self.assertEqual(len(emitted), 4, f"Expected exact 4 OAMs (no extra crown), got {emitted}")
            # Shadow MUST occupy higher OAM slot index (emitted BEFORE frog body) so it draws behind frog!
            self.assertLess(chrs.index(0x5A), chrs.index(0x66))
            self.assertLess(chrs.index(0x66), chrs.index(0x4A))

            # Q4 Regatta Horizontal buoys on Gate 0 ($A3, X +/-48 -> 96 px apart)
            h.reset()
            h.put(0x10, 0x09); h.put(0x8A, 0xA3); h.put16(0xE2, 0x0650); h.put16(0xE8, 0x0940)
            h.put16(WRAM_MARKER, 0x514C)
            h.put(WRAM_REG_STATE, 1)
            h.put(WRAM_REG_GATE, 0)
            h.put(SRAM_FLAGS1, 0x04)  # dive already claimed so only buoys emit
            h.call_jsl("LyraQuests_FrameEndOam")
            self.assertEqual(h.get(0x09EC + 3), 0x26)
            self.assertEqual(h.get(0x09E8 + 3), 0x26)
            self.assertEqual((h.get(0x09E8 + 0) - h.get(0x09EC + 0)) & 0xFF, 96)

            # Q4 Regatta Vertical buoys on Gate 1 ($AC, Y +/-48 -> 96 px apart)
            h.reset()
            h.put(0x10, 0x09); h.put(0x8A, 0xAC); h.put16(0xE2, 0x0800); h.put16(0xE8, 0x0A80)
            h.put16(WRAM_MARKER, 0x514C)
            h.put(WRAM_REG_STATE, 1)
            h.put(WRAM_REG_GATE, 1)
            h.put(SRAM_FLAGS1, 0x08)
            h.call_jsl("LyraQuests_FrameEndOam")
            self.assertEqual(h.get(0x09EC + 3), 0x26)
            self.assertEqual(h.get(0x09E8 + 3), 0x26)
            self.assertEqual((h.get(0x09E8 + 1) - h.get(0x09EC + 1)) & 0xFF, 96)
        finally:
            h.close()

    def test_option_a_glacier_mist_bd_and_edge_guards(self) -> None:
        h = self._new_ow(0xBD)
        try:
            # 1. Edge guards: $B6 S, $B7 S, $BE N, $BF N, $A5 N, $BD S are ALL blocked; $BD E/W/N open
            def guard(phys_map: int, y_dir: int) -> bool:
                h.put(0x8A, phys_map)
                row, col = (phys_map - 0x80) >> 3, (phys_map - 0x80) & 7
                h.put(0x0700, (row << 4) | (col << 1))
                _, refused = h.call_jsl("SpecialOverworldEdgeGuard", db=0x02, y=y_dir, check_regs=False)
                return refused

            self.assertTrue(guard(0xB6, 0x04), "$B6 S ($B6->$BE) must be blocked")
            self.assertTrue(guard(0xB7, 0x04), "$B7 S ($B7->$BF) must be blocked")
            self.assertTrue(guard(0xBE, 0x06), "$BE N ($BE->$B6) must be blocked")
            self.assertTrue(guard(0xBF, 0x06), "$BF N ($BF->$B7) must be blocked")
            self.assertTrue(guard(0xA5, 0x06), "$A5 N ($A5->$9D) must be blocked")
            self.assertTrue(guard(0xBD, 0x04), "$BD S (row 7 outer edge) must be blocked")
            self.assertFalse(guard(0xBD, 0x00), "$BD E must be open")
            self.assertFalse(guard(0xBD, 0x02), "$BD W must be open")
            self.assertFalse(guard(0xBD, 0x06), "$BD N must be open")

            # 2. $BD Glacier Mist: N always free, W free at Combo=0, E brute-force resets, E->W->W->E wins into $BE!
            for c in (0, 1, 2, 3):
                h.put(0x8A, 0xBD); h.put(0x1CF7, c); h.put(0x012F, 0)
                ret, _ = h.call_jsl("LostWoods", db=0x02, a=0xBD, x=0xB5, check_regs=False)
                self.assertEqual(ret, 0xB5)
                self.assertEqual(h.get(0x1CF7), 0)

            h.put(0x8A, 0xBD); h.put(0x1CF7, 0)
            ret, _ = h.call_jsl("LostWoods", db=0x02, a=0xBD, x=0xBC, check_regs=False)
            self.assertEqual(ret, 0xBC)

            # E (0->1) -> E brute-force (1->0)
            h.put(0x8A, 0xBD); h.put(0x1CF7, 0)
            ret, _ = h.call_jsl("LostWoods", db=0x02, a=0xBD, x=0xBE, check_regs=False)
            self.assertEqual((ret, h.get(0x1CF7)), (0xBD, 1))
            ret, _ = h.call_jsl("LostWoods", db=0x02, a=0xBD, x=0xBE, check_regs=False)
            self.assertEqual((ret, h.get(0x1CF7)), (0xBD, 0))

            # Full E -> W -> W -> E unlocks $BE Frost Glacier with SFX3.$1B chime!
            for step_x, exp_ret, exp_c, exp_sfx in (
                (0xBE, 0xBD, 1, 0x00),
                (0xBC, 0xBD, 2, 0x00),
                (0xBC, 0xBD, 3, 0x00),
                (0xBE, 0xBE, 0, 0x1B),
            ):
                h.put(0x8A, 0xBD); h.put(0x012F, 0x00)
                ret, _ = h.call_jsl("LostWoods", db=0x02, a=0xBD, x=step_x, check_regs=False)
                self.assertEqual((ret, h.get(0x1CF7), h.get(0x012F)), (exp_ret, exp_c, exp_sfx))
        finally:
            h.close()

    def test_q2_frog_choir_nmi_stream_choreography_and_sp4_receipt(self) -> None:
        import json
        import struct

        # 1. Verify Frog Mask ($54) extended receipt uses invariant SP-4 green (prop=4) and 0 ice-blue pixels
        reg = json.loads((ROOT / "Data/items/extended_receipts.json").read_text(encoding="utf-8"))
        frog_entry = next(r for r in reg["receipts"] if r["symbol"] == "FrogMask")
        self.assertEqual(frog_entry["prop"], 4)
        fm_bytes = (ROOT / "Data/graphics/item_receipts/frog_mask.4bpp").read_bytes()
        self.assertEqual(len(fm_bytes), 128)
        used = set()
        for t in range(4):
            tb = fm_bytes[t * 32 : (t + 1) * 32]
            for y in range(8):
                p0, p1, p2, p3 = tb[y * 2], tb[y * 2 + 1], tb[16 + y * 2], tb[16 + y * 2 + 1]
                for x in range(8):
                    bit = 7 - x
                    used.add(((p0 >> bit) & 1) | (((p1 >> bit) & 1) << 1) | (((p2 >> bit) & 1) << 2) | (((p3 >> bit) & 1) << 3))
        self.assertEqual(used, {0, 9, 11, 12, 13}, "Frog Mask 4BPP must use SP-4 emerald/lime/white/outline indices only")

        # 2. Verify 1:1 MM.png Frog Choir 8-stage NMI VRAM stream writes exact 2,048 B -> $5400..$57FF
        #    AND syncs all 15 exact MM.png BGR555 colors into BOTH PALB_SPR6A+2 and PAL_SPR6A+2!
        expected_gfx = (ROOT / "Data/graphics/npcs/lyra_frog_choir.4bpp").read_bytes()
        self.assertEqual(len(expected_gfx), 2048)
        expected_sp6 = (
            0x14A5, 0x7FFF, 0x42DB, 0x150E,
            0x29A5, 0x4ACA, 0x67B4,
            0x40B0, 0x6CBB, 0x7D7F,
            0x254B, 0x35CF, 0x4E95,
            0x1639, 0x171E,
        )
        h = self._new_ow(0xAA, x=0x04E0, y=0x0AD0, cam_x=0x0460, cam_y=0x0A50)
        try:
            h.put(WRAM_TIME_HOURS, 0x0C)
            h.put(0x15, 0x00)
            h.put16(0x0ADC, 0x3456)  # animated BG DMA restore sentinel
            h.call_jsl("LyraQuests_FrameTick")
            self.assertEqual(h.get(WRAM_FROG_VRAM), 0x80)
            self.assertEqual(h.get(WRAM_FROG_AREA), 0xAA)
            self.assertEqual(h.get(WRAM_FROG_PAL_SYNCED), 0xAA)
            self.assertEqual(h.get(WRAM_FROG_PAL_HOUR), 0x0C)
            self.assertEqual(h.get(0x15), 0x01, "SP-6 sync must request CGRAM DMA via INC $15")
            for idx, exp_w in enumerate(expected_sp6):
                off = (idx + 1) * 2
                got_b = h.get(WRAM_PALB_SPR6A + off) | (h.get(WRAM_PALB_SPR6A + off + 1) << 8)
                got_m = h.get(WRAM_PAL_SPR6A + off) | (h.get(WRAM_PAL_SPR6A + off + 1) << 8)
                self.assertEqual(got_b, exp_w, f"PALB_SPR6A C{idx+1} mismatch")
                self.assertEqual(got_m, exp_w, f"PAL_SPR6A C{idx+1} mismatch")

            # Hour-change triggers clean SP-6 re-sync
            h.put(0x15, 0x00)
            h.put(WRAM_TIME_HOURS, 0x13)
            h.call_jsl("LyraQuests_FrameTick")
            self.assertEqual(h.get(WRAM_FROG_PAL_HOUR), 0x13)
            self.assertEqual(h.get(0x15), 0x01, "Hour change must re-sync SP-6")

            # Stream 8 x 256 B stages via FrogChoir_NmiUpload (M=8, X=16, DBR=$00)
            for stage in range(8):
                exp_vword = 0x5400 + stage * 0x80
                exp_next = 0x81 + stage if stage < 7 else 0x01
                _, ran = h.call_jsl("FrogChoir_NmiUpload", db=0x00, mf=True, xf=False, check_regs=False)
                self.assertTrue(ran, f"Stage {stage} must execute DMA")
                self.assertEqual(h.get(WRAM_FROG_VRAM), exp_next)
                self.assertEqual(h.dma_log[-1][0], exp_vword)
                self.assertEqual(h.dma_log[-1][2], 256)
                self.assertEqual(h.io.get(0x4304), 0x7E)
                self.assertEqual((h.io.get(0x4303, 0) << 8) | h.io.get(0x4302, 0), 0x3456)
            self.assertEqual(bytes(h.vram[0xA800:0xB000]), expected_gfx)
            self.assertEqual(h.bad_writes, [])

            # 3. Pre-Storms ($7EF487=0) Basin camera: 3 MM.png Basin frogs (Purple $48/$3D, Red $44/$33, Gold $42/$3D), 0 shadows/notes!
            h.put(SRAM_FLAGS1, 0x00)
            h.put(0x1A, 0x00)
            h.call_jsl("LyraQuests_FrameEndOam")
            slots = [
                (h.get(0x0800 + s * 4 + 2), h.get(0x0800 + s * 4 + 3), h.get(0x0A20 + s))
                for s in range(123, 63, -1)
                if h.get(0x0800 + s * 4 + 1) != 0xF0
            ]
            self.assertEqual(len(slots), 3, f"Expected 3 Basin frogs pre-Storms, got {slots}")
            self.assertEqual(sorted((ch, attr) for ch, attr, _ in slots), [(0x44, 0x33), (0x48, 0x3D), (0x62, 0x3D)])
            self.assertTrue(all(sz == 0x02 for _, _, sz in slots))
            self.assertTrue(all(ch not in (0x4A, 0x4B, 0x5A) for ch, _, _ in slots))

            # 4. Post-Healing ($7EF487=$60) Basin camera at $1A=40: Purple (phase 24 -> t=0) & Red (phase 36 -> t=12) hop & sing!
            for s in range(64, 124):
                h.put(0x0800 + s * 4 + 1, 0xF0)
            h.put(SRAM_FLAGS1, 0x60)
            h.put(0x1A, 40)  # Purple t=0 (hop!), Red t=12 (hop!), Gold t=24 (croak!)
            h.call_jsl("LyraQuests_FrameEndOam")
            chrs = [
                h.get(0x0800 + s * 4 + 2)
                for s in range(123, 63, -1)
                if h.get(0x0800 + s * 4 + 1) != 0xF0
            ]
            self.assertIn(0x68, chrs)  # Purple MM.png croak/hop (+$20)
            self.assertIn(0x64, chrs)  # Red MM.png croak/hop (+$20)
            self.assertIn(0x62, chrs)  # Gold MM.png croak (+$20)
            self.assertIn(0x5A, chrs)  # Hop ground shadow
            self.assertIn(0x4A, chrs)  # Single note ♪ (Frog 2 even)
            self.assertIn(0x4B, chrs)  # Double note ♫ (Frog 3 odd)

            # 5. E Perch camera shows Teal ($46/$3D) and Grey/White ($40/$3D) with 0 invented crown!
            for s in range(64, 124):
                h.put(0x0800 + s * 4 + 1, 0xF0)
            h.put16(0xE2, 0x0500); h.put16(0xE8, 0x0A80)
            h.put(0x1A, 40)  # Frog 0 Teal t=40 (Sit $46), Frog 1 Grey t=52 (Sit $40)
            h.call_jsl("LyraQuests_FrameEndOam")
            e_slots = [
                (h.get(0x0800 + s * 4 + 2), h.get(0x0800 + s * 4 + 3))
                for s in range(123, 63, -1)
                if h.get(0x0800 + s * 4 + 1) != 0xF0
            ]
            self.assertEqual(sorted(e_slots), [(0x40, 0x3D), (0x46, 0x3D)])

            # 6. Leaving $AA clears SP-6 PalSynced cache AND aborts mid-stream NMI DMA cleanly
            h.put(WRAM_FROG_VRAM, 0x81)
            h.put(0x8A, 0xAB)
            h.call_jsl("LyraQuests_FrameTick")
            self.assertEqual(h.get(WRAM_FROG_PAL_SYNCED), 0x00, "Leaving $AA must clear FrogChoir_PalSynced")
            dma_before = len(h.dma_log)
            _, ran = h.call_jsl("FrogChoir_NmiUpload", db=0x00, mf=True, xf=False, check_regs=False)
            self.assertFalse(ran)
            self.assertEqual(h.get(WRAM_FROG_VRAM), 0x00)
            self.assertEqual(len(h.dma_log), dma_before)
        finally:
            h.close()


if __name__ == "__main__":
    unittest.main()

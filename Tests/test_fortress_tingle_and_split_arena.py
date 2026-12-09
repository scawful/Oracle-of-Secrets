"""Fortress of Secrets Tingle Map ($7EF396 bit $80), Q1 Room-Keyed Ganondorf
Split-Arena ($012C OOSR v1 LW Upper Kalyxo Castle Keep vs $0000 Sanctum), and
Zero-Forced-Blank NMI VBlank Boss DMA Streaming tests.

Verifies via source contracts and compiled 65816 execution (Lakesnes CPU core):
1. CheckForTingleMaps ($0288FF hook in Dungeons/dungeons.asm) gates Fortress of
   Secrets ($040C == $1A) strictly on TingleMaps ($7EF396) bit $80 (Z=1 blocks,
   Z=0 permits) while preserving OOSX Stage A ($00/$1C/$1E/$FF) parity.
2. GBC Tingle (Sprites/NPCs/tingle.asm, WORLDFLAG != 0) sells the Fortress map
   independently for 150 rupees, setting TingleMaps |= $80 and DungeonMapSet1
   |= $0004 without advancing Light World TingleId, using only existing safe
   message IDs ($018E/$018F/$0190/$0197/$0198).
3. Ganondorf ($D3, Sprites/Bosses/ganondorf.asm + ganon_beast.asm +
   ganondorf_ball_effects.asm + Core/nmi_uploads.asm):
   - Runs standalone Human/Phantom Ganondorf volley duel in LW Keep ($012C,
     unclaimed OOSR v1 room behind $0030 North Curtain; strictly excludes
     $0020 HoS Root Nexus, $002C, $0051, $0061): balls/bats/shards stay inside
     arena, BossReinject_Set fires on fairy revive, stomp skips Sanctum
     falling-floor overlords, and Ganondorf_Dead exits cleanly (SRAM $7EF259
     bit $08) without spawning Beast Ganon or mutating GanondorfFight /
     FinaleContinueCheckpoint.
   - Retains full Ganondorf -> Beast Ganon progression in Sanctum ($0000) and
     supports direct Beast Ganon entry when GanondorfFight == $03 is pre-armed
     or via Ganondorf_PrepBeastDirect (skipping redundant 8 KiB Human DMA).
   - Never writes $2100 forced blank during active gameplay ($13 & $80 == 0);
     arms BossReinject ($80..$9F Human 32x256 B, $C0..$D7 Beast 24x256 B) for
     real NMI VBlank streaming via Ganondorf_NmiUpload and aborts cleanly on
     room exit.
"""
from __future__ import annotations

import ctypes as C
import os
from pathlib import Path
import re
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Tests"))
from _lakesnes_cache import load_lakesnes_lib  # noqa: E402
from d4_compiled_fight_check import Cpu  # noqa: E402

ROM_PATH = Path(os.environ.get("OOS_TEST_ROM") or (ROOT / "Roms" / "oos168x.sfc"))
SYM_PATH = Path(os.environ.get("OOS_TEST_SYM") or (ROOT / "Roms" / "oos168x.sym"))

DUNGEONS_ASM = ROOT / "Dungeons" / "dungeons.asm"
TINGLE_ASM = ROOT / "Sprites" / "NPCs" / "tingle.asm"
GANONDORF_ASM = ROOT / "Sprites" / "Bosses" / "ganondorf.asm"
BEAST_ASM = ROOT / "Sprites" / "Bosses" / "ganon_beast.asm"
BALL_FX_ASM = ROOT / "Sprites" / "Bosses" / "ganondorf_ball_effects.asm"
NMI_UPLOADS_ASM = ROOT / "Core" / "nmi_uploads.asm"

KEEP_ROOM = 0x012C
KEEP_BOSS_SRAM_HI = 0x7EF001 + (KEEP_ROOM * 2)  # $7EF259 (RMFLG12C+1)

TINGLE_MAPS = 0x7EF396
TINGLE_ID = 0x7EF397
DUNGEON_MAP_SET1 = 0x7EF368
RUPEES = 0x7EF360
WORLDFLAG = 0x7E0FFF
GANONDORF_FIGHT = 0x7E1EA6
BOSS_REINJECT = 0x7E1EA7
FINALE_BEAT = 0x7E1EA8
FINALE_CHECKPOINT = 0x7EC139
KYDREEOK_ROOM_FLAG = 0x7EF005

TRACKED_HW_REGS = {
    0x2100, 0x2115, 0x2116, 0x2117,
    0x420B, 0x4300, 0x4301, 0x4302, 0x4303, 0x4304, 0x4305, 0x4306,
}


def snes_to_pc(address: int) -> int:
    return (((address >> 16) & 0x7F) << 15) | (address & 0x7FFF)


def load_symbols(sym_path: Path) -> dict[str, int]:
    labels: dict[str, int] = {}
    for m in re.finditer(r"(?m)^([0-9A-Fa-f]{2}):([0-9A-Fa-f]{4})\s+(\S+)$", sym_path.read_text(encoding="utf-8")):
        labels[m.group(3)] = (int(m.group(1), 16) << 16) | int(m.group(2), 16)
    for name, val in re.findall(r"(?m)^(\w+)\s*=\s*\$([0-9A-Fa-f]+)", (ROOT / "Core" / "symbols.asm").read_text(encoding="utf-8")):
        labels.setdefault(name, int(val, 16))
    return labels


class CompiledHarness:
    """Minimal Lakesnes 65816 execution harness with clean engine JSL stubs."""

    @classmethod
    def get_lib(cls):
        return load_lakesnes_lib(root=ROOT, cpu_cls=Cpu, optional=True)

    def __init__(self, lib, rom: bytes, labels: dict[str, int], default_db: int = 0x2A):
        self.lib = lib
        self.rom = rom
        self.labels = labels
        self.ram = bytearray(0x20000)
        self.stubs: dict[int, str] = {}
        self.messages: list[int] = []
        self.spawns: list[tuple[int, int]] = []
        self.hw_writes: list[tuple[int, int]] = []
        self.hw_regs: dict[int, int] = {}
        self.dmas: list[dict[str, int]] = []

        self.read_cb = C.CFUNCTYPE(C.c_uint8, C.c_void_p, C.c_uint32)(lambda _, a: self.read(a))
        self.write_cb = C.CFUNCTYPE(None, C.c_void_p, C.c_uint32, C.c_uint8)(lambda _, a, v: self.write(a, v))
        self.idle_cb = C.CFUNCTYPE(None, C.c_void_p, C.c_bool)(lambda *_: None)
        self.p = lib.cpu_init(None, self.read_cb, self.write_cb, self.idle_cb)
        self.cpu = self.p.contents
        for flag in ("c", "z", "v", "n", "i", "d", "e", "waiting", "stopped", "irqWanted", "nmiWanted", "intWanted", "resetWanted"):
            setattr(self.cpu, flag, False)
        self.cpu.mf = True
        self.cpu.xf = True
        self.cpu.dp = 0
        self.cpu.sp = 0x01FF
        self.cpu.a = self.cpu.x = self.cpu.y = 0
        self.cpu.db = default_db

        for name in (
            "Sprite_ShowMessageUnconditional",
            "Sprite_SpawnDynamically",
            "SpriteSFX_QueueSFX2WithPan",
            "SpriteSFX_QueueSFX3WithPan",
            "GetRandomInt",
        ):
            addr = self.addr(name)
            if addr is not None:
                self.stubs[addr] = name

    def addr(self, name: str) -> int | None:
        return self.labels.get(f"Oracle_{name}", self.labels.get(name))

    @staticmethod
    def ram_offset(a: int) -> int | None:
        bank = a >> 16
        lo = a & 0xFFFF
        if bank in (0x7E, 0x7F):
            return a - 0x7E0000
        if (bank & 0x7F) < 0x40 and lo < 0x2000:
            return lo
        return None

    def read(self, a: int) -> int:
        a &= 0xFFFFFF
        if a in self.stubs:
            name = self.stubs[a]
            if name == "Sprite_ShowMessageUnconditional":
                msg_id = ((self.cpu.y & 0xFF) << 8) | (self.cpu.a & 0xFF)
                self.messages.append(msg_id)
                return 0x6B  # RTL
            if name == "Sprite_SpawnDynamically":
                spr_type = self.cpu.a & 0xFF
                for slot in range(15, -1, -1):
                    if self.ram[0x0DD0 + slot] == 0:
                        self.ram[0x0DD0 + slot] = 0x09
                        self.ram[0x0E20 + slot] = spr_type
                        self.cpu.y = (self.cpu.y & 0xFF00) | slot
                        self.cpu.n = False
                        self.cpu.z = slot == 0
                        self.spawns.append((slot, spr_type))
                        return 0x6B
                self.cpu.y = (self.cpu.y & 0xFF00) | 0xFF
                self.cpu.n = True
                self.cpu.z = False
                return 0x6B
            return 0x6B
        off = self.ram_offset(a)
        if off is not None:
            return self.ram[off]
        if (a & 0xFFFF) >= 0x8000:
            pc = snes_to_pc(a)
            if 0 <= pc < len(self.rom):
                return self.rom[pc]
        return 0

    def write(self, a: int, v: int) -> None:
        a &= 0xFFFFFF
        v &= 0xFF
        off = self.ram_offset(a)
        if off is not None:
            self.ram[off] = v
            return
        bank = (a >> 16) & 0x7F
        lo = a & 0xFFFF
        if bank < 0x40 and lo in TRACKED_HW_REGS:
            self.hw_writes.append((lo, v))
            self.hw_regs[lo] = v
            if lo == 0x420B and (v & 0x01):
                self.dmas.append({
                    "vmain": self.hw_regs.get(0x2115, 0),
                    "vram": self.hw_regs.get(0x2116, 0) | (self.hw_regs.get(0x2117, 0) << 8),
                    "dmap": self.hw_regs.get(0x4300, 0),
                    "bbad": self.hw_regs.get(0x4301, 0),
                    "src": (
                        self.hw_regs.get(0x4302, 0)
                        | (self.hw_regs.get(0x4303, 0) << 8)
                        | (self.hw_regs.get(0x4304, 0) << 16)
                    ),
                    "size": self.hw_regs.get(0x4305, 0) | (self.hw_regs.get(0x4306, 0) << 8),
                })

    def clear_hw_log(self) -> None:
        self.hw_writes.clear()
        self.dmas.clear()

    def get(self, a: int) -> int:
        off = self.ram_offset(a)
        assert off is not None, f"Non-RAM address 0x{a:06X}"
        return self.ram[off]

    def get16(self, a: int) -> int:
        return self.get(a) | (self.get(a + 1) << 8)

    def put(self, a: int, v: int) -> None:
        off = self.ram_offset(a)
        assert off is not None, f"Non-RAM address 0x{a:06X}"
        self.ram[off] = v & 0xFF

    def put16(self, a: int, v: int) -> None:
        self.put(a, v & 0xFF)
        self.put(a + 1, (v >> 8) & 0xFF)

    def call(
        self,
        name: str,
        *,
        a: int = 0,
        x: int = 0,
        y: int = 0,
        db: int | None = None,
        mf: bool = True,
        xf: bool = True,
        long_call: bool = False,
        max_steps: int = 50000,
    ) -> int:
        target = self.addr(name)
        assert target is not None, f"Symbol not found: {name}"
        self.cpu.mf = mf
        self.cpu.xf = xf
        self.cpu.a = a & (0xFF if mf else 0xFFFF)
        self.cpu.x = x & (0xFF if xf else 0xFFFF)
        self.cpu.y = y & (0xFF if xf else 0xFFFF)
        self.cpu.k = target >> 16
        self.cpu.pc = target & 0xFFFF
        self.cpu.db = (target >> 16) if db is None else db
        self.cpu.sp = 0x01FF
        sentinel_pc = 0xFFFE
        if long_call:
            self.ram[0x01FF] = 0x00
            self.ram[0x01FE] = (sentinel_pc >> 8) & 0xFF
            self.ram[0x01FD] = sentinel_pc & 0xFF
            self.cpu.sp = 0x01FC
        else:
            self.ram[0x01FF] = (sentinel_pc >> 8) & 0xFF
            self.ram[0x01FE] = sentinel_pc & 0xFF
            self.cpu.sp = 0x01FD
        for step in range(max_steps):
            if self.cpu.pc == (sentinel_pc + 1) & 0xFFFF and (not long_call or self.cpu.k == 0):
                return step
            self.lib.cpu_runOpcode(self.p)
        raise AssertionError(f"{name} did not return within {max_steps} opcodes (PC=${self.cpu.k:02X}:{self.cpu.pc:04X})")

    def run_until(
        self,
        start_addr: int,
        stop_addrs: set[int],
        *,
        a: int = 0,
        x: int = 0,
        y: int = 0,
        db: int = 0x00,
        mf: bool = True,
        xf: bool = True,
        max_steps: int = 50000,
    ) -> int:
        self.cpu.mf = mf
        self.cpu.xf = xf
        self.cpu.a = a & (0xFF if mf else 0xFFFF)
        self.cpu.x = x & (0xFF if xf else 0xFFFF)
        self.cpu.y = y & (0xFF if xf else 0xFFFF)
        self.cpu.k = (start_addr >> 16) & 0xFF
        self.cpu.pc = start_addr & 0xFFFF
        self.cpu.db = db & 0xFF
        self.cpu.sp = 0x01FF
        for _ in range(max_steps):
            cur = (self.cpu.k << 16) | self.cpu.pc
            if cur in stop_addrs:
                return cur
            self.lib.cpu_runOpcode(self.p)
        raise AssertionError(
            f"run_until(${start_addr:06X}) timed out at ${self.cpu.k:02X}:{self.cpu.pc:04X}"
        )

    def close(self) -> None:
        if self.p:
            self.lib.cpu_free(self.p)
            self.p = None


class FortressSourceContractTests(unittest.TestCase):
    def test_dungeons_asm_gates_fortress_1a_on_tingle_bit_80(self) -> None:
        text = DUNGEONS_ASM.read_text(encoding="utf-8")
        block = text.split("CheckForTingleMaps:", 1)[1].split("}", 1)[0]
        self.assertIn("CMP.b #$1A : BEQ .check_fortress", block)
        self.assertIn("LDA.l TingleMaps : AND.b #$80 : BEQ .no_map", block)

    def test_tingle_asm_wires_dw_fortress_map_without_new_prose(self) -> None:
        text = TINGLE_ASM.read_text(encoding="utf-8")
        self.assertIn("!Tingle_FortressMapBit    = $80", text)
        self.assertIn("!Tingle_FortressMapMask   = $0004", text)
        self.assertIn("!Tingle_FortressCost      = 150", text)
        self.assertIn("!Tingle_FortressPromptMsg = $0197", text)
        self.assertIn("LDA.w WORLDFLAG : BNE .fortress_prompt", text)
        self.assertIn("JMP Tingle_FortressSale", text)
        self.assertIn("Tingle_FortressSale:", text)

    def test_ganondorf_split_arena_and_bank2a_guard(self) -> None:
        ganon = GANONDORF_ASM.read_text(encoding="utf-8")
        self.assertIn("!GANONDORF_NMI_UPLOAD = 1", ganon)
        self.assertIn("!Ganondorf_KeepRoom         = $012C", ganon)
        self.assertIn("!Ganondorf_KeepBossSramHi   = $7EF001+(!Ganondorf_KeepRoom*2)", ganon)
        self.assertIn("Ganondorf_IsKeepRoom:", ganon)
        self.assertIn("Ganondorf_IsArenaRoom:", ganon)
        self.assertIn("Ganondorf_PrepBeastDirect:", ganon)
        self.assertIn("Ganondorf_NmiUpload:", ganon)
        self.assertIn('assert pc() <= $2AF000', ganon)
        apply_ganon = ganon.split("ApplyGanondorfGraphics:", 1)[1].split("Ganondorf_NmiUpload:", 1)[0]
        self.assertNotIn("$2100", apply_ganon, "ApplyGanondorfGraphics must never write INIDISP $2100")

        beast = BEAST_ASM.read_text(encoding="utf-8")
        apply_beast = beast.split("ApplyBeastGraphics:", 1)[1].split("}", 1)[0]
        self.assertNotIn("$2100", apply_beast, "ApplyBeastGraphics must never write INIDISP $2100")

        nmi_up = NMI_UPLOADS_ASM.read_text(encoding="utf-8")
        self.assertIn('defined("GANONDORF_NMI_UPLOAD")', nmi_up)
        self.assertIn("JSL Ganondorf_NmiUpload|$800000", nmi_up)

        ball = BALL_FX_ASM.read_text(encoding="utf-8")
        self.assertIn("JSR Ganondorf_IsArenaRoom : BCC .outside", ball)


class FortressCompiled65816Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        if not (ROM_PATH.is_file() and SYM_PATH.is_file()):
            raise unittest.SkipTest(f"Compiled ROM/symbols missing ({ROM_PATH}, {SYM_PATH})")
        cls.lib = CompiledHarness.get_lib()
        if cls.lib is None:
            raise unittest.SkipTest("Lakesnes CPU library unavailable")
        cls.rom = ROM_PATH.read_bytes()
        cls.labels = load_symbols(SYM_PATH)

    def _new(self, db: int = 0x2A) -> CompiledHarness:
        return CompiledHarness(self.lib, self.rom, self.labels, default_db=db)

    def test_check_for_tingle_maps_fortress_1a_gate_and_stage_a_parity(self) -> None:
        h = self._new(db=0x2C)
        try:
            # Fortress ($1A) blocked when bit $80 clear (even if all 7 LW maps owned)
            for bits in (0x00, 0x7F):
                h.put(0x7E040C, 0x1A)
                h.put(TINGLE_MAPS, bits)
                h.call("CheckForTingleMaps", db=0x02, long_call=True)
                self.assertEqual(h.cpu.a & 0xFF, 0x00)
                self.assertTrue(bool(h.cpu.z), f"Expected Z=1 (blocked) for $1A with TingleMaps=${bits:02X}")

            # Fortress ($1A) permitted once bit $80 is set
            for bits in (0x80, 0xFF):
                h.put(0x7E040C, 0x1A)
                h.put(TINGLE_MAPS, bits)
                h.call("CheckForTingleMaps", db=0x02, long_call=True)
                self.assertEqual(h.cpu.a & 0xFF, 0x01)
                self.assertFalse(bool(h.cpu.z), f"Expected Z=0 (unlocked) for $1A with TingleMaps=${bits:02X}")

            # OOSX Stage A parity: $00 permitted, $1C/$1E/$FF blocked
            h.put(TINGLE_MAPS, 0x00)
            for dgn_id, expect_z in ((0x00, False), (0x1C, True), (0x1E, True), (0xFF, True)):
                h.put(0x7E040C, dgn_id)
                h.call("CheckForTingleMaps", db=0x02, long_call=True)
                self.assertEqual(bool(h.cpu.z), expect_z, f"Stage A parity failed for $040C=${dgn_id:02X}")
        finally:
            h.close()

    def test_gbc_tingle_sells_fortress_map_independently_of_lw_sequence(self) -> None:
        h = self._new(db=0x37)
        try:
            slot = 2
            # 1. DW GBC Tingle prompt when Fortress map not yet owned
            h.put(WORLDFLAG, 0x40)
            h.put(TINGLE_MAPS, 0x03)
            h.put(TINGLE_ID, 0x02)
            h.put(0x7E1CE8, 0x00)  # answered yes
            h.put(0x7E0D80 + slot, 3)  # Tingle_MapPrompt
            h.call("Tingle_MapPrompt", x=slot, db=0x37, long_call=False)
            self.assertEqual(h.messages, [0x0197])
            self.assertEqual(h.get(0x7E0D80 + slot), 4)

            # 2. Insufficient rupees (100 < 150) fails cleanly without changing SRAM
            h.messages.clear()
            h.put16(RUPEES, 100)
            h.put16(DUNGEON_MAP_SET1, 0x0000)
            h.call("Tingle_MapSales", x=slot, db=0x37, long_call=False)
            self.assertEqual(h.messages, [0x018F])
            self.assertEqual(h.get16(RUPEES), 100)
            self.assertEqual(h.get(TINGLE_MAPS), 0x03)
            self.assertEqual(h.get16(DUNGEON_MAP_SET1), 0x0000)
            self.assertEqual(h.get(TINGLE_ID), 0x02)
            self.assertEqual(h.get(0x7E0D80 + slot), 0)

            # 3. Sufficient rupees (200 >= 150) grants bit $80 + $0004, leaves TingleId unchanged
            h.messages.clear()
            h.put16(RUPEES, 200)
            h.put(0x7E0D80 + slot, 4)
            h.call("Tingle_MapSales", x=slot, db=0x37, long_call=False)
            self.assertEqual(h.messages, [0x018E])
            self.assertEqual(h.get16(RUPEES), 50)
            self.assertEqual(h.get(TINGLE_MAPS), 0x83)
            self.assertEqual(h.get16(DUNGEON_MAP_SET1), 0x0004)
            self.assertEqual(h.get(TINGLE_ID), 0x02)
            self.assertEqual(h.get(0x7E0D80 + slot), 0)

            # 4. Subsequent DW prompt reports sold out ($0190) and returns to Idle
            h.messages.clear()
            h.put(0x7E0D80 + slot, 3)
            h.call("Tingle_MapPrompt", x=slot, db=0x37, long_call=False)
            self.assertEqual(h.messages, [0x0190])
            self.assertEqual(h.get(0x7E0D80 + slot), 0)

            # 5. LW Tingle still sells map #2 (Kalyxo Castle, 100 rupees, bit $04) & keeps bit $80
            h.messages.clear()
            h.put(WORLDFLAG, 0x00)
            h.put16(RUPEES, 120)
            h.put(0x7E0D80 + slot, 4)
            h.call("Tingle_MapSales", x=slot, db=0x37, long_call=False)
            self.assertEqual(h.messages, [0x018E])
            self.assertEqual(h.get16(RUPEES), 20)
            self.assertEqual(h.get(TINGLE_MAPS), 0x87)
            self.assertEqual(h.get16(DUNGEON_MAP_SET1), 0x0084)
            self.assertEqual(h.get(TINGLE_ID), 0x03)
        finally:
            h.close()

    def test_ball_inside_arena_and_boss_reinject_allow_keep_012c_and_sanctum_000(self) -> None:
        h = self._new(db=0x2A)
        try:
            # GanonBall_InsideArena: strictly allows $0000 and $012C; rejects $0020 (HoS), $002C, $0051, $0061, $0030, $0002
            h.put(0x7E001B, 1)  # indoors
            h.put(0x7E0023, 0x00)
            h.put(0x7E0021, 0x00)
            h.put(0x7E0D30 + 3, 0x00)  # SprXH
            h.put(0x7E0D20 + 3, 0x00)  # SprYH
            for room, expect_outside in (
                (0x0000, False),
                (KEEP_ROOM, False),
                (0x0002, True),
                (0x0020, True),
                (0x002C, True),
                (0x0030, True),
                (0x0051, True),
                (0x0061, True),
                (0x0120, True),
            ):
                h.put(0x7E00A0, room & 0xFF)
                h.put(0x7E00A1, (room >> 8) & 0xFF)
                h.call("GanonBall_InsideArena", x=3, db=0x2A, long_call=False)
                self.assertEqual(bool(h.cpu.c), expect_outside, f"GanonBall_InsideArena room=${room:04X}")

            # Outdoors ($1B == 0) always outside
            h.put(0x7E001B, 0)
            h.put(0x7E00A0, KEEP_ROOM & 0xFF)
            h.put(0x7E00A1, (KEEP_ROOM >> 8) & 0xFF)
            h.call("GanonBall_InsideArena", x=3, db=0x2A, long_call=False)
            self.assertTrue(bool(h.cpu.c))

            # BossReinject_Set fires for $0000, $0002, $012C and ignores $0020/$002C/$0030/$0061/$0120
            for room, expect_reinject in (
                (0x0000, 1),
                (0x0002, 1),
                (KEEP_ROOM, 1),
                (0x0010, 0),
                (0x0020, 0),
                (0x002C, 0),
                (0x0030, 0),
                (0x0061, 0),
                (0x0120, 0),
            ):
                h.put(BOSS_REINJECT, 0)
                h.put(0x7E031F, 0)
                h.put(0x7E00A0, room & 0xFF)
                h.put(0x7E00A1, (room >> 8) & 0xFF)
                h.call("BossReinject_Set", db=0x09, long_call=True)
                self.assertEqual(h.get(0x7E031F), 0x90)
                self.assertEqual(h.get(BOSS_REINJECT), expect_reinject, f"BossReinject_Set room=${room:04X}")
        finally:
            h.close()

    def test_keep_012c_spawns_inset_pit_pockets_and_ends_without_beast_spawn(self) -> None:
        h = self._new(db=0x2A)
        try:
            slot = 1
            # 1a. Keep $012C: 4 stomps spawn 4 symmetric 2x2 Garnish $03 crumbling pit pockets
            #     around the Eye sanctuary of the 512x512 arena, staggered 1 sub-tile every 4 frames
            #     (T=$18 impact + T=$14/$10/$0C recover) so <=1 24 B tilemap stripe fires per VBlank!
            h.put(0x7E00A0, KEEP_ROOM & 0xFF)
            h.put(0x7E00A1, (KEEP_ROOM >> 8) & 0xFF)
            h.put(0x7E0023, 0x18)
            h.put(0x7E0021, 0x05)
            h.put(0x7E0E30 + slot, 0)  # SprSubtype
            h.put(0x7E0DB0 + slot, 0)  # SprMiscB
            for i in range(5):
                before_cnt = sum(1 for g in range(0x1E) if h.get(0x7FF800 + g) == 0x03)
                h.call("Ganondorf_SpawnFloorCollapse", x=slot, db=0x2A, long_call=False)
                after_impact = sum(1 for g in range(0x1E) if h.get(0x7FF800 + g) == 0x03)
                if i < 4:
                    self.assertEqual(after_impact - before_cnt, 1, "Impact frame must spawn exactly 1 Garnish $03 sub-tile (no 96B VBlank spike)")
                    self.assertEqual(h.get(0x7E0DB0 + slot), 3, "Impact must arm SprMiscB=3 remaining staggered sub-tiles")
                    # Step Ganondorf_Stomp.recover across SprTimerA = $17..$01 and verify <=1 spawn/frame on $14/$10/$0C
                    h.put(0x7E0ED0 + slot, 0x02)  # SprMiscG = .recover
                    prev_cnt = after_impact
                    spawn_timers = []
                    for timer_a in range(0x17, 0x00, -1):
                        h.put(0x7E0DF0 + slot, timer_a)
                        h.call("Ganondorf_Stomp", x=slot, db=0x2A, long_call=False)
                        cur_cnt = sum(1 for g in range(0x1E) if h.get(0x7FF800 + g) == 0x03)
                        self.assertLessEqual(cur_cnt - prev_cnt, 1, f"At most 1 Garnish $03 spawn allowed per frame (T={timer_a:#x})")
                        if cur_cnt > prev_cnt:
                            spawn_timers.append(timer_a)
                        prev_cnt = cur_cnt
                    self.assertEqual(spawn_timers, [0x14, 0x10, 0x0C], "Remaining 3 sub-tiles must stagger 4 frames apart")
                    self.assertEqual(h.get(0x7E0DB0 + slot), 0)
                else:
                    self.assertEqual(after_impact, before_cnt, "5th stomp must be capped at 4 pockets")
            self.assertEqual(h.get(0x7E0E30 + slot), 4, "Keep $012C capped at 4 pit pockets")
            self.assertEqual(bytes(h.ram[0x0B00:0x0B08]), b"\x00" * 8, "Keep $012C must not spawn raw $0C..$0F Overlords")
            self.assertEqual(h.get(0x7E0FB4), 0x1F, "Garnish active timer $0FB4 must be armed")
            spawned = set()
            for g in range(0x1E):
                if h.get(0x7FF800 + g) == 0x03:
                    # 16-bit room coordinates: the 512x512 Keep pockets cross the
                    # $0100 quadrant seams, so XH/YH vary per pocket.
                    gx = h.get(0x7FF83C + g) | (h.get(0x7FF878 + g) << 8)
                    gy = (h.get(0x7FF81E + g) | (h.get(0x7FF85A + g) << 8)) - 0x10  # undo +$10 SpawnFallingTile bias
                    self.assertEqual(h.get(0x7FF90E + g), 0x1F)
                    spawned.add((gx, gy))
            # Room origin ($22/$20 AND $FE00) = ($1800, $0400); pockets at
            # keep_x/keep_y ($0090|$0150, $0090|$0150), each 2x2 16 px sub-tiles.
            want_pockets = {
                (0x1890, 0x490), (0x18A0, 0x490), (0x1890, 0x4A0), (0x18A0, 0x4A0),  # NW
                (0x1950, 0x490), (0x1960, 0x490), (0x1950, 0x4A0), (0x1960, 0x4A0),  # NE
                (0x1890, 0x550), (0x18A0, 0x550), (0x1890, 0x560), (0x18A0, 0x560),  # SW
                (0x1950, 0x550), (0x1960, 0x550), (0x1950, 0x560), (0x1960, 0x560),  # SE
            }
            self.assertEqual(spawned, want_pockets)

            # 1b. Verify $012C is registered in compiled RoomsWithPitDamage_Ext (Option 1 in-room pit damage)
            ext_addr = h.addr("RoomsWithPitDamage_Ext")
            ext_end = h.addr("RoomsWithPitDamage_Ext_end")
            self.assertIsNotNone(ext_addr)
            self.assertIsNotNone(ext_end)
            ext_pc = snes_to_pc(ext_addr)
            ext_len = (ext_end - ext_addr) // 2
            ext_rooms = [
                int.from_bytes(self.rom[ext_pc + i * 2 : ext_pc + i * 2 + 2], "little")
                for i in range(ext_len)
            ]
            self.assertIn(KEEP_ROOM, ext_rooms, "$012C must be in RoomsWithPitDamage_Ext")

            # 1c. Sanctum $0000 still spawns vanilla Overlord $0C
            h.put(0x7E00A0, 0x00)
            h.put(0x7E00A1, 0x00)
            h.put(0x7E0E30 + slot, 0)
            h.call("Ganondorf_SpawnFloorCollapse", x=slot, db=0x2A, long_call=False)
            self.assertEqual(h.get(0x7E0E30 + slot), 1)
            self.assertIn(0x0C, h.ram[0x0B00:0x0B08])

            # 2. Ganondorf_Dead in $012C runs boss dying puff ($06), SFX ($22/$1B),
            #    persists room boss flag ($0403|$80 & $7EF259|$08), unlocks shutters,
            #    no Beast spawn, and no Sanctum flag mutation
            h.spawns.clear()
            h.put(0x7E00A0, KEEP_ROOM & 0xFF)
            h.put(0x7E00A1, (KEEP_ROOM >> 8) & 0xFF)
            h.put(0x7E0DD0 + slot, 0x09)  # SprState active
            h.put(0x7E0DF0 + slot, 0x00)  # SprTimerA = 0
            h.put(0x7E0403, 0x00)
            h.put(KEEP_BOSS_SRAM_HI, 0x00)
            h.put16(0x7E0468, 0xAA01)  # verify full 16-bit STZ clears high byte too
            h.put16(0x7E068E, 0xBB01)
            h.put16(0x7E0690, 0xCC01)
            h.put(0x7E0466, 0x00)
            h.put(0x7E0011, 0x00)
            h.put(0x7E001B, 0x01)  # indoors for Palettes_Load_SpriteEnvironment
            h.put(0x7E0AAE, 0x00)
            h.put(0x7E0AB1, 0x00)
            h.put16(0x7E0AA8, 0x0200)  # verify Ganondorf_RestoreObjPal6 preserves $0AA8
            for off in range(0, 0x1E, 2):
                h.put16(0x7EC6C2 + off, 0x0000)  # simulate black-faded SP-6 from Ganondorf_DeathPal
            h.put(0x7E0015, 0x00)
            h.put(0x7E0136, 0x01)  # boss BGM active -> must restore Kalyxo Castle BGM ($10)
            h.put(0x7E012C, 0x1F)
            h.put(GANONDORF_FIGHT, 0x00)
            h.put(FINALE_CHECKPOINT, 0xA5)
            h.call("Ganondorf_Dead", x=slot, db=0x2A, long_call=False)
            self.assertEqual(h.get(0x7E0DD0 + slot), 0x06, "Keep $012C defeat must trigger Sprite_Dying puff burst")
            self.assertEqual(h.get(0x7E0DF0 + slot), 0x20)
            self.assertEqual(h.get(0x7E012C), 0x10, "Keep $012C defeat must restore Kalyxo Castle BGM ($10)")
            self.assertEqual(h.get(0x7E012E), 0x0C, "Boss defeat explosion SFX2 $0C expected (854a08a4f)")
            self.assertEqual(h.get(0x7E012F), 0x1B, "Victory shutter-unlock chime expected")
            self.assertTrue(h.get(0x7E0403) & 0x80, "Live boss-defeated flag $0403 bit 7 expected")
            self.assertTrue(h.get(KEEP_BOSS_SRAM_HI) & 0x08, "SRAM boss-defeated flag $7EF259 bit 3 expected")
            self.assertEqual((h.get16(0x7E0468), h.get16(0x7E068E), h.get16(0x7E0690)), (0, 0, 0))
            self.assertEqual((h.get(0x7E0011), h.get(0x7E0466)), (0x05, 0x01))
            self.assertEqual(h.get16(0x7E0AA8), 0x0200, "$0AA8 must be preserved by SP-6 restore")
            self.assertEqual(h.get(0x7E0015), 0x01, "CGRAM upload flag $15 must be set after SP-6 restore")
            self.assertTrue(
                any(h.get16(0x7EC6C2 + off) != 0 for off in range(0, 0x1E, 2)),
                "OBJ Pal 6 ($7EC6C2) must be restored non-black after Keep $012C defeat",
            )
            h.call("RoomState_IsSolved", db=0x2A, long_call=True)
            self.assertTrue(bool(h.cpu.c), "Keep $012C RoomState solved bit must be persisted on defeat")
            self.assertEqual(h.spawns, [], "LW Keep $012C defeat must not spawn Beast Ganon")
            self.assertFalse(
                any(h.get(0x7FF800 + g) == 0x03 for g in range(0x1E)),
                "Keep $012C defeat must clear in-flight Garnish $03 crumbling floor tiles",
            )
            self.assertEqual(h.get(GANONDORF_FIGHT), 0x00)
            self.assertEqual(h.get(FINALE_CHECKPOINT), 0xA5)

            # 2b. Re-entering $012C after defeat: Sprite_Ganondorf_Prep suppresses respawn
            #     and backfills RoomState without inverting $0468!
            h.put(0x7E0DD0 + slot, 0x08)
            h.put(0x7E0403, 0x00)  # simulate fresh room load before $0403 restore; SRAM $7EF259=$08 persists
            h.put16(0x7E0468, 0x0000)  # RoomState_InitShutters leaves $0468=0 on solved mode-$12 load
            h.put(0x7E0466, 0x00)
            h.call("Sprite_Ganondorf_Prep", x=slot, db=0x2A, long_call=True)
            self.assertEqual(h.get(0x7E0DD0 + slot), 0x00, "Defeated Keep $012C Ganondorf must NOT respawn")
            self.assertEqual(h.get16(0x7E0468), 0x0000)
            self.assertEqual(h.get(0x7E0466), 0x01)
            self.assertTrue(h.get(0x7E0403) & 0x80)

            # 3. Ganondorf_Dead in $0000 hands off to Beast Ganon and sets GanondorfFight = 3
            h.spawns.clear()
            h.put(0x7E00A0, 0x00)
            h.put(0x7E00A1, 0x00)
            h.put(0x7E0DD0 + slot, 0x09)
            h.put(0x7E0DF0 + slot, 0x00)
            h.put(GANONDORF_FIGHT, 0x01)
            h.call("Ganondorf_Dead", x=slot, db=0x2A, long_call=False)
            self.assertEqual(h.get(0x7E0DD0 + slot), 0x00)
            self.assertEqual(len(h.spawns), 1)
            beast_slot, beast_type = h.spawns[0]
            self.assertEqual(beast_type, 0xD3)
            self.assertEqual(h.get(0x7E0D80 + beast_slot), 0x08)  # !Beast_ActEnter
            self.assertEqual(h.get(GANONDORF_FIGHT), 0x03)
        finally:
            h.close()

    def test_keep_012c_defeated_reentry_full_loaddoors_prep_and_entryclose(self) -> None:
        h = self._new(db=0x00)
        try:
            # Mark $012C solved + boss defeated in SRAM (as left by Ganondorf_Dead)
            h.put16(0x7E00A0, KEEP_ROOM)
            h.put16(0x7E00A2, 0x0030)
            h.put(KEEP_BOSS_SRAM_HI, 0x08)
            h.call("RoomState_MarkSolved", db=0x2A, long_call=True)

            # 1. Underworld_LoadDoors ($01:B6B0 -> real RTS sentinel $01:FFFF) on solved mode-$12 $012C:
            #    must clear $AE ($0A -> $00) and leave $0468 = $0000 (open!)
            h.put(0x7E00AE, 0x0A)  # RoomTag_RoomTrigger
            h.put(0x7E00AF, 0x00)
            h.put16(0x7E0468, 0x0001)
            h.put16(0x7E068C, 0x0F00)
            h.put(0x7E01FF, 0xFF)
            h.put(0x7E01FE, 0xFE)
            h.cpu.mf = True
            h.cpu.xf = True
            h.cpu.k = 0x01
            h.cpu.pc = 0xB6B0
            h.cpu.db = 0x00
            h.cpu.sp = 0x01FD
            for _ in range(50000):
                if ((h.cpu.k << 16) | h.cpu.pc) == 0x01FFFF:
                    break
                h.lib.cpu_runOpcode(h.p)
            else:
                self.fail("Underworld_LoadDoors ($01:B6B0) timed out before RTS")
            self.assertEqual(h.get(0x7E00AE), 0x00, "Solved mode-$12 $012C must clear tag1 $AE (no repeat $1B chime)")
            self.assertEqual(h.get16(0x7E0468), 0x0000, "Solved $012C LoadDoors must keep $0468 == 0")

            # 2. RoomState_FlagSolvedShutter ($01:B0F3 hook target): marks door 0 shutter 0x18 OPEN in $068C
            h.put16(0x7E1980, 0x0018)
            h.call("RoomState_FlagSolvedShutter", x=0, y=0, db=0x00, mf=False, xf=False, long_call=True)
            self.assertTrue(h.get16(0x7E068C) & 0x8000, "Solved $012C must set door 0 OPEN bit in $068C")

            # 3. Sprite_Ganondorf_Prep suppresses respawn without disturbing $0468/$AE
            slot = 1
            h.put(0x7E0DD0 + slot, 0x08)
            h.call("Sprite_Ganondorf_Prep", x=slot, db=0x2A, long_call=True)
            self.assertEqual(h.get(0x7E0DD0 + slot), 0x00)
            self.assertEqual(h.get16(0x7E0468), 0x0000)

            # 4. Module07_02_0F entry check ($02:8BB1 -> $02:8BD7): RoomState_EntryClose must
            #    take .stay_open -> $0468 stays 0, $11 stays 0 (zero close freeze!), $012F stays 0!
            h.put(0x7E0011, 0x00)
            h.put(0x7E012F, 0x00)
            h.run_until(0x028BB1, {0x028BD7}, db=0x02, mf=True, xf=True)
            self.assertEqual(h.get16(0x7E0468), 0x0000, "Module07_02_0F must NOT re-close solved $012C shutter")
            self.assertEqual(h.get(0x7E0011), 0x00, "Module07_02_0F must NOT trigger $11=$05 freeze on solved $012C")
            self.assertEqual(h.get(0x7E012F), 0x00)
        finally:
            h.close()

    def test_keep_012c_ganon_ball_zero_frame1_shatter_across_arena(self) -> None:
        h = self._new(db=0x2A)
        try:
            # scawful's 512x512 Keep $012C: the whole 64x64 COLMAPA is one room. Without a
            # tile_types_0x012C.json dump, use a clean floor with an 8-tile ($40 px) wall
            # margin on every side, outside Ganondorf_MoveClamped's box.
            grid_clean = [0x00 if (8 <= x <= 55 and 8 <= y <= 55) else 0x01 for y in range(64) for x in range(64)]
            import json as _json
            tt_env = os.environ.get("OOS_SANCTUM_TILE_TYPES_JSON")
            tt_path = Path(tt_env) if tt_env else (ROM_PATH.parent.parent / "tile_types_0x012C.json")
            if tt_path.is_file():
                tt = _json.loads(tt_path.read_text(encoding="utf-8"))
                rows = tt["layers"][0]["rows"]
                grid_12c = [0] * 4096
                for y in range(64):
                    r = rows[y]
                    vals = (
                        [int(v, 16) for v in (r.get("hex") or r.get("bytes") or "").split()]
                        if isinstance(r, dict)
                        else ([int(v, 16) for v in r.split()] if isinstance(r, str) else r)
                    )
                    for x in range(64):
                        grid_12c[y * 64 + x] = vals[x]
            else:
                grid_12c = list(grid_clean)

            slot = 2
            h.put(0x7E001B, 0x01)
            h.put16(0x7E00A0, KEEP_ROOM)
            h.put(0x7E0022, 0x80)
            h.put(0x7E0023, 0x18)  # SW quadrant XH = $18
            h.put(0x7E0020, 0x80)
            h.put(0x7E0021, 0x05)  # SW quadrant YH = $05 (tile_y 32..63 -> y_hi=$05, y_lo=$00..$FF)
            h.put(0x7E0F20 + slot, 0x00)  # upper layer

            # Ganondorf_MoveClamped keeps him in the wide 512x512 box: room origin
            # ($22/$20 AND $FE00) = ($1800, $0400); X0+$70..X0+$190, Y0+$78..Y0+$168.
            def put_pos(x16: int, y16: int) -> None:
                h.put(0x7E0D10 + slot, x16 & 0xFF)
                h.put(0x7E0D30 + slot, x16 >> 8)
                h.put(0x7E0D00 + slot, y16 & 0xFF)
                h.put(0x7E0D20 + slot, y16 >> 8)

            def get_pos() -> tuple[int, int]:
                return (h.get(0x7E0D10 + slot) | (h.get(0x7E0D30 + slot) << 8),
                        h.get(0x7E0D00 + slot) | (h.get(0x7E0D20 + slot) << 8))

            for raw, want in (
                ((0x1830, 0x0450), (0x1870, 0x0478)),  # NW corner clamp
                ((0x19C0, 0x0590), (0x1990, 0x0568)),  # SE corner clamp
                ((0x1900, 0x0560), (0x1900, 0x0560)),  # Prep anchor stays put
            ):
                put_pos(*raw)
                h.put(0x7E0D50 + slot, 0x00)
                h.put(0x7E0D40 + slot, 0x00)
                h.call("Ganondorf_MoveClamped", x=slot, db=0x2A, long_call=False)
                self.assertEqual(get_pos(), want, f"MoveClamped from {raw[0]:#06x},{raw[1]:#06x}")

            shatters = []
            # Sweep the whole MoveClamped box (SprHeight=$10, ball cast $20 above him)
            # against the $012C floor: ZERO Frame-1 rally-ball shatters.
            h.ram[0x12000:0x13000] = bytes(grid_12c)
            for spr_x in range(0x1870, 0x1991, 0x10):
                for spr_y in range(0x0478, 0x0569, 0x10):
                    ball_y = spr_y - 0x10 - 0x20
                    for vx, vy in ((0x20, 0x20), (0xE0, 0x20), (0x00, 0x20)):
                        put_pos(spr_x, ball_y)
                        h.put(0x7E0D50 + slot, vx)
                        h.put(0x7E0D40 + slot, vy)
                        h.put(0x7E0E70 + slot, 0x00)
                        h.call("GanonBall_CheckBackground", x=slot, db=0x2A, long_call=False)
                        c_12c = h.get(0x7E0E70 + slot)
                        if c_12c != 0:
                            shatters.append((hex(spr_x), hex(spr_y), hex(vx), hex(vy), hex(c_12c)))
            self.assertEqual(shatters, [], f"Frame-1 rally-ball shatter(s) in 512x512 $012C: {shatters[:10]}")
        finally:
            h.close()

    def test_sanctum_door_gate_normal_vs_direct_beast_and_keep_012c_prep(self) -> None:
        h = self._new(db=0x2A)
        try:
            # 1. Room $012C: Sprite_Ganondorf_Prep always starts Human Ganondorf even if GanondorfFight == 3
            h.put(0x7E00A0, KEEP_ROOM & 0xFF)
            h.put(0x7E00A1, (KEEP_ROOM >> 8) & 0xFF)
            h.put(0x7E0136, 0x15)
            h.put(GANONDORF_FIGHT, 0x03)
            # Sprites load on the $0030 curtain door while Link's $20/$22 still hold
            # $0030 coordinates; the anchor must come from the room ID ($A0).
            h.put16(0x7E0022, 0x00F9)
            h.put16(0x7E0020, 0x0630)
            h.call("Sprite_Ganondorf_Prep", x=2, db=0x2A, long_call=True)
            self.assertEqual(
                (h.get(0x7E0D10 + 2) | (h.get(0x7E0D30 + 2) << 8),
                 h.get(0x7E0D00 + 2) | (h.get(0x7E0D20 + 2) << 8)),
                (0x1900, 0x0560),
                "Keep $012C anchor = room origin ($1800,$0400) + ($0100,$0160): "
                "inside the entry camera (top Y0+$110) for the arrival",
            )
            self.assertEqual(h.get(0x7E0D80 + 2), 0x00)  # Human Intro
            self.assertEqual(h.get(0x7E0EC0 + 2), 0x09)  # SprMiscF = !Ganon_TotalHits
            # The arrival starts in silence (SPC fade $F1); Ganondorf_PlayTheme
            # brings in the Keep theme $0C on the reveal (ganondorf_cinema.asm).
            self.assertEqual(h.get(0x7E012C), 0xF1)
            h.put(0x7E012C, 0x00)
            h.call("Ganondorf_PlayTheme", x=2, db=0x2A, long_call=True)
            self.assertEqual(h.get(0x7E012C), 0x0C)

            # DoorGate in $012C immediately opens (CLC) without spawning
            h.call("Ganondorf_DoorGate", db=0x01, long_call=True)
            self.assertFalse(bool(h.cpu.c))

            # 2. Sanctum $0000 normal path (GanondorfFight == 0): spawns Human Ganondorf, sets GanondorfFight = 1
            h.ram[0x0DD0:0x0DE0] = b"\x00" * 16
            h.spawns.clear()
            h.put(0x7E00A0, 0x00)
            h.put(0x7E00A1, 0x00)
            h.put(KYDREEOK_ROOM_FLAG, 0x08)
            h.put(FINALE_BEAT, 0x01)
            h.put(GANONDORF_FIGHT, 0x00)
            h.call("Ganondorf_DoorGate", db=0x01, long_call=True)
            self.assertTrue(bool(h.cpu.c))
            self.assertEqual(len(h.spawns), 1)
            s_human = h.spawns[0][0]
            self.assertEqual(h.get(0x7E0D80 + s_human), 0x00)
            self.assertEqual(h.get(GANONDORF_FIGHT), 0x01)

            # 3. Sanctum $0000 direct Beast path (GanondorfFight == 3 pre-armed): spawns Beast directly
            h.ram[0x0DD0:0x0DE0] = b"\x00" * 16
            h.spawns.clear()
            h.put(0x7E00A0, 0x00)
            h.put(0x7E00A1, 0x00)
            h.put(KYDREEOK_ROOM_FLAG, 0x08)
            h.put(FINALE_BEAT, 0x01)
            h.put(GANONDORF_FIGHT, 0x03)
            h.call("Ganondorf_DoorGate", db=0x01, long_call=True)
            self.assertTrue(bool(h.cpu.c))
            self.assertEqual(len(h.spawns), 1)
            s_beast = h.spawns[0][0]
            self.assertEqual(h.get(0x7E0D80 + s_beast), 0x08)  # !Beast_ActEnter
            self.assertEqual(h.get(0x7E0EC0 + s_beast), 0x06)  # SprMiscF = !Beast_CoreHits
            self.assertEqual(h.get(GANONDORF_FIGHT), 0x03)

            # 4. Direct helper Ganondorf_PrepBeastDirect initializes slot as Beast + guards song $1F
            h.put(0x7E012C, 0x00)
            h.put(0x7E0136, 0x00)  # OW song bank -> must NOT write $1F
            h.put(GANONDORF_FIGHT, 0x00)
            h.call("Ganondorf_PrepBeastDirect", x=4, db=0x00, long_call=True)
            self.assertEqual(h.get(0x7E0D80 + 4), 0x08)
            self.assertEqual(h.get(GANONDORF_FIGHT), 0x03)
            self.assertEqual(h.get(0x7E012C), 0x00)
        finally:
            h.close()

    def test_vblank_boss_dma_zero_midframe_forced_blank_and_stream_completion(self) -> None:
        h = self._new(db=0x2A)
        try:
            ganon_gfx = self.labels["Oracle_GanondorfGraphics"] & 0xFFFFFF
            floor_gfx = self.labels["Oracle_GanondorfFloorGraphics"] & 0xFFFFFF
            beast_gfx = self.labels["Oracle_BeastGraphics"] & 0xFFFFFF
            arbiter_active = h.addr("Slot1_ArbiterActive")
            frame_spent = h.addr("VBlank_FrameSpent")
            budget_rem = h.addr("VBlank_BudgetRem")

            # A. Sanctum Direct-Beast ($0000, GanondorfFight == $03, bright display $13=$0F):
            #    must skip Human 8 KiB DMA, emit ZERO $2100 forced blank & ZERO mid-frame DMAs,
            #    and arm BossReinject = $C0 for 32-frame (256 B/VBlank) VBlank streaming.
            h.clear_hw_log()
            h.put(0x7E001B, 0x01)
            h.put(0x7E0013, 0x0F)
            h.put(0x7E00A0, 0x00)
            h.put(0x7E00A1, 0x00)
            h.put(0x7E0136, 0x15)
            h.put(GANONDORF_FIGHT, 0x03)
            h.put(BOSS_REINJECT, 0x00)
            h.call("Sprite_Ganondorf_Prep", x=1, db=0x2A, long_call=True)
            self.assertEqual(h.get(BOSS_REINJECT), 0xC0)
            self.assertEqual(h.get(0x7E0D80 + 1), 0x08)  # !Beast_ActEnter
            self.assertEqual([w for w in h.hw_writes if w[0] == 0x2100], [])
            self.assertEqual(h.dmas, [], "No mid-frame DMA permitted while display is bright ($13=$0F)")

            # While BossReinject < 0 ($C0), Sprite_Ganondorf_Long skips draw/main cleanly
            h.put(0x7E0DD0 + 1, 0x09)
            h.put(0x7E0DF0 + 1, 0x05)
            h.call("Sprite_Ganondorf_Long", x=1, db=0x2A, long_call=True)
            self.assertEqual(h.get(0x7E0D80 + 1), 0x08)
            self.assertEqual(h.get(0x7E0DF0 + 1), 0x05)

            # Stream all 32 Beast stages (256 B/VBlank) via Ganondorf_NmiUpload (M=8, X=16, DBR=$00).
            # ApplyBeastPalette sets $15 = 1 (512 B CGRAM DMA), so the first NMI must defer
            # Ganondorf_NmiUpload (C=0, 0 DMAs, BossReinject preserved at $C0) to stay within
            # the VBlank budget, then stream all 32 stages once $14 == $15 == 0.
            if arbiter_active and frame_spent and budget_rem:
                h.put(arbiter_active, 1)
                h.put16(frame_spent, 0)
                h.put16(budget_rem, 8192)
            h.clear_hw_log()
            self.assertEqual(h.get(0x7E0015), 0x01)
            h.call("Ganondorf_NmiUpload", db=0x00, mf=True, xf=False, long_call=True)
            self.assertFalse(bool(h.cpu.c), "Must defer 1 VBlank when CGRAM $15 != 0")
            self.assertEqual(h.get(BOSS_REINJECT), 0xC0)
            self.assertEqual(h.dmas, [])
            h.put(0x7E0015, 0x00)
            h.put(0x7E0014, 0x01)
            h.call("Ganondorf_NmiUpload", db=0x00, mf=True, xf=False, long_call=True)
            self.assertFalse(bool(h.cpu.c), "Must defer 1 VBlank when stripes $14 != 0")
            self.assertEqual(h.get(BOSS_REINJECT), 0xC0)
            self.assertEqual(h.dmas, [])
            h.put(0x7E0014, 0x00)
            # 4-page 8 KiB Beast sheet: 32 stages $C0..$DF -> VRAM $5000..$5FFF.
            for stage in range(32):
                h.call("Ganondorf_NmiUpload", db=0x00, mf=True, xf=False, long_call=True)
                self.assertTrue(bool(h.cpu.c), f"Beast VBlank stage {stage} must return C=1")
                expected_next = 0x00 if stage == 31 else (0xC0 + stage + 1)
                self.assertEqual(h.get(BOSS_REINJECT), expected_next)
            self.assertEqual([w for w in h.hw_writes if w[0] == 0x2100], [])
            self.assertEqual(len(h.dmas), 32)
            for stage, dma in enumerate(h.dmas):
                self.assertEqual(dma["vram"], 0x5000 + stage * 0x0080)
                self.assertEqual(dma["src"], beast_gfx + stage * 0x0100)
                self.assertEqual(dma["size"], 0x0100)
                self.assertEqual((dma["vmain"], dma["dmap"], dma["bbad"]), (0x80, 0x01, 0x18))
            if arbiter_active and frame_spent:
                self.assertEqual(h.get16(frame_spent), 32 * 256)

            # B. Keep ($012C) Human Ganondorf on bright display ($13=$0F):
            #    arms BossReinject = $80, streams 24x256 B GanondorfGraphics ($5000..$5B80)
            #    + 8x256 B GanondorfFloorGraphics ($5C00..$5F80) with ZERO $2100 writes.
            h.clear_hw_log()
            h.put(0x7E001B, 0x01)
            h.put(0x7E0013, 0x0F)
            h.put(0x7E00A0, KEEP_ROOM & 0xFF)
            h.put(0x7E00A1, (KEEP_ROOM >> 8) & 0xFF)
            h.put(KEEP_BOSS_SRAM_HI, 0x00)
            h.put(0x7E0403, 0x00)
            h.put(BOSS_REINJECT, 0x00)
            h.call("Sprite_Ganondorf_Prep", x=2, db=0x2A, long_call=True)
            self.assertEqual(h.get(BOSS_REINJECT), 0x80)
            self.assertEqual([w for w in h.hw_writes if w[0] == 0x2100], [])
            self.assertEqual(h.dmas, [])

            # Human Ganondorf Prep also sets $15 = 1 (CGRAM palette update); first NMI defers cleanly.
            # Also verify deferral while $11 != 0 (inter-room scroll $02 / shutter slam $05) or
            # $19 != 0 (vanilla Graphics_IncrementalVRAMUpload $50..$5F) so vanilla spriteset=$12
            # finishes before Ganondorf streams VRAM $5000..$5FFF, and verify .streaming holds
            # SprTimerA = $40 during SprAction == 0 so Intro gets its full 64-frame fade-in!
            self.assertEqual(h.get(0x7E0015), 0x01)
            for reg, val, label in (
                (0x7E0015, 0x01, "CGRAM $15"),
                (0x7E0011, 0x02, "inter-room scroll $11=$02"),
                (0x7E0011, 0x05, "shutter slam $11=$05"),
                (0x7E0019, 0x50, "vanilla incremental VRAM $19=$50"),
            ):
                h.put(0x7E0011, 0x00)
                h.put(0x7E0014, 0x00)
                h.put(0x7E0015, 0x00)
                h.put(0x7E0019, 0x00)
                h.put(reg, val)
                h.call("Ganondorf_NmiUpload", db=0x00, mf=True, xf=False, long_call=True)
                self.assertFalse(bool(h.cpu.c), f"Must defer VBlank during {label}")
                self.assertEqual(h.get(BOSS_REINJECT), 0x80)
                self.assertEqual(h.dmas, [])
            h.put(0x7E0011, 0x00)
            h.put(0x7E0014, 0x00)
            h.put(0x7E0015, 0x00)
            h.put(0x7E0019, 0x00)

            # While BossReinject is streaming ($80), Sprite_Ganondorf_Long must keep SprTimerA = $40
            # on Intro (SprAction == 0) so fade-in isn't truncated!
            h.put(0x7E0D80 + 2, 0x00)
            h.put(0x7E0DF0 + 2, 0x12)
            h.call("Sprite_Ganondorf_Long", x=2, db=0x2A, long_call=True)
            self.assertEqual(h.get(0x7E0DF0 + 2), 0x40, ".streaming must hold SprTimerA=$40 during Intro")
            # The 8 KiB Beast stream in A spent the whole 8192 B test budget; NMI
            # re-arms it every frame, so re-arm it before the Keep stream.
            if arbiter_active and frame_spent and budget_rem:
                h.put16(frame_spent, 0)
                h.put16(budget_rem, 8192)
            for stage in range(32):
                h.call("Ganondorf_NmiUpload", db=0x00, mf=True, xf=False, long_call=True)
                self.assertTrue(bool(h.cpu.c), f"Ganondorf VBlank stage {stage} must return C=1")
                expected_next = 0x00 if stage == 31 else (0x80 + stage + 1)
                self.assertEqual(h.get(BOSS_REINJECT), expected_next)
            self.assertEqual([w for w in h.hw_writes if w[0] == 0x2100], [])
            self.assertEqual(len(h.dmas), 32)
            for stage in range(24):
                self.assertEqual(h.dmas[stage]["vram"], 0x5000 + stage * 0x0080)
                self.assertEqual(h.dmas[stage]["src"], ganon_gfx + stage * 0x0100)
                self.assertEqual(h.dmas[stage]["size"], 0x0100)
            for sub in range(8):
                dma = h.dmas[24 + sub]
                self.assertEqual(dma["vram"], 0x5C00 + sub * 0x0080)
                self.assertEqual(dma["src"], floor_gfx + sub * 0x0100)
                self.assertEqual(dma["size"], 0x0100)

            # C. Room-exit abort: leaving arena ($0030 or outdoors) aborts cleanly with C=0, 0 DMAs
            for ind, room in ((0x01, 0x0030), (0x01, 0x0020), (0x00, 0x0000)):
                h.clear_hw_log()
                h.put(0x7E001B, ind)
                h.put(0x7E00A0, room & 0xFF)
                h.put(0x7E00A1, (room >> 8) & 0xFF)
                h.put(BOSS_REINJECT, 0x83)
                h.call("Ganondorf_NmiUpload", db=0x00, mf=True, xf=False, long_call=True)
                self.assertFalse(bool(h.cpu.c))
                self.assertEqual(h.get(BOSS_REINJECT), 0x00)
                self.assertEqual(h.dmas, [])

            # D. Forced-blank synchronous path ($13=$80): DMAs immediately without touching $2100
            h.clear_hw_log()
            h.put(0x7E0013, 0x80)
            h.put(BOSS_REINJECT, 0x01)
            h.call("ApplyGanondorfGraphics", db=0x2A, long_call=True)
            self.assertEqual(h.get(BOSS_REINJECT), 0x00)
            self.assertEqual([w for w in h.hw_writes if w[0] == 0x2100], [])
            self.assertEqual([(d["vram"], d["size"]) for d in h.dmas], [(0x5000, 0x1800), (0x5C00, 0x0800)])

            h.clear_hw_log()
            h.put(0x7E0013, 0x80)
            h.put(BOSS_REINJECT, 0x01)
            h.call("ApplyBeastGraphics", db=0x2A, long_call=False)
            self.assertEqual(h.get(BOSS_REINJECT), 0x00)
            self.assertEqual([w for w in h.hw_writes if w[0] == 0x2100], [])
            self.assertEqual([(d["vram"], d["size"]) for d in h.dmas], [(0x5000, 0x2000)])  # 4-page 8 KiB sheet
        finally:
            h.close()

    def test_garo_mask_blocked_damage_branch_and_ganondorf_intro_palette_refresh(self) -> None:
        # 1. Verify Masks/garo_mask.asm ($06:ED92) encodes BEQ +1 ; RTL (F0 01 6B), NOT D0 9F crash!
        pc_bne = snes_to_pc(0x06ED92)
        self.assertEqual(
            self.rom[pc_bne : pc_bne + 3],
            b"\xF0\x01\x6B",
            f"$06:ED92 must be F0 01 6B (BEQ +1 ; RTL), got {self.rom[pc_bne : pc_bne + 3].hex()}",
        )

        h = self._new(db=0x06)
        try:
            # Execute real $06:ED8E on an invulnerable sprite ($0E60,X & $40 != 0, e.g. Ganondorf $D3):
            # must exit cleanly via RTL at $06:ED94 instead of jumping backward into $06:ED33 COP crash!
            slot = 0
            h.put(0x7E0E60 + slot, 0x40)
            h.put(0x7E0E20 + slot, 0xD3)
            end_pc = h.run_until(0x06ED8E, {0x06ED94, 0x06ED9F, 0x06ED95}, x=slot, db=0x06, mf=True, xf=True)
            self.assertIn(end_pc, {0x06ED94, 0x06ED9F}, "Invulnerable sprite damage must exit cleanly via RTL")

            # 2. Simulate Module07_02 overwriting $7EC4C2/$7EC6C2 with Castle SP-6 palette after Prep:
            #    Ganondorf_Intro first active frame must refresh $7EC4C2 from GanondorfPalette,
            #    zero live $7EC6C2, and subsequent frames must fade $7EC6C2 into true GanondorfPalette!
            pal_addr = h.addr("GanondorfPalette")
            self.assertIsNotNone(pal_addr)
            pal_pc = snes_to_pc(pal_addr)
            want_pal = [
                int.from_bytes(self.rom[pal_pc + 2 + i * 2 : pal_pc + 4 + i * 2], "little")
                for i in range(15)
            ]
            h.put(0x7E00A0, KEEP_ROOM & 0xFF)
            h.put(0x7E00A1, (KEEP_ROOM >> 8) & 0xFF)
            h.put(0x7E0D80 + slot, 0x00)  # SprAction = Intro
            h.put(0x7E0DA0 + slot, 0x00)  # SprMiscA = 0 (first active frame)
            h.put(0x7E0DF0 + slot, 0x40)  # SprTimerA = $40
            for i in range(15):
                h.put16(0x7EC4C2 + i * 2, 0x7FFF)  # Castle SP-6 clobber
                h.put16(0x7EC6C2 + i * 2, 0x7FFF)
            h.call("Ganondorf_Intro", x=slot, db=0x2A, long_call=False)
            self.assertEqual(h.get(0x7E0DA0 + slot), 0x01)
            self.assertEqual(
                [h.get16(0x7EC4C2 + i * 2) for i in range(15)],
                want_pal,
                "Ganondorf_Intro must refresh $7EC4C2 with true GanondorfPalette",
            )
            self.assertEqual(
                [h.get16(0x7EC6C2 + i * 2) for i in range(15)],
                [0] * 15,
                "Ganondorf_Intro must black live $7EC6C2 before fade-in",
            )
            # Skip the hidden gather beat (SprMiscA 1) to the materialize beat
            # (SprMiscA 2, ganondorf_cinema.asm). Run 16 fade steps (even frames)
            # -> live $7EC6C2 reaches exact GanondorfPalette!
            h.put(0x7E0DA0 + slot, 0x02)
            h.put(0x7E0DF0 + slot, 0x40)
            h.put(0x7E001A, 0x00)
            for _ in range(16):
                h.call("Ganondorf_Intro", x=slot, db=0x2A, long_call=False)
            self.assertEqual(
                [h.get16(0x7EC6C2 + i * 2) for i in range(15)],
                want_pal,
                "Ganondorf_FadeIn must converge live $7EC6C2 to authentic GanondorfPalette",
            )
        finally:
            h.close()


if __name__ == "__main__":
    unittest.main()

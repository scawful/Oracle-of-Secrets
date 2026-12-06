"""Fortress of Secrets Tingle Map ($7EF396 bit $80) and Q1 Room-Keyed Ganondorf
Split-Arena ($0020 LW Upper Kalyxo Castle Keep vs $0000 Sanctum) tests.

Verifies via source contracts and compiled 65816 execution (Lakesnes CPU core):
1. CheckForTingleMaps ($0288FF hook in Dungeons/dungeons.asm) gates Fortress of
   Secrets ($040C == $1A) strictly on TingleMaps ($7EF396) bit $80 (Z=1 blocks,
   Z=0 permits) while preserving OOSX Stage A ($00/$1C/$1E/$FF) parity.
2. GBC Tingle (Sprites/NPCs/tingle.asm, WORLDFLAG != 0) sells the Fortress map
   independently for 150 rupees, setting TingleMaps |= $80 and DungeonMapSet1
   |= $0004 without advancing Light World TingleId, using only existing safe
   message IDs ($018E/$018F/$0190/$0197/$0198).
3. Ganondorf ($D3, Sprites/Bosses/ganondorf.asm + ganondorf_ball_effects.asm):
   - Runs standalone Human/Phantom Ganondorf volley duel in LW Keep ($0020):
     balls/bats/shards stay inside arena, BossReinject_Set fires on fairy
     revive, stomp skips Sanctum falling-floor overlords, and Ganondorf_Dead
     exits cleanly without spawning Beast Ganon or mutating GanondorfFight /
     FinaleContinueCheckpoint.
   - Retains full Ganondorf -> Beast Ganon progression in Sanctum ($0000) and
     supports direct Beast Ganon entry when GanondorfFight == $03 is pre-armed
     or via Ganondorf_PrepBeastDirect.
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
BALL_FX_ASM = ROOT / "Sprites" / "Bosses" / "ganondorf_ball_effects.asm"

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
        off = self.ram_offset(a)
        if off is not None:
            self.ram[off] = v & 0xFF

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
        long_call: bool = False,
        max_steps: int = 50000,
    ) -> int:
        target = self.addr(name)
        assert target is not None, f"Symbol not found: {name}"
        self.cpu.mf = True
        self.cpu.xf = True
        self.cpu.a = a & 0xFF
        self.cpu.x = x & 0xFF
        self.cpu.y = y & 0xFF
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
        self.assertIn("!Ganondorf_KeepRoom         = $20", ganon)
        self.assertIn("!Ganondorf_KeepBossSramHi   = $7EF001+(!Ganondorf_KeepRoom*2)", ganon)
        self.assertIn("Ganondorf_IsKeepRoom:", ganon)
        self.assertIn("Ganondorf_IsArenaRoom:", ganon)
        self.assertIn("Ganondorf_PrepBeastDirect:", ganon)
        self.assertIn('assert pc() <= $2AF000', ganon)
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

    def test_ball_inside_arena_and_boss_reinject_allow_keep_020_and_sanctum_000(self) -> None:
        h = self._new(db=0x2A)
        try:
            # GanonBall_InsideArena
            h.put(0x7E001B, 1)  # indoors
            h.put(0x7E0023, 0x00)
            h.put(0x7E0021, 0x00)
            h.put(0x7E0D30 + 3, 0x00)  # SprXH
            h.put(0x7E0D20 + 3, 0x00)  # SprYH
            for room, expect_outside in ((0x0000, False), (0x0020, False), (0x0002, True), (0x0030, True), (0x0120, True)):
                h.put(0x7E00A0, room & 0xFF)
                h.put(0x7E00A1, (room >> 8) & 0xFF)
                h.call("GanonBall_InsideArena", x=3, db=0x2A, long_call=False)
                self.assertEqual(bool(h.cpu.c), expect_outside, f"GanonBall_InsideArena room=${room:04X}")

            # Outdoors ($1B == 0) always outside
            h.put(0x7E001B, 0)
            h.put(0x7E00A0, 0x20)
            h.put(0x7E00A1, 0x00)
            h.call("GanonBall_InsideArena", x=3, db=0x2A, long_call=False)
            self.assertTrue(bool(h.cpu.c))

            # BossReinject_Set fires for $0000, $0002, $0020 and ignores others
            for room, expect_reinject in ((0x0000, 1), (0x0002, 1), (0x0020, 1), (0x0010, 0), (0x0030, 0), (0x0120, 0)):
                h.put(BOSS_REINJECT, 0)
                h.put(0x7E031F, 0)
                h.put(0x7E00A0, room & 0xFF)
                h.put(0x7E00A1, (room >> 8) & 0xFF)
                h.call("BossReinject_Set", db=0x09, long_call=True)
                self.assertEqual(h.get(0x7E031F), 0x90)
                self.assertEqual(h.get(BOSS_REINJECT), expect_reinject, f"BossReinject_Set room=${room:04X}")
        finally:
            h.close()

    def test_keep_020_skips_floor_collapse_and_ends_without_beast_spawn(self) -> None:
        h = self._new(db=0x2A)
        try:
            slot = 1
            # 1. Floor collapse skipped in $0020, spawned in $0000
            h.put(0x7E00A0, 0x20)
            h.put(0x7E00A1, 0x00)
            h.put(0x7E0E30 + slot, 0)  # SprSubtype
            h.call("Ganondorf_SpawnFloorCollapse", x=slot, db=0x2A, long_call=False)
            self.assertEqual(h.get(0x7E0E30 + slot), 0)
            self.assertEqual(bytes(h.ram[0x0B00:0x0B08]), b"\x00" * 8)

            h.put(0x7E00A0, 0x00)
            h.call("Ganondorf_SpawnFloorCollapse", x=slot, db=0x2A, long_call=False)
            self.assertEqual(h.get(0x7E0E30 + slot), 1)
            self.assertIn(0x0C, h.ram[0x0B00:0x0B08])

            # 2. Ganondorf_Dead in $0020 runs boss dying puff ($06), SFX ($22/$1B),
            #    persists room boss flag ($0403|$80 & $7EF041|$08), unlocks shutters,
            #    no Beast spawn, and no Sanctum flag mutation
            h.spawns.clear()
            h.put(0x7E00A0, 0x20)
            h.put(0x7E00A1, 0x00)
            h.put(0x7E0DD0 + slot, 0x09)  # SprState active
            h.put(0x7E0DF0 + slot, 0x00)  # SprTimerA = 0
            h.put(0x7E0403, 0x00)
            h.put(0x7EF041, 0x00)
            h.put(0x7E0468, 0x01)
            h.put(0x7E068E, 0x01)
            h.put(0x7E0690, 0x01)
            h.put(0x7E0466, 0x00)
            h.put(0x7E0011, 0x00)
            h.put(GANONDORF_FIGHT, 0x00)
            h.put(FINALE_CHECKPOINT, 0xA5)
            h.call("Ganondorf_Dead", x=slot, db=0x2A, long_call=False)
            self.assertEqual(h.get(0x7E0DD0 + slot), 0x06, "Keep $0020 defeat must trigger Sprite_Dying puff burst")
            self.assertEqual(h.get(0x7E0DF0 + slot), 0x20)
            self.assertEqual(h.get(0x7E012E), 0x22, "Boss defeat explosion SFX expected")
            self.assertEqual(h.get(0x7E012F), 0x1B, "Victory shutter-unlock chime expected")
            self.assertTrue(h.get(0x7E0403) & 0x80, "Live boss-defeated flag $0403 bit 7 expected")
            self.assertTrue(h.get(0x7EF041) & 0x08, "SRAM boss-defeated flag $7EF041 bit 3 expected")
            self.assertEqual((h.get(0x7E0468), h.get(0x7E068E), h.get(0x7E0690)), (0, 0, 0))
            self.assertEqual((h.get(0x7E0011), h.get(0x7E0466)), (0x05, 0x01))
            self.assertEqual(h.spawns, [], "LW Keep $0020 defeat must not spawn Beast Ganon")
            self.assertEqual(h.get(GANONDORF_FIGHT), 0x00)
            self.assertEqual(h.get(FINALE_CHECKPOINT), 0xA5)

            # 2b. Re-entering $0020 after defeat: Sprite_Ganondorf_Prep suppresses respawn
            #     and keeps shutters unlocked cleanly!
            h.put(0x7E0DD0 + slot, 0x08)
            h.put(0x7E0403, 0x00)  # simulate fresh room load before $0403 restore; SRAM $7EF041=$08 persists
            h.put(0x7E0468, 0x01)
            h.put(0x7E0466, 0x00)
            h.call("Sprite_Ganondorf_Prep", x=slot, db=0x2A, long_call=True)
            self.assertEqual(h.get(0x7E0DD0 + slot), 0x00, "Defeated Keep $0020 Ganondorf must NOT respawn")
            self.assertEqual(h.get(0x7E0468), 0x00)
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

    def test_sanctum_door_gate_normal_vs_direct_beast_and_keep_020_prep(self) -> None:
        h = self._new(db=0x2A)
        try:
            # 1. Room $0020: Sprite_Ganondorf_Prep always starts Human Ganondorf even if GanondorfFight == 3
            h.put(0x7E00A0, 0x20)
            h.put(0x7E00A1, 0x00)
            h.put(0x7E0136, 0x15)
            h.put(GANONDORF_FIGHT, 0x03)
            h.call("Sprite_Ganondorf_Prep", x=2, db=0x2A, long_call=True)
            self.assertEqual(h.get(0x7E0D80 + 2), 0x00)  # Human Intro
            self.assertEqual(h.get(0x7E0EC0 + 2), 0x09)  # SprMiscF = !Ganon_TotalHits
            self.assertEqual(h.get(0x7E012C), 0x1F)

            # DoorGate in $0020 immediately opens (CLC) without spawning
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


if __name__ == "__main__":
    unittest.main()

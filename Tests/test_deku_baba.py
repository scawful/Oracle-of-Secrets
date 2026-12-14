#!/usr/bin/env python3
"""Asar + LakeSnes compiled 65816 tests for Minish Cap Deku Baba ($86) & Deku Stick Drop."""
from __future__ import annotations

import ctypes as C
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _lakesnes_cache import find_lakesnes as _cache_find_lakesnes, load_lakesnes_lib  # noqa: E402
from d4_compiled_fight_check import Cpu  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Scripts" / "Generate"))
import build_deku_baba_art as baba_art  # noqa: E402

SPR_Y, SPR_X, SPR_YH, SPR_XH = 0x0D00, 0x0D10, 0x0D20, 0x0D30
SPR_YSPD, SPR_XSPD = 0x0D40, 0x0D50
SPR_ACTION, SPR_FRAME = 0x0D80, 0x0D90
SPR_MISCA, SPR_MISCB = 0x0DA0, 0x0DB0
SPR_STATE, SPR_MISCC, SPR_TIMERA = 0x0DD0, 0x0DE0, 0x0DF0
SPR_TYPE, SPR_SUBTYPE, SPR_NBROAM = 0x0E20, 0x0E30, 0x0E40
SPR_HEALTH, SPR_PROPS, SPR_MISCD = 0x0E50, 0x0E60, 0x0E90
SPR_RECOIL, SPR_MISCE, SPR_MISCF = 0x0EA0, 0x0EB0, 0x0EC0
SPR_FLOOR, SPR_HEIGHT, SPR_HITBOX = 0x0F20, 0x0F70, 0x0F60
SPR_DEFL, SPR_BUMP, SPR_FLASH, SPR_BULLETPROOF = 0x0CAA, 0x0CD2, 0x0B89, 0x0BA0

ANCI_Y, ANCI_X = 0x0BFA, 0x0C04
ANCI_YH, ANCI_XH = 0x0C0E, 0x0C18
ANCI_TYPE = 0x0C4A

LINK_Y, LINK_X = 0x0020, 0x0022
CAM_X, CAM_Y = 0x00E2, 0x00E8
OAM, OAM_HI = 0x0800, 0x0A20

DEKU_STICKS = 0x7EF395
BABA_VRAM_STATE = 0x7F57F2
BABA_LAST_AREA = 0x7F57F3
BABA_LAST_IND = 0x7F57F4
LEAF_VRAM_STATE = 0x7F57F5
MOB_VRAM_STATE = 0x7F57FC
LYRA_VRAM_STATE = 0x7F540D
POE_VRAM_STATE = 0x7F540A
NMI_CUSTOM_DMA_USED = 0x7F57D1


def find_lakesnes() -> Path | None:
    return _cache_find_lakesnes(root=ROOT)


def parse_sym(sym_path: Path) -> dict[str, int]:
    labels: dict[str, int] = {}
    for line in sym_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        m = re.match(r"^([0-9A-Fa-f]{2}):([0-9A-Fa-f]{4})\s+(\S+)$", line.strip())
        if m and ":" not in m.group(3):
            labels[m.group(3)] = (int(m.group(1), 16) << 16) | int(m.group(2), 16)
    return labels


def lorom_pc(addr: int) -> int:
    return ((addr >> 16) & 0x7F) * 0x8000 + (addr & 0x7FFF)


HARNESS_ASM = r"""
lorom
!DISABLE_ITEMS = 0
incsrc "Config/feature_flags.asm"
incsrc "Config/module_flags.asm"

incsrc "Core/structs.asm"
incsrc "Core/sram.asm"
incsrc "Core/symbols.asm"
incsrc "Core/sprite_macros.asm"
incsrc "Sprites/sprite_registry_ids.asm"

Sprite_CheckActive = $30FE00
Sprite_CheckIfRecoiling = $30FE20

org $308000
incsrc "Core/sprite_new_table.asm"

org $328000
incsrc "Sprites/Enemies/deku_baba.asm"
incsrc "Sprites/Objects/deku_flower_gfx.asm"
incsrc "Sprites/Enemies/pig_moblin.asm"
incsrc "Sprites/Enemies/lyra_sea_enemies.asm"
incsrc "Sprites/Enemies/night_poe.asm"
"""


def build_rom() -> tuple[bytes, dict[str, int], str]:
    asar = shutil.which("asar")
    if not asar:
        raise AssertionError("asar binary required")
    with tempfile.TemporaryDirectory(prefix="oos-baba-asm-") as tmp:
        td = Path(tmp)
        src, rom, sym = td / "main.asm", td / "test.sfc", td / "test.sym"
        src.write_text(HARNESS_ASM, encoding="utf-8")
        # Seed vanilla Follower_Main.execute LDA.l $7EF3CC preimage at $099FC4
        # (required by pig_moblin.asm when Core/sram.asm defines !MakuTree_SiegeActive)
        buf = bytearray(0x400000)
        buf[lorom_pc(0x099FC4):lorom_pc(0x099FC4) + 4] = b"\xAF\xCC\xF3\x7E"
        rom.write_bytes(buf)
        res = subprocess.run(
            [asar, "--no-title-check", "-I" + str(ROOT), "--symbols=wla",
             f"--symbols-path={sym}", str(src), str(rom)],
            cwd=str(ROOT), capture_output=True, text=True, errors="replace",
        )
        if res.returncode != 0:
            raise AssertionError(f"asar failed:\n{res.stdout}\n{res.stderr}")
        return rom.read_bytes(), parse_sym(sym), res.stdout + res.stderr


def lakesnes_lib():
    return load_lakesnes_lib(root=ROOT, cpu_cls=Cpu, optional=True)


class Harness:
    def __init__(self, lib, rom: bytes, labels: dict[str, int]):
        self.lib = lib
        self.rom = rom
        self.labels = labels
        self.ram = bytearray(0x20000)
        self.stubs: dict[int, str] = {}
        self.handlers: dict[str, object] = {}
        self.calls: list[str] = []
        self.sfx2: list[int] = []
        self.sfx3: list[int] = []
        self.dma_transfers: list[tuple[int, int, int, bytes]] = []
        self.io: dict[int, int] = {}
        self.shadow_dp: tuple[int, int] | None = None
        self.dmg_to_player_coords: list[tuple[int, int]] = []
        self.dmg_to_player_carry: bool = False
        self.spawned_types: list[tuple[int, int]] = []
        self._read_cb = C.CFUNCTYPE(C.c_uint8, C.c_void_p, C.c_uint32)(lambda _, a: self.read(a))
        self._write_cb = C.CFUNCTYPE(None, C.c_void_p, C.c_uint32, C.c_uint8)(lambda _, a, v: self.write(a, v))
        self._idle_cb = C.CFUNCTYPE(None, C.c_void_p, C.c_bool)(lambda *_: None)
        self.p = lib.cpu_init(None, self._read_cb, self._write_cb, self._idle_cb)
        self.cpu = self.p.contents
        self._install_stubs()

    def addr(self, name: str) -> int:
        return self.labels[name]

    @staticmethod
    def ram_offset(addr: int) -> int | None:
        bank = (addr >> 16) & 0xFF
        lo = addr & 0xFFFF
        if bank in (0x7E, 0x7F):
            return addr - 0x7E0000
        if (bank & 0x7F) < 0x40 and lo < 0x2000:
            return lo
        return None

    def read(self, addr: int) -> int:
        if addr in self.stubs:
            return 0x6B
        off = self.ram_offset(addr)
        if off is not None:
            return self.ram[off]
        lo = addr & 0xFFFF
        if lo in self.io:
            return self.io[lo]
        if addr & 0x8000:
            pc = lorom_pc(addr)
            return self.rom[pc] if pc < len(self.rom) else 0
        return 0

    def write(self, addr: int, val: int) -> None:
        val &= 0xFF
        off = self.ram_offset(addr)
        if off is not None:
            self.ram[off] = val
            if off == 0x012E:
                self.sfx2.append(val)
            elif off == 0x012F:
                self.sfx3.append(val)
            return
        lo = addr & 0xFFFF
        if 0x2100 <= lo <= 0x43FF:
            self.io[lo] = val
            if lo == 0x420B and (val & 0x01):
                vm = self.io.get(0x2116, 0) | (self.io.get(0x2117, 0) << 8)
                src = (
                    self.io.get(0x4302, 0)
                    | (self.io.get(0x4303, 0) << 8)
                    | (self.io.get(0x4304, 0) << 16)
                )
                sz = self.io.get(0x4305, 0) | (self.io.get(0x4306, 0) << 8)
                data = bytes(self.read(src + i) for i in range(sz))
                self.dma_transfers.append((vm, src, sz, data))

    def get(self, addr: int) -> int:
        return self.read(addr)

    def put(self, addr: int, val: int) -> None:
        self.write(addr, val)

    def get16(self, addr: int) -> int:
        return self.get(addr) | (self.get(addr + 1) << 8)

    def put16(self, addr: int, val: int) -> None:
        self.put(addr, val & 0xFF)
        self.put(addr + 1, (val >> 8) & 0xFF)

    def set_spr(self, base: int, val: int, slot: int = 0) -> None:
        self.put(base + slot, val & 0xFF)

    def spr(self, base: int, slot: int = 0) -> int:
        return self.get(base + slot)

    def set_spr_pos(self, x: int, y: int, slot: int = 0) -> None:
        self.set_spr(SPR_X, x, slot)
        self.set_spr(SPR_XH, x >> 8, slot)
        self.set_spr(SPR_Y, y, slot)
        self.set_spr(SPR_YH, y >> 8, slot)

    def get_spr_pos(self, slot: int = 0) -> tuple[int, int]:
        x = self.spr(SPR_X, slot) | (self.spr(SPR_XH, slot) << 8)
        y = self.spr(SPR_Y, slot) | (self.spr(SPR_YH, slot) << 8)
        return x, y

    def set_link(self, x: int, y: int) -> None:
        self.put16(LINK_X, x)
        self.put16(LINK_Y, y)

    def read_oam(self, count: int) -> list[tuple[int, int, int, int, int]]:
        out = []
        for i in range(count):
            b = OAM + i * 4
            out.append((
                self.get(b),
                self.get(b + 1),
                self.get(b + 2),
                self.get(b + 3),
                self.get(OAM_HI + i),
            ))
        return out

    def clear_oam(self, count: int = 8) -> None:
        for i in range(count):
            b = OAM + i * 4
            self.put(b, 0)
            self.put(b + 1, 0xF0)
            self.put(b + 2, 0)
            self.put(b + 3, 0)
            self.put(OAM_HI + i, 0)

    def add_stub(self, name: str, handler) -> None:
        self.stubs[self.addr(name)] = name
        self.handlers[name] = handler

    def _install_stubs(self) -> None:
        def check_active(h: "Harness") -> None:
            h.cpu.c = h.spr(SPR_STATE, h.cpu.x & 0xFF) == 0x09

        def prep_oam(h: "Harness") -> None:
            slot = h.cpu.x & 0xFF
            sx = ((h.spr(SPR_X, slot) | (h.spr(SPR_XH, slot) << 8)) - h.get16(CAM_X)) & 0xFFFF
            h.cpu.c = False
            h.put16(0x00, sx)
            h.put(0x05, 0x28)
            h.put16(0x90, OAM)
            h.put16(0x92, OAM_HI)

        def draw_shadow(h: "Harness") -> None:
            h.shadow_dp = (h.get16(0x00), h.get(0x05))

        def dmg_to_player(h: "Harness") -> None:
            slot = h.cpu.x & 0xFF
            h.dmg_to_player_coords.append(h.get_spr_pos(slot))
            h.cpu.c = h.dmg_to_player_carry

        def spawn_dyn(h: "Harness") -> None:
            spr_type = h.cpu.a & 0xFF
            for y in range(16):
                if h.spr(SPR_STATE, y) == 0:
                    h.set_spr(SPR_STATE, 0x09, y)
                    h.set_spr(SPR_TYPE, spr_type, y)
                    h.cpu.y = y
                    h.cpu.n = False
                    h.cpu.z = (y == 0)
                    h.spawned_types.append((y, spr_type))
                    return
            h.cpu.y = 0xFF
            h.cpu.n = True

        def nop(h: "Harness") -> None:
            return None

        def check_if_recoiling(h: "Harness") -> None:
            # Model the countdown of Core/sprite_functions.asm Sprite_CheckIfRecoiling
            # (knockback movement is not modeled).
            slot = h.cpu.x & 0xFF
            r = h.spr(SPR_RECOIL, slot)
            if r & 0x7F:
                h.set_spr(SPR_RECOIL, r - 1, slot)
            elif r:
                h.set_spr(SPR_RECOIL, 0, slot)

        self.add_stub("Sprite_CheckActive", check_active)
        self.add_stub("Sprite_PrepOamCoord", prep_oam)
        self.add_stub("Sprite_OAM_AllocateDeferToPlayer", nop)
        self.add_stub("Sprite_DrawShadow", draw_shadow)
        self.add_stub("Sprite_CheckDamageFromPlayer", nop)
        self.add_stub("Sprite_CheckDamageToPlayer", dmg_to_player)
        self.add_stub("Sprite_SpawnDynamically", spawn_dyn)
        self.add_stub("Sprite_MoveLong", nop)
        self.add_stub("Sprite_CheckTileCollision", nop)
        self.add_stub("Sprite_GetTileAttr", nop)
        self.add_stub("Sprite_CheckIfRecoiling", check_if_recoiling)

    def call(self, name: str, *, slot: int = 0, long: bool = True, xf16: bool = False, limit: int = 30000) -> None:
        target = self.addr(name)
        self.calls.clear()
        cpu = self.cpu
        cpu.mf = True
        cpu.xf = not xf16
        cpu.dp = 0
        cpu.x = slot & 0xFF
        cpu.y = 0
        cpu.a = 0
        cpu.db = 0
        for flag in ("c", "z", "v", "n", "i", "d", "e", "waiting", "stopped"):
            setattr(cpu, flag, False)
        sp = 0x01FF
        if long:
            cpu.k = 0
            self.ram[sp] = 0x00
            self.ram[sp - 1] = 0x6F
            self.ram[sp - 2] = 0xFF
            cpu.sp = sp - 3
            sentinel = (0x00, 0x7000)
        else:
            cpu.db = (target >> 16) & 0xFF
            self.ram[sp] = 0x6F
            self.ram[sp - 1] = 0xFF
            cpu.sp = sp - 2
            sentinel = ((target >> 16) & 0xFF, 0x7000)
        cpu.k = (target >> 16) & 0xFF
        cpu.pc = target & 0xFFFF
        for _ in range(limit):
            if (cpu.k, cpu.pc) == sentinel:
                return
            full = (cpu.k << 16) | cpu.pc
            if full in self.stubs:
                sname = self.stubs[full]
                self.calls.append(sname)
                self.handlers[sname](self)
            self.lib.cpu_runOpcode(self.p)
        raise AssertionError(f"{name} did not return within {limit} steps (pc=${cpu.k:02X}:{cpu.pc:04X})")

    def reset(self) -> None:
        self.ram[:] = bytes(len(self.ram))
        self.io.clear()
        self.dma_transfers.clear()
        self.sfx2.clear()
        self.sfx3.clear()
        self.calls.clear()
        self.shadow_dp = None
        self.dmg_to_player_coords.clear()
        self.dmg_to_player_carry = False
        self.spawned_types.clear()


class CompiledDekuBabaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.rom, cls.labels, cls.log = build_rom()
        cls.lib = lakesnes_lib()

    def harness(self) -> Harness:
        if self.lib is None:
            self.skipTest("lakesnes cpu.c unavailable")
        return Harness(self.lib, self.rom, self.labels)

    def test_art_binary_matches_generator_and_check_cli(self):
        expected = baba_art.build_4bpp_bytes()
        self.assertEqual(len(expected), 1024)
        actual = (ROOT / "Data/graphics/enemies/deku_baba.4bpp").read_bytes()
        self.assertEqual(actual, expected)
        # All 8 blocks must be distinct
        blocks = [expected[i * 128:(i + 1) * 128] for i in range(8)]
        self.assertEqual(len(set(blocks)), 8)
        # Verify CLI --check passes
        res = subprocess.run(
            [sys.executable, str(ROOT / "Scripts/Generate/build_deku_baba_art.py"), "--check"],
            cwd=str(ROOT), capture_output=True, text=True,
        )
        self.assertEqual(res.returncode, 0, res.stderr)

    def test_rom_property_tables_and_prep_both_subtypes(self):
        # Verify ROM property table entries for Sprite_DekuBaba ($86)
        sid = 0x86
        nbr_oam = self.rom[lorom_pc(0x0DB080 + sid)]
        hp = self.rom[lorom_pc(0x0DB173 + sid)]
        bump = self.rom[lorom_pc(0x0DB266 + sid)]
        prize = self.rom[lorom_pc(0x0DB632 + sid)]
        self.assertEqual(nbr_oam & 0x1F, 4, "!NbrTiles must be 04 (5 OAM slots)")
        self.assertEqual(nbr_oam & 0x80, 0, "Enemy subtype 0 must be harmful")
        self.assertEqual(hp, 6, "6 HP (<= 8 so Gust Jar can pull/capture)")
        self.assertEqual(bump, 1, "Bump class 1 = half heart on all mails")
        self.assertEqual(prize & 0x0F, 0, "No random prize pack; drops dedicated Deku Stick")

        h = self.harness()
        # Subtype 0 outdoors (Area $A8 Deku Grove)
        h.reset()
        h.put(0x001B, 0x00)
        h.put(0x008A, 0xA8)
        h.set_spr(SPR_SUBTYPE, 0, slot=2)
        h.call("Sprite_DekuBaba_Prep", slot=2)
        self.assertEqual(h.spr(SPR_ACTION, 2), 0)
        self.assertEqual(h.spr(SPR_MISCE, 2), 0)
        self.assertEqual(h.spr(SPR_MISCF, 2), 0)
        self.assertEqual(h.spr(SPR_MISCC, 2), 16)  # slot 2 << 3 stagger
        self.assertEqual(h.get(BABA_VRAM_STATE), 0x80)
        self.assertEqual(h.get(BABA_LAST_AREA), 0xA8)
        self.assertEqual(h.get(BABA_LAST_IND), 0x00)

        # Subtype 1 (Bouncing Deku Stick pickup)
        h.reset()
        h.put(0x001B, 0x00)
        h.put(0x008A, 0xA8)
        h.set_spr(SPR_SUBTYPE, 1, slot=3)
        h.call("Sprite_DekuBaba_Prep", slot=3)
        self.assertEqual(h.spr(SPR_SUBTYPE, 3), 1)
        self.assertEqual(h.spr(SPR_NBROAM, 3), 0x81)  # harmless + 2 slots
        self.assertEqual(h.spr(SPR_PROPS, 3), 0x40)   # ImperviousAll
        self.assertEqual(h.spr(SPR_DEFL, 3), 0x56)
        self.assertEqual(h.spr(SPR_BULLETPROOF, 3), 0xFF)
        self.assertEqual(h.spr(SPR_HEIGHT, 3), 6)
        self.assertEqual(h.spr(SPR_TIMERA, 3), 0xFF)
        self.assertEqual(h.get(BABA_VRAM_STATE), 0x80, "Standalone stick drop arms Page-1 $AC VRAM stream")

    def test_4stage_nmi_upload_chain_and_dma_safety(self):
        expected_gfx = baba_art.build_4bpp_bytes()
        h = self.harness()
        h.reset()
        h.put(0x0010, 0x09)  # Overworld gameplay module
        h.put16(0x0ADC, 0xA480)
        h.put(POE_VRAM_STATE, 0x01)
        h.put(LYRA_VRAM_STATE, 0x01)
        h.put(MOB_VRAM_STATE, 0x01)
        h.put(LEAF_VRAM_STATE, 0x01)
        h.put(BABA_VRAM_STATE, 0x80)

        # Non-gameplay pause module ($0E) must skip DMA cleanly
        h.put(0x0010, 0x0E)
        h.call("NightPoe_NmiUpload", xf16=True)
        self.assertEqual(h.dma_transfers, [])
        self.assertEqual(h.get(BABA_VRAM_STATE), 0x80)

        # Active Overworld ($09): run 4 VBlanks through full NMI chain!
        h.put(0x0010, 0x09)
        expected_stages = [
            (0x81, [(0x5840, 64), (0x5940, 64), (0x5860, 64), (0x5960, 64)]),
            (0x82, [(0x5880, 64), (0x5980, 64), (0x58A0, 64), (0x59A0, 64)]),
            (0x83, [(0x58C0, 64), (0x59C0, 64), (0x58E0, 64), (0x59E0, 64)]),
            (0x01, [(0x5AA0, 64), (0x5BA0, 64), (0x5AC0, 64), (0x5BC0, 64)]),
        ]
        streamed = bytearray()
        for next_state, exp_addrs in expected_stages:
            h.dma_transfers.clear()
            h.put(NMI_CUSTOM_DMA_USED, 0x00)
            h.call("NightPoe_NmiUpload", xf16=True)
            self.assertEqual(h.get(BABA_VRAM_STATE), next_state)
            self.assertEqual(h.get(NMI_CUSTOM_DMA_USED), 0x01)
            self.assertEqual([(vm, sz) for vm, _, sz, _ in h.dma_transfers], exp_addrs)
            total_frame_bytes = sum(sz for _, _, sz, _ in h.dma_transfers)
            self.assertLessEqual(total_frame_bytes, 256, "Peak VBlank DMA must stay <= 256 B/frame")
            self.assertEqual(h.io.get(0x4304), 0x7E)
            self.assertEqual(h.io.get(0x4302) | (h.io.get(0x4303) << 8), 0xA480)
            for _, _, _, chunk in h.dma_transfers:
                streamed.extend(chunk)

        self.assertEqual(bytes(streamed), expected_gfx)

        # Stage 5 (already resident $01): 0 DMA transfers!
        h.dma_transfers.clear()
        h.put(NMI_CUSTOM_DMA_USED, 0x00)
        h.call("NightPoe_NmiUpload", xf16=True)
        self.assertEqual(h.dma_transfers, [])
        self.assertEqual(h.get(NMI_CUSTOM_DMA_USED), 0x00)

    def test_hidden_emerge_idle_burrow_lifecycle_and_2palette_oam(self):
        h = self.harness()
        h.reset()
        h.put(0x0010, 0x09)
        h.put(0x008A, 0x2E)
        h.put(BABA_VRAM_STATE, 0x01)
        h.put(BABA_LAST_AREA, 0x2E)
        h.put(BABA_LAST_IND, 0x00)
        h.put16(CAM_X, 0x0100)
        h.put16(CAM_Y, 0x0100)
        h.set_spr(SPR_STATE, 0x09)
        h.set_spr_pos(0x0180, 0x0170)  # screen (128, 112)
        h.set_link(0x01F0, 0x0170)     # dx = +112 (> 64 px)

        # Hidden Bush: stays Action 0, draws ONLY 1 Kalyxo Bush ($84, SP1 $23), no contact damage.
        # A SprRecoil value left from an earlier hit must not pop it back up.
        h.set_spr(SPR_RECOIL, 0x10)
        h.clear_oam()
        h.call("Sprite_DekuBaba_Long")
        self.assertEqual(h.spr(SPR_ACTION), 0)
        self.assertEqual(h.spr(SPR_RECOIL), 0)
        self.assertEqual(h.dmg_to_player_coords, [], "Hidden bush must not deal contact damage")
        slots = h.read_oam(4)
        self.assertEqual(slots[0], (128, 112, 0x84, 0x23, 0x02))
        self.assertEqual(slots[1][1], 0xF0)

        # Link steps within 64 px (dx = +48) -> rustle SFX2.$1F + Action 1 (Emerging Bud)
        h.set_link(0x01B0, 0x0170)
        h.call("Sprite_DekuBaba_Long")
        self.assertEqual(h.spr(SPR_ACTION), 1)
        self.assertEqual(h.spr(SPR_TIMERA), 0x14)
        self.assertIn(0x1F, h.sfx2)

        # Mid-emerge (TimerA = $0A): Bush ($84, SP1 $23) in Slot 0 IN FRONT of rising Bud ($86, SP4 $29) in Slot 1
        h.set_spr(SPR_TIMERA, 0x0A)
        h.call("Sprite_DekuBaba_Main", long=False)
        self.assertEqual(h.spr(SPR_MISCE), 1)
        self.assertEqual(h.spr(SPR_MISCD), (-(2 + 5)) & 0xFF)  # dy = -7
        h.clear_oam()
        h.call("Sprite_DekuBaba_Draw", long=False)
        slots = h.read_oam(3)
        self.assertEqual(slots[0], (128, 112, 0x84, 0x23, 0x02))  # Kalyxo Bush SP1
        self.assertEqual(slots[1], (128, 105, 0x86, 0x29, 0x02))  # Emerging Bud SP4

        # Emergence finishes (TimerA = 0) -> Action 2 (Idle Sway)
        h.set_spr(SPR_TIMERA, 0)
        h.call("Sprite_DekuBaba_Main", long=False)
        self.assertEqual(h.spr(SPR_ACTION), 2)

        # Link directly south (Front) -> Front Idle ($88, SP4 $29) + Vertical Stem ($BA, SP1 $23) + Kalyxo Bush ($84, SP1 $23)
        h.set_link(0x0180, 0x01A8)
        h.set_spr(SPR_TIMERA, 0x10)
        h.call("Sprite_DekuBaba_Main", long=False)
        self.assertEqual(h.spr(SPR_MISCA), 0)  # Front
        self.assertEqual(h.spr(SPR_MISCE), 2)  # Front Idle
        h.clear_oam()
        h.call("Sprite_DekuBaba_Draw", long=False)
        slots = h.read_oam(4)
        self.assertEqual(slots[0][2], 0x88)  # Front Idle Head
        self.assertEqual(slots[0][3], 0x29)  # SP4
        self.assertEqual(slots[1][2], 0xBA)  # Vertical Stem
        self.assertEqual(slots[1][3], 0x23)  # SP1
        self.assertEqual(slots[1][4], 0x00)  # 8x8
        self.assertEqual(slots[2], (128, 112, 0x84, 0x23, 0x02))  # Kalyxo Bush SP1

        # Link retreats > 96 px with TimerA == 0 -> burrows back to Action 0 (Hidden Bush)
        h.set_link(0x0200, 0x0170)  # dx = +128
        h.set_spr(SPR_TIMERA, 0)
        h.sfx2.clear()
        h.call("Sprite_DekuBaba_Main", long=False)
        self.assertEqual(h.spr(SPR_ACTION), 0)
        self.assertIn(0x1F, h.sfx2)

    def test_telegraph_and_directional_lunge_front_right_left_head_hitbox(self):
        cases = [
            # (name, link_x, link_y, exp_facing, exp_head_chr, exp_chin_chr, exp_stem_chr, exp_head_prop, exp_lunge_dx, exp_lunge_dy)
            ("Front", 0x0180, 0x0198, 0, 0x8A, 0xAA, 0xBA, 0x29, 0, 14),
            ("Right", 0x01A4, 0x0170, 1, 0x8E, 0xAB, 0xBB, 0x29, 16, -9),
            ("Left",  0x015C, 0x0170, 2, 0x8E, 0xAB, 0xBB, 0x69, -16, -9),
        ]
        for name, lx, ly, exp_face, hchr, cchr, schr, hprop, exp_dx, exp_dy in cases:
            with self.subTest(dir=name):
                h = self.harness()
                h.reset()
                h.put(0x0010, 0x09)
                h.put(0x008A, 0x2E)
                h.put(BABA_VRAM_STATE, 0x01)
                h.put(BABA_LAST_AREA, 0x2E)
                h.put16(CAM_X, 0x0100)
                h.put16(CAM_Y, 0x0100)
                h.set_spr(SPR_STATE, 0x09)
                h.set_spr(SPR_ACTION, 2)  # Idle
                h.set_spr(SPR_TIMERA, 0)  # Ready to attack
                h.set_spr_pos(0x0180, 0x0170)
                h.set_link(lx, ly)

                # Idle -> Telegraph (Action 3)
                h.call("Sprite_DekuBaba_Main", long=False)
                self.assertEqual(h.spr(SPR_ACTION), 3)
                self.assertEqual(h.spr(SPR_MISCA), exp_face)

                # Telegraph ends -> Lunge (Action 4) with SFX2.$03
                h.set_spr(SPR_TIMERA, 0)
                h.sfx2.clear()
                h.call("Sprite_DekuBaba_Main", long=False)
                self.assertEqual(h.spr(SPR_ACTION), 4)
                self.assertIn(0x03, h.sfx2)

                # Peak extension (age = 8..11 -> TimerA = $10 -> phase index 2)
                h.set_spr(SPR_TIMERA, 0x10)
                h.dmg_to_player_coords.clear()
                h.call("Sprite_DekuBaba_Main", long=False)
                # Verify lunge head hitbox checked exact offset world position AND restored bush root!
                self.assertEqual(h.dmg_to_player_coords, [(0x0180 + exp_dx, 0x0170 + exp_dy)])
                self.assertEqual(h.get_spr_pos(), (0x0180, 0x0170), "Root Kalyxo bush must never drift")

                # Verify 4 OAM slots: Head Upper + Lower Jaw Chin + Stem + Kalyxo Bush
                h.clear_oam()
                h.call("Sprite_DekuBaba_Draw", long=False)
                slots = h.read_oam(4)
                self.assertEqual(slots[0], (128 + exp_dx, 112 + exp_dy, hchr, hprop, 0x02))
                self.assertEqual(slots[1][2], cchr)
                self.assertEqual(slots[1][3], hprop)
                self.assertEqual(slots[1][4], 0x00)
                self.assertEqual(slots[2][2], schr)
                self.assertEqual(slots[2][3], 0x23)
                self.assertEqual(slots[3], (128, 112, 0x84, 0x23, 0x02))

                # Lunge finishes -> Recovery (Action 5) -> Idle (Action 2)
                h.set_spr(SPR_TIMERA, 0)
                h.call("Sprite_DekuBaba_Main", long=False)
                self.assertEqual(h.spr(SPR_ACTION), 5)
                h.set_spr(SPR_TIMERA, 0)
                h.call("Sprite_DekuBaba_Main", long=False)
                self.assertEqual(h.spr(SPR_ACTION), 2)

    def test_damage_flash_preserves_page1_nametable_and_hflip(self):
        h = self.harness()
        h.reset()
        h.put(BABA_VRAM_STATE, 0x01)
        h.put16(CAM_X, 0x0100)
        h.put16(CAM_Y, 0x0100)
        h.set_spr(SPR_STATE, 0x09)
        h.set_spr(SPR_ACTION, 2)
        h.set_spr(SPR_MISCA, 2)  # Facing Left (H-flip $40)
        h.set_spr(SPR_MISCE, 4)  # Side Idle
        h.set_spr(SPR_MISCD, 0xF0)
        h.set_spr_pos(0x0180, 0x0170)

        for flash in range(8):
            h.set_spr(SPR_FLASH, flash)
            h.clear_oam()
            h.call("Sprite_DekuBaba_Draw", long=False)
            slots = h.read_oam(3)
            # Head (SP4, H-flip): bit 0 (Page 1) ALWAYS 1, bit 6 (H-flip) ALWAYS 1
            self.assertEqual(slots[0][3] & 0xF1, 0x61, f"flash={flash} corrupted head flags")
            # Bush (SP1, no H-flip): bit 0 (Page 1) ALWAYS 1, bit 6 ALWAYS 0
            self.assertEqual(slots[2][3] & 0xF1, 0x21, f"flash={flash} corrupted bush flags")

    def test_death_spawns_single_deku_stick_drop_and_skips_draw(self):
        h = self.harness()
        h.reset()
        h.put(BABA_VRAM_STATE, 0x01)
        h.set_spr(SPR_STATE, 0x06, slot=0)   # Dying poof state
        h.set_spr(SPR_SUBTYPE, 0, slot=0)
        h.set_spr(SPR_MISCF, 0, slot=0)
        h.set_spr(SPR_FLOOR, 1, slot=0)
        h.set_spr_pos(0x0240, 0x0190, slot=0)

        # Frame 1 of death: spawns strictly ONE Subtype 1 Deku Stick at Baba's coords & floor
        h.clear_oam()
        h.call("Sprite_DekuBaba_Long", slot=0)
        self.assertEqual(h.spawned_types, [(1, 0x86)])
        self.assertEqual(h.spr(SPR_MISCF, 0), 1)
        self.assertEqual(h.get_spr_pos(1), (0x0240, 0x0190))
        self.assertEqual(h.spr(SPR_FLOOR, 1), 1)
        self.assertEqual(h.spr(SPR_SUBTYPE, 1), 1)
        self.assertEqual(h.spr(SPR_NBROAM, 1), 0x81)
        self.assertEqual(h.spr(SPR_HEIGHT, 1), 6)
        self.assertEqual(h.read_oam(1)[0][1], 0xF0, "Dying Baba must skip custom draw over poof")

        # Frame 2 of death: latch prevents duplicate spawn!
        h.call("Sprite_DekuBaba_Long", slot=0)
        self.assertEqual(len(h.spawned_types), 1)

    def test_deku_stick_drop_bounce_draw_pickup_boomerang_and_cap_0A(self):
        # 1. Bounce + Draw + Link touch pickup (0 -> 1)
        h = self.harness()
        h.reset()
        h.put16(CAM_X, 0x0100)
        h.put16(CAM_Y, 0x0100)
        h.set_spr(SPR_STATE, 0x09, slot=1)
        h.set_spr(SPR_SUBTYPE, 1, slot=1)
        h.set_spr_pos(0x0180, 0x0170, slot=1)
        h.call("Sprite_DekuBaba_Prep", slot=1)
        self.assertEqual(h.spr(SPR_HEIGHT, 1), 6)

        # Tick bounce physics on even frame -> rises 6 + 4 = 10
        h.put(0x001A, 0x00)
        h.call("Sprite_DekuBaba_Main", slot=1, long=False)
        self.assertEqual(h.spr(SPR_HEIGHT, 1), 10)
        self.assertEqual(h.spr(SPR_MISCB, 1), 3)

        # Draw Subtype 1: dedicated Page-1 16x16 wooden stick $AC (SP4 $39) + Sprite_DrawShadow with DP $00-$05 intact
        h.put(BABA_VRAM_STATE, 0x01)
        h.clear_oam()
        h.call("Sprite_DekuBaba_Draw", slot=1, long=False)
        slot0 = h.read_oam(1)[0]
        self.assertEqual(slot0, (128, 112 - 10, 0xAC, 0x39, 0x02))
        self.assertEqual(h.shadow_dp, (128, 0x28))

        # Link touches stick -> DekuSticks ($7EF395) increments 0 -> 1, SFX3.$0B, SprState cleared
        h.dmg_to_player_carry = True
        h.call("Sprite_DekuBaba_Main", slot=1, long=False)
        self.assertEqual(h.get(DEKU_STICKS), 1)
        self.assertEqual(h.sfx3, [0x0B])
        self.assertEqual(h.spr(SPR_STATE, 1), 0)

        # 2. Boomerang capture ($0C4A == $05 within 16 px) increments 3 -> 4
        h.reset()
        h.put(DEKU_STICKS, 3)
        h.set_spr(SPR_STATE, 0x09, slot=1)
        h.set_spr(SPR_SUBTYPE, 1, slot=1)
        h.set_spr_pos(0x0180, 0x0170, slot=1)
        h.call("Sprite_DekuBaba_Prep", slot=1)
        h.put(ANCI_TYPE + 4, 0x05)  # Boomerang in ancilla slot 4
        h.put(ANCI_X + 4, 0x86); h.put(ANCI_XH + 4, 0x01)
        h.put(ANCI_Y + 4, 0x74); h.put(ANCI_YH + 4, 0x01)
        h.call("Sprite_DekuBaba_Main", slot=1, long=False)
        self.assertEqual(h.get(DEKU_STICKS), 4)
        self.assertEqual(h.sfx3, [0x0B])
        self.assertEqual(h.spr(SPR_STATE, 1), 0)

        # 3. Cap enforcement at $0A (10 sticks): stays 10, still plays chime & clears drop
        h.reset()
        h.put(DEKU_STICKS, 0x0A)
        h.set_spr(SPR_STATE, 0x09, slot=1)
        h.set_spr(SPR_SUBTYPE, 1, slot=1)
        h.call("Sprite_DekuBaba_Prep", slot=1)
        h.dmg_to_player_carry = True
        h.call("Sprite_DekuBaba_Main", slot=1, long=False)
        self.assertEqual(h.get(DEKU_STICKS), 0x0A)
        self.assertEqual(h.sfx3, [0x0B])
        self.assertEqual(h.spr(SPR_STATE, 1), 0)

        # 4. Timeout blink & despawn (Phase 0 -> Phase 1 -> despawn)
        h.reset()
        h.set_spr(SPR_STATE, 0x09, slot=1)
        h.set_spr(SPR_SUBTYPE, 1, slot=1)
        h.call("Sprite_DekuBaba_Prep", slot=1)
        h.set_spr(SPR_TIMERA, 0, slot=1)
        h.call("Sprite_DekuBaba_Main", slot=1, long=False)
        self.assertEqual(h.spr(SPR_MISCC, 1), 1)
        self.assertEqual(h.spr(SPR_TIMERA, 1), 0xB4)
        # Blink hides on odd $1A & 2 when TimerA < $3C
        h.set_spr(SPR_TIMERA, 0x20, slot=1)
        h.put(0x001A, 0x02)
        h.clear_oam()
        h.call("Sprite_DekuBaba_Draw", slot=1, long=False)
        self.assertEqual(h.read_oam(1)[0][1], 0xF0)
        # Phase 1 TimerA == 0 despawns
        h.set_spr(SPR_TIMERA, 0, slot=1)
        h.call("Sprite_DekuBaba_Main", slot=1, long=False)
        self.assertEqual(h.spr(SPR_STATE, 1), 0)

    def test_left_edge_9bit_x_clipping(self):
        h = self.harness()
        h.reset()
        h.put(BABA_VRAM_STATE, 0x01)
        h.put16(CAM_X, 0x0100)
        h.put16(CAM_Y, 0x0100)
        h.set_spr(SPR_STATE, 0x09)
        h.set_spr(SPR_MISCE, 0)  # Hidden Kalyxo Bush (16x16)

        # Partial left clip: screen X = -6 ($FA, hi=$03)
        h.set_spr_pos(0x00FA, 0x0170)
        h.clear_oam()
        h.call("Sprite_DekuBaba_Draw", long=False)
        self.assertEqual(h.read_oam(1)[0], (0xFA, 112, 0x84, 0x23, 0x03))

        # Full off-left clip: screen X = -20 ($EC -> hidden $F0)
        h.set_spr_pos(0x00EC, 0x0170)
        h.clear_oam()
        h.call("Sprite_DekuBaba_Draw", long=False)
        self.assertEqual(h.read_oam(1)[0][1], 0xF0)


if __name__ == "__main__":
    unittest.main()

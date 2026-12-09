#!/usr/bin/env python3
"""Asar + LakeSnes compiled 65816 tests for Wayward Village <-> Loom Ranch Waves 1 & 2:
  - Wave 1 ($30 Sub $00 Milk Cart, Sub $01 Malon Market) + $3D Ranch Girl V2 Malon upgrade
  - Wave 2 ($30 Sub $02 Pack Peddler, $03 Postman, $04 Master Carpenter, $06 Anju,
            $0B Sweet Granny, $0F Wise Staff Elder) + $07 Sub $01 Village Elder upgrade
  - Dynamic Pack 0 <-> Pack 1 8-stage NMI VRAM streaming (tail-chained from DekuBaba_NmiUpload)
  - 4 playable mechanical NPC quest loops + Granny +2 heart warmth + WaywardQuestFlags ($7EF43B)
  - Real-PPU bug regression tests:
      Bug #1: $30 Sub $01 Malon Market facing Left emits OAM prop $29 (never clobbered to $00!)
      Bug #2: Horse_RanchActorsSafe admits $30 WaywardVillager & $3D RanchGirl (Epona never suppressed!)
      Bug #3: Dual-ROM verified clear coordinates across $00/$0A/$11/$12/$1A/$23/$2A
      Bug #4: $0DB080+$3D bumped $82->$84 ($0DB080+$3C stays untouched $82!)
      Bug #5: Multi-traveler + 16-frame periodic scrolled-in corridor road-enemy thinning
"""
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
import build_wayward_npcs_art as gfx_w1  # noqa: E402
import build_wayward_wave2_art as gfx_w2  # noqa: E402
import yaze_4bpp_kit as kit  # noqa: E402

# ALTTP sprite WRAM arrays
SPR_Y, SPR_X, SPR_YH, SPR_XH = 0x0D00, 0x0D10, 0x0D20, 0x0D30
SPR_ACTION, SPR_FRAME, SPR_MISCA, SPR_MISCB, SPR_GFX = 0x0D80, 0x0D90, 0x0DA0, 0x0DB0, 0x0DC0
SPR_STATE, SPR_MISCC, SPR_TIMERA, SPR_TYPE = 0x0DD0, 0x0DE0, 0x0DF0, 0x0E20
SPR_SUBTYPE, SPR_PROPS0, SPR_MISCD, SPR_BOSS = 0x0E30, 0x0E40, 0x0E90, 0x0B6B
SPR_XSPEED, SPR_XROUND, SPR_TIMERB = 0x0D50, 0x0D70, 0x0E00

CAM_X, CAM_Y = 0x00E2, 0x00E8
LINK_Y, LINK_X = 0x0020, 0x0022
OAM, OAM_HI = 0x0800, 0x0A20

# Transient WRAM (Core/symbols.asm)
WQ_ANJU_COUNT = 0x7F57AC
WQ_ANJU_MASK_LO = 0x7F57AD
WQ_ANJU_MASK_HI = 0x7F57AE
WQ_GRANNY_FED = 0x7F57AF
WQ_VISIT_AREA = 0x7F57B0
DB_VRAM_STATE = 0x7F57F2
WW_VRAM_STATE = 0x7F57EA
WW_LAST_AREA = 0x7F57EB
WW_LAST_IND = 0x7F57EC
WT_LAST_AREA = 0x7F57ED
WT_LAST_IND = 0x7F57EE
WT_LAST_HOUR = 0x7F57EF
WT_LAST_FLAGS = 0x7F57F0
WW_VRAM_PACK = 0x7F57F1

# Game / SRAM state
WORLDFLAG = 0x7E0FFF
TIME_HOURS = 0x7EE000
OOSPROG = 0x7EF3D6
SIDEQUEST2 = 0x7EF3D8
FLUTE_FLAG = 0x7EF34C
HAMMER_FLAG = 0x7EF34B
RUPEES = 0x7EF360
MAX_HP = 0x7EF36C
CUR_HP = 0x7EF36D
HEART_REFILL = 0x7EF372
BOMB_REFILL = 0x7EF375
ARROW_REFILL = 0x7EF376
CRYSTALS = 0x7EF37A
BOTTLES = 0x7EF35C
QUEST_FLAGS = 0x7EF43B
CHOICE_IDX = 0x1CE8
CURRENT_MASK = 0x02B2

WQ_ANJU_DONE = 0x01
WQ_POST_START = 0x02
WQ_POST_DELIV = 0x04
WQ_POST_DONE = 0x08
WQ_CARP_DONE = 0x10
WQ_PEDDLER_MET = 0x20

SUB_MILK_CART = 0x00
SUB_MALON_MARKET = 0x01
SUB_PACK_PEDDLER = 0x02
SUB_POSTMAN = 0x03
SUB_CARPENTER = 0x04
SUB_ANJU = 0x06
SUB_SWEET_GRANNY = 0x0B
SUB_TALON = 0x10
SUB_MC_ELDER = 0x11
SUB_RANCH_HAND = 0x12
SUB_MALON_DRIVER = 0x13
SUB_WISE_ELDER = 0x0F
SPR_ID_WAYWARD = 0x30
HORSE_MASK_ID = 0x09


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


def extract_ranch_actors_safe_asm() -> str:
    """Extract live Horse_RanchActorsSafe routine directly from Masks/horse_mounted_helpers.asm."""
    lines = (ROOT / "Masks/horse_mounted_helpers.asm").read_text(encoding="utf-8").splitlines()
    start = next(i for i, ln in enumerate(lines) if ln.startswith("Horse_RanchActorsSafe:"))
    out = []
    for ln in lines[start:]:
        out.append(ln)
        if ln.strip() == "}":
            break
    return "\n".join(out)


def make_harness_asm() -> str:
    return r"""
lorom
incsrc "Util/macros.asm"
incsrc "Config/feature_flags.asm"
incsrc "Config/module_flags.asm"
!DISABLE_ITEMS = 0
!DISABLE_SPRITES = 0
!SPECIAL_OVERWORLD_NATIVE = 0
incsrc "Core/sram.asm"
incsrc "Core/structs.asm"
incsrc "Core/symbols.asm"
incsrc "Core/sprite_macros.asm"
incsrc "Sprites/sprite_registry_ids.asm"

; Stub targets for standalone assembly (intercepted by LakeSnes Harness)
LinkSomaria = $02E4
POSZ = $24
POSZH = $25
Sprite_CheckActive = $30FE00
SpriteDraw_RaceGameLady = $30FE04
Link_ReceiveItem = $0791B3
HouseVillager_Main = $30FE08
Sprite_SetupHitBox = $30FE0C
Sprite_SetupHitBox_Alt = $30FE10
Link_SetupHitBox = $30FE14
DragPlayer = $30FE18
HandleIndoorCameraAndDoors = $30FE1C
Link_CancelDash = $30FE20
Sprite_Move = $30FE24
Wolfos_NmiUpload = $30FE28
Sprite_InvertSpeed_XY = $30FE2C ; ranch_cucco_roundup.asm (not exercised here)
Sprite_BounceFromTileCollision = $30FE30
Sprite_MoveHoriz = $30FE34 ; Core/sprite_functions.asm (Malon driver road leg)
ChurchCast_Gfx = $6B8000
INDOORS = $1B
ROOMH = $A1
ROOM = $A0

; Bank $1A stub for ChickenLady's local JSR Sprite_CheckIfActive_Bank1A ($1AF954)
org $1AF954
  RTS

org $308000
incsrc "Core/sprite_new_table.asm"
incsrc "Sprites/NPCs/wayward_villager.asm"
incsrc "Sprites/NPCs/village_elder.asm"
incsrc "Sprites/NPCs/bean_vendor.asm"

org $328000
incsrc "Sprites/NPCs/ranch_girl.asm"
incsrc "Sprites/NPCs/ranch_milk.asm"
incsrc "Sprites/Enemies/deku_baba.asm"

org $368000
""" + extract_ranch_actors_safe_asm() + "\n"


def build_rom() -> tuple[bytes, dict[str, int], str]:
    asar = shutil.which("asar")
    if not asar:
        raise AssertionError("asar binary required")
    with tempfile.TemporaryDirectory(prefix="oos-wayward-test-") as tmp:
        td = Path(tmp)
        src, rom, sym = td / "main.asm", td / "test.sfc", td / "test.sym"
        src.write_text(make_harness_asm(), encoding="utf-8")
        buf = bytearray(0x200000)
        # Seed pre-patch vanilla $0DB080+$3C and $0DB080+$3D bytes
        buf[lorom_pc(0x0DB080 + 0x3C)] = 0x82
        buf[lorom_pc(0x0DB080 + 0x3D)] = 0x82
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
        self.vram = bytearray(0x10000)
        self.stubs: dict[int, str] = {}
        self.handlers: dict[str, object] = {}
        self.calls: list[str] = []
        self.dma_transfers: list[tuple[int, int, int]] = []
        self.io: dict[int, int] = {}
        self.talk_accept = False
        self.msg_log: list[int] = []
        self.received_items: list[int] = []
        self.solid_count = 0
        self.spawn_fail = False
        self._read_cb = C.CFUNCTYPE(C.c_uint8, C.c_void_p, C.c_uint32)(lambda _, a: self.read(a))
        self._write_cb = C.CFUNCTYPE(None, C.c_void_p, C.c_uint32, C.c_uint8)(lambda _, a, v: self.write(a, v))
        self._idle_cb = C.CFUNCTYPE(None, C.c_void_p, C.c_bool)(lambda *_: None)
        self.p = lib.cpu_init(None, self._read_cb, self._write_cb, self._idle_cb)
        self.cpu = self.p.contents
        self._install_stubs()
        # Post-Part-0 Overworld default (GameState = 2); Part 0 tests override to < 2 explicitly.
        self.ram[0x7EF3C5 - 0x7E0000] = 0x02

    @property
    def talk_accept(self) -> bool:
        return self._talk_accept

    @talk_accept.setter
    def talk_accept(self, value: bool) -> None:
        # A talk needs A newly pressed ($F6 bit 7) like vanilla $05E1A7; WaywardNpc_TalkGate
        # checks it before the solicited-message call.
        self._talk_accept = bool(value)
        self.ram[0xF6] = 0x80 if value else 0x00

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
            return 0x6B  # RTL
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
            return
        lo = addr & 0xFFFF
        if 0x2100 <= lo <= 0x43FF:
            self.io[lo] = val
            if lo == 0x420B and (val & 0x01):
                vm = self.io.get(0x2116, 0) | (self.io.get(0x2117, 0) << 8)
                src = (self.io.get(0x4302, 0)
                       | (self.io.get(0x4303, 0) << 8)
                       | (self.io.get(0x4304, 0) << 16))
                sz = self.io.get(0x4305, 0) | (self.io.get(0x4306, 0) << 8)
                self.dma_transfers.append((vm, src, sz))
                dst = (vm * 2) & 0xFFFF
                for i in range(sz):
                    self.vram[(dst + i) & 0xFFFF] = self.read((src & 0xFF0000) | ((src + i) & 0xFFFF))

    def get(self, addr: int) -> int:
        return self.read(addr)

    def get16(self, addr: int) -> int:
        return self.get(addr) | (self.get(addr + 1) << 8)

    def put(self, addr: int, val: int) -> None:
        self.write(addr, val)

    def put16(self, addr: int, val: int) -> None:
        self.put(addr, val & 0xFF)
        self.put(addr + 1, (val >> 8) & 0xFF)

    def set_spr_pos(self, x: int, y: int, slot: int = 0) -> None:
        self.put(SPR_X + slot, x & 0xFF)
        self.put(SPR_XH + slot, (x >> 8) & 0xFF)
        self.put(SPR_Y + slot, y & 0xFF)
        self.put(SPR_YH + slot, (y >> 8) & 0xFF)

    def get_spr_pos(self, slot: int) -> tuple[int, int]:
        x = self.get(SPR_X + slot) | (self.get(SPR_XH + slot) << 8)
        y = self.get(SPR_Y + slot) | (self.get(SPR_YH + slot) << 8)
        return x, y

    def read_oam(self, count: int) -> list[tuple[int, int, int, int, int]]:
        out = []
        for i in range(count):
            base = OAM + i * 4
            out.append((
                self.get(base + 0),
                self.get(base + 1),
                self.get(base + 2),
                self.get(base + 3),
                self.get(OAM_HI + i),
            ))
        return out

    def add_stub_addr(self, addr: int, name: str, handler) -> None:
        self.stubs[addr] = name
        self.handlers[name] = handler

    def add_stub(self, name: str, handler) -> None:
        self.add_stub_addr(self.addr(name), name, handler)

    def _install_stubs(self) -> None:
        def nop(h: "Harness") -> None:
            return None

        def check_active(h: "Harness") -> None:
            h.cpu.c = h.get(SPR_STATE + (h.cpu.x & 0xFF)) == 0x09

        def prep_oam(h: "Harness") -> None:
            h.cpu.c = False
            h.put16(0x90, OAM)
            h.put16(0x92, OAM_HI)
            slot = h.cpu.x & 0xFF
            sx = (h.get(SPR_X + slot) | (h.get(SPR_XH + slot) << 8)) - h.get16(CAM_X)
            sy = (h.get(SPR_Y + slot) | (h.get(SPR_YH + slot) << 8)) - h.get16(CAM_Y)
            h.put16(0x00, sx & 0xFFFF)
            h.put16(0x02, sy & 0xFFFF)
            # Match real vanilla Sprite_PrepOamCoord ($06:E416), which clobbers DP $04..$07!
            h.put(0x04, 0xCC)
            h.put(0x05, 0xDD)
            h.put(0x06, 0xEE)
            h.put(0x07, 0xFF)

        def solid_collide(h: "Harness") -> None:
            h.solid_count += 1

        def solicit_msg(h: "Harness") -> None:
            msg_id = (h.cpu.a & 0xFF) | ((h.cpu.y & 0xFF) << 8)
            if h.talk_accept:
                h.msg_log.append(msg_id)
                h.put(0x10, 0x0E)
                h.cpu.c = True
            else:
                h.cpu.c = False

        def uncond_msg(h: "Harness") -> None:
            msg_id = (h.cpu.a & 0xFF) | ((h.cpu.y & 0xFF) << 8)
            h.msg_log.append(msg_id)
            h.put(0x10, 0x0E)

        def receive_item(h: "Harness") -> None:
            h.received_items.append(h.cpu.y & 0xFF)

        def spawn_dynamically(h: "Harness") -> None:
            spr_id = h.cpu.a & 0xFF
            for dp in range(0x00, 0x09):
                h.put(dp, 0xAA)
            if h.spawn_fail:
                h.cpu.y = 0xFF
                h.cpu.n = True
                return
            for slot in range(0x0F, -1, -1):
                if h.get(SPR_STATE + slot) == 0:
                    h.put(SPR_STATE + slot, 0x09)
                    h.put(SPR_TYPE + slot, spr_id)
                    h.put(SPR_PROPS0 + slot, 0x87 if spr_id == SPR_ID_WAYWARD else 0x00)
                    h.put(SPR_BOSS + slot, 0x00)
                    h.cpu.y = slot
                    h.cpu.n = False
                    return
            h.cpu.y = 0xFF
            h.cpu.n = True

        def move_horiz(h: "Harness") -> None:
            # Core/sprite_functions.asm Sprite_MoveHoriz: X += SprXSpeed / 16 with SprXRound carry.
            slot = h.cpu.x & 0xFF
            spd = h.get(SPR_XSPEED + slot)
            if spd == 0:
                return
            rnd = h.get(SPR_XROUND + slot) + ((spd << 4) & 0xFF)
            h.put(SPR_XROUND + slot, rnd & 0xFF)
            neg = spd & 0x80
            lo = h.get(SPR_X + slot) + ((spd >> 4) | (0xF0 if neg else 0)) + (rnd >> 8)
            h.put(SPR_X + slot, lo & 0xFF)
            h.put(SPR_XH + slot, (h.get(SPR_XH + slot) + (0xFF if neg else 0) + (lo >> 8)) & 0xFF)

        def get_16bit_coords(h: "Harness") -> None:
            # Vanilla Sprite_Get16BitCoords ($06:84C1): $0FD8/$0FDA = sprite X/Y.
            slot = h.cpu.x & 0xFF
            for src, dst in ((SPR_X, 0x0FD8), (SPR_XH, 0x0FD9), (SPR_Y, 0x0FDA), (SPR_YH, 0x0FDB)):
                h.put(dst, h.get(src + slot))

        def direction_to_face_link(h: "Harness") -> None:
            # Vanilla Sprite_DirectionToFaceLink ($06:EAA4): Y = 0/1 (Link right/left of the
            # sprite) unless |dy| > |dx|, then 2/3 (Link below/above).
            slot = h.cpu.x & 0xFF
            dx = (h.get16(0x22) - (h.get(SPR_X + slot) | (h.get(SPR_XH + slot) << 8))) & 0xFFFF
            dy = (h.get16(0x20) + 8 - (h.get(SPR_Y + slot) | (h.get(SPR_YH + slot) << 8))) & 0xFFFF
            right, below = int(dx >= 0x8000), int(dy >= 0x8000)
            adx = abs(((dx & 0xFF) ^ 0x80) - 0x80)
            ady = abs(((dy & 0xFF) ^ 0x80) - 0x80)
            h.cpu.y = (below + 2) if adx < ady else right

        self.add_stub("Sprite_Get_16_bit_Coords", get_16bit_coords)
        self.add_stub("Sprite_DirectionToFacePlayer", direction_to_face_link)
        self.add_stub("Sprite_CheckActive", check_active)
        self.add_stub("Sprite_PrepOamCoord", prep_oam)
        self.add_stub("Sprite_MoveHoriz", move_horiz)
        self.add_stub("Sprite_OAM_AllocateDeferToPlayer", nop)
        self.add_stub("Sprite_DrawShadow", nop)
        self.add_stub("Sprite_PlayerCantPassThrough", solid_collide)
        self.add_stub("Sprite_ShowSolicitedMessageIfPlayerFacing", solicit_msg)
        self.add_stub("Sprite_ShowMessageUnconditional", uncond_msg)
        self.add_stub("Link_ReceiveItem", receive_item)
        self.add_stub("Sprite_SpawnDynamically", spawn_dynamically)
        self.add_stub("SpriteDraw_RaceGameLady", nop)
        self.add_stub("HouseVillager_Main", nop)
        if "Wolfos_NmiUpload" in self.labels:
            self.add_stub("Wolfos_NmiUpload", nop)

    def call_jsl(self, target: int, *, a: int = 0, x: int = 0, y: int = 0,
                 mf: bool = True, xf: bool = True, dbr: int = 0, max_ops: int = 50000) -> int:
        c = self.cpu
        c.e = False
        c.mf, c.xf = mf, xf
        c.a, c.x, c.y = a, x, y
        c.db, c.dp = dbr, 0
        sentinel = 0x7E1FFE
        self.ram[0x1FF0] = (sentinel >> 16) & 0xFF
        self.ram[0x1FEF] = (sentinel >> 8) & 0xFF
        self.ram[0x1FEE] = sentinel & 0xFF
        c.sp = 0x1FED
        c.k = (target >> 16) & 0xFF
        c.pc = target & 0xFFFF
        for ops in range(max_ops):
            pc24 = (c.k << 16) | c.pc
            if pc24 == 0x7E1FFF:
                if c.sp != 0x1FF0:
                    raise AssertionError(f"Unbalanced stack SP={hex(c.sp)} after call to {hex(target)}")
                return ops
            if pc24 in self.stubs:
                name = self.stubs[pc24]
                self.calls.append(name)
                self.handlers[name](self)
            self.lib.cpu_runOpcode(self.p)
        raise AssertionError(f"Instruction budget exceeded in call to {hex(target)} at {hex((c.k << 16) | c.pc)}")


class WaywardTravelersTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.rom, cls.labels, cls.asm_out = build_rom()
        cls.lib = lakesnes_lib()
        if cls.lib is None:
            raise unittest.SkipTest("lakesnes CPU library not found")

    def new_harness(self) -> Harness:
        return Harness(self.lib, self.rom, self.labels)

    def test_01_art_generators_rom_embed_and_yaze_roundtrip(self) -> None:
        # Wave 1
        exp1 = gfx_w1.build_wave1_bytes()
        self.assertEqual(len(exp1), 2048)
        self.assertEqual((ROOT / "Data/graphics/npcs/wayward_wave1.4bpp").read_bytes(), exp1)
        s1, e1 = self.labels["WaywardWave1_GfxStart"], self.labels["WaywardWave1_GfxEnd"]
        self.assertEqual(e1 - s1, 2048)
        self.assertEqual(s1 >> 16, 0x34)
        self.assertEqual(self.rom[lorom_pc(s1):lorom_pc(e1)], exp1)

        # Wave 2
        exp2 = gfx_w2.build_wave2_bytes()
        self.assertEqual(len(exp2), 2048)
        self.assertEqual((ROOT / "Data/graphics/npcs/wayward_wave2.4bpp").read_bytes(), exp2)
        s2, e2 = self.labels["WaywardWave2_GfxStart"], self.labels["WaywardWave2_GfxEnd"]
        self.assertEqual(e2 - s2, 2048)
        self.assertEqual(s2 >> 16, 0x34)
        self.assertEqual(s1 >> 16, (e2 - 1) >> 16)
        self.assertEqual(self.rom[lorom_pc(s2):lorom_pc(e2)], exp2)

        # Lossless Yaze round-trip for Wave 2 (PNG + linear 4BPP .bin)
        png2 = kit.decode_editable_png(gfx_w2.OUT_EDITABLE_PNG, expected_height=32, fallback_palette_rgb=gfx_w2.LW_SP4_RGB)
        self.assertEqual(gfx_w2.encode_rom_blocks(png2), exp2)
        bin2 = kit.decode_yaze_4bpp_sheet(gfx_w2.OUT_YAZE_4BPP.read_bytes(), expected_height=32)
        self.assertEqual(gfx_w2.encode_rom_blocks(bin2), exp2)
        self.assertEqual(len(gfx_w2.OUT_YAZE_PAL.read_bytes()), 32)

        # CLI --check passes for both generators
        for script in ("build_wayward_npcs_art.py", "build_wayward_wave2_art.py"):
            res = subprocess.run(
                [sys.executable, str(ROOT / "Scripts/Generate" / script), "--check"],
                cwd=str(ROOT), capture_output=True, text=True,
            )
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

    def test_02_nmi_multipack_8stage_streaming_and_tail_chain(self) -> None:
        h = self.new_harness()
        h.put(0x10, 0x09)
        h.put(0x8A, 0x23)
        h.put16(0x0ADC, 0x1234)
        h.put(DB_VRAM_STATE, 0x00)

        # Idle fast-exit via DekuBaba_NmiUpload -> JML WaywardNpc_NmiUpload
        h.call_jsl(self.labels["DekuBaba_NmiUpload"], a=0x5A, x=0x1122, y=0x3344, mf=True, xf=False, dbr=0x00)
        self.assertEqual(h.dma_transfers, [])
        self.assertEqual((h.cpu.a & 0xFF, h.cpu.x, h.cpu.y), (0x5A, 0x1122, 0x3344))

        # Stream Pack 0 (Wave 1), then switch dynamically to Pack 1 (Wave 2)!
        for pack_id, expected_yaze_bin in (
            (0, gfx_w1.OUT_YAZE_4BPP.read_bytes()),
            (1, gfx_w2.OUT_YAZE_4BPP.read_bytes()),
        ):
            h.dma_transfers.clear()
            h.vram[:] = b"\x00" * len(h.vram)
            h.call_jsl(self.labels["WaywardNpc_EnsurePack"], a=pack_id, dbr=0x05)
            self.assertEqual(h.get(WW_VRAM_PACK), pack_id)
            self.assertEqual(h.get(WW_VRAM_STATE), 0x80)

            # Menu ($10 == $0E) must NOT stream
            h.put(0x10, 0x0E)
            h.call_jsl(self.labels["DekuBaba_NmiUpload"], mf=True, xf=False, dbr=0x00)
            self.assertEqual(h.dma_transfers, [])
            self.assertEqual(h.get(WW_VRAM_STATE), 0x80)

            # Stream 8 frames in active OW ($10 == $09)
            h.put(0x10, 0x09)
            for frame in range(8):
                before = len(h.dma_transfers)
                h.call_jsl(self.labels["DekuBaba_NmiUpload"], a=0x77, x=0xCAFE, y=0xBEEF, mf=True, xf=False, dbr=0x00)
                fdmas = h.dma_transfers[before:]
                self.assertEqual(len(fdmas), 4)
                self.assertEqual(sum(sz for _, _, sz in fdmas), 256)
                for vm, src, sz in fdmas:
                    self.assertEqual(sz, 64)
                    self.assertTrue(0x5400 <= vm <= 0x57E0, f"Unexpected VRAM word {hex(vm)}")
                    self.assertEqual(src >> 16, 0x34)
                self.assertEqual(h.io.get(0x4304), 0x7E)
                self.assertEqual(h.io.get(0x4302) | (h.io.get(0x4303) << 8), 0x1234)
                self.assertEqual((h.cpu.a & 0xFF, h.cpu.x, h.cpu.y), (0x77, 0xCAFE, 0xBEEF))
                self.assertEqual(h.get(WW_VRAM_STATE), 0x01 if frame == 7 else 0x81 + frame)

            # Verify exact streamed Slot 1 VRAM bytes ($5400..$57FF = byte 0xA800..0xAFFF)
            self.assertEqual(bytes(h.vram[0x5400 * 2:0x5800 * 2]), expected_yaze_bin)
            self.assertTrue(all(b == 0 for b in h.vram[0x5000 * 2:0x5400 * 2]))
            self.assertTrue(all(b == 0 for b in h.vram[0x5800 * 2:0x6000 * 2]))

            # Frame 9 fast-exits with 0 DMAs
            h.call_jsl(self.labels["DekuBaba_NmiUpload"], mf=True, xf=False, dbr=0x00)
            self.assertEqual(len(h.dma_transfers), 32)

    def test_03_bug4_3d_oam_patch_and_ranch_girl_malon_upgrade(self) -> None:
        # Bug #4: $0DB080+$3D bumped $82 -> $85 (2x 8x8 shadow); $0DB080+$3C stays untouched $82!
        self.assertEqual(self.rom[lorom_pc(0x0DB080 + 0x3D)], 0x85)
        self.assertEqual(self.rom[lorom_pc(0x0DB080 + 0x3C)], 0x82)

        h = self.new_harness()
        slot = 3
        h.put(0x10, 0x09)
        h.put(0x8A, 0x00)
        h.put16(CAM_X, 0x0100)
        h.put16(CAM_Y, 0x0100)
        h.set_spr_pos(0x01E0, 0x0190, slot)
        h.put(SPR_STATE + slot, 0x09)
        h.put(SPR_MISCA + slot, 0xFF)  # Prove $3D ignores SprMiscA and stays front-facing $29

        h.call_jsl(self.labels["ChickenLady"], x=slot, dbr=0x05)
        self.assertEqual(h.get(WW_VRAM_STATE), 0x80)
        self.assertEqual(h.get(WW_VRAM_PACK), 0x00)
        self.assertNotIn("SpriteDraw_RaceGameLady", h.calls)

        h.put(WW_VRAM_STATE, 0x01)
        h.put(SPR_GFX + slot, 0x00)
        h.call_jsl(self.labels["ChickenLady"], x=slot, dbr=0x05)
        oam = h.read_oam(5)
        self.assertEqual([(c, p, hi) for _, _, c, p, hi in oam], [
            (0x48, 0x29, 0x02), (0x6C, 0x29, 0x00), (0x6D, 0x29, 0x00), (0x6C, 0x28, 0x00), (0x6D, 0x28, 0x00),
        ])

        # Verify curse Ocarina + milk sale preserved
        h.put(FLUTE_FLAG, 0x00)
        h.put(SIDEQUEST2, 0x00)
        h.put(SPR_TIMERA + slot, 0x01)
        h.call_jsl(self.labels["ChickenLady"], x=slot, dbr=0x05)
        self.assertEqual(h.msg_log, [0x01BE])
        h.put(0x10, 0x09)
        h.put(SPR_TIMERA + slot, 0x00)
        h.call_jsl(self.labels["ChickenLady"], x=slot, dbr=0x05)
        self.assertEqual(h.received_items, [0x14])
        self.assertEqual(h.get(FLUTE_FLAG), 0x01)

    def test_04_bug1_malon_market_left_facing_oam_and_epona_yield(self) -> None:
        h = self.new_harness()
        slot = 4
        h.put(0x10, 0x09)
        h.put(0x8A, 0x23)
        h.put16(CAM_X, 0x0680)
        h.put16(CAM_Y, 0x08C0)
        h.set_spr_pos(0x0720, 0x0930, slot)
        h.put(SPR_STATE + slot, 0x09)
        h.put(SPR_SUBTYPE + slot, SUB_MALON_MARKET)
        h.put(WW_VRAM_STATE, 0x01)
        h.put(WW_VRAM_PACK, 0x00)
        h.put(WW_LAST_AREA, 0x23)

        # Bug #1 regression: SprMiscA == 0 (Facing Left) MUST emit prop == $29 (NEVER $00!)
        h.put(SPR_MISCA + slot, 0x00)
        h.put(SPR_GFX + slot, 0x00)
        h.call_jsl(self.labels["Sprite_WaywardVillager_Long"], x=slot, dbr=0x00)
        oam_l = h.read_oam(4)
        self.assertEqual([(c, p) for _, _, c, p, _ in oam_l], [(0x48, 0x29), (0x6C, 0x29), (0x6D, 0x29), (0x6C, 0x28)])
        self.assertEqual([x for x, _, _, _, _ in oam_l], [0xA0, 0xA0, 0xA8, 0xA0])

        # Facing Right (SprMiscA == 1): emits prop == $69 and swaps bottom 8x8 X offsets
        h.put(SPR_MISCA + slot, 0x01)
        h.put(SPR_GFX + slot, 0x02)
        h.put(CURRENT_MASK, HORSE_MASK_ID)
        h.talk_accept = True
        solid_before = h.solid_count
        h.call_jsl(self.labels["Sprite_WaywardVillager_Long"], x=slot, dbr=0x00)
        oam_r = h.read_oam(4)
        self.assertEqual([(c, p) for _, _, c, p, _ in oam_r], [(0x4C, 0x69), (0x6E, 0x69), (0x6F, 0x69), (0x6C, 0x28)])
        self.assertEqual([x for x, _, _, _, _ in oam_r], [0xA0, 0xA8, 0xA0, 0xA0])
        self.assertEqual(h.solid_count, solid_before)
        self.assertEqual(h.msg_log, [])

        # On foot: offers $0187 and completes milk sale + Postman parcel delivery!
        h.put(CURRENT_MASK, 0x00)
        h.put(QUEST_FLAGS, WQ_POST_START)
        h.put16(RUPEES, 50)
        h.put(BOTTLES, 0x02)
        h.call_jsl(self.labels["Sprite_WaywardVillager_Long"], x=slot, dbr=0x00)
        self.assertEqual(h.msg_log, [0x0187])
        self.assertTrue(h.get(QUEST_FLAGS) & WQ_POST_DELIV, "Malon Market must complete Postman delivery!")
        h.put(0x10, 0x09)
        h.put(CHOICE_IDX, 0x00)
        h.talk_accept = False
        h.call_jsl(self.labels["Sprite_WaywardVillager_Long"], x=slot, dbr=0x00)
        self.assertEqual(h.msg_log, [0x0187, 0x0188])
        self.assertEqual(h.get16(RUPEES), 20)
        self.assertEqual(h.get(BOTTLES), 0x0A)

    def test_05_bug2_horse_ranch_actors_safe_admits_30_and_3d(self) -> None:
        h = self.new_harness()
        # Seed Epona ($2D) + Wayward Milk Cart ($30) + Ranch Girl ($3D) + Cucco ($0B)
        for slot, sid in ((0, 0x2D), (1, 0x30), (2, 0x3D), (3, 0x0B)):
            h.put(SPR_STATE + slot, 0x09)
            h.put(SPR_TYPE + slot, sid)
        h.call_jsl(self.labels["Horse_RanchActorsSafe"], dbr=0x00)
        self.assertTrue(h.cpu.c, "Horse_RanchActorsSafe MUST allow $30 WaywardVillager & $3D RanchGirl!")

        # Adding an unknown sprite ($55) must still fail closed (Carry clear)
        h.put(SPR_STATE + 4, 0x09)
        h.put(SPR_TYPE + 4, 0x55)
        h.call_jsl(self.labels["Horse_RanchActorsSafe"], dbr=0x00)
        self.assertFalse(h.cpu.c, "Horse_RanchActorsSafe must still reject unknown sprites!")

    def test_06_milk_cart_oam_hflip_clipping_and_epona_yield(self) -> None:
        h = self.new_harness()
        slot = 2
        h.put(0x10, 0x09)
        h.put(0x8A, 0x00)
        h.put16(CAM_X, 0x01C0)
        h.put16(CAM_Y, 0x0100)
        h.set_spr_pos(0x0250, 0x0190, slot)
        h.put(SPR_STATE + slot, 0x09)
        h.put(SPR_SUBTYPE + slot, SUB_MILK_CART)
        h.call_jsl(self.labels["Sprite_WaywardVillager_Prep"], x=slot, dbr=0x00)
        h.put(WW_VRAM_STATE, 0x01)

        # Frame 0 Left ($29), then Frame 1 Right ($69) + 4x 8x8 ground shadows
        h.put(SPR_MISCA + slot, 0x00)
        h.call_jsl(self.labels["Sprite_WaywardVillager_Long"], x=slot, dbr=0x00)
        oam = h.read_oam(10)
        self.assertEqual([c for _, _, c, _, _ in oam], [0x40, 0x42, 0x44, 0x60, 0x62, 0x64, 0x6C, 0x6D, 0x6C, 0x6D])
        self.assertEqual([p for _, _, _, p, _ in oam], [0x29] * 6 + [0x28] * 4)
        self.assertEqual([hi for _, _, _, _, hi in oam], [0x02] * 6 + [0x00] * 4)
        sx_mid = oam[1][0]
        self.assertEqual(
            (oam[6][0], oam[7][0], oam[8][0], oam[9][0]),
            ((sx_mid + 14) & 0xFF, (sx_mid + 22) & 0xFF, (sx_mid + 3) & 0xFF, (sx_mid + 11) & 0xFF),
        )

        h.put(SPR_MISCA + slot, 0x01)
        h.put(SPR_FRAME + slot, 0x01)
        h.put(0x1A, 0x20)
        h.call_jsl(self.labels["Sprite_WaywardVillager_Long"], x=slot, dbr=0x00)
        oam = h.read_oam(10)
        self.assertEqual([c for _, _, c, _, _ in oam], [0x46, 0x42, 0x44, 0x66, 0x68, 0x6A, 0x6C, 0x6D, 0x6C, 0x6D])
        self.assertEqual([p for _, _, _, p, _ in oam], [0x69] * 6 + [0x28] * 4)
        self.assertEqual([hi for _, _, _, _, hi in oam], [0x02] * 6 + [0x00] * 4)
        sx_mid = oam[1][0]
        self.assertEqual(
            (oam[6][0], oam[7][0], oam[8][0], oam[9][0]),
            ((sx_mid - 14) & 0xFF, (sx_mid - 6) & 0xFF, (sx_mid - 3) & 0xFF, (sx_mid + 5) & 0xFF),
        )

        # Epona yield ($02B2 == $09)
        solid_before = h.solid_count
        h.put(CURRENT_MASK, HORSE_MASK_ID)
        h.call_jsl(self.labels["Sprite_WaywardVillager_Long"], x=slot, dbr=0x00)
        self.assertEqual(h.solid_count, solid_before)

    def _active_wayward(self, h: Harness) -> list[tuple[int, int, int, int]]:
        out = []
        for s in range(16):
            if h.get(SPR_STATE + s) != 0 and h.get(SPR_TYPE + s) == SPR_ID_WAYWARD:
                x, y = h.get_spr_pos(s)
                out.append((h.get(SPR_SUBTYPE + s), h.get(SPR_MISCA + s), x, y))
        out.sort()
        return out

    def test_07_schedule_wave1_wave2_pack_coherence_and_coords(self) -> None:
        # 1. Cold zero WRAM on Loom Ranch ($00) at 00:00 uncured -> Ranch courtyard ($0250, $0190)
        h = self.new_harness()
        h.put(0x10, 0x09)
        h.put(0x8A, 0x00)
        h.put(TIME_HOURS, 0)
        h.put(SIDEQUEST2, 0x00)
        h.call_jsl(self.labels["WaywardTravel_Tick"], dbr=0x00)
        self.assertEqual(self._active_wayward(h), [(SUB_MILK_CART, 0x01, 0x0220, 0x01E8)])
        self.assertEqual(h.get(WW_VRAM_PACK), 0x00)
        # Verify per-subtype OAM allocation efficiency ($0E40,X & $1F): MilkCart=10 (6 body + 4 shadow)!
        self.assertEqual(h.get(0x7E0E40 + 15) & 0x1F, 10)

        # 2. Full 24h Wave 1 + Pack 2 MC Cast schedule verification (dual-ROM coords!)
        expectations = [
            # Pack 0 (Wave 1) & Pack 3 Ranch MC Cast (Talon + Ranch Dairy Hand) midday/dusk
            (0x00, 7,  1, 0, [(SUB_MILK_CART, 0x01, 0x0220, 0x01E8), (SUB_MALON_MARKET, 0x00, 0x0248, 0x01E8)]),
            (0x00, 13, 1, 3, [(SUB_TALON, 0x00, 0x0220, 0x01E8), (SUB_RANCH_HAND, 0x00, 0x0248, 0x01E8)]),
            (0x23, 13, 1, 0, [(SUB_MILK_CART, 0x01, 0x0900, 0x0AC0), (SUB_MALON_MARKET, 0x00, 0x0930, 0x0AC0)]),
            (0x11, 18, 1, 5, [(SUB_MALON_DRIVER, 0x00, 0x0380, 0x0568)]),
            (0x00, 22, 1, 0, [(SUB_MILK_CART, 0x01, 0x0220, 0x01E8)]),
            # Pack 2 (Wayward MC Cast Bank $6B: Anju, Sweet Granny, Talon, MC Elder)
            (0x23, 8,  1, 2, [
                (SUB_ANJU,         0x00, 0x08B0, 0x09C0),
                (SUB_SWEET_GRANNY, 0x00, 0x0960, 0x0AC0),
                (SUB_TALON,        0x00, 0x0900, 0x0AC0),
                (SUB_MC_ELDER,     0x00, 0x0930, 0x0AC0),
            ]),
            (0x23, 18, 1, 2, [
                (SUB_ANJU,         0x00, 0x08B0, 0x09C0),
                (SUB_SWEET_GRANNY, 0x00, 0x0740, 0x0B00),
                (SUB_TALON,        0x00, 0x0900, 0x0AC0),
                (SUB_MC_ELDER,     0x00, 0x0930, 0x0AC0),
            ]),
            (0x23, 22, 1, 2, [
                (SUB_ANJU,         0x00, 0x08B0, 0x09C0),
                (SUB_SWEET_GRANNY, 0x00, 0x0740, 0x0B00),
                (SUB_TALON,        0x00, 0x0900, 0x0AC0),
                (SUB_MC_ELDER,     0x00, 0x0930, 0x0AC0),
            ]),
            (0x11, 12, 1, 0, []),
            (0x1A, 17, 1, 0, []),
            (0x12, 7,  1, 0, []),
            (0x12, 13, 1, 0, []),
            (0x0A, 20, 1, 0, []),
            (0x2A, 13, 1, 0, []),
        ]
        for area, hr, cured, exp_pack, expected in expectations:
            hc = self.new_harness()
            hc.put(0x10, 0x09)
            hc.put(0x8A, area)
            hc.put(TIME_HOURS, hr)
            hc.put(SIDEQUEST2, cured)
            hc.call_jsl(self.labels["WaywardTravel_Tick"], dbr=0x00)
            self.assertEqual(self._active_wayward(hc), expected, f"Area ${area:02X} Hour {hr}")
            self.assertEqual(hc.get(WW_VRAM_PACK), exp_pack, f"Pack mismatch on ${area:02X} hr {hr}")
            for slot in range(16):
                if hc.get(SPR_STATE + slot) and hc.get(SPR_TYPE + slot) == SPR_ID_WAYWARD:
                    sub = hc.get(SPR_SUBTYPE + slot)
                    want_oam = 10 if sub in (SUB_MILK_CART, SUB_MALON_DRIVER) else (8 if sub in (SUB_PACK_PEDDLER, SUB_TALON) else 5)
                    self.assertEqual(hc.get(0x7E0E40 + slot) & 0x1F, want_oam, f"OAM alloc mismatch sub=${sub:02X}")

        # 3. Pack Coherence Guard: if Pack 2 is live on $23 at 09:00 and hour rolls to 10:00,
        #    MUST NOT spawn Pack 0 (Malon/Cart) or overwrite Pack 2 VRAM mid-visit!
        hp = self.new_harness()
        hp.put(0x10, 0x09)
        hp.put(0x8A, 0x23)
        hp.put(TIME_HOURS, 9)
        hp.put(SIDEQUEST2, 0x01)
        hp.call_jsl(self.labels["WaywardTravel_Tick"], dbr=0x00)
        self.assertEqual(hp.get(WW_VRAM_PACK), 0x02)
        hp.put(WW_VRAM_STATE, 0x01)
        hp.put(TIME_HOURS, 10)  # Rolls into Pack 0 window while standing on $23!
        hp.call_jsl(self.labels["WaywardTravel_Tick"], dbr=0x00)
        self.assertEqual(hp.get(WW_VRAM_PACK), 0x02, "Pack coherence must keep Pack 2 active!")
        self.assertEqual(hp.get(WW_VRAM_STATE), 0x01)
        self.assertTrue(all(sub >= 2 for sub, _, _, _ in self._active_wayward(hp)))

    def test_08_bug5_multitraveler_and_periodic_scrolled_in_enemy_thinning(self) -> None:
        h = self.new_harness()
        h.put(0x10, 0x09)
        h.put(0x8A, 0x11)
        h.put(TIME_HOURS, 18)  # OW $11 17..19 = Malon driving the cart ($0380,$0568), Pack 5
        h.put(SIDEQUEST2, 0x01)

        def seed(slot: int, sid: int, x: int, y: int, *, props0: int = 0x00, boss: int = 0x00) -> None:
            h.put(SPR_STATE + slot, 0x09)
            h.put(SPR_TYPE + slot, sid)
            h.set_spr_pos(x, y, slot)
            h.put(SPR_PROPS0 + slot, props0)
            h.put(SPR_BOSS + slot, boss)

        # Place an extra spaced $30 traveler at ($0240, $0540) to test multi-traveler radius!
        seed(10, SPR_ID_WAYWARD, 0x0240, 0x0540, props0=0x87)
        h.put(SPR_SUBTYPE + 10, SUB_MALON_DRIVER)  # same pack as the scheduled driver (pack coherence)
        # The scheduled driver itself, already live (dedup skips a second spawn).
        seed(12, SPR_ID_WAYWARD, 0x0380, 0x0568, props0=0x87)
        h.put(SPR_SUBTYPE + 12, SUB_MALON_DRIVER)

        seed(0, 0x41, 0x0200, 0x0500)  # Slot-1 $BC guard (always cleared)
        seed(1, 0x0D, 0x03E0, 0x0560)  # Near Cart/Malon -> cleared
        seed(2, 0x08, 0x0250, 0x0550)  # Near traveler #10 (FAR from Cart/Malon!) -> MUST be cleared!
        seed(3, 0x08, 0x0300, 0x0400)  # Distant from ALL travelers (>160px) -> preserved
        seed(4, 0x0B, 0x03D0, 0x0550)  # Cucco near Cart/Malon (Anju $06 NOT live) -> thinned ambient!
        seed(5, 0x2D, 0x03C8, 0x0540)  # Epona -> preserved
        seed(6, 0xB4, 0x03D0, 0x0548)  # NightPoe -> preserved
        seed(7, 0x53, 0x03D0, 0x0548, boss=0x02)    # Boss -> preserved
        seed(8, 0x99, 0x03D0, 0x0548, props0=0x80)  # Harmless -> preserved

        h.call_jsl(self.labels["WaywardTravel_Tick"], dbr=0x00)
        for cleared in (0, 1, 2, 4):
            self.assertEqual(h.get(SPR_STATE + cleared), 0x00, f"Slot {cleared} should be thinned!")
        for kept in (3, 5, 6, 7, 8):
            self.assertEqual(h.get(SPR_STATE + kept), 0x09, f"Slot {kept} must be preserved!")

        # Steady-frame 16-frame throttle: skips scan on non-multiple-of-16, thins on $1A & $0F == 0!
        seed(9, 0x0D, 0x03D8, 0x0548)  # Newly scrolled-in Buzzblob right beside Cart
        seed(11, 0x41, 0x0260, 0x0500) # Newly scrolled-in Slot-1 guard on corridor
        h.put(0x1A, 0x05)  # Non-multiple of 16 throttles scan cleanly!
        h.call_jsl(self.labels["WaywardTravel_Tick"], dbr=0x00)
        self.assertEqual(h.get(SPR_STATE + 9), 0x09, "Throttled frame must skip scan!")
        self.assertEqual(h.get(SPR_STATE + 11), 0x09, "Throttled frame must skip scan!")
        h.put(0x1A, 0x10)  # Multiple of 16 runs ThinRoadEnemies and clears scrolled-in threats!
        h.call_jsl(self.labels["WaywardTravel_Tick"], dbr=0x00)
        self.assertEqual(h.get(SPR_STATE + 9), 0x00, "Throttled 16th frame must clear scrolled-in enemy!")
        self.assertEqual(h.get(SPR_STATE + 11), 0x00, "Throttled 16th frame must clear scrolled-in soldier!")

        # Mutual Slot 1 invalidation: WaywardNpc_NmiUpload clears HylianGuard_VramState ($7F57D8)
        HG_VRAM_STATE = 0x7F57D8
        h.put(HG_VRAM_STATE, 0x01)
        h.put(WW_VRAM_STATE, 0x80)
        h.put(WW_VRAM_PACK, 0x00)
        h.put(0x10, 0x09)
        h.put16(0x0ADC, 0x1234)
        h.call_jsl(self.labels["WaywardNpc_NmiUpload"], mf=True, xf=False, dbr=0x00)
        self.assertEqual(h.get(HG_VRAM_STATE), 0x00)

    def test_09_quest1_anju_cucco_roundup(self) -> None:
        h = self.new_harness()
        anju = 0
        h.put(0x10, 0x09)
        h.put(0x8A, 0x23)
        h.put16(CAM_X, 0x0840)
        h.put16(CAM_Y, 0x0960)
        h.set_spr_pos(0x08B0, 0x09C0, anju)
        h.put(SPR_STATE + anju, 0x09)
        h.put(SPR_SUBTYPE + anju, SUB_ANJU)
        h.put(WW_VRAM_STATE, 0x01)
        h.put(WW_VRAM_PACK, 0x02)
        h.put(WW_LAST_AREA, 0x23)
        h.put16(RUPEES, 100)

        # Idle OAM = Stand ($4C/$68/$69 + 2x 8x8 $6C/$6D shadow)
        h.call_jsl(self.labels["Sprite_WaywardVillager_Long"], x=anju, dbr=0x00)
        self.assertEqual([(c, p) for _, _, c, p, _ in h.read_oam(5)], [(0x4C, 0x29), (0x68, 0x29), (0x69, 0x29), (0x6C, 0x28), (0x6D, 0x28)])

        # Cucco #1 walking nearby ($09, slot 1) + distant Cucco (slot 4, > 48px away)
        h.put(SPR_STATE + 1, 0x09); h.put(SPR_TYPE + 1, 0x0B); h.set_spr_pos(0x08C0, 0x09C8, 1)
        h.put(SPR_STATE + 4, 0x09); h.put(SPR_TYPE + 4, 0x0B); h.set_spr_pos(0x0920, 0x09C0, 4)
        h.call_jsl(self.labels["Sprite_WaywardVillager_Long"], x=anju, dbr=0x00)
        self.assertEqual(h.get(WQ_ANJU_COUNT), 1)
        self.assertEqual(h.get(0x012F), 0x1B)

        # Running again must NOT double-count slot 1!
        h.call_jsl(self.labels["Sprite_WaywardVillager_Long"], x=anju, dbr=0x00)
        self.assertEqual(h.get(WQ_ANJU_COUNT), 1)

        # Cucco #2 CARRIED overhead by Link ($0A, slot 9 — tests AnjuMaskHi!)
        h.put(SPR_STATE + 9, 0x0A); h.put(SPR_TYPE + 9, 0x0B); h.set_spr_pos(0x08A0, 0x09B0, 9)
        h.call_jsl(self.labels["Sprite_WaywardVillager_Long"], x=anju, dbr=0x00)
        self.assertEqual(h.get(WQ_ANJU_COUNT), 2)
        self.assertEqual(h.get(QUEST_FLAGS) & WQ_ANJU_DONE, 0)

        # Cucco #3 carried ($0A, slot 12) -> completes roundup, +50r, fanfare $29, Cheer Wave ($4E)!
        h.put(SPR_STATE + 12, 0x0A); h.put(SPR_TYPE + 12, 0x0B); h.set_spr_pos(0x08B8, 0x09D0, 12)
        h.put(0x1A, 0x08)  # ($1A >> 3) & 1 == 1 -> Wave pose
        h.call_jsl(self.labels["Sprite_WaywardVillager_Long"], x=anju, dbr=0x00)
        self.assertEqual(h.get(WQ_ANJU_COUNT), 3)
        self.assertEqual(h.get(QUEST_FLAGS) & WQ_ANJU_DONE, WQ_ANJU_DONE)
        self.assertEqual(h.get16(RUPEES), 150)
        self.assertEqual(h.get(0x012F), 0x29)
        self.assertEqual(h.msg_log[-1], 0x0188)

        # Next frame draws Anju Wave ($4E/$68/$69 + $6C shadow)!
        h.call_jsl(self.labels["Sprite_WaywardVillager_Long"], x=anju, dbr=0x00)
        self.assertEqual([c for _, _, c, _, _ in h.read_oam(5)], [0x4E, 0x68, 0x69, 0x6C, 0x6D])

    def test_10_quest2_postman_ranch_village_delivery(self) -> None:
        h = self.new_harness()
        pm = 1
        h.put(0x10, 0x09)
        h.put(0x8A, 0x23)
        h.put16(CAM_X, 0x0640)
        h.put16(CAM_Y, 0x0AA0)
        h.set_spr_pos(0x06B0, 0x0B00, pm)
        h.put(SPR_STATE + pm, 0x09)
        h.put(SPR_SUBTYPE + pm, SUB_POSTMAN)
        h.put(WW_VRAM_STATE, 0x01)
        h.put(WW_VRAM_PACK, 0x01)
        h.put(WW_LAST_AREA, 0x23)
        h.put16(RUPEES, 200)

        # Verify 2-frame jog OAM ($44/$64/$65 <-> $46/$74/$75 + $6C shadow)
        h.put(0x1A, 0x00)
        h.call_jsl(self.labels["Sprite_WaywardVillager_Long"], x=pm, dbr=0x00)
        self.assertEqual([c for _, _, c, _, _ in h.read_oam(4)], [0x44, 0x64, 0x65, 0x6C])
        h.put(0x1A, 0x10)
        h.call_jsl(self.labels["Sprite_WaywardVillager_Long"], x=pm, dbr=0x00)
        h.call_jsl(self.labels["Sprite_WaywardVillager_Long"], x=pm, dbr=0x00)
        self.assertEqual([c for _, _, c, _, _ in h.read_oam(4)], [0x46, 0x74, 0x75, 0x6C])

        # State 0: Accept parcel
        h.talk_accept = True
        h.call_jsl(self.labels["Sprite_WaywardVillager_Long"], x=pm, dbr=0x00)
        self.assertEqual(h.get(QUEST_FLAGS) & WQ_POST_START, WQ_POST_START)
        self.assertEqual(h.get(0x012F), 0x20)
        self.assertEqual(h.msg_log[-1], 0x00AD)

        # State 1: In transit reminder
        h.put(0x10, 0x09)
        h.call_jsl(self.labels["Sprite_WaywardVillager_Long"], x=pm, dbr=0x00)
        self.assertEqual(h.msg_log[-1], 0x001B)
        self.assertEqual(h.get16(RUPEES), 200)

        # Deliver parcel by talking to $3D Ranch Girl at Loom Ranch (RanchGirl_Message)!
        h.put(0x10, 0x09)
        h.put(FLUTE_FLAG, 0x01)
        h.put(SIDEQUEST2, 0x03)
        h.call_jsl(self.labels["RanchGirl_Message"], x=5, dbr=0x05)
        self.assertEqual(h.get(QUEST_FLAGS) & WQ_POST_DELIV, WQ_POST_DELIV)
        self.assertEqual(h.get(0x012F), 0x1B)

        # State 2: Turn in to Postman -> +50r + PostDone!
        h.put(0x10, 0x09)
        h.call_jsl(self.labels["Sprite_WaywardVillager_Long"], x=pm, dbr=0x00)
        self.assertEqual(h.get(QUEST_FLAGS) & WQ_POST_DONE, WQ_POST_DONE)
        self.assertEqual(h.get16(RUPEES), 250)
        self.assertEqual(h.msg_log[-1], 0x0188)

        # State 3: Repeat talk -> greeting, no duplicate reward
        h.put(0x10, 0x09)
        h.call_jsl(self.labels["Sprite_WaywardVillager_Long"], x=pm, dbr=0x00)
        self.assertEqual(h.msg_log[-1], 0x0019)
        self.assertEqual(h.get16(RUPEES), 250)

    def test_11_quest3_carpenter_hammer_inspection(self) -> None:
        h = self.new_harness()
        cp = 2
        h.put(0x10, 0x09)
        h.put(0x8A, 0x23)
        h.put16(CAM_X, 0x0880)
        h.put16(CAM_Y, 0x0A60)
        h.set_spr_pos(0x08E0, 0x0AC0, cp)
        h.put(SPR_STATE + cp, 0x09)
        h.put(SPR_SUBTYPE + cp, SUB_CARPENTER)
        h.put(WW_VRAM_STATE, 0x01)
        h.put(WW_VRAM_PACK, 0x01)
        h.put(WW_LAST_AREA, 0x23)
        h.put16(RUPEES, 50)
        h.talk_accept = True

        # Without Hammer ($7EF34B == 0)
        h.put(HAMMER_FLAG, 0x00)
        h.call_jsl(self.labels["Sprite_WaywardVillager_Long"], x=cp, dbr=0x00)
        self.assertEqual([c for _, _, c, _, _ in h.read_oam(4)], [0x48, 0x66, 0x67, 0x6C])
        self.assertEqual(h.msg_log[-1], 0x00AD)
        self.assertEqual(h.get(QUEST_FLAGS) & WQ_CARP_DONE, 0)
        self.assertEqual(h.get16(RUPEES), 50)

        # With Hammer ($7EF34B == 1) -> +50r, CarpDone, chime $1B, rapid hammer F1 ($4A/$76/$77)!
        h.put(0x10, 0x09)
        h.put(HAMMER_FLAG, 0x01)
        h.put(0x1A, 0x08)
        h.call_jsl(self.labels["Sprite_WaywardVillager_Long"], x=cp, dbr=0x00)
        self.assertEqual(h.get(QUEST_FLAGS) & WQ_CARP_DONE, WQ_CARP_DONE)
        self.assertEqual(h.get16(RUPEES), 100)
        self.assertEqual(h.get(0x012F), 0x1B)
        self.assertEqual(h.get(SPR_TIMERA + cp), 0x3C)
        self.assertEqual(h.msg_log[-1], 0x0188)

        # Frame 1 draws hammer raised ($4A/$76/$77 + $6C shadow) and repeat talk does not re-award
        h.put(0x10, 0x09)
        h.call_jsl(self.labels["Sprite_WaywardVillager_Long"], x=cp, dbr=0x00)
        h.put(0x10, 0x09)
        h.call_jsl(self.labels["Sprite_WaywardVillager_Long"], x=cp, dbr=0x00)
        self.assertEqual([c for _, _, c, _, _ in h.read_oam(4)], [0x4A, 0x76, 0x77, 0x6C])
        self.assertEqual(h.msg_log[-1], 0x0019)
        self.assertEqual(h.get16(RUPEES), 100)

    def test_12_quest4_pack_peddler_hint_and_trail_supplies(self) -> None:
        h = self.new_harness()
        pd = 3
        h.put(0x10, 0x09)
        h.put(0x8A, 0x0A)  # Mountain Inn Road
        h.put16(CAM_X, 0x04A0)
        h.put16(CAM_Y, 0x0300)
        h.set_spr_pos(0x0510, 0x0360, pd)
        h.put(SPR_STATE + pd, 0x09)
        h.put(SPR_SUBTYPE + pd, SUB_PACK_PEDDLER)
        h.put(WW_VRAM_STATE, 0x01)
        h.put(WW_VRAM_PACK, 0x01)
        h.put(WW_LAST_AREA, 0x0A)
        h.talk_accept = True

        # Verify 32x32 OAM (4x 16x16 $40/$42/$60/$62 + 2x $6C shadow) & first-talk Goron/Shrine hint ($01B0)
        h.put(CRYSTALS, 0x00)
        h.call_jsl(self.labels["Sprite_WaywardVillager_Long"], x=pd, dbr=0x00)
        oam = h.read_oam(6)
        self.assertEqual([(c, p) for _, _, c, p, _ in oam], [
            (0x40, 0x29), (0x42, 0x29), (0x60, 0x29), (0x62, 0x29), (0x6C, 0x28), (0x6C, 0x28),
        ])
        self.assertEqual(h.msg_log[-1], 0x01B0)
        self.assertEqual(h.get(QUEST_FLAGS) & WQ_PEDDLER_MET, WQ_PEDDLER_MET)

        # Second talk: 30r Trail Supplies (Buy -> -30r, BombRefill += 5, ArrowRefill += 10, $0188)
        h.put(0x10, 0x09)
        h.put16(RUPEES, 50)
        h.call_jsl(self.labels["Sprite_WaywardVillager_Long"], x=pd, dbr=0x00)
        self.assertEqual(h.msg_log[-1], 0x0187)
        self.assertEqual(h.get(SPR_MISCD + pd), 0x02)

        h.put(0x10, 0x09)
        h.put(CHOICE_IDX, 0x00)
        h.talk_accept = False
        h.call_jsl(self.labels["Sprite_WaywardVillager_Long"], x=pd, dbr=0x00)
        self.assertEqual(h.msg_log[-1], 0x0188)
        self.assertEqual(h.get16(RUPEES), 20)
        self.assertEqual(h.get(BOMB_REFILL), 5)
        self.assertEqual(h.get(ARROW_REFILL), 10)

        # Too poor (20r < 30r -> $0189, no refill)
        h.put(0x10, 0x09)
        h.talk_accept = True
        h.call_jsl(self.labels["Sprite_WaywardVillager_Long"], x=pd, dbr=0x00)
        h.put(0x10, 0x09)
        h.talk_accept = False
        h.call_jsl(self.labels["Sprite_WaywardVillager_Long"], x=pd, dbr=0x00)
        self.assertEqual(h.msg_log[-1], 0x0189)
        self.assertEqual(h.get16(RUPEES), 20)
        self.assertEqual(h.get(BOMB_REFILL), 5)

    def test_13_granny_warmth_heal_and_wise_elder_07_sub1_upgrade(self) -> None:
        # 1. Sweet Granny ($0B): +2 hearts once per visit when damaged
        h = self.new_harness()
        gr = 4
        h.put(0x10, 0x09)
        h.put(0x8A, 0x23)
        h.put16(CAM_X, 0x06E0)
        h.put16(CAM_Y, 0x0AA0)
        h.set_spr_pos(0x0740, 0x0B00, gr)
        h.put(SPR_STATE + gr, 0x09)
        h.put(SPR_SUBTYPE + gr, SUB_SWEET_GRANNY)
        h.put(WW_VRAM_STATE, 0x01)
        h.put(WW_VRAM_PACK, 0x02)
        h.put(WW_LAST_AREA, 0x23)
        h.put(MAX_HP, 0x40)
        h.put(CUR_HP, 0x20)  # Damaged!
        h.talk_accept = True

        h.call_jsl(self.labels["Sprite_WaywardVillager_Long"], x=gr, dbr=0x00)
        self.assertEqual([c for _, _, c, _, _ in h.read_oam(5)], [0x6A, 0x78, 0x79, 0x6C, 0x6D])
        self.assertEqual(h.get(HEART_REFILL), 0x10)
        self.assertEqual(h.get(WQ_GRANNY_FED), 0x01)
        self.assertEqual(h.msg_log[-1], 0x0188)

        # Second talk same visit -> chat only ($0019), no extra refill
        h.put(0x10, 0x09)
        h.call_jsl(self.labels["Sprite_WaywardVillager_Long"], x=gr, dbr=0x00)
        self.assertEqual(h.get(HEART_REFILL), 0x10)
        self.assertEqual(h.msg_log[-1], 0x0019)

        # 2. Wise Staff Elder override paused on $07 Sub $01 (draws original sprite until MC Elder ships),
        #    while WaywardNpc_EnsureAndDrawElder helper stays intact for direct callers.
        he = self.new_harness()
        el = 2
        he.put(0x10, 0x09)
        he.put(0x1B, 0x01)  # Indoors Room $119
        he.put(0xA0, 0x19)
        he.put(0xA1, 0x01)
        he.put16(CAM_X, 0x0080)
        he.put16(CAM_Y, 0x0080)
        he.set_spr_pos(0x0100, 0x0100, el)
        he.put(SPR_STATE + el, 0x09)
        he.put(SPR_SUBTYPE + el, 0x01)  # !Sub_BeanVendor_VillageElder
        he.put(SPR_FRAME + el, 0x02)    # Even
        he.talk_accept = True

        # Sprite_BeanVendor_Long must NOT arm Pack 1 VRAM and still runs VillageElder_Main ($143 -> sets OOSPROG bit 4)
        he.call_jsl(self.labels["Sprite_BeanVendor_Long"], x=el, dbr=0x00)
        self.assertEqual(he.get(WW_VRAM_PACK), 0x00)
        self.assertEqual(he.get(WW_VRAM_STATE), 0x00)
        self.assertEqual(he.msg_log, [0x0143])
        self.assertEqual(he.get(OOSPROG) & 0x10, 0x10)
        self.assertNotEqual([c for _, _, c, _, _ in he.read_oam(3)], [0x6C, 0x6E, 0x6F])

        # Direct helper check: WaywardNpc_EnsureAndDrawElder arms Pack 1 and draws F0 & F1 cleanly when called directly
        he.put(0x10, 0x09)
        he.call_jsl(self.labels["WaywardNpc_EnsureAndDrawElder"], x=el, dbr=0x00)
        self.assertEqual(he.get(WW_VRAM_PACK), 0x01)
        self.assertEqual(he.get(WW_VRAM_STATE), 0x80)
        he.put(WW_VRAM_STATE, 0x01)
        he.put(SPR_FRAME + el, 0x02)
        he.call_jsl(self.labels["WaywardNpc_EnsureAndDrawElder"], x=el, dbr=0x00)
        self.assertEqual([(c, p) for _, _, c, p, _ in he.read_oam(4)], [(0x6C, 0x29), (0x6E, 0x29), (0x6F, 0x29), (0x6C, 0x28)])

        he.put(SPR_FRAME + el, 0x03)  # Odd -> F1 ($6C/$7E/$7F)
        he.call_jsl(self.labels["WaywardNpc_EnsureAndDrawElder"], x=el, dbr=0x00)
        self.assertEqual([c for _, _, c, _, _ in he.read_oam(4)], [0x6C, 0x7E, 0x7F, 0x6C])

    def test_14_mapwide_slot1_soldier_and_town_enemy_thinning(self) -> None:
        h = self.new_harness()
        h.put(0x10, 0x09)
        h.put(0x8A, 0x23)  # Wayward Village: now thins BOTH map-wide soldiers AND <=160px enemies!
        h.put(TIME_HOURS, 18)

        # Live $30 traveler placed in village
        h.put(SPR_STATE + 10, 0x09)
        h.put(SPR_TYPE + 10, SPR_ID_WAYWARD)
        h.put(SPR_SUBTYPE + 10, 0x03)  # Postman
        h.set_spr_pos(0x06B0, 0x0B00, 10)

        # Friendly-tagged / distant Slot-1 soldiers ($41-$45, $48, $4B) across the map
        for slot, sid in ((0, 0x41), (1, 0x44), (2, 0x48), (3, 0x4B)):
            h.put(SPR_STATE + slot, 0x09)
            h.put(SPR_TYPE + slot, sid)
            h.set_spr_pos(0x0200, 0x0200, slot)  # > 1000 px away
            h.put(SPR_PROPS0 + slot, 0x80)      # Bit 7 set ($0E40 < 0)

        # Nearby harmful enemy on $23 (<=160px) IS thinned; distant enemy (>160px) & Dog ($25) kept!
        h.put(SPR_STATE + 4, 0x09)
        h.put(SPR_TYPE + 4, 0x08)
        h.set_spr_pos(0x0740, 0x0B90, 4)  # dx=$90 < $A0, dy=$90 < $A0 -> cleared!
        h.put(SPR_STATE + 5, 0x09)
        h.put(SPR_TYPE + 5, 0x08)
        h.set_spr_pos(0x0500, 0x0D00, 5)  # Distant (>160px from Postman/Granny/Anju) -> preserved!
        h.put(SPR_STATE + 6, 0x09)
        h.put(SPR_TYPE + 6, 0x25)         # Village Dog ($25) right beside traveler -> preserved!
        h.set_spr_pos(0x06B4, 0x0B04, 6)

        h.call_jsl(self.labels["WaywardTravel_Tick"], dbr=0x00)
        for cleared in (0, 1, 2, 3, 4):
            self.assertEqual(h.get(SPR_STATE + cleared), 0x00, f"Slot {cleared} must clear!")
        for kept in (5, 6):
            self.assertEqual(h.get(SPR_STATE + kept), 0x09, f"Slot {kept} must stay preserved!")

    def test_15_part0_intro_gamestate_guard_preserves_stalfos_and_slot1(self) -> None:
        # Part 0 Intro (GameState 0 or 1) on OW $23 or $2A at night MUST NOT spawn Wayward NPCs,
        # acquire Slot 1 ($5400-$57FF), or delete $42 Intro Stalfos patrols!
        for gs in (0x00, 0x01):
            for area, hr in ((0x23, 22), (0x23, 8), (0x2A, 13)):
                hi = self.new_harness()
                hi.put(0x7EF3C5, gs)
                hi.put(0x10, 0x09)
                hi.put(0x8A, area)
                hi.put(TIME_HOURS, hr)
                hi.put(SPR_STATE + 0, 0x09)
                hi.put(SPR_TYPE + 0, 0x42)  # Intro Stalfos patrol
                hi.call_jsl(self.labels["WaywardTravel_Tick"], dbr=0x00)
                self.assertEqual(self._active_wayward(hi), [], f"GS={gs} area=${area:02X}: no spawns")
                self.assertEqual(hi.get(SPR_STATE + 0), 0x09, f"GS={gs} area=${area:02X}: Stalfos must survive")
                self.assertEqual(hi.get(WW_VRAM_STATE), 0x00, "Slot 1 VRAM must remain unclaimed")
                self.assertEqual(hi.get(WT_LAST_IND), 0x01, "Intro guard marks LastInd=1 for post-intro sync")

    def test_16_event_section_guards_and_anju_cucco_preservation(self) -> None:
        # Event-section guards: Part0Storm ($7EF3C6&$80), Follower ($7EF3CC), Lock ($02E4), Area >= $40
        for label, addr, val in (
            ("Part0Storm", 0x7EF3C6, 0x80),
            ("Follower",   0x7EF3CC, 0x01),
            ("InputLock",  0x02E4,   0x01),
            ("HorseGame",  0x7F5410, 0x02),
        ):
            hg = self.new_harness()
            hg.put(0x10, 0x09)
            hg.put(0x8A, 0x23)
            hg.put(TIME_HOURS, 22)
            hg.put(WW_VRAM_STATE, 0x82)  # In-flight Slot-1 upload must cancel cleanly
            hg.put(addr, val)
            hg.put(SPR_STATE + 0, 0x09)
            hg.put(SPR_TYPE + 0, 0x41)   # Guard must survive while Wayward suppressed
            hg.call_jsl(self.labels["WaywardTravel_Tick"], dbr=0x00)
            self.assertEqual(self._active_wayward(hg), [], f"{label}: must suppress Wayward spawns")
            self.assertEqual(hg.get(WW_VRAM_STATE), 0x00, f"{label}: must cancel Slot-1 upload")
            self.assertEqual(hg.get(SPR_STATE + 0), 0x09, f"{label}: must suppress thinning")

        # When Anju ($06) IS live on OW $23, $0B Cuccos stay preserved for Roundup quest!
        ha = self.new_harness()
        ha.put(0x10, 0x09)
        ha.put(0x8A, 0x23)
        ha.put(TIME_HOURS, 22)
        ha.put(SPR_STATE + 2, 0x09)
        ha.put(SPR_TYPE + 2, 0x0B)  # Cucco
        ha.set_spr_pos(0x08B8, 0x09C8, 2)
        ha.put(SPR_STATE + 3, 0x09)
        ha.put(SPR_TYPE + 3, 0x08)  # Nearby enemy still cleared!
        ha.set_spr_pos(0x08B8, 0x09C8, 3)
        ha.call_jsl(self.labels["WaywardTravel_Tick"], dbr=0x00)
        self.assertEqual(ha.get(SPR_STATE + 2), 0x09, "Cucco ($0B) must stay live when Anju $06 is active!")
        self.assertEqual(ha.get(SPR_STATE + 3), 0x00, "Nearby enemy still cleared alongside Anju!")

    def test_17_malon_driver_road_leg_pack5_trot_and_village_unchanged(self) -> None:
        # Schedule: OW $11 17..19 is the driven cart alone (Pack 5); ranch/market keep cart + standing Malon.
        for area, hr, exp_pack, exp_subs in (
            (0x11, 17, 5, [SUB_MALON_DRIVER]),
            (0x11, 19, 5, [SUB_MALON_DRIVER]),
            (0x00, 7, 0, [SUB_MILK_CART, SUB_MALON_MARKET]),
            (0x23, 12, 0, [SUB_MILK_CART, SUB_MALON_MARKET]),
        ):
            hs = self.new_harness()
            hs.put(0x10, 0x09)
            hs.put(0x8A, area)
            hs.put(TIME_HOURS, hr)
            hs.put(SIDEQUEST2, 0x01)
            hs.call_jsl(self.labels["WaywardTravel_Tick"], dbr=0x00)
            self.assertEqual([s for s, _, _, _ in self._active_wayward(hs)], exp_subs, f"${area:02X} hr {hr}")
            self.assertEqual(hs.get(WW_VRAM_PACK), exp_pack, f"${area:02X} hr {hr}")
            if area == 0x11:
                self.assertEqual(self._active_wayward(hs), [(SUB_MALON_DRIVER, 0x00, 0x0380, 0x0568)])

        # Pack 5 streams the driver sheet from its Bank $58 tail slice into Slot 1 exactly like the other packs.
        hn = self.new_harness()
        hn.put(0x10, 0x09)
        hn.put(0x8A, 0x11)
        hn.call_jsl(self.labels["WaywardNpc_EnsurePack"], a=0x05, dbr=0x05)
        self.assertEqual(hn.get(WW_VRAM_PACK), 0x05)
        for _ in range(8):
            hn.call_jsl(self.labels["WaywardNpc_NmiUpload"], mf=True, xf=False, dbr=0x00)
        self.assertEqual(hn.get(WW_VRAM_STATE), 0x01)
        self.assertTrue(all(src >> 16 == 0x58 for _, src, _ in hn.dma_transfers))
        driver_bin = (ROOT / "Data/graphics/npcs/wayward_malon_driver_yaze_4bpp.bin").read_bytes()
        self.assertEqual(bytes(hn.vram[0x5400 * 2:0x5800 * 2]), driver_bin)
        s, e = self.labels["WaywardMalonDriver_GfxStart"], self.labels["WaywardMalonDriver_GfxEnd"]
        self.assertEqual((s, e), (0x58F800, 0x590000))
        self.assertEqual(
            self.rom[lorom_pc(s):lorom_pc(e)],
            (ROOT / "Data/graphics/npcs/wayward_malon_driver.4bpp").read_bytes(),
        )

        # Drive (Link far, no rest): Long draws the previous SprFrame, then Main moves the
        # cart 6/16 px per frame toward its facing and advances the trot (A,B,A,C) from $1A.
        h = self.new_harness()
        slot = 2
        h.put(0x10, 0x09)
        h.put(0x8A, 0x11)
        h.put16(CAM_X, 0x0300)
        h.put16(CAM_Y, 0x0500)
        h.set_spr_pos(0x0390, 0x0568, slot)
        h.put(SPR_STATE + slot, 0x09)
        h.put(SPR_SUBTYPE + slot, SUB_MALON_DRIVER)
        h.call_jsl(self.labels["Sprite_WaywardVillager_Prep"], x=slot, dbr=0x00)
        self.assertEqual(h.get(0x7E0E40 + slot) & 0x1F, 7)  # 6 body + 1 hoof shadow (was 10)
        h.put(WW_VRAM_STATE, 0x01)
        h.put16(LINK_X, 0x0200)  # west of the river, far from the road leg
        h.put16(LINK_Y, 0x0568)
        h.put(SPR_MISCA + slot, 0x01)  # facing east

        def tick(t: int) -> None:
            h.put(0x1A, t)
            h.call_jsl(self.labels["Sprite_WaywardVillager_Long"], x=slot, dbr=0x00)

        frames = {
            0: [0x40, 0x42, 0x44, 0x60, 0x62, 0x64],
            1: [0x46, 0x48, 0x4A, 0x66, 0x68, 0x6A],
            2: [0x46, 0x4C, 0x4E, 0x6C, 0x6E, 0x64],
        }
        x0 = h.get_spr_pos(slot)[0]
        for t, want_frame in ((0x00, 0), (0x08, 1), (0x10, 0), (0x18, 2)):
            tick(t)
            self.assertEqual(h.get(SPR_FRAME + slot), want_frame, f"$1A={t:#04x}")
            tick(t)
            oam = h.read_oam(8)  # slot 8 must stay empty
            self.assertEqual([c for _, _, c, _, _ in oam], frames[want_frame] + [0x6C, 0x00], f"frame {want_frame}")
            self.assertEqual([p for _, _, _, p, _ in oam], [0x69] * 6 + [0x28, 0x00])
            self.assertEqual([hi for _, _, _, _, hi in oam], [0x02] * 7 + [0x00])
            sx, sy = oam[1][0], oam[3][1]
            self.assertEqual((oam[0][0], oam[2][0]), ((sx + 16) & 0xFF, (sx - 16) & 0xFF))
            self.assertEqual((oam[0][1], oam[3][1]), ((sy - 16) & 0xFF, sy))
            # Shadow (H-flip mirror): under the hooves at SX+8, SY+10; no wheel shadow (hidden by the wheel).
            self.assertEqual((oam[6][0], oam[6][1]), ((sx + 8) & 0xFF, sy + 10))
        self.assertEqual(h.get_spr_pos(slot), (x0 + 3, 0x0568))  # 8 frames x 6/16 px

        # Facing west: unflipped props, horse column left, hoof shadow at SX-8.
        h.put(SPR_MISCA + slot, 0x00)
        tick(0x08)
        tick(0x08)
        oam = h.read_oam(7)
        self.assertEqual([p for _, _, _, p, _ in oam], [0x29] * 6 + [0x28])
        sx = oam[1][0]
        self.assertEqual((oam[0][0], oam[2][0]), ((sx - 16) & 0xFF, (sx + 16) & 0xFF))
        self.assertEqual(oam[6][0], (sx - 8) & 0xFF)
        self.assertLess(h.get_spr_pos(slot)[0], x0 + 3)

        # East end: never past $03B8; H-flip back west, short rest, standing frame A.
        h.set_spr_pos(0x03B0, 0x0568, slot)
        h.put(SPR_MISCA + slot, 0x01)
        h.put(SPR_TIMERB + slot, 0x00)
        xs = []
        for i in range(64):
            tick(i & 0xFF)
            xs.append(h.get_spr_pos(slot)[0])
            if h.get(SPR_TIMERB + slot):
                break
        self.assertLessEqual(max(xs), 0x03B8)
        self.assertEqual((xs[-1], h.get(SPR_MISCA + slot), h.get(SPR_TIMERB + slot), h.get(SPR_FRAME + slot)),
                         (0x03B8, 0x00, 0x50, 0))

        # Resting: no movement, no trot whatever $1A says.
        for t in (0x08, 0x18, 0x08):
            tick(t)
            self.assertEqual((h.get_spr_pos(slot)[0], h.get(SPR_FRAME + slot)), (0x03B8, 0), f"rest $1A={t:#04x}")
        h.put(SPR_TIMERB + slot, 0x00)
        tick(0x08)
        self.assertLess(h.get_spr_pos(slot)[0] * 16 + h.get(SPR_XROUND + slot), 0x03B8 * 16 + 0x100)

        # West end = rest point by the bridge: never west of $0380 (cart tail clears the bridge).
        h.set_spr_pos(0x0388, 0x0568, slot)
        h.put(SPR_MISCA + slot, 0x00)
        xs = []
        for i in range(64):
            tick(i & 0xFF)
            xs.append(h.get_spr_pos(slot)[0])
            if h.get(SPR_TIMERB + slot):
                break
        self.assertGreaterEqual(min(xs), 0x0380)
        self.assertEqual((xs[-1], h.get(SPR_MISCA + slot), h.get(SPR_TIMERB + slot), h.get(SPR_FRAME + slot)),
                         (0x0380, 0x01, 0xFF, 0))

        # Link near (64 x 48 px): parked, standing frame A, even with no rest left.
        h.put(SPR_TIMERB + slot, 0x00)
        h.set_spr_pos(0x0390, 0x0568, slot)
        h.put16(LINK_X, 0x0370)
        h.put16(LINK_Y, 0x0580)
        for t in (0x08, 0x18):
            tick(t)
            self.assertEqual((h.get_spr_pos(slot)[0], h.get(SPR_FRAME + slot)), (0x0390, 0), f"near $1A={t:#04x}")
        # Same column but well north of the road: she drives on.
        h.put16(LINK_Y, 0x0500)
        tick(0x08)
        self.assertEqual(h.get(SPR_FRAME + slot), 1)
        self.assertGreater(h.get_spr_pos(slot)[0] * 16 + h.get(SPR_XROUND + slot), 0x0390 * 16)

        # Talk while parked = standing Malon's: milk offer ($0187) and Postman parcel delivery.
        h.set_spr_pos(0x0390, 0x0568, slot)
        h.put16(LINK_Y, 0x0580)
        h.put(QUEST_FLAGS, WQ_POST_START)
        h.talk_accept = True
        tick(0x08)
        self.assertEqual(h.msg_log[-1], 0x0187)
        self.assertEqual(h.get(QUEST_FLAGS) & WQ_POST_DELIV, WQ_POST_DELIV)
        self.assertEqual(h.get(SPR_MISCD + slot), 0x02)
        self.assertEqual((h.get_spr_pos(slot)[0], h.get(SPR_FRAME + slot)), (0x0390, 0))

    def test_18_hour_tick_never_spawns_a_villager_on_link(self) -> None:
        # OW $11 17:00 with Link on Malon's spawn point ($0380,$0568): the cart waits, and the
        # 16-frame rescan spawns it once he steps off (camera on the road).
        h = self.new_harness()
        h.put(0x10, 0x09)
        h.put(0x8A, 0x11)
        h.put(TIME_HOURS, 17)
        h.put(SIDEQUEST2, 0x01)
        h.put16(CAM_X, 0x0300)
        h.put16(LINK_X, 0x0380)
        h.put16(LINK_Y, 0x0564)

        def tick(frame: int) -> list:
            h.put(0x1A, frame)
            h.call_jsl(self.labels["WaywardTravel_Tick"], dbr=0x00)
            return self._active_wayward(h)

        self.assertEqual(tick(0), [])
        self.assertEqual(tick(16), [])            # rescan: still on the point
        h.put16(LINK_X, 0x0350)                   # 48 px west, clear
        self.assertEqual(tick(17), [])            # rescans run on 16-frame steps only
        self.assertEqual(tick(32), [(SUB_MALON_DRIVER, 0x00, 0x0380, 0x0568)])
        # The window is the body: |dx| < 12 + half-width (16 for the cart), LinkY - SprY in [-24, 7].
        for area, hr, lx, ly, exp in (
            (0x11, 17, 0x0380 - 27, 0x0568, []),                       # would stand in the cart
            (0x11, 17, 0x0380 - 28, 0x0568, [SUB_MALON_DRIVER]),       # just clear of it
            (0x11, 17, 0x0380, 0x0568 + 7, []),                        # on the wheels
            (0x11, 17, 0x0380, 0x0568 + 8, [SUB_MALON_DRIVER]),        # below them
            (0x11, 17, 0x0380, 0x0568 - 24, []),                       # cart top
            (0x11, 17, 0x0380, 0x0568 - 25, [SUB_MALON_DRIVER]),       # above it
            # Waiting at Malon's OW $23 stand (scenario walks to about $092E,$0AD6) spawns both.
            (0x23, 12, 0x092E, 0x0AD6, [SUB_MILK_CART, SUB_MALON_MARKET]),
        ):
            h2 = self.new_harness()
            h2.put(0x10, 0x09)
            h2.put(0x8A, area)
            h2.put(TIME_HOURS, hr)
            h2.put(SIDEQUEST2, 0x01)
            h2.put16(LINK_X, lx)
            h2.put16(LINK_Y, ly)
            h2.call_jsl(self.labels["WaywardTravel_Tick"], dbr=0x00)
            self.assertEqual([s for s, _, _, _ in self._active_wayward(h2)], exp, f"${area:02X} link ${lx:04X},${ly:04X}")

    def test_19_rescan_respawns_culled_villagers_when_their_spot_is_on_camera(self) -> None:
        # OW $23 15:00 (pack 1). The hour/area resync spawns the whole pack; the sprite
        # engine then culls those > $40 px off-camera in X. The 16-frame rescan brings each
        # back only once its spot is inside [-$30, $120) of the camera, never twice.
        h = self.new_harness()
        h.put(0x10, 0x09)
        h.put(0x8A, 0x23)
        h.put(TIME_HOURS, 15)
        h.put(SIDEQUEST2, 0x01)
        h.put16(LINK_X, 0x0938)
        h.put16(LINK_Y, 0x0B0B)
        h.put16(CAM_X, 0x08C0)

        def subs() -> list[int]:
            return [s for s, _, _, _ in self._active_wayward(h)]

        def tick(frame: int) -> list[int]:
            h.put(0x1A, frame)
            h.call_jsl(self.labels["WaywardTravel_Tick"], dbr=0x00)
            return subs()

        full = tick(0)
        self.assertEqual(full, [SUB_PACK_PEDDLER, SUB_POSTMAN, SUB_CARPENTER, SUB_WISE_ELDER])
        for slot in range(16):  # the engine culls the plaza three (x $06F0-$0770)
            if h.get(SPR_TYPE + slot) == SPR_ID_WAYWARD and h.get(SPR_SUBTYPE + slot) != SUB_CARPENTER:
                h.put(SPR_STATE + slot, 0x00)
        self.assertEqual(tick(16), [SUB_CARPENTER])            # plaza still off-camera
        h.put16(CAM_X, 0x0740)                                 # Link walks west: x $0710..$0860
        self.assertEqual(tick(20), [SUB_CARPENTER])            # rescans only on 16-frame steps
        self.assertEqual(tick(32), [SUB_PACK_PEDDLER, SUB_CARPENTER, SUB_WISE_ELDER])  # $06F0 < $0710
        h.put16(CAM_X, 0x0700)
        self.assertEqual(tick(48), full)
        self.assertEqual(tick(64), full)                       # no duplicates


if __name__ == "__main__":
    unittest.main()

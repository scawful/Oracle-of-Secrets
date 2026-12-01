#!/usr/bin/env python3
"""Compiled 65816 LakeSNES verification for Portal Rod & Portal Sprite.

Assembles real Items/portal_rod.asm (Bank $07/$08/$02/$2B) and
Sprites/Objects/portal_sprite.asm (Bank $31) into a synthetic LoROM image
and exercises them on LakeSNES's 65816 core.
"""
from __future__ import annotations

import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TESTS_DIR = ROOT / "Tests"
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))

from _lakesnes_cache import find_lakesnes, load_lakesnes_lib  # noqa: E402
from d4_compiled_fight_check import Cpu, Fixture  # noqa: E402

# Vanilla / external routine addresses stubbed by PortalFixture
STUB_SFX3 = 0x07802F
STUB_HALT_LINK = 0x07AE65
STUB_CHECK_NEW_Y = 0x07B073
STUB_EVAL_MAGIC = 0x07B0AB
STUB_REFUND_MAGIC = 0x07B0E9
STUB_SPAWN_DYN = 0x1DF65D
STUB_GET_TILE_ATTR = 0x06E87B
STUB_CHECK_ACTIVE = 0x068100
STUB_PREP_OAM_COORD = 0x06E416
STUB_OAM_ALLOC_DEFER = 0x06F864
STUB_OAM_REGION_A = 0x0DBA80
STUB_OAM_REGION_B = 0x0DBA84
STUB_OAM_REGION_C = 0x0DBA88
STUB_LINK_HITBOX = 0x068120
STUB_SPR_HITBOX = 0x0683EA
STUB_CHECK_OVERLAP = 0x0683E6
STUB_CACHE_CAMERA = 0x01FF28
STUB_SFX2_PAN = 0x0DBB7C
STUB_SFX3_PAN = 0x0DBB8A
STUB_SPARKLE_GARNISH = 0x058008
STUB_POOF_GARNISH = 0x05AB9C

# Vanilla JumpTableLocal ($008781) 24 real bytes from oos168.sfc
JUMPTABLE_LOCAL_BYTES = bytes.fromhex(
    "84037a8400c23029ff000aa8688501c8b7008500e230a403dc0000"
)


def _snes_to_pc(addr: int) -> int:
    return ((addr >> 16) & 0x7F) * 0x8000 + (addr & 0x7FFF)


def _assemble(folder: Path) -> tuple[bytes, dict[str, int]]:
    folder.mkdir(parents=True, exist_ok=True)
    image = bytearray(b"\xFF" * 0x400000)
    image[0x000781:0x000781 + len(JUMPTABLE_LOCAL_BYTES)] = JUMPTABLE_LOCAL_BYTES

    rom_path = folder / "portal_fixture.sfc"
    rom_path.write_bytes(image)

    asm_path = folder / "portal_fixture.asm"
    asm_path.write_text(f"""lorom
!LOG_ITEMS = 0
!LOG_SPRITES = 0
macro log_end(name, flag)
endmacro

; Vanilla / Core equates matching Items/portal_rod.asm & Sprites/Objects/portal_sprite.asm
ANC0YL          = $0BFA
ANC0XL          = $0C04
ANC0YH          = $0C0E
ANC0XH          = $0C18
SprY            = $0D00
SprX            = $0D10
SprYH           = $0D20
SprXH           = $0D30
SprYSpeed       = $0D40
SprXSpeed       = $0D50
SprYRound       = $0D60
SprXRound       = $0D70
SprAction       = $0D80
SprFrame        = $0D90
SprMiscA        = $0DA0
SprMiscB        = $0DB0
SprGfx          = $0DC0
SprState        = $0DD0
SprMiscC        = $0DE0
SprTimerA       = $0DF0
SprTimerB       = $0E00
SprTimerC       = $0E10
SprType         = $0E20
SprSubtype      = $0E30
SprNbrOAM       = $0E40
SprHealth       = $0E50
SprGfxProps     = $0E60
SprDeath        = $0E80
SprMiscD        = $0E90
SprMiscE        = $0EB0
SprMiscF        = $0EC0
SprMiscG        = $0ED0
SprTimerD       = $0EE0
SprTimerE       = $0EF0
SprPause        = $0F00
SprFloor        = $0F20
SprHitbox       = $0F60
SprHeight       = $0F70
SprTimerF       = $0F80
SprFreeze       = $0FC1
SprBulletproof  = $0BA0
SprTileDie      = $0B6B
SprDefl         = $0CAA

NewMainSprFunction     = $068000
NewSprPrepFunction     = $068004
NewSprRoutinesLong     = $308000
NewSprPrepRoutinesLong = $308300

SavedWorld             = $7EF3CA
ItemBindingButton      = $7E02B6
BombchuSlot            = $7E07F1
BombchuDirection       = $7E07F2
BombchuFloor           = $7E07F7
BombchuFollowing       = $7E07FD

Link_CheckNewY_ButtonPress       = ${STUB_CHECK_NEW_Y:06X}
LinkItem_EvaluateMagicCost       = ${STUB_EVAL_MAGIC:06X}
Refund_Magic                     = ${STUB_REFUND_MAGIC:06X}
Sprite_SpawnDynamically          = ${STUB_SPAWN_DYN:06X}
Sprite_GetTileAttr               = ${STUB_GET_TILE_ATTR:06X}
Sprite_CheckActive               = ${STUB_CHECK_ACTIVE:06X}
Sprite_PrepOamCoord              = ${STUB_PREP_OAM_COORD:06X}
Sprite_OAM_AllocateDeferToPlayer = ${STUB_OAM_ALLOC_DEFER:06X}
Link_SetupHitBox                 = ${STUB_LINK_HITBOX:06X}
CheckIfHitBoxesOverlap           = ${STUB_CHECK_OVERLAP:06X}
JumpTableLocal                   = $008781
Sound_SetSfx2PanLong             = ${STUB_SFX2_PAN:06X}
Sound_SetSfx3PanLong             = ${STUB_SFX3_PAN:06X}
SpriteSFX_QueueSFX2WithPan       = ${STUB_SFX2_PAN:06X}
SpriteSFX_QueueSFX3WithPan       = ${STUB_SFX3_PAN:06X}
Sprite_SpawnSparkleGarnish       = ${STUB_SPARKLE_GARNISH:06X}
Sprite_SpawnPoofGarnish          = ${STUB_POOF_GARNISH:06X}

incsrc "Core/sprite_macros.asm"
incsrc "Sprites/sprite_registry_ids.asm"

org ${STUB_SFX3:06X}
  RTS
org ${STUB_HALT_LINK:06X}
  RTS
org $02BB90
  RTS
org $02F273
  RTS

org ${STUB_CHECK_NEW_Y:06X}
  RTS
org ${STUB_EVAL_MAGIC:06X}
  RTS
org ${STUB_REFUND_MAGIC:06X}
  RTL
org ${STUB_SPAWN_DYN:06X}
  RTL
org ${STUB_GET_TILE_ATTR:06X}
  RTL
org ${STUB_CHECK_ACTIVE:06X}
  RTL
org ${STUB_PREP_OAM_COORD:06X}
  RTL
org ${STUB_OAM_ALLOC_DEFER:06X}
  RTL
org ${STUB_OAM_REGION_A:06X}
  RTL
org ${STUB_OAM_REGION_B:06X}
  RTL
org ${STUB_OAM_REGION_C:06X}
  RTL
org ${STUB_LINK_HITBOX:06X}
  RTL
org ${STUB_SPR_HITBOX:06X}
  RTL
org ${STUB_CHECK_OVERLAP:06X}
  RTL
org ${STUB_CACHE_CAMERA:06X}
  RTL
org ${STUB_SFX2_PAN:06X}
  RTL
org ${STUB_SFX3_PAN:06X}
  RTL
org ${STUB_SPARKLE_GARNISH:06X}
  RTL
org ${STUB_POOF_GARNISH:06X}
  RTL

; Assemble Sprites/Objects/portal_sprite.asm in Bank $31
org $318000
PortalSprite_Start:
incsrc "Sprites/Objects/portal_sprite.asm"
PortalSprite_End:
print "PortalSprite_Bytes=", dec(PortalSprite_End-PortalSprite_Start)

; Assemble Items/portal_rod.asm with Bank $2B freespace cursor pushed
org $2B8000
pushpc
incsrc "Items/portal_rod.asm"
PortalRod_Bank2B_End:
print "PortalRod_Bank2B_Bytes=", dec(PortalRod_Bank2B_End-$2B8000)
""")

    sym_path = folder / "portal_fixture.sym"
    asar = shutil.which("asar") or str(ROOT.parent / "z3dk/build/src/z3asm/bin/z3asm")
    res = subprocess.run(
        [
            asar,
            "--no-title-check",
            "--fix-checksum=off",
            "--symbols=wla",
            f"--symbols-path={sym_path}",
            f"-I{ROOT}",
            str(asm_path),
            str(rom_path),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        errors="replace",
    )
    assert res.returncode == 0, f"asar failed:\n{res.stdout}\n{res.stderr}"
    labels: dict[str, int] = {}
    for line in sym_path.read_text().splitlines():
        if ":" in line and " " in line:
            addr_s, name = line.strip().split(" ", 1)
            if ":" in addr_s:
                b, o = addr_s.split(":", 1)
                try:
                    labels[name.strip()] = (int(b, 16) << 16) | int(o, 16)
                except ValueError:
                    pass
    return rom_path.read_bytes(), labels


class PortalRodFixture(Fixture):
    def __init__(self, lib, rom: bytes, labels: dict[str, int]):
        super().__init__(lib, rom, labels)
        self.stubs = {
            STUB_SFX3: "sfx3_local",
            STUB_HALT_LINK: "halt_link",
            STUB_CHECK_NEW_Y: "check_new_y",
            STUB_EVAL_MAGIC: "eval_magic",
            STUB_REFUND_MAGIC: "refund_magic",
            STUB_SPAWN_DYN: "spawn_dyn",
            STUB_GET_TILE_ATTR: "get_tile_attr",
            STUB_CHECK_ACTIVE: "check_active",
            STUB_PREP_OAM_COORD: "prep_oam",
            STUB_OAM_ALLOC_DEFER: "oam_alloc",
            STUB_OAM_REGION_A: "oam_a",
            STUB_OAM_REGION_B: "oam_b",
            STUB_OAM_REGION_C: "oam_c",
            STUB_LINK_HITBOX: "link_hitbox",
            STUB_SPR_HITBOX: "spr_hitbox",
            STUB_CHECK_OVERLAP: "check_overlap",
            STUB_CACHE_CAMERA: "cache_camera",
            STUB_SFX2_PAN: "sfx2_pan",
            STUB_SFX3_PAN: "sfx3_pan",
            STUB_SPARKLE_GARNISH: "sparkle_garnish",
            STUB_POOF_GARNISH: "poof_garnish",
        }
        self.tile_fn = lambda floor, tx, ty: 0x00
        self.new_y_pressed = False
        self.magic_cost = 0x10
        self.overlap_hit = False
        self.oam_allocs: list[tuple[str, int]] = []
        self.oam_records: list[tuple[str, int, int, int]] = []
        self._oam_off = 0x0040
        self._oam_a_off = 0x0180
        self._oam_b_off = 0x01C0
        self._oam_c_off = 0x0000
        self.vram = bytearray(0x10000)
        self.dma_transfers: list[tuple[int, int, int]] = []
        self._hw_regs = {0x2116: 0, 0x2117: 0, 0x4302: 0, 0x4303: 0, 0x4304: 0, 0x4305: 0, 0x4306: 0}
        self.sfx_events: list[tuple[str, int]] = []
        self.cache_camera_calls = 0
        self.cpu.db = 0x07

    _JSR_STUBS = frozenset((STUB_SFX3, STUB_HALT_LINK, STUB_CHECK_NEW_Y, STUB_EVAL_MAGIC))

    def read(self, a: int) -> int:
        if (a >> 16) in (0x00, 0x80) and (a & 0xFFFF) in self._hw_regs:
            return self._hw_regs[a & 0xFFFF]
        if a in self._JSR_STUBS:
            return 0x60  # Bank $07 local JSR stubs return RTS, not Fixture's 0x6B RTL.
        return super().read(a)

    def write(self, a: int, v: int):
        bank = a >> 16
        lo = a & 0xFFFF
        if bank < 0x40 and lo in self._hw_regs:
            self._hw_regs[lo] = v & 0xFF
            return
        if bank < 0x40 and lo == 0x420B and (v & 0x01):
            vram_w = self._hw_regs[0x2116] | (self._hw_regs[0x2117] << 8)
            src = (
                (self._hw_regs[0x4304] << 16)
                | (self._hw_regs[0x4303] << 8)
                | self._hw_regs[0x4302]
            )
            size = self._hw_regs[0x4305] | (self._hw_regs[0x4306] << 8)
            for i in range(size):
                self.vram[(vram_w * 2 + i) & 0xFFFF] = self.read(src + i)
            self.dma_transfers.append((vram_w, src, size))
            return
        super().write(a, v)

    def reset_oam(self):
        self.oam_allocs.clear()
        self.oam_records.clear()
        self._oam_off = 0x0040
        self._oam_a_off = 0x0180
        self._oam_b_off = 0x01C0
        self._oam_c_off = 0x0000

    def read_oam(self, region: str | None = None) -> list[tuple[str, int, int, int, int, int]]:
        out = []
        for reg, size, lo, hi in self.oam_records:
            if region is not None and reg != region:
                continue
            for i in range(size // 4):
                out.append((
                    reg,
                    self.get(lo + i * 4),
                    self.get(lo + i * 4 + 1),
                    self.get(lo + i * 4 + 2),
                    self.get(lo + i * 4 + 3),
                    self.get(hi + i),
                ))
        return out

    def word16(self, addr: int) -> int:
        return self.get(addr) | (self.get(addr + 1) << 8)

    def set_word(self, addr: int, val: int):
        self.put(addr, val & 0xFF)
        self.put(addr + 1, (val >> 8) & 0xFF)

    def _s16(self, val: int) -> int:
        val &= 0xFFFF
        return val - 0x10000 if val >= 0x8000 else val

    def stub(self, name: str):
        x = self.cpu.x & 0xFF
        if name == "sfx3_local":
            self.sfx_events.append(("sfx3_local", self.cpu.a & 0xFF))
        elif name == "sfx2_pan":
            self.sfx_events.append(("sfx2_pan", self.cpu.a & 0xFF))
        elif name == "sfx3_pan":
            self.sfx_events.append(("sfx3_pan", self.cpu.a & 0xFF))
        elif name == "halt_link":
            self.put(0x3A, self.get(0x3A) | 0x40)
        elif name == "check_new_y":
            self.cpu.c = self.new_y_pressed
        elif name == "eval_magic":
            mp = self.get(0x7EF36E)
            if mp >= self.magic_cost:
                self.put(0x7EF36E, mp - self.magic_cost)
                self.cpu.c = True
            else:
                self.cpu.c = False
        elif name == "refund_magic":
            mp = self.get(0x7EF36E)
            self.put(0x7EF36E, mp + self.magic_cost)
            self.put(0x00, 0xEE)
        elif name == "spawn_dyn":
            spr_type = self.cpu.a & 0xFF
            slot = next((s for s in range(15, -1, -1) if self.get(0x0DD0 + s) == 0), -1)
            if slot < 0:
                self.cpu.y = 0xFF
                self.acc(0xFF)
            else:
                self.put(0x0DD0 + slot, 9)
                self.put(0x0E20 + slot, spr_type)
                self.put(0x0E30 + slot, 0)
                self.put(0x0D80 + slot, 0)
                self.put(0x0CAA + slot, 0x40)
                self.put(0x0BA0 + slot, 0x00)
                self.put(0x0E40 + slot, self.rom[_snes_to_pc(0x0DB080 + spr_type)])
                self.put(0x0F20 + slot, self.get(0x0F20 + x))
                self.cpu.y = slot
                self.acc(slot)
        elif name == "get_tile_attr":
            floor = self.cpu.a & 0xFF
            y = self.word16(0x00)
            x_coord = self.word16(0x02)
            attr = self.tile_fn(floor, x_coord >> 3, y >> 3) & 0xFF
            self.put(0x0FA5, attr)
            # Vanilla Sprite_GetTileAttr clobbers $00-$07
            for scratch in range(8):
                self.put(scratch, 0xAA)
        elif name == "check_active":
            active = (
                self.get(0x0DD0 + x) == 9
                and self.get(0x0FC1) == 0
                and self.get(0x11) == 0
                and ((self.get(0x0CAA + x) & 0x80) != 0 or self.get(0x0F00 + x) == 0)
            )
            self.cpu.c = active
        elif name == "prep_oam":
            spr_x = self.get(0x0D10 + x) | (self.get(0x0D30 + x) << 8)
            spr_y = self.get(0x0D00 + x) | (self.get(0x0D20 + x) << 8)
            sx = (spr_x - self.word16(0xE2)) & 0xFFFF
            sy = (spr_y - self.word16(0xE8)) & 0xFFFF
            self.set_word(0x00, sx)
            self.set_word(0x02, sy)
            sxs = self._s16(sx)
            sys_ = self._s16(sy)
            self.cpu.c = not (-64 <= sxs < 320 and -64 <= sys_ < 288)
        elif name == "oam_alloc":
            tiles = (self.get(0x0E40 + x) & 0x1F) + 1
            size = tiles * 4
            self.oam_allocs.append(("defer", size))
            off = self._oam_off
            self._oam_off = 0x0040 + ((off - 0x0040 + size) % 0x0180)
            lo, hi = 0x0800 + off, 0x0A20 + (off >> 2)
            # Seed non-zero OAM bytes to verify open-portal hides unused slot 1 cleanly
            for i in range(size):
                self.put(lo + i, 0x55)
            for i in range(tiles):
                self.put(hi + i, 0x03)
            self.set_word(0x90, lo)
            self.set_word(0x92, hi)
            self.put(0x0E, size)
            self.put(0x0F, 0)
            self.cpu.y = lo & 0xFF
            self.oam_records.append(("defer", size, lo, hi))
        elif name == "oam_a":
            size = self.cpu.a & 0xFF
            self.oam_allocs.append(("A", size))
            off = self._oam_a_off
            self._oam_a_off = 0x0180 + ((off - 0x0180 + size) & 0x003F)
            lo, hi = 0x0800 + off, 0x0A20 + (off >> 2)
            self.set_word(0x90, lo)
            self.set_word(0x92, hi)
            self.put(0x0E, size)
            self.put(0x0F, 0)
            self.cpu.y = lo & 0xFF
            self.oam_records.append(("A", size, lo, hi))
        elif name == "oam_b":
            size = self.cpu.a & 0xFF
            self.oam_allocs.append(("B", size))
            off = self._oam_b_off
            self._oam_b_off = 0x01C0 + ((off - 0x01C0 + size) & 0x003F)
            lo, hi = 0x0800 + off, 0x0A20 + (off >> 2)
            self.set_word(0x90, lo)
            self.set_word(0x92, hi)
            self.put(0x0E, size)
            self.put(0x0F, 0)
            self.cpu.y = lo & 0xFF
            self.oam_records.append(("B", size, lo, hi))
        elif name == "oam_c":
            size = self.cpu.a & 0xFF
            self.oam_allocs.append(("C", size))
            off = self._oam_c_off
            self._oam_c_off = (off + size) & 0x003F
            lo, hi = 0x0800 + off, 0x0A20 + (off >> 2)
            self.set_word(0x90, lo)
            self.set_word(0x92, hi)
            self.put(0x0E, size)
            self.put(0x0F, 0)
            self.cpu.y = lo & 0xFF
            self.oam_records.append(("C", size, lo, hi))
        elif name == "check_overlap":
            self.cpu.c = self.overlap_hit
        elif name == "cache_camera":
            self.cache_camera_calls += 1

    def run_call(self, label: str, *, a: int = 0, x: int = 0, y: int = 0,
                 db: int = 0x07, long_call: bool = True, limit: int = 60000):
        c = self.cpu
        c.mf = True
        c.xf = True
        c.a = a & 0xFF
        c.x = x & 0xFF
        c.y = y & 0xFF
        c.db = db
        c.dp = 0
        entry = self.addr(label)
        assert entry is not None, f"Missing label {label}"
        c.k, c.pc = entry >> 16, entry & 0xFFFF
        sp = c.sp
        if long_call:
            self.put(sp, entry >> 16)
            self.put(sp - 1, 0x6F)
            self.put(sp - 2, 0xFF)
            c.sp -= 3
        else:
            self.put(sp, 0x6F)
            self.put(sp - 1, 0xFF)
            c.sp -= 2
        sentinel = (entry & 0xFF0000) | 0x7000
        for _ in range(limit):
            pc = (c.k << 16) | c.pc
            if pc == sentinel:
                assert c.sp == sp, f"{label}: stack imbalance {c.sp:#x} != {sp:#x}"
                assert c.mf and c.xf, f"{label}: M/X width leaked"
                assert not self.bad_writes, f"{label}: bad writes {self.bad_writes}"
                return c.a & 0xFF, c.c, c.z
            if pc in self.stubs:
                self.stub(self.stubs[pc])
            self.lib.cpu_runOpcode(self.p)
        raise AssertionError(f"{label}: exceeded {limit} opcodes at ${c.k:02X}{c.pc:04X}")

    def setup_context(self, *, x: int = 0x0120, y: int = 0x0120, facing: int = 6,
                      indoors: int = 1, floor: int = 0, mp: int = 0x80):
        self.put(0x10, 0x07 if indoors else 0x09)
        self.put(0x11, 0x00)
        self.put(0x1B, indoors)
        self.put(0xEE, floor)
        self.put(0x2F, facing)
        self.set_word(0x22, x)
        self.set_word(0x20, y)
        self.set_word(0xE2, max(0, x - 0x60))
        self.set_word(0xE8, max(0, y - 0x60))
        self.set_word(0x0600, 0x0000)
        self.set_word(0x0602, 0x0400)
        self.set_word(0x0604, 0x0000)
        self.set_word(0x0606, 0x0400)
        self.set_word(0x0608, 0x0000)
        self.set_word(0x060C, 0x0400)
        self.set_word(0x0618, 0x0070)
        self.set_word(0x061C, 0x0078)
        self.put(0x0632, 0xFF)
        self.put(0x0633, 0xFF)
        self.put(0x06FE, 0x00)
        self.put(0x0FA6, 0x00)
        self.put(0x7ECF50, 0x00)
        self.put(0x7ECF51, 0xFF)
        self.put(0x7ECF57, 0xFF)
        for addr in range(0x7ECF90, 0x7ECFBE):
            self.put(addr, 0x00)
        self.put(0x7ECF9D, 0xFF)
        self.put(0x7ECF9E, 0xFF)
        self.put(0x7ECF9F, indoors ^ ((0x00 if indoors else 0x00) ^ 0))
        self.put(0x7EF3CA, 0x00)
        self.put(0x7EF36E, mp)
        self.dma_transfers.clear()

    def place_portal(self, slot: int, *, subtype: int, x: int, y: int,
                     cast_dir: int = 3, floor: int = 0, state: int = 9,
                     action: int | None = None, timer_d: int = 0):
        self.put(0x0DD0 + slot, state)
        self.put(0x0E20 + slot, 0x03)
        self.put(0x0E30 + slot, subtype)
        if action is None:
            action = 2 if subtype == 1 else 1
        self.put(0x0D80 + slot, action)
        self.put(0x0D90 + slot, 0 if subtype == 2 else 2)
        self.put(0x0E40 + slot, self.rom[_snes_to_pc(0x0DB083)])
        self.put(0x0D10 + slot, x & 0xFF)
        self.put(0x0D30 + slot, (x >> 8) & 0xFF)
        self.put(0x0D00 + slot, y & 0xFF)
        self.put(0x0D20 + slot, (y >> 8) & 0xFF)
        self.put(0x0DE0 + slot, cast_dir)
        self.put(0x0F20 + slot, floor)
        self.put(0x0EE0 + slot, timer_d)
        self.put(0x0BA0 + slot, 0xFF)
        self.put(0x0CAA + slot, 0xC0)


class TestPortalRod(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="oos-portal-cpu-")
        cls.lib = load_lakesnes_lib(lakesnes=find_lakesnes(), root=ROOT, cpu_cls=Cpu)
        assert cls.lib is not None
        cls.rom, cls.labels = _assemble(Path(cls.tmp.name))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def make_fx(self) -> PortalRodFixture:
        fx = PortalRodFixture(self.lib, self.rom, self.labels)
        self.addCleanup(fx.close)
        return fx

    def test_rom_entry_and_bank_placement_contracts(self):
        # LinkItem_PortalRod, Bank $66 V2 + core slices, and Sprite_Portal !NbrTiles contracts
        self.assertEqual(self.rom[_snes_to_pc(0x0DB083)] & 0x1F, 1, "Portal !NbrTiles must allocate 2 OAM slots")
        self.assertEqual(self.labels["PortalRod_V2Bank66Start"], 0x66D000)
        self.assertLessEqual(self.labels["PortalRod_V2Bank66End"], 0x66F000)
        self.assertGreaterEqual(self.labels["PortalRod_Bank66Start"], 0x66F000)
        self.assertLessEqual(self.labels["PortalRod_Bank66End"], 0x670000)
        for sym in (
            "PortalRod_BeginAim_Long",
            "PortalRod_TickAim_Long",
            "PortalRod_LinkPoseOamHook",
            "PortalRod_NmiUpload",
            "Portal_CheckPairWindowXY_Long",
            "Portal_IsSlot09Free_Long",
            "Portal_TickTravelers_Long",
            "Portal_CheckBeetleWarp_Long",
            "Portal_ResolveExitPos_Long",
            "Portal_IsSafeFloor_Long",
            "Portal_IsPassableLead_Long",
            "Ancilla_HandlePortalCollision",
            "Portal_OffsetCandidate16",
            "Portal_ResolveExitPos",
            "Portal_PrepareWarp_Long",
            "PortalShot_Draw_Long",
            "Portal_DrawWarpBurst_Long",
        ):
            self.assertEqual(self.labels[sym] >> 16, 0x66, f"{sym} must live in Bank $66")

        self.assertEqual(self.labels["LinkItem_PortalRod"], 0x07A512)
        self.assertEqual(self.rom[_snes_to_pc(0x07A512)], 0x24, "LinkItem_PortalRod must begin with BIT $3A")

    def test_link_item_portal_rod_sets_rodtype_without_vanilla_0301_bit0(self):
        fx = self.make_fx()
        fx.setup_context(x=0x0140, y=0x0130, facing=6, indoors=0, floor=0, mp=0x80)
        fx.put(0x3A, 0x00)
        fx.put(0x6C, 0x00)
        fx.put(0x0307, 0x00)
        fx.put(0xF0, 0x00)  # instant release -> Quick Tap fires on press call
        fx.new_y_pressed = True

        # 1. Blue quick tap ($0FA6=1): $0307 = 2, vanilla $0301 bit 0 stays clear
        fx.run_call("LinkItem_PortalRod", db=0x07, long_call=False)
        self.assertEqual(fx.get(0x0FA6), 1)
        self.assertEqual(fx.get(0x0307), 2)
        self.assertEqual(fx.get(0x0301) & 0x01, 0)
        self.assertEqual(fx.get(0x7ECF90), 2)  # follow-through state
        self.assertEqual(fx.get(0x7ECFA0), 15)  # 30px quick tap target dist (2-px units)

        # Held follow-through frame keeps $0307 = 2 and suppresses $0301 bit 0 until cast timer finishes
        fx.new_y_pressed = False
        for _ in range(9):
            fx.run_call("LinkItem_PortalRod", db=0x07, long_call=False)
            self.assertEqual(fx.get(0x0307), 2)
            self.assertEqual(fx.get(0x0301) & 0x01, 0)
            self.assertEqual(fx.get(0x3A) & 0x40, 0x40)
        # 10th follow-through tick completes and clears $3A bit 6 & Portal_AimState
        fx.run_call("LinkItem_PortalRod", db=0x07, long_call=False)
        self.assertEqual(fx.get(0x7ECF90), 0)
        self.assertEqual(fx.get(0x3A) & 0x40, 0)

        # 2. Second quick tap toggles Orange ($0FA6=0): $0307 = 1, $0301 bit 0 stays clear
        fx.new_y_pressed = True
        fx.run_call("LinkItem_PortalRod", db=0x07, long_call=False)
        self.assertEqual(fx.get(0x0FA6), 0)
        self.assertEqual(fx.get(0x0307), 1)
        self.assertEqual(fx.get(0x0301) & 0x01, 0)

    def test_fire_portal_color_alternation_and_full_slot_refund(self):
        fx = self.make_fx()
        fx.setup_context(x=0x0140, y=0x0130, facing=6, indoors=1, floor=1, mp=0x70)
        fx.put(0x0FA6, 1)  # stale selector should reset when pair is empty
        fx.run_call("LinkItem_FirePortal", x=5, db=0x07, long_call=True)
        self.assertEqual(fx.get(0x0FA6), 1, "Empty pair must start with Blue (1)")
        self.assertEqual(fx.get(0x0DD0 + 15), 9)
        self.assertEqual(fx.get(0x0D80 + 15), 7, "Bolt begins in action 7")
        self.assertEqual(fx.get(0x0F20 + 15), 1, "Bolt inherits Link's floor")
        self.assertEqual(fx.get(0x0BA0 + 15), 0xFF, "Bolt/portal sets bulletproof")
        self.assertTrue(fx.get(0x0CAA + 15) & 0x80, "Bolt/portal persists off-camera")
        self.assertEqual(fx.get(0x0DE0 + 15), 3, "Facing right (6) -> direction 3")

        fx.run_call("LinkItem_FirePortal", x=5, db=0x07, long_call=True)
        self.assertEqual(fx.get(0x0FA6), 0, "Bolt in flight holds turn -> toggles to Orange")
        self.assertEqual(fx.get(0x0DD0 + 14), 9)

        for slot in range(14):
            fx.put(0x0DD0 + slot, 9)
            fx.put(0x0E20 + slot, 0x05)
        mp_before = fx.get(0x7EF36E)
        fx.run_call("LinkItem_FirePortal", x=5, db=0x07, long_call=True)
        self.assertEqual(fx.get(0x7EF36E), mp_before + fx.magic_cost)
        self.assertEqual(fx.get(0x0FA6), 0)

    def test_tile_safety_matrix_overworld_and_underworld(self):
        fx = self.make_fx()
        ow_safe = (0x00, 0x09, 0x40, 0x48, 0x4A)
        ow_unsafe = (0x01, 0x08, 0x0D, 0x0E, 0x0F, 0x20, 0x23, 0x3B, 0x44, 0x68, 0x6B, 0x6F, 0xB0, 0xBD, 0xDE)
        uw_safe = (0x00, 0x09, 0x0E, 0x0F, 0x23, 0x24, 0x25, 0x3B, 0x40, 0x48, 0x4A)
        uw_unsafe = (0x01, 0x08, 0x0C, 0x0D, 0x20, 0x44, 0x4B, 0x68, 0xB0, 0xB7, 0xBD, 0xDE)
        fly_hazards = (0x08, 0x0D, 0x20, 0x44, 0xDE, *range(0xB0, 0xBE))

        for indoors, safe_set, unsafe_set in ((0, ow_safe, ow_unsafe), (1, uw_safe, uw_unsafe)):
            fx.put(0x1B, indoors)
            for attr in safe_set:
                a_out, carry, _ = fx.run_call("Portal_IsSafeFloor_Long", a=attr, x=7, y=9, db=0x31, long_call=True)
                self.assertTrue(carry, f"attr {attr:#04x} should be safe for indoors={indoors}")
                self.assertEqual((a_out, fx.cpu.x, fx.cpu.y, fx.cpu.db), (attr, 7, 9, 0x31))
                _, p_carry, _ = fx.run_call("Portal_IsPassableLead_Long", a=attr, x=7, y=9, db=0x2B, long_call=True)
                self.assertTrue(p_carry, f"safe attr {attr:#04x} must also be passable lead")
            for attr in unsafe_set:
                a_out, carry, _ = fx.run_call("Portal_IsSafeFloor_Long", a=attr, x=7, y=9, db=0x31, long_call=True)
                self.assertFalse(carry, f"attr {attr:#04x} must NOT be safe landing for indoors={indoors}")
                self.assertEqual((a_out, fx.cpu.x, fx.cpu.y, fx.cpu.db), (attr, 7, 9, 0x31))

        fx.put(0x1B, 1)
        for attr in fly_hazards:
            _, p_carry, _ = fx.run_call("Portal_IsPassableLead_Long", a=attr, x=3, y=4, db=0x2B, long_call=True)
            self.assertTrue(p_carry, f"fly-over hazard {attr:#04x} must be passable in flight")
        for blocked in (0x01, 0x0C, 0x4B, 0x68, 0x6F):
            _, p_carry, _ = fx.run_call("Portal_IsPassableLead_Long", a=blocked, x=3, y=4, db=0x2B, long_call=True)
            self.assertFalse(p_carry, f"solid/current/warp tile {blocked:#04x} must stop bolt")

    def test_grass_and_walkable_tile_flight_landing_and_reject_parity(self):
        # Overworld grass ($40), shallow water ($09), walkable ($4A)
        for attr in (0x40, 0x09, 0x4A):
            with self.subTest(ow_attr=hex(attr)):
                fx = self.make_fx()
                fx.setup_context(x=0x0120, y=0x0120, facing=6, indoors=0, floor=0, mp=0x70)
                fx.tile_fn = lambda f, tx, ty, a=attr: a
                fx.put(0x012E, 0x00)
                fx.run_call("LinkItem_FirePortal", x=5, db=0x07, long_call=True)
                slot = fx.cpu.y & 0xFF
                landed = False
                for _ in range(40):
                    _, carry, _ = fx.run_call("PortalShot_Fly", x=slot, db=0x2B, long_call=True)
                    if carry:
                        landed = True
                        break
                self.assertTrue(landed, f"OW bolt over {attr:#04x} must land cleanly")
                self.assertEqual(fx.get(0x012E), 0x00, "Must not play error beep")
                fx.run_call("StateHandler", x=slot, db=0x31, long_call=False)
                self.assertEqual(fx.get(0x0DD0 + slot), 9, f"RejectOnTileCollision must keep {attr:#04x}")
                self.assertEqual(fx.get(0x0D80 + slot), 1, "Accepted blue portal enters Action 1")

        # Underworld bolt flies over hot floor ($DE) / track ($B2) and lands on $0E ice, not hazard
        fx = self.make_fx()
        fx.setup_context(x=0x0100, y=0x0100, facing=6, indoors=1, floor=0, mp=0x70)
        fx.tile_fn = lambda f, tx, ty: 0xDE if 34 <= tx <= 37 else (0x01 if tx >= 43 else 0x0E)
        fx.run_call("LinkItem_FirePortal", x=5, db=0x07, long_call=True)
        slot = fx.cpu.y & 0xFF
        landed = False
        for _ in range(40):
            _, carry, _ = fx.run_call("PortalShot_Fly", x=slot, db=0x2B, long_call=True)
            if carry:
                landed = True
                break
        self.assertTrue(landed, "UW bolt over $DE hot floor must land on $0E ice")
        land_x = fx.get(0x0D10 + slot) | (fx.get(0x0D30 + slot) << 8)
        self.assertGreater(land_x, 37 * 8 + 7, "Landing must be past hot floor")
        fx.run_call("StateHandler", x=slot, db=0x31, long_call=False)
        self.assertEqual(fx.get(0x0DD0 + slot), 9, "UW $0E ice portal accepted")

        # Direct RejectOnTileCollision reject check on $01 / $DE
        for bad in (0x01, 0x08, 0x20, 0xDE):
            fx.setup_context(x=0x0120, y=0x0120, indoors=1)
            fx.place_portal(4, subtype=0, x=0x0140, y=0x0120, action=0)
            fx.tile_fn = lambda f, tx, ty, b=bad: b
            fx.put(0x012E, 0x00)
            fx.run_call("RejectOnTileCollision", x=4, db=0x31, long_call=False)
            self.assertEqual(fx.get(0x0DD0 + 4), 0, f"RejectOnTileCollision must reject {bad:#04x}")
            self.assertEqual(fx.get(0x012E), 0x3C)

    def test_portal_shot_fly_crosses_pit_water_and_lands_on_floor(self):
        fx = self.make_fx()
        fx.setup_context(x=0x0100, y=0x0100, facing=6, indoors=1, floor=0, mp=0x60)

        def pit_bridge(floor, tx, ty):
            if tx >= 42:
                return 0x01
            if 34 <= tx <= 37:
                return 0x20
            return 0x00

        fx.tile_fn = pit_bridge
        fx.run_call("LinkItem_FirePortal", x=5, db=0x07, long_call=True)
        slot = 15
        landed = False
        for _ in range(40):
            _, carry, _ = fx.run_call("PortalShot_Fly", x=slot, db=0x2B, long_call=True)
            if carry:
                landed = True
                break
        self.assertTrue(landed)
        land_x = fx.get(0x0D10 + slot) | (fx.get(0x0D30 + slot) << 8)
        self.assertGreater(land_x, 303)
        self.assertLessEqual(land_x + 14, 42 * 8 - 1)

    def test_portal_shot_fizzle_refunds_magic_and_restores_selector(self):
        fx = self.make_fx()
        fx.setup_context(x=0x0100, y=0x0100, facing=6, indoors=1, floor=0, mp=0x60)
        fx.tile_fn = lambda floor, tx, ty: 0x20
        fx.run_call("LinkItem_FirePortal", x=5, db=0x07, long_call=True)
        slot = 15
        for _ in range(40):
            _, carry, _ = fx.run_call("PortalShot_Fly", x=slot, db=0x2B, long_call=True)
            self.assertFalse(carry)
            if fx.get(0x0DD0 + slot) == 0:
                break
        self.assertEqual(fx.get(0x0DD0 + slot), 0)
        self.assertEqual(fx.get(0x012E), 0x3C)
        self.assertEqual(fx.get(0x7EF36E), 0x60 + fx.magic_cost)

    def test_directional_and_wallsafe_exit_placement(self):
        # 1. Opposite cast side (SprMiscC ^ 1) * 16px when open
        expected_deltas = {
            0: (0, +16),   # cast Up -> open side is Down
            1: (0, -16),   # cast Down -> open side is Up
            2: (+16, 0),   # cast Left -> open side is Right
            3: (-16, 0),   # cast Right -> open side is Left
        }
        for cast_dir, (dx, dy) in expected_deltas.items():
            with self.subTest(cast_dir=cast_dir):
                fx = self.make_fx()
                fx.setup_context(x=0x0140, y=0x0140, facing=6, indoors=0)
                fx.tile_fn = lambda f, tx, ty: 0x40  # grass
                fx.place_portal(2, subtype=1, x=0x0120, y=0x0120, cast_dir=3)
                fx.place_portal(3, subtype=2, x=0x0160, y=0x0160, cast_dir=cast_dir)
                fx.run_call("Portal_ResolveExitPos", x=2, y=3, db=0x31, long_call=False)
                ex = fx.get(0x7ECF53) | (fx.get(0x7ECF54) << 8)
                ey = fx.get(0x7ECF55) | (fx.get(0x7ECF56) << 8)
                self.assertEqual((ex, ey), (0x0160 + dx, 0x0160 + dy))

        # 2. Opposite cast side blocked by wall -> fallback to Link's entry facing ($2F=0 -> Up)
        fx = self.make_fx()
        fx.setup_context(x=0x0160, y=0x0160, facing=0, indoors=1)
        # Dest at (0x0160, 0x0160), cast_dir=3 (opposite = Left x=0x0150 is wall $01)
        fx.tile_fn = lambda f, tx, ty: 0x01 if tx * 8 < 0x0160 else 0x00
        fx.place_portal(2, subtype=1, x=0x0120, y=0x0120, cast_dir=3)
        fx.place_portal(3, subtype=2, x=0x0160, y=0x0160, cast_dir=3)
        fx.run_call("Portal_ResolveExitPos", x=2, y=3, db=0x31, long_call=False)
        ex = fx.get(0x7ECF53) | (fx.get(0x7ECF54) << 8)
        ey = fx.get(0x7ECF55) | (fx.get(0x7ECF56) << 8)
        self.assertEqual((ex, ey), (0x0160, 0x0150), "Must fall back to Link facing Up when Left blocked")

        # 3. Both Left and Up blocked by pit/wall -> fallback to Down (remaining open cardinal)
        fx = self.make_fx()
        fx.setup_context(x=0x0160, y=0x0160, facing=0, indoors=1)
        # Only Down (y >= 0x0170, x in [0x0160..0x0170]) open; Left (tx<0x2C), Up (ty<0x2C), Right (tx>=0x2E) unsafe
        def corner_pocket(f, tx, ty):
            if tx < 0x2C or ty < 0x2C or tx >= 0x2E:
                return 0x20
            return 0x00

        fx.tile_fn = corner_pocket
        fx.place_portal(2, subtype=1, x=0x0120, y=0x0120, cast_dir=3)
        fx.place_portal(3, subtype=2, x=0x0160, y=0x0160, cast_dir=3)
        fx.run_call("Portal_ResolveExitPos", x=2, y=3, db=0x31, long_call=False)
        ex = fx.get(0x7ECF53) | (fx.get(0x7ECF54) << 8)
        ey = fx.get(0x7ECF55) | (fx.get(0x7ECF56) << 8)
        self.assertEqual((ex, ey), (0x0160, 0x0170), "Must fall back to remaining open Down side")

        # 4. Page boundary guard: SprX = $01F8 with cast_dir=2 (Left -> opposite Right +16 = $0208) crosses page
        fx = self.make_fx()
        fx.setup_context(x=0x0180, y=0x0160, facing=6, indoors=0)
        fx.set_word(0xE2, 0x0108)  # viewport keeps 0x01E8..0x01F8 inside
        fx.tile_fn = lambda f, tx, ty: 0x00
        fx.place_portal(2, subtype=1, x=0x0140, y=0x0140, cast_dir=3)
        fx.place_portal(3, subtype=2, x=0x01F8, y=0x0160, cast_dir=2)  # +16 = $0208 crosses page!
        fx.run_call("Portal_ResolveExitPos", x=2, y=3, db=0x66, long_call=False)  # also proves upper-bank DBR safety
        ex = fx.get(0x7ECF53) | (fx.get(0x7ECF54) << 8)
        ey = fx.get(0x7ECF55) | (fx.get(0x7ECF56) << 8)
        self.assertEqual(ex >> 8, 1, "Exit must never cross 256px page boundary")
        self.assertNotEqual((ex, ey), (0x0208, 0x0160))

        # 5. All 4 cardinal exits blocked -> fallback cleanly to portal center
        fx = self.make_fx()
        fx.setup_context(x=0x0160, y=0x0160, facing=6, indoors=1)
        fx.tile_fn = lambda f, tx, ty: 0x00 if (0x2C <= tx <= 0x2D and 0x2C <= ty <= 0x2E) else 0x01
        fx.place_portal(2, subtype=1, x=0x0120, y=0x0120, cast_dir=3)
        fx.place_portal(3, subtype=2, x=0x0160, y=0x0160, cast_dir=3)
        fx.run_call("Portal_ResolveExitPos", x=2, y=3, db=0x31, long_call=False)
        ex = fx.get(0x7ECF53) | (fx.get(0x7ECF54) << 8)
        ey = fx.get(0x7ECF55) | (fx.get(0x7ECF56) << 8)
        self.assertEqual((ex, ey), (0x0160, 0x0160), "Boxed-in fallback must return portal center")

    def test_warp_dungeon_and_overworld_polish_sfx_cooldown_and_vfx(self):
        # Test both Dungeon ($1B=1) and Overworld ($1B=0), Blue->Orange and Orange->Blue
        for indoors, action_blue, action_orange in ((1, 3, 4), (0, 5, 6)):
            for src_is_blue in (True, False):
                with self.subTest(indoors=indoors, src_is_blue=src_is_blue):
                    fx = self.make_fx()
                    fx.setup_context(x=0x0140, y=0x0140, facing=6, indoors=indoors, floor=0)
                    fx.tile_fn = lambda f, tx, ty: 0x40  # grass
                    fx.place_portal(14, subtype=2, x=0x0140, y=0x0140, cast_dir=3)
                    fx.place_portal(15, subtype=1, x=0x0170, y=0x0140, cast_dir=0)
                    fx.put(0x0632, 14)
                    fx.put(0x0633, 15)
                    src, dst = (14, 15) if src_is_blue else (15, 14)
                    action = action_blue if src_is_blue else action_orange
                    idle_action = 1 if src_is_blue else 2
                    fx.put(0x0D80 + src, action)
                    fx.put(0x012E, 0x00)
                    fx.put(0x012F, 0x77)  # verify $012F is NOT clobbered

                    fx.run_call("Sprite_Portal_Main", x=src, db=0x31, long_call=False)

                    # Expected directional exit: dst=15 has cast_dir=0 -> Down (+16 Y); dst=14 has cast_dir=3 -> Left (-16 X)
                    expected_xy = (0x0170, 0x0150) if src_is_blue else (0x0130, 0x0140)
                    self.assertEqual(fx.get(0x012E), 0x34, "Warp must emit SFX2.$34")
                    self.assertEqual(fx.get(0x012F), 0x77, "Warp must NOT write SFX3 ($012F)")
                    self.assertEqual(fx.get(0x0EE0 + src), 0x40, "Source portal cooldown set")
                    self.assertEqual(fx.get(0x0EE0 + dst), 0x40, "Dest portal cooldown set")
                    self.assertEqual(fx.get(0x0D80 + src), idle_action, "Returns to idle action")
                    self.assertEqual(fx.get(0x7ECF50), 0x10, "16-frame warp burst armed")
                    self.assertEqual(fx.get(0x7ECF51), dst, "Burst targets dest portal slot")
                    self.assertEqual(fx.get(0x7ECF57), src, "Src slot recorded")
                    self.assertEqual(fx.get(0x7ECF52), 0x22 if src_is_blue else 0x24, "Burst color matches dest portal")

                    if indoors:
                        self.assertEqual(fx.cache_camera_calls, 1)
                        self.assertEqual((fx.word16(0x7EC186), fx.word16(0x7EC184)), expected_xy)
                        self.assertEqual(fx.get(0xB0), 0)
                        self.assertEqual(fx.get(0x11), 0x14)
                    else:
                        self.assertEqual((fx.word16(0x22), fx.word16(0x20)), expected_xy)
                        self.assertEqual(fx.get(0x5D), 1)

    def test_dismissal_and_counterpart_contracts(self):
        fx = self.make_fx()
        fx.setup_context(x=0x0120, y=0x0120, facing=6, indoors=1, floor=0)
        fx.place_portal(14, subtype=2, x=0x0120, y=0x0120)
        fx.place_portal(15, subtype=1, x=0x0150, y=0x0120)
        fx.put(0x0632, 14)
        fx.put(0x0633, 15)

        _, carry, _ = fx.run_call("Portal_CheckCounterpart", x=14, db=0x31, long_call=False)
        self.assertTrue(carry)
        self.assertEqual(fx.cpu.y & 0xFF, 15)

        _, carry, _ = fx.run_call("Portal_CheckWarpContext", x=14, y=15, db=0x31, long_call=False)
        self.assertTrue(carry)
        fx.put(0x0F20 + 15, 1)
        _, carry, _ = fx.run_call("Portal_CheckWarpContext", x=14, y=15, db=0x31, long_call=False)
        self.assertFalse(carry)
        fx.put(0x0F20 + 15, 0)

        fx.put(0x0FA6, 0)
        fx.place_portal(13, subtype=0, x=0x0120, y=0x0120, action=0)
        fx.run_call("CheckForDismissPortal", x=13, db=0x31, long_call=False)
        self.assertEqual(fx.get(0x0DD0 + 14), 9)
        self.assertEqual(fx.get(0x0DD0 + 15), 0)

    def test_ancilla_collision_directional_wall_safe_and_dp_preservation(self):
        fx = self.make_fx()
        # 1. Non-portal restores SprTileDie, Y & #$08
        fx.put(0x0E20 + 4, 0x05)
        fx.put(0x0B6B + 4, 0x08)
        a_out, _, z_out = fx.run_call("Ancilla_HandlePortalCollision", x=0, y=4, db=0x08, long_call=True)
        self.assertEqual((a_out, z_out), (0x08, False))

        # 2. Directional exit along ancilla travel dir ($0C72 & 3) + DP $00-$0F preserved
        for travel_dir, (dx, dy) in ((0, (0, -16)), (1, (0, 16)), (2, (-16, 0)), (3, (16, 0))):
            with self.subTest(travel_dir=travel_dir):
                fx = self.make_fx()
                fx.setup_context(x=0x0140, y=0x0140, indoors=1)
                fx.tile_fn = lambda f, tx, ty: 0x00
                fx.place_portal(4, subtype=1, x=0x0120, y=0x0120, cast_dir=3)
                fx.place_portal(7, subtype=2, x=0x0160, y=0x0150, cast_dir=2)
                fx.put(0x0632, 7)
                fx.put(0x0633, 4)
                fx.put(0x0C72 + 2, travel_dir)
                fx.put(0x0C7C + 2, 0)
                fx.put(0x012F, 0x00)
                dp_canary = bytes(range(0xA0, 0xB0))
                for i, b in enumerate(dp_canary):
                    fx.put(i, b)
                a_out, _, z_out = fx.run_call("Ancilla_HandlePortalCollision", x=2, y=4, db=0x08, long_call=True)
                self.assertEqual((a_out, z_out, fx.cpu.x, fx.cpu.y, fx.cpu.db), (0, True, 2, 4, 0x08))
                self.assertEqual(bytes(fx.get(i) for i in range(16)), dp_canary, "DP $00-$0F must be preserved")
                ax = fx.get(0x0C04 + 2) | (fx.get(0x0C18 + 2) << 8)
                ay = fx.get(0x0BFA + 2) | (fx.get(0x0C0E + 2) << 8)
                self.assertEqual((ax, ay), (0x0160 + dx, 0x0150 + dy))
                self.assertEqual(fx.get(0x012F), 0x30)

        # 3. Wall blocking travel dir Right -> falls back to dest portal open side (SprMiscC^1)
        fx = self.make_fx()
        fx.setup_context(x=0x0140, y=0x0140, indoors=1)
        # Right (x >= 0x0170) is solid wall $01; dest portal cast_dir=2 (Left) -> opposite Right blocked -> tries Up/Down/Left!
        # Let cast_dir=1 (Down) -> opposite Up (y=0x0140) is open!
        fx.tile_fn = lambda f, tx, ty: 0x01 if tx * 8 >= 0x0170 else 0x00
        fx.place_portal(4, subtype=1, x=0x0120, y=0x0120, cast_dir=3)
        fx.place_portal(7, subtype=2, x=0x0160, y=0x0150, cast_dir=1)
        fx.put(0x0632, 7)
        fx.put(0x0C72 + 2, 3)  # ancilla traveling Right (blocked!)
        fx.put(0x0C7C + 2, 0)
        fx.run_call("Ancilla_HandlePortalCollision", x=2, y=4, db=0x08, long_call=True)
        ax = fx.get(0x0C04 + 2) | (fx.get(0x0C18 + 2) << 8)
        ay = fx.get(0x0BFA + 2) | (fx.get(0x0C0E + 2) << 8)
        self.assertEqual((ax, ay), (0x0160, 0x0140), "Blocked travel dir must fall back to SprMiscC^1 (Up)")

        # 4. Layer mismatch blocks teleport without SFX3.$30
        fx = self.make_fx()
        fx.setup_context(x=0x0140, y=0x0140, indoors=1)
        fx.place_portal(4, subtype=1, x=0x0120, y=0x0120, floor=0)
        fx.place_portal(7, subtype=2, x=0x0160, y=0x0150, floor=1)
        fx.put(0x0632, 7)
        fx.put(0x0C72 + 2, 3)
        fx.put(0x0C7C + 2, 0)
        fx.put(0x0C04 + 2, 0x20); fx.put(0x0C18 + 2, 0x01)
        fx.put(0x0BFA + 2, 0x20); fx.put(0x0C0E + 2, 0x01)
        fx.put(0x012F, 0x00)
        a_out, _, z_out = fx.run_call("Ancilla_HandlePortalCollision", x=2, y=4, db=0x08, long_call=True)
        self.assertEqual((a_out, z_out), (0, True))
        self.assertEqual(fx.get(0x012F), 0x00, "Floor mismatch must not teleport or play SFX3.$30")
        self.assertEqual((fx.get(0x0C04 + 2), fx.get(0x0BFA + 2)), (0x20, 0x20))

    def test_distinct_bolt_vs_open_portal_oam_and_warp_burst(self):
        fx = self.make_fx()
        fx.setup_context(x=0x0120, y=0x0120)

        # 1. Open Blue/Orange portals emit unflipped $EE (frames 0..3 -> $24/$22) and $09 during bloom
        fx.place_portal(2, subtype=2, x=0x0120, y=0x0120, action=1)
        for frame, expected_prop in ((0, 0x24), (1, 0x24), (2, 0x22), (3, 0x22)):
            fx.put(0x0D90 + 2, frame)
            fx.reset_oam()
            fx.run_call("Sprite_Portal_Draw", x=2, db=0x31, long_call=False)
            self.assertEqual(fx.oam_allocs, [("defer", 8)])
            oam = fx.read_oam("defer")
            self.assertEqual(len(oam), 2)
            self.assertEqual((oam[0][3], oam[0][4], oam[0][5] & 0x02), (0xEE, expected_prop, 0x02))
            self.assertEqual(oam[1][2], 0xF0, "Unused slot 1 on open portal must be hidden at Y=$F0")

        # Bloom active on slot 2 renders tile $09 when $4090 is free, falling back to $EE when busy
        fx.put(0x0D90 + 2, 0)
        fx.put(0x7ECF9C, 8)
        fx.put(0x7ECF9D, 2)
        fx.reset_oam()
        fx.run_call("Sprite_Portal_Draw", x=2, db=0x31, long_call=False)
        self.assertEqual(fx.read_oam("defer")[0][3], 0x09)
        fx.put(0x7F5FC4, 1)  # Beetle_Active = 1 owns $4090
        fx.reset_oam()
        fx.run_call("Sprite_Portal_Draw", x=2, db=0x31, long_call=False)
        self.assertEqual(fx.read_oam("defer")[0][3], 0xEE)
        fx.put(0x7F5FC4, 0)
        fx.put(0x7ECF9C, 0)

        # 2. Action 7 bolts: 16x16 directional $09 bolt + 8x8 $C7/$F9 spark when $4090 free
        dir_flips = {0: 0x80, 1: 0x00, 2: 0x40, 3: 0x00}
        expected_trail_deltas = {
            0: (2, 13),   # Up -> spark below (+13 Y)
            1: (2, -4),   # Down -> spark above (-4 Y)
            2: (13, 2),   # Left -> spark right (+13 X)
            3: (-4, 2),   # Right -> spark left (-4 X)
        }
        for is_blue, pal_bits in ((1, 0x24), (0, 0x22)):
            for cdir, exp_flip in dir_flips.items():
                for frame_ctr, exp_spark in ((0x00, 0xC7), (0x04, 0xF9), (0x0E, 0xF9)):
                    fx.place_portal(2, subtype=0, x=0x0120, y=0x0120, cast_dir=cdir, action=7)
                    fx.put(0x0DA0 + 2, is_blue)
                    fx.put(0x1A, frame_ctr)
                    fx.reset_oam()
                    fx.run_call("Sprite_Portal_Draw", x=2, db=0x31, long_call=False)
                    self.assertEqual(fx.oam_allocs, [("defer", 8)])
                    oam = fx.read_oam("defer")
                    self.assertEqual(len(oam), 2)
                    _, x0, y0, t0, p0, h0 = oam[0]
                    _, x1, y1, t1, p1, h1 = oam[1]
                    self.assertEqual((x0, y0, t0, p0, h0 & 0x02), (0x60, 0x60, 0x09, pal_bits | exp_flip, 0x02))
                    self.assertEqual((t1, p1, h1 & 0x02), (exp_spark, pal_bits | 0x30, 0x00))
                    tdx, tdy = expected_trail_deltas[cdir]
                    if frame_ctr & 2:
                        if cdir < 2:
                            tdx += 4
                        else:
                            tdy += 4
                    self.assertEqual((x1, y1), ((0x60 + tdx) & 0xFF, (0x60 + tdy) & 0xFF))

        # 2b. Busy $4090 fallback renders 8x8 $D7/$C3 orb cleanly
        fx.put(0x0273, 1)  # !GustJarState != 0
        fx.place_portal(2, subtype=0, x=0x0120, y=0x0120, cast_dir=3, action=7)
        fx.put(0x0DA0 + 2, 1)
        fx.put(0x1A, 0x04)
        fx.reset_oam()
        fx.run_call("Sprite_Portal_Draw", x=2, db=0x31, long_call=False)
        oam = fx.read_oam("defer")
        self.assertEqual((oam[0][1], oam[0][2], oam[0][3], oam[0][4], oam[0][5] & 0x02), (0x64, 0x64, 0xC3, 0x24 | 0x40, 0x00))
        fx.put(0x0273, 0)

        # 3. Warp sparkle burst ($7ECF50 = $10 -> 0): 4 diagonal Region-C 8x8 sparkles
        fx.place_portal(5, subtype=2, x=0x0120, y=0x0120, action=1)
        fx.put(0x7ECF50, 0x10)
        fx.put(0x7ECF51, 5)
        fx.put(0x7ECF52, 0x24)
        # SprFreeze != 0 keeps burst timer paused
        fx.put(0x0FC1, 1)
        fx.reset_oam()
        fx.run_call("Sprite_Portal_Draw", x=5, db=0x31, long_call=False)
        self.assertEqual(fx.get(0x7ECF50), 0x10, "SprFreeze must pause burst countdown")
        fx.put(0x0FC1, 0)
        for step in range(16):
            fx.reset_oam()
            fx.run_call("Sprite_Portal_Draw", x=5, db=0x31, long_call=False)
            c_oam = fx.read_oam("C")
            self.assertEqual(len(c_oam), 4, f"Step {step}: burst must emit 4 Region-C sparkles")
            expected_tile = 0xC7 if (16 - step) >= 8 else 0xF9
            expected_r = (step >> 1) + 4
            cx = 0x60 + 4
            cy = 0x60 + 4
            for i, (_, sx, sy, tile, prop, hi) in enumerate(c_oam):
                self.assertEqual(tile, expected_tile)
                self.assertEqual(prop & 0x3E, 0x34)
                self.assertEqual(hi & 0x02, 0x00)
                ex = cx + (expected_r if (i & 1) else -expected_r)
                ey = cy + (expected_r if (i & 2) else -expected_r)
                self.assertEqual((sx, sy), (ex & 0xFF, ey & 0xFF))
        self.assertEqual(fx.get(0x7ECF50), 0, "Burst timer reaches 0 after 16 frames")

        # Next frame: no Region-C allocation
        fx.reset_oam()
        fx.run_call("Sprite_Portal_Draw", x=5, db=0x31, long_call=False)
        self.assertEqual(fx.read_oam("C"), [])

        # Slot reused by Action 7 bolt clears any lingering burst cleanly
        fx.place_portal(5, subtype=0, x=0x0120, y=0x0120, cast_dir=3, action=7)
        fx.put(0x7ECF50, 0x08)
        fx.put(0x7ECF51, 5)
        fx.reset_oam()
        fx.run_call("Portal_DrawWarpBurst_Long", x=5, db=0x31, long_call=True)
        self.assertEqual(fx.get(0x7ECF50), 0)
        self.assertEqual(fx.read_oam("C"), [])

        # Offscreen cull skips OAM allocation completely
        fx.put(0x0D10 + 5, 0x00); fx.put(0x0D30 + 5, 0x04)
        fx.reset_oam()
        fx.run_call("Sprite_Portal_Draw", x=5, db=0x31, long_call=False)
        self.assertEqual(fx.oam_allocs, [])

    def test_hybrid_tap_hold_cancel_and_x_binding(self):
        # 1. Y-button Hold Aim (>=10f) glides reticle to 128 px, stops at walls, marks pits invalid,
        #    and releasing fires to target range with 12f bloom on landing.
        fx = self.make_fx()
        fx.setup_context(x=0x0100, y=0x0120, facing=6, indoors=1, floor=0, mp=0x80)
        fx.tile_fn = lambda f, tx, ty: 0x20 if tx >= 45 else 0x00  # pit beyond x=360 (104px ahead)
        fx.new_y_pressed = True
        fx.put(0xF0, 0x40)  # Y held
        fx.run_call("LinkItem_PortalRod", db=0x07, long_call=False)
        fx.new_y_pressed = False
        self.assertEqual(fx.get(0x7ECF90), 1)
        self.assertEqual(fx.get(0x7ECF91), 1)
        self.assertEqual(fx.get(0x7ECF98), 1)

        # Hold until frame 25 (dist = 30 + (25-10)*2 = 60 px, safely on floor)
        for _ in range(24):
            fx.run_call("LinkItem_PortalRod", db=0x07, long_call=False)
        self.assertEqual(fx.get(0x7ECF91), 25)
        self.assertEqual(fx.get(0x7ECF92), 60)
        self.assertEqual(fx.word16(0x7ECF94), 0x013C)  # $0100 + 60 = $013C
        self.assertEqual(fx.get(0x7ECF98), 1)

        # Continue holding to frame 60 (dist = 128 px -> cursor sits over $20 pit -> AimValid = 0!)
        for _ in range(35):
            fx.run_call("LinkItem_PortalRod", db=0x07, long_call=False)
        self.assertEqual(fx.get(0x7ECF92), 128)
        self.assertGreater(fx.word16(0x7ECF94), 359)
        self.assertEqual(fx.get(0x7ECF98), 0, "Reticle over $20 pit must report AimValid=0")

        # Pivot Left (D-pad Left = $02 -> $2F=4, dir=2) onto open floor -> becomes Valid again!
        fx.put(0xF0, 0x42)
        fx.run_call("LinkItem_PortalRod", db=0x07, long_call=False)
        self.assertEqual(fx.get(0x7ECF93), 2)
        self.assertEqual(fx.get(0x7ECF98), 1)

        # Release Y -> fires bolt with Portal_TargetDist = 64 (128 px) and arms 12f bloom when landed
        fx.put(0xF0, 0x00)
        fx.run_call("LinkItem_PortalRod", db=0x07, long_call=False)
        self.assertEqual(fx.get(0x7ECF90), 2)
        self.assertEqual(fx.get(0x7ECFA0), 64)
        slot = next(s for s in range(16) if fx.get(0x0DD0 + s) == 9 and fx.get(0x0D80 + s) == 7)
        for _ in range(30):
            _, landed, _ = fx.run_call("PortalShot_Fly", x=slot, db=0x2B, long_call=True)
            if landed:
                break
        self.assertTrue(landed)
        self.assertEqual(fx.get(0x7ECF9C), 0x0C, "Landing must arm 12-frame bloom")
        self.assertEqual(fx.get(0x7ECF9D), slot)

        # 2. B button cancel while aiming refunds magic & leaves $0FA6 untouched
        fx = self.make_fx()
        fx.setup_context(x=0x0140, y=0x0140, facing=2, indoors=0, mp=0x50)
        fx.put(0x0FA6, 0)
        fx.new_y_pressed = True
        fx.put(0xF0, 0x40)
        fx.run_call("LinkItem_PortalRod", db=0x07, long_call=False)
        fx.new_y_pressed = False
        self.assertEqual(fx.get(0x7EF36E), 0x50 - fx.magic_cost)
        fx.put(0xF4, 0x80)  # B pressed
        fx.run_call("LinkItem_PortalRod", db=0x07, long_call=False)
        self.assertEqual(fx.get(0x7ECF90), 0)
        self.assertEqual(fx.get(0x3A) & 0x40, 0)
        self.assertEqual(fx.get(0x7EF36E), 0x50)
        self.assertEqual(fx.get(0x0FA6), 0)

        # 3. X-button binding (ItemBindingButton == 2 reads $F2 bit 6 instead of $F0 bit 6)
        fx = self.make_fx()
        fx.setup_context(x=0x0140, y=0x0140, facing=6, indoors=0, mp=0x70)
        fx.put(0x7E02B6, 2)  # ItemBindingButton = 2 (X)
        fx.put(0xF0, 0x00)
        fx.put(0xF2, 0x40)   # X held
        fx.new_y_pressed = True
        fx.run_call("LinkItem_PortalRod", db=0x07, long_call=False)
        fx.new_y_pressed = False
        self.assertEqual(fx.get(0x7ECF9A), 1, "AimBtnMode must latch X button")
        for _ in range(11):
            fx.run_call("LinkItem_PortalRod", db=0x07, long_call=False)
        self.assertEqual(fx.get(0x7ECF90), 1, "Holding X must sustain aim state even when $F0 is 0")
        fx.put(0xF2, 0x00)   # Release X -> fires
        fx.run_call("LinkItem_PortalRod", db=0x07, long_call=False)
        self.assertEqual(fx.get(0x7ECF90), 2)

    def test_crystal_pegs_passable_but_not_landable(self):
        fx = self.make_fx()
        fx.setup_context(indoors=1)
        for peg in (0x66, 0x67):
            _, passable, _ = fx.run_call("Portal_IsPassableLead_Long", a=peg, db=0x2B, long_call=True)
            _, safe, _ = fx.run_call("Portal_IsSafeFloor_Long", a=peg, db=0x31, long_call=True)
            self.assertTrue(passable, f"Crystal peg {peg:#04x} must be passable")
            self.assertFalse(safe, f"Crystal peg {peg:#04x} must NOT allow landing on top")

    def test_ancilla_exclusion_and_cooldown(self):
        fx = self.make_fx()
        fx.setup_context(x=0x0140, y=0x0140, indoors=1)
        fx.tile_fn = lambda f, tx, ty: 0x00
        fx.place_portal(4, subtype=1, x=0x0120, y=0x0120, cast_dir=3)
        fx.place_portal(7, subtype=2, x=0x0160, y=0x0150, cast_dir=2)
        fx.put(0x0632, 7)
        fx.put(0x0633, 4)
        fx.put(0x0C7C + 2, 0)

        # Hookshot/Switch Hook ($1F), Cane of Byrna ($31), Boomerang ($05) pass untouched
        for anc_type in (0x1F, 0x31, 0x05):
            fx.put(0x0C4A + 2, anc_type)
            fx.put(0x0C04 + 2, 0x20); fx.put(0x0C18 + 2, 0x01)
            fx.put(0x0BFA + 2, 0x20); fx.put(0x0C0E + 2, 0x01)
            fx.put(0x012F, 0x00)
            a_out, _, z_out = fx.run_call("Ancilla_HandlePortalCollision", x=2, y=4, db=0x08, long_call=True)
            self.assertEqual((a_out, z_out), (0, True))
            self.assertEqual(fx.get(0x012F), 0x00, f"Ancilla {anc_type:#04x} must not warp")
            self.assertEqual((fx.get(0x0C04 + 2), fx.get(0x0BFA + 2)), (0x20, 0x20))

        # Arrow ($09) warps once and sets Portal_AncCD[2] = 12, preventing immediate re-warp
        fx.put(0x0C4A + 2, 0x09)
        fx.put(0x0C72 + 2, 3)
        fx.run_call("Ancilla_HandlePortalCollision", x=2, y=4, db=0x08, long_call=True)
        self.assertEqual(fx.get(0x7ECFB2 + 2), 12)
        self.assertEqual(fx.get(0x012F), 0x30)
        fx.put(0x012F, 0x00)
        fx.put(0x0C04 + 2, 0x20); fx.put(0x0BFA + 2, 0x20)
        fx.run_call("Ancilla_HandlePortalCollision", x=2, y=4, db=0x08, long_call=True)
        self.assertEqual(fx.get(0x012F), 0x00, "Portal_AncCD must block immediate bounce-back")

    def test_travelers_bombs_bombchu_thrown_projectiles_and_enemies(self):
        fx = self.make_fx()
        fx.setup_context(x=0x0140, y=0x0140, indoors=1, floor=0)
        fx.tile_fn = lambda f, tx, ty: 0x00
        fx.place_portal(14, subtype=2, x=0x0120, y=0x0120, cast_dir=2)  # Blue (open Right)
        fx.place_portal(15, subtype=1, x=0x0180, y=0x0150, cast_dir=2)  # Orange (open Right -> +16 = $0190)
        fx.put(0x0632, 14)
        fx.put(0x0633, 15)

        # 1. Carried Bomb on head ($0308&$80, $02EC=1) must NOT warp; dropped Bomb ($07) & Bombchu warp cleanly
        fx.put(0x0C4A + 0, 0x07); fx.put(0x0C04 + 0, 0x20); fx.put(0x0C18 + 0, 0x01)
        fx.put(0x0BFA + 0, 0x20); fx.put(0x0C0E + 0, 0x01); fx.put(0x0C7C + 0, 0)
        fx.put(0x0385 + 0, 0); fx.put(0x0308, 0x80); fx.put(0x02EC, 1)  # carried!
        # Slot 1: Bombchu on Blue portal
        fx.put(0x0C4A + 1, 0x07); fx.put(0x0C04 + 1, 0x22); fx.put(0x0C18 + 1, 0x01)
        fx.put(0x0BFA + 1, 0x22); fx.put(0x0C0E + 1, 0x01); fx.put(0x0C7C + 1, 0)
        fx.put(0x7E07F1, 2); fx.put(0x7E07F2, 0); fx.put(0x7E07FD, 1)

        # 2. Thrown pot ($EC, moving speed != 0, $0E90=0) warps & gets height >= 8; stationary $EC ignored
        fx.place_portal(3, subtype=0, x=0x0122, y=0x0122, state=9, action=0)
        fx.put(0x0E20 + 3, 0xEC); fx.put(0x0E90 + 3, 0); fx.put(0x0D50 + 3, 0x20); fx.put(0x0F70 + 3, 0)
        fx.place_portal(4, subtype=0, x=0x0122, y=0x0122, state=9, action=0)
        fx.put(0x0E20 + 4, 0xEC); fx.put(0x0E90 + 4, 0); fx.put(0x0D50 + 4, 0); fx.put(0x0D40 + 4, 0)

        # 3. Enemy projectile ($0C Octorok stone) warps; harmless NPC (NbrOAM & $80) & boss (GfxProps & $40) ignored
        fx.put(0x0DD0 + 5, 9); fx.put(0x0E20 + 5, 0x0C); fx.put(0x0D10 + 5, 0x24); fx.put(0x0D30 + 5, 1)
        fx.put(0x0D00 + 5, 0x24); fx.put(0x0D20 + 5, 1); fx.put(0x0F20 + 5, 0)
        fx.put(0x0DD0 + 6, 9); fx.put(0x0E20 + 6, 0x41); fx.put(0x0D10 + 6, 0x24); fx.put(0x0D30 + 6, 1)
        fx.put(0x0D00 + 6, 0x24); fx.put(0x0D20 + 6, 1); fx.put(0x0F20 + 6, 0); fx.put(0x0E50 + 6, 4)  # Enemy!
        fx.put(0x0DD0 + 7, 9); fx.put(0x0E20 + 7, 0x53); fx.put(0x0D10 + 7, 0x24); fx.put(0x0D30 + 7, 1)
        fx.put(0x0D00 + 7, 0x24); fx.put(0x0D20 + 7, 1); fx.put(0x0F20 + 7, 0); fx.put(0x0E60 + 7, 0x40); fx.put(0x0E50 + 7, 4)  # Boss flag!

        fx.run_call("Portal_TickTravelers_Long", x=14, y=15, db=0x31, long_call=True)

        # Carried Bomb slot 0 stayed at $0120; Bombchu slot 1 warped to $0190,$0150 & aligned dir=3 (Right)
        self.assertEqual(fx.get(0x0C04 + 0) | (fx.get(0x0C18 + 0) << 8), 0x0120)
        self.assertEqual(fx.get(0x0C04 + 1) | (fx.get(0x0C18 + 1) << 8), 0x0190)
        self.assertEqual(fx.get(0x7E07F2), 3)
        self.assertEqual(fx.get(0x7E07FD), 0)
        # Thrown pot slot 3 warped + lifted to height >= 8; stationary $EC slot 4 stayed put
        self.assertEqual(fx.get(0x0D10 + 3) | (fx.get(0x0D30 + 3) << 8), 0x0190)
        self.assertGreaterEqual(fx.get(0x0F70 + 3), 8)
        self.assertEqual(fx.get(0x0D10 + 4) | (fx.get(0x0D30 + 4) << 8), 0x0122)
        # Projectile slot 5 & Enemy slot 6 warped; Boss-flagged slot 7 stayed at $0124
        self.assertEqual(fx.get(0x0D10 + 5) | (fx.get(0x0D30 + 5) << 8), 0x0190)
        self.assertEqual(fx.get(0x0D10 + 6) | (fx.get(0x0D30 + 6) << 8), 0x0190)
        self.assertEqual(fx.get(0x0D10 + 7) | (fx.get(0x0D30 + 7) << 8), 0x0124)

    def test_clockwork_beetle_portal_warp(self):
        fx = self.make_fx()
        fx.setup_context(x=0x0140, y=0x0140, indoors=0, floor=0)
        fx.tile_fn = lambda f, tx, ty: 0x00
        fx.place_portal(2, subtype=2, x=0x0120, y=0x0120, cast_dir=3)
        fx.place_portal(3, subtype=1, x=0x0180, y=0x0150, cast_dir=2)  # Exit Right (+16 = $0190,$0150), dir=3
        fx.put(0x0632, 2)
        fx.put(0x0633, 3)
        fx.put(0x7F5FC4, 1)  # Beetle_Active = 1 (flying)
        fx.set_word(0x7F5FC6, 0x0120)
        fx.set_word(0x7F5FC8, 0x0120)
        fx.put(0x7F5FCA, 4)  # facing Left

        _, warped, _ = fx.run_call("Portal_CheckBeetleWarp_Long", y=2, db=0x7E, long_call=True)
        self.assertTrue(warped)
        self.assertEqual(fx.get(0x7F5FC4), 1, "Beetle must remain flying after portal warp")
        self.assertEqual((fx.word16(0x7F5FC6), fx.word16(0x7F5FC8)), (0x0190, 0x0150))
        self.assertEqual(fx.get(0x7F5FCA), 6, "Portal_ExitDir 3 (Right) -> Beetle_Dir 6")
        self.assertEqual(fx.get(0x7ECFA1), 0x20, "Portal_BeetleCD = 32 armed")

        # Cooldown blocks immediate second warp
        fx.set_word(0x7F5FC6, 0x0180); fx.set_word(0x7F5FC8, 0x0150)
        _, warped2, _ = fx.run_call("Portal_CheckBeetleWarp_Long", y=3, db=0x7E, long_call=True)
        self.assertFalse(warped2)

    def test_link_pose_oam_hook_hilt_flare_spark_and_reticle(self):
        # Tap/cast stance: pose $16 (Right), Region C 16x16 hilt ($07) + 16x16 flare ($09)
        fx = self.make_fx()
        fx.setup_context(x=0x0140, y=0x0130, facing=6, indoors=0)
        fx.put(0x7ECF90, 1); fx.put(0x7ECF91, 4); fx.put(0x7ECF93, 3); fx.put(0x7ECF99, 1)
        fx.reset_oam()
        fx.run_call("PortalRod_LinkPoseOamHook", y=0, db=0x0D, long_call=True)
        self.assertEqual(fx.cpu.y & 0xFF, 0x16)
        c_oam = fx.read_oam("C")
        self.assertEqual([t for _, _, _, t, _, _ in c_oam], [0x07, 0x09])

        # Hold Aim facing Up ($2F=0 -> dir=0): pose $0E, Region B hilt ($07), Region C spark ($C7/$F9) + Region C reticle ($09), never Boss Region A
        fx.put(0x2F, 0)
        fx.put(0x7ECF91, 16); fx.put(0x7ECF93, 0); fx.set_word(0x7ECF94, 0x0140); fx.set_word(0x7ECF96, 0x0100); fx.put(0x7ECF98, 1)
        fx.reset_oam()
        fx.run_call("PortalRod_LinkPoseOamHook", y=0, db=0x0D, long_call=True)
        self.assertEqual(fx.cpu.y & 0xFF, 0x0E)
        self.assertEqual(fx.read_oam("B")[0][3], 0x07)
        c_hold = fx.read_oam("C")
        self.assertEqual(len(c_hold), 2)
        self.assertIn(c_hold[0][3], (0xC7, 0xF9))
        self.assertEqual(c_hold[1][3], 0x09)
        self.assertEqual(fx.read_oam("A"), [], "Portal Rod hold reticle must never allocate from Boss Region A")

    def test_nmi_upload_lw_gbc_yield_and_vanilla_restore(self):
        # 1. LW Open portal at frame $08 (idle 1) & GBC Aim/Beetle yield + Vanilla $EE restore
        fx = self.make_fx()
        fx.setup_context(x=0x0120, y=0x0120, indoors=0)
        fx.place_portal(2, subtype=2, x=0x0120, y=0x0120, action=1)
        fx.put(0x1A, 0x08)  # frame 1
        fx.put(0x7ECF9E, 0xFF)
        fx.put(0x7ECF90, 1); fx.put(0x7ECF91, 15); fx.put(0x7ECF93, 0); fx.put(0x7ECF98, 1)  # dir U -> hilt blk 1, reticle valid blk 5
        fx.set_word(0x0ADC, 0x1234)
        fx.cpu.xf = False  # GustJar_NmiUpload enters with M=8, X=16
        # Run via custom wrapper since run_call asserts X=8 on exit; invoke PortalRod_NmiUpload directly preserving X=16!
        # Temporarily verify register widths manually:
        c = fx.cpu
        c.mf = True; c.xf = False; c.db = 0x00; c.dp = 0x00; c.a = 0; c.x = 0x5555; c.y = 0x6666
        entry = fx.addr("PortalRod_NmiUpload")
        c.k, c.pc = entry >> 16, entry & 0xFFFF
        sp = c.sp
        fx.put(sp, entry >> 16); fx.put(sp - 1, 0x6F); fx.put(sp - 2, 0xFF); c.sp -= 3
        sentinel = (entry & 0xFF0000) | 0x7000
        for _ in range(10000):
            if ((c.k << 16) | c.pc) == sentinel:
                break
            fx.lib.cpu_runOpcode(fx.p)
        self.assertEqual((c.k << 16) | c.pc, sentinel)
        self.assertEqual((c.x, c.y, c.sp), (0x5555, 0x6666, sp))
        self.assertEqual((fx._hw_regs[0x4304], fx._hw_regs[0x4302], fx._hw_regs[0x4303]), (0x7E, 0x34, 0x12))

        lw_base = fx.labels["PortalRod_GfxLw"]
        vram_dests = [d[0] for d in fx.dma_transfers]
        self.assertEqual(vram_dests, [0x4070, 0x4170, 0x4090, 0x4190, 0x4EE0, 0x4FE0])
        self.assertEqual(fx.dma_transfers[0][1], lw_base + 1 * 128)
        self.assertEqual(fx.dma_transfers[2][1], lw_base + 5 * 128)
        self.assertEqual(fx.dma_transfers[4][1], lw_base + 13 * 128)

        # 2. Switch to Eon Abyss ($7EF3CA = $40), remove portals, arm Beetle -> yields $4090 and restores GBC vanilla $EE at $4EE0
        fx.dma_transfers.clear()
        fx.put(0x7EF3CA, 0x40)
        fx.put(0x0DD0 + 2, 0)     # close portal
        fx.put(0x7F5FC4, 1)       # Beetle active -> must yield $4090!
        c.mf = True; c.xf = False; c.db = 0x00; c.k, c.pc = entry >> 16, entry & 0xFFFF
        fx.put(sp, entry >> 16); fx.put(sp - 1, 0x6F); fx.put(sp - 2, 0xFF); c.sp = sp - 3
        for _ in range(10000):
            if ((c.k << 16) | c.pc) == sentinel:
                break
            fx.lib.cpu_runOpcode(fx.p)
        gbc_base = fx.labels["PortalRod_GfxGbc"]
        van_gbc = fx.labels["Portal_VanillaEE_Gbc"]
        vram_dests2 = [d[0] for d in fx.dma_transfers]
        self.assertEqual(vram_dests2, [0x4070, 0x4170, 0x4EE0, 0x4FE0])
        self.assertEqual(fx.dma_transfers[0][1], gbc_base + 1 * 128)
        self.assertEqual(fx.dma_transfers[2][1], van_gbc)


if __name__ == "__main__":
    unittest.main()

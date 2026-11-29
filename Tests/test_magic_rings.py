#!/usr/bin/env python3
"""Compiled 65816 LakeSNES verification for all 9 Magic Rings & Vasu.

Assembles real:
  - Core/Generated/extra_mask_sheets.asm (Banks $7B..$7D)
  - Masks/extra_masks.asm (Bank $6C)
  - Items/magic_rings.asm (Bank $2B)
  - Sprites/NPCs/vasu.asm Vasu_AppraiseRing (Bank $30)

Covers all 9 Magic Rings, WRAM reset/swap invariants, Region-C spr07 ($C7/$D7)
OAM sparkles/Blast embers with DP preservation, and Vasu appraisal flow.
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

from _lakesnes_cache import find_lakesnes, load_lakesnes_lib
from d4_compiled_fight_check import Cpu, Fixture

STUB_OAM_B = 0x0DBA84
STUB_OAM_C = 0x0DBA88
STUB_OAM_D = 0x0DBA8C
STUB_LOAD_SP7 = 0x3A9000
STUB_LOAD_DAYNIGHT = 0x348800
STUB_GET_TILE_ATTR = 0x06E87B
STUB_DECOMP_SWORD = 0x00D2C8
STUB_LOAD_SWORD_PAL = 0x1BED03
STUB_SHOW_MSG_UNCOND = 0x05E219
STUB_SHOW_MSG_MINIMAL = 0x05FA8E
STUB_GET_RANDOM_INT = 0x0DBA71
STUB_GARO_PARRY = 0x39E000


def _extract_brace_block(path: Path, label: str) -> str:
    txt = path.read_text(encoding="utf-8", errors="replace")
    m = re.search(rf"^[ \t]*{re.escape(label)}:\s*\n[ \t]*\{{(.*?)^[ \t]*\}}", txt, re.M | re.S)
    assert m, f"Block {label} not found in {path}"
    return m.group(1)


def _assemble(folder: Path) -> tuple[bytes, dict[str, int]]:
    image = bytearray(0x400000)

    def put_rom(snes_addr: int, data: bytes):
        pc = (((snes_addr >> 16) & 0x7F) * 0x8000) + ((snes_addr & 0xFFFF) - 0x8000)
        image[pc : pc + len(data)] = data

    # Exact vanilla hook preimages asserted by Masks/extra_masks.asm & Items/magic_rings.asm
    put_rom(0x06F3DB, bytes.fromhex("AD 1F 03 0D 7B 03"))
    put_rom(0x07E2AB, bytes.fromhex("A5 5E 85 00 AD 51 03"))
    put_rom(0x079E4C, bytes.fromhex("E6 79 A5 79"))
    put_rom(0x06A522, bytes.fromhex("AF 6E F3 7E"))
    put_rom(0x1D863A, bytes.fromhex("9E D0 0D A9 80"))
    put_rom(0x00D2FC, bytes.fromhex("E2 30 AB 6B"))
    put_rom(0x1BED24, bytes.fromhex("E2 30 E6 15 6B"))
    put_rom(0x0DACE0, bytes.fromhex("AF 59 F3 7E"))
    put_rom(0x0DA5DB, bytes.fromhex("A5 5D 29 FF 00"))
    put_rom(0x058436, bytes.fromhex("A9 00 EB B9 CE 83"))
    put_rom(0x0583CF, bytes([4, 8, 16, 32, 64, 99, 99, 99, 99, 99]))

    # Seed DamageSubclassValue ($0DB8F1): index 0..5 -> $00, $04, $08, $10, $E0, $FF
    dmg_tbl = bytearray(256)
    dmg_tbl[0:8] = bytes([0x00, 0x04, 0x08, 0x10, 0xE0, 0xFF, 0xF9, 0xE8])
    put_rom(0x0DB8F1, bytes(dmg_tbl))

    # Seed Sprite_BumpDamageGroups ($06F427): 0, 1, 2, 4, 8, 16
    bump_tbl = bytes([0x00, 0x01, 0x02, 0x04, 0x08, 0x10])
    put_rom(0x06F427, bump_tbl)

    # Seed AncillaDamageClasses ($06EC7E): 0=06, 6=00, 7=08 (Bomb), 9=06 (Arrow), 11=0C (IceRod)
    anc_tbl = bytearray(32)
    anc_tbl[0] = 0x06
    anc_tbl[7] = 0x08
    anc_tbl[9] = 0x06
    anc_tbl[11] = 0x0C
    put_rom(0x06EC7E, bytes(anc_tbl))

    vasu_appraise_body = _extract_brace_block(ROOT / "Sprites/NPCs/vasu.asm", "Vasu_AppraiseRing")

    rom_path = folder / "fixture.sfc"
    rom_path.write_bytes(image)
    asm = folder / "fixture.asm"
    asm.write_text(f"""lorom
function menu_offset(r, c) = (r*64)+(c*2)

!DISABLE_MASKS = 0

RingSaveBlock = $7EF3A1
MagicPower    = $7EF36E
CURHP         = $7EF36D
MAXHP         = $7EF36C
FrameCounter  = $7E001A
LinkRecoilX   = $28
LinkRecoilY   = $27

SprY         = $0D00
SprX         = $0D10
SprYH        = $0D20
SprXH        = $0D30
SprYSpeed    = $0D40
SprXSpeed    = $0D50
SprAction    = $0D80
SprState     = $0DD0
SprTimerA    = $0DF0
SprType      = $0E20
SprNbrOAM    = $0E40
SprHealth    = $0E50
SprGfxProps  = $0E60
SprDeath     = $0E80
SprRecoil    = $0EA0
SprTileDie   = $0B6B
SprPause     = $0F00
SprFloor     = $0F20
SprYRecoil   = $0F30
SprXRecoil   = $0F40
SprStunTimer = $0B58

macro PlayAnimation(a, b, c)
endmacro
macro GotoAction(action)
  LDA.b #<action> : STA.w $0D80, X
endmacro
macro ShowUnconditionalMessage(message_id)
  LDY.b #(<message_id>)>>8
  LDA.b #<message_id>
  JSL Sprite_ShowMessageUnconditional
endmacro

; Menu_Equipment_Pos stub needed by Masks/extra_masks.asm
org $2DF000
Menu_Equipment_Pos:
  fillword $0000 : fill 35*2

; Stubs for vanilla jump targets of WhispRing JML hooks
org $06A526 : LDA.b #$55 : RTL  ; vanilla drain continuation sentinel
org $06A538 : LDA.b #$AA : RTL  ; .dont_drain_magic sentinel
org $1D863F : LDA.b #$55 : RTL  ; vanilla bunny-beam curse sentinel
org $1D8647 : LDA.b #$AA : RTL  ; .no_hit blocked sentinel

; Stubs intercepted or needed by LakeSNES fixture
org ${STUB_OAM_B:06X} : RTL
org ${STUB_OAM_C:06X} : RTL
org ${STUB_OAM_D:06X} : RTL
org ${STUB_SHOW_MSG_UNCOND:06X}
Sprite_ShowMessageUnconditional:
  RTL
org ${STUB_SHOW_MSG_MINIMAL:06X}
Sprite_ShowMessageMinimal:
  RTL
org ${STUB_GET_RANDOM_INT:06X}
GetRandomInt:
  RTL
org ${STUB_LOAD_SP7:06X}
Mask_LoadSp7PaletteTimed:
  RTL
org ${STUB_LOAD_DAYNIGHT:06X}
LoadDayNightPaletteEffect:
  STA.l $7EC300, X
  RTL
org ${STUB_GET_TILE_ATTR:06X}
Sprite_GetTileAttr_Stub:
  SEP #$30
  RTL
org ${STUB_DECOMP_SWORD:06X}
DecompressSwordGraphics_Stub:
  RTL
org ${STUB_LOAD_SWORD_PAL:06X}
Palettes_Load_Sword_Stub:
  RTL
org ${STUB_GARO_PARRY:06X}
GaroMask_ParryContact:
  RTL
org $39E100
ArcheryRing_ShowWinMsg:
  RTL

incsrc "{(ROOT / 'Core/Generated/extra_mask_sheets.asm').as_posix()}"
incsrc "{(ROOT / 'Masks/extra_masks.asm').as_posix()}"
!EQUIP_EXTRA_SRAM_DEFINED = 1

org $2B8000
incsrc "{(ROOT / 'Items/magic_rings.asm').as_posix()}"

org $30F000
Vasu_AppraiseRing_Entry:
{{
  JSR Vasu_AppraiseRing
  RTL
}}
Vasu_AppraiseRing:
{{
{vasu_appraise_body}
}}
""")
    sym_path = folder / "fixture.sym"
    asar = shutil.which("asar") or str(ROOT.parent / "z3dk/build/src/z3asm/bin/z3asm")
    res = subprocess.run(
        [asar, "--no-title-check", "--symbols=wla", f"--symbols-path={sym_path}", str(asm), str(rom_path)],
        cwd=ROOT, capture_output=True, text=True, errors="replace",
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


class RingsFixture(Fixture):
    def __init__(self, lib, rom: bytes, labels: dict[str, int]):
        super().__init__(lib, rom, labels)
        self.stubs = {
            STUB_OAM_B: "oam_b",
            STUB_OAM_C: "oam_c",
            STUB_OAM_D: "oam_d",
            STUB_SHOW_MSG_UNCOND: "show_msg",
            STUB_GET_RANDOM_INT: "rng",
            STUB_GARO_PARRY: "garo_parry",
        }
        self.oam_records: list[tuple[int, int, int]] = []
        self.oam_regions: list[str] = []
        self.msg_calls: list[int] = []
        self._oam_d_off = 0x0030
        self.cpu.db = 0x07

    def stub(self, name: str):
        if name in ("oam_b", "oam_c", "oam_d"):
            size = self.cpu.a & 0xFF
            off = self._oam_d_off
            self._oam_d_off = 0x0030 + ((off - 0x0030 + size) & 0x007F)
            lo, hi = 0x0800 + off, 0x0A20 + (off >> 2)
            self.word(0x90, lo)
            self.word(0x92, hi)
            self.put(0x0E, size)
            self.put(0x0F, 0)
            self.cpu.y = lo & 0xFF
            self.oam_records.append((size, lo, hi))
            self.oam_regions.append(name)
        elif name == "show_msg":
            self.msg_calls.append(((self.cpu.y & 0xFF) << 8) | (self.cpu.a & 0xFF))
        elif name == "rng":
            self.cpu.a = 0

    def reset_oam(self):
        self.oam_records.clear()
        self.oam_regions.clear()
        self._oam_d_off = 0x0030

    def read_oam(self) -> list[tuple[int, int, int, int, int]]:
        out = []
        for size, lo, hi in self.oam_records:
            for i in range(size // 4):
                out.append((
                    self.get(lo + i * 4),
                    self.get(lo + i * 4 + 1),
                    self.get(lo + i * 4 + 2),
                    self.get(lo + i * 4 + 3),
                    self.get(hi + i),
                ))
        return out

    def set_word(self, addr: int, val: int):
        self.put(addr, val & 0xFF)
        self.put(addr + 1, (val >> 8) & 0xFF)

    def run_jsl(self, label: str | int, a: int = 0, x: int = 0, y: int = 0, db: int = 0x07,
                m16: bool = False, x16: bool = False, limit: int = 60000):
        c = self.cpu
        c.mf = not m16
        c.xf = not x16
        c.a = a & (0xFFFF if m16 else 0xFF)
        c.x = x & (0xFFFF if x16 else 0xFF)
        c.y = y & (0xFFFF if x16 else 0xFF)
        c.db = db
        c.dp = 0
        entry = label if isinstance(label, int) else self.addr(label)
        assert entry is not None, f"Missing label {label}"
        c.k, c.pc = entry >> 16, entry & 0xFFFF
        sp = c.sp
        self.put(sp, 0x01)
        self.put(sp - 1, 0x6F)
        self.put(sp - 2, 0xFF)
        c.sp -= 3
        for _ in range(limit):
            pc = (c.k << 16) | c.pc
            if c.k == 0x01 and c.pc == 0x7000:
                assert c.sp == sp, f"{label}: stack imbalance {c.sp:#x} != {sp:#x}"
                assert not self.bad_writes, f"{label}: bad writes {self.bad_writes}"
                return c.a, c.c, c.z
            if pc in self.stubs:
                self.stub(self.stubs[pc])
            self.lib.cpu_runOpcode(self.p)
        raise AssertionError(f"{label}: exceeded {limit} opcodes at ${c.k:02X}{c.pc:04X}")

    def setup_gameplay(self, ring_id: int = 0, module: int = 0x07, state: int = 0x00,
                       hp: int = 0x18, max_hp: int = 0x28, mp: int = 0x20, sword: int = 2):
        self.put(0x7EF3A3, ring_id)
        self.put(0x10, module)
        self.put(0x11, 0x00)
        self.put(0x5D, state)
        self.put(0xEE, 0x00)
        self.set_word(0x22, 0x0100)
        self.set_word(0x20, 0x0100)
        self.set_word(0xE2, 0x00A0)
        self.set_word(0xE8, 0x00A0)
        self.put(0x7EF36D, hp)
        self.put(0x7EF36C, max_hp)
        self.put(0x7EF36E, mp)
        self.put(0x7EF359, sword)


class TestMagicRings(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="oos-rings-cpu-")
        lib = load_lakesnes_lib(lakesnes=find_lakesnes(), root=ROOT, cpu_cls=Cpu)
        assert lib is not None
        cls.lib = lib
        cls.rom, cls.labels = _assemble(Path(cls.tmp.name))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def make_fx(self) -> RingsFixture:
        fx = RingsFixture(self.lib, self.rom, self.labels)
        self.addCleanup(fx.close)
        return fx

    def test_power_ring_classes_1_to_5_clamp_and_feedback(self):
        fx = self.make_fx()
        fx.run_jsl("ExtraMasks_ClearAll")
        fx.setup_gameplay(ring_id=0x02)

        # Sword classes 1..5 all boost +$10 (covers Gold Sword slash/spin $04/$05)
        for dmg_cls in (1, 2, 3, 4, 5):
            fx.put(0x0CF2, dmg_cls)
            fx.put(0x7ECF42, 0)
            fx.put(0x012F, 0)
            a_boost, _, _ = fx.run_jsl("MagicRing_CheckForPower", x=2, db=0x06)  # base $08 -> $18
            self.assertEqual(a_boost & 0xFF, 0x18, f"Power Ring must boost sword class ${dmg_cls:02X}")
            self.assertEqual(fx.get(0x7ECF40), 8, "Power Ring triggers gold glint")
            self.assertEqual(fx.get(0x7ECF41), 0x02)
            self.assertEqual(fx.get(0x012F), 0x25, "Power Ring triggers gated SFX3.$25")
            self.assertEqual(fx.get(0x7ECF42), 16)

        # Sfx cooldown gates rapid repeat strikes
        fx.put(0x0CF2, 2); fx.put(0x012F, 0)
        fx.run_jsl("MagicRing_CheckForPower", x=2, db=0x06)
        self.assertEqual(fx.get(0x012F), 0x00, "Cooldown prevents SFX3.$25 spam")

        # Clamp <= #$E8 ($E0 + $10 -> $E8, not $F0), preserve $00 immunity & $FF/$F9 special codes
        fx.put(0x0CF2, 4)
        a_clamp, _, _ = fx.run_jsl("MagicRing_CheckForPower", x=4, db=0x06)  # $E0
        self.assertEqual(a_clamp & 0xFF, 0xE8)
        a_zero, _, _ = fx.run_jsl("MagicRing_CheckForPower", x=0, db=0x06)   # $00
        self.assertEqual(a_zero & 0xFF, 0x00)
        a_spec, _, _ = fx.run_jsl("MagicRing_CheckForPower", x=5, db=0x06)   # $FF
        self.assertEqual(a_spec & 0xFF, 0xFF)

        # Class 6 (Bow) is NOT boosted
        fx.put(0x0CF2, 6)
        a_bow, _, _ = fx.run_jsl("MagicRing_CheckForPower", x=2, db=0x06)
        self.assertEqual(a_bow & 0xFF, 0x08)

    def test_armor_and_steadfast_rings_feedback_and_feather_guard(self):
        fx = self.make_fx()
        fx.run_jsl("ExtraMasks_ClearAll")

        # Armor Ring ($03): halves nonzero contact damage, triggers blue parry glint + gated SFX2.$05
        fx.setup_gameplay(ring_id=0x03)
        fx.run_jsl("MagicRing_CheckForArmor", y=4, db=0x06)  # group 4 = 8 -> 4
        self.assertEqual(fx.get(0x0373), 4)
        self.assertEqual(fx.get(0x7ECF40), 10)
        self.assertEqual(fx.get(0x7ECF41), 0x04)
        self.assertEqual(fx.get(0x012E), 0x05)

        # 1-HP hit halves to 0; 0-HP group skips parry cue
        fx.put(0x7ECF40, 0); fx.put(0x7ECF42, 0); fx.put(0x012E, 0)
        fx.run_jsl("MagicRing_CheckForArmor", y=1, db=0x06)  # group 1 = 1 -> 0
        self.assertEqual(fx.get(0x0373), 0)
        self.assertEqual(fx.get(0x012E), 0x05)

        fx.put(0x7ECF40, 0); fx.put(0x7ECF42, 0); fx.put(0x012E, 0)
        fx.run_jsl("MagicRing_CheckForArmor", y=0, db=0x06)  # group 0 = 0
        self.assertEqual(fx.get(0x7ECF40), 0)
        self.assertEqual(fx.get(0x012E), 0x00)

        # Steadfast Ring ($07): zeroes recoil when $4D != 2, triggers green brace glint + gated SFX2.$22
        fx.run_jsl("ExtraMasks_ClearAll")
        fx.setup_gameplay(ring_id=0x07)
        fx.put(0x4D, 0x01); fx.put(0x27, 0xE0); fx.put(0x28, 0x20)
        fx.run_jsl("MagicRing_CheckForSteadfast", db=0x07)
        self.assertEqual((fx.get(0x27), fx.get(0x28)), (0, 0))
        self.assertEqual(fx.get(0x7ECF40), 8)
        self.assertEqual(fx.get(0x7ECF41), 0x04)
        self.assertEqual(fx.get(0x012E), 0x22)

        # Zero recoil does not spam SFX; $4D == 2 (Feather/ledge hop) preserves speed
        fx.put(0x7ECF42, 0); fx.put(0x012E, 0)
        fx.run_jsl("MagicRing_CheckForSteadfast", db=0x07)
        self.assertEqual(fx.get(0x012E), 0x00)
        fx.put(0x4D, 0x02); fx.put(0x27, 0xE0)
        fx.run_jsl("MagicRing_CheckForSteadfast", db=0x07)
        self.assertEqual(fx.get(0x27), 0xE0)

    def test_heart_and_mana_rings_smooth_regen_swim_pause_and_swap_reset(self):
        fx = self.make_fx()
        fx.run_jsl("ExtraMasks_ClearAll")

        # 1. Heart Ring ($04): smooth +1 HP at frame 64 while swimming ($5D=$04), NO 4-frame burst!
        fx.setup_gameplay(ring_id=0x04, module=0x09, state=0x04, hp=0x10, max_hp=0x28)
        for _ in range(63):
            fx.run_jsl("ExtraMasks_FrameTick")
        self.assertEqual(fx.get(0x7EF36D), 0x10, "Must not heal before frame 64")
        fx.run_jsl("ExtraMasks_FrameTick")
        self.assertEqual(fx.get(0x7EF36D), 0x11, "Heart Ring heals +1 HP on frame 64 while swimming")
        self.assertEqual(fx.get(0x012F), 0x0D, "Heart tick plays soft SFX3.$0D")
        self.assertGreater(fx.get(0x7ECF40), 0, "Heart tick sets OAM sparkle flash")
        self.assertEqual(fx.get(0x7ECF41), 0x06, "Heart Ring uses SP-3 pink/rose sparkle")

        # Next 5 frames must stay at $11 (no +4 burst!)
        for _ in range(5):
            fx.run_jsl("ExtraMasks_FrameTick")
        self.assertEqual(fx.get(0x7EF36D), 0x11)

        # Pause ($10=$0E) blocks Heart & Mana regen; dashing ($5D=$11) allows regen
        fx.put(0x10, 0x0E)
        for _ in range(64):
            fx.run_jsl("ExtraMasks_FrameTick")
        self.assertEqual(fx.get(0x7EF36D), 0x11, "Pause menu ($10=$0E) blocks passive ring regen")

        fx.put(0x10, 0x09); fx.put(0x5D, 0x11); fx.put(0x012F, 0)
        for _ in range(64):
            fx.run_jsl("ExtraMasks_FrameTick")
        self.assertEqual(fx.get(0x7EF36D), 0x12, "Dashing ($5D=$11) ticks Heart Ring smoothly")

        # 2. $07810C (MagicRings_CheckForHeart) does NOT double-tick when EXTRA_MASKS_DEFINED is active
        fx.put(0x1A, 0x00); fx.put(0xF5, 0x80)
        a_h, _, _ = fx.run_jsl("MagicRings_CheckForHeart", db=0x07)
        self.assertEqual(a_h & 0xFF, 0x80)
        self.assertEqual(fx.get(0x7EF36D), 0x12, "No double-tick at $07810C")

        # 3. RingSlot1 swap resets timers; Mana Ring ($08) ticks during swimming & Special OW ($10=$0B)
        fx.put(0x7ECF44, 50)
        fx.setup_gameplay(ring_id=0x08, module=0x0B, state=0x04, hp=0x28, max_hp=0x28, mp=0x10)
        fx.run_jsl("ExtraMasks_FrameTick")
        self.assertEqual(fx.get(0x7ECF44), 0, "Swapping RingSlot1 resets Heart timer")
        self.assertEqual(fx.get(0x7ECF1B), 1, "Mana timer resets cleanly then ticks frame 1")
        for _ in range(94):
            fx.run_jsl("ExtraMasks_FrameTick")
        self.assertEqual(fx.get(0x7EF36E), 0x10)
        fx.put(0x012F, 0)
        fx.run_jsl("ExtraMasks_FrameTick")
        self.assertEqual(fx.get(0x7EF36E), 0x11, "Mana Ring +1 MP on frame 96 in Special OW + swimming")
        self.assertEqual(fx.get(0x012F), 0x1D, "Mana tick plays SFX3.$1D")
        self.assertEqual(fx.get(0x7ECF41), 0x04, "Mana Ring uses SP-2 sapphire blue sparkle")

    def test_light_ring_threshold_wrap_guard_and_beam_glint(self):
        fx = self.make_fx()
        fx.run_jsl("ExtraMasks_ClearAll")

        # Below full HP (-1 heart) with L2 Sword -> fires beam (C=0) + triggers gold glint
        fx.setup_gameplay(ring_id=0x05, hp=0x18, max_hp=0x20, sword=2)
        _, c_fire, _ = fx.run_jsl("MagicRing_CheckForLight", a=0x1C, db=0x07)
        self.assertFalse(c_fire, "Light Ring allows beam at -1 heart")
        self.assertEqual(fx.get(0x7ECF40), 8)
        self.assertEqual(fx.get(0x7ECF41), 0x02)

        # At full HP -> fires beam (C=0) without unnecessary Light-ring bonus glint
        fx.put(0x7ECF40, 0); fx.put(0x7EF36D, 0x20)
        _, c_full, _ = fx.run_jsl("MagicRing_CheckForLight", a=0x1C, db=0x07)
        self.assertFalse(c_full)
        self.assertEqual(fx.get(0x7ECF40), 0)

        # At -2.5 hearts -> blocked (C=1) and no glint
        fx.put(0x7EF36D, 0x08)
        _, c_low, _ = fx.run_jsl("MagicRing_CheckForLight", a=0x1C, db=0x07)
        self.assertTrue(c_low)
        self.assertEqual(fx.get(0x7ECF40), 0)

        # MaxHP < 20 ($10) does not wrap negative; Fighter Sword ($7EF359=1) suppresses beam glint
        fx.setup_gameplay(ring_id=0x05, hp=0x08, max_hp=0x10, sword=1)
        _, c_nowrap, _ = fx.run_jsl("MagicRing_CheckForLight", a=0x0C, db=0x07)
        self.assertFalse(c_nowrap)
        self.assertEqual(fx.get(0x7ECF40), 0, "No beam glint with Fighter Sword L1")

    def test_blast_ring_bomb_and_bombchu_ember_burst_and_oam(self):
        fx = self.make_fx()
        fx.run_jsl("ExtraMasks_ClearAll")
        fx.setup_gameplay(ring_id=0x06)

        # 1. Ancilla $07 (Bomb & Bombchu) receives class $0D, captures world coords from $0FB6, queues SFX2.$2A
        fx.put(0x0FB6, 0x01)
        fx.put(0x0C04 + 1, 0x24); fx.put(0x0C18 + 1, 0x01)
        fx.put(0x0BFA + 1, 0x38); fx.put(0x0C0E + 1, 0x01)
        a_cls, _, _ = fx.run_jsl("MagicRing_CheckForBlast", x=0x07, db=0x06)
        self.assertEqual(a_cls & 0xFF, 0x0D)
        self.assertEqual(fx.get(0x7ECF45), 12)
        self.assertEqual((fx.get(0x7ECF46), fx.get(0x7ECF47)), (0x24, 0x01))
        self.assertEqual((fx.get(0x7ECF48), fx.get(0x7ECF49)), (0x38, 0x01))
        self.assertEqual(fx.get(0x012E), 0x2A)

        # Arrow ($09) keeps vanilla class $06
        a_arr, _, _ = fx.run_jsl("MagicRing_CheckForBlast", x=0x09, db=0x06)
        self.assertEqual(a_arr & 0xFF, 0x06)

        # RenderOam draws 4 expanding 8x8 spr07 ($C7/$D7) embers in Region C & preserves DP $00..$0F
        sentinels = {i: 0xA0 + i for i in range(16)}
        for k, v in sentinels.items():
            fx.put(k, v)
        fx.reset_oam()
        fx.run_jsl("ExtraMasks_RenderOam", db=0x0D)
        for k, v in sentinels.items():
            self.assertEqual(fx.get(k), v, f"RenderOam clobbered DP ${k:02X}")
        self.assertEqual(fx.oam_regions, ["oam_c"])
        embers = fx.read_oam()
        self.assertEqual(len(embers), 4)
        self.assertEqual({e[2] for e in embers}, {0xCF, 0xC7})
        self.assertTrue(all((e[3] & 0x0E) == 0x02 for e in embers), "Blast fire embers must use SP-1 Gold/Orange ($02), never SP-2 Blue")

        # 2. Empty-room Bombchu/Bomb detonation ($0C4A==7, $0C5E==1) triggers burst in FrameTick
        fx.run_jsl("ExtraMasks_ClearAll")
        fx.setup_gameplay(ring_id=0x06)
        fx.put(0x0C4A + 0, 0x07); fx.put(0x0C5E + 0, 0x01)
        fx.put(0x0C04 + 0, 0x10); fx.put(0x0C18 + 0, 0x01)
        fx.put(0x0BFA + 0, 0x20); fx.put(0x0C0E + 0, 0x01)
        fx.run_jsl("ExtraMasks_FrameTick")
        self.assertEqual(fx.get(0x7ECF45), 12, "FrameTick triggers full 12-frame burst for RenderOam")
        self.assertEqual(fx.get(0x012E), 0x2A)

    def test_charge_whisp_clear_all_and_vasu_sfx(self):
        fx = self.make_fx()
        fx.run_jsl("ExtraMasks_ClearAll")

        # 1. Charge Ring ($09): 1-shot SFX3.$2A + double sparkle on $30, latch clears when $79 < $30
        fx.setup_gameplay(ring_id=0x09)
        fx.run_jsl("ExtraMasks_FrameTick")  # latch Ring_PrevEquipped = $09
        fx.put(0x79, 0x2E); fx.put(0x012F, 0)
        a_chg, _, _ = fx.run_jsl("ChargeRing_TickSpinCharge")
        self.assertEqual(a_chg & 0xFF, 0x30)
        self.assertEqual(fx.get(0x7ECF4A), 1)
        self.assertEqual(fx.get(0x7ECF40), 12)
        self.assertEqual(fx.get(0x7ECF41), 0x02)
        self.assertEqual(fx.get(0x012F), 0x2A)

        # RenderOam draws 2 orbiting 8x8 spr07 ($C7/$D7) sparkles around Link
        fx.reset_oam()
        fx.run_jsl("ExtraMasks_RenderOam", db=0x0D)
        sparkles = fx.read_oam()
        self.assertEqual(len(sparkles), 2)
        self.assertEqual({s[2] for s in sparkles}, {0xC7, 0xD7})

        # While still holding >= $30, chime stays latched; releasing ($79=0) clears latch in FrameTick
        fx.put(0x012F, 0)
        fx.run_jsl("ExtraMasks_FrameTick")
        self.assertEqual(fx.get(0x7ECF4A), 1)
        fx.put(0x79, 0x00)
        fx.run_jsl("ExtraMasks_FrameTick")
        self.assertEqual(fx.get(0x7ECF4A), 0)

        # 2. Whisp Ring ($0A): cures BOTH $03F5 and $03F6 (even when $03F6==0!) + gated SFX3.$30
        fx.setup_gameplay(ring_id=0x0A)
        fx.put(0x03F5, 0x80); fx.put(0x03F6, 0x00); fx.put(0x7ECF42, 0); fx.put(0x012F, 0)
        fx.run_jsl("ExtraMasks_FrameTick")
        self.assertEqual((fx.get(0x03F5), fx.get(0x03F6)), (0, 0))
        self.assertEqual(fx.get(0x012F), 0x30)
        self.assertEqual(fx.get(0x7ECF40), 10, "Ward sparkle starts full 10-frame cue for RenderOam")

        # 3. ExtraMasks_ClearAll zeroes only the rings ($7ECF40..$7ECF4A). The Goron tail
        #    ($7ECF4B..$7ECF4F) belongs to Goron_ClearState, which sets Goron_UploadedFrame
        #    ($7ECF4C) to $FF; this fixture has no Goron mask, so the tail must stay untouched.
        #    FierceDeity_SwordActive ($7ECF2F) stays too.
        fx.put(0x7ECF2F, 0x01)
        fx.put(0x7ECF40, 0x09); fx.put(0x7ECF4A, 0x01); fx.put(0x7ECF4C, 0x5A); fx.put(0x7ECF4F, 0x77)
        fx.run_jsl("ExtraMasks_ClearAll")
        self.assertEqual(fx.get(0x7ECF2F), 0x01)
        for addr in range(0x7ECF40, 0x7ECF4B):
            self.assertEqual(fx.get(addr), 0x00, f"ClearAll left ${addr:06X}")
        self.assertEqual((fx.get(0x7ECF4C), fx.get(0x7ECF4F)), (0x5A, 0x77), "ClearAll wrote the Goron tail")

        # 4. Vasu appraisal queues SFX3.$0F celebration chime & dead code is gone from source
        fx.put(0x7EF3A1, 0x20); fx.put(0x7EF3A2, 0x00); fx.put(0x0D80, 2); fx.put(0x012F, 0)
        fx.run_jsl("Vasu_AppraiseRing_Entry", x=0, db=0x30)
        self.assertEqual(fx.get(0x012F), 0x0F)
        self.assertEqual(fx.get(0x7EF3A2), 0x20)
        vasu_src = (ROOT / "Sprites/NPCs/vasu.asm").read_text()
        self.assertNotIn(".appraise_me", vasu_src)
        self.assertNotIn(".no_rings_yet", vasu_src)


if __name__ == "__main__":
    unittest.main()

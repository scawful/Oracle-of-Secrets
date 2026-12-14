#!/usr/bin/env python3
"""Compiled 65816 LakeSNES verification for Lane 2: 3x3 Equipment Masks & Rings.

Assembles real Core/Generated/extra_mask_sheets.asm (Banks $7B..$7D) +
Masks/extra_masks.asm (Bank $6C:D000..$6C:FFFF) and runs real 65816 code covering:
  - Equipment 3x3 slot helpers (slots 29..34: ownership, 2x2 icon tilemaps,
    14-tile footer names, Row-23 ring descriptions)
  - 9 unique top-left ring corner crests ($09C/$0BF/$0CF/$0D7/$129/$12A/$148/$16E/$16F)
  - ExtraMasks_BindingGet (BoundMask 7..9) & ExtraMasks_ApplyPalette ($BC=$7B..$7D)
  - Goron Mask ($0B): replaces Stalfos Mask (`$7EF466`) in Bank $7B with 54 full
    32x32 4BPP frames, B-button L->R alternating Punch combo (4/6 dmg + switch
    flip), Y-hold Curl -> Roll ($28) -> 36f momentum Spiked Roll ($36, 8 dmg,
    1 MP/16f drain, contact armor) -> wall Bonk -> Uncurl, Goron_DrawPose 4x 16x16
    OAM, and Goron_LinkDmaPrefix NMI VRAM streamer
  - Frog Mask ($0C): shallow-water wet stride ($0351=1 -> full speed),
    Elastic Tongue Lash (SFX2.0A whip, pickup pull SFX3.0B, crystal switch SFX3.25,
    enemy stun+nudge SFX2.28)
  - Fierce Deity Mask ($0D): +$10 melee boost (clamped <=$E8, preserves $00/$E9+),
    4 MP Double Helix Energy Beam at ANY HP (SFX2.37 Master Sword beam, 8 dmg SFX3.08)
  - Mana Ring ($08): +1 MP every 96 frames up to $80
  - Charge Ring ($09): 2x spin charge ($79) landing squarely on $30 trigger
  - Whisp Ring ($0A): immune to Antifairy drain, BunnyBeam curse, Spike Blocks,
    and suppresses $03F6 jinx timer
  - ExtraRings_GrantUnfoundEx deterministic grant into FOUNDRINGS_EX ($7EF469)
  - ExtraMasks_RenderOam post-Ancilla Region D OAM + full DP ($00..$0F) preservation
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
STUB_GET_RANDOM_INT = 0x0DBA71
STUB_DASH_DUST = 0x098FBA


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

    # Exact vanilla hook preimages asserted by Masks/extra_masks.asm
    put_rom(0x06F3DB, bytes.fromhex("AD 1F 03 0D 7B 03"))
    put_rom(0x07E2AB, bytes.fromhex("A5 5E 85 00 AD 51 03"))
    put_rom(0x079E4C, bytes.fromhex("E6 79 A5 79"))
    put_rom(0x06A522, bytes.fromhex("AF 6E F3 7E"))
    put_rom(0x1D863A, bytes.fromhex("9E D0 0D A9 80"))
    put_rom(0x00D2FC, bytes.fromhex("E2 30 AB 6B"))
    put_rom(0x1BED24, bytes.fromhex("E2 30 E6 15 6B"))
    put_rom(0x0DACE0, bytes.fromhex("AF 59 F3 7E"))
    put_rom(0x0DA5DB, bytes.fromhex("A5 5D 29 FF 00"))

    # Ancilla_TileCollisionBehaviorClass1.interaction ($088853): tile $01 = solid wall ($01),
    # tile $08 = water ($08, passable by magic), tile $20 = pit ($00, passable by magic).
    tile_tbl = bytearray(256)
    tile_tbl[0x01] = 0x01
    tile_tbl[0x08] = 0x08
    tile_tbl[0x20] = 0x00
    put_rom(0x088853, bytes(tile_tbl))

    vasu_appraise_body = _extract_brace_block(ROOT / "Sprites/NPCs/vasu.asm", "Vasu_AppraiseRing")
    grant_unfound_body = _extract_brace_block(ROOT / "Items/magic_rings.asm", "MagicRing_GrantUnfound")

    cut_bush_body = _extract_brace_block(ROOT / "Masks/form_abilities.asm", "FormAbilities_CutBushAt")

    rom_path = folder / "fixture.sfc"
    rom_path.write_bytes(image)
    asm = folder / "fixture.asm"
    asm.write_text(f"""lorom
!DISABLE_SPRITES = 1 ; this mask-only fixture omits the Dodongo sprite bank
function menu_offset(r, c) = (r*64)+(c*2)

MagicPower = $7EF36E
FOUNDRINGS = $7EF3A1
MAGICRINGS = $7EF3A2
RingSlot1  = $7EF3A3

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
  LDA.b #<action> : STA.w SprAction, X
endmacro
macro ShowUnconditionalMessage(message_id)
  LDY.b #(<message_id>)>>8
  LDA.b #<message_id>
  JSL Sprite_ShowMessageUnconditional
endmacro

; Equipment tilemap offset table (slots 0..34 matching Menu/menu_equipment.asm)
org $2DF000
Menu_Equipment_Pos:
  fillword $0000 : fill 29*2
  dw menu_offset(10,8), menu_offset(16,5), menu_offset(16,8)
  dw menu_offset(16,14), menu_offset(16,17), menu_offset(16,20)

; Stubs for vanilla jump targets of WhispRing JML hooks
org $06A526 : LDA.b #$55 : RTL  ; vanilla drain continuation sentinel
org $06A538 : LDA.b #$AA : RTL  ; .dont_drain_magic sentinel
org $1D863F : LDA.b #$55 : RTL  ; vanilla bunny-beam curse sentinel
org $1D8647 : LDA.b #$AA : RTL  ; .no_hit blocked sentinel

; Effect spawners in the base game. The mask-only ROM has no ancilla engine.
org $098FBA : RTL  ; roll dust
org $099395 : RTL  ; punch impact

; Stubs intercepted by LakeSNES fixture
org ${STUB_OAM_B:06X} : RTL
org ${STUB_OAM_C:06X} : RTL
org ${STUB_OAM_D:06X} : RTL
org ${STUB_SHOW_MSG_UNCOND:06X}
Sprite_ShowMessageUnconditional:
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

org $008A12
VanillaLinkDma_Stub:
  RTL
org $008ADB
VanillaLinkDmaTail_Stub:
  RTL
org $0DAA18
LinkOAM_RunFinalAdjustments:
  RTL
org $1BBD7A
Test_OverworldTileAction:
  RTL
!Form_OWTileAct = Test_OverworldTileAction
org $6EE2FE
LooseRubble_Punch:  ; mask-only fixture has no dungeon objects
  RTL
org $6EE300
FormAbilities_CutBushAt:
{{{cut_bush_body}
}}
FormAbilities_CutBushAt_Long:
  JSR FormAbilities_CutBushAt
  RTL
D6CrewSystems_ExpressLeverOn:  ; mask-only fixture has no D6 crew systems: refuse
  CLC
  RTL
D6CrewSystems_ExpressLeverOff:
  RTL
D6FormSwitch_PunchGuard:  ; no stakes/bumpers here: every $AF is an ordinary lever
  CLC
  RTL

incsrc "{(ROOT / 'Core/Generated/extra_mask_sheets.asm').as_posix()}"
!FORM_ABILITIES_DEFINED = 1
!EXTRA_MASKS_DEFINED = 1
incsrc "{(ROOT / 'Masks/goron_mask.asm').as_posix()}"
incsrc "{(ROOT / 'Masks/extra_masks.asm').as_posix()}"

org $30F800
Goron_DrawPose_TestEntry:
{{
  JSL Goron_DrawPose_Inner
  RTL
}}
Goron_DrawPose_Inner:
{{
  JML Goron_DrawPose
}}

; Extracted Vasu_AppraiseRing & MagicRing_GrantUnfound compiled against real ExtraMasks
!EQUIP_EXTRA_SRAM_DEFINED = 1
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
MagicRing_GrantUnfound:
{{
{grant_unfound_body}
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


class ExtraMasksFixture(Fixture):
    def __init__(self, lib, rom: bytes, labels: dict[str, int]):
        super().__init__(lib, rom, labels)
        self.stubs = {
            STUB_DASH_DUST: "dash_dust",
            STUB_OAM_B: "oam_b",
            STUB_OAM_C: "oam_c",
            STUB_OAM_D: "oam_d",
            STUB_LOAD_SP7: "load_sp7",
            STUB_GET_TILE_ATTR: "get_tile_attr",
            STUB_DECOMP_SWORD: "decomp_sword",
            STUB_LOAD_SWORD_PAL: "load_sword_pal",
            STUB_SHOW_MSG_UNCOND: "show_msg",
            STUB_GET_RANDOM_INT: "rng",
        }
        self.oam_records: list[tuple[int, int, int]] = []
        self.oam_regions: list[str] = []
        self.sp7_calls: list[tuple[int, int]] = []
        self.msg_calls: list[int] = []
        self.decomp_sword_calls: int = 0
        self.load_sword_pal_calls: int = 0
        self.tile_attr_fn = None
        self._oam_d_off = 0x0030
        self.cpu.db = 0x07

    def stub(self, name: str):
        if name == "dash_dust":
            assert self.cpu.a & 0xFF == 0x1E and self.cpu.y == 0
            self.calls.append(name)
        elif name in ("oam_b", "oam_c", "oam_d"):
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
        elif name == "load_sp7":
            self.sp7_calls.append((self.cpu.a & 0xFF, self.cpu.x & 0xFFFF))
        elif name == "get_tile_attr":
            y16 = self.word16(0x00)
            x16 = self.word16(0x02)
            floor = self.cpu.a & 0xFF
            tile = self.tile_attr_fn(x16, y16, floor) if self.tile_attr_fn else 0x00
            self.cpu.a = tile & 0xFF
            # Mimic vanilla Sprite_GetTileAttr clobbering DP $00..$07 to prove preservation!
            for zp in range(8):
                self.put(zp, 0xEE)
        elif name == "decomp_sword":
            self.decomp_sword_calls += 1
            self.put(0x7E9000, 0x5A)
            self.put(0x7E92FF, 0xA5)
        elif name == "load_sword_pal":
            self.load_sword_pal_calls += 1
            self.set_word(0x7EC6B2, 0x1111)
            self.set_word(0x7EC6B4, 0x2222)
            self.set_word(0x7EC6B6, 0x3333)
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

    def word16(self, addr: int) -> int:
        return self.get(addr) | (self.get(addr + 1) << 8)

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

    def setup_link(self, mask: int = 0, x: int = 0x0100, y: int = 0x0100, facing: int = 6,
                   module: int = 0x07, indoors: int = 1, room: int = 0x0042, mp: int = 0x40):
        self.put(0x02B2, mask)
        self.put(0x10, module)
        self.put(0x11, 0x00)
        self.put(0x1B, indoors)
        self.put(0xA0, room & 0xFF)
        self.put(0x8A, room & 0xFF)
        self.set_word(0x22, x); self.set_word(0x20, y)
        self.set_word(0xE2, max(0, x - 0x60)); self.set_word(0xE8, max(0, y - 0x60))
        self.put(0x2F, facing)
        self.put(0xEE, 0)
        self.put(0x5D, 0); self.put(0x46, 0); self.put(0x6C, 0)
        self.put(0x7EF36E, mp)

    def place_sprite(self, slot: int, stype: int, x: int, y: int, state: int = 9,
                     hp: int = 10, floor: int = 0, nbroam: int = 2, gfxprops: int = 0):
        self.put(0x0DD0 + slot, state)
        self.put(0x0E20 + slot, stype)
        self.put(0x0D10 + slot, x & 0xFF); self.put(0x0D30 + slot, (x >> 8) & 0xFF)
        self.put(0x0D00 + slot, y & 0xFF); self.put(0x0D20 + slot, (y >> 8) & 0xFF)
        self.put(0x0E50 + slot, hp)
        self.put(0x0F20 + slot, floor)
        self.put(0x0E40 + slot, nbroam)
        self.put(0x0E60 + slot, gfxprops)


class TestEquipMasksAndRings(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="oos-lane2-cpu-")
        lib = load_lakesnes_lib(lakesnes=find_lakesnes(), root=ROOT, cpu_cls=Cpu)
        assert lib is not None
        cls.lib = lib
        cls.rom, cls.labels = _assemble(Path(cls.tmp.name))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def make_fx(self) -> ExtraMasksFixture:
        fx = ExtraMasksFixture(self.lib, self.rom, self.labels)
        self.addCleanup(fx.close)
        return fx

    def test_equipment_3x3_ownership_icons_names_and_ring_descriptions(self):
        fx = self.make_fx()
        # Unowned -> 0
        for slot in range(0x1D, 0x23):
            a, _, z = fx.run_jsl("EquipExt_Owned", a=slot, db=0x2D)
            self.assertEqual(a & 0xFF, 0)
            self.assertTrue(z)

        # Grant all 3 masks + 3 EX rings
        fx.put(0x7EF466, 1); fx.put(0x7EF467, 1); fx.put(0x7EF468, 1)
        fx.put(0x7EF46A, 0x07)
        for slot in range(0x1D, 0x23):
            a, _, z = fx.run_jsl("EquipExt_Owned", a=slot, db=0x2D)
            self.assertEqual(a & 0xFF, 1)
            self.assertFalse(z)

        # Icon draws write the Goron and ring tilemap words at their Equipment positions
        fx.run_jsl("EquipExt_DrawSlotIcon", a=1, y=0x1D, db=0x2D)
        self.assertEqual(fx.word16(0x1108 + (10 * 64) + (8 * 2)), 0x281C)   # Goron TL
        fx.run_jsl("EquipExt_DrawSlotIcon", a=1, y=0x20, db=0x2D)
        self.assertEqual(fx.word16(0x1108 + (16 * 64) + (14 * 2)), 0x3D48)  # Mana Ring TL ($148)
        fx.run_jsl("EquipExt_DrawSlotIcon", a=1, y=0x21, db=0x2D)
        self.assertEqual(fx.word16(0x1108 + (16 * 64) + (17 * 2)), 0x356E)  # Charge Ring TL ($16E)
        fx.run_jsl("EquipExt_DrawSlotIcon", a=1, y=0x22, db=0x2D)
        self.assertEqual(fx.word16(0x1108 + (16 * 64) + (20 * 2)), 0x2D6F)  # Whisp Ring TL ($16F)

        # Footer name + Row 23 description for Row 3 Ring (Mana Ring slot 32=$20 & Whisp Ring slot 34=$22)
        fx.put(0x020B, 0x20)
        fx.run_jsl("EquipExt_DrawNameAndDesc", db=0x2D)
        self.assertEqual(fx.word16(0x1692 + 4), 0x255C)  # 'M' of __MANA_RING___
        self.assertEqual(fx.word16(0x1000 + (23 * 64) + (7 * 2) + 4), 0x2561)  # 'R' of __REGENERATES_MP__
        fx.put(0x020B, 0x22)
        fx.run_jsl("EquipExt_DrawNameAndDesc", db=0x2D)
        self.assertEqual(fx.word16(0x1000 + (23 * 64) + (7 * 2) + 0), 0x255D)  # 'N' of NO_CURSE_OR_SPIKES
        self.assertEqual(fx.word16(0x1000 + (23 * 64) + (7 * 2) + 4), 0x20F5)  # '_' after NO
        self.assertEqual(fx.word16(0x1000 + (23 * 64) + (7 * 2) + 34), 0x2562) # 'S' at end of NO_CURSE_OR_SPIKES

        # Verify RingGFX in Menu/menu_gfx_table.asm carries all 6 legacy unique crests!
        gfx_txt = (ROOT / "Menu/menu_gfx_table.asm").read_text()
        for word in ("$249C", "$2CBF", "$24CF", "$28D7", "$3529", "$212A"):
            self.assertIn(word, gfx_txt, f"Missing legacy unique ring crest word {word}")

    def test_binding_get_and_palette_bank_dispatch_7b_7c_7d(self):
        fx = self.make_fx()
        for bind_id, sram_addr, mask_id, exp_bank in (
            (7, 0x7EF466, 0x0B, 0x7B),
            (8, 0x7EF467, 0x0C, 0x7C),
            (9, 0x7EF468, 0x0D, 0x7D),
        ):
            a0, _, _ = fx.run_jsl("ExtraMasks_BindingGet", a=bind_id)
            self.assertEqual(a0 & 0xFF, 0)
            fx.put(sram_addr, 1)
            a1, _, _ = fx.run_jsl("ExtraMasks_BindingGet", a=bind_id)
            self.assertEqual(a1 & 0xFF, bind_id)
            fx.sp7_calls.clear()
            fx.run_jsl("ExtraMasks_ApplyPalette", a=mask_id, db=0x3A)
            self.assertEqual(fx.get(0xBC), exp_bank)
            self.assertEqual(fx.sp7_calls, [(exp_bank, 0xF000)])

    def test_goron_roll_dust_requires_dry_movement_and_a_free_slot(self):
        for state, moved, wet, full, frame, expected in (
            (2, True, False, False, 8, 1), (3, True, False, False, 8, 1),
            (2, False, False, False, 8, 0), (2, True, True, False, 8, 0),
            (2, True, False, True, 8, 0), (2, True, False, False, 9, 0),
        ):
            with self.subTest(state=state, moved=moved, wet=wet, full=full, frame=frame):
                fx = self.make_fx()
                fx.setup_link(mask=0x0B)
                fx.put(0x7EF466, 1)
                for name, value in (("Goron_RollState", state), ("Goron_RollTimer", 4),
                                    ("Goron_AreaKey", 0x42), ("Goron_PrevX", int(moved)),
                                    ("Goron_PrevY", 0)):
                    fx.put(fx.addr(name), value)
                fx.put(0xF0, 0x40)
                fx.put(0x1A, frame)
                fx.put(0x0351, int(wet))
                if full:
                    for i in range(5):
                        fx.put(0x0C4A + i, 0x0A)
                fx.run_jsl("ExtraMasks_YActionTick")
                self.assertEqual(fx.calls.count("dash_dust"), expected)

    def test_goron_overworld_punch_keeps_its_world_position(self):
        for facing, dx, dy in ((0, 0, -18), (2, 0, 16), (4, -16, 0), (6, 16, 0)):
            with self.subTest(facing=facing):
                fx = self.make_fx()
                x, y = 0x0CF0, 0x0DD0
                fx.setup_link(mask=0x0B, x=x, y=y, facing=facing, module=9, indoors=0)
                fx.put(0x7EF466, 1)
                fx.place_sprite(0, 0x41, x + dx, y + dy, hp=12)
                fx.place_sprite(1, 0x41, x - dx, y - dy, hp=12)
                fx.put(0xF4, 0x80)
                fx.run_jsl("Goron_HandleBButton")
                fx.put(0xF4, 0)
                for _ in range(14):
                    fx.run_jsl("ExtraMasks_FrameTick")
                self.assertEqual(fx.get(0x0E50), 8)
                self.assertEqual(fx.get(0x0E51), 12)

    def test_mask_crystal_hit_enters_the_post_flip_cooldown(self):
        fx = self.make_fx()
        slot = 2
        timer = 0x0EA0 + slot
        for indoors in (0, 1):
            for color in (0, 1):
                with self.subTest(indoors=indoors, color=color):
                    fx.put(0x1B, indoors)
                    fx.put(0x11, 0)
                    fx.put(0x012F, 0)
                    fx.put(0x7EC172, color)
                    fx.put(timer, 0)
                    fx.run_jsl("ExtraMasks_FlipCrystalSwitch_Long", y=slot, db=0x7E)
                    self.assertEqual(fx.get(0x7EC172), color ^ 1)
                    self.assertEqual(fx.get(0x11), 0x16 if indoors else 0)
                    self.assertEqual(fx.get(0x012F), 0x25)
                    # Sprite $1E toggles again if its countdown reaches $0B.
                    self.assertEqual(fx.get(timer), 0x0A)

                    fx.put(0x012F, 0)
                    fx.run_jsl("ExtraMasks_FlipCrystalSwitch_Long", y=slot, db=0x7E)
                    self.assertEqual(fx.get(0x7EC172), color ^ 1)
                    self.assertEqual(fx.get(timer), 0x0A)
                    self.assertEqual(fx.get(0x012F), 0)

    def test_tempest_hits_each_crystal_slot_once_per_cast(self):
        fx = self.make_fx()
        fx.setup_link(mask=0x0D)
        fx.put(0x7EF468, 1)
        slots = (2, 11)
        fx.place_sprite(2, 0x1E, 0x0100, 0x00EE)
        fx.place_sprite(11, 0x1E, 0x0112, 0x0100)

        for cast in range(2):
            fx.put(0xF4, 0x40)
            fx.run_jsl("ExtraMasks_YActionTick")
            for tick in range(46):
                fx.run_jsl("ExtraMasks_FrameTick")
                self.assertEqual(fx.get(0x7EC172), 0)
                self.assertEqual(fx.get(0x11), 0, "Two simultaneous flips require zero peg swaps")
                for slot in slots:
                    with self.subTest(cast=cast, tick=tick, slot=slot):
                        self.assertEqual(fx.get(0x0EA0 + slot), 0x0A if tick == 0 else 0)
                    # Make the slot available again even while the same spin overlaps it.
                    fx.put(0x0EA0 + slot, 0)
                fx.put(0x11, 0)

    def test_goron_mask_punch_combo_roll_spikes_and_bonk(self):
        fx = self.make_fx()
        fx.setup_link(mask=0x0B, x=0x0100, y=0x0100, facing=0, mp=0x10)  # Up facing
        fx.put(0x7EF466, 1)
        fx.run_jsl("ExtraMasks_ClearAll")

        # 1. Grounded idle: contact damage NOT blocked (armor only active in Spiked Roll state 3)
        fx.place_sprite(0, 0x41, 0x0100, 0x00EC, state=9, hp=12)
        a_idle, _, _ = fx.run_jsl("ExtraMasks_ContactDamageGuard", x=0, db=0x06)
        self.assertEqual(a_idle & 0xFF, 0)

        # 2. B press starts Punch #1 (L hand, 14f, SFX2.02) and hits Soldier at -Y for 4 dmg!
        fx.put(0xF4, 0x80); fx.put(0x012E, 0); fx.put(0x012F, 0)
        fx.run_jsl("Goron_HandleBButton", db=0x07)
        self.assertEqual(fx.get(0x7ECF00), 14)
        self.assertEqual(fx.get(0x7ECF01) & 1, 0)
        self.assertEqual(fx.get(0x012E), 0x02)
        fx.put(0xF4, 0x00)
        for _ in range(7):  # reaches strike window (timer=7)
            fx.run_jsl("ExtraMasks_FrameTick")
        self.assertEqual(fx.get(0x0E50 + 0), 8, "First punch must deal 4 dmg (12->8)")
        self.assertEqual(fx.get(0x012F), 0x08)

        # Drain rest of punch timer, chain B punch #2 inside combo window -> toggles R hand, deals 6 dmg!
        for _ in range(7):
            fx.run_jsl("ExtraMasks_FrameTick")
        self.assertEqual(fx.get(0x7ECF00), 0)
        fx.put(0x0EA0 + 0, 0)  # clear sprite i-frame recoil for follow-up test
        fx.put(0xF4, 0x80)
        fx.run_jsl("Goron_HandleBButton", db=0x07)
        self.assertEqual(fx.get(0x7ECF01) & 1, 1, "Combo B press must alternate to R hand")
        fx.put(0xF4, 0x00)
        for _ in range(7):
            fx.run_jsl("ExtraMasks_FrameTick")
        self.assertEqual(fx.get(0x0E50 + 0), 2, "Combo punch must deal 6 dmg (8->2)")

        # Clear remaining punch before Roll test
        for _ in range(10):
            fx.run_jsl("ExtraMasks_FrameTick")

        # 3. Y press -> Curl (state 1, 8f, vel=0, SFX2.$21) -> Roll (state 2, vel=$28, SFX2.$22) -> 36f momentum Spiked Roll (state 3, vel=$36, 1 MP, SFX2.$37)
        fx.put(0xF4, 0x40); fx.put(0xF0, 0x40); fx.put(0x012E, 0); fx.put(0x012F, 0)
        fx.run_jsl("ExtraMasks_YActionTick")
        self.assertEqual(fx.get(0x7ECF03), 1, "Y press enters Curl (state 1)")
        self.assertEqual(fx.get(0x012E), 0x21, "Curl start plays SFX2.$21 tuck thud")
        a_curl, _, _ = fx.run_jsl("Goron_GetSubVel", x=0)
        self.assertEqual(a_curl & 0xFF, 0x00, "Curl freezes ground velocity")
        fx.put(0xF4, 0x00); fx.put(0x012E, 0)
        for f in range(8):
            fx.word(0x20, 0x0100 - f * 2)  # simulated forward movement
            fx.run_jsl("ExtraMasks_YActionTick")
        self.assertEqual(fx.get(0x7ECF03), 2, "After 8f curl transitions to Unspiked Roll (state 2)")
        self.assertEqual(fx.get(0x012E), 0x22, "Roll launch plays SFX2.$22 heavy rock roll")
        a_roll, _, _ = fx.run_jsl("Goron_GetSubVel", x=0)
        self.assertEqual(a_roll & 0xFF, 0x28, "Unspiked roll velocity must be $28")

        # Advance 37 rolling ticks while moving to build full momentum and erupt Spikes (costs 1 MP: 16->15)
        fx.put(0x012E, 0)
        for f in range(37):
            fx.word(0x20, 0x00EE - f)
            fx.run_jsl("ExtraMasks_YActionTick")
        self.assertEqual(fx.get(0x7ECF03), 3, "36f roll momentum must erupt Spiked Roll (state 3)")
        self.assertEqual(fx.get(0x012E), 0x37, "Spike eruption must play SFX2.$37 (Spin charged), never SFX2.$27 (Fainting)")
        self.assertEqual(fx.get(0x7EF36E), 0x0F, "Spike eruption consumes 1 MP")
        a_spike, _, _ = fx.run_jsl("Goron_GetSubVel", x=0)
        self.assertEqual(a_spike & 0xFF, 0x36, "Spiked roll velocity must be $36")

        # Spiked Roll grants contact armor via ExtraMasks_ContactDamageGuard!
        a_armor, _, z_arm = fx.run_jsl("ExtraMasks_ContactDamageGuard", x=0, db=0x06)
        self.assertEqual(a_armor & 0xFF, 1)
        self.assertFalse(z_arm)

        # 4. Stall position for 2 consecutive frames at wall ($00B0) -> triggers Bonk recoil (state 4, SFX3.03)
        fx.word(0x20, 0x00B0); fx.put(0x012F, 0)
        fx.run_jsl("ExtraMasks_YActionTick")  # moves CA->B0, sets PrevY=$B0
        fx.run_jsl("ExtraMasks_YActionTick")  # stall #1
        fx.run_jsl("ExtraMasks_YActionTick")  # stall #2 -> triggers Bonk
        self.assertEqual(fx.get(0x7ECF03), 4, "2-frame wall stall must trigger Bonk (state 4)")
        self.assertEqual(fx.get(0x012F), 0x03, "Wall bonk plays SFX3.03")

        # 5. Verify 16-bit signed shake ($FFFE / $0002) during Bonk recoil and clean zero on end
        seen_bonk_shakes: set[int] = set()
        for step in range(12):
            if fx.get(0x7ECF03) == 0:
                break
            fx.word(0x20, 0x00B1 + step)  # simulated recoil backward so rear stall doesn't abort
            fx.run_jsl("ExtraMasks_YActionTick")
            sy_lo, sy_hi = fx.get(0x011C), fx.get(0x011D)
            expected_hi = 0xFF if sy_lo >= 0x80 else 0x00
            self.assertEqual(sy_hi, expected_hi, f"Un-sign-extended shake ${sy_hi:02X}{sy_lo:02X}")
            if fx.get(0x7ECF03) == 4:
                seen_bonk_shakes.add((sy_hi << 8) | sy_lo)
        self.assertIn(0xFFFE, seen_bonk_shakes, "Bonk must emit 16-bit sign-extended -2 px ($FFFE)")
        self.assertIn(0x0002, seen_bonk_shakes, "Bonk must emit +2 px ($0002)")
        self.assertEqual(fx.get(0x7ECF03), 0, "Bonk recoil must finish cleanly back to Idle (0)")
        self.assertEqual(
            (fx.get(0x011A), fx.get(0x011B), fx.get(0x011C), fx.get(0x011D)),
            (0, 0, 0, 0),
            "All 4 shake bytes clear cleanly after Bonk finishes",
        )

    def test_frog_mask_wet_stride_and_elastic_tongue_lash_pickup_and_stun(self):
        fx = self.make_fx()
        fx.setup_link(mask=0x0C, x=0x0100, y=0x0100, facing=4)  # Left (tests REP #$20 dir fix!)
        fx.put(0x7EF467, 1)
        fx.run_jsl("ExtraMasks_ClearAll")

        # 1. Shallow-water slosh ($0351=1) suppressed to 0 (Z=1) while wearing Frog Mask
        fx.put(0x5E, 0x18); fx.put(0x0351, 0x01)
        a_wet, _, z_wet = fx.run_jsl("FrogMask_WetStrideCheck")
        self.assertEqual(a_wet & 0xFF, 0)
        self.assertTrue(z_wet)

        # 2. Tongue lash Left -> SFX2.0A (Hookshot whip), grabs Rupee pickup at x=$00E8 -> SFX3.0B + pulls to Link!
        fx.place_sprite(0, 0xD9, 0x00E8, 0x0104, state=9, hp=1)
        fx.put(0xF4, 0x40); fx.put(0x012E, 0); fx.put(0x012F, 0)
        fx.run_jsl("ExtraMasks_YActionTick")
        self.assertEqual(fx.get(0x7ECF09), 1)
        self.assertEqual(fx.get(0x012E), 0x0A, "Frog Tongue Lash must play SFX2.0A (Hookshot whip)")

        # RenderOam draws mouth-anchored glossy tongue segments in Region C (Left) and preserves DP $00..$0F!
        sentinels = {i: 0xC0 + i for i in range(16)}
        for k, v in sentinels.items():
            fx.put(k, v)
        fx.reset_oam()
        fx.run_jsl("ExtraMasks_RenderOam", db=0x0D)
        for k, v in sentinels.items():
            self.assertEqual(fx.get(k), v, f"ExtraMasks_RenderOam clobbered DP ${k:02X}")
        self.assertEqual(fx.oam_regions, ["oam_c"], "Left/Down/Right tongue must draw in Region C over mouth")
        oam_l = fx.read_oam()
        self.assertGreaterEqual(len(oam_l), 1)
        self.assertEqual(oam_l[-1][2], 0x09, "Horizontal tongue tip uses tile $09")
        self.assertEqual(oam_l[-1][3], 0x72, "Left tongue tip uses prio 3 + H-flip + OAM Pal 1 pink ($72)")

        for _ in range(16):
            fx.run_jsl("ExtraMasks_FrameTick")
        self.assertEqual(fx.get(0x012F), 0x0B, "Tongue pickup grab must play SFX3.0B")
        self.assertEqual(fx.get(0x0D10 + 0), 0x00, "Grabbed rupee delivered to Link X ($0100)")
        self.assertEqual(fx.get(0x0D30 + 0), 0x01)
        self.assertEqual(fx.get(0x02E4), 0, "Stance unlocks cleanly after tongue finishes")

        # 3. Tongue lash enemy stun -> SFX2.28 (SpriteModule_Stunned) + SprState=$0B + nudge Left!
        fx.put(0x7ECF10, 0)  # clear cooldown
        fx.place_sprite(1, 0x41, 0x00EC, 0x0104, state=9, hp=8)
        fx.put(0xF4, 0x40); fx.put(0x012E, 0)
        fx.run_jsl("ExtraMasks_YActionTick")
        for _ in range(6):
            fx.run_jsl("ExtraMasks_FrameTick")
        self.assertEqual(fx.get(0x0DD0 + 1), 0x0B, "Tongue must stun enemy")
        self.assertEqual(fx.get(0x012E), 0x28, "Tongue stun must play SFX2.28 (SpriteModule_Stunned)")
        self.assertLess(fx.get(0x0D10 + 1), 0xEC, "Enemy nudged Left away from Link")

        # 4. Up tongue uses Region B (behind Link's head) with V-flip tip ($19/$A0)
        fx.run_jsl("ExtraMasks_ClearAll")
        fx.setup_link(mask=0x0C, x=0x0100, y=0x0100, facing=0)
        fx.put(0xF4, 0x40)
        fx.run_jsl("ExtraMasks_YActionTick")
        fx.reset_oam()
        fx.run_jsl("ExtraMasks_RenderOam", db=0x0D)
        self.assertEqual(fx.oam_regions, ["oam_b"], "Up tongue must use Region B behind head")
        oam_u = fx.read_oam()
        self.assertEqual(oam_u[-1][2], 0x19)
        self.assertEqual(oam_u[-1][3], 0xA2)

    def test_goron_32x32_oam_hflip_dma_prefix_hud_y_icons_and_helix_tempest_spin(self):
        # 1. ExtraMasks_HudDrawY_Long draws Goron ($23, Pal 2 $281C), Frog ($24), Fierce Deity ($25) into HUD Y box!
        fx = self.make_fx()
        for virt_id, exp_tl in ((0x23, 0x281C), (0x24, 0x3C48), (0x25, 0x2C56)):
            fx.run_jsl("ExtraMasks_HudDrawY_Long", x=virt_id, m16=True, x16=True, db=0x2E)
            self.assertEqual(fx.word16(0x7EC776), exp_tl)

        # 2. Goron 32x32 OAM (4x 16x16 @ $0352+$10..+$1C) + Right H-flip + NMI 2x256B DMA prefix!
        fx.setup_link(mask=0x0B, x=0x0100, y=0x0100, facing=6)  # Right facing -> H-flip on side frames
        fx.put(0x7EF466, 1)
        fx.run_jsl("ExtraMasks_ClearAll")
        fx.word(0xE2, 0x0080); fx.word(0xE8, 0x0080)
        fx.word(0x0352, 0x0040)
        fx.put(0x7ECF4B, 2)  # Idle Left (side pose, flips to Right)
        fx.put(0x65, 0x20); fx.put(0x0347, 0x0E)
        fx.run_jsl("Goron_DrawPose_TestEntry", db=0x0D)
        base = 0x0800 + 0x0040 + 0x0010
        chrs = [fx.get(base + i * 4 + 2) for i in range(4)]
        xs = [fx.get(base + i * 4) for i in range(4)]
        attrs = [fx.get(base + i * 4 + 3) for i in range(4)]
        self.assertEqual(chrs, [0x00, 0x02, 0x04, 0x06])
        self.assertEqual(xs, [0x88, 0x78, 0x88, 0x78], "H-flip Right swaps TL/BL and TR/BR X offsets")
        for attr in attrs:
            self.assertEqual(attr & 0x40, 0x40, "Right-facing side pose must set OAM H-flip")

        # Verify Goron_LinkDmaPrefix NMI DMA records exact $4000/$4100 256B transfers,
        # preserves $4090/$4190 (Rupee/Shadow/Misc, skipping $4050/$4070 Sword/Shield),
        # restores $7E banks + X=$0040, and commits Goron_UploadedFrame = 2!
        fx.put(0x02B2, 0x0B)
        fx.put(0x7ECF4B, 2)
        fx.put(0x7ECF4C, 0xFF)
        fx.word(0x0AC8, 0x1234); fx.word(0x0ACA, 0x1236)
        fx.word(0x0AE0, 0x1238); fx.word(0x0AE2, 0x123A)
        fx.word(0x0AD8, 0x123C); fx.word(0x0ADA, 0x123E)
        # Note: d4 Fixture records MMIO writes ($2100..$4FFF) into fx.bad_writes; validate then clear.
        c = fx.cpu
        c.mf, c.xf = True, False
        c.a, c.x, c.y, c.db, c.dp = 0, 0x0040, 0, 0x00, 0
        entry = fx.addr("Goron_LinkDmaPrefix")
        c.k, c.pc = entry >> 16, entry & 0xFFFF
        sp = c.sp
        fx.put(sp, 0x01); fx.put(sp - 1, 0x6F); fx.put(sp - 2, 0xFF); c.sp -= 3
        for _ in range(5000):
            if c.k == 0x01 and c.pc == 0x7000:
                break
            fx.lib.cpu_runOpcode(fx.p)
        self.assertEqual((c.k, c.pc), (0x01, 0x7000), "Goron_LinkDmaPrefix did not return cleanly via $008ADB")
        self.assertEqual(fx.get(0x7ECF4C), 2, "Goron_UploadedFrame must commit uploaded frame ID")
        self.assertEqual(c.x & 0xFFFF, 0x0040, "Must pass X=$0040 invariant to $008ADB")
        mmio = list(fx.bad_writes)
        fx.bad_writes.clear()
        self.assertIn((0x4304, 0x7B), mmio)
        self.assertIn((0x4302, 0x00), mmio); self.assertIn((0x4303, 0x84), mmio)
        self.assertIn((0x4302, 0x00), mmio); self.assertIn((0x4303, 0x85), mmio)
        self.assertIn((0x2116, 0x00), mmio); self.assertIn((0x2117, 0x40), mmio)
        self.assertIn((0x2117, 0x41), mmio)
        self.assertIn((0x2116, 0x90), mmio)
        self.assertIn((0x420B, 0x01), mmio); self.assertIn((0x420B, 0x1C), mmio)
        last_banks = {addr: val for addr, val in mmio if addr in (0x4304, 0x4314, 0x4324, 0x4334, 0x4344)}
        self.assertEqual(last_banks, {0x4304: 0x7E, 0x4314: 0x7E, 0x4324: 0x7E, 0x4334: 0x7E, 0x4344: 0x7E})

        # 3. Fierce Deity Y -> Upgraded Astral Helix Tempest (8 MP, 46f: 20f Spin + 26f release/8-Way Starburst!)
        fx.setup_link(mask=0x0D, x=0x0100, y=0x0100, facing=2, mp=0x20)
        fx.put(0x7EF468, 1)
        fx.run_jsl("ExtraMasks_ClearAll")
        # In-flight HelixBeam must cleanly cancel on Tempest launch to avoid $4070 VRAM clash
        fx.put(0x7ECF12, 1); fx.put(0x7ECF13, 20); fx.put(0x7ECF26, 2)
        # Near foe at +20px East (takes 10 melee spin dmg + radial East recoil), far cardinal foe at +48px North (8 dmg),
        # far diagonal foe at (+36, -36) NE (takes 6 diagonal orb dmg), incoming Octorok Stone ($0C) + Fireball ($55|$40)
        # to be vaporized, plus real Swimming Zora ($55, gfxprops=0) which must NOT be vaporized!
        fx.place_sprite(0, 0x41, 0x0114, 0x0100, state=9, hp=14)
        fx.place_sprite(1, 0x41, 0x0100, 0x00D0, state=9, hp=12)
        fx.place_sprite(2, 0x41, 0x0124, 0x00DC, state=9, hp=10)
        fx.place_sprite(3, 0x0C, 0x0110, 0x0100, state=9, hp=1)                 # Octorok stone
        fx.place_sprite(4, 0x55, 0x00F4, 0x0100, state=9, hp=1, gfxprops=0x40)  # Fired Zora fireball
        fx.place_sprite(5, 0x55, 0x0100, 0x0114, state=9, hp=16, gfxprops=0x00) # Real Swimming Zora!
        fx.put(0xF4, 0x40); fx.put(0x012E, 0); fx.put(0x012F, 0)
        fx.run_jsl("ExtraMasks_YActionTick")
        self.assertEqual(fx.get(0x7ECF1D), 46, "Astral Helix Tempest starts 46-frame timer")
        self.assertEqual(fx.get(0x7ECF12), 0, "In-flight HelixBeam cleared on Tempest trigger")
        self.assertEqual(fx.get(0x7ECF13), 0)
        self.assertEqual(fx.get(0x7ECF26), 0)
        self.assertEqual(fx.get(0x7ECF1F), 0x0F, "4 cardinal crescent waves armed")
        self.assertEqual(fx.get(0x7ECF27), 0x0F, "4 diagonal braided orbs armed")
        self.assertEqual(fx.get(0x037B), 1, "Phase 1 grants brief vortex armor ($037B=1)")
        self.assertEqual(fx.get(0x7EF36E), 0x18, "Helix Tempest costs 8 MP")
        self.assertEqual(fx.get(0x012E), 0x37, "Helix Tempest plays SFX2.37")
        self.assertEqual(fx.get(0x012F), 0x23, "Helix Tempest launches with SFX3.23 spin whoosh")

        # LinkOAM $0DA5DB hook returns #$0003 during active FD Phase 1 spin, else real $5D
        a_spin, _, _ = fx.run_jsl("FierceDeity_SpinWeaponCheck", m16=True, x16=True, db=0x0D)
        self.assertEqual(a_spin & 0xFFFF, 0x0003, "$0DA5DB forces spinning sword draw during FD spin")
        fx.put(0x5D, 0x04)
        a_swim, _, _ = fx.run_jsl("FierceDeity_SpinWeaponCheck", m16=True, x16=True, db=0x0D)
        self.assertEqual(a_swim & 0xFFFF, 0x0004, "$0DA5DB falls back to real $5D outside default state")
        fx.put(0x5D, 0x00)

        # Submodule $11 == #$16 (UpdatePegs) must NOT abort an active Helix Tempest!
        fx.put(0xF4, 0x00)
        fx.put(0x11, 0x16)
        fx.run_jsl("ExtraMasks_FrameTick")
        fx.put(0x11, 0x00)
        self.assertEqual(fx.get(0x7ECF1D), 45, "$11 == $16 UpdatePegs does not abort Tempest")
        self.assertEqual(fx.get(0x0E50 + 0), 4, "Near foe takes 10 melee spin dmg (14->4)")
        self.assertEqual(fx.get(0x0F40 + 0), 0x20, "East foe receives radial East knockback ($20)")
        self.assertEqual(fx.get(0x0E50 + 1), 12, "Far cardinal foe not hit during Phase 1 spin")
        self.assertEqual(fx.get(0x0E50 + 2), 10, "Far diagonal foe not hit during Phase 1 spin")
        self.assertEqual(fx.get(0x0DD0 + 3), 0, "Octorok stone ($0C) vaporized cleanly")
        self.assertEqual(fx.get(0x0DD0 + 4), 0, "Fired Zora fireball ($55|$40) vaporized cleanly")
        self.assertEqual(fx.get(0x0DD0 + 5), 9, "Real Swimming Zora ($55, !bit6) must NOT be vaporized")
        self.assertEqual(fx.get(0x0E50 + 5), 6, "Real Swimming Zora takes 10 melee cleave dmg (16->6)")
        self.assertEqual(fx.get(0x0F30 + 5), 0x20, "South Zora receives radial South knockback ($20)")
        self.assertEqual(fx.get(0x7ECF2E), 2, "Vaporized counter records both deflected projectiles")

        # Phase 1 OAM emits 7 Region C sprites: 4 rotating $07 blades (floor prio) + 2 Pal-2 $04 orbs + $1A burst
        fx.put(0xEE, 0x00)
        fx.reset_oam()
        fx.run_jsl("ExtraMasks_RenderOam", db=0x0D)
        self.assertEqual(fx.oam_regions, ["oam_c"])
        p1_oam = fx.read_oam()
        self.assertEqual(len(p1_oam), 7, "Phase 1 Cyclone emits 7 Region C OAM sprites")
        self.assertEqual([s[2] for s in p1_oam[:4]], [0x07, 0x07, 0x07, 0x07])
        self.assertEqual([s[3] & 0x30 for s in p1_oam[:4]], [0x20, 0x20, 0x20, 0x20], "Floor 0 inherits prio $20")
        self.assertEqual([s[4] & 0x02 for s in p1_oam[:4]], [2, 2, 2, 2], "Blades are 16x16")
        self.assertEqual(p1_oam[4][3] & 0x0E, 0x04, "Orb A uses canopy-piercing OBJ Pal 2 ($04)")
        self.assertEqual(p1_oam[5][3] & 0x0E, 0x04, "Orb B uses canopy-piercing OBJ Pal 2 ($04)")
        self.assertEqual(p1_oam[6][2], 0x1A, "Slot 6 flashes vaporize burst tile $1A")

        # Check floor 1 inherits priority $10 when $65==0, and Link's finalized $65=$30 overrides $EE=1 (no OAM holes)
        fx.put(0x65, 0x00)
        fx.put(0xEE, 0x01)
        fx.reset_oam()
        fx.run_jsl("ExtraMasks_RenderOam", db=0x0D)
        self.assertEqual(fx.read_oam()[0][3] & 0x30, 0x10, "Floor 1 fallback inherits prio $10 when $65==0")
        fx.put(0x65, 0x30)
        fx.reset_oam()
        fx.run_jsl("ExtraMasks_RenderOam", db=0x0D)
        self.assertEqual(fx.read_oam()[0][3] & 0x30, 0x30, "Link finalized $65=$30 must override $EE=1 to prevent OAM holes")
        fx.put(0x65, 0x00)
        fx.put(0xEE, 0x00)

        # Tick through remaining Phase 1 + 3-frame shockwave release (timers 45..23 = 23 ticks)
        saw_neg_shake = False
        saw_pos_shake = False
        for _ in range(23):
            fx.run_jsl("ExtraMasks_FrameTick")
            sx_lo, sx_hi = fx.get(0x011A), fx.get(0x011B)
            sy_lo, sy_hi = fx.get(0x011C), fx.get(0x011D)
            if sx_lo != 0:
                if sx_lo >= 0x80:
                    self.assertEqual(sx_hi, 0xFF, f"Negative shake ${sx_lo:02X} must sign-extend $011B=$FF")
                    saw_neg_shake = True
                else:
                    self.assertEqual(sx_hi, 0x00, f"Positive shake ${sx_lo:02X} must sign-extend $011B=$00")
                    saw_pos_shake = True
            else:
                self.assertEqual(sx_hi, 0x00)
            if sy_lo >= 0x80:
                self.assertEqual(sy_hi, 0xFF)
            else:
                self.assertEqual(sy_hi, 0x00)
        self.assertTrue(saw_neg_shake and saw_pos_shake, "Tempest must pulse sign-extended +/- 16-bit shake")
        self.assertEqual(fx.get(0x037B), 0, "Vortex armor ($037B) clears cleanly at Phase 2 release")
        self.assertEqual(fx.get(0x02E4), 0, "Stance unlocks at Phase 2 release")
        self.assertEqual((fx.get(0x011A), fx.get(0x011B), fx.get(0x011C), fx.get(0x011D)), (0, 0, 0, 0),
                         "All 4 shake bytes clear cleanly after Timer 23 shockwave decay")
        self.assertEqual(fx.get(0x2F), 2, "Link facing restored to saved direction")
        a_post, _, _ = fx.run_jsl("FierceDeity_SpinWeaponCheck", m16=True, x16=True, db=0x0D)
        self.assertEqual(a_post & 0xFFFF, 0x0000, "$0DA5DB returns normal $5D=0 once Phase 2 begins")

        # Phase 2 OAM emits 10 Region C sprites (4x vertical $09 + 2x 16x16 $07 + 4x diagonal orbs)
        fx.reset_oam()
        fx.run_jsl("ExtraMasks_RenderOam", db=0x0D)
        self.assertEqual(len(fx.read_oam()), 10, "Phase 2 8-Way Nova allocates 10 Region C OAM slots")

        # Advance Phase 2 so cardinal North wave hits slot 1 (8 dmg) & diagonal NE orb hits slot 2 (6 dmg)!
        for _ in range(11):
            fx.run_jsl("ExtraMasks_FrameTick")
        self.assertEqual(fx.get(0x0E50 + 1), 4, "North cardinal crescent hits far foe for 8 dmg (12->4)")
        self.assertEqual(fx.get(0x0E50 + 2), 4, "NE diagonal braided orb hits diagonal foe for 6 dmg (10->4)")
        for _ in range(20):
            fx.run_jsl("ExtraMasks_FrameTick")
        self.assertEqual(fx.get(0x7ECF1D), 0, "Astral Helix Tempest completes cleanly")
        self.assertEqual(fx.get(0x02E4), 0, "Link stance unlocked after Helix Tempest")

    def test_fierce_deity_melee_boost_and_double_helix_beam(self):
        fx = self.make_fx()
        fx.setup_link(mask=0x0D, x=0x0100, y=0x0100, facing=6, mp=0x10)  # Right
        fx.put(0x7EF468, 1)
        fx.run_jsl("ExtraMasks_ClearAll")

        # 1. Melee boost +$10 on sword classes 1..3, preserves $00 immunity & clamps <= $E8
        fx.put(0x0CF2, 0x02)
        a_boost, _, _ = fx.run_jsl("ExtraMasks_FierceDeityMeleeBoost", a=0x20)
        self.assertEqual(a_boost & 0xFF, 0x30)
        a_zero, _, _ = fx.run_jsl("ExtraMasks_FierceDeityMeleeBoost", a=0x00)
        self.assertEqual(a_zero & 0xFF, 0x00)
        a_clamp, _, _ = fx.run_jsl("ExtraMasks_FierceDeityMeleeBoost", a=0xE0)
        self.assertEqual(a_clamp & 0xFF, 0xE8)

        # 2. Upgraded Helix Beam: fires at 1 heart, spawns at sword tip (+16,+8), skips reeling foe,
        #    cleaves straight through weak foe #1 (overkill!), hits foe #2 and triggers 4f burst star!
        fx.put(0x7EF36D, 0x08)  # 1 heart
        _, c_fired, _ = fx.run_jsl("ExtraMasks_TryFireHelixBeam")
        self.assertTrue(c_fired)
        self.assertEqual(fx.get(0x7EF36E), 0x0C, "Helix beam costs 4 MP")
        self.assertEqual(fx.get(0x012E), 0x37, "Helix beam plays SFX2.37")
        self.assertEqual(fx.word16(0x7ECF15), 0x0116, "Right beam spawns cleanly past sword tip (x+$16)")

        # Horizontal OAM emits 3 sprites (16x16 $07 CrescentR + 2x 8x8 twirling orbs $0A/$19;
        # orbs start hidden at Y=$F0 on SpinPhase 0 so they never overlap Link's sword/face!)
        fx.reset_oam()
        fx.run_jsl("ExtraMasks_RenderOam", db=0x0D)
        h_oam = fx.read_oam()
        self.assertEqual(len(h_oam), 3)
        self.assertEqual(h_oam[0][2], 0x07)
        self.assertEqual(h_oam[0][4] & 0x02, 2, "Horizontal crescent is 16x16")
        self.assertEqual({h_oam[1][2], h_oam[2][2]}, {0x0A, 0x19})
        self.assertEqual((h_oam[1][1], h_oam[2][1]), (0xF0, 0xF0), "Orbs stay hidden on frame 0")

        # Slot 0: melee-reeling foe at x=$011E (SprRecoil=8 -> skipped!)
        fx.place_sprite(0, 0x41, 0x011E, 0x0100, state=9, hp=10)
        fx.put(0x0EA0 + 0, 8)
        # Slot 1: weak foe at x=$012A (hp=6 -> killed AND beam cleaves straight through!)
        fx.place_sprite(1, 0x41, 0x012A, 0x0100, state=9, hp=6)
        # Slot 2: tough foe behind at x=$013E (hp=14 -> takes 8 dmg -> 6 hp & bursts beam!)
        fx.place_sprite(2, 0x41, 0x013E, 0x0100, state=9, hp=14)
        fx.put(0x012F, 0)
        for _ in range(12):
            fx.run_jsl("ExtraMasks_FrameTick")
        self.assertEqual(fx.get(0x0E50 + 0), 10, "Beam skips close foe already reeling from melee slash")
        self.assertEqual(fx.get(0x0E50 + 1), 0, "Beam kills weak foe #1")
        self.assertEqual(fx.get(0x0DD0 + 1), 6, "Weak foe #1 enters death state")
        self.assertEqual(fx.get(0x0E50 + 2), 6, "Overkill cleave carries beam into foe #2 (14->6)")
        self.assertEqual(fx.get(0x7ECF12), 0, "Surviving foe #2 consumes active beam")
        self.assertGreater(fx.get(0x7ECF26), 0, "Beam enters 4-frame impact burst timer")
        fx.reset_oam()
        fx.run_jsl("ExtraMasks_RenderOam", db=0x0D)
        b_oam = fx.read_oam()
        self.assertEqual(len(b_oam), 1)
        self.assertEqual(b_oam[0][2], 0x1A, "Impact burst draws $1A star")

        # 3. Solid-wall collision vs water/pit passthrough!
        fx.run_jsl("ExtraMasks_ClearAll")
        fx.setup_link(mask=0x0D, x=0x0100, y=0x0100, facing=2, mp=0x10)  # Down
        # Tile $08 (water) at y=$0118 (passable), tile $01 (solid wall) at y >= $0128!
        fx.tile_attr_fn = lambda x16, y16, fl: 0x01 if y16 >= 0x0128 else (0x08 if y16 >= 0x0118 else 0x00)
        _, c_dn, _ = fx.run_jsl("ExtraMasks_TryFireHelixBeam")
        self.assertTrue(c_dn)
        # Vertical OAM emits 4 sprites (2x mirrored 8x8 $09 + 2x twirling orbs)
        fx.reset_oam()
        fx.run_jsl("ExtraMasks_RenderOam", db=0x0D)
        v_oam = fx.read_oam()
        self.assertEqual(len(v_oam), 4)
        self.assertEqual([v_oam[0][2], v_oam[1][2]], [0x09, 0x09])
        fx.put(0x012F, 0)
        for _ in range(3):  # y = $0110 -> $0114 -> $0118 -> $011C (over water, stays active!)
            fx.run_jsl("ExtraMasks_FrameTick")
        self.assertEqual(fx.get(0x7ECF12), 1, "Beam flies cleanly over water tiles ($08)")
        for _ in range(5):  # hits solid wall at y >= $0128!
            fx.run_jsl("ExtraMasks_FrameTick")
        self.assertEqual(fx.get(0x7ECF12), 0, "Beam bursts on solid wall ($01)")
        self.assertEqual(fx.get(0x012F), 0x2A, "Wall burst plays SFX3.2A")

    def test_fierce_deity_double_helix_sword_gfx_palette_and_restore(self):
        fx = self.make_fx()
        fx.setup_link(mask=0x0D, x=0x0100, y=0x0100, facing=2, mp=0x20)
        fx.put(0x7EF468, 1)
        # Sentinel shield colors in SP-5 C8 and C12..C15 to prove ZERO shield bleed!
        fx.set_word(0x7EC6B0, 0x275E)
        fx.set_word(0x7EC6B8, 0x6947)

        # 1. Equipping Fierce Deity copies 768 B Double Helix Sword ($7DF020) & SP-5 C9..C11 ($7AEF/$7FF9/$590B)
        fx.run_jsl("ExtraMasks_ApplyPalette", a=0x0D, db=0x3A)
        self.assertEqual(fx.get(0xBC), 0x7D)
        self.assertEqual(fx.get(0x7ECF2F), 1, "FierceDeity_SwordActive marked 1")
        sword_rom_pc = ((0x7D & 0x7F) * 0x8000) + (0xF020 - 0x8000)
        expected_sword = self.rom[sword_rom_pc : sword_rom_pc + 0x300]
        actual_sword = bytes(fx.get(0x7E9000 + i) for i in range(0x300))
        self.assertEqual(actual_sword, expected_sword, "All 768 B of Double Helix Sword must copy to $7E9000..$7E92FF")
        self.assertEqual(fx.word16(0x7EC6B2), 0x7AEF, "SP-5 C9 live = Lunar Cyan-Silver $7AEF")
        self.assertEqual(fx.word16(0x7EC6B4), 0x7FF9, "SP-5 C10 live = Celestial Ice-White $7FF9")
        self.assertEqual(fx.word16(0x7EC6B6), 0x590B, "SP-5 C11 live = Astral Violet $590B")
        self.assertEqual(fx.word16(0x7EC4B2), 0x7AEF, "SP-5 C9 aux synced via LoadDayNightPaletteEffect")
        self.assertEqual(fx.word16(0x7EC4B4), 0x7FF9, "SP-5 C10 aux synced")
        self.assertEqual(fx.word16(0x7EC4B6), 0x590B, "SP-5 C11 aux synced")
        self.assertEqual(fx.word16(0x7EC6B0), 0x275E, "Shield C8 untouched")
        self.assertEqual(fx.word16(0x7EC6B8), 0x6947, "Shield C12 untouched")

        # 2. ExtraMasks_ClearAll preserves FierceDeity_SwordActive ($7ECF2F) for unmask restore!
        fx.run_jsl("ExtraMasks_ClearAll")
        self.assertEqual(fx.get(0x7ECF2F), 1, "ExtraMasks_ClearAll must preserve FierceDeity_SwordActive")

        # 3. RefreshSwordPalHook re-applies Double Helix SP-5 palette when wearing $0D
        fx.set_word(0x7EC6B2, 0x0000)
        fx.run_jsl("FierceDeity_RefreshSwordPalHook", db=0x34)
        self.assertEqual(fx.word16(0x7EC6B2), 0x7AEF)

        # 4. Palettes_Load_Sword exit hook ($1BED24) preserves Double Helix SP-5 while wearing $0D
        fx.set_word(0x7EC6B4, 0x0000)
        fx.run_jsl(0x1BED24, m16=True, x16=True, db=0x1B)
        self.assertEqual(fx.word16(0x7EC6B4), 0x7FF9)

        # 4b. LinkOAM_DrawSwordSwingTip ($0DACE0) suppresses vanilla Master Sword tip overlay in FD mode
        fx.put(0x7EF359, 0x02)
        a_fd_tip, _, _ = fx.run_jsl("FierceDeity_SuppressSwordTipOverlay", m16=True, x16=True, db=0x0D)
        self.assertEqual(a_fd_tip & 0x00FF, 0, "Fierce Deity must suppress vanilla Master Sword tip overlay")

        # 5. Unmasking calls FierceDeity_RestoreVanillaSword -> clears flag & calls vanilla decomp+palette!
        fx.put(0x02B2, 0x00)
        a_hum_tip, _, _ = fx.run_jsl("FierceDeity_SuppressSwordTipOverlay", m16=True, x16=True, db=0x0D)
        self.assertEqual(a_hum_tip & 0x00FF, 2, "Unmasked Human Link restores vanilla Master Sword tip overlay")
        fx.decomp_sword_calls = 0
        fx.load_sword_pal_calls = 0
        fx.run_jsl("FierceDeity_RestoreVanillaSword", db=0x3A)
        self.assertEqual(fx.get(0x7ECF2F), 0)
        self.assertEqual(fx.decomp_sword_calls, 1, "Vanilla DecompressSwordGraphics called on unmask")
        self.assertEqual(fx.load_sword_pal_calls, 1, "Vanilla Palettes_Load_Sword called on unmask")
        self.assertEqual(fx.get(0x7E9000), 0x5A)
        self.assertEqual(fx.word16(0x7EC6B2), 0x1111)

        # 6. Save & Quit ($10=$17) skips WRAM decompression cleanly
        fx.put(0x7ECF2F, 1); fx.put(0x10, 0x17)
        fx.decomp_sword_calls = 0; fx.load_sword_pal_calls = 0
        fx.run_jsl("FierceDeity_RestoreVanillaSword", db=0x3A)
        self.assertEqual(fx.get(0x7ECF2F), 0)
        self.assertEqual(fx.decomp_sword_calls, 0)
        self.assertEqual(fx.load_sword_pal_calls, 0)

    def test_mana_charge_and_whisp_rings_plus_grant_unfound_ex(self):
        fx = self.make_fx()
        fx.run_jsl("ExtraMasks_ClearAll")

        # 1. Mana Ring ($08): +1 MP every 96 frames up to $80
        fx.put(0x7EF3A3, 0x08); fx.put(0x7EF36E, 0x10)
        for _ in range(95):
            fx.run_jsl("ExtraRings_CheckMana")
        self.assertEqual(fx.get(0x7EF36E), 0x10)
        fx.run_jsl("ExtraRings_CheckMana")
        self.assertEqual(fx.get(0x7EF36E), 0x11)

        # 2. Charge Ring ($09): 2x spin charge ($79) lands squarely on $30 without skipping it!
        fx.put(0x7EF3A3, 0x09); fx.put(0x79, 0x00); fx.put(0x012F, 0)
        saw_30 = False
        for _ in range(30):
            a_chg, _, _ = fx.run_jsl("ChargeRing_TickSpinCharge")
            if (a_chg & 0xFF) == 0x30:
                saw_30 = True
                break
        self.assertTrue(saw_30, "Charge Ring must hit exact $30 charged-spin trigger")
        self.assertEqual(fx.get(0x79), 0x30)
        self.assertEqual(fx.get(0x7ECF4A), 1)
        self.assertEqual(fx.get(0x012F), 0x2A)

        # 3. Whisp Ring ($0A): blocks Antifairy drain, BunnyBeam curse, SpikeBlock contact, and cures $03F5/$03F6
        fx.put(0x7EF3A3, 0x0A); fx.put(0x7ECF42, 0); fx.put(0x012F, 0)
        a_af, _, _ = fx.run_jsl(0x06A522, db=0x06)
        self.assertEqual(a_af & 0xFF, 0xAA, "Whisp Ring must branch to .dont_drain_magic ($06A538)")
        self.assertEqual(fx.get(0x012F), 0x30)
        fx.put(0x7ECF42, 0); fx.put(0x012F, 0)
        a_bb, _, _ = fx.run_jsl(0x1D863A, x=0, db=0x1D)
        self.assertEqual(a_bb & 0xFF, 0xAA, "Whisp Ring must branch to .no_hit ($1D8647)")
        self.assertEqual(fx.get(0x012F), 0x30)
        fx.place_sprite(0, 0x8A, 0x0100, 0x0100)  # SpikeBlock
        a_sp, _, _ = fx.run_jsl("ExtraMasks_ContactDamageGuard", x=0, db=0x06)
        self.assertEqual(a_sp & 0xFF, 1, "Whisp Ring must block SpikeBlock contact damage")
        fx.put(0x03F5, 0x40); fx.put(0x03F6, 0x00)
        fx.run_jsl("ExtraMasks_FrameTick")
        self.assertEqual((fx.get(0x03F5), fx.get(0x03F6)), (0, 0), "Whisp Ring cures both $03F5 and $03F6")

        # 4. ExtraRings_GrantUnfoundEx grants Mana -> Charge -> Whisp deterministically
        fx.put(0x7EF469, 0); fx.put(0x7EF46A, 0)
        _, c1, _ = fx.run_jsl("ExtraRings_GrantUnfoundEx")
        self.assertTrue(c1); self.assertEqual(fx.get(0x7EF469), 0x01)
        # While unappraised, refuses to grant a second
        _, c_dup, _ = fx.run_jsl("ExtraRings_GrantUnfoundEx")
        self.assertFalse(c_dup)
        # Appraise Mana, then grant Charge ($02)
        fx.put(0x7EF46A, 0x01)
        _, c2, _ = fx.run_jsl("ExtraRings_GrantUnfoundEx")
        self.assertTrue(c2); self.assertEqual(fx.get(0x7EF469), 0x03)

    def test_vasu_appraises_extra_rings_and_guards_grant(self):
        fx = self.make_fx()

        FOUNDRINGS, MAGICRINGS = 0x7EF3A1, 0x7EF3A2
        FOUNDRINGS_EX, MAGICRINGS_EX = 0x7EF469, 0x7EF46A
        RUPEES, SPR_ACTION = 0x7EF360, 0x0D80

        # 1. First ring EVER is an extra ring (Mana $01) -> free ($00AB), appraised into MAGICRINGS_EX
        fx.put(FOUNDRINGS, 0); fx.put(MAGICRINGS, 0)
        fx.put(FOUNDRINGS_EX, 0x01); fx.put(MAGICRINGS_EX, 0)
        fx.set_word(RUPEES, 5); fx.put(SPR_ACTION, 2); fx.put(0x012F, 0); fx.msg_calls.clear()
        fx.run_jsl("Vasu_AppraiseRing_Entry", x=0, db=0x30)
        self.assertEqual(fx.msg_calls, [0x00AB], "First appraisal (even extra ring) must be free ($00AB)")
        self.assertEqual(fx.get(0x012F), 0x0F, "Successful appraisal plays SFX3.$0F celebration chime")
        self.assertEqual(fx.get(MAGICRINGS_EX), 0x01)
        self.assertEqual(fx.get(FOUNDRINGS_EX), 0x00)
        self.assertEqual(fx.word16(RUPEES), 5)
        self.assertEqual(fx.get(SPR_ACTION), 3)

        # 2. Second extra ring (Charge $02) with < 20 rupees -> $0189 refusal, keeps FOUNDRINGS_EX
        fx.put(FOUNDRINGS_EX, 0x02); fx.set_word(RUPEES, 19); fx.put(SPR_ACTION, 2); fx.msg_calls.clear()
        fx.run_jsl("Vasu_AppraiseRing_Entry", x=0, db=0x30)
        self.assertEqual(fx.msg_calls, [0x0189])
        self.assertEqual(fx.get(MAGICRINGS_EX), 0x01)
        self.assertEqual(fx.get(FOUNDRINGS_EX), 0x02)
        self.assertEqual(fx.get(SPR_ACTION), 0)

        # 3. With >= 20 rupees -> deducts 20 rupees and appraises Charge ($02 -> $03)
        fx.set_word(RUPEES, 35); fx.put(SPR_ACTION, 2); fx.msg_calls.clear()
        fx.run_jsl("Vasu_AppraiseRing_Entry", x=0, db=0x30)
        self.assertEqual(fx.msg_calls, [])
        self.assertEqual(fx.word16(RUPEES), 15)
        self.assertEqual(fx.get(MAGICRINGS_EX), 0x03)
        self.assertEqual(fx.get(FOUNDRINGS_EX), 0x00)
        self.assertEqual(fx.get(SPR_ACTION), 3)

        # 4. Legacy ring owned ($20) + new extra ring (Whisp $04) -> charges 20 rupees & appraises cleanly
        fx.put(FOUNDRINGS, 0); fx.put(MAGICRINGS, 0x20)
        fx.put(FOUNDRINGS_EX, 0x04); fx.put(MAGICRINGS_EX, 0x00)
        fx.set_word(RUPEES, 25); fx.put(SPR_ACTION, 2); fx.msg_calls.clear()
        fx.run_jsl("Vasu_AppraiseRing_Entry", x=0, db=0x30)
        self.assertEqual(fx.word16(RUPEES), 5)
        self.assertEqual(fx.get(MAGICRINGS), 0x20)
        self.assertEqual(fx.get(MAGICRINGS_EX), 0x04)
        self.assertEqual(fx.get(FOUNDRINGS_EX), 0x00)
        self.assertEqual(fx.get(SPR_ACTION), 3)

        # 5. Stale already-owned bit in FOUNDRINGS_EX -> clears stale bit, shows $00AD (no rings)
        fx.put(FOUNDRINGS, 0); fx.put(FOUNDRINGS_EX, 0x04); fx.put(MAGICRINGS_EX, 0x04)
        fx.put(SPR_ACTION, 2); fx.msg_calls.clear()
        fx.run_jsl("Vasu_AppraiseRing_Entry", x=0, db=0x30)
        self.assertEqual(fx.msg_calls, [0x00AD])
        self.assertEqual(fx.get(FOUNDRINGS_EX), 0x00)
        self.assertEqual(fx.get(SPR_ACTION), 0)

        # 6. MagicRing_GrantUnfound blocks new grant while an extra ring waits in FOUNDRINGS_EX,
        #    and falls through to ExtraRings_GrantUnfoundEx once all 6 legacy rings are owned.
        fx.put(FOUNDRINGS, 0); fx.put(MAGICRINGS, 0)
        fx.put(FOUNDRINGS_EX, 0x01); fx.put(MAGICRINGS_EX, 0)
        _, c_blocked, _ = fx.run_jsl("MagicRing_GrantUnfound")
        self.assertFalse(c_blocked, "Must refuse grant while unappraised extra ring waits")
        self.assertEqual(fx.get(FOUNDRINGS), 0)

        fx.put(MAGICRINGS, 0x3F); fx.put(FOUNDRINGS, 0)
        fx.put(FOUNDRINGS_EX, 0x00); fx.put(MAGICRINGS_EX, 0x00)
        _, c_ex, _ = fx.run_jsl("MagicRing_GrantUnfound")
        self.assertTrue(c_ex, "Must fall through to ExtraRings_GrantUnfoundEx when all 6 legacy rings owned")
        self.assertEqual(fx.get(FOUNDRINGS_EX), 0x01)


if __name__ == "__main__":
    unittest.main()

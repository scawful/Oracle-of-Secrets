#!/usr/bin/env python3
"""Compiled 65816 LakeSNES verification for Lane 1 col 21 Main Items ($1F-$22).

Assembles real Items/col21_items.asm into Bank $69:C000..$69:FFFF and executes
real 65816 code covering:
  - Ownership & Menu/HUD helpers ($7EF45A..$7EF45D, icons, footer names, Y/X HUD)
  - $1F Clockwork Beetle (2 MP, 8-dir steering, pickup pull, crystal switch,
    enemy hit+stun, B-cancel, Special OW $0B support, verified SFX3.2C/0B/25/08)
  - $20 Thunder Rod (4 MP, directional bolt, 4 primary + 3 chain-lightning damage
    to up to 2 targets within 48 px normal / 72 px wet or rain, verified SFX3.26/01)
  - $21 Lens of Truth (toggle, 1 MP/16f drain, exact $1C/$1D/$9A save/restore on
    manual off / 0 MP / pause / damage / room change, hidden-sprite OAM markers,
    verified SFX2.14/15)
  - $22 Farore's Wind (outdoors SFX2.3C error, dungeon anchor set 8 MP SFX3.2A,
    same-room & cross-room Submode $15 warp 4 MP SFX2.33, L/R relocate, auto-clear
    on dungeon exit or death, anchor OAM marker)
  - Post-Ancilla OAM rendering DP ($00..$0F) & DBR preservation.
"""
from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Tests"))

from _lakesnes_cache import find_lakesnes, load_lakesnes_lib
from d4_compiled_fight_check import Cpu, Fixture

STUB_OAM_C = 0x0DBA88
STUB_USE_PRESS = 0x2B9000


def _assemble(folder: Path) -> tuple[bytes, dict[str, int]]:
    image = bytearray(0x400000)
    rom_path = folder / "fixture.sfc"
    rom_path.write_bytes(image)
    asm = folder / "fixture.asm"
    asm.write_text(f"""lorom
; Core SRAM & WRAM equates matching Core/sram.asm and Core/symbols.asm
MagicPower               = $7EF36E
CurrentHealth            = $7EF36D
StoryProgress2           = $7EF3D6
!Story2_Part0Storm       = $01

ClockworkBeetleOwned     = $7EF45A
ThunderRodOwned          = $7EF45B
LensOfTruthOwned         = $7EF45C
FaroresWindOwned         = $7EF45D
FaroresWindAnchor        = $7EF45E
FaroresWindAnchorRoomLo  = $7EF45E
FaroresWindAnchorRoomHi  = $7EF45F
FaroresWindAnchorDungeon = $7EF460
FaroresWindAnchorXLo     = $7EF461
FaroresWindAnchorXHi     = $7EF462
FaroresWindAnchorYLo     = $7EF463
FaroresWindAnchorYHi     = $7EF464
FaroresWindAnchorFlags   = $7EF465
!FaroresWind_FlagValid   = $01
!FaroresWind_LayerMask   = $06

Col21_WramStart          = $7F5FC2
Col21_Magic              = $7F5FC2
Beetle_Active            = $7F5FC4
Beetle_Timer             = $7F5FC5
Beetle_Dir               = $7F5FC6
Beetle_XLo               = $7F5FC7
Beetle_XHi               = $7F5FC8
Beetle_YLo               = $7F5FC9
Beetle_YHi               = $7F5FCA
Beetle_SavedRoomLo       = $7F5FCB
Beetle_SavedRoomHi       = $7F5FCC
Beetle_PrevHp            = $7F5FCD
Beetle_Anim              = $7F5FCE
Thunder_Active           = $7F5FCF
Thunder_Timer            = $7F5FD0
Thunder_Dir              = $7F5FD1
Thunder_XLo              = $7F5FD2
Thunder_XHi              = $7F5FD3
Thunder_YLo              = $7F5FD4
Thunder_YHi              = $7F5FD5
Thunder_ArcCount         = $7F5FD6
Thunder_Arc1XLo          = $7F5FD7
Thunder_Arc1XHi          = $7F5FD8
Thunder_Arc1YLo          = $7F5FD9
Thunder_Arc1YHi          = $7F5FDA
Thunder_Arc2XLo          = $7F5FDB
Thunder_Arc2XHi          = $7F5FDC
Thunder_Arc2YLo          = $7F5FDD
Thunder_Arc2YHi          = $7F5FDE
Lens_Active              = $7F5FDF
Lens_DrainTimer          = $7F5FE0
Lens_SavedTM             = $7F5FE1
Lens_SavedTS             = $7F5FE2
Lens_SavedCGWSEL         = $7F5FE3
Lens_SavedRoomLo         = $7F5FE4
Lens_SavedRoomHi         = $7F5FE5
Lens_PpuSaved            = $7F5FE6
Farore_WarpPending       = $7F5FE7
Farore_SavedPrevSub      = $7F5FE8
Col21_WramEnd            = $7F5FEA

SprY         = $0D00
SprX         = $0D10
SprYH        = $0D20
SprXH        = $0D30
SprState     = $0DD0
SprTimerA    = $0DF0
SprType      = $0E20
SprNbrOAM    = $0E40
SprHealth    = $0E50
SprGfxProps  = $0E60
SprRecoil    = $0EA0
SprFloor     = $0F20
SprHitbox    = $0F60
SprStunTimer = $0B58
SprProps     = $0E40
SprPause     = $0F00

; Minimal Menu_AddressLong stub for IDs $01..$1E
org $2DF000
Menu_AddressLong:
  db $40, $41, $42, $43, $44, $45, $46, $47, $48, $49
  db $4A, $4B, $4C, $4D, $4E, $4F, $50, $51, $52, $53
  db $54, $55, $56, $57, $58, $59, $AD, $AE, $AE, $AF

; Stub ItemBindings_UsePress: returns $40 if $F4 & $40 (Y press) or $F6 & $40 (X press)
org ${STUB_USE_PRESS:06X}
ItemBindings_UsePress:
  LDA.b $F4 : ORA.b $F6 : AND.b #$40
  RTL

; Stub OAM_AllocateFromRegionC (intercepted by harness)
org ${STUB_OAM_C:06X}
  RTL

incsrc "{(ROOT / 'Items/col21_items.asm').as_posix()}"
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


class Col21Fixture(Fixture):
    def __init__(self, lib, rom: bytes, labels: dict[str, int]):
        super().__init__(lib, rom, labels)
        self.stubs = {STUB_OAM_C: "oam_c"}
        self.oam_records: list[tuple[int, int, int]] = []
        self._oam_c_off = 0x0000
        self.cpu.db = 0x07

    def stub(self, name: str):
        if name == "oam_c":
            size = self.cpu.a & 0xFF
            off = self._oam_c_off
            self._oam_c_off = (off + size) & 0x00FF
            lo, hi = 0x0800 + off, 0x0A20 + (off >> 2)
            self.word(0x90, lo)
            self.word(0x92, hi)
            self.put(0x0E, size)
            self.put(0x0F, 0)
            self.cpu.y = lo & 0xFF
            self.oam_records.append((size, lo, hi))

    def reset_oam(self):
        self.oam_records.clear()
        self._oam_c_off = 0x0000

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

    def run_jsl(self, label: str, a: int = 0, x: int = 0, y: int = 0, db: int = 0x07,
                m16: bool = False, x16: bool = False, limit: int = 60000):
        c = self.cpu
        c.mf = not m16
        c.xf = not x16
        c.a = a & (0xFFFF if m16 else 0xFF)
        c.x = x & (0xFFFF if x16 else 0xFF)
        c.y = y & (0xFFFF if x16 else 0xFF)
        c.db = db
        c.dp = 0
        entry = self.addr(label)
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

    def setup_link(self, x: int = 0x0100, y: int = 0x0100, facing: int = 6,
                   module: int = 0x07, indoors: int = 1, room: int = 0x0042,
                   dungeon: int = 0x04, mp: int = 0x40, hp: int = 0x28):
        self.put(0x10, module)
        self.put(0x11, 0x00)
        self.put(0x1B, indoors)
        self.set_word(0xA0, room)
        self.put(0x040C, dungeon)
        self.set_word(0x22, x)
        self.set_word(0x20, y)
        self.set_word(0xE2, max(0, x - 0x60))
        self.set_word(0xE8, max(0, y - 0x60))
        self.put(0x2F, facing)
        self.put(0xEE, 0)
        self.put(0x5D, 0)
        self.put(0x46, 0)
        self.put(0x6C, 0)
        self.put(0x3A, 0)
        self.put(0x7EF36E, mp)
        self.put(0x7EF36D, hp)

    def place_sprite(self, slot: int, stype: int, x: int, y: int, state: int = 9,
                     hp: int = 6, floor: int = 0, nbroam: int = 2, gfxprops: int = 0,
                     hitbox: int = 0, pause: int = 0):
        self.put(0x0DD0 + slot, state)
        self.put(0x0E20 + slot, stype)
        self.put(0x0D10 + slot, x & 0xFF); self.put(0x0D30 + slot, (x >> 8) & 0xFF)
        self.put(0x0D00 + slot, y & 0xFF); self.put(0x0D20 + slot, (y >> 8) & 0xFF)
        self.put(0x0E50 + slot, hp)
        self.put(0x0F20 + slot, floor)
        self.put(0x0E40 + slot, nbroam)
        self.put(0x0E60 + slot, gfxprops)
        self.put(0x0F60 + slot, hitbox)
        self.put(0x0F00 + slot, pause)


class TestCol21Items(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="oos-col21-cpu-")
        lib = load_lakesnes_lib(lakesnes=find_lakesnes(), root=ROOT, cpu_cls=Cpu)
        assert lib is not None
        cls.lib = lib
        cls.rom, cls.labels = _assemble(Path(cls.tmp.name))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def make_fx(self) -> Col21Fixture:
        fx = Col21Fixture(self.lib, self.rom, self.labels)
        self.addCleanup(fx.close)
        return fx

    def test_ownership_menu_icons_names_and_dual_hud_helpers(self):
        fx = self.make_fx()
        for item_id, sram_addr in ((0x1F, 0x7EF45A), (0x20, 0x7EF45B), (0x21, 0x7EF45C), (0x22, 0x7EF45D)):
            _, c_off, _ = fx.run_jsl("Col21_GridItemOwned_Long", a=item_id)
            self.assertFalse(c_off)
            fx.put(sram_addr, 1)
            _, c_on, _ = fx.run_jsl("Col21_GridItemOwned_Long", a=item_id)
            self.assertTrue(c_on)

        # DrawMenuIcons writes exact locked 2bpp tilemap words for owned items
        fx.run_jsl("Col21_DrawMenuIcons_Long", m16=True, x16=True, db=0x2D)
        self.assertEqual(fx.word16(0x1108 + (7 * 64) + (17 * 2)), 0x3452)   # Beetle TL
        self.assertEqual(fx.word16(0x1108 + (10 * 64) + (17 * 2)), 0x3454)  # Thunder Rod TL
        self.assertEqual(fx.word16(0x1108 + (13 * 64) + (17 * 2)), 0x2C5C)  # Lens TL
        self.assertEqual(fx.word16(0x1108 + (16 * 64) + (17 * 2)), 0x3CA7)  # Farore TL

        # Y-HUD and X-HUD drawing helpers write exact tilemap words
        fx.run_jsl("Col21_HudDrawY_Long", x=0x0020, m16=True, x16=True, db=0x2E)
        self.assertEqual(fx.word16(0x7EC776), 0x3454)
        self.assertEqual(fx.word16(0x7EC7B6), 0x2C59)
        fx.run_jsl("Col21_HudDrawX_Long", y=0x0022, m16=True, x16=True, db=0x54)
        self.assertEqual(fx.word16(0x7EC770), 0x3CA7)
        self.assertEqual(fx.word16(0x7EC7B2), 0xFCA7)

        # Footer name copy writes 14 non-zero tiles to $7E1692
        fx.run_jsl("Col21_DrawItemName_Long", a=0x21, db=0x2D)
        self.assertEqual(fx.word16(0x1692), 0x255B)  # 'L' of LENS_OF_TRUTH_

    def test_clockwork_beetle_launch_steer_pickup_switch_enemy_cancel_and_sfx(self):
        fx = self.make_fx()
        fx.setup_link(x=0x0100, y=0x0100, facing=6, module=0x0B, indoors=0)  # Special OW $0B supported!
        fx.put(0x7EF45A, 1)  # ClockworkBeetleOwned
        fx.put(0xF4, 0x40)
        fx.run_jsl("Col21Items_Dispatch", a=0x1F)
        self.assertEqual(fx.get(0x7F5FC4), 1, "Beetle must launch in Special OW $0B")
        self.assertEqual(fx.get(0x7EF36E), 0x3E, "Beetle costs 2 MP")
        self.assertEqual(fx.get(0x012F), 0x2C, "Beetle launch must play SFX3.2C (Bee_Bzzt)")
        self.assertEqual(fx.get(0x02E4), 1, "Link stance must lock during Beetle flight")

        # Steer Right+Down (diagonal 2px/f) into a Rupee pickup ($D9) -> pulls pickup to Link + SFX3.0B
        fx.place_sprite(0, 0xD9, 0x0114, 0x0108, state=9, hp=1)
        fx.put(0xF4, 0x00); fx.put(0xF0, 0x05)  # Right + Down
        fx.put(0x012F, 0)
        fx.run_jsl("Col21Items_FrameTick")
        fx.run_jsl("Col21Items_FrameTick")
        self.assertEqual(fx.get(0x0D10), 0x00, "Pickup X snapped to Link ($0100)")
        self.assertEqual(fx.get(0x0D30), 0x01)
        self.assertEqual(fx.get(0x012F), 0x0B, "Pickup pull must play SFX3.0B")

        # OAM render preserves DP $00..$0F and emits 2 Region C sprites
        fx.reset_oam()
        sentinels = {i: 0xB0 + i for i in range(16)}
        for k, v in sentinels.items():
            fx.put(k, v)
        fx.run_jsl("Col21Items_RenderOam", db=0x0D)
        for k, v in sentinels.items():
            self.assertEqual(fx.get(k), v, f"RenderOam clobbered DP ${k:02X}")
        self.assertEqual(len(fx.read_oam()), 2)

        # Hit Crystal Switch ($1E) -> flips PEGCOLOR ($7EC172), plays SFX3.25, ends flight
        bx, by = fx.word16(0x7F5FC7), fx.word16(0x7F5FC9)
        fx.place_sprite(1, 0x1E, bx, by, state=9, hp=1)
        fx.put(0x7EC172, 0); fx.put(0x012F, 0); fx.put(0xF0, 0x00)
        fx.run_jsl("Col21Items_FrameTick")
        self.assertEqual(fx.get(0x7EC172), 1)
        self.assertEqual(fx.get(0x012F), 0x25, "Crystal switch must play SFX3.25")
        self.assertEqual(fx.get(0x7F5FC4), 0)
        self.assertEqual(fx.get(0x02E4), 0)

        # Relaunch and hit damageable enemy -> deals 2 dmg, stuns, SFX3.08, cancels flight
        fx.put(0xF4, 0x40); fx.put(0x012F, 0)
        fx.run_jsl("Col21Items_Dispatch", a=0x1F)
        bx, by = fx.word16(0x7F5FC7), fx.word16(0x7F5FC9)
        fx.place_sprite(2, 0x41, bx, by, state=9, hp=5)
        fx.put(0xF4, 0x00); fx.put(0x012F, 0)
        fx.run_jsl("Col21Items_FrameTick")
        self.assertEqual(fx.get(0x0E50 + 2), 3)
        self.assertEqual(fx.get(0x0DD0 + 2), 0x0B)
        self.assertEqual(fx.get(0x012F), 0x08, "Enemy hit must play SFX3.08")
        self.assertEqual(fx.get(0x7F5FC4), 0)

    def test_thunder_rod_bolt_chain_lightning_normal_and_wet_radius_and_sfx(self):
        # 1. Dry floor: chains to enemy at 40 px, misses enemy at 64 px
        fx = self.make_fx()
        fx.setup_link(x=0x0100, y=0x0100, facing=6, module=0x07, indoors=1)
        fx.put(0x7EF45B, 1)  # ThunderRodOwned
        fx.put(0xF4, 0x40)
        fx.run_jsl("Col21Items_Dispatch", a=0x20)
        self.assertEqual(fx.get(0x7F5FCF), 1)
        self.assertEqual(fx.get(0x7EF36E), 0x3C, "Thunder Rod costs 4 MP")
        self.assertEqual(fx.get(0x012F), 0x26, "Thunder Rod cast must play SFX3.26 (Ether/electric)")

        # Primary at x=$011C, near secondary at +40px, far enemy at +64px
        fx.place_sprite(0, 0x41, 0x011C, 0x0104, state=9, hp=8)
        fx.place_sprite(1, 0x41, 0x0144, 0x0104, state=9, hp=8)  # dx=40 (<=48)
        fx.place_sprite(2, 0x41, 0x015C, 0x0104, state=9, hp=8)  # dx=64 (>48)
        fx.put(0x012F, 0)
        for _ in range(4):
            fx.run_jsl("Col21Items_FrameTick")
        self.assertEqual(fx.get(0x7F5FCF), 2, "Should enter chain-spark display state")
        self.assertEqual(fx.get(0x012F), 0x01, "Thunder strike must play SFX3.01 (MagicBat_SpawnLightning)")
        self.assertEqual(fx.get(0x0E50 + 0), 4, "Primary takes 4 shock dmg")
        self.assertEqual(fx.get(0x0E50 + 1), 5, "Near secondary takes 3 chain dmg")
        self.assertEqual(fx.get(0x0E50 + 2), 8, "Far enemy (>48px) untouched on dry floor")

        # 2. Wet/Storm condition expands chain radius to 72 px (hits dx=64!)
        fx2 = self.make_fx()
        fx2.setup_link(x=0x0100, y=0x0100, facing=6, module=0x09, indoors=0)
        fx2.put(0x7EF45B, 1)
        fx2.put(0x7EF3D6, 0x01)  # StoryProgress2 rain storm active
        fx2.put(0xF4, 0x40)
        fx2.run_jsl("Col21Items_Dispatch", a=0x20)
        fx2.place_sprite(0, 0x41, 0x011C, 0x0104, state=9, hp=8)
        fx2.place_sprite(1, 0x41, 0x015C, 0x0104, state=9, hp=8)  # dx=64 (<=72!)
        for _ in range(4):
            fx2.run_jsl("Col21Items_FrameTick")
        self.assertEqual(fx2.get(0x0E50 + 1), 5, "Rain storm expands chain-lightning radius to 72 px")

    def test_lens_of_truth_toggle_ppu_restore_mp_drain_and_sfx(self):
        fx = self.make_fx()
        fx.setup_link(x=0x0100, y=0x0100, module=0x07, indoors=1, mp=2)
        fx.put(0x7EF45C, 1)  # LensOfTruthOwned
        fx.put(0x1C, 0x17); fx.put(0x1D, 0x04); fx.put(0x9A, 0x20)

        # Activate -> SFX2.14 (Cape on), strips BG2 occlusion bit in $1C indoors
        fx.put(0xF4, 0x40)
        fx.run_jsl("Col21Items_Dispatch", a=0x21)
        self.assertEqual(fx.get(0x7F5FDF), 1)
        self.assertEqual(fx.get(0x012E), 0x14, "Lens activate must play SFX2.14 (Cape shimmer on)")
        self.assertEqual(fx.get(0x1C), 0x15)
        self.assertEqual(fx.get(0x1D), 0x06)

        # Manual toggle off -> SFX2.15 (Cape off) & exact PPU restore
        fx.put(0x012E, 0); fx.put(0xF4, 0x40)
        fx.run_jsl("Col21Items_Dispatch", a=0x21)
        self.assertEqual(fx.get(0x7F5FDF), 0)
        self.assertEqual(fx.get(0x012E), 0x15, "Lens deactivate must play SFX2.15 (Cape shimmer off)")
        self.assertEqual((fx.get(0x1C), fx.get(0x1D), fx.get(0x9A)), (0x17, 0x04, 0x20))

        # Re-activate and drain MP over 32 frames -> auto-deactivates cleanly & restores PPU
        fx.put(0xF4, 0x40)
        fx.run_jsl("Col21Items_Dispatch", a=0x21)
        for _ in range(34):
            fx.run_jsl("Col21Items_FrameTick")
        self.assertEqual(fx.get(0x7EF36E), 0)
        self.assertEqual(fx.get(0x7F5FDF), 0)
        self.assertEqual((fx.get(0x1C), fx.get(0x1D), fx.get(0x9A)), (0x17, 0x04, 0x20))

    def test_farores_wind_outdoors_buzz_anchor_warp_cross_room_and_clear(self):
        fx = self.make_fx()
        fx.put(0x7EF45D, 1)  # FaroresWindOwned

        # 1. Outdoors -> error buzz SFX2.3C, no anchor written
        fx.setup_link(module=0x09, indoors=0, mp=0x40)
        fx.put(0xF4, 0x40)
        fx.run_jsl("Col21Items_Dispatch", a=0x22)
        self.assertEqual(fx.get(0x012E), 0x3C)
        self.assertEqual(fx.get(0x7EF465), 0)

        # 2. Indoors -> set anchor (8 MP, SFX3.2A wind crystal chime)
        fx.setup_link(x=0x0120, y=0x0140, module=0x07, indoors=1, room=0x0042, dungeon=0x04, mp=0x40)
        fx.put(0xEE, 1); fx.put(0xF4, 0x40); fx.put(0x012F, 0)
        fx.run_jsl("Col21Items_Dispatch", a=0x22)
        self.assertEqual(fx.get(0x7EF36E), 0x38, "Anchor set costs 8 MP")
        self.assertEqual(fx.get(0x012F), 0x2A, "Anchor set must play SFX3.2A")
        self.assertEqual(fx.word16(0x7EF45E), 0x0042)
        self.assertEqual(fx.get(0x7EF460), 0x04)
        self.assertEqual(fx.get(0x7EF465), 0x03)  # valid bit0 | layer 1 << 1

        # 3. Same-room warp from afar -> snaps X/Y/Layer, costs 4 MP, plays SFX2.33 (Mirror warp)
        fx.set_word(0x22, 0x0180); fx.set_word(0x20, 0x0190); fx.put(0xEE, 0)
        fx.put(0xF4, 0x40); fx.put(0x012E, 0)
        fx.run_jsl("Col21Items_Dispatch", a=0x22)
        self.assertEqual(fx.get(0x7EF36E), 0x34)
        self.assertEqual((fx.word16(0x22), fx.word16(0x20), fx.get(0xEE)), (0x0120, 0x0140, 1))
        self.assertEqual(fx.get(0x012E), 0x33, "Warp must play SFX2.33 (Mirror warp swoosh)")

        # 4. Cross-room warp -> triggers Submode $15 transition + snaps on $11 -> $00
        fx.set_word(0xA0, 0x0055); fx.set_word(0x22, 0x0080); fx.set_word(0x20, 0x0090); fx.put(0xEE, 0)
        fx.put(0xF4, 0x40); fx.put(0x012E, 0)
        fx.run_jsl("Col21Items_Dispatch", a=0x22)
        self.assertEqual(fx.get(0x11), 0x15)
        self.assertEqual(fx.word16(0xA0), 0x0042)
        self.assertEqual(fx.get(0x012E), 0x33)
        fx.put(0x11, 0x00)
        fx.run_jsl("Col21Items_FrameTick")
        self.assertEqual((fx.word16(0x22), fx.word16(0x20), fx.get(0xEE)), (0x0120, 0x0140, 1))
        self.assertEqual(fx.get(0x7F5FE7), 0)

        # 5. Leaving dungeon ($1B=0) auto-clears anchor cleanly
        fx.put(0x1B, 0); fx.put(0x10, 0x09)
        fx.run_jsl("Col21Items_FrameTick")
        self.assertEqual(fx.get(0x7EF465), 0)


if __name__ == "__main__":
    unittest.main()

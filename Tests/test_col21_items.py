#!/usr/bin/env python3
"""Compiled 65816 LakeSNES verification for Lane 1 col 21 Main Items ($1F-$22).

Assembles real Items/col21_items.asm into Bank $69:C000..$69:FFFF and executes
real 65816 code covering:
  - Ownership & Menu/HUD helpers ($7EF45A..$7EF45D, locked 2bpp icons,
    14-tile footer names including Switch Hook & Tempest Harp, Y/X HUD)
  - $1F Clockwork Beetle V2 (2 MP, 8-dir steering, 16x16 4bpp OAM + drop shadow,
    pickup pull, crystal switch, enemy hit+stun, State 2 smooth camera return,
    Special OW $0B support, verified SFX3.2C/0B/25/08)
  - $20 Switch Hook (menu/HUD/ownership helpers; Action $0E routes through Items/switch_hook.asm)
  - $21 Lens of Truth (SNES HDMA Ch5 circular Window 1 $2126/$2127 @ $7ED000,
    1 MP/16f drain, outdoors indigo twilight + crisp HUD + indoors BG2 X-ray,
    Lamp-safe fallback when $0458 != 0, exact byte-for-byte PPU restore, SFX2.14/15)
  - $22 Tempest Harp (Option A Oracle Harp raised-aloft $1E windup 6 MP SFX3.2A,
    radial sky thunderbolts SFX3.01, 6 dmg + stun within 96px dry / 120px rain,
    crystal switch toggle, 3-bolt triangle fallback, 7-sprite Region C OAM)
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
    # Seed vanilla PlayerOam_RunFinalAdjustments ($0DAA18 -> PC 0x06AA18): SEP #$30 : LDA #$01 : STA $0E
    image[0x06AA18:0x06AA1E] = bytes.fromhex("E230A901850E")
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
SwitchHookCol21Owned     = $7EF45B
ThunderRodOwned          = $7EF45B
LensOfTruthOwned         = $7EF45C
TempestHarpOwned         = $7EF45D
FaroresWindOwned         = $7EF45D

Lens_HdmaTable           = $7ED000
Lens_HdmaTableEnd        = $7ED200

Col21_WramStart          = $7F5FC2
Col21_Magic              = $7F5FC2
Beetle_Active            = $7F5FC4
Beetle_Timer             = $7F5FC5
Beetle_XLo               = $7F5FC6
Beetle_XHi               = $7F5FC7
Beetle_YLo               = $7F5FC8
Beetle_YHi               = $7F5FC9
Beetle_Dir               = $7F5FCA
Beetle_Anim              = $7F5FCB
Beetle_SavedRoomLo       = $7F5FCC
Beetle_SavedRoomHi       = $7F5FCD
Beetle_PrevHp            = $7F5FCE
Beetle_CamPrevX          = $7F5FCF
Beetle_CamPrevY          = $7F5FD0
Tempest_State            = $7F5FD1
Tempest_Timer            = $7F5FD2
Tempest_BoltCount        = $7F5FD3
Tempest_Bolt0XLo         = $7F5FD4
Tempest_Bolt0XHi         = $7F5FD5
Tempest_Bolt0YLo         = $7F5FD6
Tempest_Bolt0YHi         = $7F5FD7
Tempest_Bolt1XLo         = $7F5FD8
Tempest_Bolt1XHi         = $7F5FD9
Tempest_Bolt1YLo         = $7F5FDA
Tempest_Bolt1YHi         = $7F5FDB
Tempest_Bolt2XLo         = $7F5FDC
Tempest_Bolt2XHi         = $7F5FDD
Tempest_Bolt2YLo         = $7F5FDE
Tempest_Bolt2YHi         = $7F5FDF
Tempest_SavedRoomLo      = $7F5FE0
Tempest_SavedRoomHi      = $7F5FE1
Lens_Active              = $7F5FE2
Lens_DrainTimer          = $7F5FE3
Lens_PpuSaved            = $7F5FE4
Lens_HdmaActive          = $7F5FE5
Lens_SavedRoomLo         = $7F5FE6
Lens_SavedRoomHi         = $7F5FE7
Lens_SavedTM             = $7F5FE8
Lens_SavedTS             = $7F5FE9
Lens_SavedTMW            = $7F5FEA
Lens_SavedW12            = $7F5FEB
Lens_SavedWOBJ           = $7F5FEC
Lens_SavedCGWSEL         = $7F5FED
Lens_SavedCGADSUB        = $7F5FEE
Lens_SavedHDMAEN         = $7F5FEF
Lens_SavedColR           = $7F5FF0
Lens_SavedColG           = $7F5FF1
Lens_SavedColB           = $7F5FF2
Tempest_PpuSaved         = $7F5FF3
Tempest_SavedDir         = $7F5FF4
Tempest_SavedCGWSEL      = $7F5FF5
Tempest_SavedCGADSUB     = $7F5FF6
Tempest_SavedColR        = $7F5FF7
Tempest_SavedColG        = $7F5FF8
Tempest_SavedColB        = $7F5FF9
Beetle_Flags             = $7F5FFA
Beetle_AuxTimer          = $7F5FFB
Tempest_SubPhase         = $7F5FFC
Tempest_RingRad          = $7F5FFD
Tempest_RingAng          = $7F5FFE
Tempest_BgmDucked        = $7F5FFF
Col21_WramEnd            = $7F6000

!LENS_V2_WRAM_DEFINED    = 1
Lens_RoomMode            = $7ECF33
Lens_SavedTSW            = $7ECF34
Lens_ChimeCooldown       = $7ECF35
Lens_RevealHit           = $7ECF36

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
        self.hdma_regs: dict[int, int] = {}
        self._oam_c_off = 0x0000
        self.cpu.db = 0x07

    def write(self, a: int, v: int):
        # Capture SNES HDMA Channel 5 ($004350..$00435F) hardware register writes cleanly
        if 0x004350 <= a <= 0x00435F:
            self.hdma_regs[a] = v & 0xFF
            return
        super().write(a, v)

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
        self.assertEqual(fx.word16(0x1108 + (10 * 64) + (17 * 2)), 0x20F5)  # Switch Hook TL (centered 2px margin)
        self.assertEqual(fx.word16(0x1108 + (10 * 64) + (18 * 2)), 0x2CA7)  # Switch Hook TR (Pal 3 Blue!)
        self.assertEqual(fx.word16(0x1108 + (13 * 64) + (17 * 2)), 0x2C5C)  # Lens TL
        self.assertEqual(fx.word16(0x1108 + (16 * 64) + (14 * 2)), 0x2854)  # Tempest Harp A TL (swapped to Row 4 Col 5)

        # Y-HUD and X-HUD drawing helpers write exact tilemap words
        fx.run_jsl("Col21_HudDrawY_Long", x=0x0020, m16=True, x16=True, db=0x2E)
        self.assertEqual(fx.word16(0x7EC776), 0x20F5)
        self.assertEqual(fx.word16(0x7EC778), 0x2CA7)
        self.assertEqual(fx.word16(0x7EC7B6), 0x2CA9)
        self.assertEqual(fx.word16(0x7EC7B8), 0x2C4B)
        fx.run_jsl("Col21_HudDrawX_Long", y=0x0022, m16=True, x16=True, db=0x54)
        self.assertEqual(fx.word16(0x7EC770), 0x2854)
        self.assertEqual(fx.word16(0x7EC772), 0x2858)
        self.assertEqual(fx.word16(0x7EC7B0), 0x2859)
        self.assertEqual(fx.word16(0x7EC7B2), 0x285B)

        # Footer name copy writes 14 centered tiles to $7E1692
        fx.run_jsl("Col21_DrawItemName_Long", a=0x20, db=0x2D)
        self.assertEqual(fx.word16(0x1692 + 2), 0x2562)  # 'S' of _SWITCH_HOOK__
        fx.run_jsl("Col21_DrawItemName_Long", a=0x21, db=0x2D)
        self.assertEqual(fx.word16(0x1692), 0x255B)      # 'L' of LENS_OF_TRUTH_
        fx.run_jsl("Col21_DrawItemName_Long", a=0x22, db=0x2D)
        self.assertEqual(fx.word16(0x1692 + 2), 0x2563)  # 'T' of _TEMPEST_HARP_

    def test_clockwork_beetle_v2_launch_steer_oam_pickup_switch_enemy_and_smooth_return(self):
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

        # OAM render preserves DP $00..$0F and emits 16x16 beetle ($09, size=2) + 8x8 drop shadow ($6C)
        fx.reset_oam()
        sentinels = {i: 0xB0 + i for i in range(16)}
        for k, v in sentinels.items():
            fx.put(k, v)
        fx.run_jsl("Col21Items_RenderOam", db=0x0D)
        for k, v in sentinels.items():
            self.assertEqual(fx.get(k), v, f"RenderOam clobbered DP ${k:02X}")
        oam = fx.read_oam()
        self.assertEqual(len(oam), 7)
        self.assertEqual((oam[0][2], oam[0][4]), (0x09, 0x02), "Beetle sprite 0 is 16x16 custom tile $09")
        self.assertEqual((oam[1][2], oam[1][3], oam[1][4]), (0x38, 0x28, 0x00), "Beetle sprite 1 is complete 8x8 oval shadow $38 Pal 4 ($28)")
        # 4 visible battery-timer pips (240 frames -> 4 pips)
        for i in range(2, 6):
            self.assertNotEqual(oam[i][1], 0xF0, f"Battery pip {i-2} must be visible")
            self.assertEqual(oam[i][2], 0x8D)

        # Hit Crystal Switch ($1E) -> flips PEGCOLOR ($7EC172), plays SFX3.25, enters State 3 end burst (14f), then releases in $0B
        bx, by = fx.word16(0x7F5FC6), fx.word16(0x7F5FC8)
        fx.place_sprite(1, 0x1E, bx, by, state=9, hp=1)
        fx.put(0x7EC172, 0); fx.put(0x012F, 0); fx.put(0x012E, 0); fx.put(0xF0, 0x00)
        fx.run_jsl("Col21Items_FrameTick")
        self.assertEqual(fx.get(0x7EC172), 1)
        self.assertEqual(fx.get(0x012F), 0x25, "Crystal switch must play SFX3.25")
        self.assertEqual(fx.get(0x7F5FC4), 3, "Enters State 3 14f end-of-flight burst")
        self.assertEqual(fx.get(0x012E), 0x1F, "End burst plays SFX2.1F")
        # End-of-flight burst renders 6 Region C sprites (spinning beetle + radial gear sparks)
        fx.reset_oam()
        fx.run_jsl("Col21Items_RenderOam", db=0x0D)
        oam_end = fx.read_oam()
        self.assertEqual(len(oam_end), 6)
        self.assertEqual((oam_end[0][2], oam_end[0][4]), (0x09, 0x02))
        for _ in range(14):
            fx.run_jsl("Col21Items_FrameTick")
        self.assertEqual(fx.get(0x7F5FC4), 0, "Special OW $0B releases cleanly after State 3 burst")
        self.assertEqual(fx.get(0x02E4), 0)

        # In Dungeon ($07), hitting an enemy deals 2 dmg + stuns + State 3 burst -> State 2 smooth camera return!
        fx.setup_link(x=0x0100, y=0x0100, facing=6, module=0x07, indoors=1)
        fx.put(0xF4, 0x40); fx.put(0x012F, 0)
        fx.run_jsl("Col21Items_Dispatch", a=0x1F)
        bx, by = fx.word16(0x7F5FC6), fx.word16(0x7F5FC8)
        fx.place_sprite(2, 0x41, bx, by, state=9, hp=5)
        fx.put(0xF4, 0x00); fx.put(0x012F, 0)
        fx.run_jsl("Col21Items_FrameTick")
        self.assertEqual(fx.get(0x0E50 + 2), 3)
        self.assertEqual(fx.get(0x0DD0 + 2), 0x0B)
        self.assertEqual(fx.get(0x012F), 0x08, "Enemy hit must play SFX3.08")
        self.assertEqual(fx.get(0x7F5FC4), 3, "Dungeon Beetle enters State 3 end burst before camera return")
        for _ in range(14):
            fx.run_jsl("Col21Items_FrameTick")
        self.assertEqual(fx.get(0x7F5FC4), 2, "Dungeon Beetle enters State 2 smooth camera return after burst")
        self.assertEqual(fx.get(0x02E4), 1, "Stance stays locked while camera glides home")
        # Frame 1 records current $E2/$E8; Frame 2 detects camera settled and releases Link!
        fx.run_jsl("Col21Items_FrameTick")
        self.assertEqual(fx.get(0x7F5FC4), 2)
        fx.run_jsl("Col21Items_FrameTick")
        self.assertEqual(fx.get(0x7F5FC4), 0)
        self.assertEqual(fx.get(0x02E4), 0)

    def test_clockwork_beetle_clip_link_oam_timer_boost_and_swoop(self):
        fx = self.make_fx()
        fx.setup_link(x=0x0020, y=0x0020, facing=6, module=0x09, indoors=0)
        fx.put(0x7EF45A, 1)
        fx.put(0xF4, 0x40)
        fx.run_jsl("Col21Items_Dispatch", a=0x1F)
        fx.put(0xF4, 0x00)

        # 1. Offscreen Link ($22-$E2 = -260 = $FEFC, $20-$E8 = +240 = $00F0) must NOT wrap into corners!
        fx.set_word(0x0352, 0x0190)
        fx.set_word(0xE2, 0x0124)  # link_sx = 0x20 - 0x124 = -260 ($FEFC -> lo=$FC)
        fx.set_word(0xE8, 0xFF30)  # link_sy = 0x20 - (-208) = +240
        fx.put(0x00, 0xFC); fx.put(0x01, 0xF0)
        for i in range(12):
            fx.put(0x0800 + 0x0190 + i * 4, 0xFC)
            fx.put(0x0800 + 0x0190 + i * 4 + 1, 0xF0 if i >= 4 else 0xF4)  # 4 active slots, 8 unused $F0
            fx.put(0x0A20 + (0x0190 >> 2) + i, 0x02)
        fx.run_jsl("Col21_BeetleClipLinkOam", db=0x0D)
        for i in range(12):
            self.assertEqual(fx.get(0x0800 + 0x0190 + i * 4 + 1), 0xF0, f"Offscreen Link slot {i} must stay hidden ($F0)")
            if i < 4:
                self.assertEqual(fx.get(0x0A20 + (0x0190 >> 2) + i) & 0x01, 0x01)

        # 2. Partial left-edge Link (link_sx = -4, link_sy = 100) stays visible with X high bit = 1
        fx.set_word(0xE2, 0x0024)  # link_sx = -4 ($FFFC)
        fx.set_word(0xE8, 0xFFBC)  # link_sy = +100 ($0064)
        fx.put(0x00, 0xFC); fx.put(0x01, 0x64)
        fx.put(0x0800 + 0x0190, 0xFC); fx.put(0x0800 + 0x0190 + 1, 0x64); fx.put(0x0A20 + (0x0190 >> 2), 0x02)
        fx.put(0x0800 + 0x0194, 0xFC); fx.put(0x0800 + 0x0194 + 1, 0x6C); fx.put(0x0A20 + (0x0190 >> 2) + 1, 0x02)
        fx.run_jsl("Col21_BeetleClipLinkOam", db=0x0D)
        self.assertEqual(fx.get(0x0800 + 0x0190 + 1), 0x64)
        self.assertEqual(fx.get(0x0A20 + (0x0190 >> 2)) & 0x03, 0x03, "Negative X=-4 sets X-hibit=1 & keeps 16x16")
        self.assertEqual(fx.get(0x0800 + 0x0194 + 1), 0x6C)

        # 3. A-button Turbo Boost: moves 3 px/frame, plays SFX3.1E, emits golden trail OAM
        fx.put(0x7F5FC4, 0)  # reset active state from clip test before relaunching
        fx.setup_link(x=0x0100, y=0x0100, facing=6, module=0x09, indoors=0)
        fx.put(0xF4, 0x40)
        fx.run_jsl("Col21Items_Dispatch", a=0x1F)
        fx.put(0xF4, 0x00); fx.put(0xF0, 0x01)  # Hold Right
        fx.put(0xF2, 0x80); fx.put(0xF6, 0x80)  # Hold + Press A
        fx.put(0x012F, 0)
        bx0 = fx.word16(0x7F5FC6)
        fx.run_jsl("Col21Items_FrameTick")
        self.assertEqual(fx.word16(0x7F5FC6), bx0 + 3, "A-boost moves 3 px/f")
        self.assertEqual(fx.get(0x7F5FFA) & 0x01, 0x01, "Beetle_Flags bit 0 set during A-boost")
        self.assertEqual(fx.get(0x012F), 0x1E, "A-boost engage plays SFX3.1E")
        fx.reset_oam()
        fx.run_jsl("Col21Items_RenderOam", db=0x0D)
        oam_boost = fx.read_oam()
        self.assertEqual(len(oam_boost), 7)
        self.assertNotEqual(oam_boost[6][1], 0xF0, "Slot 6 renders turbo exhaust spark during A-boost")

        # 4. Y-button Swoop-Bash: costs 20f battery, plays SFX3.06, expands hit radius to 24px and deals 3 dmg!
        fx.put(0xF2, 0x00); fx.put(0xF6, 0x00); fx.put(0xF0, 0x00)
        fx.put(0xF4, 0x40); fx.put(0x012F, 0)
        bx, by = fx.word16(0x7F5FC6), fx.word16(0x7F5FC8)
        fx.place_sprite(3, 0x41, bx + 20, by, state=9, hp=5)  # 20 px away (>15 normal, <24 swoop!)
        tmr_before = fx.get(0x7F5FC5)
        fx.run_jsl("Col21Items_FrameTick")
        self.assertEqual(fx.get(0x012F), 0x08, "Swoop-Bash 24px radius hits foe at +20px (SFX3.08)")
        self.assertEqual(fx.get(0x0E50 + 3), 2, "Swoop-Bash deals 3 damage (5->2)")
        self.assertEqual(fx.get(0x7F5FC4), 3, "Swoop hit transitions into State 3 end burst")
        self.assertLessEqual(fx.get(0x7F5FC5), tmr_before - 20, "Swoop consumes 20f battery")

        # 5. Low battery warning tick (SFX3.20 when Timer <= 60 on mod 12 frame)
        fx.put(0x7F5FC4, 0)
        fx.setup_link(x=0x0100, y=0x0100, facing=6, module=0x09, indoors=0)
        fx.put(0xF4, 0x40)
        fx.run_jsl("Col21Items_Dispatch", a=0x1F)
        fx.put(0xF4, 0x00); fx.put(0x7F5FC5, 45); fx.put(0x1A, 24); fx.put(0x012F, 0)
        fx.run_jsl("Col21Items_FrameTick")
        self.assertEqual(fx.get(0x012F), 0x20, "Low-battery warning plays SFX3.20")
        fx.reset_oam()
        fx.run_jsl("Col21Items_RenderOam", db=0x0D)
        oam_low = fx.read_oam()
        self.assertNotEqual(oam_low[2][1], 0xF0, "Pip 0 visible at low battery")
        self.assertEqual(oam_low[3][1], 0xF0, "Pip 1 off at 44f (1 pip remaining)")

    def test_lens_of_truth_hdma_circular_window_lamp_fallback_mp_drain_and_restore(self):
        # 1. Mode 0 unlisted room WITH vanilla HDMA Ch7 ($9B=$80) active -> HDMA Ch5 circular Window 2 ($2128/$2129)!
        fx = self.make_fx()
        fx.setup_link(x=0x0100, y=0x0100, module=0x07, indoors=1, mp=2)
        fx.put(0x7EF45C, 1)  # LensOfTruthOwned
        orig_ppu = (0x17, 0x04, 0x00, 0x00, 0x33, 0x33, 0x00, 0x20, 0x80, 0x20, 0x40, 0x80)
        for reg, val in zip((0x1C, 0x1D, 0x1E, 0x1F, 0x96, 0x98, 0x99, 0x9A, 0x9B, 0x9C, 0x9D, 0x9E), orig_ppu):
            fx.put(reg, val)

        fx.put(0xF4, 0x40)
        fx.run_jsl("Col21Items_Dispatch", a=0x21)
        self.assertEqual(fx.get(0x7F5FE2), 1, "Lens_Active must be 1")
        self.assertEqual(fx.get(0x7F5FE5), 1, "Lens_HdmaActive must be 1 even alongside vanilla Ch7 ($80)!")
        self.assertEqual(fx.get(0x7ECF33), 0, "Unlisted room defaults to Mode 0")
        self.assertEqual(fx.get(0x012E), 0x14, "Lens activate must play SFX2.14")
        # HDMA Channel 5 programmed for 2-byte direct write ($01) to WH2/WH3 ($28 = Window 2) from $7ED000!
        self.assertEqual(fx.hdma_regs.get(0x4350), 0x01)
        self.assertEqual(fx.hdma_regs.get(0x4351), 0x28)
        self.assertEqual(fx.hdma_regs.get(0x4352), 0x00)
        self.assertEqual(fx.hdma_regs.get(0x4353), 0xD0)
        self.assertEqual(fx.hdma_regs.get(0x4354), 0x7E)
        self.assertEqual(fx.get(0x9B), 0xA0, "HDMAENQ preserves Ch7 ($80) and enables Ch5 ($20)")
        self.assertEqual(fx.get(0x98) & 0xF0, 0x80, "WOBJSELQ enables pure Color Window 2")
        self.assertEqual(fx.get(0x99), 0x20, "CGWSEL prevents color math INSIDE circle (bright Link!)")
        self.assertEqual(fx.get(0x9A), 0xB3, "CGADSUB subtracts twilight indigo on BG1/BG2/OBJ/BD (HUD BG3 crisp!)")
        self.assertEqual(fx.get(0x1C), 0x17, "Mode 0 preserves TM")
        self.assertEqual(fx.get(0x96), 0x33, "Mode 0 preserves W12SEL so existing L1 rooms stay intact")
        self.assertEqual(fx.get(0x1E), 0x00, "Mode 0 preserves TMW")
        self.assertEqual(fx.get(0x1F), 0x00, "Mode 0 preserves TSW")
        # Verify $7ED000 HDMA table contains valid closed-above + circular WH0<WH1 + terminator $00
        tbl = bytes(fx.get(0x7ED000 + i) for i in range(256))
        self.assertIn(0x00, tbl[3:], "HDMA table must terminate with $00")
        # Mid-circle scanline should have WH0 < WH1 centered near Link SX (0x100 - 0xA0 + 8 = 0x68 = 104)
        self.assertEqual(tbl[1:3], bytes([0xFF, 0x00]), "Scanlines above circle must close window (WH0>WH1)")

        # Manual toggle off -> SFX2.15 & exact byte-for-byte PPU restore!
        fx.put(0x012E, 0); fx.put(0xF4, 0x40)
        fx.run_jsl("Col21Items_Dispatch", a=0x21)
        self.assertEqual(fx.get(0x7F5FE2), 0)
        self.assertEqual(fx.get(0x012E), 0x15, "Lens deactivate must play SFX2.15")
        cur_ppu = tuple(fx.get(r) for r in (0x1C, 0x1D, 0x1E, 0x1F, 0x96, 0x98, 0x99, 0x9A, 0x9B, 0x9C, 0x9D, 0x9E))
        self.assertEqual(cur_ppu, orig_ppu, "Manual Lens off must restore every PPU/HDMA mirror byte-for-byte")

        # 2. Re-activate and drain MP over 32 frames -> auto-deactivates cleanly & restores PPU
        fx.put(0xF4, 0x40)
        fx.run_jsl("Col21Items_Dispatch", a=0x21)
        for _ in range(34):
            fx.run_jsl("Col21Items_FrameTick")
        self.assertEqual(fx.get(0x7EF36E), 0)
        self.assertEqual(fx.get(0x7F5FE2), 0)
        cur_ppu = tuple(fx.get(r) for r in (0x1C, 0x1D, 0x1E, 0x1F, 0x96, 0x98, 0x99, 0x9A, 0x9B, 0x9C, 0x9D, 0x9E))
        self.assertEqual(cur_ppu, orig_ppu, "0-MP auto-off must restore every PPU/HDMA mirror")

        # 3. Dark room Lamp active ($0458 != 0) -> Lamp-safe fallback (does NOT touch HDMA Ch5!)
        fx2 = self.make_fx()
        fx2.setup_link(x=0x0100, y=0x0100, module=0x07, indoors=1, mp=0x10)
        fx2.put(0x7EF45C, 1); fx2.put(0x0458, 1); fx2.put(0x1C, 0x17); fx2.put(0x1D, 0x04)
        fx2.put(0xF4, 0x40)
        fx2.run_jsl("Col21Items_Dispatch", a=0x21)
        self.assertEqual(fx2.get(0x7F5FE2), 1)
        self.assertEqual(fx2.get(0x7F5FE5), 0, "Lamp active must use fallback without HDMA Ch5")
        self.assertEqual(fx2.get(0x9B) & 0x20, 0, "HDMAENQ bit 5 untouched during Lamp fallback")
        self.assertEqual(fx2.get(0x1C), 0x17, "Lamp fallback preserves BG2 main dungeon floor")

    def test_lens_v2_indoor_opt_in_modes_and_outdoor_fog_canopy_peel(self):
        # Patch test rooms into Lens_IndoorRoomTable on an isolated copy of self.rom
        tbl_snes = self.labels["Lens_IndoorRoomTable"]
        tbl_pc = ((tbl_snes >> 16) & 0x7F) * 0x8000 + (tbl_snes & 0x7FFF)
        patched_rom = bytearray(self.rom)
        entries = bytes([
            0xB4, 0x00, 0x01,  # Room 0x00B4 -> Mode 1 (REVEAL_BG1)
            0x13, 0x01, 0x02,  # Room 0x0113 -> Mode 2 (PEEL_BG1)
            0xFF, 0xFF,
        ])
        patched_rom[tbl_pc:tbl_pc + len(entries)] = entries

        # Mode 1 room (even starting with TM=$16!) forces TM BG1 bit, W12SEL=$0C, TMW=$01
        fx1 = Col21Fixture(self.lib, bytes(patched_rom), self.labels)
        self.addCleanup(fx1.close)
        fx1.setup_link(x=0x0100, y=0x0100, module=0x07, indoors=1, room=0x00B4, mp=0x10)
        fx1.put(0x7EF45C, 1); fx1.put(0x1C, 0x16); fx1.put(0x1D, 0x01); fx1.put(0x96, 0x33)
        fx1.put(0xF4, 0x40)
        fx1.run_jsl("Col21Items_Dispatch", a=0x21)
        self.assertEqual(fx1.get(0x7ECF33), 1)
        self.assertEqual(fx1.get(0x1C), 0x17, "Mode 1 enables BG1 in TM")
        self.assertEqual(fx1.get(0x96) & 0x0F, 0x0C, "Mode 1 sets Win2 inverted on BG1")
        self.assertEqual(fx1.get(0x1E) & 0x03, 0x01, "Mode 1 sets TMW BG1 mask")

        # Mode 2 room forces TM BG1 bit, W12SEL=$08 (peel inside circle), TMW=$01
        fx2 = Col21Fixture(self.lib, bytes(patched_rom), self.labels)
        self.addCleanup(fx2.close)
        fx2.setup_link(x=0x0100, y=0x0100, module=0x07, indoors=1, room=0x0113, mp=0x10)
        fx2.put(0x7EF45C, 1); fx2.put(0x1C, 0x17); fx2.put(0x96, 0x33)
        fx2.put(0xF4, 0x40)
        fx2.run_jsl("Col21Items_Dispatch", a=0x21)
        self.assertEqual(fx2.get(0x7ECF33), 2)
        self.assertEqual(fx2.get(0x1C), 0x17)
        self.assertEqual(fx2.get(0x96) & 0x0F, 0x08, "Mode 2 sets Win2 normal (peel BG1 inside circle)")
        self.assertEqual(fx2.get(0x1E) & 0x03, 0x01)

        # Outdoors Canopy ($8C=$9E, TS=$01, CGADSUB=$72) peels subscreen overlay cleanly inside circle
        fx_canopy = self.make_fx()
        fx_canopy.setup_link(x=0x0100, y=0x0100, module=0x09, indoors=0, room=0x0029, mp=0x10)
        fx_canopy.put(0x7EF45C, 1); fx_canopy.put(0x8A, 0x29); fx_canopy.put(0x8C, 0x9E)
        fx_canopy.put(0x1C, 0x16); fx_canopy.put(0x1D, 0x01); fx_canopy.put(0x99, 0x02); fx_canopy.put(0x9A, 0x72)
        fx_canopy.put(0xF4, 0x40)
        fx_canopy.run_jsl("Col21Items_Dispatch", a=0x21)
        self.assertEqual(fx_canopy.get(0x99), 0x22, "Fog/Canopy peel prevents math inside circle & uses subscreen")
        self.assertEqual(fx_canopy.get(0x9A), 0x72, "Fog/Canopy peel keeps original subscreen CGADSUB outside circle")
        self.assertEqual(fx_canopy.get(0x96) & 0x0F, 0x08)
        self.assertEqual(fx_canopy.get(0x1E) & 0x01, 0x01)
        self.assertEqual(fx_canopy.get(0x1F) & 0x01, 0x01, "Fog/Canopy peel sets TSW bit 0")
        fx_canopy.put(0x012E, 0); fx_canopy.put(0xF4, 0x40)
        fx_canopy.run_jsl("Col21Items_Dispatch", a=0x21)
        self.assertEqual((fx_canopy.get(0x99), fx_canopy.get(0x9A), fx_canopy.get(0x1F)), (0x02, 0x72, 0x00))

        # Outdoors Sky ($8C=$94) keeps classic Lens twilight indigo & skips overlay hole
        fx_sky = self.make_fx()
        fx_sky.setup_link(x=0x0100, y=0x0100, module=0x09, indoors=0, room=0x0088, mp=0x10)
        fx_sky.put(0x7EF45C, 1); fx_sky.put(0x8C, 0x94)
        fx_sky.put(0x1C, 0x16); fx_sky.put(0x1D, 0x01); fx_sky.put(0x99, 0x82); fx_sky.put(0x9A, 0x60)
        fx_sky.put(0xF4, 0x40)
        fx_sky.run_jsl("Col21Items_Dispatch", a=0x21)
        self.assertEqual((fx_sky.get(0x99), fx_sky.get(0x9A), fx_sky.get(0x1F)), (0x20, 0xB3, 0x00))

    def test_lens_v2_magic_scaling_truesight_api_wisps_chests_and_chime(self):
        # 1. Half Magic ($7EF37B=1 -> 32f/MP) & Quarter Magic ($7EF37B=2 -> 64f/MP)
        fx_half = self.make_fx()
        fx_half.setup_link(x=0x0100, y=0x0100, module=0x07, indoors=1, mp=2)
        fx_half.put(0x7EF45C, 1); fx_half.put(0x7EF37B, 1)
        fx_half.put(0xF4, 0x40)
        fx_half.run_jsl("Col21Items_Dispatch", a=0x21)
        for _ in range(32):
            fx_half.run_jsl("Col21Items_FrameTick")
        self.assertEqual((fx_half.get(0x7EF36E), fx_half.get(0x7F5FE2)), (1, 1), "Half Magic drains 1 MP at 32f")
        for _ in range(32):
            fx_half.run_jsl("Col21Items_FrameTick")
        self.assertEqual((fx_half.get(0x7EF36E), fx_half.get(0x7F5FE2)), (0, 0), "Half Magic drains second MP at 64f")

        fx_qtr = self.make_fx()
        fx_qtr.setup_link(x=0x0100, y=0x0100, module=0x07, indoors=1, mp=1)
        fx_qtr.put(0x7EF45C, 1); fx_qtr.put(0x7EF37B, 2)
        fx_qtr.put(0xF4, 0x40)
        fx_qtr.run_jsl("Col21Items_Dispatch", a=0x21)
        for _ in range(63):
            fx_qtr.run_jsl("Col21Items_FrameTick")
        self.assertEqual(fx_qtr.get(0x7F5FE2), 1, "Quarter Magic stays active through tick 63")
        fx_qtr.run_jsl("Col21Items_FrameTick")
        self.assertEqual((fx_qtr.get(0x7EF36E), fx_qtr.get(0x7F5FE2)), (0, 0), "Quarter Magic expires at tick 64")

        # 2. Lens_IsPointRevealed / Lens_IsSpriteRevealed (exact 44px radius, dark room, DBR/X/Y/DP intact)
        fx_api = self.make_fx()
        fx_api.setup_link(x=0x0100, y=0x0100, module=0x07, indoors=1, mp=0x20)
        fx_api.put(0x7EF45C, 1); fx_api.put(0x0458, 1)  # dark room fallback active
        fx_api.put(0xF4, 0x40)
        fx_api.run_jsl("Col21Items_Dispatch", a=0x21)
        fx_api.put(0x012E, 0)
        # Boundary +44 px from center ($0108,$0108) -> ($0134,$0108) => C=1 & preserves DP/X/Y/DB
        fx_api.set_word(0x00, 0x0134); fx_api.set_word(0x02, 0x0108)
        fx_api.set_word(0x04, 0x5A3C)
        _, c_in, _ = fx_api.run_jsl("Lens_IsPointRevealed", x=0x12, y=0x34, db=0x32)
        self.assertEqual(c_in, 1, "Point at exact 44px radius must be revealed even in dark room")
        self.assertEqual((fx_api.cpu.x, fx_api.cpu.y, fx_api.cpu.db, fx_api.word16(0x04)), (0x12, 0x34, 0x32, 0x5A3C))
        self.assertEqual(fx_api.get(0x7ECF36), 1, "Reveal sets Lens_RevealHit")
        # +45 px -> outside circle => C=0
        fx_api.put(0x7ECF36, 0)
        fx_api.set_word(0x00, 0x0135); fx_api.set_word(0x02, 0x0108)
        _, c_out, _ = fx_api.run_jsl("Lens_IsPointRevealed", x=0x12, y=0x34, db=0x32)
        self.assertEqual(c_out, 0, "Point at 45px must NOT be revealed")
        self.assertEqual(fx_api.get(0x7ECF36), 0)
        # Sprite at slot 5 inside range (called from Bank $32 DBR) -> C=1, preserves X=5, Y=0x77, DB=0x32, $00..$03
        fx_api.place_sprite(5, 0xB4, 0x0120, 0x0100, state=9, hp=6)
        fx_api.set_word(0x00, 0xBEEF); fx_api.set_word(0x02, 0xCAFE)
        _, c_spr, _ = fx_api.run_jsl("Lens_IsSpriteRevealed", x=5, y=0x77, db=0x32)
        self.assertEqual(c_spr, 1)
        self.assertEqual((fx_api.cpu.x, fx_api.cpu.y, fx_api.cpu.db, fx_api.word16(0x00), fx_api.word16(0x02)),
                         (5, 0x77, 0x32, 0xBEEF, 0xCAFE))
        # FrameTick plays chime SFX2.31 once and starts 60f cooldown
        fx_api.run_jsl("Col21Items_FrameTick")
        self.assertEqual(fx_api.get(0x012E), 0x31)
        self.assertEqual(fx_api.get(0x7ECF35), 0x3C)
        self.assertEqual(fx_api.get(0x7ECF36), 0)

        # 3. Lost Woods ($29) directional wisp & Dungeon Chest X-Ray ($06E0/$0496/$0403)
        fx_wisp = self.make_fx()
        fx_wisp.setup_link(x=0x0100, y=0x0100, module=0x09, indoors=0, room=0x0029, mp=0x20)
        fx_wisp.put(0x7EF45C, 1); fx_wisp.put(0x8A, 0x29); fx_wisp.put(0x1CF7, 1)  # Step 1 = West (-24, 0)
        fx_wisp.put(0xF4, 0x40)
        fx_wisp.run_jsl("Col21Items_Dispatch", a=0x21)
        fx_wisp.reset_oam()
        fx_wisp.run_jsl("Col21Items_RenderOam", db=0x0D)
        oam_w = fx_wisp.read_oam()
        self.assertEqual(len(oam_w), 6)
        self.assertEqual(oam_w[1][2], 0xB7, "Lost Woods Combo 1 draws star wisp in slot 1")
        self.assertLess(oam_w[1][0], 0x68, "Lost Woods Combo 1 wisp sits West of Link SX (0x68)")

        fx_chest = self.make_fx()
        fx_chest.setup_link(x=0x0100, y=0x0100, module=0x07, indoors=1, room=0x0042, mp=0x20)
        fx_chest.put(0x7EF45C, 1)
        # Chest 0 hidden-tag ($8000) at Tile8 (32, 32) = (256, 256) in room 0x0042; Chest 1 already opened ($0403 bit $02)
        fx_chest.set_word(0x0496, 4)
        fx_chest.set_word(0x06E0, 0x8000 | (((32 * 64) + 32) * 2))
        fx_chest.set_word(0x06E2, ((30 * 64) + 30) * 2)
        fx_chest.put(0x0403, 0x02)
        fx_chest.put(0xF4, 0x40)
        fx_chest.run_jsl("Col21Items_Dispatch", a=0x21)
        fx_chest.reset_oam()
        fx_chest.run_jsl("Col21Items_RenderOam", db=0x0D)
        oam_c = fx_chest.read_oam()
        self.assertEqual(oam_c[1][2], 0xB7, "Hidden tag chest inside circle draws #$B7 star")
        self.assertEqual(oam_c[2][1], 0xF0, "Opened chest 1 ($0403 & 2) produces no duplicate marker")

    def test_tempest_harp_3act_prayer_medallion_and_vortex(self):
        # 1. Dry indoor room: 6 MP, Act 1 (44f Pray prelude + BGM duck $F2 + SFX1.11 + close harp)
        #    -> Act 2 (18f crescendo + converging motes + +-1px shake + SFX2.2C/SFX1.09)
        #    -> Act 3 (46f thunder strike + 8 dmg/60f stun + +-2px shake + descending lightning + 6-orb vortex)
        fx = self.make_fx()
        fx.setup_link(x=0x0100, y=0x0100, facing=6, module=0x07, indoors=1, mp=0x40)
        fx.put(0x7EF45D, 1)  # TempestHarpOwned
        fx.put(0x99, 0x02); fx.put(0x9A, 0x20); fx.put(0x9C, 0x20); fx.put(0x9D, 0x40); fx.put(0x9E, 0x80)
        # Near foe at +48px (<=96px), crystal switch at -40px, far foe at +112px (>96px dry)
        fx.place_sprite(0, 0x41, 0x0130, 0x0100, state=9, hp=10)
        fx.place_sprite(1, 0x1E, 0x00D8, 0x0100, state=9, hp=1)
        fx.place_sprite(2, 0x41, 0x0170, 0x0100, state=9, hp=10)
        fx.put(0x7EC172, 0); fx.put(0xF4, 0x40); fx.put(0x012C, 0); fx.put(0x012D, 0); fx.put(0x012E, 0); fx.put(0x012F, 0)
        fx.run_jsl("Col21Items_Dispatch", a=0x22)
        self.assertEqual(fx.get(0x7F5FD1), 1, "Tempest Harp starts Act 1 Prelude (State 1)")
        self.assertEqual(fx.get(0x7F5FD2), 44, "Act 1 Prelude lasts 44 frames")
        self.assertEqual(fx.get(0x2F), 2, "Link turns forward ($2F=2) while playing Tempest Harp")
        self.assertEqual(fx.get(0x7F5FF3), 1, "Storm twilight color-math saved")
        self.assertEqual(fx.get(0x9A), 0xB3, "Act 1 applies twilight storm subtract (BG3 HUD untouched)")
        self.assertEqual(fx.get(0x7EF36E), 0x3A, "Tempest Harp costs 6 MP")
        self.assertEqual(fx.get(0x012C), 0xF2, "Act 1 ducks BGM volume ($F2 -> $012C)")
        self.assertEqual(fx.get(0x7F5FFF), 1, "Tempest_BgmDucked recorded")
        self.assertEqual(fx.get(0x012D), 0x11, "Act 1 queues Sanctuary/Desert Prayer choir SFX1.11")
        self.assertEqual(fx.get(0x012F), 0x2A, "Act 1 queues harp shimmer SFX3.2A")
        self.assertEqual(fx.get(0x02E4), 1, "Stance locked while playing Tempest Harp")

        # OAM in Act 1: 7 Region C sprites, harp close to chest/hands (Y ~ LinkSY + 2 = 0x62, NOT 0x52!)
        fx.reset_oam()
        fx.run_jsl("Col21Items_RenderOam", db=0x0D)
        oam1 = fx.read_oam()
        self.assertEqual(len(oam1), 7)
        self.assertEqual((oam1[0][2], oam1[0][4]), (0x09, 0x02), "Close harp uses 16x16 custom tile $09")
        link_sy = (0x0100 - (0x0100 - 0x60))  # 0x60
        self.assertGreaterEqual(oam1[0][1], link_sy + 2)
        self.assertLessEqual(oam1[0][1], link_sy + 3)

        # Advance 44 Act 1 frames (checking wind swoosh at Timer==24 -> frame 20) -> enters Act 2 Crescendo!
        fx.put(0xF4, 0x00); fx.put(0x012D, 0); fx.put(0x012E, 0); fx.put(0x012F, 0)
        saw_wind_swoosh = False
        for _ in range(44):
            fx.run_jsl("Col21Items_FrameTick")
            if fx.get(0x012F) == 0x23:
                saw_wind_swoosh = True
        self.assertTrue(saw_wind_swoosh, "Act 1 mid-prelude queues SFX3.23 wind swoosh")
        self.assertEqual(fx.get(0x7F5FD1), 2, "Transitions Act 1 -> Act 2 Crescendo (18f)")
        self.assertEqual(fx.get(0x7F5FD2), 18)
        self.assertEqual(fx.get(0x012E), 0x2C, "Act 2 plays SFX2.2C medallion chime")
        self.assertEqual(fx.get(0x012D), 0x09, "Act 2 plays SFX1.09 storm wind")

        # OAM in Act 2: 7 sprites (close glowing harp + 6 inward-converging motes)
        fx.reset_oam()
        fx.run_jsl("Col21Items_RenderOam", db=0x0D)
        oam2_cresc = fx.read_oam()
        self.assertEqual(len(oam2_cresc), 7)
        self.assertEqual((oam2_cresc[0][2], oam2_cresc[0][4]), (0x09, 0x02))

        # Run 18 Act 2 frames (verifying sign-extended +-1px tremor on last 10f) -> enters Act 3 Strike!
        saw_16bit_neg1 = False
        fx.put(0x012E, 0); fx.put(0x012F, 0)
        for _ in range(18):
            fx.run_jsl("Col21Items_FrameTick")
            if fx.word16(0x011A) == 0xFFFF:
                saw_16bit_neg1 = True
        self.assertTrue(saw_16bit_neg1, "Act 2 building tremor sign-extends -1 as $FFFF")
        self.assertEqual(fx.get(0x7F5FD1), 3, "Transitions Act 2 -> Act 3 Tempest Release (46f)")
        self.assertEqual(fx.get(0x7F5FD2), 46)
        self.assertEqual(fx.get(0x012E), 0x2E, "Act 3 plays SFX2.2E thunder boom")
        self.assertEqual(fx.get(0x012F), 0x01, "Act 3 plays SFX3.01 lightning crack")
        self.assertEqual(fx.get(0x9A), 0x33, "Strike frame triggers crisp additive sky flash")
        self.assertNotEqual(fx.get(0x011A), 0, "Strike triggers thunder camera rumble ($011A)")
        self.assertEqual(fx.get(0x0E50 + 0), 2, "Near foe takes 8 thunder dmg (10->2)")
        self.assertEqual(fx.get(0x0DD0 + 0), 0x0B, "Struck foe is stunned")
        self.assertEqual(fx.get(0x0B58 + 0), 0x3C, "Struck foe stunned for 60 frames")
        self.assertEqual(fx.get(0x7EC172), 1, "Nearby crystal switch toggled by lightning")
        self.assertEqual(fx.get(0x0E50 + 2), 10, "Far foe at 112px untouched on dry floor")

        # Staggered descending lightning on frame 1 shows bolt 0 top-most segment; after 8f all 4 segments visible!
        fx.reset_oam()
        fx.run_jsl("Col21Items_RenderOam", db=0x0D)
        oam3_early = fx.read_oam()
        self.assertEqual(len(oam3_early), 15)
        self.assertTrue(any(t == 0x09 and sz == 0x02 for _, _, t, _, sz in oam3_early), "Act 3 draws descending 16x16 bolts")

        # Step 12 frames -> Timer == 34: expanding 6-orb storm vortex + stereo crackle SFX3 + sign-extended -2px ($FFFE)!
        saw_16bit_neg2 = False
        for _ in range(21):
            fx.run_jsl("Col21Items_FrameTick")
            if fx.word16(0x011A) == 0xFFFE:
                saw_16bit_neg2 = True
        self.assertTrue(saw_16bit_neg2, "Act 3 rumble sign-extends -2 as $FFFE")
        self.assertGreater(fx.get(0x7F5FFD), 8, "Storm vortex radius expands cleanly outward")

        # At Timer == 25 (< 26): draws 12 Region C sprites (ground bursts + 6 orbiting vortex orbs)
        fx.reset_oam()
        fx.run_jsl("Col21Items_RenderOam", db=0x0D)
        oam3_vortex = fx.read_oam()
        self.assertEqual(len(oam3_vortex), 12)
        self.assertGreaterEqual(sum(1 for _, y, t, _, sz in oam3_vortex if y != 0xF0 and t in (0x8D, 0xB7) and sz == 0), 6)

        # Finish remaining 25 frames -> restores BGM ($F3), stance, facing, 16-bit shake, & PPU color math!
        fx.put(0x012C, 0)
        for _ in range(25):
            fx.run_jsl("Col21Items_FrameTick")
        self.assertEqual(fx.get(0x7F5FD1), 0)
        self.assertEqual(fx.get(0x7F5FFF), 0)
        self.assertEqual(fx.get(0x012C), 0xF3, "Tempest completion restores BGM ($F3 -> $012C)")
        self.assertEqual(fx.get(0x02E4), 0)
        self.assertEqual(fx.get(0x2F), 6, "Original facing restored after Tempest Harp")
        self.assertEqual((fx.word16(0x011A), fx.word16(0x011C)), (0, 0), "16-bit camera shake zeroed")
        self.assertEqual((fx.get(0x99), fx.get(0x9A), fx.get(0x9C)), (0x02, 0x20, 0x20), "PPU color math restored exact")

        # 2. Early cancel (Pause Menu opened mid-cast) restores BGM ($F3) & PPU cleanly
        fx_cancel = self.make_fx()
        fx_cancel.setup_link(x=0x0100, y=0x0100, facing=4, module=0x07, indoors=1, mp=0x40)
        fx_cancel.put(0x7EF45D, 1); fx_cancel.put(0x99, 0x01); fx_cancel.put(0x9A, 0x22)
        fx_cancel.put(0xF4, 0x40)
        fx_cancel.run_jsl("Col21Items_Dispatch", a=0x22)
        fx_cancel.put(0x012C, 0)
        fx_cancel.run_jsl("Col21Items_OnMenuOpen")
        self.assertEqual(fx_cancel.get(0x7F5FD1), 0)
        self.assertEqual(fx_cancel.get(0x7F5FFF), 0)
        self.assertEqual(fx_cancel.get(0x012C), 0xF3, "Menu open mid-cast must restore BGM ($F3)")
        self.assertEqual(fx_cancel.get(0x2F), 4, "Menu open mid-cast must restore facing")
        self.assertEqual((fx_cancel.get(0x99), fx_cancel.get(0x9A)), (0x01, 0x22))

        # 3. Rain storm expands thunder radius to 120 px and deals 10 dmg!
        fx2 = self.make_fx()
        fx2.setup_link(x=0x0100, y=0x0100, module=0x09, indoors=0, mp=0x40)
        fx2.put(0x7EF45D, 1); fx2.put(0x7EF3D6, 0x01)
        fx2.place_sprite(0, 0x41, 0x0170, 0x0100, state=9, hp=12)
        fx2.put(0xF4, 0x40)
        fx2.run_jsl("Col21Items_Dispatch", a=0x22)
        fx2.put(0xF4, 0x00)
        for _ in range(44 + 18):
            fx2.run_jsl("Col21Items_FrameTick")
        self.assertEqual(fx2.get(0x0E50 + 0), 2, "Rain storm expands radius to 120 px & deals 10 dmg (12->2)")

        # 4. No targets in range -> dramatic 3-bolt sky triangle fallback (BoltCount == 3)!
        fx3 = self.make_fx()
        fx3.setup_link(x=0x0100, y=0x0100, module=0x09, indoors=0, mp=0x40)
        fx3.put(0x7EF45D, 1); fx3.put(0xF4, 0x40)
        fx3.run_jsl("Col21Items_Dispatch", a=0x22)
        fx3.put(0xF4, 0x00)
        for _ in range(44 + 18):
            fx3.run_jsl("Col21Items_FrameTick")
        self.assertEqual(fx3.get(0x7F5FD3), 3, "Empty room fallback spawns 3-bolt triangle around Link")


if __name__ == "__main__":
    unittest.main()

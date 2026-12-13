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
    # Seed vanilla Room $0100 Chest Game roll ($01EEF7 -> PC 0x00EEF7): JSL $0DBA71 : AND #$0F : BRA $01EF08
    image[0x00EEF7:0x00EEFF] = bytes.fromhex("2271BA0D290F8009")
    # Seed receipt GFX / Width / Prop tables ($09:8404 / $09:8450 / $09:849C)
    receipt_meta = {
        0x1A: (0x12, 0x02, 0x02),  # Magic Mirror (16x16, pal 2)
        0x24: (0x0F, 0x00, 0x02),  # Small Key (8x16, pal 2)
        0x27: (0x13, 0x02, 0x02),  # Single Bomb (16x16, pal 2)
        0x32: (0x22, 0x02, 0x04),  # Big Key (16x16, pal 4)
        0x34: (0x24, 0x00, 0x04),  # 1 Rupee (8x16, pal 4)
        0x3D: (0x2B, 0x02, 0x02),  # Fairy Bottle (16x16, pal 2)
        0x45: (0x32, 0x00, 0x04),  # Small Magic (8x16, pal 4)
        0x46: (0x36, 0x02, 0x04),  # 300 Rupees (16x16, pal 4)
    }
    for item_id, (gfx, wid, prp) in receipt_meta.items():
        image[0x048404 + item_id] = gfx
        image[0x048450 + item_id] = wid
        image[0x04849C + item_id] = prp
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

!COL21_SLOT09_DIRTY_DEFINED = 1
Col21_Slot09Dirty        = $7F5AD4
GoldstarOrHookshot       = $7E1E79

!LENS_V2_WRAM_DEFINED    = 1
Lens_RoomMode            = $7ECF33
Lens_SavedTSW            = $7ECF34
Lens_ChimeCooldown       = $7ECF35
Lens_RevealHit           = $7ECF36
Lens_LoadedItemId        = $7ECF37
Lens_RevealArtReady      = $7ECF38
Lens_RevealArtWidth      = $7ECF39
Lens_RevealArtProp       = $7ECF3A
Lens_ChestGameWin        = $7ECF3B
Lens_ChestGameSeen       = $7ECF3C
Lens_HoleShown           = $7ECF3D

; D3 cell $65 Lens-only crawl mouth defines (Core/symbols.asm, ccd91cd16 y27)
!LensHole65_Room         = $0065
!LensHole65_TileX        = 27
!LensHole65_TileY        = 27
!LensHole65_Offset       = (!LensHole65_TileY*64+!LensHole65_TileX)*2
!LensHole65_Buf          = $7E4000
!LensHole65_Vram         = $1000+(!LensHole65_TileY*32)+!LensHole65_TileX
!LensHole65_WorldX       = $0A00+(!LensHole65_TileX*8)+12
!LensHole65_WorldY       = $0C00+(!LensHole65_TileY*8)+20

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

; Stub $00:D4ED (GetAnimatedSpriteTile_variable) writing recognizable top/bottom bytes to $7E:BD40/$BD80
org $00D4ED
  STA.l $7EBD40
  CLC : ADC.b #$10
  STA.l $7EBD80
  RTL

; Stub $01:EBF6 / $01:EBFB / $01:E96E Chest Table (Room 0x0113 -> $1A Mirror, 0x004A -> $24 Key, 0x0007 big -> $32 Big Key)
org $01EBF6
  dw $0009
org $01EBFB
  dl $01E96E
org $01E96E
  dw $0113 : db $1A
  dw $004A : db $24
  dw $8007 : db $32

; Stub Bank $5C Pot Table for Room $00C9 (Key $08, Switch $88, Fairy $14, Magic $0D)
org $01E6C8
  db $5C
org $01DB69+($00C9*2)
  dw $E49D
org $5CE49D
  dw $1040 : db $08               ; (32, 32) -> (264, 264) Small Key ($24)
  dw $1044 : db $88               ; (34, 32) -> (280, 264) Floor Switch
  dw $1140 : db $14               ; (32, 34) -> (264, 280) Fairy ($3D)
  dw $1144 : db $0D               ; (34, 34) -> (280, 280) Magic ($45)
  dw $1048 : db $01               ; (36, 32) -> (296, 264) Filler pot (must NOT trigger switch!)
  dw $1148 : db $80               ; (36, 34) -> (296, 280) Star Switch ($80 must trigger!)
  dw $FFFF

; Stub Room $0100 Chest Game return ($01EED7 / $01EF08) & GetRandomInt ($0DBA71, strictly < $0DBA88)
org $01EED7
  db $47, $34, $46, $34, $46, $46, $34, $47, $46, $47, $34, $46, $47, $34, $46, $47
org $01EF08
  TAX
  LDA.l $01EED7, X
  STA.b $0C
  STX.b $C8
  RTL
org $0DBA71
  LDA.b #$05
  RTL

; Stub OAM_AllocateFromRegionC (intercepted by harness)
org ${STUB_OAM_C:06X}
  RTL

; Stub CustomObjectHandler3_MinishWallHole (Dungeons/d3_prison_objects.asm)
org $73B800
CustomObjectHandler3_MinishWallHole:
  incbin "Dungeons/Objects/Data/minish_wall_hole.bin"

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
        self.ppu_io: dict[int, int] = {}
        self.dma_transfers: list[tuple[int, int, int, int]] = []
        self._oam_c_off = 0x0000
        self.cpu.db = 0x07

    def write(self, a: int, v: int):
        # Capture SNES HDMA Ch5 ($004350..$00435F) and NMI DMA0/VRAM ($2116..$4305, $420B) writes cleanly
        lo = a & 0xFFFF
        if (a >> 16) in (0x00, 0x07, 0x0D) or (a >> 16) < 0x40:
            if 0x4350 <= lo <= 0x435F:
                self.hdma_regs[lo] = v & 0xFF
                return
            if lo in (0x2116, 0x2117, 0x4302, 0x4303, 0x4304, 0x4305, 0x4306):
                self.ppu_io[lo] = v & 0xFF
                return
            if lo == 0x420B:
                if v & 0x01:
                    vram = self.ppu_io.get(0x2116, 0) | (self.ppu_io.get(0x2117, 0) << 8)
                    src = self.ppu_io.get(0x4302, 0) | (self.ppu_io.get(0x4303, 0) << 8)
                    bank = self.ppu_io.get(0x4304, 0)
                    sz = self.ppu_io.get(0x4305, 0) | (self.ppu_io.get(0x4306, 0) << 8)
                    self.dma_transfers.append((vram, bank, src, sz))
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

    def test_lens_shrine_glove_floor_reveals_only_authored_footing(self):
        fx = self.make_fx()
        # B101 earned east approach and the room's BG1 lava subscreen blend.
        fx.setup_link(x=0x0800 + 309, y=0x0E00 + 126, room=0x0074)
        fx.put(0x7EF45C, 1)
        fx.put(0x1C, 0x16)
        fx.put(0x1D, 0x01)
        fx.put(0x99, 0x02)
        fx.put(0x9A, 0x20)
        fx.put(0xAE, 0x3E)
        fx.set_word(0x0496, 2)
        fx.set_word(0x06E0, 0x08BE)  # Chest position is populated even before torch four.

        # Jared's tile8 collision footprint and B101's four observed BG2 rock words.
        spans = {19: range(29, 35), 20: range(29, 35), 21: range(29, 35), 22: range(30, 34)}
        floor = {(x, y) for y, columns in spans.items() for x in columns}
        donor = ((0x0CFE, 0x0CFF), (0x0CEE, 0x0CEF))
        reveal, cover = {}, {}
        for y in range(16, 25):
            for x in range(26, 38):
                index = y * 64 + x
                old_word = 0x4000 + index  # Unique covers catch row, column, and layer mix-ups.
                fx.set_word(0x7E2000 + 2 * index, old_word)
                fx.put(0x7F2000 + index, 0 if (x, y) in floor else 0x20)
                if (x, y) in floor:
                    vram_word = (x // 32) * 0x400 + y * 32 + x % 32
                    reveal[vram_word] = donor[y % 2][x % 2]
                    cover[vram_word] = old_word
        tilemaps = bytes(fx.ram[0x2000:0x6000])
        collision = bytes(fx.ram[0x12000:0x14000])

        def press_lens():
            fx.put(0xF4, 0x40)
            fx.run_jsl("Col21Items_Dispatch", a=0x21)
            fx.put(0xF4, 0)

        def consume_stripes(expected):
            # Native $14=1 queue: big-endian address and byte count minus one,
            # followed by little-endian tile words. No run may cross a screen block.
            self.assertEqual(fx.get(0x14), 1)
            queue = bytes(fx.ram[0x1002:0x1002 + fx.word16(0x1000)])
            self.assertEqual(fx.get(0x1002 + len(queue)), 0xFF)
            cursor, runs = 0, 0
            actual = {}
            while cursor < len(queue):
                addr = int.from_bytes(queue[cursor:cursor + 2], "big")
                length = int.from_bytes(queue[cursor + 2:cursor + 4], "big") + 1
                self.assertIn(length, (4, 6))
                cursor += 4
                self.assertLessEqual(cursor + length, len(queue))
                self.assertLessEqual(addr % 32 + length // 2, 32)
                for offset in range(0, length, 2):
                    dest = addr + offset // 2
                    self.assertNotIn(dest, actual)
                    actual[dest] = int.from_bytes(queue[cursor + offset:cursor + offset + 2], "little")
                cursor += length
                runs += 1
            self.assertEqual(runs, 8)
            self.assertEqual(actual, expected)
            self.assertEqual(bytes(fx.ram[0x2000:0x6000]), tilemaps)
            self.assertEqual(bytes(fx.ram[0x12000:0x14000]), collision)
            fx.set_word(0x1000, 0)
            fx.put(0x14, 0)

        fx.run_jsl("Col21Items_FrameTick")
        self.assertEqual(fx.word16(0x1000), 0)
        press_lens()
        fx.run_jsl("Col21Items_FrameTick")
        self.assertEqual((fx.get(0x1C), fx.get(0x1D), fx.get(0x99), fx.get(0x9A)),
                         (0x16, 0x01, 0x02, 0x20))
        consume_stripes(reveal)
        self.assertEqual(fx.get(0x7ECF36), 1, "The first reveal requests the discovery chime")
        fx.set_word(0x22, 0x0800 + 249)
        fx.set_word(0x20, 0x0E00 + 144)
        fx.run_jsl("Col21Items_FrameTick")
        self.assertEqual(fx.word16(0x1000), 0)
        fx.run_jsl("Col21Items_RenderOam", db=0x0D)
        self.assertEqual(len([p for p in fx.read_oam() if p[1] != 0xF0]), 1,
                         "Only the Lens orbit is visible before the four torches")
        self.assertEqual(fx.get(0x7ECF38), 0)
        fx.put(0x7ECF36, 0)  # Consume the initial discovery hit.
        fx.put(0x7ECF35, 0)
        fx.put(0x012E, 0)
        fx.run_jsl("Col21Items_FrameTick")
        fx.run_jsl("Col21Items_FrameTick")
        self.assertEqual((fx.get(0x7ECF36), fx.get(0x7ECF35), fx.get(0x012E)), (0, 0, 0),
                         "Standing on the visible floor must not restart its discovery chime")

        # Walking away with the Lens still active, then turning it off at the landing.
        fx.set_word(0x22, 0x0800 + 350)
        fx.run_jsl("Col21Items_FrameTick")
        consume_stripes(cover)
        fx.set_word(0x22, 0x0800 + 249)
        fx.run_jsl("Col21Items_FrameTick")
        consume_stripes(reveal)
        fx.put(0x14, 2)  # An occupied NMI queue delays the hide until the next free frame.
        press_lens()
        fx.run_jsl("Col21Items_FrameTick")
        self.assertEqual((fx.get(0x14), fx.word16(0x1000)), (2, 0))
        fx.put(0x14, 0)
        fx.run_jsl("Col21Items_FrameTick")
        consume_stripes(cover)

        # Leaving with a free queue restores the cover while $074 still owns the map.
        press_lens()
        fx.run_jsl("Col21Items_FrameTick")
        consume_stripes(reveal)
        fx.put(0x11, 1)
        fx.run_jsl("Col21Items_FrameTick")
        self.assertEqual(fx.get(0x7F5FE2), 0)
        consume_stripes(cover)
        fx.put(0x11, 0)

        # Leaving during another transfer cannot write a deferred $074 stripe into $083.
        press_lens()
        fx.run_jsl("Col21Items_FrameTick")
        consume_stripes(reveal)
        fx.put(0x14, 2)
        fx.put(0x11, 1)
        fx.run_jsl("Col21Items_FrameTick")
        self.assertEqual((fx.get(0x7F5FE2), fx.get(0x14), fx.word16(0x1000)), (0, 2, 0))
        fx.set_word(0xA0, 0x0083)
        fx.put(0x11, 0)
        fx.put(0x14, 0)
        fx.run_jsl("Col21Items_FrameTick")
        self.assertEqual((fx.get(0x7ECF3E), fx.get(0x14), fx.word16(0x1000)), (0, 0, 0))
        press_lens()
        fx.run_jsl("Col21Items_FrameTick")
        self.assertEqual(fx.get(0x7F5FE2), 1)
        self.assertEqual(fx.word16(0x1000), 0)
        self.assertEqual((fx.get(0x99), fx.get(0x9A)), (0x20, 0xB3))

    def test_glove_floor_yields_to_four_torch_chest_then_retries(self):
        fx = self.make_fx()
        fx.setup_link(x=0x0800 + 315, y=0x0E00 + 145, room=0x0074)
        fx.put(0x7EF45C, 1)
        for offset in (0x0540, 0x0546, 0x0554, 0x055E):
            fx.set_word(offset, 0x8000)

        def toggle_lens():
            fx.put(0xF4, 0x40)
            fx.run_jsl("Col21Items_Dispatch", a=0x21)
            fx.put(0xF4, 0)

        def check_frame(shown, cue, stripe_bytes):
            fx.run_jsl("Col21Items_FrameTick")
            self.assertEqual(fx.get(0x7ECF3E), shown)
            self.assertEqual(fx.get(0x7ECF36), cue)
            self.assertEqual(fx.word16(0x1000), stripe_bytes)

        # Tag slot A is about to reset the upload cursor. Do not signal a reveal
        # until room tags have had their turn, even if that takes two frames.
        fx.put(0xAE, 0x3E)
        toggle_lens()
        check_frame(shown=0, cue=0, stripe_bytes=0)
        check_frame(shown=0, cue=0, stripe_bytes=0)
        fx.put(0xAE, 0)
        check_frame(shown=1, cue=1, stripe_bytes=76)
        fx.put(0x14, 0)
        fx.set_word(0x1000, 0)

        # The native dispatcher uses the same chest routine for tag slot B.
        # After Lens-off, the shown flag must keep this pending hide ticking.
        fx.put(0xAF, 0x3E)
        toggle_lens()
        check_frame(shown=1, cue=0, stripe_bytes=0)
        fx.put(0xAF, 0)
        check_frame(shown=0, cue=0, stripe_bytes=76)
        fx.put(0x14, 0)
        fx.set_word(0x1000, 0)

        # The dungeon dispatcher skips both tags when $04C7 is set.
        fx.put(0xAE, 0x3E)
        fx.put(0x04C7, 1)
        toggle_lens()
        check_frame(shown=1, cue=1, stripe_bytes=76)

    def test_menu_waits_for_shrine_cover_before_reusing_stripe_buffer(self):
        fx = self.make_fx()
        fx.setup_link(x=0x0800 + 315, y=0x0E00 + 145, room=0x0074)
        fx.put(0x7EF45C, 1)
        fx.put(0xF4, 0x40)
        fx.run_jsl("Col21Items_Dispatch", a=0x21)
        fx.run_jsl("Col21Items_FrameTick")
        self.assertEqual(fx.get(0x7ECF3E), 1)
        fx.put(0x10, 0x0E)
        fx.put(0x11, 1)

        def menu_waits():
            _, wait, _ = fx.run_jsl("Lens_PrepareMenuOpen", db=0x2D)
            return wait

        # The visible reveal has transferred. Another uploader owns this NMI.
        fx.set_word(0x1000, 0)
        fx.put(0x14, 2)
        self.assertTrue(menu_waits())
        self.assertEqual((fx.get(0x7F5FE2), fx.get(0x7ECF3E)), (0, 1))
        self.assertEqual((fx.get(0x14), fx.word16(0x1000)), (2, 0))

        # Retry queues the cover once. Raw menu drawing must wait until the
        # native NMI has consumed this stripe, even though Shown is now zero.
        fx.put(0x14, 0)
        self.assertTrue(menu_waits())
        self.assertEqual((fx.get(0x7ECF3E), fx.get(0x14), fx.word16(0x1000)), (0, 1, 76))
        self.assertTrue(menu_waits())
        self.assertEqual(fx.word16(0x1000), 76)
        fx.put(0x14, 0)
        fx.set_word(0x1000, 0)
        self.assertFalse(menu_waits())

        # Other rooms, the high room-page alias, and outdoors keep their timing.
        fx.put(0x14, 1)
        for room, indoors in ((0x0083, 1), (0x0174, 1), (0x0074, 0)):
            fx.set_word(0xA0, room)
            fx.put(0x1B, indoors)
            self.assertFalse(menu_waits())
            self.assertEqual(fx.get(0x14), 1)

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

        # 3. Glacier Mist / Lost Sea ($BD) directional wisp (E->W->W->E) while $A5/$29 emit NO wisp, & Dungeon Chest X-Ray
        fx_wisp = self.make_fx()
        fx_wisp.setup_link(x=0x0100, y=0x0100, module=0x09, indoors=0, room=0x00BD, mp=0x20)
        fx_wisp.put(0x7EF45C, 1); fx_wisp.put(0x8A, 0xBD); fx_wisp.put(0x1CF7, 0)  # Step 0 = East (+24, 0)
        fx_wisp.put(0xF4, 0x40)
        fx_wisp.run_jsl("Col21Items_Dispatch", a=0x21)
        fx_wisp.reset_oam()
        fx_wisp.run_jsl("Col21Items_RenderOam", db=0x0D)
        oam_w = fx_wisp.read_oam()
        self.assertEqual(len(oam_w), 6)
        self.assertEqual(oam_w[1][2], 0xB7, "Glacier Mist ($BD) Combo 0 draws star wisp in slot 1")
        self.assertGreater(oam_w[1][0], 0x68, "Glacier Mist ($BD) Combo 0 wisp sits East of Link SX (0x68)")

        fx_wisp.put(0x1CF7, 1)  # Step 1 = West (-24, 0)
        fx_wisp.reset_oam()
        fx_wisp.run_jsl("Col21Items_RenderOam", db=0x0D)
        oam_w1 = fx_wisp.read_oam()
        self.assertEqual(oam_w1[1][2], 0xB7, "Glacier Mist ($BD) Combo 1 draws star wisp in slot 1")
        self.assertLess(oam_w1[1][0], 0x68, "Glacier Mist ($BD) Combo 1 wisp sits West of Link SX (0x68)")

        fx_lw = self.make_fx()
        fx_lw.setup_link(x=0x0100, y=0x0100, module=0x09, indoors=0, room=0x0029, mp=0x20)
        fx_lw.put(0x7EF45C, 1); fx_lw.put(0x8A, 0x29); fx_lw.put(0x1CF7, 1)
        fx_lw.put(0xF4, 0x40)
        fx_lw.run_jsl("Col21Items_Dispatch", a=0x21)
        fx_lw.reset_oam()
        fx_lw.run_jsl("Col21Items_RenderOam", db=0x0D)
        oam_lw = fx_lw.read_oam()
        self.assertEqual(oam_lw[1][1], 0xF0, "Lost Woods ($29) does NOT emit Lens path wisp (pin c10ea0d810)")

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

        # 4. Darmani Spirit ($F2, Subtype=$05, SprMiscB=$09) reveals #$B7 glint while ordinary $F2 does not
        fx_dar = self.make_fx()
        fx_dar.setup_link(x=0x0100, y=0x0100, module=0x09, indoors=0, room=0x00B0, mp=0x20)
        fx_dar.put(0x7EF45C, 1); fx_dar.put(0x8A, 0xB0)
        fx_dar.place_sprite(0, 0xF2, 0x0120, 0x0100, state=9, hp=6)
        fx_dar.put(0x0E30 + 0, 0x05)  # SprSubtype = Darmani
        fx_dar.put(0x0DB0 + 0, 0x09)  # SprMiscB = GoronRole_DarmaniSpirit
        fx_dar.place_sprite(1, 0xF2, 0x0118, 0x0100, state=9, hp=6)
        fx_dar.put(0x0E30 + 1, 0x04)  # SprSubtype = MM Kalyxo
        fx_dar.put(0x0DB0 + 1, 0x01)  # SprMiscB = VillageElder
        fx_dar.put(0xF4, 0x40)
        fx_dar.run_jsl("Col21Items_Dispatch", a=0x21)
        fx_dar.reset_oam()
        fx_dar.run_jsl("Col21Items_RenderOam", db=0x0D)
        oam_d = fx_dar.read_oam()
        self.assertEqual(oam_d[1][2], 0xB7, "Darmani Spirit ($F2 Sub $05 Role $09) draws Lens reveal glint")
        self.assertEqual(oam_d[2][1], 0xF0, "Ordinary Goron NPC ($F2 Sub $04 Role $01) emits no Lens glint")

    def test_tempest_harp_3act_prayer_medallion_and_vortex(self):
        # 1. Dry indoor room: 6 MP, Act 1 (72f Pray prelude + BGM duck $F2 + SFX1.11 + close harp)
        #    -> Act 2 (36f crescendo + converging motes + +-1px shake + SFX2.2C/SFX1.09)
        #    -> Act 3 (60f thunder strike + 8 dmg/60f stun + +-2px shake + descending lightning + 6-orb vortex)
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
        self.assertEqual(fx.get(0x7F5FD2), 72, "Act 1 Prelude lasts 72 frames")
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

        # Advance 72 Act 1 frames (checking wind swoosh at Timer==40 -> frame 32) -> enters Act 2 Crescendo!
        fx.put(0xF4, 0x00); fx.put(0x012D, 0); fx.put(0x012E, 0); fx.put(0x012F, 0)
        saw_wind_swoosh = False
        for _ in range(72):
            fx.run_jsl("Col21Items_FrameTick")
            if fx.get(0x012F) == 0x23:
                saw_wind_swoosh = True
        self.assertTrue(saw_wind_swoosh, "Act 1 mid-prelude queues SFX3.23 wind swoosh")
        self.assertEqual(fx.get(0x7F5FD1), 2, "Transitions Act 1 -> Act 2 Crescendo (36f)")
        self.assertEqual(fx.get(0x7F5FD2), 36)
        self.assertEqual(fx.get(0x012E), 0x2C, "Act 2 plays SFX2.2C medallion chime")
        self.assertEqual(fx.get(0x012D), 0x09, "Act 2 plays SFX1.09 storm wind")

        # OAM in Act 2: 7 sprites (close glowing harp + 6 inward-converging motes)
        fx.reset_oam()
        fx.run_jsl("Col21Items_RenderOam", db=0x0D)
        oam2_cresc = fx.read_oam()
        self.assertEqual(len(oam2_cresc), 7)
        self.assertEqual((oam2_cresc[0][2], oam2_cresc[0][4]), (0x09, 0x02))

        # Run 36 Act 2 frames (verifying sign-extended +-1px tremor on last 20f) -> enters Act 3 Strike!
        saw_16bit_neg1 = False
        fx.put(0x012E, 0); fx.put(0x012F, 0)
        for _ in range(36):
            fx.run_jsl("Col21Items_FrameTick")
            if fx.word16(0x011A) == 0xFFFF:
                saw_16bit_neg1 = True
        self.assertTrue(saw_16bit_neg1, "Act 2 building tremor sign-extends -1 as $FFFF")
        self.assertEqual(fx.get(0x7F5FD1), 3, "Transitions Act 2 -> Act 3 Tempest Release (60f)")
        self.assertEqual(fx.get(0x7F5FD2), 60)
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

        # Step 27 frames -> Timer == 33 (< 34): expanding 6-orb storm vortex + stereo crackle SFX3 + sign-extended -2px ($FFFE)!
        saw_16bit_neg2 = False
        for _ in range(27):
            fx.run_jsl("Col21Items_FrameTick")
            if fx.word16(0x011A) == 0xFFFE:
                saw_16bit_neg2 = True
        self.assertTrue(saw_16bit_neg2, "Act 3 rumble sign-extends -2 as $FFFE")
        self.assertGreater(fx.get(0x7F5FFD), 8, "Storm vortex radius expands cleanly outward")

        # At Timer == 33 (< 34): draws 12 Region C sprites (ground bursts + 6 orbiting vortex orbs)
        fx.reset_oam()
        fx.run_jsl("Col21Items_RenderOam", db=0x0D)
        oam3_vortex = fx.read_oam()
        self.assertEqual(len(oam3_vortex), 12)
        self.assertGreaterEqual(sum(1 for _, y, t, _, sz in oam3_vortex if y != 0xF0 and t in (0x8D, 0xB7) and sz == 0), 6)

        # Finish remaining 33 frames -> restores BGM ($F3), stance, facing, 16-bit shake, & PPU color math!
        fx.put(0x012C, 0)
        for _ in range(33):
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
        for _ in range(72 + 36):
            fx2.run_jsl("Col21Items_FrameTick")
        self.assertEqual(fx2.get(0x0E50 + 0), 2, "Rain storm expands radius to 120 px & deals 10 dmg (12->2)")

        # 4. No targets in range -> dramatic 3-bolt sky triangle fallback (BoltCount == 3)!
        fx3 = self.make_fx()
        fx3.setup_link(x=0x0100, y=0x0100, module=0x09, indoors=0, mp=0x40)
        fx3.put(0x7EF45D, 1); fx3.put(0xF4, 0x40)
        fx3.run_jsl("Col21Items_Dispatch", a=0x22)
        fx3.put(0xF4, 0x00)
        for _ in range(72 + 36):
            fx3.run_jsl("Col21Items_FrameTick")
        self.assertEqual(fx3.get(0x7F5FD3), 3, "Empty room fallback spawns 3-bolt triangle around Link")

    def test_lens_v25_chest_pot_bombable_and_chest_game_reveals(self):
        # 1. Room 0x0113 chest -> real 16x16 Magic Mirror ($1A, gfx=$12) + NMI DMA to $4090/$4190
        fx = self.make_fx()
        fx.setup_link(x=0x0100, y=0x0100, module=0x07, indoors=1, room=0x0113, mp=0x40)
        fx.put(0x7EF45C, 1)
        fx.set_word(0x0496, 2)
        fx.set_word(0x06E0, 0x1040)  # Tile8 (32, 32) = (256, 256)
        fx.put(0xF4, 0x40)
        fx.run_jsl("Col21Items_Dispatch", a=0x21)
        fx.reset_oam()
        fx.run_jsl("Col21Items_RenderOam", db=0x0D)
        oam = fx.read_oam()
        self.assertEqual(len(oam), 6)
        self.assertEqual(fx.get(0x7ECF37), 0x1A, "Mirror chest caches item ID $1A")
        self.assertEqual(fx.get(0x7ECF38), 1, "Lens_RevealArtReady enabled for NMI")
        self.assertEqual((fx.get(0x7ECF39), fx.get(0x7ECF3A)), (2, 2))
        self.assertEqual((fx.get(0x7EBD40), fx.get(0x7EBD80)), (0x12, 0x22))
        self.assertEqual((oam[1][2], oam[1][3], oam[1][4]), (0x09, 0x34, 0x02), "Mirror emits 16x16 $09 Pal 2")

        fx.dma_transfers.clear()
        fx.run_jsl("Col21Items_NmiUpload", db=0x00)
        self.assertEqual(
            fx.dma_transfers,
            [(0x4090, 0x7E, 0xBD40, 0x0040), (0x4190, 0x7E, 0xBD80, 0x0040)],
            "NMI DMA uploads Lens revealed art from $7E:BD40/$BD80 to VRAM $4090/$4190",
        )
        self.assertEqual(fx.get(0x7F5AD4), 1, "Col21_Slot09Dirty set after writing $4090/$4190")

        # Turn Lens off -> next NMI DMA restores exact vanilla 128B Hookshot tiles to $4090/$4190 & clears dirty flag
        fx.put(0xF4, 0x40)
        fx.run_jsl("Col21Items_Dispatch", a=0x21)
        fx.put(0xF4, 0x00)
        fx.put(0x2F, 0x00)  # Up/Down facing -> HookshotClawVanillaGfx+$00/$40
        fx.put(0x0301, 0); fx.put(0x037A, 0)
        fx.dma_transfers.clear()
        fx.run_jsl("Col21Items_NmiUpload", db=0x00)
        src_addr = self.labels["HookshotClawVanillaGfx"]
        expected_restore = [
            (0x4090, (src_addr >> 16) & 0xFF, src_addr & 0xFFFF, 0x0040),
            (0x4190, (src_addr >> 16) & 0xFF, (src_addr + 0x40) & 0xFFFF, 0x0040),
        ]
        self.assertEqual(
            fx.dma_transfers,
            expected_restore,
            "Idle after Col21 $4090 use restores vanilla Hookshot claw/shaft to $4090/$4190",
        )
        self.assertEqual(fx.get(0x7F5AD4), 0, "Col21_Slot09Dirty cleared after restore")

        # Facing Left/Right ($2F=4) restores the L/R vanilla pair (+$80/$C0) when dirty
        fx.put(0x2F, 0x04)
        fx.put(0x7F5AD4, 1)
        fx.dma_transfers.clear()
        fx.run_jsl("Col21Items_NmiUpload", db=0x00)
        self.assertEqual(
            fx.dma_transfers,
            [
                (0x4090, (src_addr >> 16) & 0xFF, (src_addr + 0x80) & 0xFFFF, 0x0040),
                (0x4190, (src_addr >> 16) & 0xFF, (src_addr + 0xC0) & 0xFFFF, 0x0040),
            ],
            "Left/Right idle restore uses L/R vanilla Hookshot tiles (+$80/$C0)",
        )
        self.assertEqual(fx.get(0x7F5AD4), 0, "Col21_Slot09Dirty cleared after L/R restore")
        fx.put(0x2F, 0x00)

        # Switch Hook active shot ($07F8 == #$A5) sets dirty flag even with $037A=$04;
        # regular Hookshot ($037A=$04, $07F8=0, GoldstarOrHookshot!=2) restores $4090/$4190 immediately,
        # while active Goldstar ($7E1E79 == 2) does NOT clobber Ball & Chain with Hookshot.
        fx.put(0x07F8, 0xA5); fx.put(0x037A, 0x04)
        fx.put(0x0C4A, 0x1F); fx.put(0x0C72, 0x00); fx.put(0x0268, 0x00)
        fx.dma_transfers.clear()
        fx.run_jsl("Col21Items_NmiUpload", db=0x00)
        self.assertEqual(len(fx.dma_transfers), 2)
        self.assertEqual(fx.get(0x7F5AD4), 1, "Switch Hook upload marks Col21_Slot09Dirty")

        fx.put(0x07F8, 0x00); fx.put(0x7E1E79, 0x02)  # Goldstar active -> preserve Ball & Chain
        fx.dma_transfers.clear()
        fx.run_jsl("Col21Items_NmiUpload", db=0x00)
        self.assertEqual(fx.dma_transfers, [], "Active Goldstar must not be overwritten by Hookshot restore")
        self.assertEqual(fx.get(0x7F5AD4), 1)

        fx.put(0x7E1E79, 0x01)  # Regular Hookshot active -> immediate restore!
        fx.dma_transfers.clear()
        fx.run_jsl("Col21Items_NmiUpload", db=0x00)
        self.assertEqual(fx.dma_transfers, expected_restore, "Regular Hookshot fire restores vanilla $4090/$4190")
        self.assertEqual(fx.get(0x7F5AD4), 0)

        # 2. Room 0x004A Small Key ($24, width=0) -> stacked 8x16 sprites ($09 + $19 at +8 Y)
        fx_k = self.make_fx()
        fx_k.setup_link(x=0x0100, y=0x0100, module=0x07, indoors=1, room=0x004A, mp=0x40)
        fx_k.put(0x7EF45C, 1)
        fx_k.set_word(0x0496, 2)
        fx_k.set_word(0x06E0, 0x1040)
        fx_k.put(0xF4, 0x40)
        fx_k.run_jsl("Col21Items_Dispatch", a=0x21)
        fx_k.reset_oam()
        fx_k.run_jsl("Col21Items_RenderOam", db=0x0D)
        oam_k = fx_k.read_oam()
        self.assertEqual(fx_k.get(0x7ECF37), 0x24)
        self.assertEqual(fx_k.get(0x7ECF39), 0)
        self.assertEqual((oam_k[1][2], oam_k[1][4]), (0x09, 0x00))
        self.assertEqual((oam_k[2][2], oam_k[2][4]), (0x19, 0x00))
        self.assertEqual(oam_k[2][1], (oam_k[1][1] + 8) & 0xFF, "8x16 bottom tile $19 sits 8px below $09")

        # 3. Busy-receipt safety ($02E4=1 / $0C4A[0]=$22): preserves $7E:BD40 and skips NMI DMA
        fx_busy = self.make_fx()
        fx_busy.setup_link(x=0x0100, y=0x0100, module=0x07, indoors=1, room=0x0113, mp=0x40)
        fx_busy.put(0x7EF45C, 1)
        fx_busy.set_word(0x0496, 2)
        fx_busy.set_word(0x06E0, 0x1040)
        fx_busy.put(0xF4, 0x40)
        fx_busy.run_jsl("Col21Items_Dispatch", a=0x21)
        fx_busy.put(0x7EBD40, 0xAA)
        fx_busy.put(0x0C4A, 0x22)
        fx_busy.reset_oam()
        fx_busy.run_jsl("Col21Items_RenderOam", db=0x0D)
        oam_b = fx_busy.read_oam()
        self.assertEqual(fx_busy.get(0x7ECF38), 0, "Busy receipt must clear Lens_RevealArtReady")
        self.assertEqual(fx_busy.get(0x7ECF37), 0xFF, "Busy receipt must invalidate Lens_LoadedItemId")
        self.assertEqual(fx_busy.get(0x7EBD40), 0xAA, "Busy receipt must not clobber $7E:BD40")
        self.assertEqual((oam_b[1][2], oam_b[1][4]), (0x8D, 0x00))
        fx_busy.dma_transfers.clear()
        fx_busy.run_jsl("Col21Items_NmiUpload", db=0x00)
        self.assertEqual(fx_busy.dma_transfers, [])

        # 4. Room 0x00C9 Pot Secrets (Key $08, Switch $88, Fairy $14, Magic $0D, filler $01, Star Switch $80)
        fx_p = self.make_fx()
        fx_p.setup_link(x=0x0108, y=0x0108, module=0x07, indoors=1, room=0x00C9, mp=0x40)
        fx_p.put(0x7EF45C, 1)
        fx_p.put(0x7F2820, 0x70)   # $1040 Key pot intact
        fx_p.put(0x7F2822, 0x71)   # $1044 Floor Switch pot intact
        fx_p.put(0x7F2824, 0x74)   # $1048 Filler $01 pot intact (must NOT trigger switch!)
        fx_p.put(0xF4, 0x40)
        fx_p.run_jsl("Col21Items_Dispatch", a=0x21)
        fx_p.reset_oam()
        fx_p.run_jsl("Col21Items_RenderOam", db=0x0D)
        oam_p1 = fx_p.read_oam()
        self.assertEqual(fx_p.get(0x7ECF37), 0x24, "Pot Key reveals Small Key $24")
        self.assertEqual((oam_p1[1][2], oam_p1[2][2], oam_p1[3][2]), (0x09, 0x19, 0xB7),
                         "Intact Key pot draws $09+$19 and Switch pot draws #$B7 star")
        self.assertEqual(oam_p1[4][1], 0xF0, "Filler pot ($01) must NOT draw a switch or item marker")

        # Mark Key pot collected ($7EF580+(0xC9*2) bit 0) & smash Switch ($27); enable Fairy ($7F28A0=$72) + Star Switch $80 ($7F28A4=$75)
        fx_p.set_word(0x7EF580 + (0x00C9 * 2), 0x0001)
        fx_p.put(0x7F2822, 0x27)
        fx_p.put(0x7F2824, 0x27)
        fx_p.put(0x7F28A0, 0x72)
        fx_p.put(0x7F28A4, 0x75)
        fx_p.reset_oam()
        fx_p.run_jsl("Col21Items_RenderOam", db=0x0D)
        oam_p2 = fx_p.read_oam()
        self.assertEqual(fx_p.get(0x7ECF37), 0x3D, "Fairy pot reveals Fairy $3D once Key/Switch gone")
        self.assertEqual(fx_p.get(0x7EBD40), 0x2B)
        self.assertEqual((oam_p2[1][2], oam_p2[1][4]), (0x09, 0x02))
        self.assertEqual(oam_p2[2][2], 0xB7, "Star Switch ($80) draws #$B7 marker")
        self.assertEqual(oam_p2[3][1], 0xF0, "Collected/smashed pots must vanish cleanly")

        # Smash Fairy + Star Switch pots, enable Magic pot ($7F28A2=$73) -> Small Magic $45 (gfx=$32)
        fx_p.put(0x7F28A0, 0x27)
        fx_p.put(0x7F28A4, 0x27)
        fx_p.put(0x7F28A2, 0x73)
        fx_p.reset_oam()
        fx_p.run_jsl("Col21Items_RenderOam", db=0x0D)
        self.assertEqual((fx_p.get(0x7ECF37), fx_p.get(0x7EBD40)), (0x45, 0x32))

        # 5. Bombable floor ($7E:0500 = $3030) -> reveals Single Bomb $27 (gfx=$13) and clears on $FFFF
        fx_bf = self.make_fx()
        fx_bf.setup_link(x=0x0108, y=0x0108, module=0x07, indoors=1, room=0x0055, mp=0x40)
        fx_bf.put(0x7EF45C, 1)
        fx_bf.set_word(0x042C, 2)
        fx_bf.set_word(0x0500, 0x3030)
        fx_bf.set_word(0x0540, 0x1040)
        fx_bf.put(0xF4, 0x40)
        fx_bf.run_jsl("Col21Items_Dispatch", a=0x21)
        fx_bf.reset_oam()
        fx_bf.run_jsl("Col21Items_RenderOam", db=0x0D)
        oam_bf = fx_bf.read_oam()
        self.assertEqual((fx_bf.get(0x7ECF37), fx_bf.get(0x7EBD40)), (0x27, 0x13))
        self.assertEqual((oam_bf[1][2], oam_bf[1][4]), (0x09, 0x02))
        fx_bf.set_word(0x0500, 0xFFFF)
        fx_bf.reset_oam()
        fx_bf.run_jsl("Col21Items_RenderOam", db=0x0D)
        self.assertEqual(fx_bf.get(0x7ECF38), 0, "Bombed floor clears RevealArtReady")
        self.assertEqual(fx_bf.read_oam()[1][1], 0xF0)

        # 6. Room $0100 Village Chest Game: reveals $46 (300r) on winning chest & honors win on $01:EEF7
        fx_mg = self.make_fx()
        fx_mg.setup_link(x=0x0080, y=0x018C, module=0x07, indoors=1, room=0x0100, mp=0x40)
        fx_mg.put(0x7EF45C, 1)
        fx_mg.put(0xF4, 0x40)
        fx_mg.run_jsl("Col21Items_Dispatch", a=0x21)
        # Force deterministic win=2 while checking chest 1 ($0080) & chest 2 ($00A8) both in range!
        fx_mg.put(0x7ECF3C, 1)
        fx_mg.put(0x7ECF3B, 2)
        fx_mg.reset_oam()
        fx_mg.run_jsl("Col21Items_RenderOam", db=0x0D)
        oam_mg = fx_mg.read_oam()
        self.assertEqual((fx_mg.get(0x7ECF37), fx_mg.get(0x7EBD40)), (0x46, 0x36),
                         "Winner 300 Rupees ($46) prioritizes VRAM slot $09 over losing chest in range")
        self.assertEqual((oam_mg[1][2], oam_mg[1][4]), (0x09, 0x02))
        self.assertEqual((oam_mg[2][2], oam_mg[2][4]), (0x8D, 0x00), "Adjacent loser falls back cleanly to #$8D")

        # Turn Lens OFF and walk inside room $0100: Seen stays set until chest opened, then resets
        fx_mg.put(0xF4, 0x40)
        fx_mg.run_jsl("Col21Items_Dispatch", a=0x21)
        fx_mg.run_jsl("Col21Items_FrameTick")
        self.assertEqual(fx_mg.get(0x7ECF3C), 1, "Room $0100 preserves Lens_ChestGameSeen while in room")

        # Open winning chest (chest 2 at X=$00A8) -> guaranteed $46 (300 Rupees) via $01:EEF7 hook!
        fx_mg.set_word(0x22, 0x00A8)
        fx_mg.run_jsl("Lens_ChestGame100Roll", db=0x01)
        self.assertEqual(fx_mg.get(0x0C), 0x46, "Opening Lens-inspected winning chest yields 300 Rupees ($46)")
        self.assertEqual(fx_mg.get(0x7ECF3C), 0, "Opening chest clears Lens_ChestGameSeen")

        # Open losing chest when Seen == 1 -> guaranteed $34 (1 Rupee)
        fx_mg.put(0x7ECF3C, 1); fx_mg.put(0x7ECF3B, 2)
        fx_mg.set_word(0x22, 0x0058)
        fx_mg.run_jsl("Lens_ChestGame100Roll", db=0x01)
        self.assertEqual(fx_mg.get(0x0C), 0x34, "Opening losing chest while Seen == 1 yields 1 Rupee ($34)")

        # Open chest WITHOUT Lens Seen -> passes through to vanilla GetRandomInt ($0DBA71 -> index 5)
        fx_mg.run_jsl("Lens_ChestGame100Roll", db=0x01)
        self.assertEqual(fx_mg.get(0xC8), 5, "Uninspected Chest Game roll uses vanilla RNG ($0DBA71 -> 5)")


if __name__ == "__main__":
    unittest.main()

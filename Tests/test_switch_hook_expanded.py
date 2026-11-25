#!/usr/bin/env python3
"""Compiled 65816 LakeSNES verification for Switch Hook WRAM isolation & Hookshot parity.

Assembles real Items/switch_hook.asm + Core/symbols.asm SwitchHook_TileFlag ($7ECF30)
and verifies:
  1. High room (>= $0100, e.g. $0132) enemy swaps write 16-bit SwitchHookHeldRoom ($026F-$0270)
     without clobbering SwitchHook_TileFlag ($7ECF30), so SwitchHook_HeldEnemyValid succeeds.
  2. Broad grounded enemy swaps succeed (Stalfos $85, Guard $41, Octorok $08, Poe $19,
     Darknut $1D, Booki $CC) while bosses ($92, $0B6B&$02), Crystal/Minecart switches ($1E/$AF),
     pickups ($D8), Helmet Chuchu ($05), Zora Fireballs ($55|$40), Torch trails ($47 sub>=2),
     and flying foes (SprHeight != 0) fall through to Ancilla_CheckSpriteCollision_long without
     retracting!
  3. SwitchHook_TileAnchor ($08BECA) retains Hookshot anchor pull-to-tile parity ($08BECF).
  4. SwitchHook_ContextValid accepts Special Overworld Module $0B alongside $09.
  5. SwitchHook_FootprintSafe accepts indoor $0F ice plus indoor and outdoor deep water ($08)
     for Zora ($02) and Mermaid ($0E), while rejecting deep water for Human ($00).
"""
from __future__ import annotations

import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
TESTS_DIR = ROOT / "Tests"
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))

from _lakesnes_cache import Cpu  # noqa: E402
from test_equip_masks_and_rings import ExtraMasksFixture  # noqa: E402

STUB_SELECTED_ITEM = 0x2E9000
STUB_GET_TILE_ATTR = 0x06E87B
STUB_COLLISION_LONG = 0x088D68
STUB_CAMERA_RET = 0x028053
STUB_OW_SCROLL = 0x02BB90
STUB_APPLY_CAM = 0x02F000
STUB_SFX2_PAN = 0x05F000
STUB_LIFT_UW = 0x01D9EC
STUB_IDENT_UW = 0x01D748
STUB_LIFT_OW = 0x1BBF9D
STUB_SPAWN_SILENT = 0x068156


def _assemble(folder: Path) -> tuple[bytes, dict[str, int]]:
    image = bytearray(0x400000)

    def put_rom(snes_addr: int, data: bytes) -> None:
        pc = ((snes_addr >> 16) & 0x7F) * 0x8000 + (snes_addr & 0x7FFF)
        image[pc:pc + len(data)] = data

    # Exact vanilla preimage bytes asserted by Items/switch_hook.asm
    put_rom(0x0DB871, bytes.fromhex("9E 00 0F 9E 90 0E"))
    put_rom(0x08BD74, bytes.fromhex("A5 11"))
    put_rom(0x08BDD7, bytes.fromhex("20 68 8D"))
    put_rom(0x08BECA, bytes.fromhex("BD 5E 0C"))
    put_rom(0x0287E5, bytes.fromhex("C2 21 A5 E2"))
    put_rom(0x028053, bytes.fromhex("6B"))
    put_rom(0x02A5CC, bytes.fromhex("22 FA E3 00 20 90 BB"))

    # Default vanilla Ancilla_CheckSpriteCollision_long stub = RTL ($6B)
    put_rom(STUB_COLLISION_LONG, bytes.fromhex("6B"))

    rom_path = folder / "fixture.sfc"
    rom_path.write_bytes(image)
    asm = folder / "fixture.asm"
    asm.write_text(f"""lorom
!DISABLE_SPRITES = 1
!DISABLE_ITEMS = 0
!ENABLE_GOLDSTAR_CELL = 1
!LOG_ITEMS = 0
macro log_end(name, flag)
endmacro
macro a8()
  SEP #$20
endmacro
macro a16()
  REP #$20
endmacro
macro SelectedItem()
  JSL Test_SelectedItem
endmacro

!COL21_ITEMS_SRAM_DEFINED = 1
SwitchHookCol21Owned = $7EF45B
!COL21_ITEMS_WRAM_DEFINED = 1
Beetle_Active = $7F5FC4
Beetle_XLo = $7F5FC6
Beetle_YLo = $7F5FC8
Beetle_CamPrevX = $7F5FCF
Beetle_CamPrevY = $7F5FD0
!SWITCH_HOOK_WRAM_DEFINED = 1
SwitchHook_TileFlag = $7ECF30

SwitchHookOwned = $7EF3AE
GoldstarInventoryVersion = $7EF3A7
!CurrentMask = $02B2
Sprite_IceBlock = $D5
Sprite_SwapDiamond = $8E
!Stone_Marker = $E6

SprY = $0D00
SprX = $0D10
SprYH = $0D20
SprXH = $0D30
SprYSpeed = $0D40
SprXSpeed = $0D50
SprYRound = $0D60
SprXRound = $0D70
SprAction = $0D80
SprFrame = $0D90
SprState = $0DD0
SprTimerA = $0DF0
SprType = $0E20
SprSubtype = $0E30
SprNbrOAM = $0E40
SprHealth = $0E50
SprGfxProps = $0E60
SprRecoil = $0EA0
SprFloor = $0F20
SprYRecoil = $0F30
SprXRecoil = $0F40
SprHitbox = $0F60
SprHeight = $0F70
SprTimerF = $0F80
SprStunTimer = $0B58
SprMiscA = $0DA0
SprMiscC = $0DC0
SprDeath = $0E80
SprBulletproof = $0BA0

Ancilla_CheckSpriteCollision_long = ${STUB_COLLISION_LONG:06X}
ApplyLinksMovementToCamera = ${STUB_APPLY_CAM:06X}
Overworld_OperateCameraScroll_Long = ${STUB_OW_SCROLL:06X}
SpriteSFX_QueueSFX2WithPan = ${STUB_SFX2_PAN:06X}
Sprite_GetTileAttr = ${STUB_GET_TILE_ATTR:06X}

org $2B8000
Stone_SwitchX: dw -4, 19, -4, 19
Stone_SwitchY: dw -4, -4, 19, 19

org ${STUB_SELECTED_ITEM:06X}
Test_SelectedItem:
  LDA.l $7E0260 : BNE +
    LDA.l $7E0202
  +
  RTL

org ${STUB_GET_TILE_ATTR:06X}
Stub_GetTileAttr:
  SEP #$30
  RTL

org ${STUB_APPLY_CAM:06X}
  RTL
org ${STUB_OW_SCROLL:06X}
  RTL
org ${STUB_SFX2_PAN:06X}
  RTL
org ${STUB_LIFT_UW:06X}
  CLC : RTL
org ${STUB_IDENT_UW:06X}
  CLC : RTL
org ${STUB_LIFT_OW:06X}
  CLC : RTL
org ${STUB_SPAWN_SILENT:06X}
  LDX.b #$FF : RTL

; Sentinel traps for Hookshot SpriteContact & TileAnchor exit points
org $08BD9C : RTL
org $08BDDC : RTL
org $08BDFD : RTL
org $08BECF : RTL
org $08BEDC : RTL

org $2B8800
pushpc
incsrc "{(ROOT / 'Items/switch_hook.asm').as_posix()}"
pullpc

org $2BE800
Test_ContextValid_JSL:
  PHB : PHK : PLB
  JSR SwitchHook_ContextValid
  PLB
  RTL
Test_FootprintSafe_JSL:
  PHB : PHK : PLB
  JSR SwitchHook_FootprintSafe
  PLB
  RTL
Test_HeldEnemyValid_JSL:
  PHB : PHK : PLB
  JSR SwitchHook_HeldEnemyValid
  PLB
  RTL
Test_BeetleDungeonCam_JSL:
  PHB : PHK : PLB
  JSR Beetle_DungeonCameraStep
  PLB
  RTL
Test_BeetleOverworldCam_JSL:
  PHB : PHK : PLB
  JSR Beetle_OverworldCameraStep
  PLB
  RTL
""")
    asar = os.environ.get("ASAR_BIN") or shutil.which("asar") or str(ROOT.parent / "z3dk/build/src/z3asm/bin/z3asm")
    sym_path = folder / "fixture.sym"
    res = subprocess.run(
        [asar, "--no-title-check", "--symbols=wla", f"--symbols-path={sym_path}", str(asm), str(rom_path)],
        cwd=ROOT, capture_output=True, text=True, errors="replace",
    )
    assert res.returncode == 0, f"asar failed:\n{res.stdout}\n{res.stderr}"
    labels = {
        m[3]: int(m[1] + m[2], 16)
        for m in re.finditer(r"(?m)^([\da-fA-F]{2}):([\da-fA-F]{4})\s+(\S+)$", sym_path.read_text())
    }
    return rom_path.read_bytes(), labels


class SwitchHookFix(ExtraMasksFixture):
    def __init__(self, lib, rom: bytes, labels: dict[str, int]):
        super().__init__(lib, rom, labels)
        self.coll_hit = False
        self.coll_calls = 0
        self.tile_fn = lambda x, y, floor: 0x00
        self.stubs = {
            STUB_GET_TILE_ATTR: "sh_tile_attr",
            STUB_COLLISION_LONG: "sh_coll_long",
        }

    def stub(self, name: str):
        if name == "sh_tile_attr":
            y16 = self.word16(0x00)
            x16 = self.word16(0x02)
            t = self.tile_fn(x16, y16, self.cpu.a & 0xFF)
            self.put(0x0FA5, t & 0xFF)
        elif name == "sh_coll_long":
            self.coll_calls += 1
            self.cpu.c = self.coll_hit
        else:
            super().stub(name)

    def setup_hook_shot(self, *, room: int = 0x0020, area: int = 0x00, indoors: int = 1,
                        module: int = 7, link_x: int = 0x0100, link_y: int = 0x0100,
                        tip_x: int | None = None, tip_y: int | None = None,
                        mask: int = 0x00, slot: int = 0) -> None:
        self.ram[:] = bytes(len(self.ram))
        self.coll_calls = 0
        self.coll_hit = False
        self.put(0x10, module)
        self.put(0x1B, indoors)
        self.set_word(0xA0, room)
        self.put(0x8A, area)
        self.put(0xEE, 0x00)
        self.put(0x5D, 0x13)
        self.put(0x2F, 0x02)
        self.put(0x02B2, mask)
        self.put(0x0304, 0x0E)
        self.put(0x0260, 0x20)          # SelectedItem() = Col 21 Switch Hook ($20)
        self.put(0x7EF45B, 0x01)        # SwitchHookCol21Owned = 1
        self.set_word(0x22, link_x)
        self.set_word(0x20, link_y)
        self.set_word(0xE2, link_x - 0x40)
        self.set_word(0xE8, link_y - 0x40)
        self.set_word(0x0708, 0)
        self.set_word(0x0716, 0x0200)
        self.set_word(0x070C, 0)
        self.set_word(0x0718, 0x0200)
        self.run_jsl("SwitchHook_Init")
        tx = link_x + 0x20 if tip_x is None else tip_x
        ty = link_y if tip_y is None else tip_y
        self.put(0x0C4A + slot, 0x1F)
        self.put(0x0C54 + slot, 0x00)
        self.put(0x0C04 + slot, tx & 0xFF)
        self.put(0x0C18 + slot, (tx >> 8) & 0xFF)
        self.put(0x0BFA + slot, ty & 0xFF)
        self.put(0x0C0E + slot, (ty >> 8) & 0xFF)

    def place_sprite(self, slot: int, stype: int, x: int, y: int, *, state: int = 9,
                     hp: int = 4, floor: int = 0, height: int = 0, nbroam: int = 0x04,
                     gfxprops: int = 0x00, hitbox: int = 0x00, tiledie: int = 0x00,
                     subtype: int = 0) -> None:
        self.put(0x0DD0 + slot, state)
        self.put(0x0E20 + slot, stype)
        self.put(0x0E30 + slot, subtype)
        self.put(0x0E50 + slot, hp)
        self.put(0x0F20 + slot, floor)
        self.put(0x0F70 + slot, height)
        self.put(0x0E40 + slot, nbroam)
        self.put(0x0E60 + slot, gfxprops)
        self.put(0x0F60 + slot, hitbox)
        self.put(0x0B6B + slot, tiledie)
        self.put(0x0D10 + slot, x & 0xFF)
        self.put(0x0D30 + slot, (x >> 8) & 0xFF)
        self.put(0x0D00 + slot, y & 0xFF)
        self.put(0x0D20 + slot, (y >> 8) & 0xFF)

    def run_contact(self, slot: int = 0, hit_collision: bool = False) -> int:
        self.coll_hit = hit_collision
        self.coll_calls = 0
        c = self.cpu
        c.mf = True
        c.xf = True
        c.x = slot
        c.db = 0x08
        c.dp = 0
        c.k, c.pc = 0x08, 0xBDD7
        sp = c.sp
        # Push fake 16-bit JSR return? No: we land at 08BD9C / 08BDDC / 08BDFD which are RTL stubs!
        self.put(sp, 0x01)
        self.put(sp - 1, 0x6F)
        self.put(sp - 2, 0xFF)
        c.sp -= 3
        for _ in range(40000):
            pc24 = (c.k << 16) | c.pc
            if pc24 in self.stubs:
                self.stub(self.stubs[pc24])
            if pc24 in (0x08BD9C, 0x08BDDC, 0x08BDFD):
                return pc24
            self.lib.cpu_runOpcode(self.p)
        raise AssertionError("timeout in SwitchHook_SpriteContact")

    def run_tile_anchor(self, slot: int = 0) -> int:
        c = self.cpu
        c.mf = True
        c.xf = True
        c.x = slot
        c.db = 0x08
        c.dp = 0
        self.put(0x0C5E + slot, 0x04)
        c.k, c.pc = 0x08, 0xBECA
        sp = c.sp
        self.put(sp, 0x01)
        self.put(sp - 1, 0x6F)
        self.put(sp - 2, 0xFF)
        c.sp -= 3
        for _ in range(10000):
            pc24 = (c.k << 16) | c.pc
            if pc24 in (0x08BECF, 0x08BEDC):
                return pc24
            self.lib.cpu_runOpcode(self.p)
        raise AssertionError("timeout in SwitchHook_TileAnchor")


class TestSwitchHookExpanded(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = tempfile.TemporaryDirectory()
        cls.rom, cls.labels = _assemble(Path(cls.tmp.name))
        from _lakesnes_cache import find_lakesnes, load_lakesnes_lib
        cls.lib = load_lakesnes_lib(find_lakesnes(root=ROOT))

    @classmethod
    def tearDownClass(cls) -> None:
        cls.tmp.cleanup()

    def fx(self) -> SwitchHookFix:
        return SwitchHookFix(self.lib, self.rom, self.labels)

    def test_high_room_swap_does_not_clobber_tile_flag(self):
        fx = self.fx()
        fx.setup_hook_shot(room=0x0132, indoors=1, link_x=0x0100, link_y=0x0100, tip_x=0x0120, tip_y=0x0100)
        fx.place_sprite(3, 0x85, 0x0120, 0x0100, state=9, hp=6)  # Yellow Stalfos
        land = fx.run_contact(0)
        self.assertEqual(land, 0x08BD9C, "Yellow Stalfos latches swap beat")
        self.assertEqual(fx.get(0x026C), 1)
        self.assertEqual(fx.get(0x7ECF30), 0, "SwitchHook_TileFlag remains 0")
        # Step beat until swap frame completes (cling 17 + rise 16 + swap 1 -> beat==34 runs swap)
        for _ in range(35):
            _, c, _ = fx.run_jsl("SwitchHook_Beat", x=0, db=0x2B)
        self.assertEqual(fx.word16(0x026F), 0x0132, "16-bit SwitchHookHeldRoom stores $0132 cleanly")
        self.assertEqual(fx.get(0x7ECF30), 0, "Room >= $0100 MUST NOT clobber SwitchHook_TileFlag ($7ECF30)")
        fx.run_jsl("Test_HeldEnemyValid_JSL", db=0x2B)
        self.assertTrue(fx.cpu.c, "SwitchHook_HeldEnemyValid succeeds in Jabu room $0132")

    def test_broad_enemy_swap_and_hookshot_fallthrough_parity(self):
        fx = self.fx()
        for stype, name in ((0x41, "BlueGuard"), (0x08, "Octorok"), (0x19, "Poe"), (0x1D, "Darknut"), (0xCC, "Booki")):
            fx.setup_hook_shot(room=0x0020, indoors=1, link_x=0x0100, link_y=0x0100, tip_x=0x0120, tip_y=0x0100)
            fx.place_sprite(2, stype, 0x0120, 0x0100, state=9, hp=4)
            self.assertEqual(fx.run_contact(0), 0x08BD9C, f"{name} (${stype:02X}) must swap")

        # Non-swappable sprites MUST fall through to Ancilla_CheckSpriteCollision_long without retracting!
        non_swaps = [
            ("HeartPickup", dict(stype=0xD8)),
            ("CrystalSwitch", dict(stype=0x1E)),
            ("MinecartSwitch", dict(stype=0xAF)),
            ("HelmetChuchu", dict(stype=0x05)),
            ("KingHelmasaur", dict(stype=0x92)),
            ("BossDeathBit", dict(stype=0x41, tiledie=0x02)),
            ("ZoraFireball", dict(stype=0x55, gfxprops=0x40)),
            ("TorchTrail", dict(stype=0x47, subtype=2)),
            ("BoomerangProj", dict(stype=0x2C, subtype=1)),
            ("FlyingEnemy", dict(stype=0x41, height=6)),
        ]
        for label, kw in non_swaps:
            fx.setup_hook_shot(room=0x0020, indoors=1, link_x=0x0100, link_y=0x0100, tip_x=0x0120, tip_y=0x0100)
            fx.place_sprite(2, kw.pop("stype"), 0x0120, 0x0100, **kw)
            land = fx.run_contact(0, hit_collision=True)
            self.assertEqual(land, 0x08BDDC, f"{label} must hit vanilla Hookshot collision branch")
            self.assertEqual(fx.coll_calls, 1, f"{label} must invoke Ancilla_CheckSpriteCollision_long")
            self.assertEqual(fx.get(0x0C54), 0, f"{label} must NOT retract before Hookshot collision")

    def test_tile_anchor_and_module_0b_and_footprint_safety(self):
        fx = self.fx()
        fx.setup_hook_shot(room=0x0020, indoors=1)
        self.assertEqual(fx.run_tile_anchor(0), 0x08BECF, "Switch Hook keeps $02F6 anchor grapple-pull parity")
        self.assertEqual(fx.get(0x0C54), 0)

        # Module $0B Special Overworld passes ContextValid
        fx.setup_hook_shot(module=0x0B, indoors=0, area=0x7A)
        fx.run_jsl("Test_ContextValid_JSL", x=0, db=0x2B)
        self.assertTrue(fx.cpu.c, "Module $0B Special Overworld must allow Switch Hook")

        # Indoor $0F ice passes; $08 deep water passes for Zora ($02) and Mermaid ($0E) both in & outdoors
        fx.setup_hook_shot(indoors=1)
        fx.set_word(0x0A, 0x0100); fx.set_word(0x0C, 0x0120)
        fx.tile_fn = lambda x, y, f: 0x0F
        fx.run_jsl("Test_FootprintSafe_JSL", db=0x2B)
        self.assertTrue(fx.cpu.c, "Indoor ice $0F safe")

        for indoors, module, area in ((1, 7, 0), (0, 9, 0x10), (0, 0x0B, 0x7A)):
            fx.setup_hook_shot(module=module, indoors=indoors, area=area)
            fx.set_word(0x0A, 0x0100); fx.set_word(0x0C, 0x0120)
            fx.tile_fn = lambda x, y, f: 0x08
            fx.put(0x02B2, 0x00)
            fx.run_jsl("Test_FootprintSafe_JSL", db=0x2B)
            self.assertFalse(fx.cpu.c, f"Human $00 refused on $08 (ind={indoors})")
            for m in (0x02, 0x0E):
                fx.put(0x02B2, m)
                fx.run_jsl("Test_FootprintSafe_JSL", db=0x2B)
                self.assertTrue(fx.cpu.c, f"Mask ${m:02X} allowed on $08 (ind={indoors})")

    def test_beetle_camera_step_deadzone_and_velocity_clamp(self):
        def s8(v: int) -> int:
            return v - 256 if v >= 128 else v

        fx = self.fx()
        # 1. Dungeon camera step: deadband [$0618-2 .. $061A+2] -> 0; outside clamped to [-3..+3]
        fx.set_word(0x0618, 0x0100)
        fx.set_word(0x061A, 0x0102)
        fx.set_word(0x061C, 0x0100)
        fx.set_word(0x061E, 0x0102)
        fx.put(0x78, 0)
        fx.set_word(0x24, 0)

        # Hover inside [$0618-2 .. $061A+2] (ref = Y + 12 in [$00FE..$0104], X + 8 in [$00FE..$0104])
        for dy in range(-2, 5):
            fx.set_word(0x20, (0x0100 + dy) - 12)
            fx.set_word(0x22, (0x0100 + dy) - 8)
            fx.run_jsl("Test_BeetleDungeonCam_JSL", db=0x2B)
            self.assertEqual((s8(fx.get(0x30)), s8(fx.get(0x31))), (0, 0), f"Hover offset {dy} must hold 0")

        # +2 px/f flight simulated over 20 frames -> camera moves +2 px/f with zero overshoot/sign flip!
        bx, by = 0x0100 - 8 + 4, 0x0100 - 12 + 4
        steps_uw = []
        for _ in range(20):
            bx += 2
            by += 2
            fx.set_word(0x20, by)
            fx.set_word(0x22, bx)
            fx.run_jsl("Test_BeetleDungeonCam_JSL", db=0x2B)
            sy, sx = s8(fx.get(0x30)), s8(fx.get(0x31))
            steps_uw.append((sy, sx))
            self.assertGreaterEqual(sy, 0)
            self.assertLessEqual(sy, 3)
            self.assertGreaterEqual(sx, 0)
            self.assertLessEqual(sx, 3)
            # Advance $0618/$061A/$061C/$061E as Underworld_HandleCamera does
            fx.set_word(0x0618, fx.word16(0x0618) + sy)
            fx.set_word(0x061A, fx.word16(0x061A) + sy)
            fx.set_word(0x061C, fx.word16(0x061C) + sx)
            fx.set_word(0x061E, fx.word16(0x061E) + sx)
        self.assertEqual(steps_uw[-10:], [(2, 2)] * 10, "Steady +2px/f Beetle produces exact (2,2) dungeon pan")

        # Large initial spawn offset clamps cleanly to +3/-3 (never +-8!)
        fx.set_word(0x0618, 0x0100); fx.set_word(0x061A, 0x0102)
        fx.set_word(0x061C, 0x0100); fx.set_word(0x061E, 0x0102)
        fx.set_word(0x20, 0x0120 - 12); fx.set_word(0x22, 0x00E0 - 8)
        fx.run_jsl("Test_BeetleDungeonCam_JSL", db=0x2B)
        self.assertEqual((s8(fx.get(0x30)), s8(fx.get(0x31))), (3, -3))

        # 2. Overworld camera step: rest band [limit-1 .. limit+3] -> 0; moving +2px/f or -3px/f tracks 1:1
        fx.set_word(0x061A, 0x0200); fx.set_word(0x0618, 0x0202)
        fx.set_word(0x061E, 0x0200); fx.set_word(0x061C, 0x0202)
        for d in (-1, 0, 1, 2, 3):
            fx.set_word(0x20, 0x0200 + d - 12)
            fx.set_word(0x22, 0x0200 + d - 8)
            fx.run_jsl("Test_BeetleOverworldCam_JSL", db=0x2B)
            self.assertEqual((s8(fx.get(0x30)), s8(fx.get(0x31))), (0, 0), f"OW rest offset {d} must hold 0")

        # Simulate -3 px/f up/left flight over 20 frames -> smooth -3 px/f with zero sign flip
        bx, by = 0x0200 - 1 - 8, 0x0200 - 1 - 12
        steps_ow = []
        for _ in range(20):
            bx -= 3
            by -= 3
            fx.set_word(0x20, by)
            fx.set_word(0x22, bx)
            fx.run_jsl("Test_BeetleOverworldCam_JSL", db=0x2B)
            sy, sx = s8(fx.get(0x30)), s8(fx.get(0x31))
            steps_ow.append((sy, sx))
            self.assertLessEqual(sy, 0)
            self.assertGreaterEqual(sy, -3)
            self.assertLessEqual(sx, 0)
            self.assertGreaterEqual(sx, -3)
            fx.set_word(0x061A, fx.word16(0x061A) + sy)
            fx.set_word(0x0618, fx.word16(0x061A) + 2)
            fx.set_word(0x061E, fx.word16(0x061E) + sx)
            fx.set_word(0x061C, fx.word16(0x061E) + 2)
        self.assertEqual(steps_ow, [(-3, -3)] * 20, "Boosted -3px/f OW Beetle tracks smoothly at (-3,-3)")

        # 3. State 2 camera return (Beetle_Active=2) clamps at +-6 and settles cleanly to 0 without +-8 overshoot
        fx.put(0x7F5FC4, 2)
        fx.set_word(0x061A, 0x0200); fx.set_word(0x0618, 0x0202)
        fx.set_word(0x061E, 0x0200); fx.set_word(0x061C, 0x0202)
        fx.set_word(0x20, 0x01E0 - 12); fx.set_word(0x22, 0x0220 - 8)
        fx.run_jsl("Test_BeetleOverworldCam_JSL", db=0x2B)
        self.assertEqual((s8(fx.get(0x30)), s8(fx.get(0x31))), (-6, 6))
        fx.set_word(0x20, 0x0200 + 5 - 12); fx.set_word(0x22, 0x0200 - 3 - 8)
        fx.run_jsl("Test_BeetleOverworldCam_JSL", db=0x2B)
        self.assertEqual((s8(fx.get(0x30)), s8(fx.get(0x31))), (2, -2), "State 2 eases smoothly by remaining excess")
        fx.put(0x7F5FC4, 0)


if __name__ == "__main__":
    unittest.main()

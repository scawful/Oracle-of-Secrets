#!/usr/bin/env python3
"""Compiled 65816 unit tests for D8 Farore follower, sprite conversion, sitting, and shadow.

Assembles the actual Farore companion/follow/draw ASM from the workspace with asar
and executes it on the cached LakeSnes 65816 CPU core (including real vanilla
SpriteDraw_Shadow_custom_long $06DC5C bytes) to prove:
  1. 4-direction multi-pose ALTTP walk stride (Idle -> WalkA -> Idle -> WalkB)
     with head bob, no moonwalking on wall slides, and directional idle retention
     on stop / pit-fall ($5D) / layer mismatch / blocked states.
  2. Seamless follower -> sprite conversion on D8 room entry (8-candidate connected
     join matching Link's $2F facing, doorway/side fallback, thin-wall refusal) and
     Playable Farore L-swap -> companion sprite handoff (facing continuity, zero
     floating SprHeight, auto-latch seated HoldActive on pressure plates).
  3. Grounded OAM layout (Slot 0 Head, Slot 1 Body, Slot 2 16x16 oval shadow $6C
     at Y+17 matching Link/Playable Farore's exact ground plane), layer-matched
     priority ($20/$10), zero stale-$0FD8 shadow drift, zero vertical pop on
     conversion, 16x16 left/right/Y offscreen clip, and boss-room $0096 hiding.
  4. Overworld $87 gate facing table (SkyGate_FaroreDirFrame) and legacy outdoor
     frame 7 (Left Idle) compatibility.
"""
from __future__ import annotations

import hashlib
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

_TESTS_DIR = Path(__file__).resolve().parent
if str(_TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(_TESTS_DIR))

from _lakesnes_cache import Cpu, load_lakesnes_lib  # noqa: E402
from d4_compiled_fight_check import Fixture  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]

# Exact vanilla ALTTP bank_06 SpriteDraw_Shadow_custom_long ($06DC5C..$06DCED)
# bytes so shadow OAM emission, offscreen gating, and 16x16 oval tile $6C are
# verified against the real routine rather than a mock.
_VANILLA_06DC5C_BYTES = bytes.fromhex(
    "8b4bab2066dcab6ba90a187d000d8502bd200d69008503bd000fd056bdd00dc9"
    "0ad008bf1cfa7fc903f047c220a50238e5e8850218691000c90001e220b053bd"
    "400e291f0a0aa8a5009190bd600e2920f021c8b190a5021a9190c8a9389190a5"
    "0529300908c89190984a4aa8a5012901919260a502c89190a96cc89190a50529"
    "300908c89190984a4aa8a50129010902919260"
)


def _pc(addr: int) -> int:
    return ((addr >> 16) & 0x7F) * 0x8000 + (addr & 0x7FFF)


def _assemble_farore_fixture(folder: Path) -> tuple[bytes, dict[str, int]]:
    symbols_src = (ROOT / "Core/symbols.asm").read_text(encoding="utf-8")
    defs = "\n".join(
        m[0]
        for m in re.finditer(
            r"(?m)^(?:Spr|D8Farore_|FaroreSwap_)\w+\s*=\s*\$[0-9a-fA-F]+",
            symbols_src,
        )
    )

    graphics_src = (ROOT / "Sprites/NPCs/farore_d8_graphics.asm").read_text(encoding="utf-8")
    membership = graphics_src[
        graphics_src.index("D8Farore_IsMember:") : graphics_src.index("; Header ABI")
    ]
    remap_start = graphics_src.index("D8Farore_RemapTile:")
    remap_end = graphics_src.index("D8Farore_Tiles:")
    remap_and_hide = graphics_src[remap_start:remap_end]

    farore_src = (ROOT / "Sprites/NPCs/farore.asm").read_text(encoding="utf-8")
    entry_callers = farore_src[
        farore_src.index("Sprite_Farore_Long:") : farore_src.index("; Movement key bitwise")
    ]
    draw_block = "Sprite_Farore_Draw:" + farore_src.split("Sprite_Farore_Draw:", 1)[1]

    rom_path = folder / "farore_fixture.sfc"
    initial = bytearray(b"\xff" * 0x400000)
    # Place real vanilla SpriteDraw_Shadow_custom_long at $06DC5C.
    initial[_pc(0x06DC5C) : _pc(0x06DC5C) + len(_VANILLA_06DC5C_BYTES)] = _VANILLA_06DC5C_BYTES
    rom_path.write_bytes(initial)

    asm_path = folder / "farore_fixture.asm"
    asm_text = (
        "lorom\n"
        "!ENABLE_D8_FARORE_GRAPHICS = 1\n"
        "!FarorePedestal_Area = $40\n"
        f"{defs}\n"
        "Sprite_Farore = $73\n"
        "InCutScene = $7EF303\n"
        "INDOORS = $1B\n"
        "OWSCR = $8A\n"
        "Sprite_CheckActive = $018020\n"
        "org $3A9800\n"
        f"{membership}\n"
        f"{remap_and_hide}\n"
        f'incsrc "{ROOT / "Sprites/NPCs/farore_d8_companion.asm"}"\n'
        "org $308000\n"
        f"{entry_callers}\n"
        "Sprite_HyruleDream_Draw: INC.w $1FF0 : RTS\n"
        "Sprite_HyruleDream_Prep: INC.w $1FF1 : RTS\n"
        "Sprite_HyruleDream_Main: INC.w $1FF2 : RTS\n"
        "Sprite_Farore_Main: INC.w $1FF4 : RTS\n"
        "Farore_Beat25Pedestal_Prep_Long: RTL\n"
        "Farore_Beat25Pedestal_Main_Long: RTL\n"
        "GarrisonBell_DrawVisuals: RTL\n"
        "FaroreSwap_RestoreFaroreAuxPalette: RTL\n"
        "ResetToLinkGraphics: RTL\n"
        "Palette_ArmorAndGloves: RTL\n"
        f"{draw_block}\n"
        f'incsrc "{ROOT / "Sprites/NPCs/farore_d8_follow.asm"}"\n'
    )
    asm_path.write_text(asm_text, encoding="utf-8")

    proc = subprocess.run(
        [
            "asar",
            "-I" + str(ROOT),
            "--no-title-check",
            "--fix-checksum=off",
            "--symbols=wla",
            str(asm_path),
            str(rom_path),
        ],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        raise AssertionError(f"asar failed:\n{proc.stdout}\n{proc.stderr}")

    sym_text = rom_path.with_suffix(".sym").read_text(encoding="utf-8")
    labels = {
        m[3]: int(m[1] + m[2], 16)
        for m in re.finditer(r"(?m)^([\da-fA-F]{2}):([\da-fA-F]{4}) (\S+)$", sym_text)
    }
    return rom_path.read_bytes(), labels


class FaroreFollowerFixture(Fixture):
    """65816 execution fixture with realistic Sprite_PrepOamCoord and tile probes."""

    def __init__(self, lib, rom: bytes, labels: dict[str, int]):
        super().__init__(lib, rom, labels)
        self.tile = lambda x, y: 0
        self.tile_queries: list[tuple[int, int, int]] = []
        self.messages: list[tuple[int, int]] = []
        self.prep_offscreen = False
        self.alloc_calls = 0
        self.stubs = {
            labels["Sprite_GetTileAttr"]: "tile",
            labels["Sprite_PrepOamCoord"]: "prep_oam",
            labels["Sprite_OAM_AllocateDeferToPlayer"]: "alloc_oam",
            labels["Sprite_CheckActive"]: "check_active",
            labels["Sprite_ShowMessageUnconditional"]: "show_msg",
        }

    def stub(self, name: str):
        self.calls.append(name)
        x = self.cpu.x & 0xFF
        if name == "tile":
            tx = self.get(2) | (self.get(3) << 8)
            ty = self.get(0) | (self.get(1) << 8)
            self.tile_queries.append((tx, ty, self.cpu.a & 0xFF))
            self.put(0x0FA5, self.tile(tx, ty))
            # Mirror vanilla Sprite_GetTileAttr clobbering DP $00..$07 and X/Y.
            for i in range(8):
                self.put(i, 0xA0 + i)
            self.cpu.x = 7
            self.cpu.y = 9
            return
        if name == "prep_oam":
            # Compute screen coords from cached $0FD8/$0FDA minus camera $E2/$E8,
            # matching vanilla Sprite_PrepOamCoord ($06E416).
            wx = self.get(0x0FD8) | (self.get(0x0FD9) << 8)
            wy = self.get(0x0FDA) | (self.get(0x0FDB) << 8)
            cam_x = self.get(0xE2) | (self.get(0xE3) << 8)
            cam_y = self.get(0xE8) | (self.get(0xE9) << 8)
            sx = (wx - cam_x) & 0xFFFF
            sy = (wy - cam_y - self.get(0x0F70 + x)) & 0xFFFF
            self.word(0, sx)
            self.word(2, sy)
            self.put(4, self.get(0x0F70 + x))
            self.put(5, self.get(0x0B89 + x))
            if self.prep_offscreen:
                self.put(0x0F00 + x, 1)
                self.cpu.c = True
            else:
                self.put(0x0F00 + x, 0)
                self.cpu.c = False
            return
        if name == "alloc_oam":
            self.alloc_calls += 1
            self.word(0x90, 0x0800)
            self.word(0x92, 0x0A00)
            return
        if name == "check_active":
            self.cpu.c = False
            return
        if name == "show_msg":
            self.messages.append((self.cpu.a & 0xFF, self.cpu.y & 0xFF))
            return
        super().stub(name)


def _setup_d8_room(f: FaroreFollowerFixture, room: int = 0x90, link_x: int = 0x100, link_y: int = 0x1300) -> None:
    f.word(0xA0, room)
    f.word(0x48E, room)
    f.put(0x1B, 1)          # INDOORS
    f.put(0x040C, 4)        # D8 runtime dungeon ID
    f.put(0x7EF37A, 0)      # crystal not yet cleared
    f.put(0x10, 7)          # Dungeon module
    f.put(0x11, 0)          # Settled submodule
    f.put(0xEE, 0)          # Floor 0
    f.put(0x2F, 0)          # Link facing Up
    f.word(0x22, link_x)
    f.word(0x20, link_y)
    f.word(0x24, 0xFFFF)    # Link grounded ($FFFF in real ALTTP; $01..$EF airborne)
    f.word(0xE2, link_x - 0x80)
    f.word(0xE8, link_y - 0x70)
    f.put(0x7EF303, 0)      # InCutScene = 0
    f.put(0x7F5F6F, 0)      # FaroreSwap_Active = 0
    f.put(0x7E02B2, 0)      # CurrentMask = 0
    for a in range(0x7F5F92, 0x7F5FA2):
        f.put(a, 0)


def _stage_companion(
    f: FaroreFollowerFixture,
    slot: int = 6,
    room: int = 0x90,
    x: int = 0x100,
    y: int = 0x1300,
    placed: int = 1,
    floor: int = 0,
) -> None:
    f.put(0x0DD0 + slot, 9)         # SprState = active
    f.put(0x0E20 + slot, 0x73)      # SprType = Sprite_Farore
    f.put(0x0E30 + slot, 0xD8)      # SprSubtype = D8Farore_Subtype
    f.put(0x0E90 + slot, room & 0xFF)
    f.put(0x0EB0 + slot, room >> 8)
    f.put(0x0DB0 + slot, placed)    # SprMiscB
    f.put(0x0E40 + slot, 0x82)      # SprNbrOAM = 2 tiles + shadow slot
    f.put(0x0E60 + slot, 0x10)      # SprGfxProps: !SmallShadow=0, !Shadow=1
    f.put(0x0F20 + slot, floor)     # SprFloor
    f.put(0x0B89 + slot, 0x20 if floor == 0 else 0x10)
    f.put(0x0D10 + slot, x & 0xFF)
    f.put(0x0D30 + slot, x >> 8)
    f.put(0x0D00 + slot, y & 0xFF)
    f.put(0x0D20 + slot, y >> 8)
    f.put(0x0F70 + slot, 0)         # SprHeight = 0
    f.put(0x0DC0 + slot, 0)         # SprGfx
    f.put(0x0D90 + slot, 0)         # SprFrame


def _pos(f: FaroreFollowerFixture, slot: int = 6) -> tuple[int, int]:
    return (
        f.get(0x0D10 + slot) | (f.get(0x0D30 + slot) << 8),
        f.get(0x0D00 + slot) | (f.get(0x0D20 + slot) << 8),
    )


def _oam_entry(f: FaroreFollowerFixture, index: int) -> tuple[int, int, int, int, int]:
    base = 0x0800 + index * 4
    return (
        f.get(base),
        f.get(base + 1),
        f.get(base + 2),
        f.get(base + 3),
        f.get(0x0A00 + index),
    )


class TestFaroreD8Follower(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory(prefix="oos-farore-d8-follower-")
        cls.rom, cls.labels = _assemble_farore_fixture(Path(cls._tmp.name))
        cls.lib = load_lakesnes_lib(cpu_cls=Cpu)

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()

    def _new_fixture(self) -> FaroreFollowerFixture:
        f = FaroreFollowerFixture(self.lib, self.rom, self.labels)
        self.addCleanup(f.close)
        return f

    # ------------------------------------------------------------------
    # 1. Multi-pose 4-direction ALTTP walk cycle & facing continuity
    # ------------------------------------------------------------------
    def test_four_dir_walk_stride_and_directional_idle_retention(self) -> None:
        # (name, link_dx, link_dy, expected_dir, expected_cycle_poses[1A=0,4,8,12], idle_pose)
        cases = [
            ("up", 0, -40, 0, [0x03, 0x04, 0x03, 0x05], 0x03),
            ("down", 0, 40, 1, [0x00, 0x01, 0x00, 0x02], 0x00),
            ("left", -40, 0, 2, [0x06, 0x07, 0x06, 0x08], 0x06),
            ("right", 40, 0, 3, [0x09, 0x0A, 0x09, 0x0B], 0x09),
        ]
        for name, ldx, ldy, exp_dir, cycle, idle_pose in cases:
            with self.subTest(direction=name):
                f = self._new_fixture()
                _setup_d8_room(f, link_x=0x100 + ldx, link_y=0x1300 + ldy)
                _stage_companion(f, x=0x100, y=0x1300)
                f.cpu.db = 0x30

                seen = []
                for frame_ctr in (0, 4, 8, 12):
                    f.put(0x1A, frame_ctr)
                    f.call("D8Farore_Follow", long_return=True)
                    seen.append(f.get(0x0DC6))
                    self.assertEqual(f.get(0x7F5FA0), exp_dir, "D8Farore_LastDir mismatch")
                    self.assertEqual(f.get(0x0DE6), exp_dir, "SprMiscC mismatch")
                    self.assertEqual(f.get(0x0F76), 0, "SprHeight must stay grounded")
                self.assertEqual(seen, cycle, f"{name} 4-beat walk cycle mismatch")

                # When Link stops nearby (<=20px), Farore seeds/holds on the trail
                # in directional Idle — NEVER snapping back to front pose $00.
                fx, fy = _pos(f)
                f.word(0x22, fx + 12)
                f.word(0x20, fy)
                f.call("D8Farore_Follow", long_return=True)
                self.assertEqual(f.get(0x0DA6), 1, "trail should seed cleanly once near Link")
                self.assertEqual(f.get(0x0DC6), idle_pose, f"{name} idle snapped to wrong pose")
                self.assertEqual(f.get(0x7F5FA0), exp_dir)

                # Pit fall / special Link state ($5D != 0) also preserves facing idle!
                f.word(0x22, fx + ldx)
                f.word(0x20, fy + ldy)
                f.put(0x5D, 0x13)
                f.call("D8Farore_Follow", long_return=True)
                self.assertEqual(f.get(0x0DC6), idle_pose, f"{name} pit-fall hold broke facing")

    def test_breadcrumb_trail_follows_exact_corner_turn_like_regular_follower(self) -> None:
        # Enter D8 room with Link facing Right -> Farore joins 24px behind (Left)
        # and seeds the 20-entry vanilla follower ring ($7E1A00..$7E1A77, $02CF/$02D3).
        f = self._new_fixture()
        _setup_d8_room(f, link_x=0x100, link_y=0x1300)
        _stage_companion(f, x=0, y=0, placed=0)
        f.put(0x2F, 6)  # Facing Right
        f.cpu.db = 0x30

        f.call("D8Farore_Frame", long_return=True)
        self.assertEqual(f.get(0x0DB6), 1)
        self.assertEqual(_pos(f), (0x0E8, 0x1300))
        self.assertEqual(f.get(0x0DA6), 1, "JoinBehind must seed breadcrumb trail")
        self.assertEqual(f.get(0x02CF), 0)
        self.assertEqual(f.get(0x02D3), 14)

        # Link stands still -> Farore stays planted in Right Idle ($09, side body $A6).
        for frame in range(5):
            f.put(0x1A, frame * 4)
            f.call("D8Farore_Follow", long_return=True)
            self.assertEqual(_pos(f), (0x0E8, 0x1300))
            self.assertEqual(f.get(0x0DC6), 0x09)

        # Phase 1: Link walks East 20 frames (+2px/f -> corner X = 0x128, Y = 0x1300).
        lx, ly = 0x100, 0x1300
        east_poses = set()
        for step in range(20):
            lx += 2
            f.word(0x22, lx)
            f.put(0x2F, 6)
            f.put(0x1A, (step * 4) & 0xFF)
            f.call("D8Farore_Follow", long_return=True)
            fx, fy = _pos(f)
            self.assertEqual(fy, 0x1300, "must stay strictly on Link's horizontal path")
            self.assertEqual(f.get(0x7F5FA0), 3, "must face Right along horizontal trail")
            east_poses.add(f.get(0x0DC6))
        self.assertEqual(east_poses, {0x09, 0x0A, 0x0B}, "Right trail must cycle side idle/strideA/strideB")
        corner_x, corner_y = lx, ly  # (0x128, 0x1300)

        # Phase 2: Link turns 90 degrees NORTH at (0x128, 0x1300) and walks Up 24 frames.
        # Regular follower contract: Farore MUST keep walking straight East (y == 0x1300)
        # until she reaches the exact corner (0x128, 0x1300), NEVER cutting diagonally!
        turned_north_at = None
        for step in range(24):
            ly -= 2
            f.word(0x20, ly)
            f.put(0x2F, 0)  # Link now facing Up
            f.put(0x1A, (step * 4) & 0xFF)
            f.call("D8Farore_Follow", long_return=True)
            fx, fy = _pos(f)
            if fy == corner_y:
                # Still approaching corner horizontally: X must not exceed corner_x, facing Right.
                self.assertLessEqual(fx, corner_x)
                self.assertEqual(f.get(0x7F5FA0), 3, "must keep facing Right until corner reached")
            else:
                # Past the corner: X must be locked at exact corner_x (zero diagonal cut!).
                self.assertEqual(fx, corner_x, f"cut corner diagonally at ({hex(fx)}, {hex(fy)})")
                self.assertEqual(f.get(0x7F5FA0), 0, "must face Up after turning corner")
                if turned_north_at is None:
                    turned_north_at = step
        self.assertIsNotNone(turned_north_at, "Farore never turned North at corner")
        self.assertGreaterEqual(turned_north_at, 12, "turned too early (cut corner)")
        self.assertLessEqual(turned_north_at, 16, "turned too late")

        # Phase 3: Link stops -> Farore stops immediately on the very next frame in Up Idle ($03).
        stopped_pos = _pos(f)
        f.put(0x1A, 4)
        f.call("D8Farore_Follow", long_return=True)
        self.assertEqual(_pos(f), stopped_pos, "must stop immediately when Link stops")
        self.assertEqual(f.get(0x0DC6), 0x03, "must settle in Up Idle ($03)")

    def test_breadcrumb_trail_stairs_layer_change_and_airborne_pit_safety(self) -> None:
        # 1. Layer transition via stairs ($EE 0 -> 1): Farore follows Link onto
        #    Floor 1 at the exact stair breadcrumb without freezing or teleporting.
        f = self._new_fixture()
        _setup_d8_room(f, link_x=0x100, link_y=0x1300)
        _stage_companion(f, x=0, y=0, placed=0)
        f.put(0x2F, 6)
        f.cpu.db = 0x30
        f.call("D8Farore_Frame", long_return=True)
        self.assertEqual(f.get(0x0F26), 0)

        lx = 0x100
        # Walk 5 frames on floor 0, then flip $EE=1 at x=0x10C and walk 18 more frames.
        flipped_at_x = None
        for step in range(23):
            lx += 2
            f.word(0x22, lx)
            if step == 5:
                f.put(0xEE, 1)
            f.call("D8Farore_Follow", long_return=True)
            if f.get(0x0F26) == 1 and flipped_at_x is None:
                flipped_at_x = _pos(f)[0]
        self.assertEqual(f.get(0x0F26), 1, "Farore must transition onto Floor 1 via trail")
        self.assertEqual(flipped_at_x, 0x10C, "SprFloor must flip at the exact stair breadcrumb")

        # 2. Roc's Cape airborne ($24 > 0): never records pit coordinates into ring.
        f2 = self._new_fixture()
        _setup_d8_room(f2, link_x=0x100, link_y=0x1300)
        _stage_companion(f2, x=0, y=0, placed=0)
        f2.put(0x2F, 6)
        f2.cpu.db = 0x30
        f2.call("D8Farore_Frame", long_return=True)
        before_pos = _pos(f2)
        before_w = f2.get(0x02D3)
        f2.put(0x24, 8)  # Link airborne (Roc's Cape)
        for dx in range(2, 16, 2):
            f2.word(0x22, 0x100 + dx)
            f2.call("D8Farore_Follow", long_return=True)
        self.assertEqual(f2.get(0x02D3), before_w, "must not record breadcrumbs while Link is airborne")
        self.assertEqual(_pos(f2), before_pos, "must stay planted safely while Link flies over pit")

        # 3. Freshly crumbled pit ($20) under a recorded breadcrumb -> refuses pit step.
        f2.word(0x24, 0xFFFF)  # grounded again ($FFFF)
        f2.word(0x22, 0x102)
        f2.tile = lambda tx, ty: 0x20  # pit opened under trail!
        f2.call("D8Farore_Follow", long_return=True)
        self.assertEqual(_pos(f2), before_pos, "must refuse stepping onto crumbled pit $20")
        self.assertEqual(f2.get(0x0DC6), 0x09, "must hold Right Idle when pit blocks trail")

    def test_hysteresis_catchup_and_no_moonwalk_on_wall_slide(self) -> None:
        # Unseeded Farore far from Link (e.g. L-swap across room):
        # >=49px triggers 2px/f collision-checked catch-up; <=24px locks onto trail.
        f = self._new_fixture()
        _setup_d8_room(f, link_x=0x100 + 50, link_y=0x1300)
        _stage_companion(f, x=0x100, y=0x1300)
        f.cpu.db = 0x30
        f.put(0x1A, 4)

        f.call("D8Farore_Follow", long_return=True)
        self.assertEqual(_pos(f), (0x102, 0x1300), ">=49px must catch up at 2px/f")
        self.assertEqual(f.get(0x0DC6), 0x0A, "Right Walk A ($0A)")

        # Walk down to within 24px -> automatically seeds breadcrumb trail (SprMiscA=1).
        for _ in range(30):
            f.call("D8Farore_Follow", long_return=True)
            if f.get(0x0DA6) == 1:
                break
        self.assertEqual(f.get(0x0DA6), 1, "catch-up must re-attach to breadcrumb trail")

        # Wall-slide during catch-up: Link is 40px right and 40px down, X >= x+16 walled.
        # Farore can only step South, so she must face South ($01/$02), NOT East!
        f2 = self._new_fixture()
        _setup_d8_room(f2, link_x=0x100 + 40, link_y=0x1300 + 40)
        _stage_companion(f2, x=0x100, y=0x1300)
        f2.tile = lambda tx, ty: 1 if tx >= 0x110 else 0
        f2.cpu.db = 0x30
        f2.put(0x1A, 4)
        f2.call("D8Farore_Follow", long_return=True)
        self.assertEqual(_pos(f2), (0x100, 0x1301))
        self.assertEqual(f2.get(0x7F5FA0), 1, "wall slide must face actual Y motion (Down)")
        self.assertEqual(f2.get(0x0DC6), 0x01, "wall slide must use Down Walk A ($01)")

    # ------------------------------------------------------------------
    # 2. Natural follower -> sprite conversion (room entry & L-swap)
    # ------------------------------------------------------------------
    def test_room_entry_join_matches_link_facing_and_doorway_fallback(self) -> None:
        # Open floor: immediate 24px join behind Link in all 4 facings.
        expected = [
            (0, (0, 24), 0, 0x03),   # Up
            (2, (0, -24), 1, 0x00),  # Down
            (4, (24, 0), 2, 0x06),   # Left
            (6, (-24, 0), 3, 0x09),  # Right
        ]
        for facing, (dx, dy), exp_dir, exp_pose in expected:
            with self.subTest(facing=facing):
                f = self._new_fixture()
                _setup_d8_room(f, link_x=0x100, link_y=0x1300)
                _stage_companion(f, x=0, y=0, placed=0)
                f.put(0x2F, facing)
                f.put(0x0F76, 5)  # stale floating height must be cleared
                f.cpu.db = 0x30

                f.call("D8Farore_Frame", long_return=True)
                self.assertTrue(f.cpu.c, "placed companion must request draw")
                self.assertEqual(f.get(0x0DB6), 1)
                self.assertEqual(_pos(f), (0x100 + dx, 0x1300 + dy))
                self.assertEqual(f.get(0x7F5FA0), exp_dir)
                self.assertEqual(f.get(0x0DC6), exp_pose)
                self.assertEqual(f.get(0x0F76), 0, "SprHeight must be 0 on join")
                # Render coords synced immediately on spawn frame (zero (0,0) pop).
                self.assertEqual(f.get(0x0FD8) | (f.get(0x0FD9) << 8), 0x100 + dx)
                self.assertEqual(f.get(0x0FDA) | (f.get(0x0FDB) << 8), 0x1300 + dy)

        # Tight south doorway: everything behind Link (y >= 0x130C) is door boundary ($8E),
        # while the left floor beside Link (0xE8..0xFF, y=0x1300) is open.
        # Farore must join beside Link immediately instead of staying invisible!
        f = self._new_fixture()
        _setup_d8_room(f, link_x=0x100, link_y=0x1300)
        _stage_companion(f, x=0, y=0, placed=0)
        f.put(0x2F, 0)
        f.tile = lambda tx, ty: 0x8E if ty >= 0x1314 else 0
        f.cpu.db = 0x30
        f.call("D8Farore_Frame", long_return=True)
        self.assertEqual(f.get(0x0DB6), 1, "doorway side fallback should place immediately")
        self.assertEqual(_pos(f), (0xF0, 0x1300), "expected (-16, 0) side fallback")
        self.assertEqual(f.get(0x0DC6), 0x03, "must still face Up matching Link")

        # Thin wall blocking every candidate -> refuses disconnected placement.
        f2 = self._new_fixture()
        _setup_d8_room(f2, link_x=0x100, link_y=0x1300)
        _stage_companion(f2, x=0, y=0, placed=0)
        f2.put(0x2F, 0)
        f2.tile = lambda tx, ty: 0x20  # pit everywhere
        f2.cpu.db = 0x30
        f2.call("D8Farore_Frame", long_return=True)
        self.assertEqual(f2.get(0x0DB6), 0, "must never spawn on pits")
        self.assertFalse(f2.cpu.c)

    def test_lswap_playable_to_sprite_conversion_and_plate_sitting(self) -> None:
        # Step 1: While L-swapped into Playable Farore ($0A), Sprite_Farore_Long
        # keeps Link visibly standing idle at his saved spot (poses $10..$13,
        # exact LinkOAM head_dy=0 / body_dy=+8, floor priority, grounded $6C shadow)
        # while mirroring Playable Farore's $2F into D8Farore_LastDir and arming Reserved=1.
        parked_cases = [
            ("up", 0x10, 0xCE, 0xEA, 0x0D),
            ("down", 0x11, 0xCA, 0xCC, 0x0D),
            ("left", 0x12, 0xEC, 0xEE, 0x4D),
            ("right", 0x13, 0xEC, 0xEE, 0x0D),
        ]
        for pname, pose, h_chr, b_chr, base_prop in parked_cases:
            with self.subTest(parked_link_dir=pname):
                f = self._new_fixture()
                _setup_d8_room(f, link_x=0x120, link_y=0x1320)
                _stage_companion(f, x=0x100, y=0x1300, placed=1, floor=0)
                f.put(0x7F5F6F, 1)      # FaroreSwap_Active
                f.put(0x7E02B2, 0x0A)   # CurrentMask = Playable Farore
                f.put(0x2F, 4)          # Playable Farore facing Left
                f.put(0x0DC6, pose)     # Saved Link facing pose ($10..$13)
                f.put(0x0F76, 6)        # Stale height cleared by SyncFromPlayable
                f.word(0x0FD8, 0x0000)  # Stale render coords must be synced
                f.word(0x0FDA, 0x0000)

                f.call("Sprite_Farore_Long", long_return=True)
                self.assertEqual(f.get(0x7F5F70), 1, "FaroreSwap_PartnerReady must stay 1")
                self.assertEqual(f.get(0x7F5FA0), 2, "LastDir mirrored from Playable Farore Left")
                self.assertEqual(f.get(0x7F5FA1), 1, "D8Farore_Reserved armed for handoff")
                self.assertEqual(f.get(0x0DC6), pose, "Parked Link pose must remain stable")
                self.assertEqual(f.get(0x0F76), 0, "SprHeight zeroed while parked")
                # Screen coords: (0x100 - 0xA0, 0x1300 - 0x12B0) = (0x60, 0x50)
                self.assertEqual(_oam_entry(f, 0), (0x60, 0x50 + 0, h_chr, base_prop | 0x20, 0x02))
                self.assertEqual(_oam_entry(f, 1), (0x60, 0x50 + 8, b_chr, base_prop | 0x20, 0x02))
                self.assertEqual(_oam_entry(f, 2), (0x60, 0x50 + 17, 0x6C, 0x28, 0x02))

        # Unplaced companion (SprMiscB == 0) while swapped must draw NOTHING (no (0,0) ghost).
        fu = self._new_fixture()
        _setup_d8_room(fu, link_x=0x120, link_y=0x1320)
        _stage_companion(fu, x=0, y=0, placed=0)
        fu.put(0x7F5F6F, 1)
        fu.put(0x7E02B2, 0x0A)
        fu.word(0x90, 0x0800)
        fu.word(0x92, 0x0A00)
        fu.ram[0x0800:0x0810] = bytes([0xAA] * 16)
        fu.call("Sprite_Farore_Long", long_return=True)
        self.assertEqual(bytes(fu.ram[0x0800:0x0810]), bytes([0xAA] * 16), "unplaced swap must not emit OAM")

        # Step 2: Restore onto a pressure plate ($24) via D8Farore_CheckPlateAutoLatch
        # (slot passed in Y, matching FaroreSwap_RestoreLink ABI).
        f = self._new_fixture()
        _setup_d8_room(f, link_x=0x120, link_y=0x1320)
        _stage_companion(f, x=0x120, y=0x1320, placed=1)
        f.put(0x0D16, 0x20)
        f.put(0x0D36, 0x01)
        f.put(0x0D06, 0x20)
        f.put(0x0D26, 0x13)
        f.put(0x2F, 6)          # Playable Farore facing Right at conversion moment
        f.put(0x0F76, 4)
        f.tile = lambda tx, ty: 0x24
        f.cpu.y = 6
        f.call("D8Farore_CheckPlateAutoLatch", x=0, long_return=True)
        self.assertTrue(f.cpu.c, "must auto-latch on pressure plate $24")
        self.assertEqual(f.get(0x7F5F92), 1, "HoldActive must latch")
        self.assertEqual(f.get(0x0642), 1, "floor pressure switch $0642 must be held")
        self.assertEqual(f.get(0x7F5FA0), 3, "must preserve Right facing from Playable Farore")
        self.assertEqual(f.get(0x0DC6), 0x0F, "must enter grounded Sit/Hold Right pose ($0F)")
        self.assertEqual(f.get(0x0F76), 0, "SprHeight must be 0 when seated")
        self.assertEqual(f.get(0x0FD8) | (f.get(0x0FD9) << 8), 0x0120)
        self.assertEqual(f.get(0x0FDA) | (f.get(0x0FDB) << 8), 0x1320)

        # D8Farore_IsHoldingPlate must report C=1 while seated.
        f.call("D8Farore_IsHoldingPlate", long_return=True)
        self.assertTrue(f.cpu.c)

        # Step 3: Restore off a plate -> holds directional Idle without latching.
        f2 = self._new_fixture()
        _setup_d8_room(f2, link_x=0x100, link_y=0x1300)
        _stage_companion(f2, x=0x120, y=0x1300, placed=1)
        f2.put(0x2F, 0)         # Facing Up
        f2.tile = lambda tx, ty: 0x00
        f2.cpu.y = 6
        f2.call("D8Farore_CheckPlateAutoLatch", x=0, long_return=True)
        self.assertFalse(f2.cpu.c)
        self.assertEqual(f2.get(0x7F5F92), 0)
        self.assertEqual(f2.get(0x0DC6), 0x03, "must enter Up Idle ($03) off plate")
        self.assertEqual(f2.get(0x0F76), 0)

    def test_intra_room_scroll_quadrant_rejoin_and_a6_pit_wait(self) -> None:
        # 1. Intra-room quadrant scroll ($10=7, $11=1 Module07_01, e.g. $91 SW->SE or $A6 SW->NW):
        #    active follower clears SprMiscB cleanly and rejoins on frame 1 settled!
        f = self._new_fixture()
        _setup_d8_room(f, room=0xA6, link_x=0x0C78, link_y=0x14D0)
        _stage_companion(f, room=0xA6, x=0x0C78, y=0x1550, placed=1)
        f.put(0x11, 1)  # Module07_01_IntraroomTransition
        f.cpu.db = 0x30
        f.call("D8Farore_Frame", long_return=True)
        self.assertFalse(f.cpu.c, "active follower should hide during $11=1 intra-room scroll")
        self.assertEqual(f.get(0x0DB6), 0, "SprMiscB cleared so new quadrant rejoins immediately")

        # Very first settled frame ($11=0) in $A6 NW -> immediately joins behind Link!
        f.put(0x11, 0)
        f.put(0x2F, 0)  # Facing Up
        f.call("D8Farore_Frame", long_return=True)
        self.assertTrue(f.cpu.c, "must immediately appear in $A6 NW on frame 1 settled")
        self.assertEqual(f.get(0x0DB6), 1)
        self.assertEqual(_pos(f), (0x0C78, 0x14E8))

        # 2. Plate-holding Farore (HoldActive=1) MUST stay seated across $11=1!
        fh = self._new_fixture()
        _setup_d8_room(fh, room=0x91, link_x=0x0320, link_y=0x1380)
        _stage_companion(fh, room=0x91, x=0x03A0, y=0x139C, placed=1)
        fh.put(0x7F5F92, 1)  # HoldActive
        fh.put(0x11, 1)
        fh.cpu.db = 0x30
        fh.call("D8Farore_Frame", long_return=True)
        self.assertTrue(fh.cpu.c, "plate-holding Farore must remain visible during $11=1")
        self.assertEqual(fh.get(0x0DB6), 1)

        # 3. Pit-pull ($5B != 0) & holewarp fade ($11=7) in Room $A6:
        #    Farore freezes immediately on solid marble at the pit edge and stays visible!
        fa = self._new_fixture()
        _setup_d8_room(fa, room=0xA6, link_x=0x0C78, link_y=0x1498)
        _stage_companion(fa, room=0xA6, x=0x0C78, y=0x14B0, placed=1)
        fa.put(0x2F, 0)
        fa.put(0x7F5FA0, 0)
        fa.put(0x5B, 1)  # Link slipping into $A6 NW top-left hole
        fa.cpu.db = 0x30
        fa.call("D8Farore_Follow", long_return=True)
        self.assertEqual(_pos(fa), (0x0C78, 0x14B0), "must stop on pit pull $5B != 0")
        self.assertEqual(fa.get(0x0DC6), 0x03, "must hold Up Idle facing the hole")

        # Holewarp fade ($11=7) in $A6 keeps Farore visibly waiting at the edge.
        fa.put(0x11, 7)
        fa.call("D8Farore_Frame", long_return=True)
        self.assertTrue(fa.cpu.c, "Farore must stay visible during $A6 holewarp fade-out")
        self.assertEqual(fa.get(0x0DB6), 1)

        # Mid-foot (Tx+8, Ty+12) pit probe stops Farore before overhanging BOTH vanilla
        # pit ($20) and Room $A6 NW ForcedDropPit ($E3) from South!
        for pit_attr in (0x20, 0xE3):
            with self.subTest(pit_attr=hex(pit_attr)):
                fp = self._new_fixture()
                _setup_d8_room(fp, room=0xA6, link_x=0x0C78, link_y=0x14B0)
                _stage_companion(fp, room=0xA6, x=0, y=0, placed=0)
                fp.put(0x2F, 0)
                fp.cpu.db = 0x30
                fp.call("D8Farore_Frame", long_return=True)
                # Walk north toward pit band y <= 0x14B8
                ly = 0x14B0
                fp.tile = lambda tx, ty, pa=pit_attr: pa if ty <= 0x14B8 else 0
                for _ in range(16):
                    ly -= 2
                    fp.word(0x20, ly)
                    fp.call("D8Farore_Follow", long_return=True)
                _, fy = _pos(fp)
                self.assertGreater(fy + 12, 0x14B8, f"mid-foot (y+12) must never enter pit {hex(pit_attr)}")
                # CheckFootprintLong also strictly rejects $20 and $E3!
                fp.word(8, 0x0C78)
                fp.word(10, 0x14A0)
                fp.call("D8Farore_CheckFootprintLong", long_return=True)
                self.assertTrue(fp.cpu.c, f"CheckFootprintLong must reject pit {hex(pit_attr)}")

        # 4. West-doorway side fallback (Link facing Right): clears 24px sprite height (dy=-24, not -16).
        fd = self._new_fixture()
        _setup_d8_room(fd, room=0x91, link_x=0x236, link_y=0x1378)
        _stage_companion(fd, room=0x91, x=0, y=0, placed=0)
        fd.put(0x2F, 6)  # Facing Right
        fd.tile = lambda tx, ty: 0x8E if tx < 0x236 else 0  # west doorway wall behind Link
        fd.cpu.db = 0x30
        fd.call("D8Farore_Frame", long_return=True)
        self.assertEqual(fd.get(0x0DB6), 1)
        self.assertEqual(_pos(fd), (0x236, 0x1378 - 24), "Right doorway fallback must clear 24px sprite height")

    def test_manual_a_plate_sit_and_touch_release(self) -> None:
        f = self._new_fixture()
        _setup_d8_room(f, link_x=0x100, link_y=0x1318)  # Link standing South of Farore
        _stage_companion(f, x=0x100, y=0x1300, placed=1)
        f.tile = lambda tx, ty: 0x24
        f.put(0x7F5FA0, 0)      # Initially facing Up
        f.put(0xF6, 0x80)       # Press [A]
        f.cpu.db = 0x30
        f.call("D8Farore_Follow", long_return=True)
        f.put(0xF6, 0x00)

        self.assertEqual(f.get(0x7F5F92), 1, "HoldActive must latch on [A]")
        self.assertEqual(f.get(0x0642), 1, "pressure plate $0642 held")
        self.assertEqual(f.get(0x7F5FA0), 1, "FaceLink should turn Farore South toward Link")
        self.assertEqual(f.get(0x0DC6), 0x0C, "must enter Sit/Hold Down ($0C)")
        self.assertEqual(f.get(0x0F76), 0)

        # Touch-release after grace expires (<14px) returns smoothly to Down Idle ($00).
        f.word(0x22, 0x104)
        f.word(0x20, 0x1304)
        for _ in range(25):
            f.call("D8Farore_Follow", long_return=True)
        self.assertEqual(f.get(0x7F5F92), 0, "touch-release must clear HoldActive")
        self.assertEqual(f.get(0x0DC6), 0x00, "must return to Down Idle ($00)")

    def test_off_plate_a_does_not_fire_castle_0070_speech(self) -> None:
        # TOWER_OFF_PLATE_TEXT_1211.md: pressing [A] beside Farore on plain floor
        # in Tower ($91) must turn her to face Link in idle pose without firing
        # Castle Meadow Blade telepathy $0070 ("My voice reaches you, not my hand.").
        f = self._new_fixture()
        _setup_d8_room(f, room=0x91, link_x=0x13F, link_y=0x1378)
        _stage_companion(f, x=0x130, y=0x1378, placed=1)
        f.tile = lambda tx, ty: 0x00  # plain floor (off both plates)
        f.put(0x7F5FA0, 0)            # initially facing Up
        f.put(0xF6, 0x80)             # press [A]
        f.cpu.db = 0x30
        f.call("D8Farore_Follow", long_return=True)
        f.put(0xF6, 0x00)

        self.assertEqual(f.get(0x7F5F92), 0, "off-plate [A] must not latch HoldActive")
        self.assertEqual(f.get(0x7F5FA0), 3, "FaceLink must turn Farore East toward Link")
        self.assertEqual(f.get(0x0DC6), 0x09, "must enter Right Idle ($09)")
        self.assertEqual(f.get(0x7F5F93), 0x18, "HoldTouchGrace must be set to $18")
        self.assertEqual(
            f.messages,
            [],
            f"off-plate [A] must not fire Castle $0070 telepathy speech: {f.messages}",
        )

    # ------------------------------------------------------------------
    # 3. Grounded OAM poses, layer priority, shadow sync & zero floating
    # ------------------------------------------------------------------
    def test_all_16_poses_grounded_oam_slot_order_and_layer_priority(self) -> None:
        # (pose, head_chr, head_hflip, head_dy, body_chr, body_hflip, body_dy)
        expected_poses = [
            (0x00, 0xA8, 0x00, -1, 0xAA, 0x00, 11),  # Down Idle
            (0x01, 0xA8, 0x00, 0, 0x82, 0x00, 11),   # Down Walk A
            (0x02, 0xA8, 0x00, 0, 0x82, 0x40, 11),   # Down Walk B
            (0x03, 0x84, 0x00, -1, 0xAC, 0x00, 11),  # Up Idle
            (0x04, 0x84, 0x00, 0, 0xA0, 0x00, 11),   # Up Walk A
            (0x05, 0x84, 0x00, 0, 0xA0, 0x40, 11),   # Up Walk B
            (0x06, 0x80, 0x00, -1, 0xA6, 0x00, 11),  # Left Idle (true side stand)
            (0x07, 0x80, 0x00, 0, 0xAE, 0x00, 11),   # Left Walk A (true side stride A)
            (0x08, 0x80, 0x00, 0, 0xE8, 0x00, 11),   # Left Walk B (true side stride B)
            (0x09, 0x80, 0x40, -1, 0xA6, 0x40, 11),  # Right Idle (H-flipped side stand)
            (0x0A, 0x80, 0x40, 0, 0xAE, 0x40, 11),   # Right Walk A (H-flipped side stride A)
            (0x0B, 0x80, 0x40, 0, 0xE8, 0x40, 11),   # Right Walk B (H-flipped side stride B)
            (0x0C, 0xA8, 0x00, 1, 0xAA, 0x00, 12),   # Sit/Hold Down
            (0x0D, 0x84, 0x00, 1, 0xAC, 0x00, 12),   # Sit/Hold Up
            (0x0E, 0x80, 0x00, 1, 0xA6, 0x00, 12),   # Sit/Hold Left (side stand)
            (0x0F, 0x80, 0x40, 1, 0xA6, 0x40, 12),   # Sit/Hold Right (H-flipped side stand)
        ]
        # Side body CHRs ($A6/$AE/$E8) must be strictly distinct from Down/Up ($AA/$82/$AC/$A0).
        front_back_chrs = {row[4] for row in expected_poses if row[0] in (0, 1, 2, 3, 4, 5, 0xC, 0xD)}
        side_chrs = {row[4] for row in expected_poses if row[0] in (6, 7, 8, 9, 0xA, 0xB, 0xE, 0xF)}
        self.assertTrue(front_back_chrs.isdisjoint(side_chrs), "side poses must not reuse front/back bodies")
        for floor, prio in ((0, 0x20), (1, 0x10)):
            for pose, h_chr, h_flip, h_dy, b_chr, b_flip, b_dy in expected_poses:
                with self.subTest(floor=floor, pose=hex(pose)):
                    f = self._new_fixture()
                    _setup_d8_room(f, link_x=0x100, link_y=0x1300)
                    _stage_companion(f, x=0x100, y=0x1300, floor=floor)
                    f.put(0x0DC6, pose)
                    f.word(0x0FD8, 0x0100)
                    f.word(0x0FDA, 0x1300)
                    f.cpu.db = 0x30
                    f.cpu.y = 0x55

                    f.call("D8Farore_Draw", long_return=True)
                    self.assertEqual(f.cpu.db, 0x30)
                    self.assertEqual(f.cpu.y & 0xFF, 0x55)
                    self.assertEqual(f.alloc_calls, 1)

                    # Screen coords: (0x100 - 0x80, 0x1300 - 0x1290) = (0x80, 0x70).
                    # Slot 0 = Head (frontmost), Slot 1 = Body (middle).
                    self.assertEqual(
                        _oam_entry(f, 0),
                        (0x80, (0x70 + h_dy) & 0xFF, h_chr, 0x0D | h_flip | prio, 0x02),
                    )
                    self.assertEqual(
                        _oam_entry(f, 1),
                        (0x80, (0x70 + b_dy) & 0xFF, b_chr, 0x0D | b_flip | prio, 0x02),
                    )
                    # DP $00..$05 preserved for D8Farore_DrawGroundShadow.
                    self.assertEqual(f.get(0) | (f.get(1) << 8), 0x80)
                    self.assertEqual(f.get(2) | (f.get(3) << 8), 0x70)
                    self.assertEqual(f.get(5), prio)

    def test_end_to_end_sync_render_grounded_shadow_and_zero_drift(self) -> None:
        # Simulate Sprite_TimersAndOAM having cached STALE $0FD8/$0FDA=(0,0),
        # stale floor priority, stale SmallShadow bit ($30), and stale floating
        # SprHeight=9 before Sprite_Farore_Long runs!
        f = self._new_fixture()
        _setup_d8_room(f, link_x=0x130, link_y=0x1300)
        _stage_companion(f, x=0x100, y=0x1300, placed=1, floor=1)
        f.put(0xEE, 1)              # Same floor 1
        f.word(0x0FD8, 0x0000)      # Stale pre-move X
        f.word(0x0FDA, 0x0000)      # Stale pre-move Y
        f.put(0x0B89 + 6, 0x30)     # Wrong priority 3 before sync
        f.put(0x0E60 + 6, 0x30)     # Stale SmallShadow bit set
        f.put(0x0F76, 9)            # Stale floating Z offset
        f.put(0x1A, 4)

        f.call("Sprite_Farore_Long", long_return=True)

        # Farore stepped 1px East to (0x101, 0x1300) in Right Walk A ($0A),
        # grounded (SprHeight=0), with $0FD8/$0FDA and $0B89 synced BEFORE draw!
        self.assertEqual(_pos(f), (0x101, 0x1300))
        self.assertEqual(f.get(0x0F76), 0)
        self.assertEqual(f.get(0x0DC6), 0x0A)
        self.assertEqual(f.get(0x0E60 + 6) & 0x30, 0x10, "SmallShadow must be cleared")

        # Screen X = 0x101 - (0x130 - 0x80) = 0x51, Screen Y = 0x1300 - 0x1290 = 0x70.
        # Slot 0 Head ($80 H-flip), Slot 1 Body ($AE SideStrideA H-flip), Slot 2 full 16x16 oval shadow ($6C) at exact same X=0x51, Y+17=0x81!
        self.assertEqual(_oam_entry(f, 0), (0x51, 0x70 + 0, 0x80, 0x5D, 0x02))
        self.assertEqual(_oam_entry(f, 1), (0x51, 0x70 + 11, 0xAE, 0x5D, 0x02))
        self.assertEqual(
            _oam_entry(f, 2),
            (0x51, 0x70 + 17, 0x6C, 0x18, 0x02),
            "Slot 2 must be full 16x16 oval shadow $6C locked to grounded feet at floor-1 prio $10|$08",
        )

    def test_shadow_and_body_offscreen_clip_and_boss_room_hiding(self) -> None:
        # 16x16 left/right clip boundaries: -15..255 visible, -16 & 256 clipped.
        clip_cases = [
            ("left_visible_-15", -15, True, 0x03),
            ("left_clipped_-16", -16, False, 0x02),
            ("origin_0", 0, True, 0x02),
            ("right_visible_255", 255, True, 0x02),
            ("right_clipped_256", 256, False, 0x02),
        ]
        for label, sx, visible, exp_ext in clip_cases:
            with self.subTest(case=label):
                f = self._new_fixture()
                _setup_d8_room(f, link_x=0x100, link_y=0x1300)
                _stage_companion(f, x=(0x80 + sx) & 0xFFFF, y=0x1300, floor=0)
                f.word(0xE2, 0x0080)
                f.word(0xE8, 0x1290)
                f.word(0x0FD8, (0x80 + sx) & 0xFFFF)
                f.word(0x0FDA, 0x1300)
                f.ram[0x0800:0x080C] = bytes([0xEE] * 12)
                f.ram[0x0A00:0x0A03] = bytes([0xEE] * 3)

                f.call("D8Farore_Draw", long_return=True)
                f.call("D8Farore_DrawGroundShadow", long_return=True)

                head = _oam_entry(f, 0)
                body = _oam_entry(f, 1)
                shadow = _oam_entry(f, 2)
                if visible:
                    self.assertEqual(head[0], sx & 0xFF)
                    self.assertEqual(head[4], exp_ext)
                    self.assertEqual(body[0], sx & 0xFF)
                    self.assertEqual(body[4], exp_ext)
                    self.assertEqual(shadow, (sx & 0xFF, 0x70 + 17, 0x6C, 0x28, exp_ext))
                else:
                    self.assertEqual(head[1], 0xF0, "offscreen head must hide at Y=$F0")
                    self.assertEqual(body[1], 0xF0, "offscreen body must hide at Y=$F0")
                    self.assertEqual(shadow, (0xEE, 0xEE, 0xEE, 0xEE, 0xEE), "offscreen shadow must not write")

        # Boss arena $0096: D8Farore_Draw and D8Farore_DrawGroundShadow touch ZERO OAM.
        fb = self._new_fixture()
        _setup_d8_room(fb, room=0x96, link_x=0x100, link_y=0x1300)
        _stage_companion(fb, room=0x96, x=0x100, y=0x1300)
        fb.word(0x90, 0x0800)
        fb.word(0x92, 0x0A00)
        fb.ram[0x0800:0x080C] = bytes([0xCC] * 12)
        fb.call("D8Farore_Draw", long_return=True)
        fb.call("D8Farore_DrawGroundShadow", long_return=True)
        self.assertEqual(fb.alloc_calls, 0, "must never allocate OAM in boss room $0096")
        self.assertEqual(bytes(fb.ram[0x0800:0x080C]), bytes([0xCC] * 12))

        # Offscreen Sprite_PrepOamCoord (C=1, $0F00,X=1): zero alloc, zero OAM, zero shadow.
        fo = self._new_fixture()
        _setup_d8_room(fo, link_x=0x100, link_y=0x1300)
        _stage_companion(fo, x=0x100, y=0x1300)
        fo.word(0x90, 0x0800)
        fo.word(0x92, 0x0A00)
        fo.ram[0x0800:0x080C] = bytes([0xDD] * 12)
        fo.prep_offscreen = True
        fo.call("D8Farore_Draw", long_return=True)
        fo.call("D8Farore_DrawGroundShadow", long_return=True)
        self.assertEqual(fo.alloc_calls, 0)
        self.assertEqual(bytes(fo.ram[0x0800:0x080C]), bytes([0xDD] * 12))

    def test_lswap_reserved_fallback_and_layer_mismatch_rejoin(self) -> None:
        # Fallback handoff when D8Farore_Reserved == 1 (external form reset):
        # clears Reserved, keeps LastDir=Left ($02) into Left Idle ($06), grounded.
        f = self._new_fixture()
        _setup_d8_room(f, link_x=0x110, link_y=0x1300)
        _stage_companion(f, x=0x100, y=0x1300)
        f.put(0x7F5FA0, 2)      # LastDir = Left
        f.put(0x7F5FA1, 1)      # Reserved = 1
        f.put(0x0DA6, 1)        # Stale follow latch
        f.put(0x0F76, 7)        # Stale floating height
        f.cpu.db = 0x30
        f.call("D8Farore_Follow", long_return=True)
        self.assertEqual(f.get(0x7F5FA1), 0)
        self.assertEqual(f.get(0x0DA6), 1, "fallback handoff within 32px seeds breadcrumb trail")
        self.assertEqual(f.get(0x0F76), 0)
        self.assertEqual(f.get(0x0DC6), 0x06, "fallback handoff must preserve Left Idle ($06)")

        # 45-frame layer mismatch keeps directional Idle ($06) for 44 frames, then
        # cleanly rejoins behind Link on Floor 1 facing Link's $2F (Right -> $09).
        f.word(0x22, 0x140)
        f.word(0x20, 0x1300)
        f.put(0xEE, 1)
        f.put(0x2F, 6)          # Link facing Right
        for _ in range(44):
            f.call("D8Farore_Follow", long_return=True)
            self.assertEqual(f.get(0x0F26), 0)
            self.assertEqual(f.get(0x0DC6), 0x06, "must keep Left Idle while waiting on other floor")
        f.call("D8Farore_Follow", long_return=True)
        self.assertEqual(f.get(0x0F26), 1, "frame 45 must rejoin onto Link's Floor 1")
        self.assertEqual(_pos(f), (0x140 - 24, 0x1300))
        self.assertEqual(f.get(0x7F5FA0), 3, "rejoin must align facing to Link ($2F=Right)")
        self.assertEqual(f.get(0x0DC6), 0x09, "rejoin must enter Right Idle ($09)")
        self.assertEqual(f.get(0x0B89 + 6) & 0x30, 0x10, "rejoin must sync Floor-1 priority $10")

    # ------------------------------------------------------------------
    # 4. Overworld $87 facing, legacy frame 7, and untouched 4bpp asset
    # ------------------------------------------------------------------
    def test_ow87_gate_facing_legacy_frame7_and_4bpp_integrity(self) -> None:
        gate_src = (ROOT / "Dungeons/sky_d8_gate.asm").read_text(encoding="utf-8")
        m = re.search(r"SkyGate_FaroreDirFrame:\s*\n\s*db\s+([^\n;]+)", gate_src)
        self.assertIsNotNone(m, "SkyGate_FaroreDirFrame table not found")
        vals = [int(v.strip().lstrip("$"), 16) for v in m.group(1).split(",")]
        self.assertEqual(vals, [0x06, 0x07, 0x00, 0x05], "OW $87 facing must map R/L/D/U -> 6,7,0,5")

        # Legacy outdoor Sprite_Farore_Draw (SprSubtype == 0) frame 7 draws Left Idle ($86 unflipped + $AA).
        f = self._new_fixture()
        _setup_d8_room(f, room=0x96, link_x=0x100, link_y=0x1300)
        f.put(0x1B, 0)              # Outdoors
        f.put(0x0E36, 0x00)         # Non-D8 outdoor Farore
        f.put(0x0DC6, 7)            # Frame 7 (Left Idle)
        f.put(0x0D96, 0)
        f.word(0x0FD8, 0x0100)
        f.word(0x0FDA, 0x1300)
        f.cpu.db = 0x30
        f.call("Sprite_Farore_Draw")
        # Legacy loop draws index 1 (head) into slot 0 and index 0 (body) into slot 1.
        self.assertEqual(_oam_entry(f, 0)[2:4], (0x86, 0x3B))
        self.assertEqual(_oam_entry(f, 1)[2:4], (0xAA, 0x3B))

        # Farore D8 4bpp graphics blob unchanged (zero VRAM/art regression).
        blob = (ROOT / "Sprites/NPCs/Data/farore_d8_low.4bpp").read_bytes()
        self.assertEqual(len(blob), 896)
        self.assertEqual(
            hashlib.sha256(blob).hexdigest(),
            "7d9e2f91a589d57981a7a43e78e85c56bc4f9788a80b156cfedf49cee02b298e",
        )


    # ------------------------------------------------------------------
    # 5. Compiled Bank $61 FaroreSwap Toggle / RestoreLink / Mail SP-6A Palette
    # ------------------------------------------------------------------
    def test_compiled_swap_toggle_restore_facing_and_mail_sp6a_palette(self) -> None:
        with tempfile.TemporaryDirectory(prefix="oos-farore-swap-b61-") as td:
            folder = Path(td)
            symbols_src = (ROOT / "Core/symbols.asm").read_text(encoding="utf-8")
            defs = "\n".join(
                m[0]
                for m in re.finditer(
                    r"(?m)^(?:Spr|D8Farore_|FaroreSwap_)\w+\s*=\s*\$[0-9a-fA-F]+",
                    symbols_src,
                )
            )
            graphics_src = (ROOT / "Sprites/NPCs/farore_d8_graphics.asm").read_text(encoding="utf-8")
            membership = graphics_src[
                graphics_src.index("D8Farore_IsMember:") : graphics_src.index("; Header ABI")
            ]
            form_src = (ROOT / "Masks/farore_form.asm").read_text(encoding="utf-8")
            swap_defs = "\n".join(
                m[0]
                for m in re.finditer(r"(?m)^\s*FaroreSwap_\w+\s*=\s*\$[0-9a-fA-F]+", form_src)
            )
            # Strip pushpc/org $1BED05 & $078005 hooks so we execute Bank $61 routines standalone.
            body = form_src[form_src.index("FaroreSwap_FindPartnerSlot:") :]
            pal_routines = (
                form_src[
                    form_src.index("FaroreSwap_OverlayLinkBuffer:") : form_src.index(
                        "assert pc()-FaroreSwap_LinkTilesRow1 == $0180"
                    )
                ]
                + "assert pc()-FaroreSwap_LinkTilesRow1 == $0180\n"
            )
            body = body[: body.index("if !ENABLE_D8_FARORE_GRAPHICS == 1\n; ==============================================================================\n; Parked Idle Link")]

            initial = bytearray(b"\xff" * 0x400000)
            # Populate vanilla Farore Aux2[3] ($1BD50A) with real 7 BGR555 words.
            aux3_words = (0x7FFF, 0x237E, 0x1175, 0x369E, 0x14A5, 0x1B71, 0x1E60)
            aux3_pc = _pc(0x1BD50A)
            for idx, w in enumerate(aux3_words):
                initial[aux3_pc + idx * 2] = w & 0xFF
                initial[aux3_pc + idx * 2 + 1] = w >> 8
            rom_path = folder / "swap_b61.sfc"
            rom_path.write_bytes(initial)

            asm_path = folder / "swap_b61.asm"
            asm_path.write_text(
                "lorom\n"
                "!ENABLE_D8_FARORE_GRAPHICS = 1\n"
                "!CurrentMask = $02B2\n"
                "!LinkGraphics = $BC\n"
                "!FaroreSwap_MaskId = $0A\n"
                "!FaroreSwap_GfxBank = $61\n"
                "!FaroreSwap_SpriteId = $73\n"
                "!FaroreSwap_CooldownFrames = $10\n"
                "InCutScene = $7EF303\n"
                "Crystals = $7EF37A\n"
                "Sprite_Farore = $73\n"
                f"{defs}\n"
                f"{swap_defs}\n"
                "org $3A9800\n"
                f"{membership}\n"
                "org $308000\n"
                "LinkGraphics_IsD8: SEC : RTL\n"
                "PlayerTransform: INC.w $1FE0 : RTL\n"
                "Palette_ArmorAndGloves: INC.w $1FE1 : RTL\n"
                "ResetToLinkGraphics: STZ.w $02B2 : LDA.b #$10 : STA.b $BC : INC.w $1FE2 : RTL\n"
                "D8Farore_SyncRenderState: INC.w $1FE3 : RTL\n"
                "D8Farore_CheckPlateAutoLatch: LDA.b $2F : AND.b #$06 : LSR A : STA.l D8Farore_LastDir : STA.w SprGfx, Y : INC.w $1FE4 : RTL\n"
                "org $61F000\n"
                f"{body}\n"
                f"{pal_routines}\n",
                encoding="utf-8",
            )
            proc = subprocess.run(
                ["asar", "--no-title-check", "--fix-checksum=off", "--symbols=wla", str(asm_path), str(rom_path)],
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            sym_text = rom_path.with_suffix(".sym").read_text(encoding="utf-8")
            labels = {
                m[3]: int(m[1] + m[2], 16)
                for m in re.finditer(r"(?m)^([\da-fA-F]{2}):([\da-fA-F]{4}) (\S+)$", sym_text)
            }
            f = Fixture(self.lib, rom_path.read_bytes(), labels)
            self.addCleanup(f.close)

            # 1. Test SP-6A mail-synced palette write (Green=0, Blue=1, Red=2) + pot colors 8..15 untouched!
            mail_expected = {
                0: (0x7FFF, 0x237E, 0x1571, 0x5F9F, 0x14A5, 0x0340, 0x0E06),
                1: (0x7FFF, 0x237E, 0x1571, 0x5F9F, 0x14A5, 0x7E00, 0x4100),
                2: (0x7FFF, 0x237E, 0x1571, 0x5F9F, 0x14A5, 0x1CFF, 0x0014),
            }
            for mail, exp_words in mail_expected.items():
                f.word(0xA0, 0x0091)
                f.put(0x1B, 1)
                f.put(0x040C, 4)
                f.put(0x7EF37A, 0)
                f.put(0x7EF35B, mail)
                # Sentinel in SP-6 colors 0 and 8..15 (pots/switches must NEVER be touched!)
                for off in (0x00, 0x10, 0x12, 0x14, 0x16, 0x18, 0x1A, 0x1C, 0x1E):
                    f.word(0x7EC4C0 + off, 0x5A5A)
                    f.word(0x7EC6C0 + off, 0x5A5A)
                f.put(0x15, 0)
                f.call("FaroreSwap_ApplyParkedLinkPalette", long_return=True)
                self.assertEqual(f.get(0x15), 1, "must trigger CGRAM NMI upload")
                for idx, ew in enumerate(exp_words):
                    aux_v = f.get(0x7EC4C2 + idx * 2) | (f.get(0x7EC4C3 + idx * 2) << 8)
                    live_v = f.get(0x7EC6C2 + idx * 2) | (f.get(0x7EC6C3 + idx * 2) << 8)
                    self.assertEqual((aux_v, live_v), (ew, ew), f"mail={mail} slot={idx+1}")
                for off in (0x00, 0x10, 0x12, 0x14, 0x16, 0x18, 0x1A, 0x1C, 0x1E):
                    self.assertEqual(f.get(0x7EC6C0 + off) | (f.get(0x7EC6C1 + off) << 8), 0x5A5A)
                    self.assertEqual(f.get(0x7EC4C0 + off) | (f.get(0x7EC4C1 + off) << 8), 0x5A5A)

            # 2. RestoreFaroreAuxPalette restores exact $1BD50A words without touching colors 8..15.
            f.call("FaroreSwap_RestoreFaroreAuxPalette", long_return=True)
            for idx, ew in enumerate(aux3_words):
                aux_v = f.get(0x7EC4C2 + idx * 2) | (f.get(0x7EC4C3 + idx * 2) << 8)
                live_v = f.get(0x7EC6C2 + idx * 2) | (f.get(0x7EC6C3 + idx * 2) << 8)
                self.assertEqual((aux_v, live_v), (ew, ew), f"aux3 restore slot={idx+1}")
            for off in (0x00, 0x10, 0x12, 0x14, 0x16, 0x18, 0x1A, 0x1C, 0x1E):
                self.assertEqual(f.get(0x7EC6C0 + off) | (f.get(0x7EC6C1 + off) << 8), 0x5A5A)

            # 3. Full FaroreSwap_Toggle (Link -> Farore) + FaroreSwap_RestoreLink (Farore -> Link):
            #    Link at (0x130, 0x1310) facing Left ($2F=4), Farore at (0x110, 0x1310) facing Right (LastDir=3).
            f.word(0x22, 0x0130)
            f.word(0x20, 0x1310)
            f.put(0xEE, 0)
            f.put(0x2F, 4)          # Link facing Left
            f.put(0x02B2, 0)        # Human Link
            f.put(0xBC, 0x10)
            f.put(0x7F5F6F, 0)      # FaroreSwap_Active = 0
            f.put(0x7F5FA0, 3)      # Farore LastDir = Right
            f.put(0x0DD6, 9)        # Slot 6 active
            f.put(0x0E26, 0x73)     # Sprite_Farore
            f.put(0x0DB6, 1)        # SprMiscB = placed
            f.put(0x0D16, 0x10)
            f.put(0x0D36, 0x01)
            f.put(0x0D06, 0x10)
            f.put(0x0D26, 0x13)
            f.put(0x0F26, 1)        # Farore on Floor 1
            f.cpu.db = 0x00
            f.call("FaroreSwap_Toggle", long_return=True)
            # Player (Playable Farore) is now at Farore's spot (0x110, 0x1310), Floor 1, facing Right ($2F=6)!
            self.assertEqual(f.get(0x02B2), 0x0A)
            self.assertEqual(f.get(0x7F5F6F), 1)
            self.assertEqual((f.get(0x22) | (f.get(0x23) << 8), f.get(0x20) | (f.get(0x21) << 8)), (0x0110, 0x1310))
            self.assertEqual(f.get(0xEE), 1)
            self.assertEqual(f.get(0x2F), 6, "Playable Farore should adopt companion facing Right")
            # Companion slot 6 now holds Parked Link at (0x130, 0x1310), Floor 0, Pose $12 (Parked Link Left)!
            self.assertEqual((f.get(0x0D16) | (f.get(0x0D36) << 8), f.get(0x0D06) | (f.get(0x0D26) << 8)), (0x0130, 0x1310))
            self.assertEqual(f.get(0x0F26), 0)
            self.assertEqual(f.get(0x0DC6), 0x12, "Parked Link pose must be $12 (Left)")
            self.assertEqual(f.get(0x0D96), 0)
            self.assertEqual(f.get(0x1FE3), 1, "D8Farore_SyncRenderState called on swap frame")

            # Playable Farore walks to (0x140, 0x1320) facing Down ($2F=2), then presses L to swap back!
            f.word(0x22, 0x0140)
            f.word(0x20, 0x1320)
            f.put(0x2F, 2)          # Playable Farore facing Down
            f.call("FaroreSwap_RestoreLink", long_return=True)
            self.assertEqual(f.get(0x7F5F6F), 0)
            self.assertEqual(f.get(0x02B2), 0)
            self.assertEqual((f.get(0x22) | (f.get(0x23) << 8), f.get(0x20) | (f.get(0x21) << 8)), (0x0130, 0x1310))
            self.assertEqual(f.get(0xEE), 0)
            self.assertEqual(f.get(0x2F), 4, "Link must restore his exact pre-swap Left facing ($2F=4)")
            self.assertEqual(f.get(0x7F5FA0), 1, "Companion Farore must preserve Playable Farore Down facing (1)")
            self.assertEqual(f.get(0x1FE4), 1, "D8Farore_CheckPlateAutoLatch called on restore")

            # 4. External mask switch (e.g. Deku Mask $01 while FaroreSwap_Active==1):
            #    FaroreSwap_FrameTick must clear FaroreSwap_Active, restore SP-6A Aux3
            #    (leaving pots 8..15 untouched), and reset companion SprGfx $10..$13 -> $00.
            f.word(0xA0, 0x0091)
            f.put(0x1B, 1)
            f.put(0x040C, 4)
            f.put(0x7EF37A, 0)
            f.put(0x10, 7)
            f.put(0x11, 0)
            f.put(0x7EF35B, 1)  # Blue Mail applied to SP-6A
            f.call("FaroreSwap_ApplyParkedLinkPalette", long_return=True)
            self.assertEqual(f.get(0x7EC6CC) | (f.get(0x7EC6CD) << 8), 0x7E00)
            f.put(0x7F5F6F, 1)  # FaroreSwap_Active was 1
            f.put(0x02B2, 0x01) # External switch to Deku Mask (!= $0A)
            f.put(0x0DD6, 9)
            f.put(0x0E26, 0x73)
            f.put(0x0DC6, 0x12) # Companion slot still held Parked Link Left pose
            f.put(0x0D96, 1)
            f.call("FaroreSwap_FrameTick", long_return=True)
            self.assertEqual(f.get(0x7F5F6F), 0, "FaroreSwap_Active must clear on external mask switch")
            self.assertEqual(f.get(0x0DC6), 0x00, "Parked Link SprGfx $10..$13 must reset to Farore Down Idle")
            self.assertEqual(f.get(0x0D96), 0x00, "SprFrame must clear on external mask reset")
            for idx, ew in enumerate(aux3_words):
                aux_v = f.get(0x7EC4C2 + idx * 2) | (f.get(0x7EC4C3 + idx * 2) << 8)
                live_v = f.get(0x7EC6C2 + idx * 2) | (f.get(0x7EC6C3 + idx * 2) << 8)
                self.assertEqual((aux_v, live_v), (ew, ew), f"external reset Aux3 restore slot={idx+1}")
            for off in (0x00, 0x10, 0x12, 0x14, 0x16, 0x18, 0x1A, 0x1C, 0x1E):
                self.assertEqual(f.get(0x7EC6C0 + off) | (f.get(0x7EC6C1 + off) << 8), 0x5A5A)


if __name__ == "__main__":
    unittest.main()

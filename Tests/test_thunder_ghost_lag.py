#!/usr/bin/env python3
"""Compiled LakeSNES + static regression & cycle-budget tests for
Sprites/Enemies/thunder_ghost.asm ($CD Thunder Ghost + $03/$04 lightning bolts).

Verifies:
  1. Static invariants: property bytes preserved, Bank $33 tail bounds
     ($33FB60..$33FFFF above SkyRoomTables $33FB50), FastROM dispatch,
     no $4212/$2100 spins, no slow Sprite_CheckTileCollision calls.
  2. Bit-exact OAM parity across all 10 frames (0..5 ghost body + shadow,
     6..9 lightning bolts) on both interior fast-path and edge-clipped slow-path,
     including hover bob, charge telegraph flicker/jitter, and SprState == $06
     dying draw (slot-3 shadow shift).
  3. Bit-exact 4.4 fixed-point movement parity (ThunderGhost_MoveXY vs
     vanilla Sprite_MoveHoriz + Sprite_MoveVert).
  4. 3-bolt fan velocity rotation parity (SpawnLightningAttack single-trig reuse)
     and 16-bit clamped DistToPlayer.
  5. Master-cycle ceilings (lakesnes-indicative) ensuring 2 ghosts + 3 bolts
     stay well under the Fortress of Secrets Rm $00C VBlank budget.

Runs in an isolated tempfile.TemporaryDirectory() against a read-only copy of
oos168.sfc; never writes to Roms/ or live .yazeproj/rom.
"""
from __future__ import annotations

from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_nmi_arbiter_perf import CycleSnesHarness, find_asar, get_lakesnes_lib  # noqa: E402
from test_sprite_perf_audit import parse_wla_symbols, read_oam_slots  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


def find_ro_rom() -> Path | None:
    for rel in (
        "Roms/oos168.sfc",
        "Roms/vanilla.sfc",
    ):
        for base in (ROOT, ROOT.parent / "oracle-of-secrets", Path("/Users/scawful/src/hobby/oracle-of-secrets")):
            cand = base / rel
            if cand.is_file():
                return cand
    return None


def build_thunder_ghost_test_rom(tmp_dir: Path) -> tuple[bytes, dict[str, int]]:
    """Assemble Sprites/Enemies/thunder_ghost.asm + Core/sprite_functions.asm onto
    a temporary 4 MiB copy of vanilla/oos168 ROM (read-only) for fast LakeSNES execution.
    """
    asar = find_asar()
    if asar is None:
        raise unittest.SkipTest("asar binary required")
    ro_rom = find_ro_rom()
    if ro_rom is None:
        raise unittest.SkipTest("read-only Roms/oos168.sfc or Roms/vanilla.sfc required")

    rom_data = bytearray(ro_rom.read_bytes())
    if len(rom_data) % 0x8000 == 512:
        rom_data = rom_data[512:]
    if len(rom_data) < 0x400000:
        rom_data.extend(b"\x00" * (0x400000 - len(rom_data)))
    test_rom = tmp_dir / "tg_test.sfc"
    test_rom.write_bytes(rom_data)

    harness_asm = tmp_dir / "tg_harness.asm"
    harness_asm.write_text(
        f"""lorom
incsrc "{ROOT / 'Config/feature_flags.asm'}"
incsrc "{ROOT / 'Core/sram.asm'}"
incsrc "{ROOT / 'Core/symbols.asm'}"
POSX = $22 : POSY = $20
LinkX = $22 : LinkXH = $23 : LinkY = $20 : LinkYH = $21
Sprite_ThunderGhost = $CD
macro Set_Sprite_Properties(prep, main)
endmacro
macro sta(a, b, c, d)
  STA <a> : STA <b> : STA <c> : STA <d>
endmacro

org $318000
incsrc "{ROOT / 'Core/sprite_functions.asm'}"
incsrc "{ROOT / 'Sprites/sprite_sheet_b0_slot.asm'}"
incsrc "{ROOT / 'Sprites/Enemies/thunder_ghost.asm'}"
""",
        encoding="utf-8",
    )
    sym_path = tmp_dir / "tg_test.sym"
    proc = subprocess.run(
        [asar, "--no-title-check", "--symbols=wla", f"--symbols-path={sym_path}", str(harness_asm), str(test_rom)],
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, f"asar failed:\n{proc.stdout}\n{proc.stderr}"
    return test_rom.read_bytes(), parse_wla_symbols(sym_path)

# Sprite RAM arrays (matching Core/symbols.asm)
SPR_Y, SPR_X, SPR_YH, SPR_XH = 0x0D00, 0x0D10, 0x0D20, 0x0D30
SPR_YSPEED, SPR_XSPEED = 0x0D40, 0x0D50
SPR_YROUND, SPR_XROUND = 0x0D60, 0x0D70
SPR_ACTION, SPR_FRAME, SPR_MISCA, SPR_GFX = 0x0D80, 0x0D90, 0x0DA0, 0x0DC0
SPR_STATE, SPR_MISCC, SPR_TIMERA, SPR_TIMERB = 0x0DD0, 0x0DE0, 0x0DF0, 0x0E00
SPR_TIMERC, SPR_TYPE = 0x0E10, 0x0E20
SPR_NBROAM, SPR_HEALTH, SPR_GFXPROPS = 0x0E40, 0x0E50, 0x0E60
SPR_SUBTYPE, SPR_MISCD, SPR_MISCE, SPR_MISCF = 0x0E30, 0x0E90, 0x0EB0, 0x0EC0
SPR_RECOIL, SPR_TIMERD, SPR_DEATH, SPR_PAUSE = 0x0EA0, 0x0EE0, 0x0EF0, 0x0F00
SPR_FLOOR, SPR_PROPS, SPR_HEIGHT, SPR_FLASH = 0x0F20, 0x0F50, 0x0F70, 0x0B89
SPR_DEFL = 0x0CAA

# Exact reference draw tables from original Thunder Ghost (OAM emission order +0, +4, +8)
REF_FRAMES: dict[int, list[tuple[int, int, int, int, int]]] = {
    # frame: [(dx, dy, chr, prop, size), ...]
    0: [(8, -8, 0x3B, 0x2B, 0), (0, 0, 0x02, 0x2B, 2), (0, -8, 0x3A, 0x2B, 0)],
    1: [(0, -8, 0x3B, 0x6B, 0), (0, 0, 0x02, 0x6B, 2), (8, -8, 0x3A, 0x6B, 0)],
    2: [(8, -8, 0x01, 0x2B, 0), (0, -8, 0x00, 0x2B, 0), (0, 0, 0x20, 0x2B, 2)],
    3: [(8, -8, 0x11, 0x2B, 0), (0, -8, 0x10, 0x2B, 0), (0, 0, 0x22, 0x2B, 2)],
    4: [(0, -8, 0x01, 0x6B, 0), (8, -8, 0x00, 0x6B, 0), (0, 0, 0x20, 0x6B, 2)],
    5: [(0, -8, 0x11, 0x6B, 0), (8, -8, 0x10, 0x6B, 0), (0, 0, 0x22, 0x6B, 2)],
    6: [(-4, 8, 0x2B, 0x2B, 0), (4, 12, 0x2A, 0x2B, 0), (0, 0, 0x28, 0x2B, 2)],
    7: [(12, 8, 0x2B, 0x6B, 0), (4, 12, 0x2A, 0x6B, 0), (0, 0, 0x28, 0x6B, 2)],
    8: [(-4, 0, 0x2B, 0xAB, 0), (4, -4, 0x2A, 0xAB, 0), (0, 0, 0x28, 0xAB, 2)],
    9: [(12, 0, 0x2B, 0xEB, 0), (4, -4, 0x2A, 0xEB, 0), (0, 0, 0x28, 0xEB, 2)],
}
BOB_OFFSETS = (0, -1, -2, -3, -2, -1, 0, 1)


def _s8(v: int) -> int:
    v &= 0xFF
    return v - 256 if v >= 128 else v


def _expected_oam(
    sx: int,
    sy: int,
    frame: int,
    *,
    is_bolt: bool,
    bob_phase: int = 0,
    charge: int = 0,
    frame_ctr: int = 0,
    flash: int = 0,
    dying: bool = False,
) -> list[tuple[int, int, int, int, int]]:
    flash_bits = (flash if dying else (flash << 1)) & 0x0E
    bx, by = sx, sy
    if not is_bolt:
        by += BOB_OFFSETS[bob_phase & 7]
        if charge:
            mask = 0x04 if charge >= 0x10 else 0x02
            if frame_ctr & mask:
                flash_bits ^= 0x08
                bx ^= 0x01
    out = []
    for dx, dy, tile_chr, base_prop, size in REF_FRAMES[frame]:
        tx = (bx + dx) & 0xFFFF
        ty = (by + dy) & 0xFFFF
        y_byte = 0xF0 if ((ty + 0x10) & 0xFFFF) >= 0x0100 else (ty & 0xFF)
        hi = size | ((tx >> 8) & 1)
        out.append((tx & 0xFF, y_byte, tile_chr, base_prop ^ flash_bits, hi))
    return out


class ThunderGhostStaticTests(unittest.TestCase):
    def setUp(self) -> None:
        self.src = (ROOT / "Sprites/Enemies/thunder_ghost.asm").read_text(encoding="utf-8")

    def test_01_sprite_properties_unchanged(self) -> None:
        expected = {
            "!SPRID": "Sprite_ThunderGhost",
            "!NbrTiles": "07",
            "!Harmless": "00",
            "!Health": "10",
            "!Damage": "01",
            "!Hitbox": "09",
            "!CollisionLayer": "00",
            "!Prize": "03",
            "!Interaction": "00",
            "!Boss": "00",
        }
        for key, val in expected.items():
            m = re.search(rf"^{re.escape(key)}\s*=\s*(\S+)", self.src, re.M)
            self.assertIsNotNone(m, f"Missing property {key}")
            self.assertEqual(m.group(1), val, f"Property {key} changed")

    def test_02_fastrom_and_bank33_bounds(self) -> None:
        self.assertIn("JML Sprite_ThunderGhost_Fast|$800000", self.src)
        self.assertIn("org $33FB60 ; @manifest-org-bank=$33", self.src)
        self.assertIn("assert pc() <= $340000", self.src)
        self.assertIn("pushpc", self.src)
        self.assertIn("pullpc", self.src)
        self.assertNotIn("Sprite_CheckTileCollision", self.src)
        self.assertNotIn("Sprite_BounceFromTileCollision", self.src)
        self.assertIn("Probe_CheckTileSolidity|$800000", self.src)

    def test_03_no_hwreg_busy_waits(self) -> None:
        self.assertIsNone(re.search(r"\$00?4212|\$00?2100", self.src))


class ThunderGhostCompiledTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.lib = get_lakesnes_lib()
        cls._tmp = tempfile.TemporaryDirectory()
        cls.rom, cls.syms = build_thunder_ghost_test_rom(Path(cls._tmp.name))

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()

    def make_fx(self) -> CycleSnesHarness:
        fx = CycleSnesHarness(self.lib, self.rom, self.syms)
        fx.put(0x0010, 0x07)  # Dungeon
        fx.put(0x0011, 0x00)
        fx.put(0x001B, 0x01)  # Indoors
        fx.put(0x0044, 0x80)  # Link not swinging sword/hammer
        fx.put(0x00EE, 0x00)  # Floor 0
        fx.put(0x0FC1, 0x00)  # SprFreeze = 0
        fx.put16(0x00E2, 0x0400)
        fx.put16(0x00E8, 0x0400)
        fx.put16(0x0022, 0x04E0)  # Link far from default sprite pos
        fx.put16(0x0020, 0x04E0)
        fx.put16(0x0090, 0x0800)
        fx.put16(0x0092, 0x0A20)
        return fx

    def _seed_actor(
        self,
        fx: CycleSnesHarness,
        slot: int,
        *,
        wx: int,
        wy: int,
        action: int = 0,
        frame: int = 0,
        state: int = 0x09,
        nbr_oam: int = 0x07,
        props: int = 0x20,
        flash: int = 0x00,
        bob: int = 0,
        charge: int = 0,
        timer_a: int = 0x20,
        timer_b: int = 0x10,
        timer_c: int = 0x40,
    ) -> None:
        fx.put(SPR_TYPE + slot, 0xCD)
        fx.put(SPR_STATE + slot, state)
        fx.put(SPR_ACTION + slot, action)
        fx.put(SPR_FRAME + slot, frame)
        fx.put(SPR_GFX + slot, 0x00)
        fx.put(SPR_X + slot, wx & 0xFF)
        fx.put(SPR_XH + slot, (wx >> 8) & 0xFF)
        fx.put(SPR_Y + slot, wy & 0xFF)
        fx.put(SPR_YH + slot, (wy >> 8) & 0xFF)
        fx.put16(0x0FD8, wx)
        fx.put16(0x0FDA, wy)
        fx.put(SPR_NBROAM + slot, nbr_oam)
        fx.put(SPR_PROPS + slot, props)
        fx.put(SPR_FLASH + slot, flash)
        fx.put(SPR_MISCE + slot, bob)
        fx.put(SPR_MISCD + slot, charge)
        fx.put(SPR_TIMERA + slot, timer_a)
        fx.put(SPR_TIMERB + slot, timer_b)
        fx.put(SPR_TIMERC + slot, timer_c)
        fx.put(SPR_FLOOR + slot, 0x00)
        fx.put(SPR_HEIGHT + slot, 0x00)
        fx.put(SPR_PAUSE + slot, 0x00)
        fx.put(SPR_DEATH + slot, 0x00)
        fx.put(SPR_RECOIL + slot, 0x00)
        fx.put(SPR_XSPEED + slot, 0x00)
        fx.put(SPR_YSPEED + slot, 0x00)

    def _run_draw_only(self, fx: CycleSnesHarness, slot: int) -> None:
        # Pause active AI via SprFreeze = 1 so Sprite_ThunderGhost_Long runs draw path only.
        fx.put(0x0FC1, 0x01)
        fx.run_jsl(self.syms["Sprite_ThunderGhost_Long"], x=slot, xf=True)

    def test_01_oam_parity_all_10_frames_interior_and_edge(self) -> None:
        cases = [
            # (label, sx, sy, bob, charge, frame_ctr, flash)
            ("interior", 0x60, 0x60, 3, 0, 0x00, 0x00),
            ("interior_flicker", 0x70, 0x58, 7, 0x08, 0x02, 0x02),
            ("edge_left", 0x04, 0x40, 2, 0, 0x00, 0x00),
            ("edge_right", 0xF4, 0x40, 1, 0, 0x00, 0x00),
            ("edge_bottom", 0x60, 0xD4, 0, 0, 0x00, 0x00),
        ]
        for label, sx, sy, bob, charge, fctr, flash in cases:
            for frame in range(10):
                is_bolt = frame >= 6
                fx = self.make_fx()
                fx.put(0x001A, fctr)
                # Pre-fill OAM with sentinel so unwritten shadow slots are detectable
                for off in range(32):
                    fx.put(0x0800 + off, 0xAA)
                for off in range(8):
                    fx.put(0x0A20 + off, 0xAA)
                self._seed_actor(
                    fx,
                    2,
                    wx=0x0400 + sx,
                    wy=0x0400 + sy,
                    action=3 if is_bolt else 1,
                    frame=frame,
                    nbr_oam=0x02 if is_bolt else 0x07,
                    props=0x20,
                    flash=flash,
                    bob=bob,
                    charge=charge,
                )
                self._run_draw_only(fx, 2)
                got = read_oam_slots(fx, 3)
                exp = _expected_oam(
                    sx, sy, frame,
                    is_bolt=is_bolt, bob_phase=bob, charge=charge,
                    frame_ctr=fctr, flash=flash,
                )
                self.assertEqual(got, exp, f"OAM mismatch on {label} frame={frame}")

                shadow_slot = read_oam_slots(fx, 8)[7]
                if is_bolt:
                    self.assertEqual(shadow_slot, (0xAA, 0xAA, 0xAA, 0xAA, 0xAA),
                                     f"Bolt should not draw shadow ({label} frame={frame})")
                else:
                    sh_x = sx ^ (1 if (charge and (fctr & (4 if charge >= 0x10 else 2))) else 0)
                    sh_y = (sy + 0x0A) & 0xFF
                    sh_prop = ((0x20 ^ flash) & 0x30) | 0x08
                    self.assertEqual(
                        shadow_slot,
                        (sh_x & 0xFF, sh_y, 0x6C, sh_prop, 0x02),
                        f"Shadow mismatch on {label} frame={frame}",
                    )

    def test_02_dying_state_oam_and_slot3_shadow(self) -> None:
        fx = self.make_fx()
        for off in range(32):
            fx.put(0x0800 + off, 0xAA)
        for off in range(8):
            fx.put(0x0A20 + off, 0xAA)
        # Simulate SpriteModule_Die: SprState=$06, SprTimerA=$14, SprNbrOAM=$03 (7-4)
        self._seed_actor(
            fx, 1,
            wx=0x0460, wy=0x0460,
            action=1, frame=2, state=0x06, nbr_oam=0x03,
            props=0x20, flash=0x04, bob=0, timer_a=0x14,
        )
        fx.run_jsl(self.syms["Sprite_ThunderGhost_Long"], x=1, xf=True)
        slots = read_oam_slots(fx, 8)
        exp = _expected_oam(0x60, 0x60, 2, is_bolt=False, flash=0x04, dying=True)
        self.assertEqual(slots[:3], exp)
        # Shadow must land in slot 3 (+$0C), NOT slot 7 (+$1C)!
        sh_prop = ((0x20 ^ 0x04) & 0x30) | 0x08
        self.assertEqual(slots[3], (0x60, 0x6A, 0x6C, sh_prop, 0x02))
        self.assertEqual(slots[7], (0xAA, 0xAA, 0xAA, 0xAA, 0xAA))

        # TimerA < $0A must skip drawing entirely
        fx2 = self.make_fx()
        for off in range(12):
            fx2.put(0x0800 + off, 0xAA)
        self._seed_actor(
            fx2, 1, wx=0x0460, wy=0x0460, action=1, frame=2,
            state=0x06, nbr_oam=0x03, timer_a=0x09,
        )
        fx2.run_jsl(self.syms["Sprite_ThunderGhost_Long"], x=1, xf=True)
        self.assertEqual(read_oam_slots(fx2, 1)[0][0], 0xAA)

    def test_03_move_xy_bit_exact_vs_vanilla(self) -> None:
        move_xy = self.syms["ThunderGhost_MoveXY"] | 0x800000
        move_h = self.syms["Sprite_MoveHoriz"] | 0x800000
        move_v = self.syms["Sprite_MoveVert"] | 0x800000
        speeds = (0x00, 0x08, 0x10, 0x23, 0x7F, 0x80, 0xF0, 0xF8, 0xFF)
        for vx in speeds:
            for vy in (0x00, 0x15, 0xF8, 0x80):
                fx1, fx2 = self.make_fx(), self.make_fx()
                for fx in (fx1, fx2):
                    fx.put(SPR_X + 3, 0xFF)
                    fx.put(SPR_XH + 3, 0x04)
                    fx.put(SPR_Y + 3, 0x00)
                    fx.put(SPR_YH + 3, 0x04)
                    fx.put(SPR_XROUND + 3, 0x90)
                    fx.put(SPR_YROUND + 3, 0x80)
                    fx.put(SPR_XSPEED + 3, vx)
                    fx.put(SPR_YSPEED + 3, vy)
                fx1.run_jsl(move_xy, x=3, xf=True)
                fx2.run_jsl(move_h, x=3, xf=True)
                fx2.run_jsl(move_v, x=3, xf=True)
                for reg in (SPR_X, SPR_XH, SPR_XROUND, SPR_Y, SPR_YH, SPR_YROUND):
                    self.assertEqual(
                        fx1.ram[reg + 3], fx2.ram[reg + 3],
                        f"MoveXY mismatch reg=${reg:04X} vx=${vx:02X} vy=${vy:02X}",
                    )

    def test_04_bolt_fan_velocity_rotation(self) -> None:
        # Run a charging ghost on its final charge tick (SprMiscD = 1) to spawn 3 bolts.
        fx = self.make_fx()
        fx.put16(0x0022, 0x0490)
        fx.put16(0x0020, 0x0480)
        self._seed_actor(
            fx, 0, wx=0x0450, wy=0x0460,
            action=2, frame=4, charge=1, timer_c=0x40,
        )
        fx.put(0x001A, 0x01)
        fx.run_jsl(self.syms["Sprite_ThunderGhost_Long"], x=0, xf=True)

        bolts = []
        for slot in range(1, 16):
            if fx.ram[SPR_STATE + slot] == 0x09 and fx.ram[SPR_TYPE + slot] == 0xCD:
                bolts.append((
                    slot,
                    _s8(fx.ram[SPR_XSPEED + slot]),
                    _s8(fx.ram[SPR_YSPEED + slot]),
                    fx.ram[SPR_ACTION + slot],
                    fx.ram[SPR_FRAME + slot],
                    fx.ram[SPR_TIMERA + slot],
                    fx.ram[SPR_TIMERC + slot],
                    fx.ram[SPR_MISCA + slot],
                ))
        self.assertEqual(len(bolts), 3, f"Expected 3 spawned bolts, got {bolts}")
        # Bolt 0 is aimed; bolts 1 & 2 are rotated (x - y/2, y + x/2) and (x + y/2, y - x/2).
        # Identify aimed bolt as the one whose rotated variants match the other two.
        vels = [(b[1], b[2]) for b in bolts]
        matched = False
        for i, (vx, vy) in enumerate(vels):
            hx = vx >> 1  # arithmetic shift right matches CMP #$80 : ROR A
            hy = vy >> 1
            r1 = (vx - hy, vy + hx)
            r2 = (vx + hy, vy - hx)
            others = [vels[j] for j in range(3) if j != i]
            if sorted(others) == sorted([r1, r2]):
                matched = True
                break
        self.assertTrue(matched, f"Bolt fan velocities do not match +/-27deg rotation: {vels}")
        self.assertEqual(sorted(b[6] for b in bolts), [0x0C, 0x0D, 0x0E])
        for _, _, _, act, frm, ta, tc, ma in bolts:
            self.assertIn(act, (3, 4))
            self.assertIn(frm, (6, 7, 8, 9))
            self.assertEqual(ta, 0x40)
            self.assertIn(tc, (0x0C, 0x0D, 0x0E))
            self.assertEqual(ma, 0x01)

    def test_05_cycle_budget_ceilings(self) -> None:
        # Measure typical interior ghost + flying bolt master cycles (lakesnes-indicative).
        ghost_fx = self.make_fx()
        self._seed_actor(
            ghost_fx, 0, wx=0x0460, wy=0x0460,
            action=1, frame=2, timer_a=0x10, timer_b=0x08, timer_c=0x40,
        )
        ghost_fx.put(SPR_XSPEED + 0, 0x10)
        ghost_fx.put(SPR_YSPEED + 0, 0x08)
        ghost_fx.put(0x001A, 0x01)  # non-steer frame
        ghost_mc = ghost_fx.run_jsl(self.syms["Sprite_ThunderGhost_Long"], x=0, xf=True)

        bolt_fx = self.make_fx()
        self._seed_actor(
            bolt_fx, 4, wx=0x0460, wy=0x0460,
            action=3, frame=6, nbr_oam=0x02, flash=0x20, timer_a=0x30, timer_c=0x06,
        )
        bolt_fx.put(SPR_XSPEED + 4, 0x18)
        bolt_fx.put(SPR_YSPEED + 4, 0x10)
        bolt_fx.put(0x001A, 0x01)
        bolt_mc = bolt_fx.run_jsl(self.syms["Sprite_ThunderGhost_Long"], x=4, xf=True)

        bolt_fx0 = self.make_fx()
        self._seed_actor(
            bolt_fx0, 4, wx=0x0460, wy=0x0460,
            action=3, frame=6, nbr_oam=0x02, flash=0x00, timer_a=0x30, timer_c=0x06,
        )
        bolt_fx0.put(SPR_XSPEED + 4, 0x18)
        bolt_fx0.put(SPR_YSPEED + 4, 0x10)
        bolt_fx0.put(0x001A, 0x01)
        bolt_mc0 = bolt_fx0.run_jsl(self.syms["Sprite_ThunderGhost_Long"], x=4, xf=True)

        # Dungeon priority bits ($20/$30) in SprFlash must still hit the inline bolt fast path.
        self.assertEqual(bolt_mc, bolt_mc0, "flash=$20 should not fall back to slow bolt draw")
        # Baseline was ~25,046 mc/ghost and ~12,762 mc/bolt (~88,378 mc for 2G+3B).
        # Note: CycleSnesHarness measures SlowROM-equivalent master cycles (8 mc/access).
        self.assertLess(ghost_mc, 8_500, f"Ghost too slow: {ghost_mc} mc")
        self.assertLess(bolt_mc, 4_000, f"Bolt too slow: {bolt_mc} mc")
        self.assertLess(2 * ghost_mc + 3 * bolt_mc, 29_000,
                        f"2G+3B combined budget too high: {2*ghost_mc + 3*bolt_mc} mc")

    def test_06_dist_to_player_16bit_clamp(self) -> None:
        dist_fn = self.syms["ThunderGhost_DistToPlayer"] | 0x800000
        cases = [
            # (gx, gy, lx, ly, expected)
            (0x0450, 0x0460, 0x0450, 0x0460, 0x00),
            (0x0450, 0x0460, 0x0470, 0x0470, 0x30),
            (0x0400, 0x0400, 0x0520, 0x0400, 0xFF),  # >255px X delta clamps, never wraps
            (0x0400, 0x0400, 0x0400, 0x0580, 0xFF),  # >255px Y delta clamps, never wraps
        ]
        for gx, gy, lx, ly, exp in cases:
            fx = self.make_fx()
            fx.put16(0x0022, lx)
            fx.put16(0x0020, ly)
            fx.put(SPR_X + 2, gx & 0xFF)
            fx.put(SPR_XH + 2, (gx >> 8) & 0xFF)
            fx.put(SPR_Y + 2, gy & 0xFF)
            fx.put(SPR_YH + 2, (gy >> 8) & 0xFF)
            fx.run_jsr(dist_fn, x=2, mf=True, xf=True)
            self.assertEqual(fx.cpu.a & 0xFF, exp,
                             f"DistToPlayer({gx:#x},{gy:#x} vs {lx:#x},{ly:#x}) != {exp:#x}")

    def test_07_damage_from_player_fast_exit_and_p2_defer(self) -> None:
        fn = self.syms["ThunderGhost_CheckDamageFromPlayer"] | 0x800000
        # 1) Idle ($44 == $80), P2 inactive -> fast exit (< 250 mc), Carry clear, A = 0
        fx = self.make_fx()
        self._seed_actor(fx, 0, wx=0x0460, wy=0x0460)
        fx.put(0x7FF400, 0x00)
        fx.put(0x0044, 0x80)
        mc_idle = fx.run_jsr(fn, x=0, mf=True, xf=True)
        self.assertEqual(fx.cpu.a & 0xFF, 0)
        self.assertFalse(fx.cpu.c)
        self.assertLess(mc_idle, 400, f"Idle damage pre-guard too slow: {mc_idle} mc")

        # 2) Active swing ($44 == $00) but Link >64px away -> fast exit (< 550 mc)
        fx2 = self.make_fx()
        self._seed_actor(fx2, 0, wx=0x0460, wy=0x0460)
        fx2.put(0x7FF400, 0x00)
        fx2.put(0x0044, 0x00)
        fx2.put16(0x0022, 0x04F0)  # 144px away
        mc_far = fx2.run_jsr(fn, x=0, mf=True, xf=True)
        self.assertEqual(fx2.cpu.a & 0xFF, 0)
        self.assertFalse(fx2.cpu.c)
        self.assertLess(mc_far, 550, f"Far-swing damage pre-guard too slow: {mc_far} mc")

        # 3) P2 active ($7FF400 == $7C) -> must NOT short-circuit, defers to vanilla/P2 hook
        fx3 = self.make_fx()
        self._seed_actor(fx3, 0, wx=0x0460, wy=0x0460)
        fx3.put(0x7FF400, 0x7C)
        fx3.put(0x0044, 0x80)
        mc_p2 = fx3.run_jsr(fn, x=0, mf=True, xf=True)
        self.assertGreater(mc_p2, mc_idle, "P2 active must defer to Sprite_CheckDamageFromPlayer")

    def test_08_active_bolt_cap_alternates_multi_ghost_volleys(self) -> None:
        # While another ghost's bolts are still in flight (even 2 remaining), a second
        # charging ghost holds briefly instead of overlapping 2+3=5 concurrent bolts.
        fx = self.make_fx()
        fx.put16(0x0022, 0x0490)
        fx.put16(0x0020, 0x0480)
        self._seed_actor(fx, 0, wx=0x0450, wy=0x0460, action=2, frame=4, charge=1, timer_c=0x40)
        for slot in (13, 14):
            self._seed_actor(fx, slot, wx=0x0470, wy=0x0470, action=3, frame=6, nbr_oam=0x02)
        fx.put(0x001A, 0x01)
        fx.run_jsl(self.syms["Sprite_ThunderGhost_Long"], x=0, xf=True)
        live_bolts = sum(
            1 for s in range(16)
            if fx.ram[SPR_STATE + s] == 0x09 and fx.ram[SPR_TYPE + s] == 0xCD and fx.ram[SPR_ACTION + s] >= 3
        )
        self.assertEqual(live_bolts, 2, "Must not overlap a new 3-bolt fan onto live bolts")
        self.assertEqual(fx.ram[SPR_MISCD + 0], 0x18, "Deferred ghost must hold charge briefly ($18)")


if __name__ == "__main__":
    unittest.main()

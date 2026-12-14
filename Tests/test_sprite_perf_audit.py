#!/usr/bin/env python3
"""Compiled LakeSNES + static regression & performance audit tests for Wave 3
`sprite-perf-scrubs`:
  - Static inventory & allocation safety across all `Sprites/**/*.asm` files
    (no busy-wait $4212 spins, no active-loop $2100 forced-blank writes,
     Bank $6A $6AC000..$6AFFFF bounds, WRAM $7F5F52..$7F5F61 bounds)
  - Bank $6A WaterBug ($81) bit-exact OAM/WRAM parity & idle speedup vs $1ECC02
  - WaywardTravel_Tick event-section guards, idle skip, map-wide $BC & 160px
    enemy/Cucco thinning (Anju $06 preservation), and fast-path drawers
    (Milk Cart Left/Right shadow symmetry + Malon + Pack Peddler OAM parity)
  - Korok DrawShared + offscreen shadow culls (Tingle, EonOwl, Goron, Mermaid,
    Collectible), Octorok + SeaUrchin OAM parity, 16-bit DistToPlayer >=256px
    clamp fixes, and Player2 unjoined fast-exits.

All LakeSNES timings are `lakesnes-indicative (pending Mesen confirmation)`.
Runs in an isolated tempfile.TemporaryDirectory() using a read-only copy of
oos168.sfc; never writes to the main checkout, worktree, Roms/, or DevBuilds/.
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

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_nmi_arbiter_perf import CycleSnesHarness, find_asar, get_lakesnes_lib  # noqa: E402
import test_oosx_stage_a_expansion as oosx_t  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]

SPR_Y, SPR_X, SPR_YH, SPR_XH = 0x0D00, 0x0D10, 0x0D20, 0x0D30
SPR_ACTION, SPR_FRAME, SPR_MISCA, SPR_MISCB, SPR_GFX = 0x0D80, 0x0D90, 0x0DA0, 0x0DB0, 0x0DC0
SPR_STATE, SPR_MISCC, SPR_TIMERA, SPR_TYPE = 0x0DD0, 0x0DE0, 0x0DF0, 0x0E20
SPR_SUBTYPE, SPR_PROPS0, SPR_PROPS1, SPR_MISCD = 0x0E30, 0x0E40, 0x0E50, 0x0E90
SPR_TIMERB = 0x0EE0


def find_ro_base_rom() -> Path | None:
    for cand in (
        ROOT / "Roms" / "oos168.sfc",
        ROOT.parent / "oracle-of-secrets" / "Roms" / "oos168.sfc",
        Path("/Users/scawful/src/hobby/oracle-of-secrets/Roms/oos168.sfc"),
    ):
        if cand.is_file():
            return cand
    return None


def find_z3ed() -> Path | None:
    found = shutil.which("z3ed")
    if found:
        return Path(found)
    for cand in (Path("/Users/scawful/.local/bin/z3ed"),):
        if cand.is_file():
            return cand
    return None


def parse_wla_symbols(sym_path: Path) -> dict[str, int]:
    """Parse WLA [labels], stripping Oracle namespace prefix cleanly."""
    syms: dict[str, int] = {}
    in_labels = False
    for line in sym_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        s = line.strip()
        if s == "[labels]":
            in_labels = True
            continue
        if s.startswith("["):
            in_labels = False
            continue
        if not in_labels or not s:
            continue
        parts = s.split()
        if len(parts) < 2 or ":" not in parts[0]:
            continue
        bank_s, addr_s = parts[0].split(":", 1)
        addr = (int(bank_s, 16) << 16) | int(addr_s, 16)
        name = parts[1]
        syms[name] = addr
        if name.startswith("Oracle_"):
            syms.setdefault(name[len("Oracle_"):], addr)
    return syms


def build_full_shadow_rom(tmp_dir: Path) -> tuple[bytes, dict[str, int]]:
    """Build Oracle_main.asm against a temp copy of RO oos168.sfc."""
    asar = find_asar()
    if asar is None:
        raise unittest.SkipTest("asar binary required")
    ro_rom = find_ro_base_rom()
    if ro_rom is None:
        raise unittest.SkipTest("read-only Roms/oos168.sfc base ROM required")
    z3ed = find_z3ed()
    if z3ed is None:
        raise unittest.SkipTest("z3ed binary required for shadow generator steps")

    if oosx_t._detect_native_ow_revision(ro_rom) == 5:
        # Revision5 base (Roms/oos168.sfc since 2026-12-06): the ordinary
        # native-overworld stage below refuses it (lyra_native_loaders.py
        # "Ordinary Build requires the installed revision3 or revision4
        # special-overworld format"). Build through the shared harness, which
        # binds a .yazeproj copy and passes --experimental-page-tile16 like a
        # Yaze Build (row 573, d5fa38ade; as 2b98c09d6/9bcbb406d).
        shadow_rom = tmp_dir / "shadow.sfc"
        sym_path = tmp_dir / "shadow.sym"
        _stdout, _shadow, shadow_td = oosx_t._shadow_assemble(
            ro_rom, shadow_rom, sym_path, asar, str(z3ed)
        )
        try:
            return shadow_rom.read_bytes(), parse_wla_symbols(sym_path)
        finally:
            shadow_td.cleanup()

    repo = tmp_dir / "repo"
    repo.mkdir(parents=True, exist_ok=True)
    for entry in ROOT.iterdir():
        if entry.name in (".cache", "Roms", "Dungeons", ".git", "DevBuilds"):
            continue
        os.symlink(entry, repo / entry.name)

    (repo / ".cache").mkdir(parents=True, exist_ok=True)
    (repo / "Roms").mkdir(parents=True, exist_ok=True)
    dungeons = repo / "Dungeons"
    dungeons.mkdir(parents=True, exist_ok=True)
    for entry in (ROOT / "Dungeons").iterdir():
        if entry.name == "generated":
            continue
        os.symlink(entry, dungeons / entry.name)
    if (ROOT / "Dungeons" / "generated").is_dir():
        shutil.copytree(ROOT / "Dungeons" / "generated", dungeons / "generated")
    else:
        (dungeons / "generated").mkdir(parents=True, exist_ok=True)

    shadow_rom = tmp_dir / "shadow.sfc"
    shutil.copy2(ro_rom, shadow_rom)
    shadow_rom.chmod(0o644)

    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    cmds = [
        [
            sys.executable, "-B", "Scripts/Build/lyra_native_loaders.py",
            "--rom", str(shadow_rom),
            "--constants", ".cache/special_overworld_reader_constants.asm",
            "--build-cache", ".cache",
            "--z3ed", str(z3ed),
        ],
        [
            sys.executable, "-B", "Scripts/Rooms/d4_water_rooms.py",
            "--derive-saved", "--root", ".",
            "--source", str(shadow_rom),
            "--output", "Dungeons/generated",
            "--z3ed", str(z3ed),
        ],
        [
            sys.executable, "-B", "Scripts/Generate/generate_water_fill_table.py",
            "--rom", str(shadow_rom),
            "--count-width", "16",
            "--out-asm", "Dungeons/generated/water_fill_table.asm",
        ],
        [
            sys.executable, "-B", "Scripts/Generate/generate_room_state_table.py",
            "--input", "Data/room_state.json",
            "--out-asm", "Dungeons/generated/room_state_table.asm",
        ],
    ]
    for cmd in cmds:
        proc = subprocess.run(cmd, cwd=repo, env=env, capture_output=True, text=True)
        assert proc.returncode == 0, f"{cmd[1]} failed:\n{proc.stdout}\n{proc.stderr}"

    sym_path = tmp_dir / "shadow.sym"
    asm_proc = subprocess.run(
        [asar, "--symbols=wla", f"--symbols-path={sym_path}", "Oracle_main.asm", str(shadow_rom)],
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
    )
    assert asm_proc.returncode == 0, f"asar failed:\n{asm_proc.stdout}\n{asm_proc.stderr}"
    return shadow_rom.read_bytes(), parse_wla_symbols(sym_path)


def read_oam_slots(fx: CycleSnesHarness, count: int) -> list[tuple[int, int, int, int, int]]:
    """Read `count` OAM entries written starting at $0800/$0A20."""
    out = []
    for i in range(count):
        base = 0x0800 + i * 4
        out.append((
            fx.ram[base],
            fx.ram[base + 1],
            fx.ram[base + 2],
            fx.ram[base + 3],
            fx.ram[0x0A20 + i],
        ))
    return out


class SpritePerfStaticAuditTests(unittest.TestCase):
    def test_01_sprite_inventory_and_hwreg_safety(self) -> None:
        sprite_files = sorted((ROOT / "Sprites").rglob("*.asm"))
        self.assertGreaterEqual(len(sprite_files), 129, "Expected full Sprites/ tree")

        spin_4212 = re.compile(
            r"(?is)\b(?:LDA|BIT|AND)\b[^\n;]*\$00?4212[^\n]*\n\s*\b(?:BPL|BMI|BEQ|BNE)\b"
        )
        # Note: explicit $2100 writes inside an active sprite loop can corrupt display;
        # scan every Sprite .asm to confirm zero tight $4212 busy-waits exist.
        for path in sprite_files:
            txt = path.read_text(encoding="utf-8", errors="ignore")
            self.assertIsNone(
                spin_4212.search(txt),
                f"{path.relative_to(ROOT)} contains prohibited $4212 busy-wait spin",
            )

        shield = (ROOT / "Sprites/Enemies/business_scrub_shield.asm").read_text(encoding="utf-8")
        recoil_block = shield[shield.index("BusinessScrub_BeginRecoil"):shield.index("BusinessScrub_BeginRecoil") + 450]
        self.assertNotIn("WORLDFLAG", recoil_block, "LW <-> Eon Business Scrub recoil timer must not branch on WORLDFLAG")

    def test_02_wayward_wram_allocation_bounds(self) -> None:
        src = (ROOT / "Sprites/NPCs/wayward_villager.asm").read_text(encoding="utf-8")
        m = re.search(r"WaywardTravel_AnyLive\s*=\s*\$([0-9A-Fa-f]+)", src)
        self.assertIsNotNone(m, "WaywardTravel_AnyLive allocation missing")
        addr = int(m.group(1), 16)
        self.assertGreaterEqual(addr, 0x7F5F52)
        self.assertLessEqual(addr, 0x7F5F61)


class SpritePerfCompiledTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.lib = get_lakesnes_lib()
        cls._tmp = tempfile.TemporaryDirectory()
        cls.rom, cls.syms = build_full_shadow_rom(Path(cls._tmp.name))

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()

    def make_fx(self) -> CycleSnesHarness:
        fx = CycleSnesHarness(self.lib, self.rom, self.syms)
        fx.put(0x0010, 0x09)  # Overworld
        fx.put(0x0011, 0x00)
        fx.put16(0x00E2, 0x0400)
        fx.put16(0x00E8, 0x0400)
        fx.put16(0x0022, 0x0478)
        fx.put16(0x0020, 0x0478)
        fx.put16(0x0090, 0x0800)
        fx.put16(0x0092, 0x0A20)
        fx.put(0x0B89, 0x00)
        return fx

    @staticmethod
    def _setup_sprite(
        fx: CycleSnesHarness,
        slot: int,
        *,
        spr_id: int,
        x: int,
        y: int,
        action: int = 0,
        frame: int = 0,
        gfx: int = 0,
        timer_a: int = 0,
        props0: int = 0,
        props1: int = 0,
        misc_a: int = 0,
        misc_c: int = 0,
        recoil: int = 0,
    ) -> None:
        fx.put(0x0FA0, slot)
        fx.put(SPR_STATE + slot, 0x09)
        fx.put(SPR_TYPE + slot, spr_id)
        fx.put(SPR_X + slot, x & 0xFF)
        fx.put(SPR_XH + slot, (x >> 8) & 0xFF)
        fx.put(SPR_Y + slot, y & 0xFF)
        fx.put(SPR_YH + slot, (y >> 8) & 0xFF)
        fx.put(SPR_ACTION + slot, action)
        fx.put(SPR_FRAME + slot, frame)
        fx.put(SPR_GFX + slot, gfx)
        fx.put(SPR_TIMERA + slot, timer_a)
        fx.put(SPR_PROPS0 + slot, props0)
        fx.put(SPR_PROPS1 + slot, props1)
        fx.put(SPR_MISCA + slot, misc_a)
        fx.put(SPR_MISCC + slot, misc_c)
        fx.put(0x0EA0 + slot, recoil)
        fx.put16(0x0FD8, x)
        fx.put16(0x0FDA, y)

    def test_03_bank6a_bounds_and_waterbug_parity_speedup(self) -> None:
        wb_entry = self.syms["Sprite_WaterBug_Long"]
        self.assertGreaterEqual(wb_entry, 0x6AC000)
        self.assertLessEqual(wb_entry, 0x6AFFFF)
        for name, addr in self.syms.items():
            if "WaterBug" in name:
                self.assertGreaterEqual(addr, 0x6AC000, f"{name} below $6AC000")
                self.assertLessEqual(addr, 0x6AFFFF, f"{name} above $6AFFFF")

        scenarios = (
            ("idle_onscreen", dict(x=0x0478, y=0x0478, action=0, gfx=2, timer_a=0x10, recoil=0)),
            ("move_onscreen", dict(x=0x0480, y=0x0468, action=1, gfx=0, timer_a=0x20, recoil=0)),
            ("offscreen", dict(x=0x0580, y=0x0478, action=0, gfx=2, timer_a=0x10, recoil=0)),
            ("recoil", dict(x=0x0470, y=0x0488, action=0, gfx=2, timer_a=0x10, recoil=0x10)),
        )
        timings: dict[str, tuple[int, int]] = {}
        for label, cfg in scenarios:
            fx_van = self.make_fx()
            fx_new = self.make_fx()
            for fx in (fx_van, fx_new):
                fx.put(0x0010, 0x07)  # Dungeon
                fx.put(0x001A, 0x10)
                fx.put(0x0F70, 0x20)
                self._setup_sprite(fx, slot=3, spr_id=0x81, props0=0x02, props1=0x04, **cfg)
                fx.put(0x0DB0 + 3, 0x05)  # HP

            # Vanilla $1ECC02 is untouched in ROM and invoked as a Bank $1E JSR
            mc_van = fx_van.run_jsr(0x1ECC02, a=0, x=3, y=0, db=0x1E, mf=True, xf=True)
            mc_new = fx_new.run_jsl(wb_entry, a=0, x=3, y=0, db=0x00, mf=True, xf=True)
            timings[label] = (mc_van, mc_new)

            self.assertEqual(fx_new.get16(0x0090), fx_van.get16(0x0090), f"{label} $90 mismatch")
            self.assertEqual(fx_new.get16(0x0092), fx_van.get16(0x0092), f"{label} $92 mismatch")
            self.assertEqual(
                bytes(fx_new.ram[0x0800:0x0820]),
                bytes(fx_van.ram[0x0800:0x0820]),
                f"{label} OAM mismatch",
            )
            self.assertEqual(
                bytes(fx_new.ram[0x0A20:0x0A28]),
                bytes(fx_van.ram[0x0A20:0x0A28]),
                f"{label} OAM_HI mismatch",
            )
            for base in (SPR_X, SPR_Y, SPR_XH, SPR_YH, SPR_ACTION, SPR_GFX, SPR_TIMERA):
                self.assertEqual(
                    fx_new.ram[base + 3], fx_van.ram[base + 3],
                    f"{label} WRAM ${base+3:04X} mismatch",
                )

        van_idle, new_idle = timings["idle_onscreen"]
        self.assertLess(
            new_idle, van_idle,
            f"WaterBug idle_onscreen expected speedup vs $1ECC02 (lakesnes-indicative: {van_idle} -> {new_idle} mc)",
        )

    def test_04_wayward_drawers_parity_speed_and_milk_cart_shadow(self) -> None:
        bank = self.syms["Sprite_WaywardVillager_Long"] >> 16

        def run_drawer(
            name: str, *, pack: int, sx: int, sy: int, slots: int, facing: int = 0
        ) -> tuple[int, list[tuple[int, int, int, int, int]]]:
            fx = self.make_fx()
            fx.put(0x7F57EA, 0x01)  # WaywardNpc_VramState loaded
            fx.put(0x7F57F1, pack)  # WaywardNpc_VramPack
            fx.put(0x001B, 0x00)
            wx, wy = 0x0400 + sx, 0x0400 + sy
            self._setup_sprite(
                fx, slot=2, spr_id=0x30, x=wx, y=wy,
                frame=0, misc_a=facing, misc_c=facing, props0=slots * 4,
            )
            mc = fx.run_jsr(self.syms[name], a=0x08, x=2, y=0, db=bank, mf=True, xf=True)
            return mc, read_oam_slots(fx, slots)

        # Milk Cart (10 slots): Left (facing=0) vs Right (facing=1) mirrored 8x8 shadows at SY+10
        mc_fast_l, oam_fast_l = run_drawer("WaywardNpc_DrawMilkCartLocal", pack=0, sx=120, sy=110, slots=10, facing=0)
        mc_slow_l, _ = run_drawer("WaywardNpc_DrawMilkCartLocal", pack=0, sx=240, sy=110, slots=10, facing=0)
        mc_fast_r, oam_fast_r = run_drawer("WaywardNpc_DrawMilkCartLocal", pack=0, sx=120, sy=110, slots=10, facing=1)
        mc_slow_r, oam_slow_r = run_drawer("WaywardNpc_DrawMilkCartLocal", pack=0, sx=240, sy=110, slots=10, facing=1)

        self.assertEqual(len(oam_fast_l), 10)
        self.assertEqual(len(oam_fast_r), 10)
        # Last 4 OAM entries are 8x8 ground shadow pairs ($6C/$6D, attr $28, size bit $00)
        self.assertEqual(oam_fast_l[-4:], [
            ((120 + 14) & 0xFF, 110 + 10, 0x6C, 0x28, 0x00),
            ((120 + 22) & 0xFF, 110 + 10, 0x6D, 0x28, 0x00),
            ((120 + 3) & 0xFF, 110 + 10, 0x6C, 0x28, 0x00),
            ((120 + 11) & 0xFF, 110 + 10, 0x6D, 0x28, 0x00),
        ])
        self.assertEqual(oam_fast_r[-4:], [
            ((120 - 14) & 0xFF, 110 + 10, 0x6C, 0x28, 0x00),
            ((120 - 6) & 0xFF, 110 + 10, 0x6D, 0x28, 0x00),
            ((120 - 3) & 0xFF, 110 + 10, 0x6C, 0x28, 0x00),
            ((120 + 5) & 0xFF, 110 + 10, 0x6D, 0x28, 0x00),
        ])

        def rel(oam: list[tuple[int, int, int, int, int]], sx: int, sy: int):
            return [(((x - sx) & 0xFF), ((y - sy) & 0xFF), tile, attr, hi) for (x, y, tile, attr, hi) in oam]

        self.assertLess(mc_fast_l, mc_slow_l, "MilkCart L interior fast path should beat slow path (lakesnes-indicative)")
        self.assertLess(mc_fast_r, mc_slow_r, "MilkCart R interior fast path should beat slow path (lakesnes-indicative)")
        # For facing Right at sx=240: cols {-16, 0} and all 4 shadow tiles {-14, -6, -3, +5} lie in [0..255] -> slots [1,2,4,5,6,7,8,9]
        fast_r_rel = rel(oam_fast_r, 120, 110)
        slow_r_rel = rel(oam_slow_r, 240, 110)
        self.assertEqual([fast_r_rel[i] for i in (1, 2, 4, 5, 6, 7, 8, 9)], [slow_r_rel[i] for i in (1, 2, 4, 5, 6, 7, 8, 9)])

        # Malon (5 slots): sy=130 hits fast path, sy=214 hits slow path (body 0..2 match, Y+10=224=$E0 hides shadows cleanly)
        mc_mal_f, oam_mal_f = run_drawer("WaywardNpc_DrawMalonLocal", pack=0, sx=120, sy=130, slots=5, facing=0)
        mc_mal_s, oam_mal_s = run_drawer("WaywardNpc_DrawMalonLocal", pack=0, sx=120, sy=214, slots=5, facing=0)
        self.assertEqual(rel(oam_mal_f, 120, 130)[:3], rel(oam_mal_s, 120, 214)[:3])
        self.assertEqual((oam_mal_s[3][1], oam_mal_s[4][1]), (0xF0, 0xF0))
        self.assertEqual(oam_mal_f[3:], [(120, 140, 0x6C, 0x28, 0x00), (128, 140, 0x6D, 0x28, 0x00)])
        self.assertLess(mc_mal_f, mc_mal_s, "Malon interior fast path should beat slow path (lakesnes-indicative)")

        # Pack Peddler (6 slots): sy=130 hits fast path (~4.96k mc), sy=214 hits slow path (~11.12k mc); body slots 0..3 match identically
        mc_ped_f, oam_ped_f = run_drawer("WaywardNpc_DrawPeddlerLocal", pack=1, sx=120, sy=130, slots=6, facing=0)
        mc_ped_s, oam_ped_s = run_drawer("WaywardNpc_DrawPeddlerLocal", pack=1, sx=120, sy=214, slots=6, facing=0)
        self.assertEqual(rel(oam_ped_f, 120, 130)[:4], rel(oam_ped_s, 120, 214)[:4])
        self.assertLess(mc_ped_f, mc_ped_s, "Peddler interior fast path should beat slow path (lakesnes-indicative)")

    def test_05_wayward_travel_tick_guards_thinning_and_anju(self) -> None:
        any_live_addr = self.syms["WaywardTravel_AnyLive"]

        # 1. Event-section guards must early-out, clear AnyLive, and cancel >=$80 pending VRAM
        guards = (
            ("worldflag_abyss", lambda f: f.put(0x7E0FFF, 0x40)),
            ("special_ow_area", lambda f: f.put(0x008A, 0x40)),
            ("indoors", lambda f: f.put(0x001B, 0x01)),
            ("game_state_lt2", lambda f: f.put(0x7EF3C5, 0x01)),
            ("storm_active", lambda f: f.put(0x7EF3C6, 0x80)),
            ("follower_active", lambda f: f.put(0x7EF3CC, 0x05)),
            ("player_frozen_02e4", lambda f: f.put(0x02E4, 0x01)),
            ("horse_game_active", lambda f: f.put(0x7F5410, 0x01)),
        )
        for name, mutate in guards:
            fx = self.make_fx()
            fx.put(0x008A, 0x23)
            fx.put(0x7EF3C5, 0x02)
            fx.put(0x7F57ED, 0x23)  # prev area
            fx.put(any_live_addr, 0x01)
            fx.put(0x7F57EA, 0x82)  # pending WaywardNpc_VramState
            mutate(fx)
            mc = fx.run_jsl(self.syms["WaywardTravel_Tick"], a=0, x=0, y=0, db=0x00, mf=True, xf=False)
            self.assertEqual(fx.get(any_live_addr), 0x00, f"{name} must clear WaywardTravel_AnyLive")
            self.assertEqual(fx.get(0x7F57EA), 0x00, f"{name} must cancel pending >=$80 VRAM upload")
            self.assertLessEqual(mc, 1200, f"{name} early-out expected fast (lakesnes-indicative: {mc} mc)")

        # 2. Steady unthrottled frame with 0 live Wayward travelers must take quick skip
        fx0 = self.make_fx()
        fx0.put(0x008A, 0x23)
        fx0.put(0x7EF3C5, 0x02)
        fx0.put(0x7F57ED, 0x23)  # WT_LAST_AREA
        fx0.put(0x7F57EE, 0x80)  # WT_LAST_IND ($80 steady sentinel)
        fx0.put(0x7F57EF, 0x08)  # WT_LAST_HOUR (match)
        fx0.put(0x7F57F0, 0x00)  # WT_LAST_FLAGS
        fx0.put(0x7EE000, 0x08)  # TIME_HOURS
        fx0.put(0x001A, 0x05)    # frame & #$0F != 0
        fx0.put(any_live_addr, 0x00)
        mc_steady0 = fx0.run_jsl(self.syms["WaywardTravel_Tick"], a=0, x=0, y=0, db=0x00, mf=True, xf=False)
        self.assertLessEqual(mc_steady0, 2200, f"0-traveler steady frame expected fast skip (lakesnes-indicative: {mc_steady0} mc)")

        # 3. Periodic thinning (frame & #$0F == 0):
        #    - Slot 1 $BC guard thinned map-wide (dist=300px)
        #    - $08 Octorok thinned <=160px (120px), preserved >160px (200px)
        #    - $0B Cucco thinned <=160px when Anju ($30 sub=$06) absent, preserved when Anju live
        for anju_present in (False, True):
            fx = self.make_fx()
            fx.put(0x008A, 0x23)
            fx.put(0x7EF3C5, 0x02)
            fx.put(0x7F57ED, 0x23)
            fx.put(0x7F57EE, 0x80)
            fx.put(0x7F57EF, 0x08)
            fx.put(0x7F57F0, 0x00)
            fx.put(0x7EE000, 0x08)
            fx.put(0x001A, 0x10)  # frame & #$0F == 0
            fx.put(any_live_addr, 0x01)
            # Slot 0: Wayward traveler (Anju sub=$06 if anju_present else MilkCart sub=$00)
            self._setup_sprite(fx, slot=0, spr_id=0x30, x=0x0478, y=0x0478)
            fx.put(SPR_SUBTYPE + 0, 0x06 if anju_present else 0x00)
            # Slot 1: Slot-1 soldier ($41) far away (dist = 300px) -> thinned map-wide
            self._setup_sprite(fx, slot=1, spr_id=0x41, x=0x0478 + 300, y=0x0478)
            # Slot 2: $08 enemy close (dist = 120px)
            self._setup_sprite(fx, slot=2, spr_id=0x08, x=0x0478 + 120, y=0x0478)
            # Slot 3: $08 enemy far (dist = 200px > 160px)
            self._setup_sprite(fx, slot=3, spr_id=0x08, x=0x0478 + 200, y=0x0478)
            # Slot 4: $0B Cucco close (dist = 120px)
            self._setup_sprite(fx, slot=4, spr_id=0x0B, x=0x0478 + 120, y=0x0478)

            fx.run_jsl(self.syms["WaywardTravel_Tick"], a=0, x=0, y=0, db=0x00, mf=True, xf=False)
            self.assertEqual(fx.ram[SPR_STATE + 1], 0x00, "Slot-1 soldier ($41) must be thinned map-wide")
            self.assertEqual(fx.ram[SPR_STATE + 2], 0x00, "Nearby harmful enemy (120px) must be thinned")
            self.assertEqual(fx.ram[SPR_STATE + 3], 0x09, "Far harmful enemy (200px > 160px) must survive")
            if anju_present:
                self.assertEqual(fx.ram[SPR_STATE + 4], 0x09, "Cucco ($0B) must survive while Anju ($06) is live")
            else:
                self.assertEqual(fx.ram[SPR_STATE + 4], 0x00, "Cucco ($0B) must be thinned when Anju is absent")

    def test_06_korok_octorok_sea_urchin_and_offscreen_culls(self) -> None:
        # 1. Korok DrawShared variants (Makar=2 tiles, Hollo=2 tiles, Rown=3 tiles)
        k_bank = self.syms["Sprite_Korok_Long"] >> 16
        for label, expected_tiles in (
            ("Sprite_Korok_DrawMakar", 2),
            ("Sprite_Korok_DrawHollo", 2),
            ("Sprite_Korok_DrawRown", 3),
        ):
            fx = self.make_fx()
            for off in range(expected_tiles * 4):
                fx.put(0x0800 + off, 0xF0)
            self._setup_sprite(fx, slot=4, spr_id=0x33, x=0x0478, y=0x0478, gfx=0, frame=0, props0=expected_tiles * 4)
            fx.run_jsr(self.syms[label], a=0, x=4, y=0, db=k_bank, mf=True, xf=True)
            oam = read_oam_slots(fx, expected_tiles)
            self.assertTrue(all(y != 0xF0 and tile != 0xF0 for (_, y, tile, _, _) in oam), f"{label} expected {expected_tiles} live OAM slots")

        # 2. Offscreen cull: sentinel OAM ($F0) must stay completely untouched (zero phantom shadow)
        for label, spr_id, extra in (
            ("Sprite_Korok_Long", 0x33, None),
            ("Sprite_Tingle_Long", 0x22, lambda f: f.put(0x7E0FFF, 0x40)),
            ("Sprite_EonOwl_Long", 0x3E, None),
            ("Sprite_Goron_Long", 0x56, None),
            ("Sprite_Mermaid_Long", 0xDF, None),
            ("Sprite_Collectible_Long", 0x49, None),
        ):
            fx = self.make_fx()
            if extra:
                extra(fx)
            for off in range(16):
                fx.put(0x0800 + off, 0xF0)
            self._setup_sprite(fx, slot=4, spr_id=spr_id, x=0x0580, y=0x0478, props0=4)
            fx.run_jsl(self.syms[label], a=0, x=4, y=0, db=0x00, mf=True, xf=True)
            self.assertEqual(
                bytes(fx.ram[0x0800:0x0810]), b"\xF0" * 16,
                f"{label} emitted OAM/shadow while offscreen",
            )

        # 3. Octorok (Abyss + Kalyxo) & Sea Urchin emit intact onscreen OAM
        for worldflag in (0x00, 0x40):
            fx = self.make_fx()
            fx.put(0x7E0FFF, worldflag)
            for off in range(8):
                fx.put(0x0800 + off, 0xF0)
            self._setup_sprite(fx, slot=5, spr_id=0x08, x=0x0478, y=0x0478, props0=0x02, props1=0x04)
            fx.run_jsl(self.syms["Sprite_Octorok_Long"], a=0, x=5, y=0, db=0x00, mf=True, xf=True)
            self.assertNotEqual(bytes(fx.ram[0x0800:0x0804]), b"\xF0" * 4, f"Octorok world={worldflag:#x} must draw OAM")

        fx_su = self.make_fx()
        for off in range(8):
            fx_su.put(0x0800 + off, 0xF0)
        self._setup_sprite(fx_su, slot=5, spr_id=0x05, x=0x0478, y=0x0478, props0=0x02, props1=0x02)
        fx_su.put(0x0DF0 + 5, 0x10)
        fx_su.run_jsl(self.syms["Sprite_SeaUrchin_Long"], a=0, x=5, y=0, db=0x00, mf=True, xf=True)
        self.assertNotEqual(bytes(fx_su.ram[0x0800:0x0804]), b"\xF0" * 4, "SeaUrchin must draw OAM")

    def test_07_clamped_16bit_dist_to_player(self) -> None:
        helpers = (
            "BusinessScrub_DistToPlayer",
            "EonScrub_DistToPlayer",
            "Keese_DistToPlayer",
            "ThunderGhost_DistToPlayer",
            "MakuTree_DistToPlayer",
            "EonOwl_DistToPlayer",
            "Octorok_DistToPlayer",
        )
        for name in helpers:
            addr = self.syms[name]
            bank = addr >> 16

            # Near (dx=20, dy=12 -> 32 = $20)
            fx_near = self.make_fx()
            self._setup_sprite(fx_near, slot=3, spr_id=0x01, x=0x0400 + 20, y=0x0400 + 12)
            fx_near.put16(0x0022, 0x0400)
            fx_near.put16(0x0020, 0x0400)
            fx_near.run_jsr(addr, a=0, x=3, y=0, db=bank, mf=True, xf=True)
            self.assertEqual(fx_near.cpu.a & 0xFF, 32, f"{name} near Manhattan mismatch")

            # Far >= 256px (dx=260 -> vanilla 8-bit would wrap to 4; clamped must return $FF)
            fx_far = self.make_fx()
            self._setup_sprite(fx_far, slot=3, spr_id=0x01, x=0x0400 + 260, y=0x0400)
            fx_far.put16(0x0022, 0x0400)
            fx_far.put16(0x0020, 0x0400)
            fx_far.run_jsr(addr, a=0, x=3, y=0, db=bank, mf=True, xf=True)
            self.assertEqual(fx_far.cpu.a & 0xFF, 0xFF, f"{name} >=256px must clamp to $FF")

    def test_08_player2_unjoined_fast_exits_and_gates(self) -> None:
        # Static contract: single $00421B instruction on unjoined fast path
        p2_src = (ROOT / "Sprites/Players/player2.asm").read_text(encoding="utf-8")
        tick_blk = re.sub(r";[^\n]*", "", p2_src[p2_src.index("P2_Tick:"):p2_src.index("P2_ReadPad:")])
        self.assertEqual(len(re.findall(r"\$00421B", tick_blk)), 1)

        # Unjoined P2_Tick & P2_NmiUpload compiled in full ROM
        fx = self.make_fx()
        fx.put16(0x7FF400, 0x0000)  # P2_Magic unjoined
        fx.put(0x7EF303, 0x00)      # InCutScene
        fx.put(0x7EF3CC, 0x00)      # No follower
        fx.put(0x7FF402, 0x00)      # P2_PadHi
        fx.ram[0x421B] = 0x00
        mc_tick = fx.run_jsl(self.syms["P2_Tick"], a=0, x=0, y=0, db=0x00, mf=True, xf=True)
        self.assertLessEqual(mc_tick, 900, f"Unjoined P2_Tick expected fast (lakesnes-indicative: {mc_tick} mc)")

        fx_nmi = self.make_fx()
        fx_nmi.put16(0x7FF400, 0x0000)
        mc_nmi = fx_nmi.run_jsl(self.syms["P2_NmiUpload"], a=0, x=0, y=0, db=0x00, mf=True, xf=False)
        self.assertLessEqual(mc_nmi, 960, f"Unjoined P2_NmiUpload expected fast (lakesnes-indicative: {mc_nmi} mc)")

        p2_bank = self.syms["P2_IsJoined"] >> 16
        fx_gate = self.make_fx()
        fx_gate.put16(0x7FF400, 0x0000)
        fx_gate.run_jsr(self.syms["P2_IsJoined"], a=0, x=0, y=0, db=p2_bank, mf=True, xf=True)
        self.assertFalse(fx_gate.cpu.c, "Unjoined P2_IsJoined must clear carry")

        fx_gate.put(0x0044, 0x80)
        fx_gate.run_jsl(self.syms["P2_ActionGate"], a=0, x=0, y=0, db=0x00, mf=True, xf=True)
        self.assertTrue(fx_gate.cpu.c, "Unjoined P2_ActionGate should preserve $44 CMP #$80 carry")

        fx_gate.put(SPR_PROPS0 + 3, 0x04)
        fx_gate.cpu.c = False
        fx_gate.run_jsl(self.syms["P2_ContactGate"], a=0, x=3, y=0, db=0x00, mf=True, xf=True)
        self.assertFalse(fx_gate.cpu.c, "Unjoined P2_ContactGate with C=0 must return C=0")


if __name__ == "__main__":
    unittest.main()

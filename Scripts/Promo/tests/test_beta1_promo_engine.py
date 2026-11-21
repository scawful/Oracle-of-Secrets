#!/usr/bin/env python3
"""Comprehensive offline verification for Beta 1 promo & combat capture engine.

Uses a deterministic stateful MockMesenBridge (zero Mesen launch, zero
/tmp/oos-heavy.lock/ acquisition) covering:
  - Safety guardrails (oos-rc-play, live .yazeproj/Roms/DevBuilds write refusal)
  - CombatDirector enemy targeting, sword combos, shield blocks, spin attacks,
    Start-menu Bombs/Arrows, bounded tactical evades, and anti-roll-spam checks
  - KORL Harbor Departure (Frame-1 moored boat -> dry walk -> A board -> sail)
  - Epona Ranch Ride & Jump (spur gallop -> fence jump Z arc -> x < 512 cam)
  - Wayward Villagers (Malon & Milk Cart on OW $23; disabled $02/$04 refused)
  - Deku flight held strictly for Beta 2
  - Pure-PIL black overscan border crop utility & CLI --list/--check/--plan modes
"""
from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest

from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from Scripts.Promo.beta1_recipes import (  # noqa: E402
    BETA1_RECIPES,
    HELD_RECIPES,
    OW30_ORIGIN_Y,
    WAYWARD_SPRITE_TYPE,
    WAYWARD_SUB_MALON_MARKET,
    WAYWARD_SUB_MILK_CART,
    get_recipe,
    run_recipe,
)
from Scripts.Promo.combat_director import (  # noqa: E402
    ANCILLA_ARROW,
    ANCILLA_BOMB,
    ANCILLA_SPIN_SPARK,
    CombatDirector,
    CombatMetrics,
    ITEM_BOMBS,
    ITEM_BOW_ARROWS,
)
from Scripts.Promo.engine import (  # noqa: E402
    PromoDriver,
    PromoExecutionError,
    PromoGuardrailError,
    Sram,
    Wram,
    detect_black_margins_image,
    trim_black_borders_png,
    validate_isolated_output_path,
    validate_socket_target,
)
from Scripts.Promo import run_beta1_promo  # noqa: E402


class MockMesenBridge:
    """Stateful WRAM/controller/sprite/ancilla physics simulator for offline tests."""

    MENU_ITEMS = [0x01, 0x02, 0x03, 0x04, 0x1C, 0x06, 0x07]

    def __init__(self) -> None:
        self.mem: dict[int, int] = {}
        self.frame_count = 60
        self.held_buttons: set[str] = set()
        self.prev_buttons: set[str] = set()
        self.recorded_commands: list[tuple[str, dict]] = []
        self._menu_idx = 0
        self._bomb_timer = 0
        self._arrow_timer = 0
        self._jump_step = 0

        # Default playable state
        self.w8(Wram.MODULE, 0x09)
        self.w8(Wram.SUBMODULE, 0x00)
        self.w8(Wram.BRIGHTNESS, 0x0F)
        self.w8(Wram.Y_ITEM, self.MENU_ITEMS[0])
        self.w8(Wram.LINK_GFX, 0x10)
        self.w8(Sram.HP, 80)
        self.w8(Sram.MAX_HP, 80)

    def r8(self, addr: int) -> int:
        return self.mem.get(addr, 0) & 0xFF

    def r16(self, addr: int) -> int:
        return self.r8(addr) | (self.r8(addr + 1) << 8)

    def w8(self, addr: int, val: int) -> None:
        self.mem[addr] = val & 0xFF

    def w16(self, addr: int, val: int) -> None:
        self.mem[addr] = val & 0xFF
        self.mem[addr + 1] = (val >> 8) & 0xFF

    # Protocol methods matching MesenBridge
    def get_state(self) -> dict:
        return {"success": True, "data": {"paused": True, "fps": 60.0}}

    def get_rom_info(self) -> dict:
        return {"frameCount": self.frame_count}

    def read_memory(self, address: int, memtype: str | None = None) -> int:
        return self.r8(address)

    def read_memory16(self, address: int, memtype: str | None = None) -> int:
        return self.r16(address)

    def read_block(self, address: int, length: int, memtype: str | None = None) -> bytes:
        return bytes(self.r8(address + i) for i in range(length))

    def write_memory(self, address: int, value: int, memtype: str | None = None) -> bool:
        self.w8(address, value)
        return True

    def write_memory16(self, address: int, value: int, memtype: str | None = None) -> bool:
        self.w16(address, value)
        return True

    def screenshot(self) -> bytes | None:
        return None

    def send_command(self, cmd: str, params: dict | None = None, **kwargs) -> dict:
        params = dict(params or {})
        self.recorded_commands.append((cmd, params))
        if cmd == "INPUT":
            raw = params.get("buttons", "")
            self.held_buttons = {b.strip() for b in raw.split(",") if b.strip()}
            return {"success": True}
        if cmd == "FRAME":
            n = int(params.get("count", 1))
            for _ in range(n):
                self._tick_frame()
            return {"success": True}
        if cmd in ("AVI_RECORD", "AVI_STOP"):
            return {"success": True}
        return {"success": True}

    def _spawn_sprite(self, slot: int, stype: int, x: int, y: int, hp: int = 8, subtype: int = 0) -> None:
        self.w8(Wram.SPR_STATE + slot, 9)
        self.w8(Wram.SPR_TYPE + slot, stype)
        self.w8(Wram.SPR_SUBTYPE + slot, subtype)
        self.w8(Wram.SPR_HP + slot, hp)
        self.w8(Wram.SPR_X_LO + slot, x & 0xFF)
        self.w8(Wram.SPR_X_HI + slot, (x >> 8) & 0xFF)
        self.w8(Wram.SPR_Y_LO + slot, y & 0xFF)
        self.w8(Wram.SPR_Y_HI + slot, (y >> 8) & 0xFF)

    def _populate_area_actors(self, area: int) -> None:
        # Clear slots first
        for s in range(16):
            self.w8(Wram.SPR_STATE + s, 0)
        if area == 0x0B:  # Castle Courtyard guards + harmless chicken + projectile
            self._spawn_sprite(0, 0x43, 1968, 1140, hp=6)  # RedSpearSoldier north
            self._spawn_sprite(1, 0x41, 2008, 1172, hp=6)  # BlueSoldier east
            self._spawn_sprite(2, 0x82, 1952, 1152, hp=1)  # Incoming rock projectile
            self._spawn_sprite(3, 0x0B, 1900, 1200, hp=1)  # Non-combat Chicken
        elif area == 0x23 and (self.r8(Sram.SIDEQUEST2) & 0x01) and 10 <= self.r8(Wram.TIME_HOURS) <= 16:
            # Wayward Plaza: Milk Cart ($00) & Malon ($01) only (no $02/$04)
            self._spawn_sprite(0, WAYWARD_SPRITE_TYPE, 0x06F0, 0x0930, hp=1, subtype=WAYWARD_SUB_MILK_CART)
            self._spawn_sprite(1, WAYWARD_SPRITE_TYPE, 0x0720, 0x0930, hp=1, subtype=WAYWARD_SUB_MALON_MARKET)

    def _tick_frame(self) -> None:
        self.frame_count += 1
        fresh = self.held_buttons - self.prev_buttons
        mod = self.r8(Wram.MODULE)
        area = self.r8(Wram.OVERWORLD_AREA)

        # Overworld area reload ($08 -> $09)
        if mod == 0x08:
            self.w8(Wram.MODULE, 0x09)
            self.w8(Wram.SUBMODULE, 0)
            self.w8(Wram.BRIGHTNESS, 0x0F)
            self.w8(Wram.LINK_STATE, 0)
            self._populate_area_actors(area)

        # Start menu pause / item cycling ($0E / $04)
        if mod == 0x0E:
            if "Start" in fresh or "B" in fresh:
                self.w8(Wram.MODULE, 0x09)
                self.w8(Wram.MENU_PAGE, 0)
            elif "Right" in fresh:
                self._menu_idx = (self._menu_idx + 1) % len(self.MENU_ITEMS)
                self.w8(Wram.Y_ITEM, self.MENU_ITEMS[self._menu_idx])
            self.prev_buttons = set(self.held_buttons)
            return

        if "Start" in fresh:
            self.w8(Wram.MODULE, 0x0E)
            self.w8(Wram.MENU_PAGE, 4)
            self.prev_buttons = set(self.held_buttons)
            return

        # KORL dock clear NMI simulation on OW $30 when anchored & unmounted
        if area == 0x30 and self.r8(Wram.KORL_HAS_ANCHOR) == 1 and self.r8(Wram.KORL_MOUNTED) == 0:
            dc = min(0xFF, self.r8(Wram.KORL_DOCK_CLEAR) + 1)
            self.w8(Wram.KORL_DOCK_CLEAR, dc)
            if dc >= 2:
                self.w8(Wram.KORL_DOCK_STATE, 0xA2)

        lx, ly = self.r16(Wram.LINK_X), self.r16(Wram.LINK_Y)

        # Mask toggle via R (Epona mount on OW $00)
        if "R" in fresh and self.r8(Sram.BOUND_MASK) == 5:
            self.w8(Wram.CURRENT_MASK, 0 if self.r8(Wram.CURRENT_MASK) == 9 else 9)

        # KORL A-press board check within +/-28 px of anchor
        if (
            "A" in fresh
            and area == 0x30
            and self.r8(Wram.KORL_HAS_ANCHOR) == 1
            and self.r8(Wram.KORL_MOUNTED) == 0
        ):
            ax, ay = self.r16(Wram.KORL_ANCHOR_X), self.r16(Wram.KORL_ANCHOR_Y)
            if abs(lx - ax) <= 28 and abs(ly - ay) <= 28:
                lx, ly = ax, ay
                self.w8(Wram.KORL_MOUNTED, 1)
                self.w8(Wram.LINK_STATE, 4)
                self.w8(Wram.LINK_DIR, self.r8(Wram.KORL_ANCHOR_DIR))

        # KORL sail boost flag
        if self.r8(Wram.KORL_MOUNTED) == 1:
            self.w8(Wram.KORL_SAIL_ACTIVE, 1 if "A" in self.held_buttons else 0)
            speed = 3 if "A" in self.held_buttons else 2
        elif self.r8(Wram.CURRENT_MASK) == 9:
            speed = 3
        else:
            speed = 2

        # Movement
        moved = False
        if "Left" in self.held_buttons:
            lx -= speed
            self.w8(Wram.LINK_DIR, 4)
            moved = True
        elif "Right" in self.held_buttons:
            lx += speed
            self.w8(Wram.LINK_DIR, 6)
            moved = True
        if "Up" in self.held_buttons:
            ly -= speed
            if not ("Left" in self.held_buttons or "Right" in self.held_buttons):
                self.w8(Wram.LINK_DIR, 0)
            moved = True
        elif "Down" in self.held_buttons:
            ly += speed
            if not ("Left" in self.held_buttons or "Right" in self.held_buttons):
                self.w8(Wram.LINK_DIR, 2)
            moved = True

        # OW $30 water edge at tx=13.5 -> x >= 216 triggers wet state if walking unmounted
        if area == 0x30 and self.r8(Wram.KORL_MOUNTED) == 0 and lx >= 216:
            self.w8(Wram.LINK_STATE, 4)

        # OW $00 Epona south fence vault across ty=43 (y ~ 688)
        if area == 0x00 and self.r8(Wram.CURRENT_MASK) == 9:
            if self._jump_step == 0 and 678 <= ly <= 696 and "Down" in self.held_buttons:
                self._jump_step = 1
                self.w8(Wram.HORSE_STATE, 1)
            if self._jump_step > 0:
                arc = [3, 6, 9, 12, 15, 14, 11, 7, 3, 0]
                if self._jump_step <= len(arc):
                    self.w8(Wram.HORSE_JUMP_Z, arc[self._jump_step - 1])
                    ly += 2
                    self._jump_step += 1
                else:
                    self._jump_step = 0
                    self.w8(Wram.HORSE_STATE, 0)
                    self.w8(Wram.HORSE_JUMP_Z, 0)

        self.w16(Wram.LINK_X, lx)
        self.w16(Wram.LINK_Y, ly)
        # Centered BG1H / BG1V camera
        self.w16(Wram.BG1H, max(0, lx - 120))
        self.w16(Wram.BG1V, max(0, ly - 104))

        # Sword / Spin charge mechanics
        if "B" in self.held_buttons:
            if "B" in fresh:
                self.w8(Wram.SWORD_STATE, 1)
                self._damage_nearby_enemy(lx, ly, radius=38, dmg=2)
            else:
                self.w8(Wram.SWORD_STATE, 0)
            st = min(0x40, self.r8(Wram.SPINTIME) + 1)
            self.w8(Wram.SPINTIME, st)
            if st >= 0x30:
                self.w8(Wram.ANCILLA_KIND + 0, ANCILLA_SPIN_SPARK)
        else:
            if self.r8(Wram.SPINTIME) >= 0x30:
                self._damage_nearby_enemy(lx, ly, radius=52, dmg=4)
            self.w8(Wram.SPINTIME, 0)
            self.w8(Wram.SWORD_STATE, 0)
            if self.r8(Wram.ANCILLA_KIND + 0) == ANCILLA_SPIN_SPARK:
                self.w8(Wram.ANCILLA_KIND + 0, 0)

        # Y-button Bombs / Arrows
        if "Y" in fresh:
            item = self.r8(Wram.Y_ITEM)
            if item == ITEM_BOMBS and self.r8(Sram.BOMBS) > 0:
                self.w8(Sram.BOMBS, self.r8(Sram.BOMBS) - 1)
                self.w8(Wram.ANCILLA_KIND + 1, ANCILLA_BOMB)
                self._bomb_timer = 16
            elif item in (0x01, ITEM_BOW_ARROWS) and self.r8(Sram.ARROWS) > 0:
                self.w8(Sram.ARROWS, self.r8(Sram.ARROWS) - 1)
                self.w8(Wram.ANCILLA_KIND + 2, ANCILLA_ARROW)
                self._arrow_timer = 8
                self._damage_nearby_enemy(lx, ly, radius=160, dmg=2)

        if self._bomb_timer > 0:
            self._bomb_timer -= 1
            if self._bomb_timer == 0:
                self.w8(Wram.ANCILLA_KIND + 1, 0)
                self._damage_nearby_enemy(lx, ly, radius=120, dmg=3)

        if self._arrow_timer > 0:
            self._arrow_timer -= 1
            if self._arrow_timer == 0:
                self.w8(Wram.ANCILLA_KIND + 2, 0)

        # Projectile deflection when facing projectile with shield
        if area == 0x0B and self.r8(Wram.SPR_STATE + 2) >= 8 and self.r8(Wram.SPR_TYPE + 2) == 0x82:
            if not ("B" in self.held_buttons):
                self.w8(Wram.SPR_STATE + 2, 0)

        self.prev_buttons = set(self.held_buttons)

    def _damage_nearby_enemy(self, lx: int, ly: int, *, radius: int, dmg: int) -> None:
        for slot in range(16):
            if self.r8(Wram.SPR_STATE + slot) < 8:
                continue
            stype = self.r8(Wram.SPR_TYPE + slot)
            if stype in (0x0B, 0x82):
                continue
            sx = self.r8(Wram.SPR_X_LO + slot) | (self.r8(Wram.SPR_X_HI + slot) << 8)
            sy = self.r8(Wram.SPR_Y_LO + slot) | (self.r8(Wram.SPR_Y_HI + slot) << 8)
            if ((sx - lx) ** 2 + (sy - ly) ** 2) ** 0.5 <= radius:
                hp = max(0, self.r8(Wram.SPR_HP + slot) - dmg)
                self.w8(Wram.SPR_HP + slot, hp)


class Beta1PromoEngineTests(unittest.TestCase):
    def test_guardrails_refuse_oos_rc_play_and_protected_paths(self) -> None:
        with self.assertRaises(PromoGuardrailError):
            validate_socket_target("/tmp/mesen2-oos-rc-play.sock")
        with self.assertRaises(PromoGuardrailError):
            PromoDriver(MockMesenBridge(), socket_path="oos-rc-play")
        for bad_path in (
            Path("/Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/rom"),
            Path("/Users/scawful/src/hobby/oracle-of-secrets/Roms/oos168x.sfc"),
            Path("/Users/scawful/src/hobby/oracle-of-secrets/DevBuilds/latest.sfc"),
        ):
            with self.assertRaises(PromoGuardrailError):
                validate_isolated_output_path(bad_path)

    def test_deku_flight_explicitly_held_for_beta2(self) -> None:
        self.assertIn("deku_flight", HELD_RECIPES)
        self.assertEqual(HELD_RECIPES["deku_flight"].status, "held_for_beta2")
        self.assertNotIn("deku_flight", BETA1_RECIPES)
        with self.assertRaises(PromoExecutionError):
            get_recipe("deku_flight")

    def test_combat_director_rejects_roll_spam_and_empty_fights(self) -> None:
        # Blind rolling / fewer attacks than evades must fail
        spam_metrics = CombatMetrics(
            sword_slashes=1,
            sword_combos=1,
            shield_blocks=1,
            spin_attacks=1,
            bombs_thrown=0,
            arrows_fired=0,
            tap_rolls_evade=4,
            enemies_engaged={0},
        )
        with self.assertRaises(PromoExecutionError):
            spam_metrics.assert_heroic_variety()

        # No enemies in scene -> CombatDirector cannot fake a fight
        bridge = MockMesenBridge()
        driver = PromoDriver(bridge)
        driver.setup_overworld(0x0B, 1968, 1168)
        # Clear enemies manually leaving only non-combat Chicken
        bridge.w8(Wram.SPR_STATE + 0, 0)
        bridge.w8(Wram.SPR_STATE + 1, 0)
        bridge.w8(Wram.SPR_STATE + 2, 0)
        director = CombatDirector(driver)
        with self.assertRaises(PromoExecutionError):
            director.fight_encounter()

    def test_courtyard_combat_full_arsenal_recipe(self) -> None:
        bridge = MockMesenBridge()
        driver = PromoDriver(bridge)
        res = run_recipe("courtyard_combat", driver)
        self.assertTrue(res["passed"])
        m = res["metrics"]
        self.assertGreaterEqual(m["sword_combos"], 1)
        self.assertGreaterEqual(m["shield_blocks"], 1)
        self.assertGreaterEqual(m["spin_attacks"], 1)
        self.assertGreaterEqual(m["bombs_thrown"], 1)
        self.assertGreaterEqual(m["arrows_fired"], 1)
        self.assertLessEqual(m["tap_rolls_evade"], 2)
        # Confirm controller Start-menu equipment occurred (Bow + Bombs)
        self.assertTrue(any(p.get("buttons") == "Start" for c, p in bridge.recorded_commands if c == "INPUT"))

    def test_korl_harbor_departure_moored_frame1_dry_walk_board_sail(self) -> None:
        bridge = MockMesenBridge()
        driver = PromoDriver(bridge)
        res = run_recipe("korl_harbor_departure", driver)
        self.assertTrue(res["passed"])
        self.assertTrue(res["checks"]["moored_visible_frame1"])
        self.assertTrue(res["checks"]["stayed_dry_before_board"])
        self.assertTrue(res["checks"]["boarded_via_a"])
        self.assertTrue(res["checks"]["sail_boost_active"])
        # Link boarded cleanly on dry pier strictly < x=212 before boat snapped to anchor (224, 3392)
        self.assertLessEqual(res["metrics"]["pier_board_x"], 212)
        self.assertEqual(bridge.r16(Wram.KORL_ANCHOR_Y), OW30_ORIGIN_Y + 20 * 16)

    def test_epona_ranch_ride_jump_stays_west_of_x512(self) -> None:
        bridge = MockMesenBridge()
        driver = PromoDriver(bridge)
        res = run_recipe("epona_ranch_ride_jump", driver)
        self.assertTrue(res["passed"])
        self.assertTrue(res["checks"]["mounted_epona"])
        self.assertTrue(res["checks"]["fence_jump_executed"])
        self.assertGreater(res["metrics"]["peak_jump_z"], 0)
        self.assertLess(res["metrics"]["max_link_x"], 512)
        self.assertTrue(res["checks"]["camera_centered"])

    def test_wayward_malon_cart_and_rejects_disabled_subtypes(self) -> None:
        bridge = MockMesenBridge()
        driver = PromoDriver(bridge)
        res = run_recipe("wayward_malon_cart", driver)
        self.assertTrue(res["passed"])
        self.assertTrue(res["checks"]["milk_cart_present"])
        self.assertTrue(res["checks"]["malon_present"])
        self.assertTrue(res["checks"]["disabled_subtypes_excluded"])

        # Negative proof: if Pack Peddler ($02) were mistakenly spawned, recipe fails fast
        bridge_bad = MockMesenBridge()
        driver_bad = PromoDriver(bridge_bad)
        recipe = get_recipe("wayward_malon_cart")
        assert recipe.setup and recipe.runner
        recipe.setup(driver_bad)
        bridge_bad._spawn_sprite(5, WAYWARD_SPRITE_TYPE, 0x0700, 0x0930, subtype=0x02)
        with self.assertRaises(PromoExecutionError):
            recipe.runner(driver_bad)

    def test_black_border_trim_and_cli_offline_modes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            img = Image.new("RGB", (256, 224), (0, 0, 0))
            for y in range(8, 216):
                for x in range(12, 244):
                    img.putpixel((x, y), (40, 120, 200))
            p = Path(tmp) / "overscan.png"
            img.save(p)
            bbox = detect_black_margins_image(img)
            self.assertEqual(bbox, (12, 8, 232, 208))
            trim_black_borders_png(p)
            with Image.open(p) as trimmed:
                self.assertEqual(trimmed.size, (232, 208))

        self.assertEqual(run_beta1_promo.main(["--check"]), 0)
        self.assertEqual(run_beta1_promo.main(["--list"]), 0)
        self.assertEqual(run_beta1_promo.main(["--plan", "all"]), 0)
        # Asking to plan held Beta 2 recipe fails cleanly with non-zero code
        self.assertEqual(run_beta1_promo.main(["--plan", "deku_flight"]), 1)


if __name__ == "__main__":
    unittest.main()

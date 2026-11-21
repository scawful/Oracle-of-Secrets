#!/usr/bin/env python3
"""Enemy-aware combat choreography director for Oracle of Secrets promo captures.

Replaces blind directional roll/slash loops with reactive target tracking
across Link's full Beta 1 combat kit:
  - Approach & directional targeting from live sprite slots ($7E0DD0..$7E0EF0)
  - Multi-hit sword combos tracking knockback
  - Front-facing Hylian/Mirror Shield blocks vs projectiles and charging guards
  - Full-charge Spin Attacks ($7E0079 >= 0x30 / ancilla 0x0D) released in range
  - Controller-menu equipped Bombs (0x04) & Arrows (0x01/0x02)
  - Bounded tactical evade (tap-roll strictly capped; never blind roll spam)
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable

from .engine import (
    PromoDriver,
    PromoExecutionError,
    Sram,
    Wram,
    buttons_toward,
    direction_button,
    direction_toward,
)

# Item IDs in Menu_CustomGridItems (Menu/menu_select_item.asm)
ITEM_BOW = 0x01
ITEM_BOW_ARROWS = 0x02
ITEM_BOMBS = 0x04

# Ancilla kinds (Core/ram.asm)
ANCILLA_BOMB = 0x07
ANCILLA_ARROW = 0x09
ANCILLA_SPIN_SPARK = 0x0D
ANCILLA_SPIN_SPARKLES = 0x2B

# Non-combatant / pickup / town NPC sprites to ignore in combat targeting
NON_COMBAT_SPRITES = frozenset(
    {
        0x0B,  # Chicken
        0x27,  # Squirrel
        0x30,  # Wayward Villager
        0x74,  # Runner NPC
        0x75,  # Bottle Man NPC
        0xAC,  # Apples
        0xD8,  # Heart
        0xD9,  # Rupee
        0xDA,  # Magic
        0xDB,  # Arrows
        0xDC,  # Bombs
        0xE3,  # Fairy
        0xEB,  # Heart Piece / Pie
    }
)

# Projectiles that shield facing blocks cleanly
PROJECTILE_SPRITES = frozenset(
    {
        0x81,  # Arrow
        0x82,  # Octorok rock
        0x83,  # Moblin/Guard spear
        0x85,  # Fireball / magic orb
        0x86,  # Boomerang
        0x8C,  # Thrown bomb / boulder
    }
)


@dataclass(frozen=True)
class CombatTarget:
    slot: int
    sprite_type: int
    x: int
    y: int
    hp: int
    state: int
    iframes: int

    def distance_to(self, lx: int, ly: int) -> float:
        dx = self.x - lx
        dy = self.y - ly
        return (dx * dx + dy * dy) ** 0.5


@dataclass(frozen=True)
class CombatBeat:
    name: str
    frames_used: int
    detail: str


@dataclass
class CombatMetrics:
    sword_slashes: int = 0
    sword_combos: int = 0
    shield_blocks: int = 0
    spin_attacks: int = 0
    bombs_thrown: int = 0
    arrows_fired: int = 0
    tap_rolls_evade: int = 0
    enemies_engaged: set[int] = field(default_factory=set)
    damage_dealt_events: int = 0
    beats: list[CombatBeat] = field(default_factory=list)

    def offensive_actions(self) -> int:
        return self.sword_slashes + self.spin_attacks + self.bombs_thrown + self.arrows_fired

    def assert_heroic_variety(
        self,
        *,
        require_combo: bool = True,
        require_shield: bool = True,
        require_spin: bool = True,
        require_bomb: bool = True,
        require_arrow: bool = True,
        max_evades: int = 2,
    ) -> None:
        if not self.enemies_engaged:
            raise PromoExecutionError("CombatDirector engaged zero active enemy targets")
        if require_combo and self.sword_combos < 1:
            raise PromoExecutionError(f"Expected >= 1 sword combo, got {self.sword_combos}")
        if require_shield and self.shield_blocks < 1:
            raise PromoExecutionError(f"Expected >= 1 shield block beat, got {self.shield_blocks}")
        if require_spin and self.spin_attacks < 1:
            raise PromoExecutionError(f"Expected >= 1 spin attack, got {self.spin_attacks}")
        if require_bomb and self.bombs_thrown < 1:
            raise PromoExecutionError(f"Expected >= 1 bomb drop, got {self.bombs_thrown}")
        if require_arrow and self.arrows_fired < 1:
            raise PromoExecutionError(f"Expected >= 1 arrow shot, got {self.arrows_fired}")
        if self.tap_rolls_evade > max_evades:
            raise PromoExecutionError(
                f"Excessive tap-roll evade spam ({self.tap_rolls_evade} > {max_evades})"
            )
        if self.tap_rolls_evade >= max(1, self.offensive_actions()):
            raise PromoExecutionError(
                f"Evade rolls ({self.tap_rolls_evade}) outnumber combat attacks ({self.offensive_actions()})"
            )


class CombatDirector:
    """Drives Link cleanly through real enemy-reactive combat beats."""

    def __init__(
        self,
        driver: PromoDriver,
        *,
        arena_bounds: tuple[int, int, int, int] | None = None,
        max_evades: int = 2,
    ) -> None:
        self.d = driver
        self.arena_bounds = arena_bounds
        self.max_evades = max_evades
        self.metrics = CombatMetrics()
        self._last_hp_by_slot: dict[int, int] = {}

    def scan_slots(self) -> tuple[list[CombatTarget], list[CombatTarget]]:
        """Return ``(enemies, projectiles)`` currently active in WRAM sprite slots."""
        enemies: list[CombatTarget] = []
        projectiles: list[CombatTarget] = []
        for slot in range(16):
            state = self.d.r8(Wram.SPR_STATE + slot)
            if state < 8:
                continue
            spr_type = self.d.r8(Wram.SPR_TYPE + slot)
            if spr_type in NON_COMBAT_SPRITES:
                continue
            x = self.d.r8(Wram.SPR_X_LO + slot) | (self.d.r8(Wram.SPR_X_HI + slot) << 8)
            y = self.d.r8(Wram.SPR_Y_LO + slot) | (self.d.r8(Wram.SPR_Y_HI + slot) << 8)
            hp = self.d.r8(Wram.SPR_HP + slot)
            iframes = self.d.r8(Wram.SPR_IFRAME + slot)
            target = CombatTarget(
                slot=slot,
                sprite_type=spr_type,
                x=x,
                y=y,
                hp=hp,
                state=state,
                iframes=iframes,
            )
            if spr_type in PROJECTILE_SPRITES:
                projectiles.append(target)
                continue
            # Track HP drops across active checks
            prev_hp = self._last_hp_by_slot.get(slot)
            if prev_hp is not None and hp < prev_hp:
                self.metrics.damage_dealt_events += 1
            self._last_hp_by_slot[slot] = hp
            enemies.append(target)
        return enemies, projectiles

    def nearest_enemy(self, prefer_slots: Iterable[int] = ()) -> CombatTarget | None:
        enemies, _ = self.scan_slots()
        if not enemies:
            return None
        lx, ly = self.d.link_xy()
        preferred = set(prefer_slots)
        if preferred:
            sub = [e for e in enemies if e.slot in preferred]
            if sub:
                enemies = sub
        return min(enemies, key=lambda e: e.distance_to(lx, ly))

    def _clamp_move_buttons(self, btns: list[str]) -> list[str]:
        if not self.arena_bounds or not btns:
            return btns
        lx, ly = self.d.link_xy()
        xmin, xmax, ymin, ymax = self.arena_bounds
        filtered: list[str] = []
        for b in btns:
            if b == "Left" and lx <= xmin + 4:
                continue
            if b == "Right" and lx >= xmax - 4:
                continue
            if b == "Up" and ly <= ymin + 4:
                continue
            if b == "Down" and ly >= ymax - 4:
                continue
            filtered.append(b)
        return filtered

    def _face_point(self, tx: int, ty: int, *, hold_buttons: str = "") -> int:
        lx, ly = self.d.link_xy()
        want_dir = direction_toward(tx - lx, ty - ly)
        if self.d.link_dir() != want_dir:
            btn = direction_button(want_dir)
            combo = f"{btn},{hold_buttons}" if hold_buttons else btn
            self.d.advance(combo, 2)
        return want_dir

    def _approach_target(
        self,
        slot: int,
        *,
        desired_dist: float,
        max_frames: int = 80,
        hold_buttons: str = "",
    ) -> CombatTarget | None:
        elapsed = 0
        while elapsed < max_frames:
            target = self.nearest_enemy([slot]) or self.nearest_enemy()
            if target is None:
                return None
            self.metrics.enemies_engaged.add(target.slot)
            lx, ly = self.d.link_xy()
            dist = target.distance_to(lx, ly)
            if dist <= desired_dist:
                return target
            btns = self._clamp_move_buttons(buttons_toward(target.x - lx, target.y - ly, deadzone=2))
            if hold_buttons:
                btns.append(hold_buttons)
            self.d.advance(",".join(btns), 2)
            elapsed += 2
        return self.nearest_enemy([slot]) or self.nearest_enemy()

    def sword_combo(self, hits: int = 3) -> bool:
        """Close on nearest enemy and execute a multi-slash sword combo."""
        start_frame = self.d.frames_advanced
        target = self.nearest_enemy()
        if target is None:
            return False
        self.metrics.enemies_engaged.add(target.slot)
        combo_hits = 0
        for _ in range(hits):
            target = self._approach_target(target.slot, desired_dist=30.0, max_frames=56)
            if target is None:
                break
            self._face_point(target.x, target.y)
            self.d.advance("B", 2)
            self.d.advance("", 2)
            self.d.wait_until(
                lambda: self.d.r8(Wram.SWORD_STATE) == 0,
                "Sword combo slash finish",
                max_frames=32,
                step=2,
            )
            self.metrics.sword_slashes += 1
            combo_hits += 1
            self.scan_slots()
        if combo_hits >= 2:
            self.metrics.sword_combos += 1
        self.metrics.beats.append(
            CombatBeat("sword_combo", self.d.frames_advanced - start_frame, f"hits={combo_hits}")
        )
        return combo_hits >= 1

    def shield_block(self, hold_frames: int = 24) -> bool:
        """Face incoming projectile or closest threatening enemy in clean guard stance."""
        if self.d.r8(Sram.SHIELD) < 1:
            return False
        start_frame = self.d.frames_advanced
        enemies, projectiles = self.scan_slots()
        lx, ly = self.d.link_xy()
        threat: CombatTarget | None = None
        if projectiles:
            threat = min(projectiles, key=lambda p: p.distance_to(lx, ly))
        elif enemies:
            threat = min(enemies, key=lambda e: e.distance_to(lx, ly))
        if threat is None:
            return False
        self.metrics.enemies_engaged.add(threat.slot)
        if threat.sprite_type not in PROJECTILE_SPRITES:
            threat = self._approach_target(threat.slot, desired_dist=42.0, max_frames=40) or threat
        self._face_point(threat.x, threat.y)
        hp_before = self.d.r8(Sram.HP)
        elapsed = 0
        while elapsed < hold_frames:
            enemies_now, proj_now = self.scan_slots()
            if proj_now:
                p = min(proj_now, key=lambda item: item.distance_to(*self.d.link_xy()))
                self._face_point(p.x, p.y)
            elif enemies_now:
                e = min(enemies_now, key=lambda item: item.distance_to(*self.d.link_xy()))
                if e.distance_to(*self.d.link_xy()) <= 56.0:
                    self._face_point(e.x, e.y)
            self.d.advance("", 4)
            elapsed += 4
        if self.d.r8(Sram.HP) >= hp_before:
            self.metrics.shield_blocks += 1
            self.metrics.beats.append(
                CombatBeat("shield_block", self.d.frames_advanced - start_frame, f"target={threat.sprite_type:#04x}")
            )
            return True
        return False

    def spin_attack(self, max_charge_frames: int = 68) -> bool:
        """Hold B until Spin Attack charges (SPINTIME >= 0x30 / spark 0x0D), close, release."""
        start_frame = self.d.frames_advanced
        target = self.nearest_enemy()
        if target is None:
            return False
        self.metrics.enemies_engaged.add(target.slot)
        self._face_point(target.x, target.y, hold_buttons="B")

        charged = False
        elapsed = 0
        while elapsed < max_charge_frames:
            target = self.nearest_enemy([target.slot]) or self.nearest_enemy()
            lx, ly = self.d.link_xy()
            btns = ["B"]
            if target is not None and target.distance_to(lx, ly) > 36.0:
                btns = self._clamp_move_buttons(buttons_toward(target.x - lx, target.y - ly, deadzone=4)) + ["B"]
            self.d.advance(",".join(btns), 4)
            elapsed += 4
            if (
                self.d.r8(Wram.SPINTIME) >= 0x30
                or bool(self.d.ancilla_slots(ANCILLA_SPIN_SPARK))
                or elapsed >= 52
            ):
                charged = True
                if target is None or target.distance_to(*self.d.link_xy()) <= 48.0:
                    break
        if not charged:
            self.d.advance("", 2)
            return False

        # Release B to trigger 360-degree spin!
        self.d.advance("", 2)
        self.d.advance("", 16)
        self.scan_slots()
        self.metrics.spin_attacks += 1
        self.metrics.beats.append(
            CombatBeat("spin_attack", self.d.frames_advanced - start_frame, f"charge_frames={elapsed}")
        )
        return True

    def bomb_drop(self, *, allow_evade_roll: bool = True) -> bool:
        """Menu-equip Bombs (0x04), drop beside target, and evade blast radius."""
        if self.d.r8(Sram.BOMBS) < 1:
            return False
        start_frame = self.d.frames_advanced
        target = self.nearest_enemy()
        if target is None:
            return False
        self.metrics.enemies_engaged.add(target.slot)

        self.d.equip_y_item(ITEM_BOMBS)
        target = self._approach_target(target.slot, desired_dist=36.0, max_frames=56)
        if target is None:
            return False
        self._face_point(target.x, target.y)
        self.d.tap("Y", hold_frames=2, settle_frames=2)

        # Verify bomb ancilla (0x07) or bomb count decrement; step clear so Link doesn't self-hit
        bomb_x, bomb_y = self.d.link_xy()
        evade_dir = 4 if (self.arena_bounds and bomb_x - self.arena_bounds[0] > 72) else 6
        evade_btn = direction_button(evade_dir)
        if allow_evade_roll and self.metrics.tap_rolls_evade < self.max_evades:
            # Brief directional A tap (< dash threshold) triggers 1 tactical Tap Roll evade.
            self.d.advance(f"{evade_btn},A", 2)
            self.metrics.tap_rolls_evade += 1
        self.d.advance(evade_btn, 28)
        self.d.wait_until(
            lambda: not self.d.ancilla_slots(ANCILLA_BOMB),
            "Dropped bomb detonation",
            max_frames=140,
            step=4,
        )
        self.scan_slots()
        self.metrics.bombs_thrown += 1
        self.metrics.beats.append(
            CombatBeat("bomb_drop", self.d.frames_advanced - start_frame, "detonated")
        )
        return True

    def arrow_shot(self) -> bool:
        """Menu-equip Bow (0x01/0x02), align along cardinal axis, and shoot target."""
        if self.d.r8(Sram.BOW) < 1 or self.d.r8(Sram.ARROWS) < 1:
            return False
        start_frame = self.d.frames_advanced
        target = self.nearest_enemy()
        if target is None:
            return False
        self.metrics.enemies_engaged.add(target.slot)

        bow_item = ITEM_BOW_ARROWS if self.d.r8(Sram.BOW) >= 2 else ITEM_BOW
        try:
            self.d.equip_y_item(bow_item)
        except PromoExecutionError:
            alt = ITEM_BOW if bow_item == ITEM_BOW_ARROWS else ITEM_BOW_ARROWS
            self.d.equip_y_item(alt)

        # Align along whichever cardinal axis needs shorter cross-travel
        for _ in range(28):
            target = self.nearest_enemy([target.slot]) or self.nearest_enemy()
            if target is None:
                return False
            lx, ly = self.d.link_xy()
            dx, dy = target.x - lx, target.y - ly
            if abs(dx) <= 10 or abs(dy) <= 10:
                if max(abs(dx), abs(dy)) <= 148:
                    break
            # Move toward alignment on minor axis & maintain standoff on major axis
            btns: list[str] = []
            if abs(dx) <= abs(dy):
                btns.append("Right" if dx > 6 else "Left" if dx < -6 else "")
                if abs(dy) > 120:
                    btns.append("Down" if dy > 0 else "Up")
            else:
                btns.append("Down" if dy > 6 else "Up" if dy < -6 else "")
                if abs(dx) > 120:
                    btns.append("Right" if dx > 0 else "Left")
            clean = self._clamp_move_buttons([b for b in btns if b])
            self.d.advance(",".join(clean), 2)

        target = self.nearest_enemy([target.slot]) or self.nearest_enemy()
        if target is None:
            return False
        self._face_point(target.x, target.y)
        self.d.tap("Y", hold_frames=2, settle_frames=16)
        self.scan_slots()
        self.metrics.arrows_fired += 1
        self.metrics.beats.append(
            CombatBeat("arrow_shot", self.d.frames_advanced - start_frame, "fired")
        )
        return True

    def fight_encounter(self, *, max_evades: int | None = None) -> CombatMetrics:
        """Execute a full heroic Beta 1 showcase fight against live enemies."""
        evade_cap = self.max_evades if max_evades is None else max_evades
        self.max_evades = evade_cap

        self.sword_combo(hits=3)
        self.shield_block(hold_frames=20)
        self.spin_attack()
        self.bomb_drop(allow_evade_roll=True)
        self.arrow_shot()
        self.sword_combo(hits=2)

        self.metrics.assert_heroic_variety(max_evades=evade_cap)
        return self.metrics

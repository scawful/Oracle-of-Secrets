#!/usr/bin/env python3
"""Deterministic Beta 1 launch promo capture recipes & Beta 2 hold registry.

All coordinates and WRAM/SRAM invariants are source-grounded against:
  - Masks/korl_mount.asm (KORL anchor, dock NMI, boarding within +/-28 px)
  - Masks/horse_form.asm & Masks/horse_ground_clearance.asm (Epona fence vault)
  - Sprites/NPCs/wayward_villager.asm (Schedule table & disabled Beta 1 subtypes)
  - z3ed overworld inspection on OW $00, OW $0B, OW $23, OW $30
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from .combat_director import CombatDirector
from .engine import (
    PromoDriver,
    PromoExecutionError,
    Sram,
    Wram,
    export_avi_wav_to_mp4,
    trim_black_borders_png,
)

# Wayward Villager sprite type & active/disabled Beta 1 subtypes
WAYWARD_SPRITE_TYPE = 0x30
WAYWARD_SUB_MILK_CART = 0x00
WAYWARD_SUB_MALON_MARKET = 0x01
WAYWARD_DISABLED_BETA1_SUBTYPES = frozenset({0x02, 0x04})  # Pack Peddler & Master Carpenter

# OW $30 West Pier (tx=14, ty=20 in area local tiles -> world x=228/0x00E4, y=3072+320=3392/0x0D40)
OW30_ORIGIN_X = 0
OW30_ORIGIN_Y = 3072
KORL_PIER_ANCHOR_TX = 14
KORL_PIER_ANCHOR_TY = 20
KORL_PIER_ANCHOR_X = OW30_ORIGIN_X + KORL_PIER_ANCHOR_TX * 16 + 4  # 228 (0x00E4, clear of plank rim)
KORL_PIER_ANCHOR_Y = OW30_ORIGIN_Y + KORL_PIER_ANCHOR_TY * 16  # 3392 (0x0D40)
KORL_PIER_DRY_START_X = 168  # tx=10.5 wooden plank (0x0FC0)
KORL_PIER_DRY_STOP_MAX_X = 212  # strictly < 216 (dry plank 0x0FC0/0x0FC7 before water 0x02CD)
KORL_PIER_DIR_SOUTH = 0x02  # faces straight down the deep-water channel (tx=14..20)

# OW $00 Toto Ranch Epona pasture & south wooden fence (tx=26, ty=43 -> Tile16 0x002C)
OW00_RANCH_AREA = 0x00
EPONA_START_X = 384  # 0x0180 (grass north of south paddock fence)
EPONA_START_Y = 648  # 0x0288
EPONA_LANE_X = 424   # tx=26.5 -> grass (26,42)=0x0034, fence (26,43)=0x002C, grass (26,44)=0x0034
EPONA_FENCE_Y = 688  # ty=43 * 16 = 688
EPONA_LANDING_Y = 716  # ty=44.75 clear south pasture grass

# OW $23 Wayward Village east-road stand (Milk Cart $0900,$0AC0 & MalonMarket $0930,$0AC0)
OW23_PLAZA_AREA = 0x23
WAYWARD_CART_X = 0x0900  # 2304
WAYWARD_CART_Y = 0x0AC0  # 2752
WAYWARD_MALON_X = 0x0930  # 2352
WAYWARD_MALON_Y = 0x0AC0  # 2752
WAYWARD_START_X = 2328  # $0918, just south of the east-road stand
WAYWARD_START_Y = 2792  # $0AE8

# OW $0B Castle Courtyard Phase 1 guard skirmish (RedSpearSoldier 0x43 + BlueSoldier 0x41)
OW0B_COURTYARD_AREA = 0x0B
COURTYARD_START_X = 1968
COURTYARD_START_Y = 1168
COURTYARD_ARENA_BOUNDS = (1848, 2112, 1056, 1344)


PROMO_AUDIT_NOTES = [
    {
        "legacy_source": "capture_ow1b_combat / Scene 4 (pre-b68 promo driver)",
        "issue": "Blind timed Right/Left + B / tap-roll back-and-forth without reading sprite slots, no shield blocking, no spin charge tracking, and no Bow/Bomb menu selection.",
        "fix": "Replaced with CombatDirector scanning $7E0DD0+i/$7E0E20+i slots, running enemy-targeted sword combos, front-facing shield blocks, $7E0079 >= 0x30 spin attacks, Start-menu Bow (0x01/0x02) & Bombs (0x04), and strictly bounded evade rolls.",
    },
    {
        "legacy_source": "capture_sw99_harbor / clip05 harbor sequence",
        "issue": "Walked Link directly off boardwalk planks into deep swimming water and triggered R-button summon instead of boarding a moored boat.",
        "fix": "Seeds KORL moored at OW $30 west pier tx=14, ty=20 (228, 3392), settles >= 6f pre-record so KORL hull OAM is resident on video Frame 1, walks Link strictly along dry planks (LINK_STATE == 0), boards via A press inside +/-28 px radius, and sails clear harbor water.",
    },
    {
        "legacy_source": "Scripts/Promo/run_horse_site_clip.py",
        "issue": "Stale hardcoded worktree/ROM paths, single-byte $E2 BG1H truncation risking x=512 wrap glitch, and no launch showcase framing.",
        "fix": "Preserved run_horse_site_clip.py for standalone Epona gap audits while adding isolated NativeSessionRunner copies, full 16-bit BG1H camera centering check (x < 512), and Toto Ranch (26,43) spur-dash fence jump recipe.",
    },
    {
        "legacy_source": "Beta 1 villager & scope curation",
        "issue": "Pack Peddler ($02) and Master Carpenter ($04) disabled in Beta 1; Deku flight deferred to Beta 2 Deku Village.",
        "fix": "Wayward showcase targets Malon ($01) + Lon Lon Milk Cart ($00) on OW $23 Plaza (12:00, SideQuest2 |= $01) while asserting disabled subtypes excluded; Deku flight placed explicitly in HELD_RECIPES.",
    },
]


@dataclass(frozen=True)
class Beta1Recipe:
    name: str
    title: str
    area: int
    status: str  # "beta1" or "held_for_beta2"
    summary: str
    invariants: tuple[str, ...]
    setup: Callable[[PromoDriver], None] | None = None
    runner: Callable[[PromoDriver], dict[str, Any]] | None = None
    hold_reason: str = ""


HELD_RECIPES: dict[str, Beta1Recipe] = {
    "deku_flight": Beta1Recipe(
        name="deku_flight",
        title="Deku Leaf Flight Showcase",
        area=0x00,
        status="held_for_beta2",
        summary="Held for Beta 2 Deku Village release scope; excluded from Beta 1 launch captures.",
        invariants=("Never executed during Beta 1 launch promo batch.",),
        setup=None,
        runner=None,
        hold_reason="Beta 1 directive: Hold Deku flight clips for Beta 2 Deku Village.",
    ),
}


def _setup_courtyard_combat(driver: PromoDriver) -> None:
    """Pre-stage Castle Courtyard skirmish so video Frame 1 opens bright (BRIGHT=$0F)."""
    driver.setup_overworld(
        OW0B_COURTYARD_AREA,
        COURTYARD_START_X,
        COURTYARD_START_Y,
        dir_code=0,
        game_state=2,
        time_hours=12,
        clear_storm=True,
        extra_writes=[
            (Sram.SWORD, 1, 2),       # Tempered / Master sword
            (Sram.SHIELD, 1, 2),      # Hylian Shield
            (Sram.BOW, 1, 2),         # Bow with Arrows
            (Sram.ARROWS, 1, 30),
            (Sram.BOMBS, 1, 20),
            (Sram.MAX_HP, 1, 80),     # 10 hearts
            (Sram.HP, 1, 80),
            (Sram.ABILITY_FLAGS, 1, 0xFF),
            (Wram.CURRENT_MASK, 1, 0),
            (Wram.LINK_GFX, 1, 0x10),
        ],
    )
    driver.advance("", 4)


def _run_courtyard_combat(driver: PromoDriver) -> dict[str, Any]:
    """OW $0B Castle Courtyard skirmish exercising Link's full Beta 1 arsenal."""
    director = CombatDirector(driver, arena_bounds=COURTYARD_ARENA_BOUNDS, max_evades=2)
    metrics = director.fight_encounter(max_evades=2)
    return {
        "checks": {
            "sword_combos_gte_1": metrics.sword_combos >= 1,
            "shield_blocks_gte_1": metrics.shield_blocks >= 1,
            "spin_attacks_gte_1": metrics.spin_attacks >= 1,
            "bombs_thrown_gte_1": metrics.bombs_thrown >= 1,
            "arrows_fired_gte_1": metrics.arrows_fired >= 1,
            "evade_rolls_bounded": metrics.tap_rolls_evade <= 2,
            "offensive_gt_rolls": metrics.offensive_actions() > metrics.tap_rolls_evade,
        },
        "metrics": {
            "sword_slashes": metrics.sword_slashes,
            "sword_combos": metrics.sword_combos,
            "shield_blocks": metrics.shield_blocks,
            "spin_attacks": metrics.spin_attacks,
            "bombs_thrown": metrics.bombs_thrown,
            "arrows_fired": metrics.arrows_fired,
            "tap_rolls_evade": metrics.tap_rolls_evade,
            "enemies_engaged": sorted(metrics.enemies_engaged),
            "damage_dealt_events": metrics.damage_dealt_events,
            "beats": [b.name for b in metrics.beats],
        },
    }


def _setup_moored_korl_frame1(driver: PromoDriver) -> None:
    """Ensure KORL is visibly moored at OW $30 west pier (tx=14, ty=20) before Frame 1."""
    driver.setup_overworld(
        0x30,
        KORL_PIER_DRY_START_X,
        KORL_PIER_ANCHOR_Y,
        dir_code=6,  # Right, walking down pier toward moored boat
        game_state=3,
        time_hours=11,
        clear_storm=True,
        extra_writes=[
            (Sram.KORL_UNLOCKED, 1, driver.r8(Sram.KORL_UNLOCKED) | 0x01),
            (Wram.KORL_MARKER, 2, Wram.KORL_MAGIC_MARKER),
            (Wram.KORL_MOUNTED, 1, 0),
            (Wram.KORL_SAIL_ACTIVE, 1, 0),
            (Wram.KORL_COOLDOWN, 1, 0),
            (Wram.CURRENT_MASK, 1, 0),
        ],
    )
    # Preserve native b68 OW $30 auto-moored pier anchor when already active; seed fallback otherwise.
    if driver.r8(Wram.KORL_HAS_ANCHOR) != 1 or driver.r8(Wram.KORL_ANCHOR_AREA) != 0x30:
        driver.w8(Wram.KORL_HAS_ANCHOR, 1)
        driver.w8(Wram.KORL_ANCHOR_AREA, 0x30)
        driver.w8(Wram.KORL_ANCHOR_DIR, KORL_PIER_DIR_SOUTH)
        driver.w16(Wram.KORL_ANCHOR_X, KORL_PIER_ANCHOR_X)
        driver.w16(Wram.KORL_ANCHOR_Y, KORL_PIER_ANCHOR_Y)
    # Settle 8 frames pre-record so KORL_DockClear >= 2 and KORL_DockState == 0xA2 before Frame 1!
    driver.advance("", 8)


def _run_korl_harbor_departure(driver: PromoDriver) -> dict[str, Any]:
    """OW $30 west pier departure: Frame-1 moored boat -> dry walk -> A board -> harbor sail."""
    ax = driver.r16(Wram.KORL_ANCHOR_X)
    ay = driver.r16(Wram.KORL_ANCHOR_Y)
    moored_visible_frame1 = (
        driver.r8(Wram.KORL_HAS_ANCHOR) == 1
        and driver.r8(Wram.KORL_ANCHOR_AREA) == 0x30
        and 216 <= ax <= 240
        and 3380 <= ay <= 3404
        and driver.r8(Wram.KORL_MOUNTED) == 0
        and driver.r8(Wram.KORL_DOCK_CLEAR) >= 2
        and driver.r8(Wram.KORL_DOCK_STATE) == 0xA2
    )
    if not moored_visible_frame1:
        raise PromoExecutionError(
            "KORL not visibly moored before video Frame 1 "
            f"(has_anchor={driver.r8(Wram.KORL_HAS_ANCHOR)}, anchor=({ax},{ay}), "
            f"dock_clear={driver.r8(Wram.KORL_DOCK_CLEAR)}, "
            f"dock_state={driver.r8(Wram.KORL_DOCK_STATE):#04x})"
        )

    # Walk along dry west pier plank toward moored boat (staying strictly < x=212, LINK_STATE==0)
    def in_board_range() -> bool:
        lx, ly = driver.link_xy()
        return abs(lx - ax) <= 26 and abs(ly - ay) <= 24

    lx_end, _ly_end = driver.walk_to_point(
        min(KORL_PIER_DRY_STOP_MAX_X, ax - 22),
        ay,
        tolerance=4,
        max_frames=90,
        stay_dry=True,
        stop_condition=in_board_range,
    )
    if lx_end > KORL_PIER_DRY_STOP_MAX_X:
        raise PromoExecutionError(
            f"Link walked past dry pier edge ({lx_end} > {KORL_PIER_DRY_STOP_MAX_X})"
        )
    if driver.r8(Wram.LINK_STATE) != 0:
        raise PromoExecutionError(f"Link entered water before pressing A (state={driver.r8(Wram.LINK_STATE)})")

    driver.advance("", 4)  # Brief calm beat beside moored boat
    driver.tap("A", hold_frames=2, settle_frames=6)
    if driver.r8(Wram.KORL_MOUNTED) != 1:
        raise PromoExecutionError("Pressing A beside moored KORL did not mount boat (KORL_MOUNTED != 1)")

    # Sail smoothly down deep-water channel (tx=14..20 -> x~252, y~3516) and east around south harbor
    sail_waypoints = [
        (248, 3516),  # Down channel clear of ship hull & west pier
        (376, 3516),  # Across south harbor past pirate ship stern with Wind Waker sail boost
        (256, 3516),  # Sweep gracefully back westward
        (240, 3424),  # Turn up west harbor channel with moored pier in view
    ]
    sail_boost_seen = False
    for wx, wy in sail_waypoints:
        elapsed = 0
        while elapsed < 160:
            if driver.r8(Wram.KORL_MOUNTED) != 1 or driver.r8(Wram.OVERWORLD_AREA) != 0x30:
                raise PromoExecutionError(
                    f"KORL sailed out of bounds/dismounted (mounted={driver.r8(Wram.KORL_MOUNTED)}, "
                    f"area={driver.r8(Wram.OVERWORLD_AREA):#04x})"
                )
            if driver.r8(Wram.KORL_SAIL_ACTIVE) == 1:
                sail_boost_seen = True
            lx, ly = driver.link_xy()
            if abs(wx - lx) <= 10 and abs(wy - ly) <= 10:
                break
            dx, dy = wx - lx, wy - ly
            btns = []
            if dx > 4:
                btns.append("Right")
            elif dx < -4:
                btns.append("Left")
            if dy > 4:
                btns.append("Down")
            elif dy < -4:
                btns.append("Up")
            btns.append("A")  # Hold A for full billowing Wind Waker sail boost!
            driver.advance(",".join(btns), 2)
            elapsed += 2

    return {
        "checks": {
            "moored_visible_frame1": moored_visible_frame1,
            "stayed_dry_before_board": True,
            "boarded_via_a": driver.r8(Wram.KORL_MOUNTED) == 1,
            "sail_boost_active": sail_boost_seen,
            "remained_in_harbor_0x30": driver.r8(Wram.OVERWORLD_AREA) == 0x30,
        },
        "metrics": {
            "pier_board_x": lx_end,
            "end_xy": list(driver.link_xy()),
            "frames_recorded": driver.recorded_frames,
        },
    }


def _setup_epona_ranch_ride_jump(driver: PromoDriver) -> None:
    """Pre-stage Toto Ranch + mount Epona cleanly so Frame 1 begins mid-ride."""
    driver.setup_overworld(
        OW00_RANCH_AREA,
        EPONA_START_X,
        EPONA_START_Y,
        dir_code=6,  # Facing East across open south pasture
        game_state=2,
        time_hours=17,  # Golden ranch afternoon/dusk
        clear_storm=True,
        extra_writes=[
            (Wram.HORSE_HAS_ANCHOR, 1, 1),
            (Wram.HORSE_ANCHOR_AREA, 1, OW00_RANCH_AREA),
            (Wram.HORSE_ANCHOR_X, 2, EPONA_START_X),
            (Wram.HORSE_ANCHOR_Y, 2, EPONA_START_Y),
            (Sram.BOUND_MASK, 1, 5),  # Horse Mask bound cleanly
        ],
    )
    driver.equip_or_toggle_mask(9)  # Mount Epona via controller R
    driver.advance("", 6)  # Settle before recording


def _run_epona_ranch_ride_jump(driver: PromoDriver) -> dict[str, Any]:
    """OW $00 Toto Ranch: centered gallop + spur dash + south fence jump (tx=26, ty=43)."""
    peak_jump_z = 0
    max_link_x = 0
    max_cam_offset = 0
    jump_seen = False

    def sample_camera_and_jump() -> None:
        nonlocal peak_jump_z, max_link_x, max_cam_offset, jump_seen
        lx, _ly = driver.link_xy()
        cam_x, _cam_y = driver.cam_xy()
        max_link_x = max(max_link_x, lx)
        max_cam_offset = max(max_cam_offset, abs(lx - (cam_x + 120)))
        jz = driver.r8(Wram.HORSE_JUMP_Z)
        peak_jump_z = max(peak_jump_z, jz)
        if driver.r8(Wram.HORSE_STATE) == 1 or jz > 0:
            jump_seen = True

    # 1. Cheerful eastward spur gallop across pasture toward fence lane x=424 (staying well < 512)
    driver.tap("A", hold_frames=2, settle_frames=0)
    for _ in range(28):
        lx, _ = driver.link_xy()
        sample_camera_and_jump()
        if lx >= EPONA_LANE_X:
            break
        driver.advance("Right", 2)

    # 2. Pivot South and gallop smoothly over ranch fence (26, 43) = 0x002C
    driver.advance("Down,A", 2)
    for _ in range(44):
        _lx, ly = driver.link_xy()
        sample_camera_and_jump()
        if ly >= EPONA_LANDING_Y and driver.r8(Wram.HORSE_JUMP_Z) == 0 and jump_seen:
            break
        driver.advance("Down", 2)

    # 3. Continue cute victory gallop westward along south ranch grass road
    driver.tap("A", hold_frames=2, settle_frames=0)
    for _ in range(24):
        sample_camera_and_jump()
        driver.advance("Left", 2)
    driver.advance("", 6)

    if not jump_seen or peak_jump_z <= 0:
        raise PromoExecutionError(f"Epona did not execute fence jump (jump_seen={jump_seen}, peak_z={peak_jump_z})")
    if max_link_x >= 512:
        raise PromoExecutionError(f"Epona crossed x=512 BG1H boundary ({max_link_x} >= 512)")

    return {
        "checks": {
            "mounted_epona": driver.r8(Wram.CURRENT_MASK) == 9,
            "fence_jump_executed": jump_seen and peak_jump_z > 0,
            "stayed_west_of_x512": max_link_x < 512,
            "camera_centered": max_cam_offset <= 32,
        },
        "metrics": {
            "peak_jump_z": peak_jump_z,
            "max_link_x": max_link_x,
            "max_cam_offset": max_cam_offset,
            "end_xy": list(driver.link_xy()),
        },
    }


def _find_wayward_subtypes(driver: PromoDriver) -> dict[int, tuple[int, int, int]]:
    """Return active Wayward Villager sprite slots keyed by subtype."""
    found: dict[int, tuple[int, int, int]] = {}
    for slot in range(16):
        state = driver.r8(Wram.SPR_STATE + slot)
        spr_type = driver.r8(Wram.SPR_TYPE + slot)
        if state >= 8 and spr_type == WAYWARD_SPRITE_TYPE:
            sub = driver.r8(Wram.SPR_SUBTYPE + slot)
            x = driver.r8(Wram.SPR_X_LO + slot) | (driver.r8(Wram.SPR_X_HI + slot) << 8)
            y = driver.r8(Wram.SPR_Y_LO + slot) | (driver.r8(Wram.SPR_Y_HI + slot) << 8)
            found[sub] = (slot, x, y)
    return found


def _setup_wayward_malon_cart(driver: PromoDriver) -> None:
    """Pre-stage OW $23 Wayward Plaza midday so Malon & Milk Cart render on Frame 1."""
    driver.setup_overworld(
        OW23_PLAZA_AREA,
        WAYWARD_START_X,
        WAYWARD_START_Y,
        dir_code=0,  # Facing north toward the Malon/Cart stand
        game_state=2,
        time_hours=12,  # Midday 10..16 plaza schedule window
        clear_storm=True,
        extra_writes=[
            (Sram.SIDEQUEST2, 1, driver.r8(Sram.SIDEQUEST2) | 0x01),  # RanchGirl cured -> plaza spawns
            (Wram.CURRENT_MASK, 1, 0),
        ],
    )
    driver.advance("", 10)


def _run_wayward_malon_cart(driver: PromoDriver) -> dict[str, Any]:
    """OW $23 Wayward Plaza midday: Malon & Lon Lon Milk Cart (Pack Peddler & Carpenter excluded)."""
    subs = _find_wayward_subtypes(driver)
    disabled_present = sorted(set(subs.keys()) & WAYWARD_DISABLED_BETA1_SUBTYPES)
    if disabled_present:
        raise PromoExecutionError(f"Disabled Beta 1 Wayward subtypes present: {disabled_present}")
    if WAYWARD_SUB_MILK_CART not in subs or WAYWARD_SUB_MALON_MARKET not in subs:
        raise PromoExecutionError(
            f"Expected Milk Cart ($00) and Malon ($01) on OW $23 plaza; found subtypes={sorted(subs)}"
        )

    cart_slot, cart_x, cart_y = subs[WAYWARD_SUB_MILK_CART]
    malon_slot, malon_x, malon_y = subs[WAYWARD_SUB_MALON_MARKET]

    # 1. Walk to Milk Horse/Cart and pet with A (Sub $00 pet check <= 34x26 px)
    driver.walk_to_point(cart_x + 8, cart_y + 18, tolerance=6, max_frames=90)
    driver.advance("Up", 2)
    driver.tap("A", hold_frames=2, settle_frames=16)

    # 2. Walk beside Malon and greet with A (Sub $01 milk offer dialogue)
    driver.walk_to_point(malon_x, malon_y + 18, tolerance=6, max_frames=90)
    driver.advance("Up", 2)
    driver.tap("A", hold_frames=2, settle_frames=12)
    # Advance dialogue/pause cleanly if module $0E dialog opened
    if driver.r8(Wram.MODULE) == 0x0E:
        driver.advance("", 24)
        driver.tap("B", hold_frames=2, settle_frames=12)
        if driver.r8(Wram.MODULE) == 0x0E:
            driver.tap("A", hold_frames=2, settle_frames=12)

    return {
        "checks": {
            "milk_cart_present": WAYWARD_SUB_MILK_CART in subs,
            "malon_present": WAYWARD_SUB_MALON_MARKET in subs,
            "disabled_subtypes_excluded": not disabled_present,
        },
        "metrics": {
            "milk_cart_slot": cart_slot,
            "milk_cart_xy": [cart_x, cart_y],
            "malon_slot": malon_slot,
            "malon_xy": [malon_x, malon_y],
            "end_xy": list(driver.link_xy()),
        },
    }


BETA1_RECIPES: dict[str, Beta1Recipe] = {
    "courtyard_combat": Beta1Recipe(
        name="courtyard_combat",
        title="Castle Courtyard Full-Kit Combat",
        area=OW0B_COURTYARD_AREA,
        status="beta1",
        summary="Enemy-reactive fighting on OW $0B: sword combos, shield blocks, spin attacks, bombs, arrows, bounded evade.",
        invariants=(
            "Scans active sprite slots ($7E0DD0+i, $7E0E20+i); ignores non-combat NPCs/drops.",
            "Executes sword combo, front-facing shield block, $7E0079 >= 0x30 spin attack, Start-menu Bombs (0x04), Bow (0x01/0x02).",
            "Strictly caps tap-roll evades (<= 2) and verifies offensive actions > evades.",
        ),
        setup=_setup_courtyard_combat,
        runner=_run_courtyard_combat,
    ),
    "korl_harbor_departure": Beta1Recipe(
        name="korl_harbor_departure",
        title="KORL Harbor Departure (OW $30 West Pier)",
        area=0x30,
        status="beta1",
        summary="Frame-1 moored KORL at west pier tx=14, ty=20 -> dry pier walk -> A-press board -> harbor sailing.",
        invariants=(
            "Pre-settles >= 6f so KORL_DockClear >= 2 and KORL_DockState == 0xA2 on video Frame 1.",
            "Link starts on dry plank (x=168, y=3392), stops <= x=212 with LINK_STATE == 0 (never walks into water).",
            "Presses A within +/-28 px of Anchor (228, 3392) to mount KORL, activates Wind Waker sail boost, stays inside OW $30 harbor.",
        ),
        setup=_setup_moored_korl_frame1,
        runner=_run_korl_harbor_departure,
    ),
    "epona_ranch_ride_jump": Beta1Recipe(
        name="epona_ranch_ride_jump",
        title="Epona Ranch Ride & Fence Jump (OW $00)",
        area=OW00_RANCH_AREA,
        status="beta1",
        summary="Golden dusk Toto Ranch centered gallop + spur dash + fence vault at tx=26, ty=43 (west of x=512).",
        invariants=(
            "Uses full 16-bit BG1H reads for centered camera framing; stays strictly < x=512.",
            "Verifies HORSE_STATE == 1 and HORSE_JUMP_Z > 0 clearing Tile16 0x002C fence.",
        ),
        setup=_setup_epona_ranch_ride_jump,
        runner=_run_epona_ranch_ride_jump,
    ),
    "wayward_malon_cart": Beta1Recipe(
        name="wayward_malon_cart",
        title="Wayward Villagers: Malon & Lon Lon Milk Cart (OW $23)",
        area=OW23_PLAZA_AREA,
        status="beta1",
        summary="Midday OW $23 Wayward Plaza showcase of Milk Cart ($00) and Malon ($01); disabled Peddler/Carpenter excluded.",
        invariants=(
            "Sets SideQuest2 |= 0x01 and TimeHours=12 on OW $23 plaza.",
            "Verifies active Milk Cart ($00) and Malon ($01) sprites; rejects disabled subtypes $02 and $04.",
        ),
        setup=_setup_wayward_malon_cart,
        runner=_run_wayward_malon_cart,
    ),
}


def get_recipe(name: str) -> Beta1Recipe:
    """Resolve a Beta 1 launch recipe or raise an informative error for Beta 2 holds."""
    if name in HELD_RECIPES:
        held = HELD_RECIPES[name]
        raise PromoExecutionError(f"Recipe '{name}' is {held.status}: {held.hold_reason}")
    if name not in BETA1_RECIPES:
        valid = ", ".join(sorted(BETA1_RECIPES))
        raise PromoExecutionError(f"Unknown recipe {name!r}; Beta 1 recipes: {valid}")
    return BETA1_RECIPES[name]


def run_recipe(
    recipe_name: str,
    driver: PromoDriver,
    *,
    out_dir: Path | None = None,
) -> dict[str, Any]:
    """Execute one Beta 1 recipe (with optional AVI+WAV capture & 4x MP4 export)."""
    recipe = get_recipe(recipe_name)
    assert recipe.runner is not None

    avi_path: Path | None = None
    crop_bbox = (0, 0, 256, 224)
    if out_dir is not None:
        out_dir.mkdir(parents=True, exist_ok=True)
        avi_path = out_dir / f"{recipe.name}.avi"

    if recipe.setup is not None:
        recipe.setup(driver)

    if avi_path is not None:
        shot = driver.b.screenshot()
        if shot:
            vp_png = out_dir / f"{recipe.name}_viewport.png"
            vp_png.write_bytes(shot)
            crop_bbox = trim_black_borders_png(vp_png)
        driver.start_recording(avi_path)

    try:
        outcome = recipe.runner(driver)
    finally:
        if driver.recording_active:
            driver.stop_recording()

    export_info = None
    if avi_path is not None and avi_path.is_file():
        wav_path = avi_path.with_suffix(".wav")
        mp4_path = avi_path.with_suffix(".mp4")
        export_info = export_avi_wav_to_mp4(
            avi_path,
            wav_path if wav_path.is_file() else None,
            mp4_path,
            crop_bbox=crop_bbox,
        )

    checks = outcome.get("checks", {})
    if not all(checks.values()):
        failed = [k for k, ok in checks.items() if not ok]
        raise PromoExecutionError(f"Recipe '{recipe.name}' failed checks: {failed}")

    return {
        "name": recipe.name,
        "title": recipe.title,
        "area": f"0x{recipe.area:02X}",
        "status": recipe.status,
        "passed": True,
        "frames_recorded": driver.recorded_frames,
        "checks": checks,
        "metrics": outcome.get("metrics", {}),
        "export": export_info,
    }

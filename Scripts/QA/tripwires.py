#!/usr/bin/env python3
"""Runtime per-frame tripwires for Oracle of Secrets LakeSnes QA runs.

Detects engine crashes, wild execution, SPC hangs, OAM buffer overflows,
unexpected BGSET1 ($0AA1) or layer ($EE) mutations, and sudden HP drops.
Two opt-in rules (off by default, enabled by Scripts/QA/monkey_fuzz.py) catch
softlocks: `stuck` (Link frozen in play while the pad pushes every direction)
and `black_screen` (forced blank / zero brightness held too long).
On the first hit, stops execution cleanly, saves an emulator state, dumps
the recent 24-bit PC trail + 128 KiB WRAM snapshot, and reports the named
tripwire.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

PLAYABLE_MODULES = frozenset((0x07, 0x09, 0x0B))

# WRAM addresses checked per frame
WRAM_MODULE = 0x7E0010
WRAM_SUB = 0x7E0011
WRAM_TACT_STAIR = 0x7E0058
WRAM_HDOOR = 0x7E0062
WRAM_AREA = 0x7E008A
WRAM_ROOM = 0x7E00A0
WRAM_LAYER_EE = 0x7E00EE
WRAM_TACT_AUTO_STAIR = 0x7E02C0
WRAM_STAIR_STEP = 0x7E0464
WRAM_BGSET1 = 0x7E0AA1
WRAM_LINK_Y = 0x7E0020
WRAM_LINK_X = 0x7E0022
WRAM_MSG_SUB = 0x7E1CD8
SRAM_MAX_HP = 0x7EF36C
SRAM_CUR_HP = 0x7EF36D

# Vanilla ALTTP SPC handshake spin loop ($00:8891-$00:8894, FastROM mirror $80:8891-$80:8894)
SPC_HANDSHAKE_START = 0x008891
SPC_HANDSHAKE_END = 0x008894

# Vanilla ALTTP cold-boot WRAM zero loop ($00:87CB-$00:87E5, FastROM mirror $80:87CB-$80:87E5).
# Zeroes $0000-$1FFF in 8 x 1 KiB stripes (`STA $0800,X` at $00:87D1 writes $0BFE..$0802),
# which intentionally sweeps across the OAM buffer boundary during cold boot.
COLD_BOOT_WRAM_CLEAR_START = 0x0087CB
COLD_BOOT_WRAM_CLEAR_END = 0x0087E5

# Canonical tripwire names
TRIPWIRE_MODULE_ZERO = "module_zero"
TRIPWIRE_PC_OUT_OF_RANGE = "pc_out_of_range"
TRIPWIRE_SPC_HANDSHAKE_HANG = "spc_handshake_hang"
TRIPWIRE_AA1_CHANGED = "aa1_changed"
TRIPWIRE_OAM_OVERFLOW = "oam_overflow"
TRIPWIRE_OAM_ALLOC_OVERRUN = "oam_alloc_overrun"
TRIPWIRE_OAM_ALLOC_OVERLAP = "oam_alloc_overlap"
TRIPWIRE_EE_UNEXPECTED_CHANGE = "ee_unexpected_change"
TRIPWIRE_HP_DROP = "hp_drop"
TRIPWIRE_STUCK = "stuck"
TRIPWIRE_BLACK_SCREEN = "black_screen"

# Controller direction bits (lakesnes BUTTON_BITS: UP=4, DOWN=5, LEFT=6, RIGHT=7).
DIRECTION_BITS = {"UP": 1 << 4, "DOWN": 1 << 5, "LEFT": 1 << 6, "RIGHT": 1 << 7}

# Modules where a dark screen is part of normal flow (title/intro, attract demo,
# ending). Every other module must light the screen within the limit.
BLACK_SCREEN_EXEMPT_MODULES = frozenset((0x00, 0x14, 0x1A))


def is_known_code_pc(
    pc24: int,
    *,
    rom_bank_count: int = 64,
    extra_ranges: tuple[tuple[int, int], ...] = (),
) -> bool:
    """Return True if 24-bit SNES address lies in a known LoROM code range."""
    pc24 &= 0xFFFFFF
    for start, end in extra_ranges:
        if start <= pc24 <= end:
            return True
    bank = (pc24 >> 16) & 0xFF
    addr = pc24 & 0xFFFF
    if bank in (0x7E, 0x7F):
        return False
    if addr < 0x8000:
        return False
    lo_bank = bank & 0x7F
    if rom_bank_count > 0 and lo_bank >= rom_bank_count:
        return False
    return True


def is_spc_handshake_pc(pc24: int) -> bool:
    """Return True if PC is inside the vanilla SPC handshake spin ($00/$80:8891-8894)."""
    masked = pc24 & 0x7FFFFF
    return SPC_HANDSHAKE_START <= masked <= SPC_HANDSHAKE_END


def is_cold_boot_wram_clear_pc(pc24: int) -> bool:
    """Return True if PC is inside vanilla ALTTP's cold-boot WRAM zero loop ($00/$80:87CB-87E5)."""
    masked = pc24 & 0x7FFFFF
    return COLD_BOOT_WRAM_CLEAR_START <= masked <= COLD_BOOT_WRAM_CLEAR_END


@dataclass
class TripwireConfig:
    enable_module_zero: bool = True
    enable_pc_range: bool = True
    enable_spc_hang: bool = True
    spc_hang_frames: int = 60
    enable_aa1_change: bool = True
    allow_aa1_change_on_transition: bool = True
    enable_oam_overflow: bool = True
    # Sprite OAM allocator windows (gauntlet shim): two allocations in one
    # sprite frame overlapping (vanilla's full-region backup offsets), and,
    # opt-in, a STA ($90/$92),Y past the bytes $0DBB0A handed out at that base.
    # Overrun stays opt-in (OOS_TRIPWIRE_OAM_OVERRUN=1; oam_alloc_sweep.py
    # always enables it) until the known per-sprite overruns are fixed:
    # HylianGuard $41 / IntroPatrol / soldier $42 change $0E40 after
    # Sprite_TimersAndOAM allocated (handoffs/horse_oam_20261208/HANDOFF.md).
    enable_oam_alloc: bool = True
    enable_oam_alloc_overrun: bool = field(
        default_factory=lambda: os.environ.get("OOS_TRIPWIRE_OAM_OVERRUN") == "1")
    enable_ee_change: bool = True
    enable_hp_drop: bool = True
    max_hp_drop: int = 16  # 16 = 2 full hearts (8 = 1 heart)
    # Softlock: Link's position, module/sub, room and area are unchanged for
    # `stuck_frames` settled play frames (module $07/$09/$0B, sub 0, no text
    # box) while the controller held each of Up/Down/Left/Right for at least
    # `stuck_min_dir_frames` frames. Frames without a known input mask never
    # count, so runners that do not report input cannot trip it. 1200 frames
    # (20 s) is well beyond any scripted freeze seen in normal play.
    enable_stuck: bool = False
    stuck_frames: int = 1200
    stuck_min_dir_frames: int = 16
    # Black screen: forced blank or INIDISP brightness 0 for more than
    # `black_screen_frames` consecutive frames after leaving the title, outside
    # BLACK_SCREEN_EXEMPT_MODULES. Room/area loads blank for well under 120
    # frames; 900 frames (15 s) leaves a wide margin for long fades.
    enable_black_screen: bool = False
    black_screen_frames: int = 900
    rom_bank_count: int = 64
    extra_code_ranges: tuple[tuple[int, int], ...] = ()
    dump_dir: Path | None = None
    save_screenshot: bool = True
    raise_on_hit: bool = False


@dataclass
class FrameSnapshot:
    frame: int
    module: int
    sub: int = 0
    room: int = 0
    area: int = 0
    pc: int = 0x008034
    wild_pc: int = 0
    spc_wait_ops: int = 0
    active_ops: int = 0
    aa1: int = 0
    oam_overflow_pc: int = 0
    oam_overflow_addr: int = 0
    oam_index_written: int | None = None
    oam_alloc_overrun_pc: int = 0
    oam_alloc_overrun_addr: int = 0
    oam_alloc_overrun_base: int = 0
    oam_alloc_overrun_size: int = 0
    oam_alloc_overlap_base: int = 0
    oam_alloc_overlap_size: int = 0
    oam_alloc_overlap_with: int = 0
    oam_alloc_overlap_with_size: int = 0
    oam_alloc_overlap_sprite: int = 0
    oam_alloc_overrun_sprite: int = 0
    oam_alloc_overrun_e40: int = 0
    oam_alloc_overlap_caller: int = 0
    oam_alloc_overlap_with_caller: int = 0
    oam_alloc_overrun_caller: int = 0
    ee: int = 0
    tact_stair: int = 0
    tact_auto_stair: int = 0
    stair_step: int = 0
    hdoor: int = 0
    hp: int = 0
    max_hp: int = 0
    # Optional inputs for the stuck / black-screen rules (None = unknown).
    link_x: int | None = None
    link_y: int | None = None
    msg_sub: int = 0
    input_mask: int | None = None
    forced_blank: bool | None = None
    brightness: int | None = None


@dataclass
class TripwireHit:
    name: str
    frame: int
    reason: str
    details: dict[str, Any] = field(default_factory=dict)
    artifacts: dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "frame": self.frame,
            "reason": self.reason,
            "details": self.details,
            "artifacts": self.artifacts,
        }


class TripwireTriggered(RuntimeError):
    """Optional exception raised on first tripwire hit when raise_on_hit=True."""

    def __init__(self, hit: TripwireHit):
        super().__init__(f"[{hit.name}] frame {hit.frame}: {hit.reason}")
        self.hit = hit


class TripwireMonitor:
    """Stateful per-frame tripwire evaluator and first-hit artifact dumper."""

    def __init__(self, config: TripwireConfig | None = None):
        self.config = config or TripwireConfig()
        self.first_hit: TripwireHit | None = None
        self._prev: FrameSnapshot | None = None
        self._has_left_title: bool = False
        self._spc_hang_streak: int = 0
        self.frames_checked: int = 0
        self._stuck_key: tuple[int, ...] | None = None
        self._stuck_streak: int = 0
        self._stuck_dir_frames: dict[str, int] = {}
        self._black_streak: int = 0

    @property
    def tripped(self) -> bool:
        return self.first_hit is not None

    def reset(self) -> None:
        """Reset all tracking state including any latched hit."""
        self.first_hit = None
        self._prev = None
        self._has_left_title = False
        self._spc_hang_streak = 0
        self.frames_checked = 0
        self._reset_stuck()
        self._black_streak = 0

    def _reset_stuck(self) -> None:
        self._stuck_key = None
        self._stuck_streak = 0
        self._stuck_dir_frames = {name: 0 for name in DIRECTION_BITS}

    def notify_discontinuity(self) -> None:
        """Clear previous-frame baselines after a state load or manual warp."""
        self._prev = None
        self._spc_hang_streak = 0
        self._reset_stuck()
        self._black_streak = 0

    def _stuck_eligible(self, cur: FrameSnapshot) -> bool:
        return (
            cur.module in PLAYABLE_MODULES
            and cur.sub == 0
            and cur.msg_sub == 0
            and cur.link_x is not None
            and cur.link_y is not None
            and cur.input_mask is not None
        )

    def _update_stuck(self, cur: FrameSnapshot) -> TripwireHit | None:
        cfg = self.config
        if not self._stuck_eligible(cur):
            self._reset_stuck()
            return None
        key = (cur.module, cur.sub, cur.room, cur.area, cur.link_x, cur.link_y)
        if key != self._stuck_key:
            self._reset_stuck()
            self._stuck_key = key
        self._stuck_streak += 1
        for name, bit in DIRECTION_BITS.items():
            if cur.input_mask & bit:
                self._stuck_dir_frames[name] += 1
        if self._stuck_streak < cfg.stuck_frames:
            return None
        if min(self._stuck_dir_frames.values()) < cfg.stuck_min_dir_frames:
            return None
        return TripwireHit(
            name=TRIPWIRE_STUCK,
            frame=cur.frame,
            reason=(
                f"Link frozen at ({cur.link_x},{cur.link_y}) in module ${cur.module:02X} "
                f"for {self._stuck_streak} frames while every direction was held"
            ),
            details={
                "streak_frames": self._stuck_streak,
                "limit_frames": cfg.stuck_frames,
                "direction_frames": dict(self._stuck_dir_frames),
                "link_x": cur.link_x,
                "link_y": cur.link_y,
                "module": cur.module,
                "sub": cur.sub,
                "room": cur.room,
                "area": cur.area,
                "pc": f"${cur.pc:06X}",
            },
        )

    def _update_black_screen(self, cur: FrameSnapshot) -> TripwireHit | None:
        cfg = self.config
        if cur.forced_blank is None and cur.brightness is None:
            self._black_streak = 0
            return None
        dark = bool(cur.forced_blank) or cur.brightness == 0
        if not dark or not self._has_left_title or cur.module in BLACK_SCREEN_EXEMPT_MODULES:
            self._black_streak = 0
            return None
        self._black_streak += 1
        if self._black_streak <= cfg.black_screen_frames:
            return None
        return TripwireHit(
            name=TRIPWIRE_BLACK_SCREEN,
            frame=cur.frame,
            reason=(
                f"Screen black (forced_blank={bool(cur.forced_blank)}, brightness={cur.brightness}) "
                f"for {self._black_streak} frames (limit {cfg.black_screen_frames})"
            ),
            details={
                "streak_frames": self._black_streak,
                "limit_frames": cfg.black_screen_frames,
                "module": cur.module,
                "sub": cur.sub,
                "room": cur.room,
                "area": cur.area,
                "pc": f"${cur.pc:06X}",
            },
        )

    def _is_settled_same_context(self, prev: FrameSnapshot, cur: FrameSnapshot) -> bool:
        return (
            cur.module in PLAYABLE_MODULES
            and prev.module == cur.module
            and cur.sub == 0
            and prev.sub == 0
            and cur.room == prev.room
            and cur.area == prev.area
        )

    def _has_stair_or_door_event(self, prev: FrameSnapshot, cur: FrameSnapshot) -> bool:
        if not self._is_settled_same_context(prev, cur):
            return True
        return any(
            v != 0
            for v in (
                cur.tact_stair,
                prev.tact_stair,
                cur.tact_auto_stair,
                prev.tact_auto_stair,
                cur.stair_step,
                prev.stair_step,
                cur.hdoor,
                prev.hdoor,
            )
        )

    def _in_spc_handshake(self, cur: FrameSnapshot) -> bool:
        if is_spc_handshake_pc(cur.pc):
            return True
        if cur.active_ops > 0 and cur.spc_wait_ops > 0:
            return cur.spc_wait_ops * 2 >= cur.active_ops
        return False

    def check_frame(self, cur: FrameSnapshot) -> TripwireHit | None:
        """Evaluate all enabled tripwire rules on a single FrameSnapshot."""
        if self.first_hit is not None:
            return None

        cfg = self.config
        prev = self._prev
        self.frames_checked += 1

        if cur.module != 0x00:
            self._has_left_title = True

        hit: TripwireHit | None = None

        # 1. Module ($10) -> $00 outside title
        if hit is None and cfg.enable_module_zero:
            if self._has_left_title and cur.module == 0x00:
                hit = TripwireHit(
                    name=TRIPWIRE_MODULE_ZERO,
                    frame=cur.frame,
                    reason=(
                        f"Module ($10) dropped to $00 outside title "
                        f"(prev_module=${prev.module:02X})" if prev else
                        "Module ($10) dropped to $00 outside title"
                    ),
                    details={
                        "module": cur.module,
                        "prev_module": prev.module if prev else None,
                        "room": cur.room,
                        "area": cur.area,
                        "pc": f"${cur.pc:06X}",
                    },
                )

        # 2a. PC outside known code ranges
        if hit is None and cfg.enable_pc_range:
            bad_pc: int | None = None
            if cur.wild_pc != 0 and not is_known_code_pc(
                cur.wild_pc,
                rom_bank_count=cfg.rom_bank_count,
                extra_ranges=cfg.extra_code_ranges,
            ):
                bad_pc = cur.wild_pc
            elif not is_known_code_pc(
                cur.pc,
                rom_bank_count=cfg.rom_bank_count,
                extra_ranges=cfg.extra_code_ranges,
            ):
                bad_pc = cur.pc
            if bad_pc is not None:
                hit = TripwireHit(
                    name=TRIPWIRE_PC_OUT_OF_RANGE,
                    frame=cur.frame,
                    reason=f"PC ${bad_pc:06X} outside known LoROM code ranges",
                    details={
                        "bad_pc": f"${bad_pc:06X}",
                        "end_pc": f"${cur.pc:06X}",
                        "rom_bank_count": cfg.rom_bank_count,
                        "module": cur.module,
                        "room": cur.room,
                    },
                )

        # 2b. Stuck in SPC handshake $00:8891-8894 for > spc_hang_frames
        if hit is None and cfg.enable_spc_hang:
            if self._in_spc_handshake(cur):
                self._spc_hang_streak += 1
                if self._spc_hang_streak > cfg.spc_hang_frames:
                    hit = TripwireHit(
                        name=TRIPWIRE_SPC_HANDSHAKE_HANG,
                        frame=cur.frame,
                        reason=(
                            f"Stuck in SPC handshake $00:8891-8894 for "
                            f"{self._spc_hang_streak} frames (limit {cfg.spc_hang_frames})"
                        ),
                        details={
                            "streak_frames": self._spc_hang_streak,
                            "limit_frames": cfg.spc_hang_frames,
                            "pc": f"${cur.pc:06X}",
                            "spc_wait_ops": cur.spc_wait_ops,
                            "active_ops": cur.active_ops,
                            "module": cur.module,
                            "room": cur.room,
                        },
                    )
            else:
                self._spc_hang_streak = 0

        # 3. $0AA1 (BGSET1) change
        if hit is None and cfg.enable_aa1_change and prev is not None:
            if cur.aa1 != prev.aa1:
                allowed = cfg.allow_aa1_change_on_transition and not self._is_settled_same_context(prev, cur)
                if not allowed:
                    hit = TripwireHit(
                        name=TRIPWIRE_AA1_CHANGED,
                        frame=cur.frame,
                        reason=f"BGSET1 ($0AA1) changed ${prev.aa1:02X} -> ${cur.aa1:02X}",
                        details={
                            "prev_aa1": prev.aa1,
                            "aa1": cur.aa1,
                            "module": cur.module,
                            "sub": cur.sub,
                            "room": cur.room,
                            "area": cur.area,
                        },
                    )

        # 4. OAM index write past slot 127
        if hit is None and cfg.enable_oam_overflow:
            cold_boot_clear = (
                not self._has_left_title
                and cur.module == 0x00
                and cur.oam_overflow_pc != 0
                and is_cold_boot_wram_clear_pc(cur.oam_overflow_pc)
            )
            if cur.oam_overflow_pc != 0 and not cold_boot_clear:
                hit = TripwireHit(
                    name=TRIPWIRE_OAM_OVERFLOW,
                    frame=cur.frame,
                    reason=(
                        f"OAM write past slot 127 at PC ${cur.oam_overflow_pc:06X} "
                        f"-> WRAM ${cur.oam_overflow_addr:04X}"
                    ),
                    details={
                        "oam_overflow_pc": f"${cur.oam_overflow_pc:06X}",
                        "oam_overflow_addr": f"${cur.oam_overflow_addr:04X}",
                        "module": cur.module,
                        "room": cur.room,
                    },
                )
            elif cur.oam_index_written is not None and cur.oam_index_written > 127:
                hit = TripwireHit(
                    name=TRIPWIRE_OAM_OVERFLOW,
                    frame=cur.frame,
                    reason=f"OAM index write past slot 127 (slot {cur.oam_index_written})",
                    details={
                        "oam_index_written": cur.oam_index_written,
                        "module": cur.module,
                        "room": cur.room,
                    },
                )

        # 4b. Sprite OAM allocation windows (shim-only; zero when not reported)
        if hit is None and cfg.enable_oam_alloc and self._has_left_title:
            if cur.oam_alloc_overrun_pc != 0 and cfg.enable_oam_alloc_overrun:
                hit = TripwireHit(
                    name=TRIPWIRE_OAM_ALLOC_OVERRUN,
                    frame=cur.frame,
                    reason=(
                        f"OAM write past its allocation at PC ${cur.oam_alloc_overrun_pc:06X} -> "
                        f"${cur.oam_alloc_overrun_addr:04X} (window ${cur.oam_alloc_overrun_base:04X}"
                        f"+{cur.oam_alloc_overrun_size} B; sprite ${cur.oam_alloc_overrun_sprite >> 8:02X}"
                        f" slot {cur.oam_alloc_overrun_sprite & 0xFF}, $0E40=${cur.oam_alloc_overrun_e40:02X},"
                        f" window from ${cur.oam_alloc_overrun_caller:06X})"
                    ),
                    details={
                        "pc": f"${cur.oam_alloc_overrun_pc:06X}",
                        "addr": f"${cur.oam_alloc_overrun_addr:04X}",
                        "base": f"${cur.oam_alloc_overrun_base:04X}",
                        "size": cur.oam_alloc_overrun_size,
                        "sprite_type": cur.oam_alloc_overrun_sprite >> 8,
                        "sprite_slot": cur.oam_alloc_overrun_sprite & 0xFF,
                        "e40": cur.oam_alloc_overrun_e40,
                        "window_caller": f"${cur.oam_alloc_overrun_caller:06X}",
                        "module": cur.module,
                        "room": cur.room,
                        "area": cur.area,
                    },
                )
            elif cur.oam_alloc_overlap_size != 0:
                spr = cur.oam_alloc_overlap_sprite
                hit = TripwireHit(
                    name=TRIPWIRE_OAM_ALLOC_OVERLAP,
                    frame=cur.frame,
                    reason=(
                        f"OAM allocation ${cur.oam_alloc_overlap_base:03X}+{cur.oam_alloc_overlap_size} "
                        f"overlaps ${cur.oam_alloc_overlap_with:03X}+{cur.oam_alloc_overlap_with_size} "
                        f"(sprite ${spr >> 8:02X} slot {spr & 0xFF}; callers ${cur.oam_alloc_overlap_caller:06X}"
                        f" vs ${cur.oam_alloc_overlap_with_caller:06X})"
                    ),
                    details={
                        "base": cur.oam_alloc_overlap_base,
                        "size": cur.oam_alloc_overlap_size,
                        "with": cur.oam_alloc_overlap_with,
                        "with_size": cur.oam_alloc_overlap_with_size,
                        "sprite_type": spr >> 8,
                        "sprite_slot": spr & 0xFF,
                        "caller": f"${cur.oam_alloc_overlap_caller:06X}",
                        "with_caller": f"${cur.oam_alloc_overlap_with_caller:06X}",
                        "module": cur.module,
                        "room": cur.room,
                        "area": cur.area,
                    },
                )

        # 5. $EE change without a stair/door event
        if hit is None and cfg.enable_ee_change and prev is not None:
            if cur.ee != prev.ee and not self._has_stair_or_door_event(prev, cur):
                hit = TripwireHit(
                    name=TRIPWIRE_EE_UNEXPECTED_CHANGE,
                    frame=cur.frame,
                    reason=f"Layer ($EE) changed {prev.ee} -> {cur.ee} without stair/door event",
                    details={
                        "prev_ee": prev.ee,
                        "ee": cur.ee,
                        "module": cur.module,
                        "sub": cur.sub,
                        "room": cur.room,
                        "area": cur.area,
                    },
                )

        # 6. HP drop > configurable threshold
        if hit is None and cfg.enable_hp_drop and prev is not None:
            if (
                cur.module in PLAYABLE_MODULES
                and prev.module in PLAYABLE_MODULES
                and prev.hp > 0
                and cur.hp < prev.hp
                and (prev.max_hp == cur.max_hp or prev.max_hp == 0)
            ):
                drop = prev.hp - cur.hp
                if drop > cfg.max_hp_drop:
                    hit = TripwireHit(
                        name=TRIPWIRE_HP_DROP,
                        frame=cur.frame,
                        reason=f"HP dropped by {drop} ({prev.hp} -> {cur.hp}, threshold {cfg.max_hp_drop})",
                        details={
                            "prev_hp": prev.hp,
                            "hp": cur.hp,
                            "drop": drop,
                            "threshold": cfg.max_hp_drop,
                            "max_hp": cur.max_hp,
                            "module": cur.module,
                            "room": cur.room,
                        },
                    )

        # 7. Softlock: Link frozen while the pad pushes every direction (opt-in)
        if cfg.enable_stuck:
            stuck_hit = self._update_stuck(cur)
            if hit is None:
                hit = stuck_hit

        # 8. Black screen held too long (opt-in)
        if cfg.enable_black_screen:
            black_hit = self._update_black_screen(cur)
            if hit is None:
                hit = black_hit

        self._prev = cur
        if hit is not None:
            self.first_hit = hit
        return hit

    def dump_hit_artifacts(
        self,
        rt: Any,
        hit: TripwireHit,
        out_dir: Path,
    ) -> dict[str, str]:
        """Save state, PC trail, WRAM snapshot, and JSON report for a tripwire hit."""
        out_dir.mkdir(parents=True, exist_ok=True)
        artifacts: dict[str, str] = {}

        # 1. Save emulator state
        state_path = out_dir / f"tripwire_{hit.name}_f{hit.frame}.lssf"
        state_path.write_bytes(rt.save_state())
        artifacts["state"] = str(state_path)

        # 2. Dump full 128 KiB WRAM snapshot ($7E0000-$7FFFFF)
        wram_path = out_dir / f"tripwire_{hit.name}_f{hit.frame}_wram.bin"
        wram_path.write_bytes(rt.read_wram_block(0x7E0000, 0x20000))
        artifacts["wram"] = str(wram_path)

        # 3. Dump PC trail (oldest -> newest) with resolved symbols
        pc_trail_raw: list[int] = rt.pc_trail() if hasattr(rt, "pc_trail") else []
        sym_index = getattr(rt, "sym_index", None)
        pc_trail_entries = [
            {
                "pc": f"${pc:06X}",
                "symbol": sym_index.resolve(pc) if sym_index is not None else f"${pc:06X}",
            }
            for pc in pc_trail_raw
        ]
        trail_path = out_dir / f"tripwire_{hit.name}_f{hit.frame}_pc_trail.json"
        trail_path.write_text(
            json.dumps(
                {
                    "tripwire": hit.name,
                    "frame": hit.frame,
                    "count": len(pc_trail_entries),
                    "trail": pc_trail_entries,
                },
                indent=2,
            ) + "\n",
            encoding="utf-8",
        )
        artifacts["pc_trail"] = str(trail_path)

        # 4. Optional PNG screenshot
        if self.config.save_screenshot and hasattr(rt, "save_screenshot"):
            shot_path = out_dir / f"tripwire_{hit.name}_f{hit.frame}.png"
            rt.save_screenshot(shot_path)
            artifacts["screenshot"] = str(shot_path)

        # 5. Summary JSON report
        cpu = rt.cpu_state() if hasattr(rt, "cpu_state") else {}
        report_path = out_dir / f"tripwire_{hit.name}_f{hit.frame}_report.json"
        hit.artifacts = artifacts
        report_payload = {
            "hit": hit.to_dict(),
            "cpu": cpu,
            "wram_summary": {
                "module": rt.u8(WRAM_MODULE),
                "sub": rt.u8(WRAM_SUB),
                "room": rt.u16(WRAM_ROOM),
                "area": rt.u8(WRAM_AREA),
                "ee": rt.u8(WRAM_LAYER_EE),
                "aa1": rt.u8(WRAM_BGSET1),
                "hp": rt.u8(SRAM_CUR_HP),
                "max_hp": rt.u8(SRAM_MAX_HP),
            },
            "pc_trail_tail": pc_trail_entries[-16:],
        }
        report_path.write_text(json.dumps(report_payload, indent=2) + "\n", encoding="utf-8")
        artifacts["report"] = str(report_path)
        hit.artifacts = artifacts
        return artifacts

    def check_runtime(self, rt: Any, stats: Any = None) -> TripwireHit | None:
        """Read current frame state from a LakeSnesRuntime and evaluate tripwires."""
        if self.first_hit is not None:
            return None

        if stats is not None and hasattr(stats, "end_pc"):
            end_pc = int(stats.end_pc)
            wild_pc = int(getattr(stats, "wild_pc", 0))
            spc_wait_ops = int(getattr(stats, "spc_wait_ops", 0))
            active_ops = int(getattr(stats, "active_ops", 0))
            oam_overflow_pc = int(getattr(stats, "oam_overflow_pc", 0))
            oam_overflow_addr = int(getattr(stats, "oam_overflow_addr", 0))
            forced_blank = bool(stats.forced_blank) if hasattr(stats, "forced_blank") else None
            brightness = int(stats.brightness) if hasattr(stats, "brightness") else None
        else:
            cpu = rt.cpu_state()
            end_pc = int(cpu["pc"])
            wild_pc = 0
            spc_wait_ops = 0
            active_ops = 0
            oam_overflow_pc = 0
            oam_overflow_addr = 0
            forced_blank = None
            brightness = None
        alloc = {
            name: int(getattr(stats, name, 0) or 0)
            for name in (
                "oam_alloc_overrun_pc", "oam_alloc_overrun_addr", "oam_alloc_overrun_base",
                "oam_alloc_overrun_size", "oam_alloc_overlap_base", "oam_alloc_overlap_size",
                "oam_alloc_overlap_with", "oam_alloc_overlap_with_size", "oam_alloc_overlap_sprite",
                "oam_alloc_overrun_sprite", "oam_alloc_overrun_e40", "oam_alloc_overlap_caller",
                "oam_alloc_overlap_with_caller", "oam_alloc_overrun_caller",
            )
        } if stats is not None else {}

        input_mask = getattr(rt, "current_input_mask", None)
        snap = FrameSnapshot(
            frame=int(getattr(rt, "frames_run", self.frames_checked + 1)),
            module=rt.u8(WRAM_MODULE),
            sub=rt.u8(WRAM_SUB),
            room=rt.u16(WRAM_ROOM),
            area=rt.u8(WRAM_AREA),
            pc=end_pc,
            wild_pc=wild_pc,
            spc_wait_ops=spc_wait_ops,
            active_ops=active_ops,
            aa1=rt.u8(WRAM_BGSET1),
            oam_overflow_pc=oam_overflow_pc,
            oam_overflow_addr=oam_overflow_addr,
            **alloc,
            ee=rt.u8(WRAM_LAYER_EE),
            tact_stair=rt.u8(WRAM_TACT_STAIR),
            tact_auto_stair=rt.u8(WRAM_TACT_AUTO_STAIR),
            stair_step=rt.u8(WRAM_STAIR_STEP),
            hdoor=rt.u8(WRAM_HDOOR),
            hp=rt.u8(SRAM_CUR_HP),
            max_hp=rt.u8(SRAM_MAX_HP),
            link_x=rt.u16(WRAM_LINK_X),
            link_y=rt.u16(WRAM_LINK_Y),
            msg_sub=rt.u8(WRAM_MSG_SUB),
            input_mask=int(input_mask) if input_mask is not None else None,
            forced_blank=forced_blank,
            brightness=brightness,
        )

        hit = self.check_frame(snap)
        if hit is not None:
            dump_dir = self.config.dump_dir or getattr(rt, "artifacts_dir", None)
            if dump_dir is not None:
                self.dump_hit_artifacts(rt, hit, Path(dump_dir))
            if self.config.raise_on_hit:
                raise TripwireTriggered(hit)
        return hit


# --- Runner wiring -----------------------------------------------------------
# Runners (lakesnes_gauntlet, campaign_play, campaign_replay) expose
# `--tripwires`; receipts always record whether they were on, and a hit fails
# the run. An empty "last tripwire" column must never read as "clean" when the
# monitor was simply off.


def add_cli_flag(parser: Any) -> None:
    parser.add_argument(
        "--tripwires",
        action="store_true",
        help="Attach runtime tripwires (crash/wild PC/SPC hang/OAM/HP); a hit fails the run",
    )


def make_monitor(enabled: bool, *, dump_dir: Path | None = None) -> TripwireMonitor | None:
    if not enabled:
        return None
    return TripwireMonitor(TripwireConfig(dump_dir=dump_dir))


def receipt_summary(monitor: TripwireMonitor | None) -> dict[str, Any]:
    """Receipt block: `{"tripwires": "off"}` or the on-state with any first hit."""
    if monitor is None:
        return {"tripwires": "off"}
    return {
        "tripwires": "on",
        "frames_checked": monitor.frames_checked,
        "hit": monitor.first_hit.to_dict() if monitor.first_hit is not None else None,
    }


def tripped(monitor: TripwireMonitor | None) -> bool:
    return monitor is not None and monitor.first_hit is not None

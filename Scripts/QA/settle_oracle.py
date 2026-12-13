#!/usr/bin/env python3
"""Shared settle oracle for Oracle dungeon proofs.

Polls module/sub/bright/room until the camera is playable-settled, or classifies
a failure mode. Ban silent force-sub0: diagnostic force-sub0 cannot prove climb/door.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Iterable, Sequence

SCHEMA_ID = "oos.settle_oracle.v1"

MODULE_UNDERWORLD = 0x07
MODULE_OVERWORLD = 0x09
MODULE_FILE_SELECT = 0x01
MODULE_SPAWN_UI = 0x1B  # decimal 27
PLAYABLE_MODULES = frozenset({0x07, 0x09, 0x0B})
FADE_SUBMODULES = frozenset({0x0F, 0x15, 0x21})
DEFAULT_STABLE_FRAMES = 8
DEFAULT_MAX_FRAMES = 720
DEFAULT_FADE_STALL_FRAMES = 180


class SettleClass(str, Enum):
    SETTLED = "settled"
    FADE_STALL = "fade_stall"
    WRONG_ROOM = "wrong_room"
    FILE_SELECT = "file_select"
    MOD_1B = "mod_1b"
    MODULE_27 = "module_27"  # alias of mod_1b (decimal naming)
    TIMEOUT = "timeout"
    FORCE_SUB0_DIAGNOSTIC = "force_sub0_diagnostic"
    NOT_SETTLED = "not_settled"


@dataclass
class Sample:
    module: int
    submodule: int
    bright: int
    room: int | None = None
    indoors: int | None = None
    frame: int | None = None

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "Sample":
        sub = raw.get("submodule", raw.get("sub"))
        bright = raw.get("bright", raw.get("brightness"))
        return cls(
            module=int(raw["module"]),
            submodule=int(sub),
            bright=int(bright),
            room=None if raw.get("room") is None and raw.get("room_id") is None
            else int(raw.get("room", raw.get("room_id"))),
            indoors=None if raw.get("indoors") is None else int(raw["indoors"]),
            frame=None if raw.get("frame") is None else int(raw["frame"]),
        )


@dataclass
class SettleResult:
    settle_class: SettleClass
    ok: bool
    frames_waited: int
    stable_frames: int
    timeline: list[dict[str, Any]] = field(default_factory=list)
    final: Sample | None = None
    reason: str = ""
    force_sub0_mode: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema": SCHEMA_ID,
            "settle_class": self.settle_class.value,
            "ok": self.ok,
            "frames_waited": self.frames_waited,
            "stable_frames": self.stable_frames,
            "timeline": self.timeline,
            "final": None if self.final is None else {
                "module": self.final.module,
                "submodule": self.final.submodule,
                "bright": self.final.bright,
                "room": self.final.room,
                "indoors": self.final.indoors,
                "frame": self.final.frame,
            },
            "reason": self.reason,
            "force_sub0_mode": self.force_sub0_mode,
        }


def is_settled_playable_state(
    module: int,
    sub: int,
    bright: int,
    *,
    msg_sub: int | None = None,
    quiet_message: bool = False,
    playable_modules: Iterable[int] | None = None,
) -> bool:
    """Return True iff WRAM ($7E0010/$7E0011/$7E0013[, $7E1CD8]) is a settled playable frame.

    When ``quiet_message`` is True, ``msg_sub`` must also be 0 (not None).
    """
    modules = PLAYABLE_MODULES if playable_modules is None else playable_modules
    if module not in modules:
        return False
    if sub != 0 or bright != 0x0F:
        return False
    if quiet_message and msg_sub != 0:
        return False
    return True


def is_playable_settled(
    sample: Sample,
    *,
    expected_room: int | None = None,
    require_indoors: bool | None = None,
) -> bool:
    if not is_settled_playable_state(sample.module, sample.submodule, sample.bright):
        return False
    if expected_room is not None and sample.room != expected_room:
        return False
    if require_indoors is True and sample.indoors is not None and sample.indoors == 0:
        return False
    if require_indoors is False and sample.indoors is not None and sample.indoors != 0:
        return False
    return True


def classify_sample(
    sample: Sample,
    *,
    expected_room: int | None = None,
    frames_in_state: int = 0,
    fade_stall_frames: int = DEFAULT_FADE_STALL_FRAMES,
    force_sub0_mode: bool = False,
) -> SettleClass:
    if force_sub0_mode:
        return SettleClass.FORCE_SUB0_DIAGNOSTIC
    if sample.module == MODULE_FILE_SELECT or sample.module in (0x00, 0x02, 0x04):
        # 0x00/0x02/0x04 cover intro/title/file-adjacent boots agents mistake for settle
        if sample.module == MODULE_FILE_SELECT or sample.module == 0x02:
            return SettleClass.FILE_SELECT
    if sample.module == MODULE_SPAWN_UI:
        return SettleClass.MOD_1B
    if expected_room is not None and sample.room is not None and sample.room != expected_room:
        if is_playable_settled(sample, expected_room=None):
            return SettleClass.WRONG_ROOM
    if (
        sample.submodule in FADE_SUBMODULES
        and frames_in_state >= fade_stall_frames
    ):
        return SettleClass.FADE_STALL
    if is_playable_settled(sample, expected_room=expected_room):
        return SettleClass.SETTLED
    return SettleClass.NOT_SETTLED


def _timeline_row(sample: Sample, settle_class: SettleClass) -> dict[str, Any]:
    return {
        "module": sample.module,
        "submodule": sample.submodule,
        "bright": sample.bright,
        "room": sample.room,
        "indoors": sample.indoors,
        "frame": sample.frame,
        "class": settle_class.value,
    }


def wait_until_settled(
    samples: Iterable[Sample] | Callable[[], Sample],
    *,
    expected_room: int | None = None,
    require_indoors: bool | None = None,
    stable_frames: int = DEFAULT_STABLE_FRAMES,
    max_frames: int = DEFAULT_MAX_FRAMES,
    fade_stall_frames: int = DEFAULT_FADE_STALL_FRAMES,
    force_sub0_mode: bool = False,
) -> SettleResult:
    """Consume samples (iterator or poller) until settled or a failure class wins."""
    timeline: list[dict[str, Any]] = []
    stable = 0
    frames = 0
    last_key: tuple[int, int] | None = None
    frames_in_modsub = 0
    final: Sample | None = None

    iterator: Sequence[Sample] | None = None
    if not callable(samples):
        iterator = list(samples)

    idx = 0
    while frames < max_frames:
        if iterator is not None:
            if idx >= len(iterator):
                break
            sample = iterator[idx]
            idx += 1
        else:
            raw = samples()  # type: ignore[operator]
            sample = raw if isinstance(raw, Sample) else Sample.from_dict(raw)

        frames += 1
        final = sample
        key = (sample.module, sample.submodule)
        if key != last_key:
            last_key = key
            frames_in_modsub = 1
        else:
            frames_in_modsub += 1

        sc = classify_sample(
            sample,
            expected_room=expected_room,
            frames_in_state=frames_in_modsub,
            fade_stall_frames=fade_stall_frames,
            force_sub0_mode=force_sub0_mode,
        )
        timeline.append(_timeline_row(sample, sc))

        if sc in (
            SettleClass.FADE_STALL,
            SettleClass.FILE_SELECT,
            SettleClass.MOD_1B,
            SettleClass.WRONG_ROOM,
        ):
            alias = SettleClass.MODULE_27 if sc == SettleClass.MOD_1B else sc
            return SettleResult(
                settle_class=alias if sc == SettleClass.MOD_1B else sc,
                ok=False,
                frames_waited=frames,
                stable_frames=stable,
                timeline=timeline,
                final=sample,
                reason=f"{sc.value} at mod=0x{sample.module:02X} sub=0x{sample.submodule:02X}",
                force_sub0_mode=force_sub0_mode,
            )

        if force_sub0_mode:
            # Diagnostic mode may observe "settled" but never reports ok for proofs.
            if is_playable_settled(
                sample, expected_room=expected_room, require_indoors=require_indoors
            ):
                stable += 1
                if stable >= stable_frames:
                    return SettleResult(
                        settle_class=SettleClass.FORCE_SUB0_DIAGNOSTIC,
                        ok=False,
                        frames_waited=frames,
                        stable_frames=stable,
                        timeline=timeline,
                        final=sample,
                        reason="force-sub0 diagnostic cannot prove climb/door",
                        force_sub0_mode=True,
                    )
            else:
                stable = 0
            continue

        if is_playable_settled(
            sample, expected_room=expected_room, require_indoors=require_indoors
        ):
            stable += 1
            if stable >= stable_frames:
                return SettleResult(
                    settle_class=SettleClass.SETTLED,
                    ok=True,
                    frames_waited=frames,
                    stable_frames=stable,
                    timeline=timeline,
                    final=sample,
                    reason="settled",
                    force_sub0_mode=False,
                )
        else:
            stable = 0

    reason = "timeout"
    sc = SettleClass.TIMEOUT
    if final is not None:
        if final.module == MODULE_SPAWN_UI:
            sc = SettleClass.MODULE_27
            reason = "timeout in module 0x1B"
        elif final.submodule in FADE_SUBMODULES:
            sc = SettleClass.FADE_STALL
            reason = f"timeout in fade sub=0x{final.submodule:02X}"
        elif final.module == MODULE_FILE_SELECT or final.module == 0x02:
            sc = SettleClass.FILE_SELECT
            reason = "timeout on file select"
    return SettleResult(
        settle_class=sc,
        ok=False,
        frames_waited=frames,
        stable_frames=stable,
        timeline=timeline,
        final=final,
        reason=reason,
        force_sub0_mode=force_sub0_mode,
    )


def reject_force_sub0_for_proof(
    *,
    force_sub0_mode: bool,
    climb_proven: bool = False,
    door_crossed: bool = False,
) -> str | None:
    """Return an error string if diagnostic force-sub0 tries to claim a proof bit."""
    if not force_sub0_mode:
        return None
    if climb_proven or door_crossed:
        return "force-sub0 diagnostic mode cannot set climb_proven or door_crossed"
    return None

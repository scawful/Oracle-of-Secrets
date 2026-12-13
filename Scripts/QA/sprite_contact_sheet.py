#!/usr/bin/env python3
"""Sprite contact sheets from live OAM poses (read-only QA tool).

Observes a sprite on the current cartridge via LakeSnes, captures its distinct
OAM poses over N frames (in each placed palette/area context), and emits >=3x
nearest-neighbor contact sheets with:
  - exact 4bpp VRAM + CGRAM OAM tile decoding (SNES priority order)
  - proximity + connected-component OAM grouping around each live sprite slot
    (ALTTP does not retain per-slot OAM reservation ranges in WRAM)
  - sprite hitbox overlay from Core/sprite_functions.asm ($0F60 / $0F70)
  - Link rendered beside every pose at 1:1 scale with aligned baseline & 8x8 hurtbox
  - per-build manifest.json with canonical pose hashes and offline manifest diff

Capture modes & AGENTS.md qualification rules:
  - Default `--mode visit` observes live sprites only (never clears sprite slots
    or spawns fixtures).
  - `--cold-boot --tape <tape.json>` with `--mode visit` explicitly loads an
    all-zero 8 KiB SRAM buffer, boots from blank SRAM, replays a non-empty
    input tape (single context only), waits for the first settled playable frame
    (via `LakeSnesRuntime.is_settled_playable`),
    and verifies live WRAM scope/location against the target context
    (`evidence_class="earned_play"`, `baseline_eligible=true`). A failed blank
    SRAM load (`diagnostic_cold_boot_sram_not_loaded`), missing/empty tape,
    unplaced contexts, an unsettled frame (`diagnostic_never_settled`), or a
    live room/area mismatch (`diagnostic_route_mismatch`) downgrade to
    diagnostic (`baseline_eligible=false`).
  - `--cold-boot` is mutually exclusive with `--state` and `--sram`.
  - Debug-load entry (`enter_entrance`/`load_overworld`), `--state`, `--sram`,
    and explicit `--mode spawn` (`diagnostic_spawn`) are labelled as diagnostics
    (`diagnostic=true`, `baseline_eligible=false`) and never count as graphical
    qualification evidence or feed baselines.
  - `--diff` / `--diff-against` warn when the before manifest has
    `baseline_eligible=false` and exit `2` when `--fail-on-diff` is set.

Usage:
  sprite_contact_sheet.py --sprite 0x1D --out /tmp/sheet_darknut
  sprite_contact_sheet.py --sprite 0x1D --cold-boot --tape route.json --out /tmp/sheet_earned
  sprite_contact_sheet.py --sprite 0x11 --room 0x046 --subtype 0x03 --mode spawn --out /tmp/warden_diag
  sprite_contact_sheet.py --sprite 0x1D --list-contexts [--rom CART.sfc]
  sprite_contact_sheet.py --diff old/manifest.json new/manifest.json [--fail-on-diff]

Read-only against ROMs, savestates, and the repository. Outputs go strictly
outside the repository (enforced via combat_lab.assert_outside_repo).
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, field
import hashlib
import json
import math
from pathlib import Path
import sys
import time
from typing import Any, Iterable, Sequence

from PIL import Image, ImageDraw, ImageFont

QA_DIR = Path(__file__).resolve().parent
REPO_ROOT = QA_DIR.parents[1]
for _extra in (
    QA_DIR,
    REPO_ROOT / "Scripts" / "Tools",
    REPO_ROOT / "Scripts" / "Build",
    REPO_ROOT / "Scripts" / "Generate",
    REPO_ROOT / "Scripts" / "Agents",
):
    if str(_extra) not in sys.path:
        sys.path.insert(0, str(_extra))

import combat_lab  # noqa: E402
from lakesnes_gauntlet import LakeSnesRuntime as _LakeSnesRuntime  # noqa: E402
import savestate_guard  # noqa: E402
import scene_check  # noqa: E402
from video_pixel_inspector import OamEntry  # noqa: E402

SCHEMA_MANIFEST = "oos.sprite_contact_sheet.v1"
SCHEMA_DIFF = "oos.sprite_contact_sheet_diff.v1"
OAM_ATTRIBUTION_METHOD = "proximity_connected_component"

MIN_SCALE = 3
DEFAULT_SCALE = 4
DEFAULT_FRAMES = 180
DEFAULT_STRIDE = 1
DEFAULT_COLUMNS = 4
BLANK_SRAM_SIZE = 0x2000
SETTLE_MAX_FRAMES = 240
SETTLE_STEP_FRAMES = 4
FRAME_W = combat_lab.FRAME_W
FRAME_H = combat_lab.FRAME_H
HUD_BOTTOM = scene_check.HUD_BOTTOM
NEAREST = getattr(Image, "Resampling", Image).NEAREST

# WRAM ($7E0000-$7E1FFF) context & sprite table offsets (Core/ram.asm, Core/sprite_functions.asm)
WRAM_MODULE = 0x0010
WRAM_SUB = 0x0011
WRAM_BRIGHT = 0x0013
WRAM_INDOORS = 0x001B
WRAM_AREA = 0x008A
WRAM_ROOM = 0x00A0
WRAM_SPRSET1 = 0x0AA3
WRAM_PALSPR0 = 0x0AAC
WRAM_PALSPR1 = 0x0AAD
WRAM_PALSPR2 = 0x0AAE
WRAM_PALBG = 0x0AB6

SPR_Y = 0x0D00
SPR_X = 0x0D10
SPR_YH = 0x0D20
SPR_XH = 0x0D30
SPR_ACTION = combat_lab.SPR_ACTION
SPR_STATE = 0x0DD0
SPR_ID = 0x0E20
SPR_SUBTYPE = 0x0E30
SPR_OAMCOUNT = 0x0E40
SPR_HEALTH = combat_lab.SPR_HEALTH
SPR_LAYER = 0x0F20
SPR_OAMPROP = 0x0F50
SPR_HITBOX = 0x0F60
SPR_HEIGHT = 0x0F70

# ROM table PC offsets (Scripts/Build/check_sprite_sheet_compat.py:53-59, scenarios.py, ow_metrics.py)
SPRITE_BLOCKSET_PC = 0x005B57
OW_SPR_GFX_PC = 0x007A41
OW_SPR_PAL_PC = 0x007B41
SW_SPR_GFX_PC = 0x0166E1
SW_SPR_PAL_PC = 0x016701
OW_SPR_PTRS_EXPANDED = (0x141438, 0x141578, 0x1416B8)
ROOMS_SPRITE_PTR_PC = 0x04C298
PC_ENT_EXPANDED_CHECK = 0x01599F
ENT_EXPANDED_SIG = b"\x22\x08\xf0\x0f\xbd\x00\x80"
PC_ENT_ROOM_VANILLA = 0x014813
PC_ENT_ROOM_EXPANDED = 0x078000
ENTRANCE_COUNT = 0x85
PC_OW_EXIT_ROOM = 0x15D8A
PC_OW_EXIT_AREA = 0x15E28
OW_EXIT_COUNT = 0x4F

# Exact 32-entry Sprite_SetupHitBox table (Core/sprite_functions.asm lines 510-718):
# index (SprHitbox & $1F) -> (offset_x, offset_y, width, height)
SPRITE_HITBOX_TABLE: tuple[tuple[int, int, int, int], ...] = (
    (2, 0, 12, 14),      # 0x00
    (3, 3, 1, 1),        # 0x01
    (0, 4, 16, 16),      # 0x02
    (-3, -4, 20, 21),    # 0x03
    (-6, -8, 20, 24),    # 0x04
    (0, 2, 8, 4),        # 0x05
    (2, 0, 4, 8),        # 0x06
    (-8, -16, 32, 40),   # 0x07
    (0, 12, 48, 20),     # 0x08
    (-4, -4, 24, 24),    # 0x09
    (-8, -8, 32, 40),    # 0x0A
    (0, 0, 32, 29),      # 0x0B
    (-8, -10, 32, 36),   # 0x0C
    (-16, -16, 48, 48),  # 0x0D
    (2, 2, 12, 60),      # 0x0E
    (2, 2, 12, 124),     # 0x0F
    (2, 2, 60, 12),      # 0x10
    (2, 2, 124, 12),     # 0x11
    (2, -3, 12, 17),     # 0x12
    (-8, -12, 32, 28),   # 0x13
    (2, 2, 4, 4),        # 0x14
    (2, 10, 12, 2),      # 0x15
    (-16, 0, 48, 28),    # 0x16
    (-8, -12, 32, 20),   # 0x17
    (-12, 16, 40, 10),   # 0x18
    (4, 4, 8, 4),        # 0x19
    (-4, -4, 24, 24),    # 0x1A
    (-12, -12, 24, 16),  # 0x1B
    (5, 3, 5, 5),        # 0x1C
    (-32, -16, 80, 48),  # 0x1D
    (-2, -8, 4, 8),      # 0x1E
    (4, 10, 8, 12),      # 0x1F
)

# Link_SetupHitBox (Core/sprite_functions.asm lines 449-457): 8x8 at (LinkX+4, LinkY+8)
LINK_HITBOX_REL: tuple[int, int, int, int] = (4, 8, 8, 8)

VANILLA_SPRITE_NAMES: dict[int, str] = {
    0x00: "Raven",
    0x01: "Vulture",
    0x08: "Octorok (One Way)",
    0x09: "Moldorm",
    0x0B: "Cucco",
    0x0D: "Buzzblob",
    0x0E: "Snapdragon",
    0x0F: "Octoballoon",
    0x11: "Hinox / Keese",
    0x12: "Moblin",
    0x13: "Mini Helmasaur",
    0x18: "Mini Moldorm",
    0x19: "Poe",
    0x1E: "Crystal Switch",
    0x23: "Red Bari",
    0x24: "Blue Bari",
    0x26: "Hardhat Beetle",
    0x27: "Deadrock",
    0x41: "Blue Soldier",
    0x42: "Green Soldier",
    0x43: "Red Spear Soldier",
    0x44: "Blue Assault Soldier",
    0x45: "Red Spear Assault Soldier",
    0x4A: "Octorok (Four Way)",
    0x4C: "Geldman",
    0x55: "Zora",
    0x58: "Crab",
    0x6A: "Ball N Chain Trooper",
    0x71: "Leever",
    0x7E: "Fire Keese",
    0x81: "Hover",
    0x83: "Green Eyegore",
    0x84: "Red Eyegore",
    0x85: "Stalfos",
    0x8A: "Spike Block",
    0x8B: "Gibdo",
    0x92: "Helmasaur King",
    0xA5: "Lanmolas",
    0xAD: "Old Man",
    0xC7: "Hokbok",
    0xD3: "Stal",
}


# ---------------------------------------------------------------------------
# Parsing & metadata helpers
# ---------------------------------------------------------------------------

def parse_int_id(value: str | int, *, min_val: int = 0, max_val: int = 0xFFFF) -> int:
    """Parse hex ($1D, 0x1D) or decimal integer IDs within [min_val, max_val]."""
    if isinstance(value, bool):
        raise ValueError(f"Expected integer ID, got bool {value!r}")
    if isinstance(value, int):
        parsed = value
    else:
        text = str(value).strip()
        if not text:
            raise ValueError("Empty integer ID")
        if text.startswith("$"):
            parsed = int(text[1:], 16)
        else:
            parsed = int(text, 0)
    if not (min_val <= parsed <= max_val):
        raise ValueError(f"ID 0x{parsed:X} out of range [0x{min_val:X}, 0x{max_val:X}]")
    return parsed


def _rect_intersects(a: Sequence[int], b: Sequence[int]) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def _sha256_json(obj: Any) -> str:
    payload = json.dumps(obj, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def resolve_sprite_metadata(
    sprite_id: int,
    *,
    subtype: int | None = None,
    room_id: int | None = None,
    registry: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Resolve display name and custom/vanilla status via oracle_sprite_registry."""
    reg = registry
    if reg is None:
        try:
            import oracle_sprite_registry as osr
            reg = osr.load_oracle_sprite_registry()
        except Exception:
            reg = None
    rec = None
    if reg is not None:
        try:
            import oracle_sprite_registry as osr
            rec = osr.resolve_oracle_sprite(reg, sprite_id, subtype=subtype, room_id=room_id)
        except Exception:
            rec = None
    if rec:
        name = (
            rec.get("display_label")
            or rec.get("oracle_name")
            or rec.get("display_name")
            or rec.get("name")
            or f"Oracle_0x{sprite_id:02X}"
        )
        asm_raw = rec.get("asm_paths")
        if asm_raw:
            asm_paths = list(asm_raw)
        else:
            asm_src = str(rec.get("asm_source") or "")
            asm_paths = [part.strip() for part in asm_src.split(";") if part.strip()]
        return {
            "sprite_id": f"0x{sprite_id:02X}",
            "sprite_id_int": sprite_id,
            "name": str(name),
            "is_custom": bool(rec.get("hijacked_vanilla", True)),
            "category": str(rec.get("category") or rec.get("group") or "custom"),
            "asm_paths": asm_paths,
        }
    vanilla = VANILLA_SPRITE_NAMES.get(sprite_id, f"Vanilla_0x{sprite_id:02X}")
    return {
        "sprite_id": f"0x{sprite_id:02X}",
        "sprite_id_int": sprite_id,
        "name": vanilla,
        "is_custom": False,
        "category": "vanilla",
        "asm_paths": [],
    }


def resolve_default_rom(pinned_sha: str | None = None) -> tuple[Path, str]:
    """Resolve the verified current gameplay cartridge via gameplay_cartridge."""
    import gameplay_cartridge
    path, sha = gameplay_cartridge.selected_cartridge()
    if pinned_sha:
        gameplay_cartridge.check_gameplay_sha(sha, pinned_sha=pinned_sha)
    return path, sha


def load_rom_ro(rom_path: Path, *, pinned_sha: str | None = None) -> tuple[bytes, str]:
    """Read ROM bytes strictly read-only and compute SHA-256."""
    rp = Path(rom_path).expanduser().resolve()
    if not rp.is_file():
        raise FileNotFoundError(f"ROM not found: {rp}")
    raw = rp.read_bytes()
    sha256 = hashlib.sha256(raw).hexdigest()
    if pinned_sha:
        import gameplay_cartridge
        gameplay_cartridge.check_gameplay_sha(sha256, pinned_sha=pinned_sha)
    return raw, sha256


def _unheadered_rom(raw: bytes) -> bytes:
    if len(raw) > 512 and len(raw) % 0x8000 == 512:
        return raw[512:]
    return raw


# ---------------------------------------------------------------------------
# Hitbox decoding (Core/sprite_functions.asm)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class HitboxRect:
    active: bool
    index: int
    raw_byte: int
    rel_x: int
    rel_y: int
    width: int
    height: int
    harmless: bool = False
    ignore_clear: bool = False
    persist: bool = False
    disabled_reason: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "active": self.active,
            "index": self.index,
            "raw_byte": f"0x{self.raw_byte:02X}",
            "rel_x": self.rel_x,
            "rel_y": self.rel_y,
            "width": self.width,
            "height": self.height,
            "harmless": self.harmless,
            "ignore_clear": self.ignore_clear,
            "persist": self.persist,
            "disabled_reason": self.disabled_reason,
        }

    def sha256(self) -> str:
        return _sha256_json(self.to_dict())


def decode_sprite_hitbox(hitbox_raw: int, spr_height: int) -> HitboxRect:
    """Decode live $7E0F60 + $7E0F70 into sprite-anchor-relative hitbox geometry."""
    idx = hitbox_raw & 0x1F
    ox, oy, w, h = SPRITE_HITBOX_TABLE[idx]
    harmless = bool(hitbox_raw & 0x80)
    ignore_clear = bool(hitbox_raw & 0x40)
    persist = bool(hitbox_raw & 0x20)
    if spr_height >= 0x80:
        return HitboxRect(
            active=False,
            index=idx,
            raw_byte=hitbox_raw & 0xFF,
            rel_x=ox,
            rel_y=oy,
            width=w,
            height=h,
            harmless=harmless,
            ignore_clear=ignore_clear,
            persist=persist,
            disabled_reason="spr_height_ge_0x80",
        )
    return HitboxRect(
        active=True,
        index=idx,
        raw_byte=hitbox_raw & 0xFF,
        rel_x=ox,
        rel_y=oy,
        width=w,
        height=h,
        harmless=harmless,
        ignore_clear=ignore_clear,
        persist=persist,
    )


def decode_link_hitbox() -> HitboxRect:
    """Return Link_SetupHitBox (8x8 at LinkX+4, LinkY+8)."""
    ox, oy, w, h = LINK_HITBOX_REL
    return HitboxRect(active=True, index=-1, raw_byte=0, rel_x=ox, rel_y=oy, width=w, height=h)


# ---------------------------------------------------------------------------
# ROM placement & palette/area context discovery (read-only)
# ---------------------------------------------------------------------------

@dataclass
class SpriteContext:
    context_id: str
    scope: str                       # "dungeon", "overworld", or "unknown"
    primary_location_id: int | None  # room ID, area ID, or None when unknown
    all_locations: list[int]
    phase: int                       # -1 for dungeon/unknown, 0..2 for overworld
    spriteset: int | None            # effective spriteset ($00..$8F) or None ("unknown")
    room_spriteset: int | None       # raw dungeon header spriteset byte
    palette_id: int | None           # dungeon room palette, OW sprite palette, or None ("unknown")
    loaded_sheets: list[int] | None  # 4 global sheet IDs or None ("unknown")
    subtypes: list[int] = field(default_factory=list)
    placements: list[dict[str, Any]] = field(default_factory=list)
    entrance_ids: list[int] = field(default_factory=list)
    via_rooms: list[int] = field(default_factory=list)
    placed: bool = True
    fallback_reason: str = ""

    def location_label(self) -> str:
        if self.primary_location_id is None:
            return "location unknown (not placed)"
        if self.scope == "dungeon":
            return f"room 0x{self.primary_location_id:04X}"
        if self.scope == "overworld":
            return f"area 0x{self.primary_location_id:02X} (ph{self.phase})"
        return f"{self.scope} 0x{self.primary_location_id:04X}"

    def to_dict(self) -> dict[str, Any]:
        loc_fmt = (lambda x: f"0x{x:04X}") if self.scope == "dungeon" else (lambda x: f"0x{x:02X}")
        return {
            "context_id": self.context_id,
            "scope": self.scope,
            "primary_location_id": loc_fmt(self.primary_location_id) if self.primary_location_id is not None else "unknown",
            "primary_location_int": self.primary_location_id,
            "all_locations": [loc_fmt(x) for x in self.all_locations],
            "phase": self.phase,
            "spriteset": f"0x{self.spriteset:02X}" if self.spriteset is not None else "unknown",
            "room_spriteset": f"0x{self.room_spriteset:02X}" if self.room_spriteset is not None else None,
            "palette_id": f"0x{self.palette_id:02X}" if self.palette_id is not None else "unknown",
            "loaded_sheets": [f"0x{s:02X}" for s in self.loaded_sheets] if self.loaded_sheets is not None else "unknown",
            "subtypes": [f"0x{s:02X}" for s in self.subtypes],
            "placement_count": len(self.placements),
            "placements": list(self.placements[:16]),
            "entrance_ids": [f"0x{e:02X}" for e in self.entrance_ids],
            "via_rooms": [f"0x{r:04X}" for r in self.via_rooms],
            "placed": self.placed,
            "fallback_reason": self.fallback_reason or None,
        }


def make_unplaced_fallback_context(
    sprite_id: int,
    *,
    subtype_filter: int | None = None,
) -> SpriteContext:
    """Build an honest unplaced fallback context with unknown static ROM metadata."""
    return SpriteContext(
        context_id=f"unplaced_spr{sprite_id:02x}_unknown",
        scope="unknown",
        primary_location_id=None,
        all_locations=[],
        phase=-1,
        spriteset=None,
        room_spriteset=None,
        palette_id=None,
        loaded_sheets=None,
        subtypes=[subtype_filter] if subtype_filter is not None else [],
        placements=[],
        entrance_ids=[],
        via_rooms=[],
        placed=False,
        fallback_reason="no_static_placement",
    )


def decode_sprite_blockset(rom: bytes, blockset_id: int) -> list[int]:
    off = SPRITE_BLOCKSET_PC + blockset_id * 4
    if off < 0 or off + 4 > len(rom):
        return [0, 0, 0, 0]
    return [(b + 0x73) if b != 0 else 0 for b in rom[off:off + 4]]


def _is_settled_playable_rt(rt: Any) -> bool:
    """Reuse LakeSnesRuntime.is_settled_playable on live or duck-typed runtimes."""
    pred = getattr(rt, "is_settled_playable", None)
    if callable(pred):
        return bool(pred())
    return _LakeSnesRuntime.is_settled_playable(rt)


def _is_settled_playable_dump(dump: scene_check.SceneDump) -> bool:
    """Reuse LakeSnesRuntime.is_settled_playable_state on captured SceneDumps."""
    return _LakeSnesRuntime.is_settled_playable_state(
        dump.u8(WRAM_MODULE),
        dump.u8(WRAM_SUB),
        dump.u8(WRAM_BRIGHT),
    )


def _wait_for_first_settled_frame(
    rt: Any,
    *,
    max_frames: int = SETTLE_MAX_FRAMES,
    step_frames: int = SETTLE_STEP_FRAMES,
) -> tuple[bool, int]:
    """Advance idle frames until the runtime reaches a settled playable frame or budget expires."""
    waited = 0
    step = max(1, int(step_frames))
    limit = max(0, int(max_frames))
    while not _is_settled_playable_rt(rt) and waited < limit:
        chunk = min(step, limit - waited)
        combat_lab.apply(rt, [("", chunk)])
        waited += chunk
    return _is_settled_playable_rt(rt), waited


def read_live_wram_context(dump: scene_check.SceneDump, rom_bytes: bytes) -> dict[str, Any]:
    """Read live spriteset ($0AA3), palette registers ($0AB6/$0AAC-$0AAE), and location from WRAM."""
    live_mod = dump.u8(WRAM_MODULE)
    live_sub = dump.u8(WRAM_SUB)
    live_bright = dump.u8(WRAM_BRIGHT)
    indoors = bool(dump.u8(WRAM_INDOORS))
    live_loc = dump.u16(WRAM_ROOM) if indoors else dump.u8(WRAM_AREA)
    live_ss = dump.u8(WRAM_SPRSET1)
    live_pal_bg = dump.u8(WRAM_PALBG)
    live_pal_spr = [dump.u8(WRAM_PALSPR0), dump.u8(WRAM_PALSPR1), dump.u8(WRAM_PALSPR2)]
    rom = _unheadered_rom(rom_bytes)
    off = SPRITE_BLOCKSET_PC + live_ss * 4
    if 0 <= off and off + 4 <= len(rom):
        live_sheets: list[str] | str = [f"0x{s:02X}" for s in decode_sprite_blockset(rom, live_ss)]
    else:
        live_sheets = "unknown"
    return {
        "scope": "dungeon" if indoors else "overworld",
        "location_id": f"0x{live_loc:04X}" if indoors else f"0x{live_loc:02X}",
        "location_int": int(live_loc),
        "module": f"0x{live_mod:02X}",
        "submodule": f"0x{live_sub:02X}",
        "bright": f"0x{live_bright:02X}",
        "settled": _LakeSnesRuntime.is_settled_playable_state(live_mod, live_sub, live_bright),
        "spriteset": f"0x{live_ss:02X}",
        "loaded_sheets": live_sheets,
        "palette_bg": f"0x{live_pal_bg:02X}",
        "sprite_palettes": [f"0x{p:02X}" for p in live_pal_spr],
    }


def _live_wram_matches_context(live_wram_ctx: dict[str, Any], context: SpriteContext) -> bool:
    """Return True iff live WRAM scope and room/area ID match the target SpriteContext."""
    if context.scope not in ("dungeon", "overworld"):
        return False
    if live_wram_ctx.get("scope") != context.scope:
        return False
    live_loc = live_wram_ctx.get("location_int")
    if live_loc is None:
        raw_loc = live_wram_ctx.get("location_id")
        if raw_loc is None:
            return False
        try:
            live_loc = parse_int_id(str(raw_loc), min_val=0, max_val=0xFFFF)
        except ValueError:
            return False
    expected_locs = set(context.all_locations)
    if context.primary_location_id is not None:
        expected_locs.add(context.primary_location_id)
    if not expected_locs:
        return False
    return int(live_loc) in expected_locs


def _read_u16(rom: bytes, off: int) -> int:
    return rom[off] | (rom[off + 1] << 8)


def _snes_to_pc(addr: int) -> int:
    return ((addr >> 16) & 0x7F) * 0x8000 + (addr & 0x7FFF)


def scan_entrance_rooms(rom: bytes) -> dict[int, list[int]]:
    """Map dungeon room_id -> sorted entrance IDs that load that room."""
    out: dict[int, list[int]] = {}
    expanded = (
        len(rom) >= PC_ENT_EXPANDED_CHECK + len(ENT_EXPANDED_SIG)
        and rom[PC_ENT_EXPANDED_CHECK:PC_ENT_EXPANDED_CHECK + len(ENT_EXPANDED_SIG)] == ENT_EXPANDED_SIG
    )
    base = PC_ENT_ROOM_EXPANDED if expanded else PC_ENT_ROOM_VANILLA
    if base + ENTRANCE_COUNT * 2 > len(rom):
        return out
    for ent_id in range(ENTRANCE_COUNT):
        room = _read_u16(rom, base + ent_id * 2)
        out.setdefault(room, []).append(ent_id)
    return out


def scan_overworld_exits(rom: bytes) -> dict[int, list[int]]:
    """Map overworld area_id -> sorted indoor via_room IDs that exit onto that area."""
    out: dict[int, list[int]] = {}
    if PC_OW_EXIT_AREA + OW_EXIT_COUNT > len(rom) or PC_OW_EXIT_ROOM + OW_EXIT_COUNT * 2 > len(rom):
        return out
    for idx in range(OW_EXIT_COUNT):
        room = _read_u16(rom, PC_OW_EXIT_ROOM + idx * 2)
        area = rom[PC_OW_EXIT_AREA + idx]
        if room == 0 and area == 0 and idx > 0:
            continue
        rooms = out.setdefault(area, [])
        if room not in rooms:
            rooms.append(room)
    return out


def _read_ow_spr_meta(
    rom: bytes,
    parent: int,
    phase: int,
    native_tables: dict[str, int],
) -> tuple[int, int]:
    if parent < 0x40:
        gfx_off = OW_SPR_GFX_PC + parent + phase * 0x40
        pal_off = OW_SPR_PAL_PC + parent + phase * 0x40
    elif parent < 0x80:
        gfx_off = OW_SPR_GFX_PC + parent + 0x80
        pal_off = OW_SPR_PAL_PC + parent + 0x80
    elif parent < 0xA0:
        gfx_off = SW_SPR_GFX_PC + (parent - 0x80)
        pal_off = SW_SPR_PAL_PC + (parent - 0x80)
    else:
        gk = ("special_sprite_gfx", "special_sprite_gfx_phase1", "special_sprite_gfx_phase2")[phase]
        pk = ("special_sprite_palettes", "special_sprite_palettes_phase1", "special_sprite_palettes_phase2")[phase]
        if gk not in native_tables or pk not in native_tables:
            return 0, 0
        gfx_off = native_tables[gk] + parent
        pal_off = native_tables[pk] + parent
    if gfx_off >= len(rom) or pal_off >= len(rom):
        return 0, 0
    return rom[gfx_off], rom[pal_off]


def _native_ow_tables(rom: bytes) -> tuple[int, dict[str, int]]:
    try:
        import check_tile16_pins as ctp
        return ctp._native_table_addresses(rom)
    except Exception:
        return 160, {}


def _area_parent_id(rom: bytes, area_id: int, native_tables: dict[str, int]) -> int:
    if area_id >= 0xA0 and "parent" in native_tables:
        off = native_tables["parent"] + area_id
        if off < len(rom):
            return rom[off]
    try:
        import scene_intent_common as sic
        return sic.area_parent_id(rom, area_id)
    except Exception:
        return area_id


def discover_sprite_contexts(
    rom_bytes: bytes,
    sprite_id: int,
    *,
    room_filter: int | None = None,
    area_filter: int | None = None,
    subtype_filter: int | None = None,
    phase_filter: int | None = None,
) -> list[SpriteContext]:
    """Discover every distinct (scope, spriteset, palette_id) context where sprite_id is placed."""
    rom = _unheadered_rom(rom_bytes)
    entrances_by_room = scan_entrance_rooms(rom)
    exits_by_area = scan_overworld_exits(rom)
    capacity, native_tables = _native_ow_tables(rom)
    tail_bank = native_tables.get("_tail_actor_bank", 0x4C)

    grouped: dict[tuple[str, int, int], dict[str, Any]] = {}

    def _add_hit(
        *,
        scope: str,
        location_id: int,
        phase: int,
        spriteset: int,
        room_spriteset: int | None,
        palette_id: int,
        sheets: list[int],
        placement: dict[str, Any],
        subtype: int | None,
    ) -> None:
        key = (scope, spriteset, palette_id)
        bucket = grouped.get(key)
        if bucket is None:
            bucket = {
                "scope": scope,
                "locations": [],
                "phases": [],
                "spriteset": spriteset,
                "room_spriteset": room_spriteset,
                "palette_id": palette_id,
                "loaded_sheets": list(sheets),
                "subtypes": set(),
                "placements": [],
            }
            grouped[key] = bucket
        if location_id not in bucket["locations"]:
            bucket["locations"].append(location_id)
        if phase not in bucket["phases"]:
            bucket["phases"].append(phase)
        if subtype is not None:
            bucket["subtypes"].add(subtype)
        bucket["placements"].append(placement)

    # --- Overworld scan (maps $00..capacity-1 x phases 0..2) ---
    if room_filter is None:
        phases = (phase_filter,) if phase_filter is not None else (0, 1, 2)
        for area_id in range(capacity):
            if area_filter is not None and area_id != area_filter:
                continue
            parent = _area_parent_id(rom, area_id, native_tables)
            if area_id != parent:
                continue  # Child quadrant of multi-screen area; parent owns the sprite stream.
            for phase in phases:
                sg, sp = _read_ow_spr_meta(rom, parent, phase, native_tables)
                sheets = decode_sprite_blockset(rom, sg)
                p = -1
                if area_id < 0xA0:
                    ptr_off = OW_SPR_PTRS_EXPANDED[phase] + area_id * 2
                    if ptr_off + 2 <= len(rom):
                        ptr = _read_u16(rom, ptr_off)
                        if ptr >= 0x8000:
                            p = _snes_to_pc(0x090000 | ptr)
                else:
                    nt_key = ("sprite_phase0", "sprite_phase1", "sprite_phase2")[phase]
                    if nt_key in native_tables:
                        ptr_off = native_tables[nt_key] + area_id * 2
                        if ptr_off + 2 <= len(rom):
                            ptr = _read_u16(rom, ptr_off)
                            if ptr >= 0x8000:
                                p = _snes_to_pc((tail_bank << 16) | ptr)
                if p < 0 or p >= len(rom):
                    continue
                count = 0
                while p + 2 < len(rom) and rom[p] != 0xFF and count < 64:
                    sy, sx, sid = rom[p] & 0x3F, rom[p + 1] & 0x3F, rom[p + 2]
                    p += 3
                    count += 1
                    if sid >= 0xF3:
                        continue  # OW Overlord / spawner ($F3-$FF)
                    if sid != sprite_id:
                        continue
                    if subtype_filter is not None and subtype_filter != 0:
                        continue
                    _add_hit(
                        scope="overworld",
                        location_id=area_id,
                        phase=phase,
                        spriteset=sg,
                        room_spriteset=None,
                        palette_id=sp,
                        sheets=sheets,
                        placement={"area": f"0x{area_id:02X}", "phase": phase, "x": sx, "y": sy, "subtype": 0},
                        subtype=0,
                    )

    # --- Dungeon scan (legacy 296 + OOSR v1/v2 rooms) ---
    if area_filter is None:
        from dungeon_room_layout import LEGACY_ROOM_COUNT, RoomLayout, V2_BASE, lorom_span
        import scene_intent_common as sic

        try:
            layout = RoomLayout.read(rom)
        except ValueError:
            layout = RoomLayout()
        total_rooms = layout.count
        sprite_tables: list[tuple[int, int]] = []
        if ROOMS_SPRITE_PTR_PC + 2 <= len(rom):
            base_ptr = _read_u16(rom, ROOMS_SPRITE_PTR_PC)
            if base_ptr >= 0x8000:
                try:
                    sprite_tables.append((0, lorom_span(rom, 0x090000 | base_ptr, LEGACY_ROOM_COUNT * 2)))
                except ValueError:
                    pass
        for start, end, addr in (
            (LEGACY_ROOM_COUNT, min(V2_BASE, total_rooms), layout.sprite_table_v1),
            (V2_BASE, total_rooms, layout.sprite_table_v2),
        ):
            if end > start and addr:
                try:
                    sprite_tables.append((start, lorom_span(rom, addr, (end - start) * 2)))
                except ValueError:
                    pass

        if sprite_tables:
            room_ids = (room_filter,) if room_filter is not None else range(total_rooms)
            for room_id in room_ids:
                if not (0 <= room_id < total_rooms):
                    continue
                rh = sic.read_room_header(rom, room_id, layout)
                if not rh:
                    continue
                ss = rh["spriteset"]
                effective_ss = ss if (room_id == 0x00C9 and ss == 0x22) else (ss + 0x40)
                sheets = decode_sprite_blockset(rom, effective_ss)
                matched_tbl = next((row for row in reversed(sprite_tables) if row[0] <= room_id), None)
                if matched_tbl is None:
                    continue
                first_room, table_pc = matched_tbl
                ptr_off = table_pc + 2 * (room_id - first_room)
                if ptr_off + 2 > len(rom):
                    continue
                ptr = _read_u16(rom, ptr_off)
                if ptr < 0x8000:
                    continue
                p = _snes_to_pc(0x090000 | ptr) + 1  # skip sort byte
                seen = 0
                while p + 2 < len(rom) and rom[p] != 0xFF and seen < 64:
                    b0, b1, sid = rom[p], rom[p + 1], rom[p + 2]
                    p += 3
                    seen += 1
                    if sid == 0xE4 and b0 in (0xFD, 0xFE):
                        continue  # BigKey ($FD) / SmallKey ($FE) drop marker
                    if b1 >= 0xE0:
                        continue  # Underworld Overlord ($09:C353 CMP #$E0)
                    if sid != sprite_id:
                        continue
                    subtype = ((b1 >> 5) & 7) | ((b0 & 0x60) >> 2)
                    if subtype_filter is not None and subtype != subtype_filter:
                        continue
                    sy, sx, layer = b0 & 0x1F, b1 & 0x1F, b0 >> 7
                    _add_hit(
                        scope="dungeon",
                        location_id=room_id,
                        phase=-1,
                        spriteset=effective_ss,
                        room_spriteset=ss,
                        palette_id=rh["palette"],
                        sheets=sheets,
                        placement={
                            "room": f"0x{room_id:04X}",
                            "x": sx,
                            "y": sy,
                            "subtype": subtype,
                            "layer": layer,
                        },
                        subtype=subtype,
                    )

    contexts: list[SpriteContext] = []
    for (scope, ss, pal), bucket in sorted(grouped.items()):
        locs = sorted(bucket["locations"])
        if scope == "dungeon":
            primary = next((r for r in locs if entrances_by_room.get(r)), locs[0])
            ent_ids = sorted(entrances_by_room.get(primary, []))
            ctx_id = f"dun_rm{primary:04x}_ss{ss:02x}_pal{pal:02x}"
            contexts.append(
                SpriteContext(
                    context_id=ctx_id,
                    scope="dungeon",
                    primary_location_id=primary,
                    all_locations=locs,
                    phase=-1,
                    spriteset=ss,
                    room_spriteset=bucket["room_spriteset"],
                    palette_id=pal,
                    loaded_sheets=bucket["loaded_sheets"],
                    subtypes=sorted(bucket["subtypes"]),
                    placements=bucket["placements"],
                    entrance_ids=ent_ids,
                    via_rooms=[],
                    placed=True,
                )
            )
        else:
            primary = next((a for a in locs if exits_by_area.get(a)), locs[0])
            via = sorted(exits_by_area.get(primary, []))
            # Prefer daytime (phase 1) when multiple phases share identical (spriteset, palette).
            phases_sorted = sorted(bucket["phases"])
            chosen_phase = 1 if 1 in phases_sorted else phases_sorted[0]
            ctx_id = f"ow_a{primary:02x}_p{chosen_phase}_ss{ss:02x}_pal{pal:02x}"
            contexts.append(
                SpriteContext(
                    context_id=ctx_id,
                    scope="overworld",
                    primary_location_id=primary,
                    all_locations=locs,
                    phase=chosen_phase,
                    spriteset=ss,
                    room_spriteset=None,
                    palette_id=pal,
                    loaded_sheets=bucket["loaded_sheets"],
                    subtypes=sorted(bucket["subtypes"]),
                    placements=bucket["placements"],
                    entrance_ids=[],
                    via_rooms=via,
                    placed=True,
                )
            )

    # Explicit --room or --area with zero static placements (e.g. code-spawned child or spawn test)
    if not contexts and room_filter is not None:
        from dungeon_room_layout import RoomLayout
        import scene_intent_common as sic

        try:
            layout = RoomLayout.read(rom)
        except ValueError:
            layout = RoomLayout()
        rh = sic.read_room_header(rom, room_filter, layout) if (0 <= room_filter < layout.count) else None
        if rh is not None:
            ss_raw: int | None = rh["spriteset"]
            effective_ss_opt: int | None = ss_raw if (room_filter == 0x00C9 and ss_raw == 0x22) else (ss_raw + 0x40)
            pal_opt: int | None = rh["palette"]
            sheets_opt: list[int] | None = decode_sprite_blockset(rom, effective_ss_opt)
            ctx_id = f"dun_rm{room_filter:04x}_ss{effective_ss_opt:02x}_pal{pal_opt:02x}"
            fb_reason = "explicit_room_unplaced"
        else:
            ss_raw = None
            effective_ss_opt = None
            pal_opt = None
            sheets_opt = None
            ctx_id = f"dun_rm{room_filter:04x}_unknown"
            fb_reason = "room_header_unavailable"
        contexts.append(
            SpriteContext(
                context_id=ctx_id,
                scope="dungeon",
                primary_location_id=room_filter,
                all_locations=[room_filter],
                phase=-1,
                spriteset=effective_ss_opt,
                room_spriteset=ss_raw,
                palette_id=pal_opt,
                loaded_sheets=sheets_opt,
                subtypes=[subtype_filter] if subtype_filter is not None else [],
                placements=[],
                entrance_ids=sorted(entrances_by_room.get(room_filter, [])),
                via_rooms=[],
                placed=False,
                fallback_reason=fb_reason,
            )
        )
    elif not contexts and area_filter is not None:
        chosen_phase = phase_filter if phase_filter is not None else 1
        if 0 <= area_filter < capacity:
            parent = _area_parent_id(rom, area_filter, native_tables)
            sg_val, sp_val = _read_ow_spr_meta(rom, parent, chosen_phase, native_tables)
            sg_opt: int | None = sg_val
            sp_opt: int | None = sp_val
            ow_sheets_opt: list[int] | None = decode_sprite_blockset(rom, sg_val)
            ctx_id = f"ow_a{area_filter:02x}_p{chosen_phase}_ss{sg_val:02x}_pal{sp_val:02x}"
            fb_reason = "explicit_area_unplaced"
        else:
            sg_opt = None
            sp_opt = None
            ow_sheets_opt = None
            ctx_id = f"ow_a{area_filter:02x}_p{chosen_phase}_unknown"
            fb_reason = "area_out_of_range"
        contexts.append(
            SpriteContext(
                context_id=ctx_id,
                scope="overworld",
                primary_location_id=area_filter,
                all_locations=[area_filter],
                phase=chosen_phase,
                spriteset=sg_opt,
                room_spriteset=None,
                palette_id=sp_opt,
                loaded_sheets=ow_sheets_opt,
                subtypes=[subtype_filter] if subtype_filter is not None else [],
                placements=[],
                entrance_ids=[],
                via_rooms=sorted(exits_by_area.get(area_filter, [])),
                placed=False,
                fallback_reason=fb_reason,
            )
        )

    return contexts


# ---------------------------------------------------------------------------
# OAM attribution (proximity grouping), VRAM/CGRAM rendering & pose hashing
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class CanonicalOamTile:
    index: int
    dx: int
    dy: int
    size: int
    tile: int
    name_table: int
    palette: int
    priority: int
    hflip: bool
    vflip: bool
    tile_4bpp_sha256: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "index": self.index,
            "dx": self.dx,
            "dy": self.dy,
            "size": self.size,
            "tile": f"0x{self.tile:02X}",
            "name_table": self.name_table,
            "palette": self.palette,
            "priority": self.priority,
            "hflip": self.hflip,
            "vflip": self.vflip,
            "tile_4bpp_sha256": self.tile_4bpp_sha256[:16],
        }

    def canonical_key(self) -> list[Any]:
        return [
            self.dx,
            self.dy,
            self.size,
            self.name_table,
            self.tile,
            self.palette,
            self.priority,
            self.hflip,
            self.vflip,
            self.tile_4bpp_sha256,
        ]


@dataclass
class CapturedPose:
    pose_hash: str
    oam_tile_hash: str
    pixel_sha256: str
    hitbox_hash: str
    first_frame: int
    occurrences: int
    frames_seen: list[int]
    action: int
    state: int
    subtype: int
    slot: int
    health: int
    oam_prop: int
    anchor_screen: tuple[int, int]
    bbox_rel: tuple[int, int, int, int]
    hitbox: HitboxRect
    oam_items: list[CanonicalOamTile]
    sprite_rgba: Image.Image
    link_rgba: Image.Image | None
    link_bbox_rel: tuple[int, int, int, int] | None
    link_hitbox: HitboxRect

    def to_manifest_dict(self, pose_index: int) -> dict[str, Any]:
        w = self.bbox_rel[2] - self.bbox_rel[0]
        h = self.bbox_rel[3] - self.bbox_rel[1]
        return {
            "pose_index": pose_index,
            "pose_hash": self.pose_hash,
            "oam_tile_hash": self.oam_tile_hash,
            "pixel_sha256": self.pixel_sha256,
            "hitbox_hash": self.hitbox_hash,
            "first_frame": self.first_frame,
            "occurrences": self.occurrences,
            "frames_seen_sample": list(self.frames_seen[:32]),
            "action": f"0x{self.action:02X}",
            "state": f"0x{self.state:02X}",
            "subtype": f"0x{self.subtype:02X}",
            "slot": self.slot,
            "health": self.health,
            "oam_prop": f"0x{self.oam_prop:02X}",
            "oam_count": len(self.oam_items),
            "size_px": [w, h],
            "bbox_rel": list(self.bbox_rel),
            "hitbox": self.hitbox.to_dict(),
            "oam_entries": [item.to_dict() for item in self.oam_items],
        }


def _entry_ytop(e: OamEntry) -> int:
    return e.y - 256 if e.y >= 0xF0 else e.y


def _oam_tile_4bpp_digest(dump: scene_check.SceneDump, e: OamEntry) -> str:
    h = hashlib.sha256()
    for tile_num, _sx, _sy in scene_check.entry_tiles(e):
        word = scene_check.obj_tile_word(dump.ppu, tile_num, e.name_table)
        px = scene_check.flip(scene_check.decode_vram_tile(dump.vram, word), e.hflip, e.vflip)
        h.update(bytes(px))
    return h.hexdigest()


def render_oam_entries_rgba(
    dump: scene_check.SceneDump,
    entries: Sequence[OamEntry],
    anchor_x: int,
    anchor_y: int,
) -> tuple[Image.Image, tuple[int, int, int, int]]:
    """Render OAM entries directly from VRAM + CGRAM in SNES priority order (lower index wins)."""
    if not entries:
        return Image.new("RGBA", (1, 1), (0, 0, 0, 0)), (0, 0, 1, 1)
    min_dx = min(e.x - anchor_x for e in entries)
    min_dy = min(_entry_ytop(e) - anchor_y for e in entries)
    max_dx = max(e.x + e.size - anchor_x for e in entries)
    max_dy = max(_entry_ytop(e) + e.size - anchor_y for e in entries)
    width = max(1, max_dx - min_dx)
    height = max(1, max_dy - min_dy)
    img = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    pixels = img.load()
    cgram_ok = len(dump.cgram) >= 512

    # SNES hardware gives lower OAM index higher overlap priority, so paint highest index first.
    for e in sorted(entries, key=lambda item: item.index, reverse=True):
        pal_rgb = [
            scene_check.bgr555(scene_check.cgram_word(dump.cgram, 128 + e.palette * 16 + c))
            if cgram_ok else (c * 17, c * 17, c * 17)
            for c in range(16)
        ]
        for tile_num, sx, sy in scene_check.entry_tiles(e):
            word = scene_check.obj_tile_word(dump.ppu, tile_num, e.name_table)
            tile_px = scene_check.flip(scene_check.decode_vram_tile(dump.vram, word), e.hflip, e.vflip)
            base_x = sx - anchor_x - min_dx
            base_y = sy - anchor_y - min_dy
            for ty in range(8):
                py = base_y + ty
                if not (0 <= py < height):
                    continue
                row_off = ty * 8
                for tx in range(8):
                    c = tile_px[row_off + tx]
                    if c == 0:
                        continue
                    px = base_x + tx
                    if 0 <= px < width:
                        r, g, b = pal_rgb[c]
                        pixels[px, py] = (r, g, b, 255)
    return img, (min_dx, min_dy, max_dx, max_dy)


def extract_link_oam_entries(
    dump: scene_check.SceneDump,
    ctx: dict[str, Any],
    entries: Sequence[OamEntry],
) -> tuple[list[OamEntry], tuple[int, int]]:
    """Isolate Link's live Page-0 OAM entries near Link's screen anchor."""
    lx, ly = ctx["link_screen"]
    lz = int(ctx.get("link_z", 0))
    z_off = lz if 0 <= lz < 0x80 else 0
    anchor = (lx, ly - z_off)
    win = (anchor[0] - 18, anchor[1] - 16, anchor[0] + 34, anchor[1] + 32)
    min_y = 0 if anchor[1] < 28 else 16
    picked = [
        e for e in entries
        if e.name_table == 0
        and e.tile < 0xC0
        and _entry_ytop(e) >= min_y
        and _rect_intersects(e.bbox, win)
    ]
    picked.sort(key=lambda e: e.index)
    return picked, anchor


def extract_sprite_oam_entries(
    dump: scene_check.SceneDump,
    ctx: dict[str, Any],
    target: dict[str, Any],
    all_sprites: Sequence[dict[str, Any]],
    entries: Sequence[OamEntry],
    *,
    link_indices: set[int],
    hitbox: HitboxRect,
    sibling_slots: set[int] | None = None,
) -> list[OamEntry]:
    """Group OAM entries near target sprite via proximity seed boxes + connected-component growth.

    ALTTP's OAM allocator (Core/symbols.asm $90/$92, OAM_AllocateFromRegionA..F)
    bump-allocates OAM indices transiently each frame without persisting per-slot
    OAM index ranges in WRAM; $0F50 holds palette/attribute bits and $0E40 holds
    the slot OAM count (used here only to widen connected-component reach from
    52 px to 72 px when oam_count > 6 or multiple sibling slots are grouped).

    Limits: neighbouring sprites overlapping core_boxes, ancillae, or shadows
    within the 52/72 px connected-component radius can be pulled into a pose.
    """
    owner_slots = {target["slot"]}
    if sibling_slots:
        owner_slots |= sibling_slots
    owners = [s for s in all_sprites if s["slot"] in owner_slots]
    others = [s for s in all_sprites if s["slot"] not in owner_slots]
    sx, sy = target["sx"], target["sy"]

    seed_boxes: list[tuple[int, int, int, int]] = [
        (s["sx"] - 20, s["sy"] - 24, s["sx"] + 36, s["sy"] + 32) for s in owners
    ]
    if hitbox.active:
        seed_boxes.append((
            sx + hitbox.rel_x - 8,
            sy + hitbox.rel_y - 8,
            sx + hitbox.rel_x + hitbox.width + 8,
            sy + hitbox.rel_y + hitbox.height + 8,
        ))
    core_boxes = [(s["sx"] - 4, s["sy"] - 4, s["sx"] + 20, s["sy"] + 20) for s in owners]
    min_hud_y = 0 if min(s["sy"] for s in owners) < 32 else HUD_BOTTOM
    max_reach = 72 if (len(owners) > 1 or target.get("oam_count", 0) > 6) else 52

    def _owned_by_other(e: OamEntry) -> bool:
        if not others:
            return False
        if any(_rect_intersects(e.bbox, cb) for cb in core_boxes):
            return False
        cx = e.x + e.size / 2.0
        cy = _entry_ytop(e) + e.size / 2.0
        d_owner = min(abs(cx - (s["sx"] + 8)) + abs(cy - (s["sy"] + 8)) for s in owners)
        d_other = min(abs(cx - (s["sx"] + 8)) + abs(cy - (s["sy"] + 8)) for s in others)
        return (d_other + 4.0) < d_owner

    def _collect(pool: Sequence[OamEntry]) -> list[OamEntry]:
        eligible = [
            e for e in pool
            if e.index not in link_indices
            and _entry_ytop(e) >= min_hud_y
            and not _owned_by_other(e)
        ]
        selected: dict[int, OamEntry] = {}
        for e in eligible:
            if any(_rect_intersects(e.bbox, sb) for sb in seed_boxes):
                selected[e.index] = e
        # Connected-component growth for wide weapons, wings, or multi-part bosses.
        changed = True
        while changed and selected:
            changed = False
            cur_boxes = [(x0 - 6, y0 - 6, x1 + 6, y1 + 6) for (x0, y0, x1, y1) in (s.bbox for s in selected.values())]
            for e in eligible:
                if e.index in selected:
                    continue
                cx = e.x + e.size / 2.0
                cy = _entry_ytop(e) + e.size / 2.0
                if min(abs(cx - (s["sx"] + 8)) + abs(cy - (s["sy"] + 8)) for s in owners) > max_reach:
                    continue
                if any(_rect_intersects(e.bbox, cb) for cb in cur_boxes):
                    selected[e.index] = e
                    changed = True
        return sorted(selected.values(), key=lambda item: item.index)

    primary_pool = [e for e in entries if e.name_table == 1 or (e.name_table == 0 and e.tile >= 0x80)]
    found = _collect(primary_pool)
    if found:
        return found
    # Fallback for Page-0 low-tile sprites (items, shadows, special objects).
    tight_box = (sx - 8, sy - 8, sx + 24, sy + 24)
    fallback = [
        e for e in entries
        if e.name_table == 0
        and e.index not in link_indices
        and _entry_ytop(e) >= min_hud_y
        and _rect_intersects(e.bbox, tight_box)
        and not _owned_by_other(e)
    ]
    return sorted(fallback, key=lambda item: item.index)


def extract_pose_from_dump(
    dump: scene_check.SceneDump,
    sprite_id: int,
    *,
    frame_index: int = 0,
    subtype_filter: int | None = None,
    group_siblings: bool = False,
    prefer_slot: int | None = None,
) -> CapturedPose | None:
    """Extract canonical pose, rendered RGBA, Link reference, and hitbox from one SceneDump."""
    ctx = scene_check.scene_context(dump)
    sprites = scene_check.live_sprites(dump, ctx)
    matches = [
        s for s in sprites
        if s["id"] == sprite_id and (subtype_filter is None or s["subtype"] == subtype_filter)
    ]
    if not matches:
        return None
    if prefer_slot is not None:
        preferred = [s for s in matches if s["slot"] == prefer_slot]
        target = preferred[0] if preferred else matches[0]
    else:
        # Prefer on-screen matching sprite closest to center of viewport.
        target = min(
            matches,
            key=lambda s: (
                0 if (0 <= s["sx"] < FRAME_W - 8 and HUD_BOTTOM <= s["sy"] < FRAME_H - 8) else 1,
                abs(s["sx"] - 120) + abs(s["sy"] - 112),
                s["slot"],
            ),
        )

    slot = target["slot"]
    hitbox = decode_sprite_hitbox(dump.u8(SPR_HITBOX + slot), dump.u8(SPR_HEIGHT + slot))
    entries = scene_check.drawn_entries(dump)
    link_entries, link_anchor = extract_link_oam_entries(dump, ctx, entries)
    link_indices = {e.index for e in link_entries}
    sibling_slots = {s["slot"] for s in sprites if s["id"] == sprite_id} if group_siblings else None

    spr_entries = extract_sprite_oam_entries(
        dump,
        ctx,
        target,
        sprites,
        entries,
        link_indices=link_indices,
        hitbox=hitbox,
        sibling_slots=sibling_slots,
    )
    if not spr_entries:
        return None

    anchor_x, anchor_y = target["sx"], target["sy"]
    sprite_rgba, bbox_rel = render_oam_entries_rgba(dump, spr_entries, anchor_x, anchor_y)
    if link_entries:
        link_rgba, link_bbox_rel = render_oam_entries_rgba(dump, link_entries, link_anchor[0], link_anchor[1])
    else:
        link_rgba, link_bbox_rel = None, None

    oam_items = [
        CanonicalOamTile(
            index=e.index,
            dx=e.x - anchor_x,
            dy=_entry_ytop(e) - anchor_y,
            size=e.size,
            tile=e.tile,
            name_table=e.name_table,
            palette=e.palette,
            priority=e.priority,
            hflip=e.hflip,
            vflip=e.vflip,
            tile_4bpp_sha256=_oam_tile_4bpp_digest(dump, e),
        )
        for e in spr_entries
    ]
    oam_tile_hash = _sha256_json([item.canonical_key() for item in oam_items])
    pixel_hasher = hashlib.sha256()
    pixel_hasher.update(json.dumps(list(bbox_rel)).encode("utf-8"))
    pixel_hasher.update(sprite_rgba.tobytes())
    pixel_sha256 = pixel_hasher.hexdigest()
    hitbox_hash = hitbox.sha256()
    pose_hash = _sha256_json({
        "oam_tile_hash": oam_tile_hash,
        "pixel_sha256": pixel_sha256,
        "hitbox_hash": hitbox_hash,
    })

    return CapturedPose(
        pose_hash=pose_hash,
        oam_tile_hash=oam_tile_hash,
        pixel_sha256=pixel_sha256,
        hitbox_hash=hitbox_hash,
        first_frame=frame_index,
        occurrences=1,
        frames_seen=[frame_index],
        action=dump.u8(SPR_ACTION + slot),
        state=target["state"],
        subtype=target["subtype"],
        slot=slot,
        health=dump.u8(SPR_HEALTH + slot),
        oam_prop=dump.u8(SPR_OAMPROP + slot),
        anchor_screen=(anchor_x, anchor_y),
        bbox_rel=bbox_rel,
        hitbox=hitbox,
        oam_items=oam_items,
        sprite_rgba=sprite_rgba,
        link_rgba=link_rgba,
        link_bbox_rel=link_bbox_rel,
        link_hitbox=decode_link_hitbox(),
    )


class PoseCollector:
    """Accumulate and deduplicate live OAM poses over N frames."""

    def __init__(
        self,
        sprite_id: int,
        *,
        subtype_filter: int | None = None,
        group_siblings: bool = False,
    ) -> None:
        self.sprite_id = sprite_id
        self.subtype_filter = subtype_filter
        self.group_siblings = group_siblings
        self._poses: dict[str, CapturedPose] = {}
        self.frames_captured = 0
        self.frames_with_sprite = 0
        self.frames_without_oam = 0
        self.fallback_link_rgba: Image.Image | None = None
        self.fallback_link_bbox_rel: tuple[int, int, int, int] | None = None
        self.last_cgram_obj_sha256 = ""
        self._prefer_slot: int | None = None

    @property
    def poses(self) -> list[CapturedPose]:
        return list(self._poses.values())

    def observe(self, dump: scene_check.SceneDump, *, frame_index: int) -> CapturedPose | None:
        self.frames_captured += 1
        if len(dump.cgram) >= 512:
            self.last_cgram_obj_sha256 = hashlib.sha256(dump.cgram[256:512]).hexdigest()

        ctx = scene_check.scene_context(dump)
        sprites = scene_check.live_sprites(dump, ctx)
        has_match = any(
            s["id"] == self.sprite_id and (self.subtype_filter is None or s["subtype"] == self.subtype_filter)
            for s in sprites
        )
        if not has_match:
            return None
        self.frames_with_sprite += 1

        pose = extract_pose_from_dump(
            dump,
            self.sprite_id,
            frame_index=frame_index,
            subtype_filter=self.subtype_filter,
            group_siblings=self.group_siblings,
            prefer_slot=self._prefer_slot,
        )
        if pose is None:
            self.frames_without_oam += 1
            return None
        if self._prefer_slot is None:
            self._prefer_slot = pose.slot
        if pose.link_rgba is not None and self.fallback_link_rgba is None:
            self.fallback_link_rgba = pose.link_rgba
            self.fallback_link_bbox_rel = pose.link_bbox_rel

        existing = self._poses.get(pose.pose_hash)
        if existing is not None:
            existing.occurrences += 1
            if len(existing.frames_seen) < 64:
                existing.frames_seen.append(frame_index)
            if existing.link_rgba is None and pose.link_rgba is not None:
                existing.link_rgba = pose.link_rgba
                existing.link_bbox_rel = pose.link_bbox_rel
            return existing
        self._poses[pose.pose_hash] = pose
        return pose


# ---------------------------------------------------------------------------
# >=3x nearest-neighbor contact sheet compositor
# ---------------------------------------------------------------------------

def _make_checkerboard(width: int, height: int, tile_px: int) -> Image.Image:
    img = Image.new("RGBA", (width, height), (30, 34, 43, 255))
    draw = ImageDraw.Draw(img)
    alt = (38, 43, 54, 255)
    step = max(4, tile_px)
    for y in range(0, height, step):
        row_parity = (y // step) & 1
        for x in range(0, width, step):
            if ((x // step) ^ row_parity) & 1:
                draw.rectangle([x, y, min(width - 1, x + step - 1), min(height - 1, y + step - 1)], fill=alt)
    return img


def _draw_hitbox_overlay(
    canvas: Image.Image,
    origin_x: int,
    origin_y: int,
    scale: int,
    hitbox: HitboxRect,
    *,
    color: tuple[int, int, int],
    fill_alpha: int = 34,
    outline_width: int = 2,
) -> Image.Image:
    if not hitbox.active or hitbox.width <= 0 or hitbox.height <= 0:
        return canvas
    x0 = origin_x + hitbox.rel_x * scale
    y0 = origin_y + hitbox.rel_y * scale
    x1 = x0 + hitbox.width * scale - 1
    y1 = y0 + hitbox.height * scale - 1
    overlay = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    odraw = ImageDraw.Draw(overlay)
    odraw.rectangle(
        [x0, y0, x1, y1],
        fill=(color[0], color[1], color[2], fill_alpha),
        outline=(color[0], color[1], color[2], 235),
        width=outline_width,
    )
    return Image.alpha_composite(canvas, overlay)


def _draw_link_placeholder() -> tuple[Image.Image, tuple[int, int, int, int]]:
    """16x24 native silhouette used only if Link had no visible OAM in captured frames."""
    img = Image.new("RGBA", (16, 24), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rectangle([3, 1, 12, 8], fill=(95, 165, 110, 180), outline=(45, 95, 58, 220))
    d.rectangle([2, 9, 13, 21], fill=(70, 140, 88, 180), outline=(40, 88, 52, 220))
    d.rectangle([3, 21, 6, 23], fill=(120, 92, 62, 200))
    d.rectangle([9, 21, 12, 23], fill=(120, 92, 62, 200))
    return img, (0, 0, 16, 24)


def _composite_at(dst: Image.Image, src: Image.Image, dx: int, dy: int) -> Image.Image:
    """Safely alpha-composite src onto dst at arbitrary (dx, dy) including negative edges."""
    layer = Image.new("RGBA", dst.size, (0, 0, 0, 0))
    layer.paste(src, (dx, dy), src)
    return Image.alpha_composite(dst, layer)


def _format_context_banner_meta(
    context: SpriteContext,
    live_wram_context: dict[str, Any] | None = None,
) -> tuple[str, str, str]:
    """Format spriteset, loaded sheets, and palette strings without fabricating zeroes."""
    if context.spriteset is not None:
        ss_str = f"${context.spriteset:02X}"
    else:
        live_ss = (live_wram_context or {}).get("spriteset")
        ss_str = f"unknown (live {live_ss})" if live_ss else "unknown"

    if context.loaded_sheets is not None:
        sheets_str = "/".join(f"${s:02X}" for s in context.loaded_sheets)
    else:
        live_sh = (live_wram_context or {}).get("loaded_sheets")
        if isinstance(live_sh, list):
            sheets_str = "live:" + "/".join(str(s) for s in live_sh)
        else:
            sheets_str = "unknown"

    if context.palette_id is not None:
        pal_str = f"${context.palette_id:02X}"
    else:
        live_pbg = (live_wram_context or {}).get("palette_bg")
        live_pspr = (live_wram_context or {}).get("sprite_palettes")
        if live_pbg and isinstance(live_pspr, list):
            pal_str = f"unknown (live bg={live_pbg} spr={'/'.join(str(p) for p in live_pspr)})"
        else:
            pal_str = "unknown"
    return ss_str, sheets_str, pal_str


def compose_sprite_contact_sheet(
    poses: Sequence[CapturedPose],
    *,
    sprite_meta: dict[str, Any],
    context: SpriteContext,
    rom_sha256: str,
    out_png: Path,
    scale: int = DEFAULT_SCALE,
    columns: int = DEFAULT_COLUMNS,
    show_hitbox: bool = True,
    show_link: bool = True,
    capture_mode: str = "visit",
    provenance: str = "",
    fixture_label: str = "",
    diagnostic: bool = False,
    live_wram_context: dict[str, Any] | None = None,
    frames_captured: int = 0,
    fallback_link_rgba: Image.Image | None = None,
    fallback_link_bbox_rel: tuple[int, int, int, int] | None = None,
) -> dict[str, Any]:
    """Render a >=3x nearest-neighbor contact sheet with Link scale ref and hitbox overlays."""
    if scale < MIN_SCALE:
        raise ValueError(f"scale must be >= {MIN_SCALE}, got {scale}")
    if columns < 1:
        raise ValueError(f"columns must be >= 1, got {columns}")

    font = ImageFont.load_default()
    header_h = 54
    footer_h = 34
    pad_px = 10
    native_pad = 4
    native_gap = 6

    kind_tag = "CUSTOM" if sprite_meta.get("is_custom") else "VANILLA"
    badge = fixture_label or (
        "FIXTURE / not placed" if not context.placed else (
            "DIAGNOSTIC" if diagnostic else ""
        )
    )
    badge_part = f"  [{badge}]" if badge else ""
    ss_str, sheets_str, pal_str = _format_context_banner_meta(context, live_wram_context)
    banner_title = (
        f"Sprite {sprite_meta['sprite_id']} — {sprite_meta['name']} [{kind_tag}]{badge_part}  |  "
        f"{context.location_label()}  ss={ss_str} ({sheets_str})  pal={pal_str}"
    )
    title_fill = (255, 214, 128) if (diagnostic or not context.placed) else (238, 243, 252)

    if not poses:
        img_w, img_h = max(768, 240 * scale), header_h + 120
        sheet = Image.new("RGB", (img_w, img_h), (20, 24, 34))
        draw = ImageDraw.Draw(sheet)
        draw.text((12, 10), banner_title, fill=title_fill, font=font)
        draw.text(
            (12, 28),
            f"ROM {rom_sha256[:12]} | {scale}x nearest | mode={capture_mode} ({provenance or 'n/a'}) | frames={frames_captured} | poses=0",
            fill=(165, 178, 198),
            font=font,
        )
        draw.text(
            (16, header_h + 36),
            "NO VISIBLE OAM POSES CAPTURED FOR THIS SPRITE IN THIS CONTEXT",
            fill=(255, 110, 110),
            font=font,
        )
        out_png.parent.mkdir(parents=True, exist_ok=True)
        sheet.save(out_png)
        return {
            "sheet_png": str(out_png),
            "banner_title": banner_title,
            "image_width": img_w,
            "image_height": img_h,
            "scale": scale,
            "columns": 1,
            "rows": 0,
            "pose_count": 0,
        }

    # Compute shared native sprite bounds across all poses so animation frames stay registered.
    spr_min_x = min(
        min(p.bbox_rel[0], p.hitbox.rel_x if (show_hitbox and p.hitbox.active) else p.bbox_rel[0])
        for p in poses
    )
    spr_min_y = min(
        min(p.bbox_rel[1], p.hitbox.rel_y if (show_hitbox and p.hitbox.active) else p.bbox_rel[1])
        for p in poses
    )
    spr_max_x = max(
        max(p.bbox_rel[2], p.hitbox.rel_x + p.hitbox.width if (show_hitbox and p.hitbox.active) else p.bbox_rel[2])
        for p in poses
    )
    spr_max_y = max(
        max(p.bbox_rel[3], p.hitbox.rel_y + p.hitbox.height if (show_hitbox and p.hitbox.active) else p.bbox_rel[3])
        for p in poses
    )
    spr_min_x = min(spr_min_x, 0) - native_pad
    spr_min_y = min(spr_min_y, 0) - native_pad
    spr_max_x = max(spr_max_x, spr_min_x + 24) + native_pad
    spr_max_y = max(spr_max_y, spr_min_y + 24) + native_pad
    spr_baseline_y = max(p.bbox_rel[3] for p in poses)

    # Compute Link viewport aligned by feet baseline beside the sprite.
    placeholder_rgba, placeholder_bbox = _draw_link_placeholder()
    link_boxes: list[tuple[int, int, int, int]] = []
    if show_link:
        uses_placeholder = False
        for p in poses:
            if p.link_bbox_rel is not None:
                link_boxes.append(p.link_bbox_rel)
            elif fallback_link_bbox_rel is not None:
                link_boxes.append(fallback_link_bbox_rel)
            else:
                uses_placeholder = True
        if uses_placeholder or not link_boxes:
            link_boxes.append(placeholder_bbox)
        if show_hitbox:
            lhx, lhy, lhw, lhh = LINK_HITBOX_REL
            link_boxes.append((lhx, lhy, lhx + lhw, lhy + lhh))
        link_min_x = min(b[0] for b in link_boxes) - native_pad
        link_min_y = min(b[1] for b in link_boxes) - native_pad
        link_max_x = max(b[2] for b in link_boxes) + native_pad
        link_max_y = max(b[3] for b in link_boxes) + native_pad
        link_baseline_y = max(b[3] for b in link_boxes)
        link_nat_w = max(20, link_max_x - link_min_x)
        # Unified vertical native span aligned on feet baseline (baseline -> 0 in baseline space).
        top_above_base = max(spr_baseline_y - spr_min_y, link_baseline_y - link_min_y)
        bot_below_base = max(spr_max_y - spr_baseline_y, link_max_y - link_baseline_y)
    else:
        link_min_x = link_min_y = link_max_x = link_max_y = link_baseline_y = link_nat_w = 0
        top_above_base = spr_baseline_y - spr_min_y
        bot_below_base = spr_max_y - spr_baseline_y

    spr_nat_w = max(24, spr_max_x - spr_min_x)
    cell_nat_h = max(28, top_above_base + bot_below_base)
    cell_nat_w = (link_nat_w + native_gap + spr_nat_w) if show_link else spr_nat_w

    stage_w = max(260, cell_nat_w * scale)
    stage_h = cell_nat_h * scale
    card_w = stage_w
    card_h = stage_h + footer_h
    cols = min(columns, len(poses))
    rows = math.ceil(len(poses) / cols)

    sheet_w = max(768, pad_px + cols * (card_w + pad_px))
    sheet_h = header_h + pad_px + rows * (card_h + pad_px)
    sheet = Image.new("RGB", (sheet_w, sheet_h), (16, 19, 27))
    sdraw = ImageDraw.Draw(sheet)

    # Sheet header banner
    sdraw.rectangle([0, 0, sheet_w - 1, header_h - 1], fill=(22, 27, 38))
    sdraw.line([0, header_h - 1, sheet_w - 1, header_h - 1], fill=(58, 68, 88))
    line2 = (
        f"ROM {rom_sha256[:12]}  |  {scale}x nearest  |  mode={capture_mode} ({provenance or 'n/a'})  |  "
        f"frames={frames_captured}  poses={len(poses)}  |  HB: Red=harmful Cyan=harmless Green=Link(8x8)"
    )
    sdraw.text((12, 10), banner_title, fill=title_fill, font=font)
    sdraw.text((12, 30), line2, fill=(168, 182, 206), font=font)

    # Center the card stage horizontally if card_w was padded to min caption width (260px)
    stage_x_pad = (card_w - cell_nat_w * scale) // 2
    baseline_px_y = top_above_base * scale
    link_origin_x = stage_x_pad - link_min_x * scale
    link_origin_y = baseline_px_y - link_baseline_y * scale
    spr_stage_left = stage_x_pad + ((link_nat_w + native_gap) * scale if show_link else 0)
    spr_origin_x = spr_stage_left - spr_min_x * scale
    spr_origin_y = baseline_px_y - spr_baseline_y * scale
    divider_x = stage_x_pad + (link_nat_w + native_gap // 2) * scale

    checker_base = _make_checkerboard(card_w, stage_h, 8 * scale)

    for idx, pose in enumerate(poses):
        col = idx % cols
        row = idx // cols
        cx = pad_px + col * (card_w + pad_px)
        cy = header_h + pad_px + row * (card_h + pad_px)

        stage = checker_base.copy()
        st_draw = ImageDraw.Draw(stage)
        # Ground baseline guide line
        st_draw.line([0, baseline_px_y, card_w - 1, baseline_px_y], fill=(64, 72, 92, 180))
        if show_link:
            st_draw.line([divider_x, 4, divider_x, stage_h - 5], fill=(64, 72, 92, 210))
            l_rgba = pose.link_rgba or fallback_link_rgba or placeholder_rgba
            l_bbox = pose.link_bbox_rel or fallback_link_bbox_rel or placeholder_bbox
            l_scaled = l_rgba.resize((l_rgba.width * scale, l_rgba.height * scale), NEAREST)
            lx_px = link_origin_x + l_bbox[0] * scale
            ly_px = link_origin_y + l_bbox[1] * scale
            stage = _composite_at(stage, l_scaled, lx_px, ly_px)
            if show_hitbox:
                stage = _draw_hitbox_overlay(
                    stage,
                    link_origin_x,
                    link_origin_y,
                    scale,
                    pose.link_hitbox,
                    color=(72, 230, 110),
                    fill_alpha=28,
                    outline_width=1,
                )

        s_scaled = pose.sprite_rgba.resize((pose.sprite_rgba.width * scale, pose.sprite_rgba.height * scale), NEAREST)
        sx_px = spr_origin_x + pose.bbox_rel[0] * scale
        sy_px = spr_origin_y + pose.bbox_rel[1] * scale
        stage = _composite_at(stage, s_scaled, sx_px, sy_px)

        if show_hitbox:
            hb_color = (64, 224, 255) if pose.hitbox.harmless else (255, 72, 72)
            stage = _draw_hitbox_overlay(
                stage,
                spr_origin_x,
                spr_origin_y,
                scale,
                pose.hitbox,
                color=hb_color,
                fill_alpha=34,
                outline_width=2,
            )
            # Origin (0, 0) crosshair tick
            od = ImageDraw.Draw(stage)
            tick = max(3, scale)
            od.line([spr_origin_x - tick, spr_origin_y, spr_origin_x + tick, spr_origin_y], fill=(255, 215, 80, 220))
            od.line([spr_origin_x, spr_origin_y - tick, spr_origin_x, spr_origin_y + tick], fill=(255, 215, 80, 220))

        sheet.paste(stage.convert("RGB"), (cx, cy))
        # Card footer bar
        fy = cy + stage_h
        sdraw.rectangle([cx, fy, cx + card_w - 1, cy + card_h - 1], fill=(22, 27, 38))
        sdraw.rectangle([cx, cy, cx + card_w - 1, cy + card_h - 1], outline=(58, 68, 88))
        sdraw.line([cx, fy, cx + card_w - 1, fy], fill=(58, 68, 88))

        pw = pose.bbox_rel[2] - pose.bbox_rel[0]
        ph = pose.bbox_rel[3] - pose.bbox_rel[1]
        hb_tag = (
            f"hb=${pose.hitbox.index:02X}({pose.hitbox.width}x{pose.hitbox.height})"
            if pose.hitbox.active else f"hb=${pose.hitbox.index:02X}(OFF)"
        )
        cap1 = f"P{idx + 1:02d}  f{pose.first_frame:04d} (x{pose.occurrences})  act=${pose.action:02X} st=${pose.state:02X}"
        cap2 = f"oam={len(pose.oam_items)}  {pw}x{ph}px  {hb_tag}  #{pose.pose_hash[:8]}"
        sdraw.text((cx + 6, fy + 4), cap1, fill=(235, 240, 248), font=font)
        sdraw.text((cx + 6, fy + 18), cap2, fill=(165, 178, 198), font=font)

    out_png.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_png)
    return {
        "sheet_png": str(out_png),
        "banner_title": banner_title,
        "image_width": sheet_w,
        "image_height": sheet_h,
        "scale": scale,
        "columns": cols,
        "rows": rows,
        "pose_count": len(poses),
    }


# ---------------------------------------------------------------------------
# Per-build manifest & offline manifest diff
# ---------------------------------------------------------------------------

def build_manifest(
    *,
    rom_path: str,
    rom_sha256: str,
    sprite_meta: dict[str, Any],
    contexts: list[dict[str, Any]],
    scale: int,
    frames_requested: int,
    stride: int,
    subtype_filter: int | None,
    show_hitbox: bool,
    show_link: bool,
) -> dict[str, Any]:
    total_poses = sum(int(c.get("unique_pose_count", len(c.get("poses", [])))) for c in contexts)
    any_diagnostic = any(bool(c.get("diagnostic", False)) for c in contexts)
    all_baseline_eligible = bool(contexts) and all(bool(c.get("baseline_eligible", False)) for c in contexts)
    return {
        "schema": SCHEMA_MANIFEST,
        "tool": "Scripts/QA/sprite_contact_sheet.py",
        "oam_attribution": OAM_ATTRIBUTION_METHOD,
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "rom_path": rom_path,
        "rom_sha256": rom_sha256,
        "sprite_id": sprite_meta["sprite_id"],
        "sprite_id_int": sprite_meta["sprite_id_int"],
        "sprite_name": sprite_meta["name"],
        "is_custom": bool(sprite_meta["is_custom"]),
        "subtype_filter": f"0x{subtype_filter:02X}" if subtype_filter is not None else None,
        "scale": scale,
        "frames_requested": frames_requested,
        "stride": stride,
        "show_hitbox": show_hitbox,
        "show_link": show_link,
        "diagnostic": any_diagnostic,
        "baseline_eligible": all_baseline_eligible,
        "context_count": len(contexts),
        "total_unique_poses": total_poses,
        "contexts": contexts,
    }


def _validate_manifest(doc: Any, label: str) -> dict[str, Any]:
    if not isinstance(doc, dict) or doc.get("schema") != SCHEMA_MANIFEST:
        raise ValueError(f"{label} is not a {SCHEMA_MANIFEST} manifest")
    if not isinstance(doc.get("contexts"), list):
        raise ValueError(f"{label} missing 'contexts' list")
    return doc


def diff_manifests(before: dict[str, Any], after: dict[str, Any]) -> dict[str, Any]:
    """Compare two per-build sprite contact sheet manifests by context and pose hashes."""
    _validate_manifest(before, "before")
    _validate_manifest(after, "after")

    b_map = {str(c["context_id"]): c for c in before["contexts"]}
    a_map = {str(c["context_id"]): c for c in after["contexts"]}
    added_contexts = sorted(set(a_map) - set(b_map))
    removed_contexts = sorted(set(b_map) - set(a_map))
    common = sorted(set(a_map) & set(b_map))

    context_diffs: list[dict[str, Any]] = []
    changed_context_count = 0
    for cid in common:
        bc, ac = b_map[cid], a_map[cid]
        b_poses = {p["pose_hash"]: p for p in bc.get("poses", [])}
        a_poses = {p["pose_hash"]: p for p in ac.get("poses", [])}
        unchanged = sorted(set(b_poses) & set(a_poses))
        only_b = [b_poses[h] for h in sorted(set(b_poses) - set(a_poses))]
        only_a = [a_poses[h] for h in sorted(set(a_poses) - set(b_poses))]

        # Classify palette-only or hitbox-only changes when oam_tile_hash still matches.
        b_by_oam: dict[str, list[dict[str, Any]]] = {}
        for p in only_b:
            b_by_oam.setdefault(p.get("oam_tile_hash", ""), []).append(p)

        recolored: list[dict[str, Any]] = []
        hitbox_changed: list[dict[str, Any]] = []
        matched_b_hashes: set[str] = set()
        matched_a_hashes: set[str] = set()
        for ap in only_a:
            oam_h = ap.get("oam_tile_hash", "")
            for bp in b_by_oam.get(oam_h, ()):
                if bp["pose_hash"] in matched_b_hashes:
                    continue
                same_hb = bp.get("hitbox_hash") == ap.get("hitbox_hash")
                same_px = bp.get("pixel_sha256") == ap.get("pixel_sha256")
                if same_hb and not same_px:
                    recolored.append({
                        "oam_tile_hash": oam_h,
                        "before_pose_hash": bp["pose_hash"],
                        "after_pose_hash": ap["pose_hash"],
                    })
                    matched_b_hashes.add(bp["pose_hash"])
                    matched_a_hashes.add(ap["pose_hash"])
                    break
                if same_px and not same_hb:
                    hitbox_changed.append({
                        "oam_tile_hash": oam_h,
                        "before_pose_hash": bp["pose_hash"],
                        "after_pose_hash": ap["pose_hash"],
                        "before_hitbox": bp.get("hitbox"),
                        "after_hitbox": ap.get("hitbox"),
                    })
                    matched_b_hashes.add(bp["pose_hash"])
                    matched_a_hashes.add(ap["pose_hash"])
                    break

        added_poses = [p["pose_hash"] for p in only_a if p["pose_hash"] not in matched_a_hashes]
        removed_poses = [p["pose_hash"] for p in only_b if p["pose_hash"] not in matched_b_hashes]
        cgram_changed = bool(bc.get("cgram_obj_sha256") != ac.get("cgram_obj_sha256"))
        ctx_changed = bool(added_poses or removed_poses or recolored or hitbox_changed or cgram_changed)
        if ctx_changed:
            changed_context_count += 1
        context_diffs.append({
            "context_id": cid,
            "changed": ctx_changed,
            "cgram_obj_changed": cgram_changed,
            "unchanged_pose_count": len(unchanged),
            "added_poses": added_poses,
            "removed_poses": removed_poses,
            "recolored_poses": recolored,
            "hitbox_changed_poses": hitbox_changed,
        })

    has_changes = bool(added_contexts or removed_contexts or changed_context_count)
    before_baseline_eligible = bool(before.get("baseline_eligible", False)) and not bool(
        before.get("diagnostic", False)
    )
    after_baseline_eligible = bool(after.get("baseline_eligible", False)) and not bool(
        after.get("diagnostic", False)
    )
    baseline_warning = (
        None
        if before_baseline_eligible
        else (
            "before manifest has baseline_eligible=false "
            "(diagnostic/non-earned baseline); refusing as authoritative baseline under --fail-on-diff"
        )
    )
    return {
        "schema": SCHEMA_DIFF,
        "sprite_id": after.get("sprite_id"),
        "sprite_name": after.get("sprite_name"),
        "before_rom_sha256": before.get("rom_sha256"),
        "after_rom_sha256": after.get("rom_sha256"),
        "before_baseline_eligible": before_baseline_eligible,
        "after_baseline_eligible": after_baseline_eligible,
        "baseline_warning": baseline_warning,
        "has_changes": has_changes,
        "added_contexts": added_contexts,
        "removed_contexts": removed_contexts,
        "changed_context_count": changed_context_count,
        "contexts": context_diffs,
    }


def _warn_ineligible_before_baseline(diff_doc: dict[str, Any]) -> None:
    if not diff_doc.get("before_baseline_eligible", False):
        msg = diff_doc.get("baseline_warning") or (
            "before manifest has baseline_eligible=false (diagnostic/non-earned baseline)"
        )
        print(f"WARNING: {msg}", file=sys.stderr)


def format_diff_markdown(diff_doc: dict[str, Any]) -> str:
    lines = [
        f"# Sprite Contact Sheet Diff — {diff_doc.get('sprite_id')} ({diff_doc.get('sprite_name')})",
        "",
        f"- **Before ROM:** `{str(diff_doc.get('before_rom_sha256') or '')[:12]}`",
        f"- **After ROM:** `{str(diff_doc.get('after_rom_sha256') or '')[:12]}`",
        f"- **Before baseline eligible:** `{bool(diff_doc.get('before_baseline_eligible', False))}`",
        f"- **After baseline eligible:** `{bool(diff_doc.get('after_baseline_eligible', False))}`",
        f"- **Status:** {'CHANGED' if diff_doc.get('has_changes') else 'UNCHANGED'}",
    ]
    if not diff_doc.get("before_baseline_eligible", False):
        warn_msg = diff_doc.get("baseline_warning") or (
            "before manifest has baseline_eligible=false (diagnostic/non-earned baseline)"
        )
        lines.append(f"- **WARNING:** {warn_msg}")
    lines.append("")
    if diff_doc.get("added_contexts"):
        lines.append(f"- **Added contexts:** {', '.join(f'`{c}`' for c in diff_doc['added_contexts'])}")
    if diff_doc.get("removed_contexts"):
        lines.append(f"- **Removed contexts:** {', '.join(f'`{c}`' for c in diff_doc['removed_contexts'])}")
    if diff_doc.get("contexts"):
        lines += [
            "",
            "| Context | Status | Unchanged | Added | Removed | Recolored | Hitbox Changed | CGRAM |",
            "|---|---|---:|---:|---:|---:|---:|---|",
        ]
        for c in diff_doc["contexts"]:
            lines.append(
                f"| `{c['context_id']}` | {'CHANGED' if c['changed'] else 'same'} | "
                f"{c['unchanged_pose_count']} | {len(c['added_poses'])} | {len(c['removed_poses'])} | "
                f"{len(c['recolored_poses'])} | {len(c['hitbox_changed_poses'])} | "
                f"{'changed' if c['cgram_obj_changed'] else 'same'} |"
            )
    return "\n".join(lines) + "\n"


def format_summary_markdown(manifest: dict[str, Any]) -> str:
    diag_note = "YES (excluded from baselines)" if manifest.get("diagnostic") else "no"
    lines = [
        f"# Sprite Contact Sheet — {manifest['sprite_id']} ({manifest['sprite_name']})",
        "",
        f"- **ROM:** `{manifest['rom_path']}` (`{manifest['rom_sha256'][:12]}`)",
        f"- **Scale:** `{manifest['scale']}x` nearest-neighbor  |  **OAM attribution:** `{manifest.get('oam_attribution', OAM_ATTRIBUTION_METHOD)}`",
        f"- **Diagnostic:** {diag_note}  |  **Baseline eligible:** `{bool(manifest.get('baseline_eligible', False))}`",
        f"- **Contexts captured:** {manifest['context_count']}  |  **Total unique poses:** {manifest['total_unique_poses']}",
        "",
        "| Context | Location | Spriteset | Palette | Mode / Provenance | Frames | Poses | Sheet |",
        "|---|---|---|---|---|---:|---:|---|",
    ]
    for c in manifest["contexts"]:
        label_tag = f" [{c['fixture_label']}]" if c.get("fixture_label") else ""
        lines.append(
            f"| `{c['context_id']}` | `{c['location_id']}` | `{c['spriteset']}` | `{c['palette_id']}` | "
            f"{c['capture_mode']}{label_tag} (`{c['provenance']}`) | {c['frames_captured']} | "
            f"{c['unique_pose_count']} | `{Path(c['sheet_png']).name}` |"
        )
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# Live capture driver (LakeSnesRuntime + combat_lab)
# ---------------------------------------------------------------------------

def build_stimulus_schedule(
    frames: int,
    *,
    stride: int = DEFAULT_STRIDE,
    poke_attack: bool = False,
) -> list[tuple[str, int]]:
    """Build deterministic (button, frames) input sequence cycling idle + combat_lab.DIRECTIONS."""
    if frames <= 0:
        return []
    step = max(1, stride)
    idle_head = max(1, frames // 4)
    tail = max(0, frames // 6)
    active = max(0, frames - idle_head - tail)
    raw_blocks: list[tuple[str, int]] = [("", idle_head)]
    dirs = combat_lab.DIRECTIONS
    rem = active
    turn = 0
    while rem > 0:
        d = dirs[turn % len(dirs)]
        move_n = min(10, rem)
        raw_blocks.append((d, move_n))
        rem -= move_n
        if rem > 0 and poke_attack and (turn % 2 == 1):
            atk_n = min(4, rem)
            raw_blocks.append(("B", atk_n))
            rem -= atk_n
        if rem > 0:
            pause_n = min(14, rem)
            raw_blocks.append(("", pause_n))
            rem -= pause_n
        turn += 1
    if tail > 0:
        raw_blocks.append(("", tail))

    # Slice blocks to capture stride chunks so every sample frame uses combat_lab.apply cleanly.
    out: list[tuple[str, int]] = []
    for btn, count in raw_blocks:
        left = count
        while left > 0:
            chunk = min(step, left)
            out.append((btn, chunk))
            left -= chunk
    return out


def _parse_input_tape(raw_text: str, source_label: str) -> list[tuple[str, int]]:
    """Parse JSON input tape text ([[button, frames], ...], [{button, frames}], or {tape: [...]})."""
    doc = json.loads(raw_text)
    raw = doc.get("tape", doc) if isinstance(doc, dict) else doc
    if not isinstance(raw, list):
        raise ValueError(f"Input tape must be a list or dict with 'tape': {source_label}")
    out: list[tuple[str, int]] = []
    for entry in raw:
        if isinstance(entry, (list, tuple)) and len(entry) == 2:
            out.append((str(entry[0]), int(entry[1])))
        elif isinstance(entry, dict) and "frames" in entry:
            out.append((str(entry.get("button", "")), int(entry["frames"])))
        else:
            raise ValueError(f"Unsupported tape entry in {source_label}: {entry!r}")
    return out


def load_input_tape_with_metadata(path: Path) -> tuple[list[tuple[str, int]], str, str]:
    """Load an input tape and return (steps, resolved_path_str, raw_bytes_sha256)."""
    resolved = Path(path).expanduser().resolve()
    raw_bytes = resolved.read_bytes()
    tape_sha256 = hashlib.sha256(raw_bytes).hexdigest()
    steps = _parse_input_tape(raw_bytes.decode("utf-8"), str(resolved))
    return steps, str(resolved), tape_sha256


def load_input_tape(path: Path) -> list[tuple[str, int]]:
    """Load a JSON input tape ([[button, frames], ...], [{button, frames}], or {tape: [...]})."""
    steps, _resolved, _sha = load_input_tape_with_metadata(path)
    return steps


def _tape_is_nonempty(tape: Sequence[tuple[str, int]] | None) -> bool:
    """Return True iff tape contains at least one positive-frame input step."""
    return bool(tape) and any(int(frames) > 0 for _, frames in tape)


def spawn_sprite_in_runtime(
    rt: Any,
    rom_bytes: bytes,
    sprite_id: int,
    subtype: int = 0,
    *,
    offset_xy: tuple[int, int] = (32, 0),
) -> int:
    """Diagnostic fixture only: clear all 16 slots and poke sprite_id into slot 0 near Link."""
    import oam_alloc_sweep as oas

    rom = _unheadered_rom(rom_bytes)
    for slot in range(16):
        rt.w8(0x7E0000 + SPR_STATE + slot, 0)
    slot = 0
    lx = rt.u16(0x7E0000 + combat_lab.LINK_X)
    ly = rt.u16(0x7E0000 + combat_lab.LINK_Y)
    floor = rt.u8(0x7E00EE)
    for arr in oas.RESET_ARRAYS:
        rt.w8(0x7E0000 + arr + slot, 0)
    for arr, snes_table in oas.PROP_TABLES.items():
        pc = oas.lorom_pc(snes_table) + sprite_id
        if pc < len(rom):
            rt.w8(0x7E0000 + arr + slot, rom[pc])
    prop_pc = oas.lorom_pc(oas.OAMPROP_TABLE) + sprite_id
    prop = rom[prop_pc] if prop_pc < len(rom) else 0
    rt.w8(0x7E0E60 + slot, prop)
    rt.w8(0x7E0000 + SPR_OAMPROP + slot, prop & 0x0F)
    x = (lx + offset_xy[0]) & 0xFFFF
    y = (ly + offset_xy[1]) & 0xFFFF
    rt.w8(0x7E0000 + SPR_X + slot, x & 0xFF)
    rt.w8(0x7E0000 + SPR_XH + slot, (x >> 8) & 0xFF)
    rt.w8(0x7E0000 + SPR_Y + slot, y & 0xFF)
    rt.w8(0x7E0000 + SPR_YH + slot, (y >> 8) & 0xFF)
    rt.w8(0x7E0000 + SPR_ID + slot, sprite_id & 0xFF)
    rt.w8(0x7E0000 + SPR_SUBTYPE + slot, subtype & 0xFF)
    rt.w8(0x7E0000 + SPR_LAYER + slot, floor)
    rt.w8(0x7E0000 + SPR_STATE + slot, 0x08)
    combat_lab.apply(rt, [("", 4)])
    return slot


@dataclass(frozen=True)
class RuntimePrepResult:
    effective_mode: str
    provenance: str
    evidence_class: str
    diagnostic: bool
    baseline_eligible: bool
    fixture_label: str = ""
    diagnostic_reason: str | None = None


def _build_fixture_label(*, placed: bool, effective_mode: str, evidence_class: str) -> str:
    tags: list[str] = []
    if not placed:
        tags.append("FIXTURE / not placed")
    if effective_mode == "diagnostic_spawn":
        tags.append("DIAGNOSTIC SPAWN")
    elif evidence_class.startswith("diagnostic_") and evidence_class != "diagnostic_unplaced":
        tags.append(f"DIAGNOSTIC ({evidence_class.removeprefix('diagnostic_')})")
    return " | ".join(tags)


def _prepare_runtime_context(
    rt: Any,
    rom_bytes: bytes,
    context: SpriteContext,
    sprite_id: int,
    *,
    mode: str,
    subtype: int,
    subtype_filter: int | None,
    state_path: Path | None,
    sram_path: Path | None,
    tape: Sequence[tuple[str, int]] | None,
    profile: dict[str, Any] | None,
    entrance_override: int | None,
    exit_room_override: int | None,
    cold_boot: bool = False,
) -> RuntimePrepResult:
    """Navigate runtime into context; default 'visit' observes only (never clears/spawns)."""
    if mode not in ("visit", "spawn"):
        raise ValueError(f"Unsupported capture mode {mode!r}; expected 'visit' or 'spawn'")
    if cold_boot and (state_path is not None or sram_path is not None):
        raise ValueError("--cold-boot is mutually exclusive with --state and --sram")

    if state_path is not None:
        state_blob = state_path.read_bytes()
        rt.load_state(state_blob, state_path=state_path)
        if profile is not None:
            combat_lab.enter_arena(rt, profile)
            prov = f"combat_lab_profile:{profile['id']}"
            ev_class = "diagnostic_combat_lab_profile"
        else:
            prov = f"savestate:{state_path.name}"
            ev_class = "diagnostic_savestate"
        if tape:
            combat_lab.apply(rt, tape)
        if mode == "spawn":
            spawn_sprite_in_runtime(rt, rom_bytes, sprite_id, subtype)
            return RuntimePrepResult(
                effective_mode="diagnostic_spawn",
                provenance=f"{prov}+diagnostic_spawn_fixture",
                evidence_class="diagnostic_spawn",
                diagnostic=True,
                baseline_eligible=False,
                fixture_label=_build_fixture_label(
                    placed=context.placed, effective_mode="diagnostic_spawn", evidence_class="diagnostic_spawn"
                ),
            )
        return RuntimePrepResult(
            effective_mode="visit",
            provenance=prov,
            evidence_class=ev_class,
            diagnostic=True,
            baseline_eligible=False,
            fixture_label=_build_fixture_label(
                placed=context.placed, effective_mode="visit", evidence_class=ev_class
            ),
        )

    if sram_path is not None:
        sram_bytes = sram_path.read_bytes()
        if not rt.load_sram(sram_bytes):
            raise RuntimeError(
                f"emulator rejected SRAM file {sram_path} "
                f"(load_sram returned False, size={len(sram_bytes)})"
            )
        rt.boot_to_playable(use_cache=False, seed_sram=False)
        if tape:
            combat_lab.apply(rt, tape)
            prov = f"sram_tape:{sram_path.name}"
        else:
            prov = f"sram:{sram_path.name}"
        if mode == "spawn":
            spawn_sprite_in_runtime(rt, rom_bytes, sprite_id, subtype)
            return RuntimePrepResult(
                effective_mode="diagnostic_spawn",
                provenance=f"{prov}+diagnostic_spawn_fixture",
                evidence_class="diagnostic_spawn",
                diagnostic=True,
                baseline_eligible=False,
                fixture_label=_build_fixture_label(
                    placed=context.placed, effective_mode="diagnostic_spawn", evidence_class="diagnostic_spawn"
                ),
            )
        return RuntimePrepResult(
            effective_mode="visit",
            provenance=prov,
            evidence_class="diagnostic_sram",
            diagnostic=True,
            baseline_eligible=False,
            fixture_label=_build_fixture_label(
                placed=context.placed, effective_mode="visit", evidence_class="diagnostic_sram"
            ),
        )

    if cold_boot:
        sram_loaded = bool(rt.load_sram(bytes(BLANK_SRAM_SIZE)))
        rt.boot_to_playable(use_cache=False, seed_sram=False)
        has_tape = _tape_is_nonempty(tape)
        prov = "cold_boot_blank_sram+tape" if has_tape else "cold_boot_blank_sram"
        diag_reason: str | None = None
        if not sram_loaded:
            prov = f"{prov}+sram_load_failed(load_sram_returned_false,size={BLANK_SRAM_SIZE})"
            diag_reason = (
                f"load_sram returned False when loading {BLANK_SRAM_SIZE}-byte blank SRAM buffer; "
                "cannot guarantee blank-battery cold boot"
            )
        if has_tape and tape is not None:
            combat_lab.apply(rt, tape)
        if mode == "spawn":
            spawn_sprite_in_runtime(rt, rom_bytes, sprite_id, subtype)
            return RuntimePrepResult(
                effective_mode="diagnostic_spawn",
                provenance=f"{prov}+diagnostic_spawn_fixture",
                evidence_class="diagnostic_spawn",
                diagnostic=True,
                baseline_eligible=False,
                fixture_label=_build_fixture_label(
                    placed=context.placed, effective_mode="diagnostic_spawn", evidence_class="diagnostic_spawn"
                ),
                diagnostic_reason=diag_reason,
            )
        if not sram_loaded:
            ev_class = "diagnostic_cold_boot_sram_not_loaded"
            is_earned = False
        elif not has_tape:
            ev_class = "diagnostic_cold_boot_no_tape"
            is_earned = False
        elif not context.placed:
            ev_class = "diagnostic_unplaced"
            is_earned = False
        else:
            ev_class = "earned_play"
            is_earned = True
        return RuntimePrepResult(
            effective_mode="visit",
            provenance=prov,
            evidence_class=ev_class,
            diagnostic=not is_earned,
            baseline_eligible=is_earned,
            fixture_label=_build_fixture_label(
                placed=context.placed, effective_mode="visit", evidence_class=ev_class
            ),
            diagnostic_reason=diag_reason,
        )

    # Debug-load navigation into the discovered room/area context (labelled diagnostic per AGENTS.md).
    rt.boot_to_playable()
    if context.scope == "unknown":
        if mode != "spawn":
            raise RuntimeError(
                f"Sprite 0x{sprite_id:02X} has no static ROM placement; "
                "default --mode visit observes only. Pass --cold-boot + --tape, --sram, --state, "
                "or explicit --mode spawn (diagnostic)."
            )
        prov = "diagnostic_boot_no_placement"
    elif context.scope == "dungeon":
        ent_id = entrance_override if entrance_override is not None else (
            context.entrance_ids[0] if context.entrance_ids else None
        )
        if ent_id is None:
            loc_str = f"0x{context.primary_location_id:04X}" if context.primary_location_id is not None else "unknown"
            raise RuntimeError(
                f"Dungeon room {loc_str} has no direct ROM entrance "
                "(silent fallback to unrelated entrance 0x01 is disabled because it loads unrelated room graphics); "
                "pass --cold-boot + --tape, --sram + --tape, --state, or an explicit --entrance ID."
            )
        expected_room = (
            context.primary_location_id
            if (entrance_override is None or ent_id in context.entrance_ids)
            else None
        )
        rt.enter_entrance(ent_id, expected_room=expected_room)
        combat_lab.apply(rt, [("", 24)])
        prov = (
            f"diagnostic_entrance_override:0x{ent_id:02X}"
            if (entrance_override is not None and ent_id not in context.entrance_ids)
            else f"diagnostic_debug_entrance:0x{ent_id:02X}"
        )
    else:
        import lakesnes_gauntlet as lg
        import scenarios as sc

        via_room = exit_room_override if exit_room_override is not None else (
            context.via_rooms[0] if context.via_rooms else None
        )
        if via_room is None:
            loc_str = f"0x{context.primary_location_id:02X}" if context.primary_location_id is not None else "unknown"
            raise RuntimeError(
                f"Overworld area {loc_str} has no direct ROM exit via_room "
                "(silent fallback to unrelated area 0x23 is disabled); "
                "pass --cold-boot + --tape, --sram + --tape, --state, or an explicit --exit-room ID."
            )
        if context.phase == 0:
            rt.apply_writes([*sc.DEFAULT_PART0_STORM, {"addr": lg.WRAM_TIME_HOURS, "value": 12}])
        else:
            hour = 21 if context.phase == 2 else 12
            writes = [*sc.DEFAULT_POST_INTRO_KALYXO, {"addr": lg.WRAM_TIME_HOURS, "value": hour}]
            if context.primary_location_id is not None and 0x40 <= context.primary_location_id < 0x80:
                writes.append({"addr": lg.SRAM_SAVED_WORLD, "value": 0x40})
                writes.append({"addr": 0x7E0FFF, "value": 0x01})
            rt.apply_writes(writes)
        expected_area = (
            context.primary_location_id
            if (exit_room_override is None or via_room in context.via_rooms)
            else None
        )
        rt.load_overworld(via_room, expected_area=expected_area)
        combat_lab.apply(rt, [("", 24)])
        prov = (
            f"diagnostic_exit_override:0x{via_room:04X}"
            if (exit_room_override is not None and via_room not in context.via_rooms)
            else f"diagnostic_debug_overworld_exit:0x{via_room:04X}"
        )

    if tape:
        combat_lab.apply(rt, tape)
    if mode == "spawn":
        spawn_sprite_in_runtime(rt, rom_bytes, sprite_id, subtype)
        return RuntimePrepResult(
            effective_mode="diagnostic_spawn",
            provenance=f"{prov}+diagnostic_spawn_fixture",
            evidence_class="diagnostic_spawn",
            diagnostic=True,
            baseline_eligible=False,
            fixture_label=_build_fixture_label(
                placed=context.placed, effective_mode="diagnostic_spawn", evidence_class="diagnostic_spawn"
            ),
        )
    return RuntimePrepResult(
        effective_mode="visit",
        provenance=prov,
        evidence_class="diagnostic_debug_load",
        diagnostic=True,
        baseline_eligible=False,
        fixture_label=_build_fixture_label(
            placed=context.placed, effective_mode="visit", evidence_class="diagnostic_debug_load"
        ),
    )


def capture_context_with_runtime(
    rt: Any,
    rom_bytes: bytes,
    context: SpriteContext,
    sprite_meta: dict[str, Any],
    out_dir: Path,
    *,
    frames: int = DEFAULT_FRAMES,
    stride: int = DEFAULT_STRIDE,
    scale: int = DEFAULT_SCALE,
    columns: int = DEFAULT_COLUMNS,
    mode: str = "visit",
    subtype_filter: int | None = None,
    group_siblings: bool = False,
    show_hitbox: bool = True,
    show_link: bool = True,
    save_poses: bool = False,
    poke_attack: bool = False,
    dismiss_dialogue: bool = True,
    prepare: bool = True,
    state_path: Path | None = None,
    sram_path: Path | None = None,
    tape: Sequence[tuple[str, int]] | None = None,
    tape_path: Path | str | None = None,
    tape_sha256: str | None = None,
    profile: dict[str, Any] | None = None,
    entrance_override: int | None = None,
    exit_room_override: int | None = None,
    cold_boot: bool = False,
    settle_max_frames: int = SETTLE_MAX_FRAMES,
) -> dict[str, Any]:
    """Capture distinct OAM poses for one context and emit its >=3x contact sheet."""
    if mode not in ("visit", "spawn"):
        raise ValueError(f"Unsupported capture mode {mode!r}; expected 'visit' or 'spawn'")
    if cold_boot and (state_path is not None or sram_path is not None):
        raise ValueError("--cold-boot is mutually exclusive with --state and --sram")
    sprite_id = int(sprite_meta["sprite_id_int"])
    default_sub = subtype_filter if subtype_filter is not None else (context.subtypes[0] if context.subtypes else 0)
    entry_tape_path: str | None = None
    entry_tape_sha256: str | None = tape_sha256
    if tape_path is not None:
        resolved_tape = Path(tape_path).expanduser().resolve()
        entry_tape_path = str(resolved_tape)
        if entry_tape_sha256 is None and resolved_tape.is_file():
            entry_tape_sha256 = hashlib.sha256(resolved_tape.read_bytes()).hexdigest()

    if prepare:
        prep = _prepare_runtime_context(
            rt,
            rom_bytes,
            context,
            sprite_id,
            mode=mode,
            subtype=default_sub,
            subtype_filter=subtype_filter,
            state_path=state_path,
            sram_path=sram_path,
            tape=tape,
            profile=profile,
            entrance_override=entrance_override,
            exit_room_override=exit_room_override,
            cold_boot=cold_boot,
        )
    else:
        if mode == "spawn":
            prep = RuntimePrepResult(
                effective_mode="diagnostic_spawn",
                provenance="runtime_current_state",
                evidence_class="diagnostic_spawn",
                diagnostic=True,
                baseline_eligible=False,
                fixture_label=_build_fixture_label(
                    placed=context.placed, effective_mode="diagnostic_spawn", evidence_class="diagnostic_spawn"
                ),
            )
        else:
            ev_class = "observed_runtime" if context.placed else "diagnostic_unplaced"
            prep = RuntimePrepResult(
                effective_mode="visit",
                provenance="runtime_current_state",
                evidence_class=ev_class,
                diagnostic=not context.placed,
                baseline_eligible=context.placed,
                fixture_label=_build_fixture_label(
                    placed=context.placed, effective_mode="visit", evidence_class=ev_class
                ),
            )

    collector = PoseCollector(
        sprite_id,
        subtype_filter=subtype_filter,
        group_siblings=group_siblings,
    )
    schedule = build_stimulus_schedule(frames, stride=stride, poke_attack=poke_attack)
    frame_cursor = 0
    settled_wait_frames = 0
    settled_ok = True
    if prep.evidence_class == "earned_play":
        settled_ok, settled_wait_frames = _wait_for_first_settled_frame(
            rt,
            max_frames=settle_max_frames,
        )
    # Sample frame 0 (first settled frame for earned_play) and read live WRAM metadata.
    dump0 = scene_check.capture_lakesnes(rt, {"context_id": context.context_id, "frame": 0})
    live_wram_ctx = read_live_wram_context(dump0, rom_bytes)
    if prep.evidence_class == "earned_play":
        if not settled_ok or not _is_settled_playable_dump(dump0):
            live_mod = dump0.u8(WRAM_MODULE)
            live_sub = dump0.u8(WRAM_SUB)
            live_bright = dump0.u8(WRAM_BRIGHT)
            reason = (
                f"never reached a settled playable frame within {settled_wait_frames} idle frames "
                f"(module=0x{live_mod:02X}, sub=0x{live_sub:02X}, bright=0x{live_bright:02X})"
            )
            prep = RuntimePrepResult(
                effective_mode=prep.effective_mode,
                provenance=(
                    f"{prep.provenance}+unsettled("
                    f"mod=0x{live_mod:02X},sub=0x{live_sub:02X},bright=0x{live_bright:02X},"
                    f"waited={settled_wait_frames})"
                ),
                evidence_class="diagnostic_never_settled",
                diagnostic=True,
                baseline_eligible=False,
                fixture_label=_build_fixture_label(
                    placed=context.placed,
                    effective_mode=prep.effective_mode,
                    evidence_class="diagnostic_never_settled",
                ),
                diagnostic_reason=reason,
            )
        elif not _live_wram_matches_context(live_wram_ctx, context):
            live_scope = live_wram_ctx.get("scope", "unknown")
            live_loc = live_wram_ctx.get("location_id", "unknown")
            exp_fmt = (lambda x: f"0x{x:04X}") if context.scope == "dungeon" else (lambda x: f"0x{x:02X}")
            exp_locs = ",".join(exp_fmt(x) for x in context.all_locations) if context.all_locations else "unknown"
            reason = (
                f"settled live WRAM location {live_scope}:{live_loc} does not match "
                f"target {context.scope}:{exp_locs}"
            )
            prep = RuntimePrepResult(
                effective_mode=prep.effective_mode,
                provenance=(
                    f"{prep.provenance}+route_mismatch("
                    f"live={live_scope}:{live_loc},expected={context.scope}:{exp_locs})"
                ),
                evidence_class="diagnostic_route_mismatch",
                diagnostic=True,
                baseline_eligible=False,
                fixture_label=_build_fixture_label(
                    placed=context.placed,
                    effective_mode=prep.effective_mode,
                    evidence_class="diagnostic_route_mismatch",
                ),
                diagnostic_reason=reason,
            )
    collector.observe(dump0, frame_index=0)

    for button, step_frames in schedule:
        if dismiss_dialogue and rt.u8(0x7E0000 + combat_lab.MODULE) == 0x0E:
            combat_lab.apply(rt, [("A", 4), ("", 4)])
        combat_lab.apply(rt, [(button, step_frames)])
        frame_cursor += step_frames
        dump = scene_check.capture_lakesnes(rt, {"context_id": context.context_id, "frame": frame_cursor})
        collector.observe(dump, frame_index=frame_cursor)

    ctx_dir = out_dir / context.context_id
    ctx_dir.mkdir(parents=True, exist_ok=True)
    sheet_png = ctx_dir / "contact_sheet.png"
    rom_sha256 = getattr(rt, "rom_sha256", hashlib.sha256(rom_bytes).hexdigest())

    sheet_info = compose_sprite_contact_sheet(
        collector.poses,
        sprite_meta=sprite_meta,
        context=context,
        rom_sha256=rom_sha256,
        out_png=sheet_png,
        scale=scale,
        columns=columns,
        show_hitbox=show_hitbox,
        show_link=show_link,
        capture_mode=prep.effective_mode,
        provenance=prep.provenance,
        fixture_label=prep.fixture_label,
        diagnostic=prep.diagnostic,
        live_wram_context=live_wram_ctx,
        frames_captured=collector.frames_captured,
        fallback_link_rgba=collector.fallback_link_rgba,
        fallback_link_bbox_rel=collector.fallback_link_bbox_rel,
    )

    if save_poses and collector.poses:
        poses_dir = ctx_dir / "poses"
        poses_dir.mkdir(parents=True, exist_ok=True)
        for i, pose in enumerate(collector.poses, start=1):
            scaled = pose.sprite_rgba.resize(
                (pose.sprite_rgba.width * scale, pose.sprite_rgba.height * scale), NEAREST
            )
            scaled.save(poses_dir / f"pose_{i:02d}_{pose.pose_hash[:8]}.png")

    loc_fmt = (lambda x: f"0x{x:04X}") if context.scope == "dungeon" else (lambda x: f"0x{x:02X}")
    return {
        "context_id": context.context_id,
        "scope": context.scope,
        "location_id": loc_fmt(context.primary_location_id) if context.primary_location_id is not None else "unknown",
        "all_locations": [loc_fmt(x) for x in context.all_locations],
        "phase": context.phase,
        "spriteset": f"0x{context.spriteset:02X}" if context.spriteset is not None else "unknown",
        "room_spriteset": f"0x{context.room_spriteset:02X}" if context.room_spriteset is not None else None,
        "palette_id": f"0x{context.palette_id:02X}" if context.palette_id is not None else "unknown",
        "loaded_sheets": [f"0x{s:02X}" for s in context.loaded_sheets] if context.loaded_sheets is not None else "unknown",
        "live_wram_context": live_wram_ctx,
        "placed": context.placed,
        "fallback_reason": context.fallback_reason or None,
        "capture_mode": prep.effective_mode,
        "provenance": prep.provenance,
        "tape_path": entry_tape_path,
        "tape_sha256": entry_tape_sha256,
        "evidence_class": prep.evidence_class,
        "diagnostic": prep.diagnostic,
        "diagnostic_reason": prep.diagnostic_reason,
        "baseline_eligible": prep.baseline_eligible,
        "settled_wait_frames": settled_wait_frames,
        "fixture_label": prep.fixture_label or None,
        "oam_attribution": OAM_ATTRIBUTION_METHOD,
        "cgram_obj_sha256": collector.last_cgram_obj_sha256,
        "sheet_png": sheet_info["sheet_png"],
        "sheet_banner": sheet_info["banner_title"],
        "image_size": [sheet_info["image_width"], sheet_info["image_height"]],
        "frames_captured": collector.frames_captured,
        "frames_with_sprite": collector.frames_with_sprite,
        "frames_without_oam": collector.frames_without_oam,
        "unique_pose_count": len(collector.poses),
        "poses": [pose.to_manifest_dict(i) for i, pose in enumerate(collector.poses, start=1)],
    }


def run_capture(
    *,
    sprite_id: int,
    out_dir: Path,
    rom_path: Path | None = None,
    pinned_sha: str | None = None,
    room_filter: int | None = None,
    area_filter: int | None = None,
    subtype_filter: int | None = None,
    phase_filter: int | None = None,
    frames: int = DEFAULT_FRAMES,
    stride: int = DEFAULT_STRIDE,
    scale: int = DEFAULT_SCALE,
    columns: int = DEFAULT_COLUMNS,
    mode: str = "visit",
    all_contexts: bool = True,
    max_contexts: int | None = None,
    group_siblings: bool = False,
    show_hitbox: bool = True,
    show_link: bool = True,
    save_poses: bool = False,
    poke_attack: bool = False,
    dismiss_dialogue: bool = True,
    state_path: Path | None = None,
    sram_path: Path | None = None,
    tape_path: Path | None = None,
    profile_id: str | None = None,
    entrance_override: int | None = None,
    exit_room_override: int | None = None,
    cold_boot: bool = False,
    diff_against: Path | None = None,
) -> dict[str, Any]:
    """Full end-to-end capture across discovered contexts on LakeSnes."""
    out_dir = combat_lab.assert_outside_repo(out_dir)
    if scale < MIN_SCALE:
        raise ValueError(f"--scale must be >= {MIN_SCALE}, got {scale}")
    if mode not in ("visit", "spawn"):
        raise ValueError(f"--mode must be 'visit' or 'spawn', got {mode!r}")
    if cold_boot and (state_path is not None or sram_path is not None):
        raise ValueError("--cold-boot is mutually exclusive with --state and --sram")

    if rom_path is None:
        rom_path, _sha = resolve_default_rom(pinned_sha=pinned_sha)
    rom_bytes, rom_sha256 = load_rom_ro(rom_path, pinned_sha=pinned_sha)

    profile: dict[str, Any] | None = None
    if profile_id is not None:
        profile = combat_lab.load_profile(profile_id)
        if room_filter is None:
            room_filter = int(profile["room"])
        if state_path is None and profile.get("seed"):
            state_path = Path(profile["seed"])

    if cold_boot and (state_path is not None or sram_path is not None):
        raise ValueError("--cold-boot is mutually exclusive with --state, --sram, and savestate-seeded --profile")

    if state_path is not None:
        savestate_guard.require_matching_savestate(state_path, rom_path=rom_path)
    tape: list[tuple[str, int]] | None = None
    resolved_tape_path: str | None = None
    tape_sha256: str | None = None
    if tape_path is not None:
        tape, resolved_tape_path, tape_sha256 = load_input_tape_with_metadata(tape_path)

    contexts = discover_sprite_contexts(
        rom_bytes,
        sprite_id,
        room_filter=room_filter,
        area_filter=area_filter,
        subtype_filter=subtype_filter,
        phase_filter=phase_filter,
    )
    if not contexts:
        if mode == "visit" and state_path is None and sram_path is None and not cold_boot:
            raise RuntimeError(
                f"Sprite 0x{sprite_id:02X} has no static placements matching filters; "
                "default --mode visit observes only. Pass --cold-boot + --tape, --sram, --state, "
                "or --room/--area with explicit --mode spawn (diagnostic)."
            )
        contexts = [make_unplaced_fallback_context(sprite_id, subtype_filter=subtype_filter)]
    if not all_contexts:
        contexts = contexts[:1]
    elif max_contexts is not None and max_contexts > 0:
        contexts = contexts[:max_contexts]
    if cold_boot and len(contexts) > 1:
        raise ValueError(
            f"--cold-boot replays a single input tape and supports at most 1 context "
            f"(resolved {len(contexts)} contexts); pass --first-context-only, --max-contexts 1, "
            "or narrow with --room / --area."
        )

    sprite_meta = resolve_sprite_metadata(
        sprite_id,
        subtype=subtype_filter,
        room_id=room_filter,
    )

    from lakesnes_gauntlet import LakeSnesRuntime

    out_dir.mkdir(parents=True, exist_ok=True)
    captured_contexts: list[dict[str, Any]] = []
    with LakeSnesRuntime(rom_bytes) as rt:
        for ctx in contexts:
            entry = capture_context_with_runtime(
                rt,
                rom_bytes,
                ctx,
                sprite_meta,
                out_dir,
                frames=frames,
                stride=stride,
                scale=scale,
                columns=columns,
                mode=mode,
                subtype_filter=subtype_filter,
                group_siblings=group_siblings,
                show_hitbox=show_hitbox,
                show_link=show_link,
                save_poses=save_poses,
                poke_attack=poke_attack,
                dismiss_dialogue=dismiss_dialogue,
                state_path=state_path,
                sram_path=sram_path,
                tape=tape,
                tape_path=resolved_tape_path,
                tape_sha256=tape_sha256,
                profile=profile,
                entrance_override=entrance_override,
                exit_room_override=exit_room_override,
                cold_boot=cold_boot,
            )
            captured_contexts.append(entry)

    manifest = build_manifest(
        rom_path=str(rom_path.expanduser().resolve()),
        rom_sha256=rom_sha256,
        sprite_meta=sprite_meta,
        contexts=captured_contexts,
        scale=scale,
        frames_requested=frames,
        stride=stride,
        subtype_filter=subtype_filter,
        show_hitbox=show_hitbox,
        show_link=show_link,
    )
    manifest_path = out_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    (out_dir / "summary.md").write_text(format_summary_markdown(manifest), encoding="utf-8")

    if diff_against is not None:
        prev = json.loads(Path(diff_against).read_text(encoding="utf-8"))
        diff_doc = diff_manifests(prev, manifest)
        _warn_ineligible_before_baseline(diff_doc)
        (out_dir / "diff.json").write_text(json.dumps(diff_doc, indent=2) + "\n", encoding="utf-8")
        (out_dir / "diff.md").write_text(format_diff_markdown(diff_doc), encoding="utf-8")
        manifest["diff"] = diff_doc

    return manifest


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def build_arg_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--sprite", help="Sprite ID in hex or decimal (e.g. 0x1D, $1D, 29)")
    ap.add_argument("--room", help="Filter or target a dungeon room ID (e.g. 0x046, 0x0140)")
    ap.add_argument("--area", help="Filter or target an overworld area ID (e.g. 0x23)")
    ap.add_argument("--subtype", help="Filter or spawn a specific sprite subtype (e.g. 0x03)")
    ap.add_argument("--phase", type=int, choices=(0, 1, 2), help="Filter overworld phase (0/1/2)")
    ap.add_argument("--rom", type=Path, help="Cartridge path (default: rom_guard current selection)")
    ap.add_argument("--pinned-sha", help="Optional verified playable SHA-256 for read-only snapshot checks")
    ap.add_argument("--out", type=Path, help="Output directory (must be outside the repository)")
    ap.add_argument("--frames", type=int, default=DEFAULT_FRAMES, help=f"Frames to capture per context (default {DEFAULT_FRAMES})")
    ap.add_argument("--stride", type=int, default=DEFAULT_STRIDE, help="Frame sampling stride (default 1)")
    ap.add_argument("--scale", type=int, default=DEFAULT_SCALE, help=f"Nearest-neighbor zoom >= {MIN_SCALE} (default {DEFAULT_SCALE})")
    ap.add_argument("--columns", type=int, default=DEFAULT_COLUMNS, help=f"Contact sheet grid columns (default {DEFAULT_COLUMNS})")
    ap.add_argument(
        "--mode",
        choices=("visit", "spawn"),
        default="visit",
        help="Observe live sprite only ('visit', default) or clear slots & spawn diagnostic fixture ('spawn', excluded from baselines)",
    )
    boot_group = ap.add_mutually_exclusive_group()
    boot_group.add_argument(
        "--cold-boot",
        action="store_true",
        help="Cold-boot from blank SRAM (with --tape, single context) without debug warps or memory writes",
    )
    boot_group.add_argument(
        "--state",
        type=Path,
        help="Stamped LakeSnes savestate (.lssf/.bin) verified by savestate_guard (diagnostic)",
    )
    boot_group.add_argument(
        "--sram",
        type=Path,
        help="Battery save (.srm) for cold-boot capture (diagnostic)",
    )
    ap.add_argument("--first-context-only", action="store_true", help="Capture only the first discovered context")
    ap.add_argument("--max-contexts", type=int, help="Cap number of distinct contexts captured")
    ap.add_argument("--group-siblings", action="store_true", help="Include sibling slots of the same sprite ID (multi-part bosses)")
    ap.add_argument("--no-hitbox", action="store_true", help="Disable hitbox overlays")
    ap.add_argument("--no-link", action="store_true", help="Omit Link scale reference beside each pose")
    ap.add_argument("--save-poses", action="store_true", help="Also write individual scaled pose PNGs")
    ap.add_argument("--poke-attack", action="store_true", help="Include B-button taps in capture stimulus to trigger reactive poses")
    ap.add_argument("--keep-dialogue", action="store_true", help="Do not auto-dismiss Module 0x0E dialogue boxes")
    ap.add_argument("--tape", type=Path, help="Optional JSON input tape to replay after load")
    ap.add_argument("--profile", help="Optional combat_lab boss profile ID (diagnostic)")
    ap.add_argument("--entrance", help="Override dungeon entrance ID (e.g. 0x4C; diagnostic)")
    ap.add_argument("--exit-room", help="Override overworld exit via_room ID (e.g. 0x00FE; diagnostic)")
    ap.add_argument("--list-contexts", action="store_true", help="Scan ROM and print placed palette/area contexts (no emulator)")
    ap.add_argument("--diff", nargs=2, metavar=("BEFORE_MANIFEST", "AFTER_MANIFEST"), help="Offline diff of two manifest.json files")
    ap.add_argument("--diff-against", type=Path, help="Diff newly captured manifest against a previous build manifest.json")
    ap.add_argument("--out-json", type=Path, help="Write JSON output for --diff or --list-contexts")
    ap.add_argument(
        "--fail-on-diff",
        action="store_true",
        help="Exit 1 when --diff or --diff-against reports changes, or exit 2 when the before manifest has baseline_eligible=false",
    )
    return ap


def main(argv: Sequence[str] | None = None) -> int:
    ap = build_arg_parser()
    args = ap.parse_args(argv)

    if args.diff:
        before = json.loads(Path(args.diff[0]).read_text(encoding="utf-8"))
        after = json.loads(Path(args.diff[1]).read_text(encoding="utf-8"))
        diff_doc = diff_manifests(before, after)
        _warn_ineligible_before_baseline(diff_doc)
        if args.out_json:
            out_json = combat_lab.assert_outside_repo(args.out_json)
            out_json.parent.mkdir(parents=True, exist_ok=True)
            out_json.write_text(json.dumps(diff_doc, indent=2) + "\n", encoding="utf-8")
        print(format_diff_markdown(diff_doc))
        if args.fail_on_diff:
            if not diff_doc["before_baseline_eligible"]:
                return 2
            return 1 if diff_doc["has_changes"] else 0
        return 0

    if not args.sprite and not args.profile:
        ap.error("--sprite (or --profile) is required unless --diff is used")
    if args.room and args.area:
        ap.error("--room and --area are mutually exclusive")

    loaded_profile = combat_lab.load_profile(args.profile) if args.profile else None
    sprite_id = (
        parse_int_id(args.sprite, min_val=0, max_val=0xFF)
        if args.sprite
        else int(loaded_profile["sprite"])
    )
    if args.room:
        room_filter = parse_int_id(args.room, min_val=0, max_val=0xFFFF)
    elif loaded_profile is not None and not args.area:
        room_filter = int(loaded_profile["room"])
    else:
        room_filter = None
    area_filter = parse_int_id(args.area, min_val=0, max_val=0xBF) if args.area else None
    if args.subtype:
        subtype_filter = parse_int_id(args.subtype, min_val=0, max_val=0xFF)
    elif loaded_profile is not None and len(loaded_profile["roles"]["body"]) == 1:
        subtype_filter = next(iter(loaded_profile["roles"]["body"]))
    else:
        subtype_filter = None
    entrance_override = parse_int_id(args.entrance, min_val=0, max_val=0xFF) if args.entrance else None
    exit_room_override = parse_int_id(args.exit_room, min_val=0, max_val=0xFFFF) if args.exit_room else None

    if args.list_contexts:
        rom_path = args.rom
        if rom_path is None:
            rom_path, _sha = resolve_default_rom(pinned_sha=args.pinned_sha)
        rom_bytes, rom_sha256 = load_rom_ro(rom_path, pinned_sha=args.pinned_sha)
        meta = resolve_sprite_metadata(sprite_id, subtype=subtype_filter, room_id=room_filter)
        contexts = discover_sprite_contexts(
            rom_bytes,
            sprite_id,
            room_filter=room_filter,
            area_filter=area_filter,
            subtype_filter=subtype_filter,
            phase_filter=args.phase,
        )
        payload = {
            "rom_path": str(rom_path.expanduser().resolve()),
            "rom_sha256": rom_sha256,
            "sprite": meta,
            "context_count": len(contexts),
            "contexts": [c.to_dict() for c in contexts],
        }
        if args.out_json:
            out_json = combat_lab.assert_outside_repo(args.out_json)
            out_json.parent.mkdir(parents=True, exist_ok=True)
            out_json.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(payload, indent=2))
        return 0

    if args.out is None:
        ap.error("--out is required for live capture")

    manifest = run_capture(
        sprite_id=sprite_id,
        out_dir=args.out,
        rom_path=args.rom,
        pinned_sha=args.pinned_sha,
        room_filter=room_filter,
        area_filter=area_filter,
        subtype_filter=subtype_filter,
        phase_filter=args.phase,
        frames=args.frames,
        stride=args.stride,
        scale=args.scale,
        columns=args.columns,
        mode=args.mode,
        all_contexts=not args.first_context_only,
        max_contexts=args.max_contexts,
        group_siblings=args.group_siblings,
        show_hitbox=not args.no_hitbox,
        show_link=not args.no_link,
        save_poses=args.save_poses,
        poke_attack=args.poke_attack,
        dismiss_dialogue=not args.keep_dialogue,
        state_path=args.state,
        sram_path=args.sram,
        tape_path=args.tape,
        profile_id=args.profile,
        entrance_override=entrance_override,
        exit_room_override=exit_room_override,
        cold_boot=args.cold_boot,
        diff_against=args.diff_against,
    )
    print(format_summary_markdown(manifest))
    if args.fail_on_diff and "diff" in manifest:
        if not manifest["diff"].get("before_baseline_eligible", False):
            return 2
        if manifest["diff"].get("has_changes"):
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

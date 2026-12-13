#!/usr/bin/env python3
"""Per-sprite CPU cost table builder and read-only room/screen CPU budget predictor.

Owns:
  - Measuring per-sprite-ID (0x00..0xF2) CPU share from PC samples attributed
    through `Roms/oos168x.sym` via `Scripts/QA/cpu_profiler.py` (`SymbolTable`).
  - Strictly leaving unobserved sprites as `unmeasured` (never guessed).
  - Guarding biased frame-end PC trails (`lakesnes_frame_end_pc_trail_*`) and
    wait-loop-dominated traces by excluding MainGameLoop's NMI idle wait loop
    (`$00:8034..$00:8037`), marking hits `status: "biased_sample"` with
    confidence capped at `"low"`, and refusing to overwrite the default repo
    cost table (`Data/qa/sprite_cpu_cost.json`) without `--allow-biased-write`.
  - Read-only static prediction of dungeon room and overworld screen CPU cost
    by summing measured per-sprite costs over placed sprites in a ROM.
  - Spearman rank correlation against `Tests/baselines/route_gate/lag_*.json`
    with an explicit do-not-gate policy when correlation is weak or unmeasured.
  - Optional `--baseline` / `--write-baseline` regression ratchet.

Usage:
  python3 Scripts/Rooms/room_cpu_budget.py --rom Roms/oos168x.sfc
  python3 Scripts/Rooms/room_cpu_budget.py --rom Roms/oos168x.sfc --json --top 30
  python3 Scripts/Rooms/room_cpu_budget.py --rom Roms/oos168x.sfc --write-baseline Tests/baselines/cpu_budget/baseline.json
  python3 Scripts/Rooms/room_cpu_budget.py --rom Roms/oos168x.sfc --baseline Tests/baselines/cpu_budget/baseline.json
  python3 Scripts/Rooms/room_cpu_budget.py --from-traces trace.jsonl --sym Roms/oos168x.sym --write-cost-table Data/qa/sprite_cpu_cost.json
  python3 Scripts/Rooms/room_cpu_budget.py --measure-routes --rom Roms/oos168x.sfc --write-cost-table /tmp/route_pc_cost_biased.json
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import csv
from dataclasses import dataclass, field
import hashlib
import json
import math
from pathlib import Path
import re
import statistics
import sys
from typing import Any, Iterable, Sequence


def _resolve_repo_root() -> Path:
    here = Path(__file__).resolve()
    for cand in (here.parents[2], here.parents[1], Path.cwd()):
        if (cand / "Scripts" / "QA" / "cpu_profiler.py").is_file():
            return cand
    return here.parents[2]


ROOT = _resolve_repo_root()
for _subdir in (
    ROOT / "Scripts" / "QA",
    ROOT / "Scripts" / "Build",
    ROOT / "Scripts" / "Generate",
):
    if _subdir.is_dir() and str(_subdir) not in sys.path:
        sys.path.insert(0, str(_subdir))

import cpu_profiler  # noqa: E402
from cpu_profiler import ResolvedSymbol, SymbolTable  # noqa: E402
import check_tile16_pins as ctp  # noqa: E402
from dungeon_room_layout import (  # noqa: E402
    LEGACY_ROOM_COUNT,
    V2_BASE,
    RoomLayout,
    lorom_span,
)

COST_TABLE_SCHEMA = "oracle.sprite_cpu_cost.v1"
BUDGET_REPORT_SCHEMA = "oracle.room_cpu_budget.v1"
BASELINE_SCHEMA = "oracle.room_cpu_budget.baseline.v1"
ROUTE_LAG_SCHEMA = "oos.route-gate.lag.v1"

MAX_SPRITE_ID = 0xF2
SPRITE_ID_COUNT = MAX_SPRITE_ID + 1  # 243 (0x00..0xF2)

# Read-only ROM addresses (matching Scripts/Build/check_sprite_sheet_compat.py)
OW_SPR_PTRS_EXPANDED = (0x141438, 0x141578, 0x1416B8)
ROOMS_SPRITE_PTR_PC = 0x04C298
PC_ZS_VERSION = 0x140145
PC_ZS_PARENT_EXPANDED = 0x140998
VANILLA_OW_PARENT_PC = 0x125EC

# Oracle custom sprite dispatch tables (Core/sprite_new_table.asm)
NEW_SPR_ROUTINES_LONG_DEFAULT = 0x30806E
NEW_SPR_PREP_ROUTINES_LONG_DEFAULT = 0x30836B

# SNES WRAM sprite tables (16 slots: 0..15)
WRAM_SPR_STATE = 0x7E0DD0  # u8[16]: != 0 means slot is active
WRAM_SPR_TYPE = 0x7E0E20   # u8[16]: sprite ID ($00..$F2)
WRAM_SPR_SLOT = 0x7E0FA0   # u8: currently executing sprite slot index

DEFAULT_COST_TABLE = ROOT / "Data" / "qa" / "sprite_cpu_cost.json"
DEFAULT_REQUIREMENTS_PATH = ROOT / "Data" / "qa" / "sprite_requirements.json"
DEFAULT_REGISTRY_CSV = ROOT / "Sprites" / "registry.csv"
DEFAULT_SYM_PATH = ROOT / "Roms" / "oos168x.sym"
DEFAULT_ROUTE_LAG_DIR = ROOT / "Tests" / "baselines" / "route_gate"
DEFAULT_ROUTES_REGISTRY = DEFAULT_ROUTE_LAG_DIR / "routes.json"

DEFAULT_MAX_SYMBOL_OFFSET = 0x400
DEFAULT_DELTA_THRESHOLD = 0.01
DEFAULT_MIN_CORRELATION_LOCATIONS = 5
GATE_CORRELATION_THRESHOLD = 0.60

# MainGameLoop NMI idle wait loop (usdasm/bank_00.asm:41-43):
#   $00:8034: LDA.b $12    (2 bytes: $00:8034..$00:8035)
#   $00:8036: BEQ $008034  (2 bytes: $00:8036..$00:8037)
# Confirmed unchanged in Oracle by Core/fastrom_boot.asm:12 (`assert pc() == $008034`)
# and Core/nmi_arbiter.asm:991,1008 (`JML $008034`). Masking bank bit 7 (`pc & 0x7FFFFF`)
# also matches the FastROM mirror ($80:8034..$80:8037).
NMI_WAIT_LOOP_START = 0x008034
NMI_WAIT_LOOP_END = 0x008037
BIASED_SAMPLING_MODE_PREFIX = "lakesnes_frame_end_pc_trail"
WAIT_LOOP_DOMINATED_FRAME_RATIO = 0.50
# Majority (>=50%) wait-loop PC share across all sampled PCs catches mostly-wait
# traces whose frames each contain a few non-wait PCs (0 pure wait-loop frames)
# and whose sampling_mode is unknown, where unexcluded shares would be diluted >=2x.
WAIT_LOOP_DOMINATED_PC_SHARE_RATIO = 0.50

CONFIDENCE_THRESHOLDS: dict[str, dict[str, int]] = {
    "high": {"min_samples": 200, "min_active_frames": 30},
    "medium": {"min_samples": 50, "min_active_frames": 10},
    "low": {"min_samples": 1, "min_active_frames": 1},
    "unmeasured": {"min_samples": 0, "min_active_frames": 0},
}
_CONFIDENCE_RANK = {"unmeasured": 0, "low": 1, "medium": 2, "high": 3}

# Shared sprite engine / Bank $06 / $30 / $31 helpers that execute on behalf of
# many sprite IDs and must NEVER be attributed to a single sprite by symbol name.
SHARED_SPRITE_HELPER_PREFIXES: tuple[str, ...] = (
    "Oracle_NewMainSprFunction",
    "Oracle_NewSprPrepFunction",
    "Oracle_NewSprTable",
    "Oracle_NewSprPrepTable",
    "Oracle_NewSprRoutinesLong",
    "Oracle_NewSprPrepRoutinesLong",
    "Oracle_SpriteActiveExp_MainLong",
    "Oracle_Sprite_PrepExp_Long",
    "Oracle_Sprite_ApplyConveyor",
    "Oracle_Sprite_ApplyPush",
    "Oracle_Sprite_ApplySpeedTowardsPlayer",
    "Oracle_Sprite_AttemptDamageToPlayerPlusRecoil",
    "Oracle_Sprite_BehaveAsBarrier",
    "Oracle_Sprite_BumpDamageGroups",
    "Oracle_Sprite_CheckDamageFromPlayer",
    "Oracle_Sprite_CheckDamageToPlayer",
    "Oracle_Sprite_CheckIfActive",
    "Oracle_Sprite_CheckIfLifted",
    "Oracle_Sprite_CheckSlopedTileCollision",
    "Oracle_Sprite_CheckTileCollision",
    "Oracle_Sprite_DamageFlash",
    "Oracle_Sprite_DirectionToFacePlayer",
    "Oracle_Sprite_DrawShadow",
    "Oracle_Sprite_Get16BitCoords",
    "Oracle_Sprite_Get_16_bit_Coords",
    "Oracle_Sprite_GetTileAttr",
    "Oracle_Sprite_IsBelowLocation",
    "Oracle_Sprite_IsBelowPlayer",
    "Oracle_Sprite_IsToRightOfPlayer",
    "Oracle_Sprite_OAM_Allocate",
    "Oracle_Sprite_PrepAndDrawSingleLarge",
    "Oracle_Sprite_PrepAndDrawSingleSmall",
    "Oracle_Sprite_PrepOamCoord",
    "Oracle_Sprite_ProjectSpeedTowards",
    "Oracle_Sprite_PutLinkToSleep",
    "Oracle_Sprite_SetupHitBox",
    "Oracle_Sprite_SpawnFireKeese",
    "Oracle_Sprite_SpawnIceKeese",
    "Oracle_Sprite_TransmuteToBomb",
)

# Verified routine-prefix aliases where Oracle ASM labels differ from the
# canonical sprite_requirements.json name or `00:00XX Oracle_Sprite_<Name>` constant.
EXPLICIT_SYMBOL_PREFIX_TO_ID: dict[str, int] = {
    "portal": 0x03,
    "bigchuchu": 0x05,
    "giantchuchu": 0x05,
    "helmetchuchu": 0x05,
    "beanvendor": 0x07,
    "octorok": 0x08,
    "eonowl": 0x0A,
    "piratian": 0x0E,
    "vampirebat": 0x11,
    "businessscrub": 0x14,
    "villageelder": 0x16,
    "locksmith": 0x1A,
    "darknut": 0x1D,
    "sickkid": 0x1F,
    "waterswitch": 0x21,
    "tingle": 0x22,
    "villagedog": 0x25,
    "glaciawitches": 0x2E,
    "loomi": 0x2F,
    "skyloomi": 0x2F,
    "waywardvillager": 0x30,
    "zorababy": 0x39,
    "windtribe": 0x3E,
    "skywindtribe": 0x3E,
    "tutorialguard": 0x3F,
    "caromadillo": 0x49,
    "leever": 0x71,
    "farore": 0x73,
    "dekuleaf": 0x77,
    "kydreeok": 0x7A,
    "kydrog": 0x7B,
    "kydrognpc": 0x7B,
    "waterbug": 0x81,
    "dekubaba": 0x86,
    "swapdiamond": 0x8E,
    "pigmoblin": 0x9C,
    "makutree": 0x9E,
    "dekuscrub": 0xA0,
    "dekuscrubnpc": 0xA0,
    "dekuscrubnpcs": 0xA0,
    "octoboss": 0xA2,
    "minecart": 0xA3,
    "polsvoice": 0xA4,
    "antikirby": 0xA8,
    "wolfos": 0xA9,
    "lyrasea": 0xAB,
    "cheepcheep": 0xAB,
    "blooper": 0xAB,
    "lilypad": 0xAD,
    "seaurchin": 0xAE,
    "leverswitch": 0xAF,
    "mineswitch": 0xAF,
    "rotatingtrack": 0xB0,
    "switchtrack": 0xB0,
    "puffstool": 0xB1,
    "windmillguy": 0xB2,
    "nightpoe": 0xB4,
    "dungeonweb": 0xB7,
    "zora": 0xB8,
    "seazora": 0xB8,
    "zoraprincess": 0xB8,
    "abyssboss": 0xBE,
    "bigtektite": 0xBE,
    "darklink": 0xC1,
    "d8boss": 0xC3,
    "d8skyboss": 0xC3,
    "kydrogboss": 0xCB,
    "booki": 0xCC,
    "thunderghost": 0xCD,
    "twinrova": 0xCE,
    "kydreeokhead": 0xCF,
    "iceblock": 0xD5,
    "ganon": 0xD6,
    "vasu": 0xD7,
    "poltergeist": 0xEF,
}

_HEX_SPRITE_SYM_RE = re.compile(r"^(?:Oracle_)?Sprite_([0-9A-Fa-f]{2})(?:_|$)")
_NAMED_SPRITE_SYM_RE = re.compile(r"^(?:Oracle_)?Sprite(?:Prep|Draw)?_([A-Za-z][A-Za-z0-9]*)(?:_|$)")
_SYM_CONST_RE = re.compile(r"^00:00([0-9A-Fa-f]{2})\s+(?:Oracle_)?Sprite_([A-Za-z][A-Za-z0-9_]*)$")
_ROUTINE_SUFFIX_RE = re.compile(r"_(?:Long|Main|Prep|Draw|Secondary)$")


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _parse_int_id(value: Any) -> int:
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    text = str(value).strip()
    if text.startswith("$"):
        return int(text[1:], 16)
    return int(text, 0)


def _parse_pc(value: Any) -> int | None:
    if isinstance(value, int) and not isinstance(value, bool):
        return value & 0xFFFFFF
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    if ":" in text:
        parts = text.split(":", 1)
        try:
            return ((int(parts[0], 16) & 0xFF) << 16) | (int(parts[1], 16) & 0xFFFF)
        except ValueError:
            return None
    parsed = cpu_profiler._parse_int(text)
    return (parsed & 0xFFFFFF) if parsed is not None else None


def _parse_id_set(text: str | None) -> set[int] | None:
    if not text:
        return None
    out: set[int] = set()
    for tok in text.split(","):
        tok = tok.strip()
        if not tok:
            continue
        out.add(_parse_int_id(tok))
    return out


def load_sprite_names(
    requirements_path: Path | None = None,
    registry_csv_path: Path | None = None,
) -> dict[int, str]:
    """Return canonical sprite names for IDs 0x00..0xF2."""
    names: dict[int, str] = {sid: f"Sprite_0x{sid:02X}" for sid in range(SPRITE_ID_COUNT)}
    req_path = requirements_path if requirements_path is not None else DEFAULT_REQUIREMENTS_PATH
    if req_path.is_file():
        doc = json.loads(req_path.read_text(encoding="utf-8"))
        for entry in doc.get("sprites", []):
            try:
                sid = _parse_int_id(entry["id"])
            except (KeyError, ValueError):
                continue
            if 0 <= sid <= MAX_SPRITE_ID and entry.get("name"):
                names[sid] = str(entry["name"])
    reg_path = registry_csv_path if registry_csv_path is not None else DEFAULT_REGISTRY_CSV
    if reg_path.is_file():
        with reg_path.open("r", encoding="utf-8", newline="") as fh:
            for row in csv.DictReader(fh):
                raw_id = (row.get("id") or "").strip()
                raw_name = (row.get("name") or "").strip()
                if not raw_id or not raw_name:
                    continue
                try:
                    sid = _parse_int_id(raw_id)
                except ValueError:
                    continue
                if 0 <= sid <= MAX_SPRITE_ID and names[sid].startswith("Sprite_0x"):
                    names[sid] = raw_name
    return names


def is_shared_sprite_helper(symbol_name: str) -> bool:
    """True if `symbol_name` is a shared engine helper rather than a single sprite."""
    for prefix in SHARED_SPRITE_HELPER_PREFIXES:
        if symbol_name == prefix or symbol_name.startswith(prefix + "_"):
            return True
    return False


def is_nmi_wait_loop_pc(pc: int) -> bool:
    """True if `pc` falls inside MainGameLoop's NMI idle wait loop ($00:8034..$00:8037 or $80:8034..$80:8037)."""
    norm = pc & 0x7FFFFF
    return NMI_WAIT_LOOP_START <= norm <= NMI_WAIT_LOOP_END


def is_biased_sampling_mode(sampling_mode: str | None) -> bool:
    """True when `sampling_mode` uses a frame-end PC trail biased by the NMI wait loop."""
    return bool(sampling_mode and sampling_mode.startswith(BIASED_SAMPLING_MODE_PREFIX))


def _is_default_cost_table_path(path: Path) -> bool:
    try:
        return path.resolve() == DEFAULT_COST_TABLE.resolve()
    except OSError:
        return path == DEFAULT_COST_TABLE


def classify_confidence(samples: int, active_frames: int) -> str:
    """Map sample/frame counts to confidence tiers."""
    if samples <= 0:
        return "unmeasured"
    if (
        samples >= CONFIDENCE_THRESHOLDS["high"]["min_samples"]
        and active_frames >= CONFIDENCE_THRESHOLDS["high"]["min_active_frames"]
    ):
        return "high"
    if (
        samples >= CONFIDENCE_THRESHOLDS["medium"]["min_samples"]
        and active_frames >= CONFIDENCE_THRESHOLDS["medium"]["min_active_frames"]
    ):
        return "medium"
    return "low"


def _strip_routine_suffix(symbol_name: str) -> str:
    return _ROUTINE_SUFFIX_RE.sub("", symbol_name)


def _find_symbol_addr(symbol_table: SymbolTable, target_name: str) -> int | None:
    for addr, name in symbol_table._rom_entries.items():
        if name == target_name:
            return addr
    return None


@dataclass
class SpriteSymbolResolver:
    """Maps resolved `cpu_profiler.ResolvedSymbol` hits to sprite IDs (0x00..0xF2)."""

    prefix_to_id: dict[str, int] = field(default_factory=dict)
    exact_addr_to_id: dict[int, int] = field(default_factory=dict)
    routine_stem_to_id: dict[str, int] = field(default_factory=dict)
    max_symbol_offset: int = DEFAULT_MAX_SYMBOL_OFFSET

    @classmethod
    def build(
        cls,
        symbol_table: SymbolTable,
        *,
        sym_paths: Sequence[Path] = (),
        rom_bytes: bytes | None = None,
        sprite_names: dict[int, str] | None = None,
        max_symbol_offset: int = DEFAULT_MAX_SYMBOL_OFFSET,
    ) -> "SpriteSymbolResolver":
        prefix_to_id: dict[str, int] = dict(EXPLICIT_SYMBOL_PREFIX_TO_ID)
        exact_addr_to_id: dict[int, int] = {}
        routine_stem_to_id: dict[str, int] = {}
        ambiguous_stems: set[str] = set()

        # 1. Seed from canonical sprite names, skipping any token or full key that
        #    collides across multiple sprite IDs (e.g. PullSwitch_*, BlueSoldier*,
        #    Spark_*, Roller_*, WallCannon_*, Firebar_*, LaserEye_*).
        if sprite_names:
            seeded_owners: dict[str, set[int]] = defaultdict(set)
            for sid, name in sprite_names.items():
                if 0 <= sid <= MAX_SPRITE_ID and name:
                    token = name.split("_", 1)[0].lower()
                    if len(token) >= 3:
                        seeded_owners[token].add(sid)
                    full = name.replace("_", "").lower()
                    if len(full) >= 3:
                        seeded_owners[full].add(sid)
            for key, owners in seeded_owners.items():
                if len(owners) == 1 and key not in prefix_to_id:
                    prefix_to_id[key] = next(iter(owners))

        # 2. Extract `00:00XX Oracle_Sprite_<Name>` constants already loaded into
        #    SymbolTable's WRAM map (cpu_profiler maps bank 00 < 0x8000 to 0x7E0000|off).
        for addr, name in symbol_table._wram_entries.items():
            if 0x7E0000 <= addr <= (0x7E0000 + MAX_SPRITE_ID):
                sid = addr & 0xFF
                m = _NAMED_SPRITE_SYM_RE.match(name)
                if m:
                    prefix_to_id[m.group(1).lower()] = sid

        # 3. Also scan raw `.sym` files if provided so aliases shadowed by shorter
        #    labels at the same constant offset are still recovered.
        for path in sym_paths:
            if not path.is_file() or path.suffix.lower() != ".sym":
                continue
            in_labels = False
            for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
                line = raw.strip()
                if not line or line.startswith(";"):
                    continue
                if line.startswith("[") and line.endswith("]"):
                    in_labels = line.lower() == "[labels]"
                    continue
                if not in_labels:
                    continue
                m = _SYM_CONST_RE.match(line)
                if not m:
                    continue
                sid = int(m.group(1), 16)
                if 0 <= sid <= MAX_SPRITE_ID:
                    token = m.group(2).split("_", 1)[0].lower()
                    prefix_to_id[token] = sid
                    prefix_to_id[m.group(2).replace("_", "").lower()] = sid

        # 4. Inspect Oracle's 24-bit custom sprite dispatch tables in ROM to bind
        #    unique routine entrypoints and non-standard prefixes (e.g. AbyssGbcNpc_*).
        if rom_bytes:
            table_addrs = (
                _find_symbol_addr(symbol_table, "Oracle_NewSprRoutinesLong")
                or NEW_SPR_ROUTINES_LONG_DEFAULT,
                _find_symbol_addr(symbol_table, "Oracle_NewSprPrepRoutinesLong")
                or NEW_SPR_PREP_ROUTINES_LONG_DEFAULT,
            )
            for tbl_snes in table_addrs:
                try:
                    tbl_pc = lorom_span(rom_bytes, tbl_snes, SPRITE_ID_COUNT * 3)
                except ValueError:
                    continue
                owners_by_addr: dict[int, set[int]] = defaultdict(set)
                for sid in range(SPRITE_ID_COUNT):
                    ptr = ctp.read_u24(rom_bytes, tbl_pc + sid * 3)
                    bank = (ptr >> 16) & 0xFF
                    off = ptr & 0xFFFF
                    if ptr in (0, 0xFFFFFF) or bank in (0x00, 0x7E, 0x7F, 0xFF) or off < 0x8000:
                        continue
                    norm_ptr = ((bank & 0x7F) << 16) | off
                    owners_by_addr[norm_ptr].add(sid)
                for ptr, owners in owners_by_addr.items():
                    # Skip shared stubs / null_sprite targets pointed to by >1 sprite ID.
                    if len(owners) != 1:
                        continue
                    sid = next(iter(owners))
                    resolved = symbol_table.resolve(ptr)
                    if resolved is None or resolved.offset != 0:
                        continue
                    if is_shared_sprite_helper(resolved.name):
                        continue
                    exact_addr_to_id[ptr] = sid
                    stem = _strip_routine_suffix(resolved.name)
                    if stem and stem not in ambiguous_stems and not is_shared_sprite_helper(stem):
                        existing = routine_stem_to_id.get(stem)
                        if existing is None:
                            routine_stem_to_id[stem] = sid
                        elif existing != sid:
                            routine_stem_to_id.pop(stem, None)
                            ambiguous_stems.add(stem)

        return cls(
            prefix_to_id=prefix_to_id,
            exact_addr_to_id=exact_addr_to_id,
            routine_stem_to_id=routine_stem_to_id,
            max_symbol_offset=max_symbol_offset,
        )

    def classify_symbol(self, resolved: ResolvedSymbol) -> tuple[str, int | None]:
        """Return `(kind, sprite_id)` where kind is one of:
        `sprite`, `shared_helper`, `unattributed_far_offset`, `non_sprite`.
        """
        if not cpu_profiler._snes_is_rom(resolved.pc) or (resolved.symbol_addr >> 16) in (0x7E, 0x7F):
            return ("non_sprite", None)
        if resolved.offset > self.max_symbol_offset:
            return ("unattributed_far_offset", None)
        name = resolved.name
        if is_shared_sprite_helper(name):
            return ("shared_helper", None)

        norm_addr = ((resolved.symbol_addr >> 16) & 0x7F) << 16 | (resolved.symbol_addr & 0xFFFF)
        if norm_addr in self.exact_addr_to_id:
            return ("sprite", self.exact_addr_to_id[norm_addr])

        for stem, sid in self.routine_stem_to_id.items():
            if name == stem or name.startswith(stem + "_"):
                return ("sprite", sid)

        m_hex = _HEX_SPRITE_SYM_RE.match(name)
        if m_hex:
            sid = int(m_hex.group(1), 16)
            if 0 <= sid <= MAX_SPRITE_ID:
                return ("sprite", sid)

        m_named = _NAMED_SPRITE_SYM_RE.match(name)
        if m_named:
            sid = self.prefix_to_id.get(m_named.group(1).lower())
            if sid is not None:
                return ("sprite", sid)

        return ("non_sprite", None)


@dataclass(frozen=True)
class FramePcSample:
    """PC sample bundle collected for one gameplay frame."""

    frame: int
    location: str
    pcs: tuple[int, ...]
    active_sprite_ids: tuple[int, ...] = ()
    is_lag: bool = False
    route_id: str = ""
    sampling_mode: str = ""


def compute_sprite_cpu_costs(
    frame_samples: Iterable[FramePcSample],
    symbol_table: SymbolTable,
    *,
    resolver: SpriteSymbolResolver | None = None,
    rom_bytes: bytes | None = None,
    rom_sha256: str | None = None,
    symbol_source: str = "Roms/oos168x.sym",
    sampling_mode: str = "offline_pc_traces",
    routes_measured: Sequence[str] = (),
    sprite_names: dict[int, str] | None = None,
    max_symbol_offset: int = DEFAULT_MAX_SYMBOL_OFFSET,
    exclude_wait_loop: bool | None = None,
) -> dict[str, Any]:
    """Attribute PC samples through `symbol_table` and build `sprite_cpu_cost.json`.

    Any sprite ID with zero attributed PC samples stays `status: "unmeasured"`
    and `median_share_per_active_instance: null` — costs are never guessed.

    When `sampling_mode` starts with `lakesnes_frame_end_pc_trail`, >=50% of
    non-empty sampled frames consist solely of MainGameLoop's NMI idle wait loop
    (`$00:8034..$00:8037`), or >=50% of all sampled PCs fall inside that wait
    loop (`wait_loop_pc_samples / total_pc_samples`), wait-loop PCs are excluded
    from per-frame share denominators (pure wait-loop frames do not append `0.0`
    shares), observed sprites are marked `status: "biased_sample"` with
    confidence capped at `"low"`, and top-level `measurement_status` becomes
    `"biased_sample"`.
    """
    names = sprite_names if sprite_names is not None else load_sprite_names()
    if resolver is None:
        resolver = SpriteSymbolResolver.build(
            symbol_table,
            rom_bytes=rom_bytes,
            sprite_names=names,
            max_symbol_offset=max_symbol_offset,
        )
    if rom_sha256 is None and rom_bytes is not None:
        rom_sha256 = _sha256_bytes(rom_bytes)

    samples_list = list(frame_samples)
    nonempty_frames = 0
    pre_wait_only_frames = 0
    pre_total_pc_samples = 0
    pre_wait_loop_pc_samples = 0
    for s in samples_list:
        if not s.pcs:
            continue
        nonempty_frames += 1
        frame_wait_pcs = sum(1 for pc in s.pcs if is_nmi_wait_loop_pc(pc))
        pre_total_pc_samples += len(s.pcs)
        pre_wait_loop_pc_samples += frame_wait_pcs
        if frame_wait_pcs == len(s.pcs):
            pre_wait_only_frames += 1

    wait_loop_only_frame_ratio = (
        (pre_wait_only_frames / nonempty_frames) if nonempty_frames > 0 else 0.0
    )
    wait_loop_pc_share = (
        (pre_wait_loop_pc_samples / pre_total_pc_samples) if pre_total_pc_samples > 0 else 0.0
    )
    wait_loop_dominated = (
        (nonempty_frames > 0 and wait_loop_only_frame_ratio >= WAIT_LOOP_DOMINATED_FRAME_RATIO)
        or (
            pre_total_pc_samples > 0
            and wait_loop_pc_share >= WAIT_LOOP_DOMINATED_PC_SHARE_RATIO
        )
    )
    biased_sample = is_biased_sampling_mode(sampling_mode) or wait_loop_dominated
    should_exclude_wait_loop = biased_sample if exclude_wait_loop is None else bool(exclude_wait_loop)

    total_frames_sampled = 0
    total_pc_samples = 0
    attributed_pc_samples = 0
    unattributed_pc_samples = 0
    shared_helper_pc_samples = 0
    wait_loop_pc_samples = 0
    wait_loop_only_frames = 0

    per_frame_shares: dict[int, list[float]] = defaultdict(list)
    total_samples_by_sid: Counter[int] = Counter()
    active_frames_by_sid: Counter[int] = Counter()
    hit_frames_by_sid: Counter[int] = Counter()
    symbols_by_sid: dict[int, set[str]] = defaultdict(set)
    seen_routes: set[str] = {r for r in routes_measured if r}

    for sample in samples_list:
        if not sample.pcs:
            continue
        total_frames_sampled += 1
        total_pc_samples += len(sample.pcs)
        if sample.route_id:
            seen_routes.add(sample.route_id)

        active_counts = Counter(
            sid for sid in sample.active_sprite_ids if 0 <= sid <= MAX_SPRITE_ID
        )
        non_wait_pcs = [pc for pc in sample.pcs if not is_nmi_wait_loop_pc(pc)]
        wait_count = len(sample.pcs) - len(non_wait_pcs)
        wait_loop_pc_samples += wait_count
        if not non_wait_pcs:
            wait_loop_only_frames += 1

        eval_pcs = non_wait_pcs if should_exclude_wait_loop else list(sample.pcs)
        if not eval_pcs:
            # Pure NMI wait-loop frame ($00:8034..$00:8037): record active-frame presence
            # without diluting per-frame shares with a synthetic 0.0 sample.
            for sid in active_counts:
                active_frames_by_sid[sid] += 1
            continue

        n_pcs = len(eval_pcs)
        frame_hits: Counter[int] = Counter()
        for pc in eval_pcs:
            resolved = symbol_table.resolve(pc)
            if resolved is None:
                unattributed_pc_samples += 1
                continue
            kind, sid = resolver.classify_symbol(resolved)
            if kind == "shared_helper":
                shared_helper_pc_samples += 1
                continue
            if kind == "sprite" and sid is not None:
                if active_counts and sid not in active_counts:
                    unattributed_pc_samples += 1
                    continue
                frame_hits[sid] += 1
                attributed_pc_samples += 1
                symbols_by_sid[sid].add(resolved.name)
            else:
                unattributed_pc_samples += 1

        if active_counts:
            for sid, inst_count in active_counts.items():
                active_frames_by_sid[sid] += 1
                hits = frame_hits.get(sid, 0)
                per_frame_shares[sid].append((hits / n_pcs) / inst_count)
                if hits > 0:
                    hit_frames_by_sid[sid] += 1
                    total_samples_by_sid[sid] += hits
        else:
            for sid, hits in frame_hits.items():
                active_frames_by_sid[sid] += 1
                hit_frames_by_sid[sid] += 1
                total_samples_by_sid[sid] += hits
                per_frame_shares[sid].append(hits / n_pcs)

    sprites_out: list[dict[str, Any]] = []
    by_conf: Counter[str] = Counter()
    measured_count = 0
    biased_count = 0

    for sid in range(SPRITE_ID_COUNT):
        samples = int(total_samples_by_sid.get(sid, 0))
        active_frames = int(active_frames_by_sid.get(sid, 0))
        hit_frames = int(hit_frames_by_sid.get(sid, 0))
        if samples > 0:
            shares = per_frame_shares[sid]
            median_share: float | None = round(float(statistics.median(shares)), 6)
            p90_share: float | None = round(float(cpu_profiler._percentile(shares, 90.0)), 6)
            if biased_sample:
                conf = "low"
                status = "biased_sample"
                biased_count += 1
            else:
                conf = classify_confidence(samples, active_frames)
                status = "measured"
                measured_count += 1
            entry_sha = rom_sha256
        else:
            # Never guess a cost for sprites with zero attributed PC samples
            # (including unlabeled vanilla sprites that were active on screen).
            median_share = None
            p90_share = None
            conf = "unmeasured"
            status = "unmeasured"
            entry_sha = None
        by_conf[conf] += 1
        sprites_out.append({
            "id": f"0x{sid:02X}",
            "name": names.get(sid, f"Sprite_0x{sid:02X}"),
            "status": status,
            "samples": samples,
            "active_frames": active_frames,
            "hit_frames": hit_frames,
            "median_share_per_active_instance": median_share,
            "p90_share_per_active_instance": p90_share,
            "confidence": conf,
            "measured_on_sha256": entry_sha,
            "attributed_symbols": sorted(symbols_by_sid.get(sid, ())),
        })

    if total_frames_sampled == 0:
        m_status = "unmeasured_emulator_unrun"
        description = (
            "Unmeasured placeholder per-sprite-ID (0x00..0xF2) CPU share cost table "
            "(all 243 entries currently unmeasured; no emulator PC traces have been "
            "collected yet). Intended to be populated from unbiased mid-frame PC "
            "samples attributed through Roms/oos168x.sym; unobserved sprites remain "
            "explicitly unmeasured and are never guessed."
        )
    elif measured_count == 0 and biased_count == 0:
        m_status = "sampled_zero_attributed_sprites"
        description = (
            "Per-sprite-ID (0x00..0xF2) CPU share cost table built from PC samples "
            "attributed through Roms/oos168x.sym with zero attributed sprite hits; "
            "all 243 sprites remain explicitly unmeasured and are never guessed."
        )
    elif biased_sample:
        m_status = "biased_sample"
        description = (
            "Biased diagnostic per-sprite-ID (0x00..0xF2) CPU share cost table built "
            "from wait-loop-biased / frame-end PC samples attributed through "
            "Roms/oos168x.sym (NMI wait loop $00:8034..$00:8037 excluded; entries capped "
            "at status='biased_sample' and confidence='low'). Not authoritative for gating."
        )
    else:
        m_status = "measured"
        description = (
            "Per-sprite-ID (0x00..0xF2) CPU share cost table measured from PC samples "
            "attributed through Roms/oos168x.sym. Sprites never observed in PC samples "
            "remain explicitly unmeasured and are never guessed."
        )

    return {
        "schema": COST_TABLE_SCHEMA,
        "description": description,
        "measurement_status": m_status,
        "measured_on_sha256": rom_sha256 if total_frames_sampled > 0 else None,
        "symbol_source": symbol_source,
        "sampling_mode": sampling_mode if total_frames_sampled > 0 else None,
        "routes_measured": sorted(seen_routes),
        "total_frames_sampled": total_frames_sampled,
        "total_pc_samples": total_pc_samples,
        "attributed_pc_samples": attributed_pc_samples,
        "unattributed_pc_samples": unattributed_pc_samples,
        "shared_helper_pc_samples": shared_helper_pc_samples,
        "wait_loop_pc_range": [
            f"0x{NMI_WAIT_LOOP_START:06X}",
            f"0x{NMI_WAIT_LOOP_END:06X}",
        ],
        "wait_loop_pc_samples": wait_loop_pc_samples,
        "wait_loop_pc_share": round(wait_loop_pc_share, 6),
        "wait_loop_only_frames": wait_loop_only_frames,
        "wait_loop_excluded": bool(should_exclude_wait_loop) if total_frames_sampled > 0 else False,
        "confidence_thresholds": CONFIDENCE_THRESHOLDS,
        "summary": {
            "total_sprites": SPRITE_ID_COUNT,
            "measured": measured_count,
            "biased_sample": biased_count,
            "unmeasured": SPRITE_ID_COUNT - measured_count - biased_count,
            "by_confidence": {
                "high": int(by_conf.get("high", 0)),
                "medium": int(by_conf.get("medium", 0)),
                "low": int(by_conf.get("low", 0)),
                "unmeasured": int(by_conf.get("unmeasured", 0)),
            },
        },
        "sprites": sprites_out,
    }


def dump_cost_table(doc: dict[str, Any]) -> str:
    """Serialize `sprite_cpu_cost.json` with a readable header and one compact line per sprite."""
    head = {k: v for k, v in doc.items() if k != "sprites"}
    head_lines = json.dumps(head, indent=2).splitlines()
    if len(head_lines) >= 2:
        out = head_lines[:-1]
        out[-1] = out[-1] + ","
    else:
        out = ["{"]
    out.append('  "sprites": [')
    sprites = doc.get("sprites", [])
    for idx, entry in enumerate(sprites):
        comma = "," if idx + 1 < len(sprites) else ""
        out.append("    " + json.dumps(entry, separators=(", ", ": ")) + comma)
    out.append("  ]")
    out.append("}")
    return "\n".join(out) + "\n"


def load_cost_table(source: Path | str | dict[str, Any]) -> tuple[dict[str, Any], dict[int, dict[str, Any]]]:
    """Load and validate a `sprite_cpu_cost.json` document."""
    if isinstance(source, dict):
        doc = source
    else:
        doc = json.loads(Path(source).read_text(encoding="utf-8"))
    if doc.get("schema") != COST_TABLE_SCHEMA:
        raise ValueError(
            f"Unsupported sprite CPU cost schema {doc.get('schema')!r}; expected {COST_TABLE_SCHEMA!r}"
        )
    raw_sprites = doc.get("sprites")
    by_id: dict[int, dict[str, Any]] = {}
    if isinstance(raw_sprites, list):
        for entry in raw_sprites:
            sid = _parse_int_id(entry["id"])
            if 0 <= sid <= MAX_SPRITE_ID:
                by_id[sid] = entry
    elif isinstance(raw_sprites, dict):
        for key, entry in raw_sprites.items():
            sid = _parse_int_id(key)
            if 0 <= sid <= MAX_SPRITE_ID:
                by_id[sid] = entry
    else:
        raise ValueError("sprite_cpu_cost.json 'sprites' must be a list or dict")
    return doc, by_id


def load_trace_samples(paths: Sequence[Path]) -> list[FramePcSample]:
    """Load offline PC-sample traces from JSONL, trace JSON, or `cpu_profile.json`."""
    out: list[FramePcSample] = []

    def _ingest_row(
        row: dict[str, Any],
        default_route: str = "",
        default_sampling_mode: str = "",
    ) -> None:
        if not isinstance(row, dict):
            return
        raw_pcs = row.get("pcs")
        pcs: list[int] = []
        if isinstance(raw_pcs, list):
            for item in raw_pcs:
                pc = _parse_pc(item)
                if pc is not None:
                    pcs.append(pc)
        elif row.get("pc") is not None:
            pc = _parse_pc(row["pc"])
            if pc is not None:
                pcs.append(pc)
        if not pcs:
            return
        raw_active = row.get("active_sprite_ids")
        if raw_active is None:
            raw_active = row.get("active_sprites", [])
        active_ids: list[int] = []
        if isinstance(raw_active, list):
            for item in raw_active:
                try:
                    sid = _parse_int_id(item)
                except ValueError:
                    continue
                if 0 <= sid <= MAX_SPRITE_ID:
                    active_ids.append(sid)
        frame_val = row.get("frame", row.get("emu_frame", len(out)))
        lag_val = row.get("is_lag")
        if lag_val is None:
            lag_val = int(row.get("lag_frames", 0) or 0) > 0
        out.append(FramePcSample(
            frame=int(frame_val),
            location=str(row.get("location", "")),
            pcs=tuple(pcs),
            active_sprite_ids=tuple(active_ids),
            is_lag=bool(lag_val),
            route_id=str(row.get("route_id", row.get("route", default_route))),
            sampling_mode=str(row.get("sampling_mode", default_sampling_mode)),
        ))

    for path in paths:
        text = path.read_text(encoding="utf-8")
        if path.suffix.lower() == ".jsonl":
            for line in text.splitlines():
                line = line.strip()
                if not line:
                    continue
                _ingest_row(json.loads(line), default_route=path.stem)
            continue
        doc = json.loads(text)
        if isinstance(doc, list):
            for row in doc:
                _ingest_row(row, default_route=path.stem)
        elif isinstance(doc, dict):
            route_name = str(doc.get("route", doc.get("route_id", path.stem)))
            doc_mode = str(doc.get("sampling_mode", ""))
            rows = doc.get("samples") or doc.get("frames") or doc.get("timeline") or []
            for row in rows:
                _ingest_row(row, default_route=route_name, default_sampling_mode=doc_mode)
    return out


def dump_trace_samples(samples: Sequence[FramePcSample], out_path: Path) -> None:
    """Write collected `FramePcSample` records as JSONL for offline re-attribution."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8") as fh:
        for s in samples:
            row: dict[str, Any] = {
                "frame": s.frame,
                "route_id": s.route_id,
                "location": s.location,
                "is_lag": s.is_lag,
                "active_sprite_ids": [f"0x{sid:02X}" for sid in s.active_sprite_ids],
                "pcs": [f"0x{pc:06X}" for pc in s.pcs],
            }
            if s.sampling_mode:
                row["sampling_mode"] = s.sampling_mode
            fh.write(json.dumps(row, separators=(",", ":")) + "\n")


def measure_routes_with_lakesnes(
    *,
    registry_path: Path = DEFAULT_ROUTES_REGISTRY,
    rom_path: Path | None = None,
    route_ids: Sequence[str] | None = None,
    sym_paths: Sequence[Path] = (),
    sample_every: int = 1,
    max_pcs: int = 256,
    max_symbol_offset: int = DEFAULT_MAX_SYMBOL_OFFSET,
    dump_traces_path: Path | None = None,
) -> dict[str, Any]:
    """Replay `route_gate` tapes on LakeSnes and build a biased diagnostic cost table.

    NOTE: Lazy-imports `route_gate` and `lakesnes_gauntlet` ONLY when called.
    Because `gauntlet_get_pc_trail` exposes only the last `max_pcs` (<=256)
    executed instructions at frame end, non-lagging frames are dominated by
    MainGameLoop's NMI idle wait loop (`$00:8034..$00:8037`). Wait-loop PCs are
    excluded and all observed sprites are tagged `status: "biased_sample"` with
    confidence capped at `"low"`. Prefer `--from-traces` with uniform mid-frame
    PC samples for authoritative cost tables.
    """
    import lakesnes_gauntlet as lg  # lazy: loads compiled C shim
    import route_gate as rg         # lazy: route registry + _Player

    _, all_routes = rg.load_registry(registry_path)
    if route_ids:
        wanted = set(route_ids)
        selected = [r for r in all_routes if r.id in wanted]
        missing = wanted - {r.id for r in selected}
        if missing:
            raise ValueError(f"Unknown route IDs in {registry_path}: {sorted(missing)}")
    else:
        selected = [r for r in all_routes if not r.optional and r.format == "v1"]
    if not selected:
        raise ValueError(f"No routes selected from {registry_path}")
    non_v1 = [r.id for r in selected if r.format != "v1"]
    if non_v1:
        raise ValueError(
            f"Unsupported non-v1 route format for --measure-routes: {non_v1} "
            "(use v1 routes or pass offline traces via --from-traces)"
        )

    effective_syms = [p for p in sym_paths if p.is_file()]
    if not effective_syms and DEFAULT_SYM_PATH.is_file():
        effective_syms = [DEFAULT_SYM_PATH]
    symbol_table = SymbolTable(max_symbol_distance=max_symbol_offset)
    for sp in effective_syms:
        symbol_table.load_file(sp)

    samples: list[FramePcSample] = []
    measured_routes: list[str] = []
    last_rom_bytes: bytes | None = None
    rom_shas: set[str] = set()
    stride = max(1, int(sample_every))
    trail_mode = f"{BIASED_SAMPLING_MODE_PREFIX}_{max_pcs}"

    for route in selected:
        rom_bytes, guard_env = rg._load_rom(route, str(rom_path) if rom_path else None, use_earned=rom_path is None)
        last_rom_bytes = rom_bytes
        rom_shas.add(_sha256_bytes(rom_bytes))
        tape = rg.load_tape(route)
        seed = rg._read_seed(route.seed_path, route.seed_sha256, "seed")
        rt = rg._open_runtime(lg, rom_bytes, guard_env)
        tracker = rg.CheckpointTracker(route.checkpoints)
        lag = rg.LagRecorder()
        prev_lag_total = 0
        try:
            if not rt.load_sram(seed):
                raise RuntimeError(f"Emulator rejected seed SRAM for route {route.id}")
            rt.reset(hard=True)
            player = rg._Player(lg, rt, tracker=tracker, lag=lag, trace=False, artifacts=None, tag=route.id)

            def _on_frame(cur_frame: int) -> None:
                nonlocal prev_lag_total
                cur_lag = player.lag.profiler.total_lag_frames
                is_lag = cur_lag > prev_lag_total
                prev_lag_total = cur_lag
                if stride > 1 and (cur_frame % stride) != 0 and not is_lag:
                    return
                module = player.read8(player.ctx, 0x7E0010)
                if module in rg.BOOT_MODULES:
                    return
                indoors = player.read8(player.ctx, 0x7E001B)
                room = player.read8(player.ctx, 0x7E00A0) | (player.read8(player.ctx, 0x7E00A1) << 8)
                area = player.read8(player.ctx, 0x7E008A)
                loc = rg.location_key(module, indoors, room, area)
                states = rt.read_wram_block(WRAM_SPR_STATE, 16)
                types = rt.read_wram_block(WRAM_SPR_TYPE, 16)
                active_sids = tuple(
                    types[i] for i in range(16) if states[i] != 0 and types[i] <= MAX_SPRITE_ID
                )
                pcs = tuple(rt.pc_trail(max_pcs))
                if pcs:
                    samples.append(FramePcSample(
                        frame=cur_frame,
                        location=loc,
                        pcs=pcs,
                        active_sprite_ids=active_sids,
                        is_lag=is_lag,
                        route_id=route.id,
                        sampling_mode=trail_mode,
                    ))

            player.play(tape, 0, on_frame=_on_frame)
        finally:
            rt.close()
        measured_routes.append(route.id)

    if dump_traces_path is not None:
        dump_trace_samples(samples, dump_traces_path)

    names = load_sprite_names()
    resolver = SpriteSymbolResolver.build(
        symbol_table,
        sym_paths=effective_syms,
        rom_bytes=last_rom_bytes,
        sprite_names=names,
        max_symbol_offset=max_symbol_offset,
    )
    measured_sha = next(iter(rom_shas)) if len(rom_shas) == 1 else "mixed:" + ",".join(sorted(rom_shas))
    return compute_sprite_cpu_costs(
        samples,
        symbol_table,
        resolver=resolver,
        rom_bytes=last_rom_bytes,
        rom_sha256=measured_sha,
        symbol_source=", ".join(str(p) for p in effective_syms) or str(DEFAULT_SYM_PATH),
        sampling_mode=trail_mode,
        routes_measured=measured_routes,
        sprite_names=names,
        max_symbol_offset=max_symbol_offset,
    )


# --------------------------------------------------------------------------------------
# Read-only ROM sprite placement readers


def _zs_version(rom: bytes) -> int:
    if len(rom) <= PC_ZS_VERSION:
        return 0
    v = rom[PC_ZS_VERSION]
    return 0 if v == 0xFF else v


def _area_parent_id(rom: bytes, area_id: int, native_tables: dict[str, int]) -> int:
    if area_id >= 0xA0 and "parent" in native_tables:
        off = native_tables["parent"] + area_id
        if off < len(rom):
            return rom[off]
    v = _zs_version(rom)
    if v >= 3 and area_id < 0xA0 and len(rom) > PC_ZS_PARENT_EXPANDED + area_id:
        p = rom[PC_ZS_PARENT_EXPANDED + area_id]
        if p < 0xC0:
            return p
    if area_id < 0x80 and len(rom) > VANILLA_OW_PARENT_PC + (area_id & 0x3F):
        base = 0x40 if area_id >= 0x40 else 0x00
        return base + rom[VANILLA_OW_PARENT_PC + (area_id & 0x3F)]
    return area_id


@dataclass(frozen=True)
class RoomSpritePlacement:
    room_id: int
    sprites: tuple[int, ...]
    overlords: tuple[int, ...]
    key_drop_markers: int = 0


@dataclass(frozen=True)
class OverworldScreenPlacement:
    area_id: int
    sprites_by_phase: dict[int, tuple[int, ...]]
    overlords_by_phase: dict[int, tuple[int, ...]]


def read_dungeon_room_sprites(rom: bytes) -> dict[int, RoomSpritePlacement]:
    """Read placed sprites (with multiplicity) for all dungeon rooms in `rom`."""
    layout = RoomLayout.read(rom)
    total_rooms = layout.count
    legacy_tbl_pc = lorom_span(
        rom,
        0x090000 | ctp.read_u16(rom, ROOMS_SPRITE_PTR_PC),
        LEGACY_ROOM_COUNT * 2,
    )
    tables: list[tuple[int, int, int]] = [(0, min(total_rooms, LEGACY_ROOM_COUNT), legacy_tbl_pc)]
    for start, end, address in (
        (LEGACY_ROOM_COUNT, min(V2_BASE, total_rooms), layout.sprite_table_v1),
        (V2_BASE, total_rooms, layout.sprite_table_v2),
    ):
        if end > start:
            if ((address >> 16) & 0x7F) != 0x09:
                raise ValueError(f"Invalid OOSR sprite table bank at ${address:06X}")
            tables.append((start, end, lorom_span(rom, address, (end - start) * 2)))

    out: dict[int, RoomSpritePlacement] = {}
    rom_len = len(rom)
    for start_room, end_room, tbl_pc in tables:
        for room_id in range(start_room, end_room):
            ptr = ctp.read_u16(rom, tbl_pc + (room_id - start_room) * 2)
            if ptr < 0x8000:
                out[room_id] = RoomSpritePlacement(room_id, (), (), 0)
                continue
            p = ctp.snes_to_pc(0x090000 | ptr) + 1  # skip sort byte
            sprites: list[int] = []
            overlords: list[int] = []
            key_drops = 0
            seen = 0
            while p + 2 < rom_len and rom[p] != 0xFF and seen < 64:
                b0, b1, sid = rom[p], rom[p + 1], rom[p + 2]
                seen += 1
                p += 3
                if sid == 0xE4 and b0 in (0xFD, 0xFE):
                    key_drops += 1
                    continue
                if b1 >= 0xE0:
                    overlords.append(sid)
                    continue
                if 0 <= sid <= MAX_SPRITE_ID:
                    sprites.append(sid)
            out[room_id] = RoomSpritePlacement(
                room_id=room_id,
                sprites=tuple(sprites),
                overlords=tuple(overlords),
                key_drop_markers=key_drops,
            )
    return out


def read_overworld_screen_sprites(rom: bytes) -> tuple[int, dict[int, OverworldScreenPlacement]]:
    """Read placed sprites (with multiplicity) for all parent OW screens in `rom`."""
    capacity, native_tables = ctp._native_table_addresses(rom)
    tail_bank = native_tables.get("_tail_actor_bank", 0x4C)
    rom_len = len(rom)
    out: dict[int, OverworldScreenPlacement] = {}

    for area_id in range(capacity):
        parent = _area_parent_id(rom, area_id, native_tables)
        if parent != area_id:
            continue
        sprites_by_phase: dict[int, tuple[int, ...]] = {}
        overlords_by_phase: dict[int, tuple[int, ...]] = {}
        for phase in (0, 1, 2):
            p = -1
            if area_id < 0xA0:
                ptr_off = OW_SPR_PTRS_EXPANDED[phase] + area_id * 2
                if ptr_off + 1 < rom_len:
                    ptr = ctp.read_u16(rom, ptr_off)
                    if ptr >= 0x8000:
                        p = ctp.snes_to_pc(0x090000 | ptr)
            else:
                nt_key = ("sprite_phase0", "sprite_phase1", "sprite_phase2")[phase]
                if nt_key in native_tables:
                    ptr_off = native_tables[nt_key] + area_id * 2
                    if ptr_off + 1 < rom_len:
                        ptr = ctp.read_u16(rom, ptr_off)
                        if ptr >= 0x8000:
                            p = ctp.snes_to_pc((tail_bank << 16) | ptr)
            sprites: list[int] = []
            overlords: list[int] = []
            seen = 0
            if p >= 0:
                while p + 2 < rom_len and rom[p] != 0xFF and seen < 64:
                    sid = rom[p + 2]
                    seen += 1
                    p += 3
                    if sid >= 0xF3:
                        overlords.append(sid)
                    else:
                        sprites.append(sid)
            sprites_by_phase[phase] = tuple(sprites)
            overlords_by_phase[phase] = tuple(overlords)
        out[area_id] = OverworldScreenPlacement(
            area_id=area_id,
            sprites_by_phase=sprites_by_phase,
            overlords_by_phase=overlords_by_phase,
        )
    return capacity, out


# --------------------------------------------------------------------------------------
# Budget prediction


def _score_sprite_list(
    sprites: Sequence[int],
    overlords: Sequence[int],
    cost_by_id: dict[int, dict[str, Any]],
    sprite_names: dict[int, str],
) -> dict[str, Any]:
    counts = Counter(sprites)
    predicted_share = 0.0
    measured_instances = 0
    unmeasured_instances = 0
    unmeasured_ids: list[str] = []
    conf_ranks: list[int] = []
    breakdown: list[dict[str, Any]] = []

    for sid, count in sorted(counts.items()):
        entry = cost_by_id.get(sid)
        name = (entry.get("name") if entry else None) or sprite_names.get(sid, f"Sprite_0x{sid:02X}")
        status = entry.get("status", "unmeasured") if entry else "unmeasured"
        unit_cost = entry.get("median_share_per_active_instance") if entry else None
        conf = entry.get("confidence", "unmeasured") if entry else "unmeasured"
        if status == "measured" and isinstance(unit_cost, (int, float)):
            subtotal = float(unit_cost) * count
            predicted_share += subtotal
            measured_instances += count
            conf_ranks.append(_CONFIDENCE_RANK.get(conf, 0))
            breakdown.append({
                "id": f"0x{sid:02X}",
                "name": name,
                "count": count,
                "status": "measured",
                "confidence": conf,
                "unit_share": round(float(unit_cost), 6),
                "subtotal_share": round(subtotal, 6),
            })
        else:
            # Both "unmeasured" and "biased_sample" sprites are excluded from
            # authoritative CPU-share predictions and counted as unmeasured.
            unmeasured_instances += count
            unmeasured_ids.append(f"0x{sid:02X}")
            breakdown.append({
                "id": f"0x{sid:02X}",
                "name": name,
                "count": count,
                "status": status if status == "biased_sample" else "unmeasured",
                "confidence": conf if status == "biased_sample" else "unmeasured",
                "unit_share": None,
                "subtotal_share": None,
            })

    breakdown.sort(
        key=lambda r: (
            -(r["subtotal_share"] if r["subtotal_share"] is not None else -1.0),
            -r["count"],
            r["id"],
        )
    )
    total_sprites = len(sprites)
    coverage_pct = 100.0 if total_sprites == 0 else round(100.0 * measured_instances / total_sprites, 1)
    inv_rank = {v: k for k, v in _CONFIDENCE_RANK.items()}
    min_conf = inv_rank[min(conf_ranks)] if conf_ranks else "unmeasured"
    return {
        "predicted_cpu_share": round(predicted_share, 6),
        "total_sprites": total_sprites,
        "measured_sprites": measured_instances,
        "unmeasured_sprites": unmeasured_instances,
        "unmeasured_sprite_ids": unmeasured_ids,
        "coverage_pct": coverage_pct,
        "min_confidence": min_conf,
        "overlord_count": len(overlords),
        "sprite_breakdown": breakdown,
    }


def predict_room_cpu_budgets(
    rom: bytes,
    cost_source: Path | str | dict[str, Any],
    *,
    scope: str = "both",
    phase: str = "worst",
    top: int = 25,
    budget_warn: float | None = None,
    rom_sha256: str | None = None,
    cost_table_path: str | None = None,
    room_ids: set[int] | None = None,
    area_ids: set[int] | None = None,
    sprite_names: dict[int, str] | None = None,
) -> dict[str, Any]:
    """Predict and rank CPU cost for dungeon rooms and/or overworld screens."""
    if scope not in ("both", "dungeon", "overworld"):
        raise ValueError(f"Invalid scope {scope!r}; expected both|dungeon|overworld")
    if phase not in ("worst", "0", "1", "2"):
        raise ValueError(f"Invalid phase {phase!r}; expected worst|0|1|2")

    cost_doc, cost_by_id = load_cost_table(cost_source)
    names = sprite_names if sprite_names is not None else load_sprite_names()
    sha = rom_sha256 or _sha256_bytes(rom)
    cost_sha = _sha256_bytes(json.dumps(cost_doc, sort_keys=True).encode("utf-8"))

    dungeon_rows: list[dict[str, Any]] = []
    overworld_rows: list[dict[str, Any]] = []
    ow_capacity = 0

    if scope in ("both", "dungeon"):
        rooms = read_dungeon_room_sprites(rom)
        for rid, placement in sorted(rooms.items()):
            if room_ids is not None and rid not in room_ids:
                continue
            scored = _score_sprite_list(placement.sprites, placement.overlords, cost_by_id, names)
            dungeon_rows.append({
                "location": f"room:{rid:03X}",
                "kind": "dungeon",
                "room_id": f"0x{rid:03X}",
                "key_drop_markers": placement.key_drop_markers,
                **scored,
            })

    if scope in ("both", "overworld"):
        ow_capacity, screens = read_overworld_screen_sprites(rom)
        for aid, placement in sorted(screens.items()):
            if area_ids is not None and aid not in area_ids:
                continue
            phase_scores: dict[int, dict[str, Any]] = {}
            for ph in (0, 1, 2):
                phase_scores[ph] = _score_sprite_list(
                    placement.sprites_by_phase[ph],
                    placement.overlords_by_phase[ph],
                    cost_by_id,
                    names,
                )
            if phase == "worst":
                chosen_ph = max(
                    (0, 1, 2),
                    key=lambda p: (
                        phase_scores[p]["predicted_cpu_share"],
                        phase_scores[p]["total_sprites"],
                        -p,
                    ),
                )
            else:
                chosen_ph = int(phase)
            chosen = phase_scores[chosen_ph]
            overworld_rows.append({
                "location": f"area:{aid:02X}",
                "kind": "overworld",
                "area_id": f"0x{aid:02X}",
                "selected_phase": chosen_ph,
                "phases": {
                    str(p): {
                        "predicted_cpu_share": phase_scores[p]["predicted_cpu_share"],
                        "total_sprites": phase_scores[p]["total_sprites"],
                        "unmeasured_sprites": phase_scores[p]["unmeasured_sprites"],
                    }
                    for p in (0, 1, 2)
                },
                **chosen,
            })

    def _rank_key(row: dict[str, Any]) -> tuple[float, int, str]:
        return (-row["predicted_cpu_share"], -row["total_sprites"], row["location"])

    dungeon_rows.sort(key=_rank_key)
    overworld_rows.sort(key=_rank_key)
    all_rows = sorted(dungeon_rows + overworld_rows, key=_rank_key)
    for idx, row in enumerate(all_rows, start=1):
        row["rank"] = idx

    measured_in_table = sum(
        1
        for e in cost_by_id.values()
        if e.get("status") == "measured" and isinstance(e.get("median_share_per_active_instance"), (int, float))
    )
    biased_in_table = sum(
        1
        for e in cost_by_id.values()
        if e.get("status") == "biased_sample"
    )
    over_warn = (
        [r["location"] for r in all_rows if r["predicted_cpu_share"] >= budget_warn]
        if budget_warn is not None
        else []
    )

    top_n = top if top > 0 else len(all_rows)
    return {
        "schema": BUDGET_REPORT_SCHEMA,
        "rom_sha256": sha,
        "cost_table_path": cost_table_path,
        "cost_table_sha256": cost_sha,
        "cost_table_measured_on_sha256": cost_doc.get("measured_on_sha256"),
        "cost_table_status": cost_doc.get("measurement_status"),
        "scope": scope,
        "phase": phase,
        "budget_warn": budget_warn,
        "summary": {
            "total_locations": len(all_rows),
            "dungeon_rooms": len(dungeon_rows),
            "overworld_parent_screens": len(overworld_rows),
            "overworld_capacity": ow_capacity,
            "measured_sprites_in_cost_table": measured_in_table,
            "biased_sprites_in_cost_table": biased_in_table,
            "unmeasured_sprites_in_cost_table": SPRITE_ID_COUNT - measured_in_table - biased_in_table,
            "locations_with_sprites": sum(1 for r in all_rows if r["total_sprites"] > 0),
            "locations_fully_covered": sum(
                1 for r in all_rows if r["total_sprites"] > 0 and r["unmeasured_sprites"] == 0
            ),
            "over_budget_warn_count": len(over_warn),
        },
        "over_budget_warn": over_warn,
        "top_locations": all_rows[:top_n],
        "top_dungeon": dungeon_rows[:top_n],
        "top_overworld": overworld_rows[:top_n],
        "locations": all_rows,
    }


# --------------------------------------------------------------------------------------
# Spearman rank correlation vs route_gate lag baselines


def _average_ranks(values: Sequence[float]) -> list[float]:
    n = len(values)
    order = sorted(range(n), key=lambda i: values[i])
    ranks = [0.0] * n
    i = 0
    while i < n:
        j = i + 1
        while j < n and values[order[j]] == values[order[i]]:
            j += 1
        avg_rank = (i + 1 + j) / 2.0
        for k in range(i, j):
            ranks[order[k]] = avg_rank
        i = j
    return ranks


def spearman_rank_correlation(xs: Sequence[float], ys: Sequence[float]) -> float | None:
    """Compute Spearman rank correlation coefficient `rho` with exact midrank ties.

    Returns `None` when fewer than 3 pairs exist or either vector is constant.
    """
    if len(xs) != len(ys) or len(xs) < 3:
        return None
    rx = _average_ranks(xs)
    ry = _average_ranks(ys)
    n = len(rx)
    mx = sum(rx) / n
    my = sum(ry) / n
    cov = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    vx = sum((a - mx) ** 2 for a in rx)
    vy = sum((b - my) ** 2 for b in ry)
    if vx <= 0.0 or vy <= 0.0:
        return None
    rho = cov / math.sqrt(vx * vy)
    return round(max(-1.0, min(1.0, rho)), 6)


def load_route_lag_baselines(lag_dir: Path) -> list[dict[str, Any]]:
    """Load all `oos.route-gate.lag.v1` baseline JSON files in `lag_dir`."""
    docs: list[dict[str, Any]] = []
    if not lag_dir.is_dir():
        return docs
    for path in sorted(lag_dir.glob("lag_*.json")):
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if doc.get("schema") == ROUTE_LAG_SCHEMA and isinstance(doc.get("rooms"), dict):
            docs.append(doc)
    return docs


def correlate_with_route_lag(
    report: dict[str, Any],
    lag_docs: Sequence[dict[str, Any]],
    *,
    min_locations: int = DEFAULT_MIN_CORRELATION_LOCATIONS,
) -> dict[str, Any]:
    """Compute Spearman rank correlation between predicted CPU share and route_gate lag."""
    agg: dict[str, dict[str, Any]] = {}
    route_ids: list[str] = []
    for doc in lag_docs:
        rid = str(doc.get("route", "unknown"))
        route_ids.append(rid)
        for loc, stats in (doc.get("rooms") or {}).items():
            if loc == "boot" or not isinstance(stats, dict):
                continue
            frames = int(stats.get("frames", 0) or 0)
            lag_frames = int(stats.get("lag_frames", 0) or 0)
            rec = agg.get(loc)
            if rec is None:
                rec = {
                    "frames": 0,
                    "lag_frames": 0,
                    "max_streak": 0,
                    "p99": 0.0,
                    "max": 0,
                    "p50_weighted_sum": 0.0,
                    "routes": set(),
                }
                agg[loc] = rec
            rec["frames"] += frames
            rec["lag_frames"] += lag_frames
            rec["max_streak"] = max(rec["max_streak"], int(stats.get("max_streak", 0) or 0))
            rec["p99"] = max(rec["p99"], float(stats.get("p99", 0.0) or 0.0))
            rec["max"] = max(rec["max"], int(stats.get("max", 0) or 0))
            rec["p50_weighted_sum"] += float(stats.get("p50", 0) or 0) * frames
            rec["routes"].add(rid)

    pred_by_loc = {row["location"]: row for row in report.get("locations", [])}
    matched_rows: list[dict[str, Any]] = []
    for loc, rec in sorted(agg.items()):
        pred = pred_by_loc.get(loc)
        if pred is None:
            continue
        frames = rec["frames"]
        lag_rate = (rec["lag_frames"] / frames) if frames > 0 else 0.0
        p50 = (rec["p50_weighted_sum"] / frames) if frames > 0 else 0.0
        matched_rows.append({
            "location": loc,
            "kind": pred["kind"],
            "routes": sorted(rec["routes"]),
            "frames": frames,
            "lag_frames": rec["lag_frames"],
            "lag_rate": round(lag_rate, 6),
            "lag_p50": round(p50, 2),
            "lag_p99": round(rec["p99"], 2),
            "lag_max": rec["max"],
            "max_streak": rec["max_streak"],
            "predicted_cpu_share": pred["predicted_cpu_share"],
            "total_sprites": pred["total_sprites"],
            "measured_sprites": pred["measured_sprites"],
            "unmeasured_sprites": pred["unmeasured_sprites"],
            "coverage_pct": pred["coverage_pct"],
        })

    matched_rows.sort(key=lambda r: (-r["lag_rate"], -r["lag_p99"], r["location"]))
    xs_pred = [r["predicted_cpu_share"] for r in matched_rows]
    xs_count = [float(r["total_sprites"]) for r in matched_rows]
    ys_rate = [r["lag_rate"] for r in matched_rows]
    ys_p99 = [float(r["lag_p99"]) for r in matched_rows]
    ys_max = [float(r["lag_max"]) for r in matched_rows]

    rho_rate = spearman_rank_correlation(xs_pred, ys_rate)
    rho_p99 = spearman_rank_correlation(xs_pred, ys_p99)
    rho_max = spearman_rank_correlation(xs_pred, ys_max)
    rho_count = spearman_rank_correlation(xs_count, ys_rate)

    measured_in_table = int(report.get("summary", {}).get("measured_sprites_in_cost_table", 0))
    n_matched = len(matched_rows)
    n_with_measured = sum(1 for r in matched_rows if r["measured_sprites"] > 0)

    if measured_in_table == 0 or rho_rate is None:
        strength = "unmeasured"
        recommendation = "do_not_gate"
        reason = (
            "Per-sprite CPU cost table has no measured sprites or predicted CPU share "
            "is constant across matched route_gate locations; correlation cannot be "
            "established and no CI gate is proposed."
        )
    elif n_matched < min_locations:
        strength = "insufficient_sample"
        recommendation = "do_not_gate"
        reason = (
            f"Only {n_matched} route_gate locations matched (< {min_locations} minimum); "
            "sample is too small to propose a gate."
        )
    elif rho_rate < GATE_CORRELATION_THRESHOLD:
        strength = "weak" if rho_rate < 0.40 else "moderate"
        recommendation = "do_not_gate"
        reason = (
            f"Spearman rank correlation vs route_gate lag_rate is {rho_rate:.3f} "
            f"(< {GATE_CORRELATION_THRESHOLD:.2f} threshold) across {n_matched} locations; "
            "correlation is too weak to propose a gate."
        )
    else:
        strength = "strong" if rho_rate >= 0.70 else "moderate_strong"
        recommendation = "candidate_advisory_ratchet"
        reason = (
            f"Spearman rank correlation vs route_gate lag_rate is {rho_rate:.3f} across "
            f"{n_matched} locations (>= {GATE_CORRELATION_THRESHOLD:.2f}); suitable for "
            "an advisory baseline ratchet pending human review."
        )

    return {
        "routes_loaded": sorted(route_ids),
        "route_locations_total": len(agg),
        "matched_locations": n_matched,
        "matched_with_measured_sprites": n_with_measured,
        "spearman_rho_vs_lag_rate": rho_rate,
        "spearman_rho_vs_lag_p99": rho_p99,
        "spearman_rho_vs_lag_max": rho_max,
        "control_spearman_rho_sprite_count_vs_lag_rate": rho_count,
        "correlation_strength": strength,
        "gate_recommendation": recommendation,
        "reason": reason,
        "locations": matched_rows,
    }


# --------------------------------------------------------------------------------------
# Baseline ratchet (--baseline / --write-baseline)


def make_budget_baseline(report: dict[str, Any]) -> dict[str, Any]:
    """Build a compact baseline ratchet snapshot from a prediction report."""
    locs: dict[str, dict[str, Any]] = {}
    for row in sorted(report.get("locations", []), key=lambda r: r["location"]):
        locs[row["location"]] = {
            "predicted_cpu_share": row["predicted_cpu_share"],
            "total_sprites": row["total_sprites"],
            "measured_sprites": row["measured_sprites"],
            "unmeasured_sprites": row["unmeasured_sprites"],
            "overlord_count": row["overlord_count"],
        }
    return {
        "schema": BASELINE_SCHEMA,
        "rom_sha256": report.get("rom_sha256"),
        "cost_table_sha256": report.get("cost_table_sha256"),
        "scope": report.get("scope"),
        "phase": report.get("phase"),
        "budget_warn": report.get("budget_warn"),
        "locations": locs,
    }


def compare_budget_baseline(
    report: dict[str, Any],
    baseline: dict[str, Any],
    *,
    delta_threshold: float = DEFAULT_DELTA_THRESHOLD,
) -> dict[str, Any]:
    """Classify locations into new_regressions, baselined, and resolved_regressions."""
    if baseline.get("schema") != BASELINE_SCHEMA:
        raise ValueError(
            f"Unsupported baseline schema {baseline.get('schema')!r}; expected {BASELINE_SCHEMA!r}"
        )
    base_locs: dict[str, dict[str, Any]] = baseline.get("locations", {})
    warn = report.get("budget_warn")
    new_regressions: list[dict[str, Any]] = []
    baselined: list[dict[str, Any]] = []
    resolved: list[dict[str, Any]] = []

    cur_map = {row["location"]: row for row in report.get("locations", [])}
    for loc, cur in sorted(cur_map.items()):
        cur_share = float(cur["predicted_cpu_share"])
        prev = base_locs.get(loc)
        base_share = float(prev["predicted_cpu_share"]) if prev is not None else 0.0
        delta = round(cur_share - base_share, 6)
        crossed_warn = warn is not None and cur_share >= warn and (prev is None or base_share < warn)
        if delta > delta_threshold or crossed_warn:
            new_regressions.append({
                "location": loc,
                "kind": cur["kind"],
                "baseline_cpu_share": base_share,
                "current_cpu_share": cur_share,
                "delta": delta,
                "crossed_budget_warn": crossed_warn,
            })
        elif prev is not None and delta < -delta_threshold:
            resolved.append({
                "location": loc,
                "kind": cur["kind"],
                "baseline_cpu_share": base_share,
                "current_cpu_share": cur_share,
                "delta": delta,
            })
        elif warn is not None and cur_share >= warn:
            baselined.append({
                "location": loc,
                "kind": cur["kind"],
                "baseline_cpu_share": base_share,
                "current_cpu_share": cur_share,
                "delta": delta,
            })

    new_regressions.sort(key=lambda r: (-r["delta"], r["location"]))
    resolved.sort(key=lambda r: (r["delta"], r["location"]))
    return {
        "baseline_schema": BASELINE_SCHEMA,
        "baseline_rom_sha256": baseline.get("rom_sha256"),
        "delta_threshold": delta_threshold,
        "summary": {
            "new_regressions": len(new_regressions),
            "baselined": len(baselined),
            "resolved_regressions": len(resolved),
        },
        "new_regressions": new_regressions,
        "baselined": baselined,
        "resolved_regressions": resolved,
    }


# --------------------------------------------------------------------------------------
# Report formatting & CLI


def render_text_report(report: dict[str, Any], top: int = 15) -> str:
    s = report["summary"]
    lines = [
        f"Room/Screen CPU Budget Report (ROM sha256: {report['rom_sha256'][:12]})",
        f"  Cost table : {report.get('cost_table_path') or '<in-memory>'} "
        f"(status={report.get('cost_table_status')}, measured={s['measured_sprites_in_cost_table']}/{SPRITE_ID_COUNT}, "
        f"biased={s.get('biased_sprites_in_cost_table', 0)})",
        f"  Locations  : {s['total_locations']} total "
        f"({s['dungeon_rooms']} dungeon rooms, {s['overworld_parent_screens']} OW parent screens; "
        f"{s['locations_with_sprites']} with sprites, {s['locations_fully_covered']} fully covered)",
    ]
    rows = report.get("top_locations", [])[:top]
    if rows:
        lines.append(f"  Top {len(rows)} locations:")
        for row in rows:
            lines.append(
                f"    #{row['rank']:>3} {row['location']:<9} share={row['predicted_cpu_share']:.4f} "
                f"sprites={row['total_sprites']:>2} (meas={row['measured_sprites']:>2}, "
                f"unmeas={row['unmeasured_sprites']:>2}, cov={row['coverage_pct']:>5.1f}%, "
                f"overlords={row['overlord_count']})"
            )
    corr = report.get("route_lag_correlation")
    if corr:
        rho = corr["spearman_rho_vs_lag_rate"]
        rho_s = "unmeasured" if rho is None else f"{rho:.4f}"
        ctrl = corr["control_spearman_rho_sprite_count_vs_lag_rate"]
        ctrl_s = "n/a" if ctrl is None else f"{ctrl:.4f}"
        lines.append(
            f"  route_gate correlation: matched={corr['matched_locations']} "
            f"rho(pred,lag_rate)={rho_s} rho(count,lag_rate)={ctrl_s} "
            f"strength={corr['correlation_strength']} verdict={corr['gate_recommendation']}"
        )
        lines.append(f"    {corr['reason']}")
    ratchet = report.get("ratchet")
    if ratchet:
        rs = ratchet["summary"]
        lines.append(
            f"  Baseline ratchet: new_regressions={rs['new_regressions']} "
            f"baselined={rs['baselined']} resolved={rs['resolved_regressions']}"
        )
        for reg in ratchet["new_regressions"][:10]:
            lines.append(
                f"    REGRESSION {reg['location']}: {reg['baseline_cpu_share']:.4f} -> "
                f"{reg['current_cpu_share']:.4f} (delta={reg['delta']:+.4f})"
            )
    return "\n".join(lines) + "\n"


def render_markdown_report(report: dict[str, Any], top: int = 20) -> str:
    s = report["summary"]
    lines = [
        "# Room & Overworld Screen CPU Budget Report",
        "",
        f"- **ROM SHA-256**: `{report['rom_sha256']}`",
        f"- **Cost table status**: `{report.get('cost_table_status')}` "
        f"(`{s['measured_sprites_in_cost_table']}/{SPRITE_ID_COUNT}` sprites measured, "
        f"`{s.get('biased_sprites_in_cost_table', 0)}` biased)",
        f"- **Scope / Phase**: `{report['scope']}` / `{report['phase']}`",
        f"- **Locations scanned**: {s['total_locations']} "
        f"({s['dungeon_rooms']} dungeon rooms, {s['overworld_parent_screens']} OW parent screens)",
        "",
        f"## Top {min(top, len(report.get('top_locations', [])))} Predicted Locations",
        "",
        "| Rank | Location | Kind | Predicted Share | Sprites | Measured | Unmeasured | Coverage | Overlords |",
        "|---:|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for row in report.get("top_locations", [])[:top]:
        lines.append(
            f"| {row['rank']} | `{row['location']}` | {row['kind']} | "
            f"{row['predicted_cpu_share']:.4f} | {row['total_sprites']} | "
            f"{row['measured_sprites']} | {row['unmeasured_sprites']} | "
            f"{row['coverage_pct']:.1f}% | {row['overlord_count']} |"
        )
    corr = report.get("route_lag_correlation")
    if corr:
        lines.extend([
            "",
            "## Correlation vs `route_gate` Lag Baselines",
            "",
            f"- **Routes**: {', '.join(f'`{r}`' for r in corr['routes_loaded']) or 'none'}",
            f"- **Matched locations**: {corr['matched_locations']} "
            f"({corr['matched_with_measured_sprites']} with measured sprites)",
            f"- **Spearman rho (predicted share vs lag_rate)**: `{corr['spearman_rho_vs_lag_rate']}`",
            f"- **Spearman rho (predicted share vs lag_p99)**: `{corr['spearman_rho_vs_lag_p99']}`",
            f"- **Control Spearman rho (sprite count vs lag_rate)**: "
            f"`{corr['control_spearman_rho_sprite_count_vs_lag_rate']}`",
            f"- **Gate recommendation**: `{corr['gate_recommendation']}` ({corr['correlation_strength']})",
            f"- **Assessment**: {corr['reason']}",
        ])
    return "\n".join(lines) + "\n"


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        description="Per-sprite CPU cost builder and read-only room/screen CPU budget predictor.",
    )
    ap.add_argument("--rom", type=Path, help="Read-only ROM (.sfc) to analyze or replay")
    ap.add_argument(
        "--cost-table",
        type=Path,
        default=DEFAULT_COST_TABLE,
        help=f"Per-sprite CPU cost JSON (default: {DEFAULT_COST_TABLE})",
    )
    ap.add_argument(
        "--sym",
        type=Path,
        default=DEFAULT_SYM_PATH,
        help=f"Primary WLA .sym / Mesen .mlb symbol table (default: {DEFAULT_SYM_PATH})",
    )
    ap.add_argument(
        "--extra-sym",
        type=Path,
        action="append",
        default=[],
        help="Additional .sym/.mlb files (e.g., vanilla usdasm labels) loaded into SymbolTable",
    )
    ap.add_argument("--scope", choices=("both", "dungeon", "overworld"), default="both")
    ap.add_argument("--phase", choices=("worst", "0", "1", "2"), default="worst")
    ap.add_argument("--top", type=int, default=25, help="Rows in top rankings (0 = all)")
    ap.add_argument("--rooms", help="Comma-separated dungeon room IDs to filter (e.g. 0x00A,0x098)")
    ap.add_argument("--areas", help="Comma-separated overworld area IDs to filter (e.g. 0x23,0x39)")
    ap.add_argument(
        "--route-lag-dir",
        type=Path,
        default=DEFAULT_ROUTE_LAG_DIR,
        help=f"Directory containing route_gate lag_*.json baselines (default: {DEFAULT_ROUTE_LAG_DIR})",
    )
    ap.add_argument("--no-correlate", action="store_true", help="Skip route_gate lag correlation")
    ap.add_argument("--budget-warn", type=float, default=None, help="Optional predicted share warning threshold")
    ap.add_argument("--baseline", type=Path, default=None, help="Ratchet baseline JSON to compare against")
    ap.add_argument("--write-baseline", type=Path, default=None, help="Write baseline ratchet JSON and exit 0")
    ap.add_argument(
        "--delta-threshold",
        type=float,
        default=DEFAULT_DELTA_THRESHOLD,
        help=f"Minimum predicted CPU share increase flagged as regression (default: {DEFAULT_DELTA_THRESHOLD})",
    )
    ap.add_argument("--strict", action="store_true", help="Exit 1 if any location exceeds --budget-warn")

    # Measurement pipeline flags
    ap.add_argument(
        "--measure-routes",
        action="store_true",
        help=(
            "Replay route_gate tapes on LakeSnes (diagnostic biased_sample only: "
            "frame-end 256-PC trail excludes NMI wait loop $00:8034..$00:8037 and caps confidence='low')"
        ),
    )
    ap.add_argument(
        "--from-traces",
        type=Path,
        nargs="+",
        default=None,
        help="Build per-sprite CPU cost table offline from JSONL/JSON PC-sample traces",
    )
    ap.add_argument("--routes", help="Comma-separated route IDs for --measure-routes")
    ap.add_argument("--registry", type=Path, default=DEFAULT_ROUTES_REGISTRY)
    ap.add_argument("--sample-every", type=int, default=1, help="Frame sampling stride for --measure-routes")
    ap.add_argument("--max-pcs", type=int, default=256, help="PC trail depth per sampled frame (<=256)")
    ap.add_argument(
        "--max-symbol-offset",
        type=int,
        default=DEFAULT_MAX_SYMBOL_OFFSET,
        help=f"Maximum byte offset from symbol start for attribution (default: 0x{DEFAULT_MAX_SYMBOL_OFFSET:X})",
    )
    ap.add_argument("--dump-traces", type=Path, default=None, help="Save captured route samples to JSONL")
    ap.add_argument("--write-cost-table", type=Path, default=None, help="Write measured cost table JSON")
    ap.add_argument(
        "--allow-biased-write",
        action="store_true",
        help=(
            "Explicitly allow writing a biased_sample cost table (e.g. from --measure-routes "
            "or wait-loop-dominated traces) to the default repo path Data/qa/sprite_cpu_cost.json"
        ),
    )

    # Output flags
    ap.add_argument("--json", action="store_true", help="Print JSON report to stdout")
    ap.add_argument("--out-json", type=Path, default=None, help="Write JSON report to file")
    ap.add_argument("--out-md", type=Path, default=None, help="Write Markdown report to file")
    return ap


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    cost_doc: dict[str, Any] | None = None
    sym_paths = [p for p in [args.sym, *args.extra_sym] if p is not None and p.is_file()]

    if args.measure_routes and args.from_traces:
        print("error: specify only one of --measure-routes or --from-traces", file=sys.stderr)
        return 2

    # Fail fast before booting LakeSnes if --measure-routes targets the default repo table
    # without an explicit opt-in: frame-end PC trails are always biased_sample.
    if (
        args.measure_routes
        and args.write_cost_table is not None
        and _is_default_cost_table_path(args.write_cost_table)
        and not args.allow_biased_write
    ):
        print(
            f"error: refusing to overwrite default cost table {DEFAULT_COST_TABLE} with "
            "biased frame-end PC trail data from --measure-routes; write to a scratch path "
            "or pass --allow-biased-write explicitly",
            file=sys.stderr,
        )
        return 2

    if args.measure_routes:
        route_list = [r.strip() for r in args.routes.split(",") if r.strip()] if args.routes else None
        cost_doc = measure_routes_with_lakesnes(
            registry_path=args.registry,
            rom_path=args.rom,
            route_ids=route_list,
            sym_paths=sym_paths,
            sample_every=args.sample_every,
            max_pcs=args.max_pcs,
            max_symbol_offset=args.max_symbol_offset,
            dump_traces_path=args.dump_traces,
        )
    elif args.from_traces:
        symbol_table = SymbolTable(max_symbol_distance=args.max_symbol_offset)
        for sp in sym_paths:
            symbol_table.load_file(sp)
        rom_bytes = args.rom.read_bytes() if (args.rom and args.rom.is_file()) else None
        names = load_sprite_names()
        resolver = SpriteSymbolResolver.build(
            symbol_table,
            sym_paths=sym_paths,
            rom_bytes=rom_bytes,
            sprite_names=names,
            max_symbol_offset=args.max_symbol_offset,
        )
        samples = load_trace_samples(args.from_traces)
        trace_modes = [s.sampling_mode for s in samples if s.sampling_mode]
        biased_modes = [m for m in trace_modes if is_biased_sampling_mode(m)]
        inferred_mode = (
            biased_modes[0]
            if biased_modes
            else (trace_modes[0] if trace_modes else "offline_pc_traces")
        )
        cost_doc = compute_sprite_cpu_costs(
            samples,
            symbol_table,
            resolver=resolver,
            rom_bytes=rom_bytes,
            symbol_source=", ".join(str(p) for p in sym_paths) or "<none>",
            sampling_mode=inferred_mode,
            sprite_names=names,
            max_symbol_offset=args.max_symbol_offset,
        )

    if cost_doc is not None and args.write_cost_table is not None:
        cost_is_biased = (
            cost_doc.get("measurement_status") == "biased_sample"
            or is_biased_sampling_mode(cost_doc.get("sampling_mode"))
            or bool(cost_doc.get("wait_loop_excluded"))
        )
        if (
            cost_is_biased
            and _is_default_cost_table_path(args.write_cost_table)
            and not args.allow_biased_write
        ):
            print(
                f"error: refusing to overwrite default cost table {DEFAULT_COST_TABLE} with "
                "biased_sample / wait-loop-dominated data "
                f"(sampling_mode={cost_doc.get('sampling_mode')!r}, "
                f"wait_loop_pc_share={cost_doc.get('wait_loop_pc_share', 0.0):.3f}); "
                "write to a scratch path or pass --allow-biased-write explicitly",
                file=sys.stderr,
            )
            return 2
        args.write_cost_table.parent.mkdir(parents=True, exist_ok=True)
        args.write_cost_table.write_text(dump_cost_table(cost_doc), encoding="utf-8")

    if args.rom is None:
        if cost_doc is not None:
            if args.json:
                print(dump_cost_table(cost_doc), end="")
            else:
                s = cost_doc["summary"]
                print(
                    f"Sprite CPU cost table: status={cost_doc['measurement_status']} "
                    f"measured={s['measured']}/{s['total_sprites']} "
                    f"biased={s.get('biased_sample', 0)} "
                    f"frames={cost_doc['total_frames_sampled']} pcs={cost_doc['total_pc_samples']}"
                )
            return 0
        print("error: --rom is required unless running --from-traces or --measure-routes", file=sys.stderr)
        return 2

    rom_bytes = args.rom.read_bytes()
    cost_source: Path | dict[str, Any] = cost_doc if cost_doc is not None else args.cost_table
    cost_label = (
        str(args.write_cost_table)
        if (cost_doc is not None and args.write_cost_table is not None)
        else ("<measured>" if cost_doc is not None else str(args.cost_table))
    )
    report = predict_room_cpu_budgets(
        rom_bytes,
        cost_source,
        scope=args.scope,
        phase=args.phase,
        top=args.top,
        budget_warn=args.budget_warn,
        cost_table_path=cost_label,
        room_ids=_parse_id_set(args.rooms),
        area_ids=_parse_id_set(args.areas),
    )

    if not args.no_correlate:
        lag_docs = load_route_lag_baselines(args.route_lag_dir)
        if lag_docs:
            report["route_lag_correlation"] = correlate_with_route_lag(report, lag_docs)

    if args.write_baseline is not None:
        base_doc = make_budget_baseline(report)
        args.write_baseline.parent.mkdir(parents=True, exist_ok=True)
        args.write_baseline.write_text(json.dumps(base_doc, indent=2) + "\n", encoding="utf-8")

    rc = 0
    if args.baseline is not None:
        baseline_doc = json.loads(args.baseline.read_text(encoding="utf-8"))
        ratchet = compare_budget_baseline(
            report,
            baseline_doc,
            delta_threshold=args.delta_threshold,
        )
        report["ratchet"] = ratchet
        if ratchet["summary"]["new_regressions"] > 0:
            rc = 1
    elif args.strict and args.budget_warn is not None and report["summary"]["over_budget_warn_count"] > 0:
        rc = 1

    if args.out_json is not None:
        args.out_json.parent.mkdir(parents=True, exist_ok=True)
        args.out_json.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    if args.out_md is not None:
        args.out_md.parent.mkdir(parents=True, exist_ok=True)
        args.out_md.write_text(render_markdown_report(report, top=args.top or 20), encoding="utf-8")

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(render_text_report(report, top=args.top or 15), end="")
    return rc


if __name__ == "__main__":
    raise SystemExit(main())

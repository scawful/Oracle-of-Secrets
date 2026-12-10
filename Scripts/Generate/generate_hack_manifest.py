#!/usr/bin/env python3
"""
Generate a hack manifest JSON for yaze editor integration.

Build pipeline context:
  - oos168.sfc  = dev ROM (yaze edits this — vanilla + room/sprite/palette data)
  - asar patches oos168.sfc → oos168x.sfc (patched ROM with ASM hack applied)
  - Yaze and asar share the dev ROM; this manifest defines the boundary

Extends the hooks scanner to produce a comprehensive manifest that tells yaze:
  - Which ROM addresses are patched by asar (hooks/org directives)
  - Which reachable banks are fully owned by the ASM hack (expanded banks)
  - Which live room-header/message ranges remain editor-managed
  - Expanded message layout and boundaries
  - Room tag mappings with semantics and feature flags
  - Feature flag state (compile-time toggles)
  - Custom SRAM variable definitions

Yaze can load this manifest to:
  - Avoid saving to hook addresses (asar overwrites them anyway)
  - Skip owned banks entirely during save (asar layer owns these)
  - Understand which vanilla data regions are safe to edit
  - Display room tag labels and message IDs in editors
  - Sync feature flags with project settings
  - Show SRAM variable names in the RAM panel / state inspector

Address classification for yaze:
  - "vanilla_safe": Yaze can freely edit (room data, palettes, sprites in vanilla banks)
  - "hook_patched": Asar patches this address; yaze edits are overwritten on build
  - "asm_owned": Entire bank owned by hack; yaze should never write here
  - "shared": Both yaze and asar may reference (e.g., room headers ASM reads)

ASM ownership follows the literal incsrc graph rooted at Oracle_main.asm.
Ignored assets and archived experiments that are not assembled cannot claim
ROM ownership.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Optional

# Shared source parsing (define evaluation, active-line filtering)
from dungeon_room_layout import RoomLayout, V2_BASE
from asm_source import (
    DEFINE_ANY_ASSIGN_RE,
    _load_global_defines,
    _iter_active_lines,
    _is_identical_build_context_assignment,
)

# Hook scanner (Python source scan; see generate_hooks_json.py)
from generate_hooks_json import (
    scan_org_directives,
    scan_hooks,
    HookEntry,
    OrgDirective,
)

# ---------------------------------------------------------------------------
# Additional regex patterns for manifest-specific scanning
# ---------------------------------------------------------------------------

# Captures: org $XXYYYY where XX >= $1E (expanded banks)
ORG_BANK_RE = re.compile(r"^\s*org\s+\$([0-9A-Fa-f]{6})\b")

# Captures: freedata bank $XX
FREEDATA_BANK_RE = re.compile(
    r"^\s*freedata\s+(?:clean\s+)?bank\s+\$([0-9A-Fa-f]{1,2})\b", re.IGNORECASE
)

# Captures SRAM variable definitions: Name = $7EFxxx
SRAM_VAR_RE = re.compile(
    r"^\s*([A-Za-z_]\w+)\s*=\s*\$(7EF[0-9A-Fa-f]{3})\b"
)

# Captures SRAM bit constants: !Name = $XX
SRAM_BIT_RE = re.compile(
    r"^\s*!([A-Za-z_]\w+)\s*=\s*\$([0-9A-Fa-f]{2})\b"
)

# Room tag org pattern: org $01CCxx
ROOM_TAG_RE = re.compile(r"^\s*org\s+\$01CC([0-9A-Fa-f]{2})\b")

# USDASM Underworld_HandleRoomTags.vectors ($01C27D..$01C2FC).
# Holes0/1 occur earlier than Holes3..8; routine spacing is not tag-ID order.
# Holes2 ($01CC89) follows the shared chest-hole bodies; only its first four
# bytes are a hook, so $01CC20-$01CC88 is not a routine hook range.
ROOM_TAG_VECTOR_PC = 0xC27D
ROOM_TAG_COUNT = 0x40
VANILLA_HOLE_TAG_IDS = {
    0x01CC00: (0x21,),
    0x01CC04: (0x23,),
    0x01CC08: (0x34,),
    0x01CC0C: (0x35,),
    0x01CC10: (0x36,),
    0x01CC14: (0x37,),
    0x01CC18: (0x39,),
    0x01CC1C: (0x3A,),
    0x01CC89: (0x24,),
}
ROOM_TAG_ROUTINE_HOOK_RANGES = ((0x01CC00, 0x01CC20), (0x01CC89, 0x01CC8D))

# Feature flag pattern: !ENABLE_xxx = N
FEATURE_FLAG_RE = re.compile(
    r"^\s*!(ENABLE_\w+)\s*=\s*(\d+)\b"
)

# Message label pattern: Message_XXX:
MESSAGE_LABEL_RE = re.compile(r"^\s*Message_([0-9A-Fa-f]{2,3}):")

# Comment annotation for room tags: ; @hook ... name=X
HOOK_NAME_RE = re.compile(r"name=(\S+)")

# assert pc() <= $XXXXXX — end of bank assertion
ASSERT_PC_RE = re.compile(r"assert\s+pc\(\)\s*<=\s*\$([0-9A-Fa-f]{6})")

# Comment with purpose annotation
PURPOSE_COMMENT_RE = re.compile(r";\s*(.+)$")

# Literal Asar source include. Paths may be quoted or bare; comments are
# stripped before matching so archived `; incsrc ...` lines stay unreachable.
INCSRC_RE = re.compile(
    r"^\s*incsrc\s+(?:\"([^\"]+)\"|'([^']+)'|([^\s;]+))",
    re.IGNORECASE,
)

MANIFEST_ENTRY_POINT = Path("Oracle_main.asm")
EXPANDED_MESSAGE_WRAPPER = Path("Core/message.asm")
EXPANDED_MESSAGE_ASM_INCLUDE = Path(
    "Core/Generated/expanded_messages.asm"
)
EXPANDED_MESSAGE_BUNDLE = Path("Data/dialogue/expanded_messages.json")
EXPANDED_MESSAGE_DATA_START = 0x2F8026
EXPANDED_MESSAGE_DATA_END = 0x2FFDFF
MINECART_TRACK_SOURCE = Path("Sprites/Objects/data/minecart_tracks.asm")
MINECART_TRACK_SOURCE_CONTRACT = {
    "format": "yaze-minecart-track-table",
    "version": 1,
    "path": MINECART_TRACK_SOURCE.as_posix(),
}
DUNGEON_ROOM_COUNT = 296
OBJECT_ROOM_COUNT = 320
OBJECT_TABLE_POINTER_OPERAND_PC = 0x874C
SPRITE_TABLE_POINTER_OPERAND_PC = 0x4C298
POT_POINTER_TABLE_PC = 0xDB69
ROOM_HEADER_POINTER_PC = 0xB5DD
ROOM_HEADER_BANK_PC = 0xB5E7
ROOM_HEADER_SIZE = 14
DUNGEON_MESSAGE_IDS_PC = 0x3F61D
SPRITE_DATA_END_PC = 0x4EC9F
POT_DATA_START_PC = 0xDDE7
POT_DATA_END_PC = 0xE6B2
# RevealPotItem loads the pot-data bank with `LDA.w #$00bb` at $01:E6C7
# (bytes A9 bb 00). The pointer table at $01:DB69 keeps 16-bit pointers; the
# operand byte alone selects the bank that the table points into.
POT_BANK_LOADER_PC = 0xE6C7
POT_BANK_OPERAND_PC = 0xE6C8
POT_VANILLA_BANK = 0x01
POT_EXPANDED_BANK = 0x5C
POT_EXPANDED_DATA_START_PC = 0x2E0000
POT_EXPANDED_DATA_END_PC = 0x2E7FFE
# Bank $5C holds relocated dungeon pot items (0x2E0000..0x2E0932) plus custom OW
# graphics sheets packed in 0x2E3000..0x2E7FFD (Sea Zora 0x5F/0x60 at 0x2E3000,
# Mt. Crenel at 0x2E4000, Courage Jungle at 0x2E5800, Deku at 0x2E7000).
# Cap yaze's single-range pot-item repack pool at 0x2E3000 ($5C:B000, 12 KB) so
# FindFirstFit / repack_all never overwrites Bank $5C OW graphics sheets.
POT_EXPANDED_ALLOCATION_END_PC = 0x2E3000
# The legacy bank migration reserves these words for empty streams. OOSR
# reuses them as room pointers once the pot data has moved out of bank $01.
POT_PAD_WORDS_PC = POT_POINTER_TABLE_PC + 296 * 2
POT_PAD_WORD_COUNT = 23
POT_EXPANDED_PAD_SENTINEL_PC = 0x2E7FFE
POT_DATA_REGIONS_BY_BANK = {
    POT_VANILLA_BANK: (POT_DATA_START_PC, POT_DATA_END_PC),
    POT_EXPANDED_BANK: (POT_EXPANDED_DATA_START_PC, POT_EXPANDED_DATA_END_PC),
}
POT_ALLOCATION_REGIONS_BY_BANK = {
    POT_VANILLA_BANK: (POT_DATA_START_PC, POT_DATA_END_PC),
    POT_EXPANDED_BANK: (POT_EXPANDED_DATA_START_PC, POT_EXPANDED_ALLOCATION_END_PC),
}
CUSTOM_COLLISION_POINTER_TABLE_PC = 0x128090
CUSTOM_COLLISION_DATA_START_PC = 0x128450
CUSTOM_COLLISION_DATA_END_PC = 0x12F000
CUSTOM_COLLISION_MAP_WIDTH = 64
CUSTOM_COLLISION_MAP_HEIGHT = 64
CUSTOM_COLLISION_MAP_TILES = (
    CUSTOM_COLLISION_MAP_WIDTH * CUSTOM_COLLISION_MAP_HEIGHT
)

OBJECT_DATA_REGIONS_PC = (
    (0x50000, 0x53730),
    (0xF8780, 0x100000),
    (0x1EB90, 0x20000),
    (0x138000, 0x140000),
    (0x148000, 0x150000),
)
# Keep the selected room64/65 import readable, but out of unrelated COW allocation.
OBJECT_ALLOCATION_REGIONS_PC = (
    (0x148000, 0x14841E),
    (0x1486B3, 0x150000),
)
CANONICAL_LOROM_ROM_END_PC = 0x3F0000
YAZE_GFX_RELOCATION_BANK5D_MIN_ROM_BYTES = 0x2F0000
YAZE_GFX_RELOCATION_BANK23_REGIONS = (
    {"start": "0x238000", "end": "0x23C000"},
    {"start": "0x23D000", "end": "0x23FC00"},
)
# Exclude $5D8000-$5D9FFF (dungeon BG overrides), $5DC000-$5DDFFF (b68.1 base-ROM
# Graveyard/Church/Bean-Vendor sheets $50/$4B/$81), and $5DFC00-$5DFFFF (OOSG v2 tables,
# world-select block and lookup routine).
YAZE_GFX_RELOCATION_BANK5D_REGIONS = (
    {"start": "0x5DA000", "end": "0x5DC000"},
    {"start": "0x5DE000", "end": "0x5DFC00"},
)

AUDITED_UNRESOLVED_ORG_CONTRACTS = {
    # Native backdrop trampoline patches the existing five-byte bank34 reader;
    # lyra_native_loaders.asm bounds it with Oracle_Lyra_CurrentBackdropLegacy.
    ("Overworld/lyra_native_loaders.asm", "Oracle_ReadOverworldBackdropColor", 0x34),
    ("Core/message.asm", "!addr+1", 0x0E),
    # Impa + Business Scrub shield continue the Bank $2E far tail right after
    # the Manhandla helpers; both blocks assert pc() <= $2EB000.
    ("Sprites/all_sprites.asm", "Manhandla_FarHelpersEnd", 0x2E),
    # Bank $79 sprite overflow slices (Helmet ChuChu, Night Poe) continue
    # from org $798000 in include order; each slice asserts pc() <= $79F060.
    ("Sprites/all_sprites.asm", "Bank79SpriteOverflow_KeeseEnd", 0x79),
    ("Sprites/all_sprites.asm", "Bank79SpriteOverflow_HelmetChuchuEnd", 0x79),
    # Core/patches.asm resolves these one-byte rewards inside the bounded
    # $01E96E chest table and asserts each big-chest room and original item.
    ("Core/patches.asm", "!ShrinePowerChest", 0x01),
    ("Core/patches.asm", "!ShrineFlipperChest", 0x01),
    ("Core/patches.asm", "!ShrineWisdomChest", 0x01),
    ("Core/sprite_macros.asm", "$0DB080+!SPRID", 0x0D),
    ("Core/sprite_macros.asm", "$0DB173+!SPRID", 0x0D),
    ("Core/sprite_macros.asm", "$0DB266+!SPRID", 0x0D),
    ("Core/sprite_macros.asm", "$0DB359+!SPRID", 0x0D),
    ("Core/sprite_macros.asm", "$0DB44C+!SPRID", 0x0D),
    ("Core/sprite_macros.asm", "$0DB53F+!SPRID", 0x0D),
    ("Core/sprite_macros.asm", "$0DB632+!SPRID", 0x0D),
    ("Core/sprite_macros.asm", "$0DB725+!SPRID", 0x0D),
    ("Core/sprite_macros.asm", "$069283+(!SPRID*2)", 0x06),
    ("Core/sprite_macros.asm", "$06865B+(!SPRID*2)", 0x06),
    (
        "Core/sprite_macros.asm",
        "NewSprRoutinesLong+(!SPRID*3)",
        0x30,
    ),
    (
        "Core/sprite_macros.asm",
        "NewSprPrepRoutinesLong+(!SPRID*3)",
        0x30,
    ),
    (
        "Sprites/Enemies/water_bug.asm",
        "NewSprRoutinesLong+(!SPR_WATER_BUG*3)",
        0x30,
    ),
    # Eon Abyss GBC NPCs: 3-byte table slots in NewSprRoutinesLong (Bank $30)
    # and fixed 4-byte in-place JML entry/draw hooks in Banks $30-$32.
    ("Sprites/NPCs/abyss_gbc_npcs.asm", "NewSprRoutinesLong+($0B*3)", 0x30),
    ("Sprites/NPCs/abyss_gbc_npcs.asm", "NewSprRoutinesLong+($1F*3)", 0x30),
    ("Sprites/NPCs/abyss_gbc_npcs.asm", "NewSprRoutinesLong+($28*3)", 0x30),
    ("Sprites/NPCs/abyss_gbc_npcs.asm", "NewSprRoutinesLong+($E3*3)", 0x30),
    ("Sprites/NPCs/abyss_gbc_npcs.asm", "NewSprRoutinesLong+($F2*3)", 0x30),
    ("Sprites/NPCs/abyss_gbc_npcs.asm", "Sprite_WindmillGuy_Draw", 0x30),
    ("Sprites/NPCs/abyss_gbc_npcs.asm", "Sprite_Vasu_Draw", 0x30),
    ("Sprites/NPCs/abyss_gbc_npcs.asm", "Sprite_MaskSalesman_Long", 0x30),
    ("Sprites/NPCs/abyss_gbc_npcs.asm", "Sprite_EonDog_Draw", 0x31),
    ("Sprites/NPCs/abyss_gbc_npcs.asm", "Sprite_DekuScrub_Draw", 0x31),
    ("Sprites/NPCs/abyss_gbc_npcs.asm", "GreatFairy_DrawCore", 0x32),
    # Bank $2C freespace resumes. These replace cross-file pushpc/pullpc pairs
    # and stay in the custom dungeon bank, outside editor-managed room data.
    ("Dungeons/together_warp_tag.asm", "ObjectHandler_CodeResume", 0x2C),
    ("Dungeons/custom_tag.asm", "TogetherWarp_CodeResume", 0x2C),
    ("Dungeons/floor_puzzle.asm", "CustomTag_CodeResume", 0x2C),
    ("Sprites/Bosses/lanmola_expanded.asm", "DungeonBank2C_CodeResume", 0x2C),
}


class ManifestGenerationError(RuntimeError):
    """Raised when source or ROM evidence cannot safely define ownership."""


def _parse_incsrc(line: str) -> Optional[str]:
    """Return a literal `incsrc` path from uncommented source text."""
    source = line.split(";", 1)[0]
    match = INCSRC_RE.match(source)
    if not match:
        return None
    return next(value for value in match.groups() if value is not None)


def _iter_active_incsrcs(
    lines: list[str],
    global_defines: dict[str, int],
) -> Iterable[tuple[int, str]]:
    """Yield literal includes whose enclosing Asar condition is active."""
    for line_index, line, _ in _iter_active_lines(lines, global_defines):
        include_text = _parse_incsrc(line)
        if include_text is not None:
            yield line_index + 1, include_text


def _is_case_exact_file(candidate: Path, root: Path) -> bool:
    """Return whether a candidate exists with repository-exact path casing."""
    normalized = Path(os.path.normpath(candidate))
    try:
        relative = normalized.relative_to(root)
    except ValueError:
        # Preserve the caller's existing outside-root diagnostic.
        return candidate.is_file()

    current = root
    for part in relative.parts:
        try:
            entries = {entry.name: entry for entry in current.iterdir()}
        except OSError:
            return False
        if part not in entries:
            return False
        current = entries[part]
    return current.is_file()


def collect_reachable_asm_sources(
    root: Path,
    entry_point: Path = MANIFEST_ENTRY_POINT,
    defines: Optional[dict[str, int]] = None,
) -> list[Path]:
    """Collect the transitive literal `incsrc` graph for the build entry.

    Asar sources in this repository use both paths relative to the including
    file and repo-root-relative paths. Follow every feasible conditional edge,
    treat literal includes as authoritative regardless of directory name, and
    fail closed when a reachable include or cross-file global-define state
    cannot be resolved safely.
    """
    resolved_root = root.resolve()
    entry = entry_point if entry_point.is_absolute() else resolved_root / entry_point
    entry = entry.resolve()
    if not entry.is_file():
        raise ManifestGenerationError(f"ASM entry point not found: {entry}")
    if not entry.is_relative_to(resolved_root):
        raise ManifestGenerationError(
            f"ASM entry point is outside repo root: {entry}"
        )

    active_defines = (
        _load_global_defines(resolved_root)
        if defines is None
        else dict(defines)
    )
    pending = [entry]
    reachable: set[Path] = set()
    while pending:
        asm_path = pending.pop()
        if asm_path in reachable:
            continue
        reachable.add(asm_path)

        try:
            lines = asm_path.read_text(
                encoding="utf-8", errors="ignore"
            ).splitlines()
        except OSError as exc:
            raise ManifestGenerationError(
                f"Unable to read reachable ASM source {asm_path}: {exc}"
            ) from exc

        for line_number, include_text in _iter_active_incsrcs(
            lines, active_defines
        ):
            include_path = Path(include_text)
            candidates = (
                asm_path.parent / include_path,
                resolved_root / include_path,
            )
            included = next(
                (candidate.resolve() for candidate in candidates
                 if _is_case_exact_file(candidate, resolved_root)),
                None,
            )
            if included is None:
                # This one include is derived from the selected ROM by Build.
                # A clean legacy source export has no cache and stays disabled.
                # Never skip another missing source, or missing native state.
                if (asm_path == entry and include_text == '.cache/special_overworld_reader_constants.asm'
                        and active_defines.get('SPECIAL_OVERWORLD_NATIVE') == 0):
                    continue
                rel = asm_path.relative_to(resolved_root)
                raise ManifestGenerationError(
                    f"{rel}:{line_number}: unresolved incsrc "
                    f"{include_text!r}"
                )
            if not included.is_relative_to(resolved_root):
                rel = asm_path.relative_to(resolved_root)
                raise ManifestGenerationError(
                    f"{rel}:{line_number}: incsrc escapes repo root: "
                    f"{include_text!r}"
                )
            pending.append(included)

    canonical_define_sources = {
        "Util/macros.asm",
        "Config/module_flags.asm",
        "Config/feature_flags.asm",
        ".cache/special_overworld_reader_constants.asm",
    }
    for asm_path in sorted(reachable):
        rel = asm_path.relative_to(resolved_root).as_posix()
        if rel in canonical_define_sources:
            continue
        try:
            lines = asm_path.read_text(
                encoding="utf-8", errors="ignore"
            ).splitlines()
        except OSError as exc:
            raise ManifestGenerationError(
                f"Unable to validate reachable ASM source {asm_path}: {exc}"
            ) from exc
        for line_index, line, _ in _iter_active_lines(lines, active_defines):
            assignment = DEFINE_ANY_ASSIGN_RE.match(line.split(";", 1)[0])
            if assignment and assignment.group(1) in active_defines:
                if _is_identical_build_context_assignment(rel, line, active_defines):
                    continue
                raise ManifestGenerationError(
                    f"{rel}:{line_index + 1}: reachable source reassigns "
                    f"preloaded global define !{assignment.group(1)} outside "
                    "the canonical define files; include-order state cannot "
                    "be resolved safely"
                )

    return sorted(reachable)


# ---------------------------------------------------------------------------
# Bank ownership detection
# ---------------------------------------------------------------------------

@dataclass
class BankRegion:
    bank: int
    start: int  # SNES address
    end: Optional[int]  # SNES address (from assert or next org)
    source: str
    purpose: str = ""


def scan_bank_ownership(
    root: Path,
    asm_paths: Optional[Iterable[Path]] = None,
) -> list[dict]:
    """Detect owned banks from sources reachable by the build entry point."""
    root = root.resolve()
    bank_sources: dict[int, list[dict]] = {}

    candidate_paths = (
        collect_reachable_asm_sources(root)
        if asm_paths is None
        else asm_paths
    )
    source_paths = list(candidate_paths)
    for asm_path in source_paths:
        asm_path = asm_path.resolve()
        try:
            rel = str(asm_path.relative_to(root))
        except ValueError as exc:
            raise ManifestGenerationError(
                f"Reachable ASM source is outside repo root: {asm_path}"
            ) from exc
        try:
            text = asm_path.read_text(encoding="utf-8", errors="ignore")
        except OSError as exc:
            raise ManifestGenerationError(
                f"Unable to read reachable ASM source {asm_path}: {exc}"
            ) from exc

        lines = text.splitlines()

        for i, line in enumerate(lines):
            # Check for org $XX8000+ (expanded bank entry points)
            m = ORG_BANK_RE.match(line)
            if m:
                source_addr = int(m.group(1), 16)
                addr = _physical_org_address(source_addr)
                bank = (addr >> 16) & 0xFF
                # Only track expanded canonical banks ($1E..$7F), avoiding vanilla $00-$1D.
                # FastROM tail ROM banks $FE/$FF (PC 0x3F0000..0x3FFFFF) lie outside canonical
                # Yaze editor space and must be omitted from owned_banks because yaze strips bit 7
                # (`bank & 0x7F`), which would collide onto WRAM banks 0x7E/0x7F.
                if 0x1E <= bank < 0x80:
                    purpose = ""
                    # Check preceding comment for purpose (truncate to 80 chars)
                    if i > 0:
                        pm = PURPOSE_COMMENT_RE.search(lines[i - 1])
                        if pm:
                            text = pm.group(1).strip()
                            # Skip separator lines and @hook annotations
                            if not text.startswith(("===", "---", "@hook", "***")):
                                purpose = text[:80]

                    # Look for assert pc() <= $XXXXXX to find end bound
                    end_addr = None
                    for j in range(i + 1, min(i + 2000, len(lines))):
                        am = ASSERT_PC_RE.search(lines[j])
                        if am:
                            end_addr = _physical_org_address(
                                int(am.group(1), 16)
                            )
                            break
                        # Stop at next org in a different bank
                        next_org = ORG_BANK_RE.match(lines[j])
                        if next_org:
                            next_addr = _physical_org_address(
                                int(next_org.group(1), 16)
                            )
                            next_bank = (next_addr >> 16) & 0xFF
                            if next_bank != bank:
                                break

                    entry = {
                        "start": f"0x{addr:06X}",
                        "source": f"{rel}:{i + 1}",
                        "purpose": purpose,
                    }
                    if end_addr:
                        entry["end"] = f"0x{end_addr:06X}"

                    bank_sources.setdefault(bank, []).append(entry)

            # Check for freedata bank $XX
            fm = FREEDATA_BANK_RE.match(line)
            if fm:
                source_bank = int(fm.group(1), 16)
                if source_bank in (0xFE, 0xFF):
                    continue
                if source_bank in (0x7E, 0x7F):
                    bank = source_bank
                else:
                    bank = source_bank & 0x7F
                if bank >= 0x1E:
                    entry = {
                        "start": f"0x{bank:02X}8000",
                        "source": f"{rel}:{i + 1}",
                        "purpose": "freedata (asar auto-allocated)",
                    }
                    bank_sources.setdefault(bank, []).append(entry)

    # Known shared banks: yaze writes base data, ASM re-patches parts.
    # These need special handling — yaze can write, but must re-run asar after.
    SHARED_BANKS = {
        0x22: "Yaze dungeon room headers and OOSR v2 split pointer tables ($22:FE00-$22:FE7F); conditional Deku foyer fallback at $22:FE80-$22:FE9F yields once authored",
        0x23: "Yaze graphics below $23FC00; Oracle helpers/tables at $23FC00-$23FFFF",
        0x28: "ZSCustomOverworld (yaze writes overworld data, ASM patches hooks on top)",
        0x20: "Overworld map data (shared between yaze overworld editor and ASM)",
        0x5D: "Dungeon BG sheets at $5D8000-$5D9FFF; Yaze graphics sheet relocation at $5DA000-$5DBFFF and $5DE000-$5DFBFF (15 KiB); base ROM Graveyard/Church/Bean sheets ($50/$4B/$81) at $5DC000-$5DDFFF; OOSG v2 per-world $DF-$FE window pointer tables at $5DFC00-$5DFDDF and world-select block at $5DFDE0-$5DFF01 (unclaimed slots Yaze-writable), GfxSheet_WindowWorld lookup at $5DFF10",
    }

    # Banks that are NOT in the dev ROM at all (asar creates them via ROM expansion)
    # These exist only in the patched ROM.
    EXPANSION_BANKS = set(range(0x30, 0x43))  # $30-$42 are ROM expansion

    # Flatten into a sorted list with ownership classification
    result = []
    for bank in sorted(bank_sources):
        regions = bank_sources[bank]
        if bank in SHARED_BANKS:
            ownership = "shared"
            ownership_note = SHARED_BANKS[bank]
        elif bank in EXPANSION_BANKS:
            ownership = "asm_expansion"
            ownership_note = "ROM expansion bank — does not exist in dev ROM, created by asar"
        elif bank in (0x7E, 0x7F):
            ownership = "ram"
            ownership_note = "WRAM definitions (not ROM data)"
        else:
            ownership = "asm_owned"
            ownership_note = "Fully owned by ASM hack"

        entry: dict = {
            "bank": f"0x{bank:02X}",
            "bank_start": f"0x{bank:02X}8000",
            "bank_end": f"0x{bank:02X}FFFF",
            "ownership": ownership,
            "ownership_note": ownership_note,
            "regions": regions,
        }
        result.append(entry)
    return result


# ---------------------------------------------------------------------------
# Message layout detection
# ---------------------------------------------------------------------------

def scan_message_layout(root: Path) -> dict:
    """Extract expanded message range and individual message IDs."""
    wrapper_file = root / EXPANDED_MESSAGE_WRAPPER
    include_file = root / EXPANDED_MESSAGE_ASM_INCLUDE
    if not wrapper_file.exists() or not include_file.exists():
        return {}

    wrapper_text = wrapper_file.read_text(encoding="utf-8", errors="ignore")
    wrapper_lines = wrapper_text.splitlines()
    include_text = include_file.read_text(encoding="utf-8", errors="ignore")
    include_lines = include_text.splitlines()

    messages: list[dict] = []
    hook_address = None
    last_org_addr = None

    for line in wrapper_lines:
        # Track org directives so we can associate inline `JML MessageExpand`.
        m = ORG_BANK_RE.match(line)
        if m:
            addr = int(m.group(1), 16)
            last_org_addr = addr
            # Known canonical hook location (LoROM): $0ED436
            if addr == 0x0ED436:
                hook_address = f"0x{addr:06X}"

        # If the hook is written as `org $0ED436` followed by `JML MessageExpand`,
        # bind the hook address to the most recent org in bank $0E.
        if "JML MessageExpand" in line and last_org_addr is not None:
            if ((last_org_addr >> 16) & 0xFF) == 0x0E:
                hook_address = f"0x{last_org_addr:06X}"

    for i, line in enumerate(include_lines):
        # Message bodies live in the generated include so Yaze can replace
        # them without touching the loader and hook wrapper.
        ml = MESSAGE_LABEL_RE.match(line)
        if ml:
            msg_id = int(ml.group(1), 16)
            # Read comment for purpose
            purpose = ""
            cm = PURPOSE_COMMENT_RE.search(line)
            if cm:
                purpose = cm.group(1).strip()
            messages.append({
                "id": f"0x{msg_id:03X}",
                "id_dec": msg_id,
                "label": f"Message_{msg_id:03X}",
                "purpose": purpose,
                "line": i + 1,
            })

    if not messages:
        return {}

    msg_ids = [m["id_dec"] for m in messages]
    # Clean up messages for output (remove id_dec helper)
    for m in messages:
        del m["id_dec"]

    return {
        "hook_address": hook_address,
        "data_bank": "0x2F",
        "data_start": f"0x{EXPANDED_MESSAGE_DATA_START:06X}",
        "data_end": f"0x{EXPANDED_MESSAGE_DATA_END:06X}",
        "expanded_range": {
            "first": f"0x{min(msg_ids):03X}",
            "last": f"0x{max(msg_ids):03X}",
            "count": len(messages),
        },
        "vanilla_count": 397,
        "messages": messages,
    }


# ---------------------------------------------------------------------------
# Room tag extraction
# ---------------------------------------------------------------------------

def scan_room_tags(
    root: Path,
    defines: dict[str, int],
    asm_paths: Optional[Iterable[Path]] = None,
    *,
    rom_data: Optional[bytes] = None,
) -> list[dict]:
    """Map hole-routine hooks to IDs through the game's dispatch vectors.

    Source-only inspection uses the documented US mapping. Supplied ROM bytes
    are headerless and authoritative: an unmapped hook gets no invented ID.
    All IDs that alias a hooked entrypoint are retained.
    """
    root = root.resolve()
    tags: dict[int, dict] = {}

    candidate_paths = (
        collect_reachable_asm_sources(root)
        if asm_paths is None
        else asm_paths
    )
    source_paths = list(candidate_paths)
    for asm_path in source_paths:
        asm_path = asm_path.resolve()
        try:
            rel = str(asm_path.relative_to(root))
        except ValueError as exc:
            raise ManifestGenerationError(
                f"Reachable ASM source is outside repo root: {asm_path}"
            ) from exc
        try:
            lines = asm_path.read_text(encoding="utf-8", errors="ignore").splitlines()
        except OSError as exc:
            raise ManifestGenerationError(
                f"Unable to read reachable ASM source {asm_path}: {exc}"
            ) from exc

        active_lines = {
            index for index, _, _ in _iter_active_lines(lines, defines)
        }
        # Metadata only; actual branch selection comes from the shared parser.
        # Include enclosing/elseif guards so a nested endif cannot lose them.
        gate_stack: list[set[str]] = []

        for i, line in enumerate(lines):
            stripped = line.split(";", 1)[0].strip()
            condition = re.match(r"(if|elseif)\b(.*)", stripped, re.IGNORECASE)
            if condition:
                flags = set(re.findall(r"!(ENABLE_\w+)\b", condition.group(2)))
                if condition.group(1).lower() == "if":
                    gate_stack.append(flags)
                elif gate_stack:
                    gate_stack[-1].update(flags)
            elif re.match(r"endif\b", stripped, re.IGNORECASE) and gate_stack:
                gate_stack.pop()

            m = ROOM_TAG_RE.match(line)
            if not m:
                continue

            offset = int(m.group(1), 16)
            addr = 0x01CC00 + offset
            if rom_data is None:
                tag_ids = VANILLA_HOLE_TAG_IDS.get(addr, ())
            else:
                _require_rom_span(
                    rom_data, ROOM_TAG_VECTOR_PC, ROOM_TAG_COUNT * 2,
                    "room tag dispatch table",
                )
                tag_ids = tuple(
                    tag_id for tag_id in range(ROOM_TAG_COUNT)
                    if _read_u16(rom_data, ROOM_TAG_VECTOR_PC + tag_id * 2,
                                 "room tag vector") == (addr & 0xFFFF)
                )
            if not tag_ids:
                continue

            # Extract hook name from @hook annotation
            nm = HOOK_NAME_RE.search(line)

            # Extract purpose from comment
            purpose = ""
            # Check current line and preceding line
            for check_line in [line, lines[i - 1] if i > 0 else ""]:
                cm = PURPOSE_COMMENT_RE.search(check_line)
                if cm:
                    text = cm.group(1).strip()
                    # Skip pure @hook annotations
                    if text.startswith("@hook"):
                        continue
                    # Strip trailing @hook annotation from inline comments
                    if "; @hook" in check_line:
                        text = text.split("@hook")[0].strip().rstrip(";").strip()
                    if text:
                        purpose = text
                        break

            for tag_id in tag_ids:
                entry = {
                    "tag_id": f"0x{tag_id:02X}",
                    "address": f"0x{addr:06X}",
                    "name": nm.group(1) if nm else f"Tag_0x{tag_id:02X}",
                    "source": f"{rel}:{i + 1}",
                    "enabled": i in active_lines,
                }
                if purpose:
                    entry["purpose"] = purpose
                gate_flags = sorted(set().union(*gate_stack))
                if len(gate_flags) == 1:
                    entry["feature_flag"] = f"!{gate_flags[0]}"
                elif gate_flags:
                    entry["feature_flags"] = [f"!{flag}" for flag in gate_flags]

                # Prefer the active branch over a more detailed inactive one.
                old = tags.get(tag_id)
                if old is None or (entry["enabled"], len(entry)) > (
                    old["enabled"], len(old)
                ):
                    tags[tag_id] = entry

    return [tags[k] for k in sorted(tags)]


# ---------------------------------------------------------------------------
# Feature flag extraction
# ---------------------------------------------------------------------------

def scan_feature_flags(root: Path) -> list[dict]:
    """Extract feature flags from macros.asm and feature_flags.asm."""
    flags: dict[str, dict] = {}

    for rel in ("Util/macros.asm", "Config/feature_flags.asm"):
        path = root / rel
        if not path.exists():
            continue
        lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()
        for i, line in enumerate(lines):
            m = FEATURE_FLAG_RE.match(line)
            if not m:
                continue
            name = m.group(1)
            value = int(m.group(2))
            # feature_flags.asm overrides macros.asm (read second)
            flags[name] = {
                "name": f"!{name}",
                "value": value,
                "enabled": value == 1,
                "source": f"{rel}:{i + 1}",
            }

    return [flags[k] for k in sorted(flags)]


# ---------------------------------------------------------------------------
# SRAM variable extraction
# ---------------------------------------------------------------------------

@dataclass
class SramVariable:
    name: str
    address: int
    purpose: str = ""
    bits: list = field(default_factory=list)


# Explicit associations, independent of declaration order and address order.
# Enum prefixes (GameState_, MapIcon_, Spawn_) intentionally are not bitfields.
SRAM_BIT_OWNERS = {
    "Story_": "StoryProgress", "Story2_": "StoryProgress2",
    "Crystal_": "Crystals", "SideQuest_": "SideQuestProgress",
    "SideQuest2_": "SideQuestProgress2", "Pendant_": "Pendants",
    "Dream_": "Dreams", "Bean_": "MagicBeanProgress",
    "Scroll_": "DungeonScrolls", "CastleAmbush_": "CastleAmbushFlags",
    "Part00_": "Part00Flags", "EonOwl_": "EonOwlFlags",
}
SRAM_ALIAS_RE = re.compile(r"^\s*([A-Za-z_]\w*)\s*=\s*([A-Za-z_]\w*)\s*(?:;.*)?$")


def scan_sram_layout(root: Path) -> list[dict]:
    """Extract names and explicit bit owners, retaining aliases and subfields.

    Literal fields remain separate even when contained in a larger block.
    Same-address names are serialized as aliases, never silently overwritten.
    Symbol aliases are resolved after all definitions (including forward refs).
    This is metadata extraction, not proof that every declaration is allocated.
    """
    sram_file = root / "Core" / "sram.asm"
    if not sram_file.exists():
        return []
    variables: dict[str, SramVariable] = {}
    aliases: dict[str, tuple[str, str]] = {}
    bits = []
    for line in sram_file.read_text(encoding="utf-8").splitlines():
        comment = PURPOSE_COMMENT_RE.search(line)
        purpose = comment.group(1).strip() if comment else ""
        match = SRAM_VAR_RE.match(line)
        if match:
            name, address = match.groups()
            if name in variables:
                raise ManifestGenerationError(f"Duplicate SRAM definition: {name}")
            variables[name] = SramVariable(name, int(address, 16), purpose)
        elif match := SRAM_ALIAS_RE.match(line):
            aliases[match[1]] = (match[2], purpose)
        elif match := SRAM_BIT_RE.match(line):
            bits.append((match[1], int(match[2], 16), purpose))

    def resolve(name: str, trail: tuple[str, ...] = ()) -> Optional[SramVariable]:
        if name in variables:
            return variables[name]
        if name in trail:
            raise ManifestGenerationError(f"Cyclic SRAM alias: {' -> '.join((*trail, name))}")
        if name in aliases:
            return resolve(aliases[name][0], (*trail, name))
        return None

    for name, value, purpose in bits:
        owner_name = SRAM_BIT_OWNERS.get(name.split("_", 1)[0] + "_")
        if owner_name is None:
            continue
        owner = resolve(owner_name)
        if owner is None:
            raise ManifestGenerationError(f"Bit !{name} has missing SRAM owner {owner_name}")
        owner.bits.append({"name": f"!{name}", "value": f"0x{value:02X}", "purpose": purpose})

    by_address: dict[int, dict] = {}
    for var in variables.values():
        if var.address in by_address:
            entry = by_address[var.address]
            entry.setdefault("aliases", []).append({"name": var.name, "purpose": var.purpose})
            entry.setdefault("bits", []).extend(var.bits)
            continue
        entry = {"name": var.name, "address": f"0x{var.address:06X}"}
        if var.purpose:
            entry["purpose"] = var.purpose
        if var.bits:
            entry["bits"] = list(var.bits)
        by_address[var.address] = entry
    for name, (_, purpose) in aliases.items():
        var = resolve(name)
        if var is not None:
            by_address[var.address].setdefault("aliases", []).append({"name": name, "purpose": purpose})
    return [by_address[address] for address in sorted(by_address)]


# ---------------------------------------------------------------------------
# Protected region computation
# ---------------------------------------------------------------------------

def compute_protected_regions(hooks: list[HookEntry]) -> list[dict]:
    """Group hooks into contiguous protected address ranges."""
    if not hooks:
        return []

    # Estimate size of each hook (conservative: 4 bytes for JML/JSL, 1-8 for data/patch)
    SIZE_ESTIMATE = {
        "jsl": 4,
        "jml": 4,
        "jsr": 3,
        "jmp": 3,
        "data": 8,   # conservative
        "patch": 4,   # conservative
    }

    # Group in PC space so legacy low-half mirrors and bank crossings produce
    # canonical, increasing LoROM half-open ranges in manifest v3.
    sorted_hooks = sorted(hooks, key=lambda hook: _snes_to_pc(hook.address))
    regions = []
    current_start = _snes_to_pc(sorted_hooks[0].address)
    current_end = current_start + (
        sorted_hooks[0].protected_size
        or SIZE_ESTIMATE.get(sorted_hooks[0].kind, 4)
    )
    current_hooks = [sorted_hooks[0]]

    for hook in sorted_hooks[1:]:
        hook_start = _snes_to_pc(hook.address)
        hook_end = hook_start + (
            hook.protected_size or SIZE_ESTIMATE.get(hook.kind, 4)
        )

        # Merge if within 16 bytes of the previous region (likely related)
        if hook_start <= current_end + 16:
            current_end = max(current_end, hook_end)
            current_hooks.append(hook)
        else:
            # Emit previous region
            regions.append({
                "start": f"0x{_pc_to_snes(current_start):06X}",
                "end": f"0x{_pc_to_snes(current_end):06X}",
                "size": current_end - current_start,
                "hook_count": len(current_hooks),
                "module": current_hooks[0].module,
            })
            current_start = hook_start
            current_end = hook_end
            current_hooks = [hook]

    # Emit last region
    regions.append({
        "start": f"0x{_pc_to_snes(current_start):06X}",
        "end": f"0x{_pc_to_snes(current_end):06X}",
        "size": current_end - current_start,
        "hook_count": len(current_hooks),
        "module": current_hooks[0].module,
    })

    return regions


# ---------------------------------------------------------------------------
# Exact editor-managed ROM ranges
# ---------------------------------------------------------------------------

def _is_fastrom_tail_rom_address(address: int) -> bool:
    """Return True for 4 MiB LoROM FastROM tail banks $FE:$8000-$FF:$FFFF (PC 0x3F0000..0x3FFFFF)."""
    if not 0 <= address <= 0xFFFFFF:
        return False
    bank = (address >> 16) & 0xFF
    offset = address & 0xFFFF
    return bank in (0xFE, 0xFF) and offset >= 0x8000


def _canonical_lorom_address(address: int) -> int:
    """Return the canonical mapped LoROM mirror for a 24-bit address."""
    if not 0 <= address <= 0xFFFFFF:
        raise ManifestGenerationError(
            f"SNES address 0x{address:X} is outside 24-bit address space"
        )
    canonical = address & 0x7FFFFF
    bank = (canonical >> 16) & 0x7F
    if bank in (0x7E, 0x7F):
        raise ManifestGenerationError(
            f"SNES address 0x{address:06X} points to WRAM or its FastROM mirror"
        )
    if (canonical & 0xFFFF) < 0x8000:
        canonical |= 0x8000
    return canonical


def _snes_to_pc(address: int) -> int:
    """Convert a canonical LoROM address to an unheadered PC offset."""
    address = _canonical_lorom_address(address)
    return ((address & 0x7F0000) >> 1) | (address & 0x7FFF)


def _physical_org_address(address: int) -> int:
    """Map an Asar org to its physical LoROM bank/address.

    Asar sources may use FastROM mirrors such as $A0F000. Ownership must
    describe the underlying $20F000 bytes rather than claiming a second,
    whole mirror bank. WRAM orgs ($7E/$7F) remain RAM metadata and are not
    ROM-mapped. FastROM banks $FE:$8000-$FF:$FFFF map to the top 64 KiB of a
    4 MiB LoROM image (PC $3F0000-$3FFFFF) and cannot alias into $7E/$7F.
    """
    bank = (address >> 16) & 0xFF
    if bank in (0x7E, 0x7F) or _is_fastrom_tail_rom_address(address):
        return address
    return _canonical_lorom_address(address)


def _strict_lorom_to_pc(address: int, description: str) -> int:
    """Convert a ROM-sourced pointer only when it is valid mapped LoROM."""
    if not 0 <= address <= 0xFFFFFF:
        raise ManifestGenerationError(
            f"{description} 0x{address:X} is outside 24-bit address space"
        )
    bank = (address >> 16) & 0xFF
    offset = address & 0xFFFF
    if bank in (0x7E, 0x7F, 0xFE, 0xFF):
        raise ManifestGenerationError(
            f"{description} 0x{address:06X} points to WRAM or its FastROM mirror"
        )
    if offset < 0x8000:
        raise ManifestGenerationError(
            f"{description} 0x{address:06X} is not a high-half LoROM pointer"
        )
    pc_address = ((bank & 0x7F) << 15) | (offset & 0x7FFF)
    if pc_address >= CANONICAL_LOROM_ROM_END_PC:
        raise ManifestGenerationError(
            f"{description} 0x{address:06X} maps into the WRAM-backed "
            "LoROM PC window"
        )
    return pc_address


def _pc_to_snes(address: int) -> int:
    """Convert an unheadered PC offset to a canonical LoROM address."""
    if not 0 <= address < CANONICAL_LOROM_ROM_END_PC:
        raise ManifestGenerationError(
            f"PC address 0x{address:X} is outside canonical ROM-backed LoROM"
        )
    snes = (
        ((address << 1) & 0x7F0000)
        | (address & 0x7FFF)
        | 0x8000
    )
    if _snes_to_pc(snes) != address:
        raise ManifestGenerationError(
            f"PC address 0x{address:X} does not round-trip through LoROM"
        )
    return snes


def _require_rom_span(
    data: bytes,
    address: int,
    size: int,
    description: str,
) -> None:
    if address < 0 or size < 0 or address + size > len(data):
        raise ManifestGenerationError(
            f"{description} PC span [0x{address:X}, "
            f"0x{address + size:X}) exceeds dev ROM size 0x{len(data):X}"
        )


def _read_u16(data: bytes, address: int, description: str) -> int:
    _require_rom_span(data, address, 2, description)
    return data[address] | (data[address + 1] << 8)


def _read_u8(data: bytes, address: int, description: str) -> int:
    _require_rom_span(data, address, 1, description)
    return data[address]


def _read_u24(data: bytes, address: int, description: str) -> int:
    _require_rom_span(data, address, 3, description)
    return (
        data[address]
        | (data[address + 1] << 8)
        | (data[address + 2] << 16)
    )


def _editor_range(start_pc: int, end_pc: int) -> dict[str, str]:
    if start_pc >= end_pc:
        raise ManifestGenerationError(
            f"Invalid editor-managed PC range "
            f"[0x{start_pc:X}, 0x{end_pc:X})"
        )
    return {
        "start": f"0x{_pc_to_snes(start_pc):06X}",
        "end": f"0x{_pc_to_snes(end_pc):06X}",
    }


def _range_contains(outer: tuple[int, int], inner: tuple[int, int]) -> bool:
    return outer[0] <= inner[0] and inner[1] <= outer[1]


def _validate_regions(
    data: bytes,
    stream_name: str,
    data_regions: tuple[tuple[int, int], ...],
    allocation_regions: tuple[tuple[int, int], ...],
) -> None:
    if not data_regions or not allocation_regions:
        raise ManifestGenerationError(
            f"{stream_name} data/allocation regions must be non-empty"
        )

    sorted_data = sorted(data_regions)
    for index, (start, end) in enumerate(sorted_data):
        if start >= end:
            raise ManifestGenerationError(
                f"{stream_name} data region {index} is empty or reversed"
            )
        _require_rom_span(
            data, start, end - start, f"{stream_name} data region {index}"
        )
        _pc_to_snes(start)
        _pc_to_snes(end)
        if index and start < sorted_data[index - 1][1]:
            raise ManifestGenerationError(
                f"{stream_name} data regions overlap at PC 0x{start:X}"
            )

    sorted_allocations = sorted(allocation_regions)
    for index, allocation in enumerate(sorted_allocations):
        start, end = allocation
        if start >= end:
            raise ManifestGenerationError(
                f"{stream_name} allocation region {index} is empty or reversed"
            )
        if not any(_range_contains(region, allocation) for region in data_regions):
            raise ManifestGenerationError(
                f"{stream_name} allocation [0x{start:X}, 0x{end:X}) is not "
                "contained in a data region"
            )
        if index and start < sorted_allocations[index - 1][1]:
            raise ManifestGenerationError(
                f"{stream_name} allocation regions overlap at PC 0x{start:X}"
            )


def _pointer_pc_in_regions(
    pointer_pc: int, regions: tuple[tuple[int, int], ...]
) -> bool:
    return any(start <= pointer_pc < end for start, end in regions)


def _validate_disjoint_named_ranges(
    ranges: list[tuple[str, int, int]], description: str
) -> None:
    sorted_ranges = sorted(ranges, key=lambda item: (item[1], item[2]))
    for previous, current in zip(sorted_ranges, sorted_ranges[1:]):
        if current[1] < previous[2]:
            raise ManifestGenerationError(
                f"{description} overlap: {previous[0]} "
                f"[0x{previous[1]:X}, 0x{previous[2]:X}) conflicts with "
                f"{current[0]} [0x{current[1]:X}, 0x{current[2]:X})"
            )


def _base_rom_extended_sheet_pc_extents(dev_data: bytes) -> list[tuple[str, int, int]]:
    """Return (label, start_pc, end_pc) for live Bank $23 $DF..$FE base-ROM streams.

    Yaze's gfx_sheet_storage CollectOtherExtents() stops at kGfxSheetCount (223 / $DE),
    so any $DF..$FE base stream (such as World-2 Dragon Ship $FA/$FB/$FC) sitting inside
    graphics_sheet_regions.allocation_regions would be invisible to Yaze and clobbered
    on relocation.
    """
    if len(dev_data) < 0x120000:
        return []
    from sheet_table import decomp, pc as sheet_pc
    extents: list[tuple[str, int, int]] = []
    # 1. Check $00..$DE base-ROM sheets stored in Bank $5D (e.g. b68.1 Graveyard $4B/$50/$81),
    #    even before Bank $23 relocation tables are populated on the base ROM.
    for sid in range(0xDF):
        snes = (
            (dev_data[0x004F80 + sid] << 16)
            | (dev_data[0x00505F + sid] << 8)
            | dev_data[0x00513E + sid]
        )
        if ((snes >> 16) & 0x7F) != 0x5D or (snes & 0xFFFF) < 0x8000:
            continue
        start_pc = sheet_pc(snes)
        if start_pc >= len(dev_data):
            continue
        if 0x73 <= sid <= 0x7E:
            consumed = 0x600
        else:
            try:
                _, consumed = decomp(dev_data, snes)
            except (IndexError, ValueError):
                consumed = 1
        extents.append((f"base_rom_bank5d_sheet_${sid:02X}", start_pc, start_pc + max(1, consumed)))

    matches = 0
    for sid in range(0xDF):
        if (
            dev_data[0x11FD00 + sid] == dev_data[0x004F80 + sid]
            and dev_data[0x11FE00 + sid] == dev_data[0x00505F + sid]
            and dev_data[0x11FF00 + sid] == dev_data[0x00513E + sid]
        ):
            matches += 1
    if matches < 0xC0:
        return extents
    # 2. Check $DF..$FE extended base-ROM sheets (invisible to Yaze's kGfxSheetCount=223 scan).
    for sid in range(0xDF, 0xFF):
        snes = (
            (dev_data[0x11FD00 + sid] << 16)
            | (dev_data[0x11FE00 + sid] << 8)
            | dev_data[0x11FF00 + sid]
        )
        if snes in (0x000000, 0xFFFFFF) or (snes & 0xFFFF) < 0x8000:
            continue
        low23 = snes & 0x7FFFFF
        if 0x23FC00 <= low23 < 0x240000:
            continue
        start_pc = sheet_pc(snes)
        if start_pc >= len(dev_data):
            continue
        try:
            _, consumed = decomp(dev_data, snes)
        except (IndexError, ValueError):
            consumed = 1
        extents.append((f"base_rom_ext_sheet_${sid:02X}", start_pc, start_pc + max(1, consumed)))
    return extents


def _bank5d_relocation_holes(dev_data: bytes) -> list[dict[str, str]]:
    """Exclude validated legacy sheets already written into the editor's pools."""
    from lz2 import decompress
    regions = []
    live = _base_rom_extended_sheet_pc_extents(dev_data)
    for pool in YAZE_GFX_RELOCATION_BANK5D_REGIONS:
        start, end = (_snes_to_pc(int(pool[key], 16)) for key in ("start", "end"))
        occupied = {}
        for name, addr, stop in live:
            if addr >= end or stop <= start:
                continue
            if addr < start or not name.startswith("base_rom_bank5d_sheet_"):
                raise ManifestGenerationError(f"graphics_sheet_regions overlap: {name} enters relocation pool")
            sid = int(name.rsplit("$", 1)[1], 16)
            size = 0x400 if sid in (0x71, 0x72) or sid >= 0xDA else 0x600
            if 0x73 <= sid <= 0x7E:
                consumed = size
            else:
                try:
                    raw, consumed = decompress(dev_data[addr:end], max_output=size)
                    if len(raw) != size:
                        raise ValueError(f"expected {size} decoded bytes, got {len(raw)}")
                except ValueError as exc:
                    raise ManifestGenerationError(f"Invalid relocated {name}: {exc}") from exc
            stop = addr + consumed
            if stop > min(end, len(dev_data)):
                raise ManifestGenerationError(f"Relocated {name} exceeds its pool")
            occupied.setdefault((addr, stop), name)  # Exact aliases occupy one span.
        _validate_disjoint_named_ranges(
            [(name, addr, stop) for (addr, stop), name in occupied.items()],
            "Relocated graphics sheet spans",
        )
        cursor = start
        for addr, stop in sorted(occupied):
            if cursor < addr:
                regions.append(_editor_range(cursor, addr))
            cursor = stop
        if cursor < end:
            regions.append(_editor_range(cursor, end))
    return regions


def _validate_graphics_relocation_regions(
    manifest: dict,
    banks: list[dict],
    *,
    dev_data: Optional[bytes] = None,
    has_gfx_sheet_table: bool = False,
    has_dungeon_bg_sheets: bool = False,
) -> None:
    """Fail closed if Yaze graphics relocation overlaps ASM sheet storage or base $DF-$FE streams."""
    gfx_regions = manifest.get("graphics_sheet_regions")
    if not isinstance(gfx_regions, dict):
        return
    alloc_entries = gfx_regions.get("allocation_regions", [])
    alloc_ranges: list[tuple[str, int, int]] = []
    for idx, entry in enumerate(alloc_entries):
        start_snes = int(entry["start"], 16)
        end_snes = int(entry["end"], 16)
        start_pc = _snes_to_pc(start_snes)
        end_pc = _snes_to_pc(end_snes)
        if start_pc >= end_pc:
            raise ManifestGenerationError(
                f"graphics_sheet_regions.allocation_regions[{idx}] is empty or reversed: {entry}"
            )
        if dev_data is not None and end_pc > len(dev_data):
            raise ManifestGenerationError(
                f"graphics_sheet_regions.allocation_regions[{idx}] "
                f"[0x{start_pc:X}, 0x{end_pc:X}) exceeds dev ROM size 0x{len(dev_data):X}"
            )
        alloc_ranges.append((f"graphics_sheet_regions.allocation_regions[{idx}]", start_pc, end_pc))

    _validate_disjoint_named_ranges(alloc_ranges, "graphics_sheet_regions.allocation_regions")

    forbidden: list[tuple[str, int, int]] = []
    for bank in banks:
        if bank.get("ownership") in OWNED_BANK_TYPES:
            bnum = int(bank["bank"], 16)
            forbidden.append((f"owned_bank_0x{bnum:02X}", bnum * 0x8000, (bnum + 1) * 0x8000))
    for meta_key in ("source_sprite_sheets", "snowpeak_graphics"):
        meta = manifest.get(meta_key)
        if not isinstance(meta, dict):
            continue
        for rkey in ("owned_region", "global_region", "global_overflow_region", "global_spill_region", "window_region"):
            reg = meta.get(rkey)
            if isinstance(reg, dict) and "pc_start" in reg and "pc_end" in reg:
                forbidden.append((
                    f"{meta_key}.{rkey}",
                    int(reg["pc_start"], 16),
                    int(reg["pc_end"], 16),
                ))
    if has_gfx_sheet_table:
        forbidden.append(("Core/gfx_sheet_table.asm_tables", 0x11FC00, 0x120000))
        forbidden.append(("base_rom_bank5d_graveyard_sheets", 0x2EC000, 0x2EE000))
        forbidden.append(("OOSG_window_tables", 0x2EFC00, 0x2F0000))
    if has_dungeon_bg_sheets:
        forbidden.append(("dungeon_bg_sheets", 0x2E8000, 0x2EA000))
    for stream_name, stream_spec in manifest.get("dungeon_stream_regions", {}).items():
        if not isinstance(stream_spec, dict):
            continue
        for idx, reg in enumerate(stream_spec.get("data_regions", [])):
            forbidden.append((
                f"dungeon_stream_regions.{stream_name}.data_regions[{idx}]",
                _snes_to_pc(int(reg["start"], 16)),
                _snes_to_pc(int(reg["end"], 16)),
            ))
    if dev_data is not None:
        forbidden.extend(_base_rom_extended_sheet_pc_extents(dev_data))

    for alloc_name, a_start, a_end in alloc_ranges:
        for f_name, f_start, f_end in forbidden:
            if a_start < f_end and f_start < a_end:
                raise ManifestGenerationError(
                    f"graphics_sheet_regions overlap: {alloc_name} "
                    f"[0x{a_start:X}, 0x{a_end:X}) conflicts with {f_name} "
                    f"[0x{f_start:X}, 0x{f_end:X})"
                )


def _dungeon_stream_parse_limit(
    pointer_pc: int,
    regions: tuple[tuple[int, int], ...],
) -> int:
    containing_end = next(
        (end for start, end in regions if start <= pointer_pc < end),
        None,
    )
    if containing_end is None:
        raise ManifestGenerationError(
            f"dungeon stream pointer PC 0x{pointer_pc:X} is outside its "
            "declared data regions"
        )
    bank_end = ((pointer_pc // 0x8000) + 1) * 0x8000
    return min(containing_end, bank_end)


def _find_dungeon_stream_end(
    data: bytes,
    stream_name: str,
    room_id: int,
    start_pc: int,
    limit_pc: int,
) -> int:
    """Return a format-valid stream's exclusive logical end."""

    def require(size: int, description: str) -> None:
        if size < 0 or cursor + size > limit_pc:
            raise ManifestGenerationError(
                f"{stream_name} stream for room 0x{room_id:03X} {description} "
                f"before parse limit PC 0x{limit_pc:X}"
            )
        _require_rom_span(data, cursor, size, description)

    cursor = start_pc
    if stream_name == "objects":
        require(2, "is missing its two-byte header")
        cursor += 2
        for list_id in range(2):
            while True:
                require(2, f"list {list_id} has no 0xFFFF terminator")
                if data[cursor : cursor + 2] == b"\xFF\xFF":
                    cursor += 2
                    break
                require(3, f"list {list_id} has a truncated record")
                cursor += 3

        in_doors = False
        while True:
            require(
                2,
                (
                    "door list has no 0xFFFF terminator"
                    if in_doors
                    else "list 2 has no door marker or terminator"
                ),
            )
            marker = data[cursor : cursor + 2]
            if marker == b"\xFF\xFF":
                return cursor + 2
            if not in_doors and marker == b"\xF0\xFF":
                cursor += 2
                in_doors = True
                continue
            if in_doors:
                cursor += 2
            else:
                require(3, "list 2 has a truncated record")
                cursor += 3

    if stream_name == "sprites":
        require(1, "is missing its sort byte")
        cursor += 1
        while True:
            require(1, "has no 0xFF terminator")
            if data[cursor] == 0xFF:
                return cursor + 1
            require(3, "has a truncated record")
            cursor += 3

    if stream_name == "pot_items":
        while True:
            require(2, "has no 0xFFFF terminator")
            if data[cursor : cursor + 2] == b"\xFF\xFF":
                return cursor + 2
            require(3, "has a truncated record")
            cursor += 3

    raise ManifestGenerationError(f"unsupported dungeon stream {stream_name}")


def _read_pot_item_bank(data: bytes) -> int:
    """Return the pot-data bank the ROM's own loader selects.

    Fail closed on an unrecognised loader or bank: a wrong guess would make
    every writer place pot data where the game does not read it.
    """
    _require_rom_span(data, POT_BANK_LOADER_PC, 3, "pot-item bank loader")
    loader = bytes(data[POT_BANK_LOADER_PC : POT_BANK_LOADER_PC + 3])
    if loader[0] != 0xA9 or loader[2] != 0x00:
        raise ManifestGenerationError(
            "pot-item bank loader at PC "
            f"0x{POT_BANK_LOADER_PC:X} is {loader.hex().upper()}, expected "
            "LDA.w #$00bb (A9 bb 00)"
        )
    bank = loader[1]
    if bank not in POT_DATA_REGIONS_BY_BANK:
        supported = ", ".join(
            f"${known:02X}" for known in sorted(POT_DATA_REGIONS_BY_BANK)
        )
        raise ManifestGenerationError(
            f"pot-item bank operand at PC 0x{POT_BANK_OPERAND_PC:X} is "
            f"${bank:02X}; supported pot-data banks are {supported}"
        )
    return bank


def _derive_dungeon_stream_regions(data: bytes) -> dict:
    object_table_snes = _read_u24(
        data,
        OBJECT_TABLE_POINTER_OPERAND_PC,
        "object pointer-table operand",
    )
    object_table_pc = _strict_lorom_to_pc(
        object_table_snes, "Object pointer-table operand"
    )
    object_table_size = OBJECT_ROOM_COUNT * 3
    _require_rom_span(data, object_table_pc, object_table_size, "object pointer table")
    _validate_regions(
        data,
        "objects",
        OBJECT_DATA_REGIONS_PC,
        OBJECT_ALLOCATION_REGIONS_PC,
    )
    for room_id in range(OBJECT_ROOM_COUNT):
        object_pointer = _read_u24(
            data,
            object_table_pc + room_id * 3,
            f"object pointer for room 0x{room_id:03X}",
        )
        object_data_pc = _strict_lorom_to_pc(
            object_pointer, f"Object pointer for room 0x{room_id:03X}"
        )
        if not _pointer_pc_in_regions(object_data_pc, OBJECT_DATA_REGIONS_PC):
            raise ManifestGenerationError(
                f"object pointer for room 0x{room_id:03X} resolves to PC "
                f"0x{object_data_pc:X}, outside declared object data regions"
            )
        _find_dungeon_stream_end(
            data,
            "objects",
            room_id,
            object_data_pc,
            _dungeon_stream_parse_limit(
                object_data_pc, OBJECT_DATA_REGIONS_PC
            ),
        )

    sprite_table_low = _read_u16(
        data,
        SPRITE_TABLE_POINTER_OPERAND_PC,
        "sprite pointer-table operand",
    )
    sprite_table_snes = 0x090000 | sprite_table_low
    sprite_table_pc = _strict_lorom_to_pc(
        sprite_table_snes, "Sprite pointer-table operand"
    )
    sprite_table_size = DUNGEON_ROOM_COUNT * 2
    _require_rom_span(data, sprite_table_pc, sprite_table_size, "sprite pointer table")
    sprite_pointers_pc: list[int] = []
    for room_id in range(DUNGEON_ROOM_COUNT):
        pointer_low = _read_u16(
            data,
            sprite_table_pc + room_id * 2,
            f"sprite pointer for room 0x{room_id:03X}",
        )
        sprite_pointers_pc.append(
            _strict_lorom_to_pc(
                0x090000 | pointer_low,
                f"Sprite pointer for room 0x{room_id:03X}",
            )
        )
    sprite_data_start_pc = sprite_table_pc + sprite_table_size
    minimum_sprite_pointer_pc = min(sprite_pointers_pc)
    if minimum_sprite_pointer_pc < sprite_data_start_pc:
        raise ManifestGenerationError(
            f"minimum sprite pointer PC 0x{minimum_sprite_pointer_pc:X} "
            f"precedes pointer-table end PC 0x{sprite_data_start_pc:X}"
        )
    sprite_regions = ((sprite_data_start_pc, SPRITE_DATA_END_PC),)
    _validate_regions(data, "sprites", sprite_regions, sprite_regions)
    for room_id, pointer_pc in enumerate(sprite_pointers_pc):
        if not _pointer_pc_in_regions(pointer_pc, sprite_regions):
            raise ManifestGenerationError(
                f"sprite pointer for room 0x{room_id:03X} resolves to PC "
                f"0x{pointer_pc:X}, outside sprite data region"
            )
        _find_dungeon_stream_end(
            data,
            "sprites",
            room_id,
            pointer_pc,
            _dungeon_stream_parse_limit(pointer_pc, sprite_regions),
        )

    pot_bank = _read_pot_item_bank(data)
    try:
        pot_count = min(RoomLayout.read(data).count, V2_BASE)
    except ValueError as exc:
        raise ManifestGenerationError(str(exc)) from exc
    if pot_count not in (DUNGEON_ROOM_COUNT, V2_BASE):
        raise ManifestGenerationError(f"Unsupported pot-item table capacity: {pot_count}")
    if pot_count > DUNGEON_ROOM_COUNT and pot_bank == POT_VANILLA_BANK:
        raise ManifestGenerationError("Expanded pot-item pointer table overlaps bank $01 pot data")
    pot_table_size = pot_count * 2
    _require_rom_span(
        data, POT_POINTER_TABLE_PC, pot_table_size, "pot-item pointer table"
    )
    pot_pointers_pc: list[int] = []
    for room_id in range(pot_count):
        pointer_low = _read_u16(
            data,
            POT_POINTER_TABLE_PC + room_id * 2,
            f"pot-item pointer for room 0x{room_id:03X}",
        )
        if pointer_low < 0x8000:
            raise ManifestGenerationError(
                f"pot-item pointer for room 0x{room_id:03X} is unmapped "
                f"bank-${pot_bank:02X} value 0x{pointer_low:04X}"
            )
        pot_pointers_pc.append(
            _strict_lorom_to_pc(
                (pot_bank << 16) | pointer_low,
                f"Pot-item pointer for room 0x{room_id:03X}",
            )
        )
    pot_regions = (POT_DATA_REGIONS_BY_BANK[pot_bank],)
    pot_allocation_regions = (POT_ALLOCATION_REGIONS_BY_BANK[pot_bank],)
    pot_reserved_ranges: list[tuple[str, int, int]] = []
    if pot_bank == POT_EXPANDED_BANK:
        _require_rom_span(
            data, POT_EXPANDED_PAD_SENTINEL_PC, 2, "pot-item pad sentinel"
        )
        sentinel = bytes(
            data[POT_EXPANDED_PAD_SENTINEL_PC : POT_EXPANDED_PAD_SENTINEL_PC + 2]
        )
        if sentinel != b"\xff\xff":
            raise ManifestGenerationError(
                "pot-item pad sentinel at PC "
                f"0x{POT_EXPANDED_PAD_SENTINEL_PC:X} is {sentinel.hex().upper()}, "
                "expected FFFF"
            )
        if pot_count == V2_BASE:
            pot_regions = ((POT_EXPANDED_DATA_START_PC, POT_EXPANDED_PAD_SENTINEL_PC + 2),)
        else:
            sentinel_word = 0x8000 + (POT_EXPANDED_PAD_SENTINEL_PC & 0x7FFF)
            for slot in range(POT_PAD_WORD_COUNT):
                pad_word = _read_u16(
                    data, POT_PAD_WORDS_PC + slot * 2, f"pot-item pad word {slot}"
                )
                if pad_word != sentinel_word:
                    raise ManifestGenerationError(
                        f"pot-item pad word {slot} at PC "
                        f"0x{POT_PAD_WORDS_PC + slot * 2:X} is 0x{pad_word:04X}, "
                        f"expected 0x{sentinel_word:04X}"
                    )
            pot_reserved_ranges.append(
                (
                    "pot_items.pad_sentinel",
                    POT_EXPANDED_PAD_SENTINEL_PC,
                    POT_EXPANDED_PAD_SENTINEL_PC + 2,
                )
            )
    _validate_regions(data, "pot_items", pot_regions, pot_allocation_regions)
    for room_id, pointer_pc in enumerate(pot_pointers_pc):
        if not _pointer_pc_in_regions(pointer_pc, pot_regions):
            raise ManifestGenerationError(
                f"pot-item pointer for room 0x{room_id:03X} resolves to PC "
                f"0x{pointer_pc:X}, outside pot-item data region"
            )
        if pointer_pc != POT_EXPANDED_PAD_SENTINEL_PC and not _pointer_pc_in_regions(
            pointer_pc, pot_allocation_regions
        ):
            raise ManifestGenerationError(
                f"pot-item pointer for room 0x{room_id:03X} resolves to PC "
                f"0x{pointer_pc:X}, outside pot-item allocation region "
                "(reserved Bank $5C OW GFX window)"
            )
        _find_dungeon_stream_end(
            data,
            "pot_items",
            room_id,
            pointer_pc,
            (POT_EXPANDED_PAD_SENTINEL_PC + 2
             if pointer_pc == POT_EXPANDED_PAD_SENTINEL_PC
             else _dungeon_stream_parse_limit(pointer_pc, pot_allocation_regions)),
        )

    stream_data_regions = {
        "objects": OBJECT_DATA_REGIONS_PC,
        "sprites": sprite_regions,
        "pot_items": pot_regions,
    }
    pointer_tables = {
        "objects": (object_table_pc, object_table_pc + object_table_size),
        "sprites": (sprite_table_pc, sprite_table_pc + sprite_table_size),
        "pot_items": (
            POT_POINTER_TABLE_PC,
            POT_POINTER_TABLE_PC + pot_table_size,
        ),
    }
    occupied_ranges = [
        (f"{name}.pointer_table", start, end)
        for name, (start, end) in pointer_tables.items()
    ]
    occupied_ranges.extend(
        (f"{name}.data_regions[{index}]", start, end)
        for name, ranges in stream_data_regions.items()
        for index, (start, end) in enumerate(ranges)
    )
    occupied_ranges.extend(
        (
            (
                "objects.pointer_source",
                OBJECT_TABLE_POINTER_OPERAND_PC,
                OBJECT_TABLE_POINTER_OPERAND_PC + 3,
            ),
            (
                "sprites.pointer_source",
                SPRITE_TABLE_POINTER_OPERAND_PC,
                SPRITE_TABLE_POINTER_OPERAND_PC + 2,
            ),
            (
                "pot_items.pointer_source",
                POT_BANK_LOADER_PC,
                POT_BANK_LOADER_PC + 3,
            ),
            (
                "objects.door_pointer_table",
                0xF83C0,
                0xF83C0 + OBJECT_ROOM_COUNT * 3,
            ),
        )
    )
    occupied_ranges.extend(pot_reserved_ranges)
    _validate_disjoint_named_ranges(
        occupied_ranges, "dungeon stream pointer/data ranges"
    )
    _validate_disjoint_named_ranges(
        [
            *[
                (f"objects.allocation_regions[{index}]", start, end)
                for index, (start, end) in enumerate(OBJECT_ALLOCATION_REGIONS_PC)
            ],
            ("sprites.allocation_regions[0]", *sprite_regions[0]),
            ("pot_items.allocation_regions[0]", *pot_allocation_regions[0]),
        ],
        "dungeon stream allocation ranges",
    )

    return {
        "objects": {
            "pointer_table": f"0x{_pc_to_snes(object_table_pc):06X}",
            "pointer_count": OBJECT_ROOM_COUNT,
            "pointer_encoding": "long24",
            "strategy": "copy_on_write",
            "data_regions": [
                _editor_range(start, end) for start, end in OBJECT_DATA_REGIONS_PC
            ],
            "allocation_regions": [
                _editor_range(start, end) for start, end in OBJECT_ALLOCATION_REGIONS_PC
            ],
        },
        "sprites": {
            "pointer_table": f"0x{_pc_to_snes(sprite_table_pc):06X}",
            "pointer_count": DUNGEON_ROOM_COUNT,
            "pointer_encoding": "bank16",
            "pointer_bank": "0x09",
            "strategy": "copy_on_write",
            "data_regions": [
                _editor_range(start, end) for start, end in sprite_regions
            ],
            "allocation_regions": [
                _editor_range(start, end) for start, end in sprite_regions
            ],
        },
        "pot_items": {
            "pointer_table": f"0x{_pc_to_snes(POT_POINTER_TABLE_PC):06X}",
            "pointer_count": pot_count,
            "pointer_encoding": "bank16",
            "pointer_bank": f"0x{pot_bank:02X}",
            "strategy": "repack_all",
            "data_regions": [_editor_range(start, end) for start, end in pot_regions],
            "allocation_regions": [
                _editor_range(start, end) for start, end in pot_allocation_regions
            ],
        },
    }


def derive_dungeon_stream_regions(dev_rom_path: Path) -> dict:
    """Derive guarded object, sprite, and pot-item layouts from a dev ROM."""
    try:
        data = dev_rom_path.read_bytes()
    except OSError as exc:
        raise ManifestGenerationError(
            f"Unable to read dev ROM {dev_rom_path}: {exc}"
        ) from exc
    return _derive_dungeon_stream_regions(data)


def _find_custom_collision_stream_end(data: bytes, room_id: int, start_pc: int) -> int:
    """Return the exclusive end of one validated custom-collision stream."""

    def require_stream_span(cursor: int, size: int, label: str) -> None:
        if (
            cursor < CUSTOM_COLLISION_DATA_START_PC
            or size < 0
            or cursor + size > CUSTOM_COLLISION_DATA_END_PC
        ):
            raise ManifestGenerationError(
                f"{label} for room 0x{room_id:03X} crosses reserved "
                f"WaterFill data at PC 0x{CUSTOM_COLLISION_DATA_END_PC:X}"
            )
        _require_rom_span(data, cursor, size, label)

    cursor = start_pc
    single_tile_mode = False
    while cursor < CUSTOM_COLLISION_DATA_END_PC:
        require_stream_span(cursor, 2, "custom collision stream word")
        word = _read_u16(
            data,
            cursor,
            f"custom collision stream for room 0x{room_id:03X}",
        )
        cursor += 2
        if word == 0xFFFF:
            return cursor
        if word == 0xF0F0:
            single_tile_mode = True
            continue
        if single_tile_mode:
            if word >= CUSTOM_COLLISION_MAP_TILES:
                raise ManifestGenerationError(
                    f"custom collision single-tile offset 0x{word:04X} for "
                    f"room 0x{room_id:03X} is outside the 64x64 map"
                )
            require_stream_span(cursor, 1, "custom collision tile")
            cursor += 1
            continue

        require_stream_span(cursor, 2, "custom collision rectangle dimensions")
        width = _read_u8(
            data,
            cursor,
            f"custom collision width for room 0x{room_id:03X}",
        )
        height = _read_u8(
            data,
            cursor + 1,
            f"custom collision height for room 0x{room_id:03X}",
        )
        cursor += 2
        if width == 0 or height == 0:
            raise ManifestGenerationError(
                f"custom collision rectangle for room 0x{room_id:03X} has "
                f"zero dimension {width}x{height}"
            )
        row, column = divmod(word, CUSTOM_COLLISION_MAP_WIDTH)
        if (
            word >= CUSTOM_COLLISION_MAP_TILES
            or column + width > CUSTOM_COLLISION_MAP_WIDTH
            or row + height > CUSTOM_COLLISION_MAP_HEIGHT
        ):
            raise ManifestGenerationError(
                f"custom collision rectangle for room 0x{room_id:03X} at "
                f"offset 0x{word:04X} with size {width}x{height} exceeds "
                "the 64x64 map"
            )
        payload_size = width * height
        require_stream_span(cursor, payload_size, "custom collision rectangle")
        cursor += payload_size

    raise ManifestGenerationError(
        f"custom collision stream for room 0x{room_id:03X} is unterminated "
        f"before reserved WaterFill data at PC 0x{CUSTOM_COLLISION_DATA_END_PC:X}"
    )


# Directory ID 412 is yaze-owned native-overworld authoring metadata. The ASM
# resource code ends at $4DD000 and the next org is $4DF000, so only this exact
# extent is editable; the rest of bank $4D stays ASM-owned.
NATIVE_AUTHORING_METADATA_ID = 412
NATIVE_AUTHORING_METADATA_SNES = 0x4DD000
NATIVE_AUTHORING_METADATA_ROWS = 256
NATIVE_AUTHORING_METADATA_PC = 0x26D000
NATIVE_AUTHORING_METADATA_END_PC = 0x26F000


# In asar builds a hook has no recorded end. These two hooks precede table 412
# in the same LoROM bank, and each has an assembler-enforced end at or below the
# table start. Each entry: (source, physical address) -> (maximum end, required
# assert lines). Anything else in the bank keeps the ordinary refusal.
BOUNDED_HOOKS_BEFORE_NATIVE_AUTHORING_METADATA = {
    ("Overworld/special_overworld_resident.asm", 0x4DC100): (
        0x4DC200,
        (
            r"assert\s+!LYRA_STRIPE_STASH_CODE_END\s*==\s*\$4DC200\b",
            r"assert\s+pc\(\)\s*<=\s*!LYRA_STRIPE_STASH_CODE_END\b",
        ),
    ),
    ("Overworld/special_overworld_resident.asm", 0x4DC200): (
        0x4DC800,
        (
            r"assert\s+!LYRA_CURRENT_RESIDENT_CODE_END-!LYRA_CURRENT_RESIDENT_CODE_BASE\s*<=\s*\$0600\b",
            r"assert\s+pc\(\)\s*<=\s*!LYRA_CURRENT_RESIDENT_CODE_END\b",
        ),
    ),
    ("Overworld/special_overworld_graphics.asm", 0x4DC800): (
        0x4DD000,
        (
            r"assert\s+!SPECIAL_OVERWORLD_RESOURCE_CODE_END\s*==\s*\$4DD000\b",
            r"assert\s+pc\(\)\s*<=\s*!SPECIAL_OVERWORLD_RESOURCE_CODE_END\b",
        ),
    ),
}


# Overworld/aux_palette_extension.asm (!ENABLE_OW_AUX_EXTENSION) reads its
# Main ($45F400-$45F85F), Aux ($45F900-$45FE3F), Anim ($45FE40-$45FF1F) and
# PalSet ($45FF20-$45FFFF) records from the input ROM and assembles nothing at
# or above $45F400 ("The input ROM owns the tables; rebuilding must never
# overwrite edited colors"). Yaze writes these colors, so exactly these PC
# extents are editor-managed; $45F860-$45F8FF and the code below stay ASM-owned.
OW_PALETTE_TABLE_RANGES = (
    ("ow_palette_main_records", 0x22F400, 0x22F860),
    ("ow_palette_aux_anim_palset_records", 0x22F900, 0x230000),
)


# Every assembled emitter in bank $45 ends at or below $45F400 by an
# assembler-enforced assert. Each entry: (source, physical address) ->
# (maximum end, required assert lines). Anything else in the bank keeps the
# ordinary refusal.
BOUNDED_HOOKS_BEFORE_OW_PALETTE_TABLES = {
    ("Dungeons/Data/kits/kits.asm", 0x458000): (
        0x45B100, (r"assert\s+pc\(\)\s*<=\s*\$45B100\b",),
    ),
    ("Dungeons/Data/mc_kits/d8_spire_marble/d8_spire_door_patterns.asm", 0x45B100): (
        0x45B700, (r"assert\s+pc\(\)\s*<=\s*\$45B700\b",),
    ),
    ("Dungeons/Data/mc_kits/hos_timber_a/hos_timber_a_door_patterns.asm", 0x45B700): (
        0x45BE00, (r"assert\s+pc\(\)\s*<=\s*\$45BE00\b",),
    ),
    ("Dungeons/Data/mc_kits/glacia_estate_first_floor/upper_estate_patterns.asm", 0x45BE00): (
        0x45C000, (r"assert\s+pc\(\)\s*<=\s*\$45C000\b",),
    ),
    ("Dungeons/abyss_gbc_interiors.asm", 0x45C000): (
        0x45F000, (r"assert\s+pc\(\)\s*<=\s*\$45F000\b",),
    ),
    ("Overworld/aux_palette_extension.asm", 0x45F000): (
        0x45F400, (r"assert\s+pc\(\)\s*<=\s*\$45F400\b",),
    ),
}


def _bounded_before_ow_palette_tables(
    root: Path,
    hook: HookEntry,
    physical: int,
    region_start: int,
    region_end: int,
) -> bool:
    """Return True only for a named bank-$45 hook proven below $45F400."""
    if (region_start, region_end) not in {
        (start, end) for _, start, end in OW_PALETTE_TABLE_RANGES
    }:
        return False
    return _bounded_by_named_asserts(
        root, hook, physical, region_start, BOUNDED_HOOKS_BEFORE_OW_PALETTE_TABLES
    )


def _bounded_before_native_authoring_metadata(
    root: Path,
    hook: HookEntry,
    physical: int,
    region_start: int,
    region_end: int,
) -> bool:
    """Return True only for a named hook whose end is proven below table 412."""
    if (region_start, region_end) != (
        NATIVE_AUTHORING_METADATA_PC,
        NATIVE_AUTHORING_METADATA_END_PC,
    ):
        return False
    return _bounded_by_named_asserts(
        root, hook, physical, region_start,
        BOUNDED_HOOKS_BEFORE_NATIVE_AUTHORING_METADATA,
    )


def _bounded_by_named_asserts(
    root: Path,
    hook: HookEntry,
    physical: int,
    region_start: int,
    bounds: dict,
) -> bool:
    """Admit a listed hook whose declared end and source asserts stay below region_start."""
    source = hook.source.rpartition(":")[0]
    bound = bounds.get((source, physical))
    if bound is None:
        return False
    maximum_end, required_asserts = bound
    if _strict_lorom_to_pc(maximum_end, f"Bounded hook {source}") > region_start:
        raise ManifestGenerationError(
            f"bounded hook {source} at 0x{physical:06X} declares end "
            f"0x{maximum_end:06X} past editor range start"
        )
    try:
        lines = (root / source).read_text(errors="replace").splitlines()
    except OSError as exc:
        raise ManifestGenerationError(
            f"bounded hook {source} source is unreadable: {exc}"
        ) from exc
    for pattern in required_asserts:
        if not any(re.match(pattern, line.strip()) for line in lines):
            raise ManifestGenerationError(
                f"bounded hook {source} at 0x{physical:06X} lost its bounding "
                f"assert matching {pattern}"
            )
    return True


def _bounded_before_oost(root, hook, physical, start, end, defines):
    """Verify the terminal assembly bound on a known lower-half emitter."""
    source, _, line = hook.source.rpartition(":")
    bounds = {
        ("Sprites/NPCs/goron_villager_cast.asm", 0x648000): 0x649300,
        ("Dungeons/Data/kits/kits.asm", 0x649300): 0x649900,
        ("Dungeons/Data/kits/kits.asm", 0x649900): 0x64A000,
        ("Dungeons/Data/kits/kits.asm", 0x64A000): 0x64C000,
        ("Sprites/NPCs/sea_zora_cast.asm", 0x678000): 0x679610,
        ("Sprites/NPCs/sky_wind_tribe.asm", 0x679610): 0x67A000,
        ("Sprites/NPCs/sky_loomi.asm", 0x67A000): 0x67AC00,
        ("Sprites/NPCs/running_man_4bpp.asm", 0x67AC00): 0x67B800,
        ("Overworld/courage_island_gate.asm", 0x67B800): 0x67C000,
    }
    limit = bounds.get((source, physical))
    if limit is None or start not in (0x324000, 0x33C000) or end != start + 0x4000:
        return False
    if physical >> 16 != _pc_to_snes(start) >> 16 or _snes_to_pc(limit) > start:
        return False
    last = ""
    for index, text, _ in _iter_active_lines((root / source).read_text().splitlines(), defines or {}):
        if index < int(line):
            continue
        code = text.partition(";")[0].strip()
        if code == "pullpc" or re.match(r"org\s+", code):
            break
        # The generated kit checks the next sheet ID before its next org.
        if re.fullmatch(r'assert \$[0-9A-F]{2} < !GfxSheet_Rows, "[^"]*"', code):
            continue
        if code:
            last = code
    return bool(re.fullmatch(rf'assert pc\(\) <= \${limit:06X}(?:, "[^"]*")?', last))


def _bounded_before_native_page_tile16(root, hook, physical, start, end, defines):
    """Admit only the existing semantic code's enforced bound before table413."""
    source = hook.source.rpartition(":")[0]
    semantic_source = "Overworld/special_overworld_semantic.asm"
    attribute_source = ".cache/special_overworld_native_data.asm"
    if not defines or source not in (semantic_source, attribute_source):
        return False
    names = ("ENABLED", "REVISION", "CODE_BASE", "CODE_END", "ROWS", "COUNT")
    values = [defines.get("SPECIAL_OVERWORLD_SEMANTIC_" + name) for name in names]
    if any(type(value) is not int for value in values):
        return False
    enabled, revision, base, limit, rows, count = values
    if enabled != 1 or revision != 5 or count <= 0:
        return False
    base_pc = _strict_lorom_to_pc(base, "Semantic code start")
    # An exclusive end may be the following bank's $0000: map its last
    # actual byte, then advance in PC space. FastROM aliases share ownership.
    limit_pc = _strict_lorom_to_pc(limit - 1, "Semantic code last byte") + 1
    rows_pc = _strict_lorom_to_pc(rows, "Semantic rows")
    hook_pc = _strict_lorom_to_pc(physical, "Semantic hook")
    if (not base_pc < limit_pc <= rows_pc
            or base >> 16 != (limit - 1) >> 16
            or base_pc // 0x8000 != (limit_pc - 1) // 0x8000
            or (rows & 0xFFFF) + count * 12 > 0x10000
            or rows_pc != start or not start < end
            or start + count * 12 != end):
        return False
    if source == attribute_source:
        # This generated tail supports literal bytes only. Count actual bytes;
        # a claimed end assertion alone cannot authorize an unknown span.
        table = defines.get("SPECIAL_OVERWORLD_SOURCE_ATTRIBUTES_TABLE_BASE")
        if (defines.get("SPECIAL_OVERWORLD_SOURCE_ATTRIBUTES_ENABLED") != 1
                or type(table) is not int or table != 0x518300
                or physical != table or not base <= table < table + 513 <= limit):
            return False
        lines = (root / source).read_text().splitlines()
        active = [line.split(';', 1)[0].strip() for line in lines]
        try:
            line_number = int(hook.source.rpartition(':')[2]) - 1
        except ValueError:
            return False
        if (line_number < 1 or line_number >= len(active)
                or active[line_number - 1] != 'pushpc'
                or active[line_number] != 'org $518300'):
            return False
        tail = [line for line in active[line_number + 1:] if line]
        if tail[-3:] != ['assert pc() == $518501',
                         'assert pc() == Lyra_SourceTileTypes90_End', 'pullpc']:
            return False
        data_lines = tail[:-3]
        if not data_lines or any(not re.fullmatch(
                r'db\s+\$[0-9A-F]{2}(?:,\$[0-9A-F]{2})*', line)
                for line in data_lines):
            return False
        return sum(line.count('$') for line in data_lines) == 513
    if hook_pc != base_pc:
        return False
    lines = (root / source).read_text().splitlines()
    active = [line.strip() for _, line, _ in _iter_active_lines(lines, defines)]
    if not any(re.match(r"assert\s+pc\(\)\s*<=\s*!SPECIAL_OVERWORLD_SEMANTIC_CODE_END\b", line)
               for line in active):
        raise ManifestGenerationError("Semantic code lost its active bounding assert before table 413")
    return True


def _native_editor_ranges(
    dev_rom_path: Path, *, experimental_page_tile16: bool = False,
) -> list[tuple[str, int, int]]:
    """Authenticate native storage and return its existing editor-owned extents."""
    build_scripts = str(Path(__file__).resolve().parents[1] / "Build")
    if build_scripts not in sys.path:
        sys.path.insert(0, build_scripts)
    import lyra_native_loaders

    try:
        directory = lyra_native_loaders.read_native_directory(
            dev_rom_path.read_bytes(), experimental_page_tile16=experimental_page_tile16
        )
    except ValueError as exc:
        raise ManifestGenerationError(
            f"Invalid native overworld directory in {dev_rom_path}: {exc}"
        ) from exc
    if directory is None:
        return []
    ranges = []
    entry = directory[2].get(NATIVE_AUTHORING_METADATA_ID)
    if entry is not None:
        if entry != (NATIVE_AUTHORING_METADATA_SNES, NATIVE_AUTHORING_METADATA_ROWS):
            raise ManifestGenerationError(
                f"Native authoring metadata table 412 moved: address "
                f"0x{entry[0]:06X}, {entry[1]} rows"
            )
        ranges.append(("native_overworld_authoring_metadata",
                       NATIVE_AUTHORING_METADATA_PC, NATIVE_AUTHORING_METADATA_END_PC))
    entry = directory[2].get(413)
    if entry is not None:
        # The admitted directory reader already checks revision5, count, bank
        # extent, CRC, overlap and sorted page/local-ID rows using its codec.
        width = lyra_native_loaders.entry_spec(413, directory[0], 5)[2]
        start = lyra_native_loaders.pc(entry[0])
        ranges.append(("native_overworld_page_tile16", start, start + entry[1] * width))
    return ranges


def _oost_editor_ranges(data: bytes) -> list[tuple[str, int, int]]:
    """Grant the split tables only for the project's supported OOST v1 layouts."""
    header = data[0x7FF10:0x7FF30]
    if header[:4] != b"OOST":
        return []
    # Every byte, including pointers, must match Overworld/abyss_tile16_bank.asm
    # before granting editor ownership of the split 16 KiB Tile16 half-banks.
    expected_w1_inactive = bytes.fromhex(
        "4f4f5354 0100 0400 0010 0300 00803d00 00c06400 00803d00 00c06700 00000000")
    expected_w1_active = bytes.fromhex(
        "4f4f5354 0100 0500 0010 0300 00803d00 00c06400 00803d00 00c06700 00000000")
    expected_w1_w2_active = bytes.fromhex(
        "4f4f5354 0100 0f00 0010 0300 00803d00 00c06400 00c02100 00c06700 00c02400")
    if header == expected_w1_inactive:
        return []
    if header == expected_w1_active:
        regions = [("oost_world1_lo", 0x324000, 0x328000),
                   ("oost_world1_hi", 0x33C000, 0x340000)]
    elif header == expected_w1_w2_active:
        regions = [("oost_world1_lo", 0x324000, 0x328000),
                   ("oost_world1_hi", 0x33C000, 0x340000),
                   ("oost_world2_lo", 0x10C000, 0x110000),
                   ("oost_world2_hi", 0x124000, 0x128000)]
    else:
        raise ManifestGenerationError("Unsupported OOST Tile16 layout")
    for name, start, end in regions:
        _require_rom_span(data, start, end - start, name)
    return regions


def derive_editor_managed_regions(
    dev_rom_path: Path, *, experimental_page_tile16: bool = False,
    ow_palette_tables: bool = False,
) -> list[dict]:
    """Derive exact dungeon metadata and collision ranges from the dev ROM.

    With ow_palette_tables (!ENABLE_OW_AUX_EXTENSION == 1), the input-ROM
    overworld palette records in bank $45 are editor-managed as well.
    """
    try:
        data = dev_rom_path.read_bytes()
    except OSError as exc:
        raise ManifestGenerationError(
            f"Unable to read dev ROM {dev_rom_path}: {exc}"
        ) from exc

    try:
        room_layout = RoomLayout.read(data)
        header_table_snes = room_layout.primary_header_address(data)
    except ValueError as exc:
        raise ManifestGenerationError(str(exc)) from exc
    header_table_pc = _strict_lorom_to_pc(header_table_snes, "Room-header pointer-table operand")
    _require_rom_span(
        data,
        header_table_pc,
        DUNGEON_ROOM_COUNT * 2,
        "room-header pointer table",
    )
    _require_rom_span(data, ROOM_HEADER_BANK_PC, 1, "room-header pointer bank")
    header_bank = data[ROOM_HEADER_BANK_PC]

    header_ranges: list[tuple[int, int]] = []
    for room_id in range(DUNGEON_ROOM_COUNT):
        pointer_pc = header_table_pc + room_id * 2
        header_offset = _read_u16(
            data,
            pointer_pc,
            f"room-header pointer for room 0x{room_id:03X}",
        )
        header_address = (header_bank << 16) | header_offset
        header_pc = _strict_lorom_to_pc(
            header_address,
            f"Room-header pointer for room 0x{room_id:03X}",
        )
        _require_rom_span(
            data,
            header_pc,
            ROOM_HEADER_SIZE,
            f"room header 0x{room_id:03X}",
        )
        header_ranges.append((header_pc, header_pc + ROOM_HEADER_SIZE))

    sorted_headers = sorted(header_ranges)
    if len(set(sorted_headers)) != DUNGEON_ROOM_COUNT:
        raise ManifestGenerationError(
            "Room-header pointers are not unique across all 296 rooms"
        )
    for previous, current in zip(sorted_headers, sorted_headers[1:]):
        if current[0] != previous[1]:
            raise ManifestGenerationError(
                "Room headers are not one contiguous 296-record range: "
                f"[0x{previous[0]:X}, 0x{previous[1]:X}) is followed by "
                f"[0x{current[0]:X}, 0x{current[1]:X})"
            )

    messages_end_pc = DUNGEON_MESSAGE_IDS_PC + DUNGEON_ROOM_COUNT * 2
    _require_rom_span(
        data,
        DUNGEON_MESSAGE_IDS_PC,
        DUNGEON_ROOM_COUNT * 2,
        "dungeon room message IDs",
    )

    collision_room_count = min(room_layout.count, V2_BASE)
    collision_pointer_table_end = (
        CUSTOM_COLLISION_POINTER_TABLE_PC + collision_room_count * 3
    )
    _require_rom_span(
        data,
        CUSTOM_COLLISION_POINTER_TABLE_PC,
        collision_pointer_table_end - CUSTOM_COLLISION_POINTER_TABLE_PC,
        "custom-collision pointer table",
    )
    _require_rom_span(
        data,
        CUSTOM_COLLISION_DATA_START_PC,
        CUSTOM_COLLISION_DATA_END_PC - CUSTOM_COLLISION_DATA_START_PC,
        "custom-collision data region",
    )
    for room_id in range(collision_room_count):
        raw_pointer = _read_u24(
            data,
            CUSTOM_COLLISION_POINTER_TABLE_PC + room_id * 3,
            f"custom-collision pointer for room 0x{room_id:03X}",
        )
        if raw_pointer == 0:
            continue
        collision_pc = _strict_lorom_to_pc(
            raw_pointer,
            f"Custom-collision pointer for room 0x{room_id:03X}",
        )
        if not (
            CUSTOM_COLLISION_DATA_START_PC
            <= collision_pc
            < CUSTOM_COLLISION_DATA_END_PC
        ):
            raise ManifestGenerationError(
                f"custom-collision pointer for room 0x{room_id:03X} resolves "
                f"to PC 0x{collision_pc:X}, outside the editor-owned region"
            )
        _find_custom_collision_stream_end(data, room_id, collision_pc)

    named_regions = [
        ("dungeon_message_ids", DUNGEON_MESSAGE_IDS_PC, messages_end_pc),
        ("room_headers", sorted_headers[0][0], sorted_headers[-1][1]),
        (
            "custom_collision_pointers",
            CUSTOM_COLLISION_POINTER_TABLE_PC,
            collision_pointer_table_end,
        ),
        (
            "custom_collision_data",
            CUSTOM_COLLISION_DATA_START_PC,
            CUSTOM_COLLISION_DATA_END_PC,
        ),
    ]
    named_regions.extend(_oost_editor_ranges(data))
    named_regions.extend(_native_editor_ranges(
        dev_rom_path, experimental_page_tile16=experimental_page_tile16))
    # A dev ROM too small to hold bank $45 has no palette records to edit;
    # granting nothing there is the conservative outcome.
    if ow_palette_tables and len(data) >= OW_PALETTE_TABLE_RANGES[-1][2]:
        named_regions.extend(OW_PALETTE_TABLE_RANGES)
    _validate_disjoint_named_ranges(named_regions, "editor-managed regions")

    return [
        _editor_range(start, end)
        for _, start, end in sorted(named_regions, key=lambda item: item[1])
    ]


def _validate_expanded_hooks_disjoint_from_editor_regions(
    hooks: list[HookEntry], editor_regions: list[dict], root: Path,
    *, semantic_defines: Optional[dict[str, int]] = None,
) -> None:
    """Reject expanded hooks that may extend into editor-owned bytes.

    HookEntry records only a start address, not an exact source-backed end.
    Within one physical LoROM bank, a hook beginning before an editor range's
    exclusive end is therefore unsafe even when it starts just before the
    range. A hook at or after the exclusive end remains disjoint.
    """
    editor_pc_ranges = [
        (
            _strict_lorom_to_pc(int(region["start"], 16), "Editor range start"),
            _strict_lorom_to_pc(int(region["end"], 16), "Editor range end"),
            region,
        )
        for region in editor_regions
    ]
    for hook in hooks:
        physical = _physical_org_address(hook.address)
        bank = (physical >> 16) & 0xFF
        if bank in (0x7E, 0x7F) or bank < 0x1E or _is_fastrom_tail_rom_address(physical):
            # WRAM, vanilla, and 4 MiB FastROM $FE:$8000-$FF:$FFFF tail banks stay outside canonical editor ranges.
            continue
        hook_start = _strict_lorom_to_pc(
            physical, f"Expanded hook {hook.source}"
        )
        for region_start, region_end, region in editor_pc_ranges:
            hook_bank_start = (hook_start // 0x8000) * 0x8000
            hook_bank_end = hook_bank_start + 0x8000
            region_segment_start = max(region_start, hook_bank_start)
            region_segment_end = min(region_end, hook_bank_end)
            if _bounded_before_oost(root, hook, physical, region_start, region_end, semantic_defines):
                continue
            if _bounded_before_native_authoring_metadata(
                root, hook, physical, region_start, region_end
            ):
                continue
            if _bounded_before_ow_palette_tables(
                root, hook, physical, region_start, region_end
            ):
                continue
            if _bounded_before_native_page_tile16(
                root, hook, physical, region_start, region_end, semantic_defines
            ):
                continue
            if (
                region_segment_start < region_segment_end
                and hook_start < region_segment_end
            ):
                raise ManifestGenerationError(
                    f"expanded hook {hook.source} at 0x{physical:06X} "
                    f"starts before editor-managed range {region['start']}-"
                    f"{region['end']} ends in the same physical LoROM bank; "
                    "its exact end is unknown, so protected hooks must take "
                    "precedence"
                )


def _validate_unresolved_org_proofs(
    directives: list[OrgDirective], editor_regions: list[dict]
) -> None:
    """Require source-local bank proof for every active unresolved org."""
    editor_banks: set[int] = set()
    for region in editor_regions:
        start_pc = _strict_lorom_to_pc(
            int(region["start"], 16), "Editor range start"
        )
        end_pc = _strict_lorom_to_pc(
            int(region["end"], 16), "Editor range end"
        )
        for bank in range(start_pc // 0x8000, (end_pc - 1) // 0x8000 + 1):
            editor_banks.add(bank)

    for directive in directives:
        if directive.address is not None:
            continue
        if directive.proof_bank is None:
            raise ManifestGenerationError(
                f"{directive.source}: unresolved active org expression "
                f"{directive.expression!r} has no @manifest-org-bank proof"
            )
        if re.search(r"<[^>]+>", directive.expression):
            raise ManifestGenerationError(
                f"{directive.source}: unresolved active org expression "
                f"{directive.expression!r} contains a macro placeholder; "
                "a single @manifest-org-bank proof cannot cover every "
                "invocation"
            )
        physical_bank = directive.proof_bank & 0x7F
        if physical_bank in (0x7E, 0x7F):
            raise ManifestGenerationError(
                f"{directive.source}: unresolved active org expression "
                f"{directive.expression!r} claims WRAM bank proof "
                f"0x{directive.proof_bank:02X}"
            )
        if directive.anchor_banks and (
            len(directive.anchor_banks) != 1
            or physical_bank != directive.anchor_banks[0]
        ):
            anchors = ", ".join(
                f"0x{bank:02X}" for bank in directive.anchor_banks
            )
            raise ManifestGenerationError(
                f"{directive.source}: unresolved active org expression "
                f"{directive.expression!r} has address-literal bank anchor(s) "
                f"{anchors}, contradicting @manifest-org-bank proof "
                f"0x{directive.proof_bank:02X}"
            )
        if physical_bank in editor_banks:
            raise ManifestGenerationError(
                f"{directive.source}: unresolved active org expression "
                f"{directive.expression!r} may affect editor-managed physical "
                f"LoROM bank 0x{physical_bank:02X}"
            )
        source_path = directive.source.rsplit(":", 1)[0]
        contract = (
            source_path,
            directive.expression,
            directive.proof_bank,
        )
        if contract not in AUDITED_UNRESOLVED_ORG_CONTRACTS:
            raise ManifestGenerationError(
                f"{directive.source}: unresolved active org expression "
                f"{directive.expression!r} is not an audited source/expression/"
                "bank contract"
            )


# ---------------------------------------------------------------------------
# Exact hook source (z3asm hooks.json)
# ---------------------------------------------------------------------------

HOOK_FILE_VERSION = 1
EXACT_HOOK_KINDS = frozenset({"jsl", "jml", "jsr", "jmp", "data", "patch"})
HOOK_ADDRESS_RE = re.compile(r"^0x[0-9A-Fa-f]{1,6}$")
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
# Banks whose every byte is already ASM-owned through owned_banks. Exact spans
# in any other bank (vanilla, shared, unclassified) go into protected_regions.
OWNED_BANK_TYPES = ("asm_owned", "asm_expansion")


@dataclass(frozen=True)
class ExactSpan:
    """One assembler write: half-open PC range plus its hook record."""

    start_pc: int
    end_pc: int
    hook: HookEntry


def _is_strict_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def load_exact_hooks(
    hooks_path: Path, patched_rom_path: Path
) -> tuple[list[ExactSpan], dict]:
    """Load z3asm hooks.json and prove it belongs to the patched ROM.

    Rejects the file unless its recorded output-ROM SHA-256 and size match
    `patched_rom_path` exactly, and every entry is a mapped, in-ROM,
    positive-size span with a supported kind.
    """
    if not hooks_path.is_file():
        raise ManifestGenerationError(f"Hook file not found: {hooks_path}")
    raw = hooks_path.read_bytes()
    try:
        data = json.loads(raw)
    except ValueError as exc:
        raise ManifestGenerationError(
            f"Hook file {hooks_path} is not valid JSON: {exc}"
        ) from exc
    if not isinstance(data, dict):
        raise ManifestGenerationError(f"Hook file {hooks_path} is not an object")
    version = data.get("version")
    if not _is_strict_int(version) or version != HOOK_FILE_VERSION:
        raise ManifestGenerationError(
            f"Hook file {hooks_path} has unsupported version {version!r}; "
            f"expected {HOOK_FILE_VERSION}"
        )

    rom_meta = data.get("rom")
    recorded_sha = rom_meta.get("sha256") if isinstance(rom_meta, dict) else None
    recorded_size = rom_meta.get("size") if isinstance(rom_meta, dict) else None
    if not isinstance(recorded_sha, str) or not SHA256_RE.match(recorded_sha):
        raise ManifestGenerationError(
            f"Hook file {hooks_path} has no valid rom.sha256; rebuild z3asm "
            "with output-hash emission and reassemble"
        )
    if not _is_strict_int(recorded_size):
        raise ManifestGenerationError(
            f"Hook file {hooks_path} has no valid rom.size"
        )
    rom_bytes = patched_rom_path.read_bytes()
    actual_sha = hashlib.sha256(rom_bytes).hexdigest()
    if recorded_sha != actual_sha or recorded_size != len(rom_bytes):
        raise ManifestGenerationError(
            f"Hook file {hooks_path} belongs to a different ROM: it records "
            f"sha256 {recorded_sha[:16]} size {recorded_size}, but patched "
            f"ROM {patched_rom_path} has sha256 {actual_sha[:16]} size "
            f"{len(rom_bytes)}"
        )

    entries = data.get("hooks")
    if not isinstance(entries, list):
        raise ManifestGenerationError(f"Hook file {hooks_path} has no hooks list")
    rom_end = min(len(rom_bytes), CANONICAL_LOROM_ROM_END_PC)
    spans: list[ExactSpan] = []
    for index, entry in enumerate(entries):
        where = f"Hook file {hooks_path} entry {index}"
        if not isinstance(entry, dict):
            raise ManifestGenerationError(f"{where} is not an object")
        address_text = entry.get("address")
        if not isinstance(address_text, str) or not HOOK_ADDRESS_RE.match(
            address_text
        ):
            raise ManifestGenerationError(
                f"{where} has invalid address {address_text!r}"
            )
        address = int(address_text, 16)
        size = entry.get("size")
        if not _is_strict_int(size) or size <= 0:
            raise ManifestGenerationError(f"{where} has invalid size {size!r}")
        kind = entry.get("kind")
        if kind not in EXACT_HOOK_KINDS:
            raise ManifestGenerationError(f"{where} has invalid kind {kind!r}")
        if _is_fastrom_tail_rom_address(address):
            tail_start_pc = ((address & 0x7F0000) >> 1) | (address & 0x7FFF)
            tail_end_pc = tail_start_pc + size
            if tail_end_pc > len(rom_bytes):
                raise ManifestGenerationError(
                    f"{where} span [0x{tail_start_pc:X}, 0x{tail_end_pc:X}) ends past the "
                    f"patched ROM (0x{len(rom_bytes):X})"
                )
            continue
        start_pc = _strict_lorom_to_pc(address, f"{where} address")
        end_pc = start_pc + size
        if end_pc > rom_end:
            raise ManifestGenerationError(
                f"{where} span [0x{start_pc:X}, 0x{end_pc:X}) ends past the "
                f"patched ROM (0x{rom_end:X})"
            )
        hook = HookEntry(
            address=address,
            name=str(entry.get("name", f"hook_{address:06X}")),
            kind=kind,
            target=entry.get("target"),
            source=str(entry.get("source", "")),
            note=str(entry.get("note", "")),
            module=str(entry.get("module", "")),
            skip_abi=bool(entry.get("skip_abi", False)),
            abi_class=str(entry.get("abi_class", "")),
            expected_m=entry.get("expected_m"),
            expected_x=entry.get("expected_x"),
            expected_exit_m=entry.get("expected_exit_m"),
            expected_exit_x=entry.get("expected_exit_x"),
            protected_size=size,
        )
        spans.append(ExactSpan(start_pc, end_pc, hook))

    provenance = {
        "hooks_sha256": hashlib.sha256(raw).hexdigest(),
        "patched_rom_sha256": actual_sha,
        "patched_rom_size": len(rom_bytes),
    }
    return spans, provenance


def compute_exact_protected_regions(spans: list[ExactSpan]) -> list[dict]:
    """Union exact spans; merge only spans that overlap or touch.

    A one-byte gap between two writes stays unprotected (editable).
    """
    regions: list[dict] = []
    for span in sorted(spans, key=lambda item: (item.start_pc, item.end_pc)):
        if regions and span.start_pc <= regions[-1]["_end_pc"]:
            current = regions[-1]
            current["_end_pc"] = max(current["_end_pc"], span.end_pc)
            current["hook_count"] += 1
            continue
        regions.append(
            {
                "_start_pc": span.start_pc,
                "_end_pc": span.end_pc,
                "hook_count": 1,
                "module": span.hook.module,
            }
        )
    return [
        {
            "start": f"0x{_pc_to_snes(region['_start_pc']):06X}",
            "end": f"0x{_pc_to_snes(region['_end_pc']):06X}",
            "size": region["_end_pc"] - region["_start_pc"],
            "hook_count": region["hook_count"],
            "module": region["module"],
        }
        for region in regions
    ]


def _span_banks(start_pc: int, end_pc: int) -> set[int]:
    return set(range(start_pc // 0x8000, (end_pc - 1) // 0x8000 + 1))


def _yaze_editable_pc_ranges(
    editor_regions: list[dict], stream_regions: dict
) -> list[tuple[str, int, int]]:
    """PC ranges Yaze may write: editor-managed data, stream data/allocation
    regions, and the three stream pointer tables."""
    ranges: list[tuple[str, int, int]] = []
    for region in editor_regions:
        ranges.append(
            (
                "editor_managed_regions",
                _strict_lorom_to_pc(int(region["start"], 16), "Editor range start"),
                _strict_lorom_to_pc(int(region["end"], 16), "Editor range end"),
            )
        )
    for stream_name, stream in stream_regions.items():
        for key in ("data_regions", "allocation_regions"):
            for region in stream.get(key, []):
                ranges.append(
                    (
                        f"dungeon_stream_regions.{stream_name}.{key}",
                        _strict_lorom_to_pc(
                            int(region["start"], 16), f"{stream_name} {key} start"
                        ),
                        _strict_lorom_to_pc(
                            int(region["end"], 16), f"{stream_name} {key} end"
                        ),
                    )
                )
        table = stream.get("pointer_table")
        if table is not None:
            entry_size = 3 if stream.get("pointer_encoding") == "long24" else 2
            table_pc = _strict_lorom_to_pc(
                int(table, 16), f"{stream_name} pointer table"
            )
            ranges.append(
                (
                    f"dungeon_stream_regions.{stream_name}.pointer_table",
                    table_pc,
                    table_pc + int(stream["pointer_count"]) * entry_size,
                )
            )
    return ranges


def _validate_exact_spans_disjoint_from_editable(
    spans: list[ExactSpan], editable: list[tuple[str, int, int]]
) -> None:
    """Reject any assembler write that touches a range Yaze edits.

    Uses exact byte spans in every bank, including spans that cross banks.
    """
    for span in spans:
        for name, start, end in editable:
            if span.start_pc < end and start < span.end_pc:
                raise ManifestGenerationError(
                    f"assembler write {span.hook.source or span.hook.name} at "
                    f"PC [0x{span.start_pc:X}, 0x{span.end_pc:X}) overlaps "
                    f"Yaze-editable {name} [0x{start:X}, 0x{end:X})"
                )


# ---------------------------------------------------------------------------
# Main manifest generation
# ---------------------------------------------------------------------------

def _resolve_repo_path(root: Path, path: Path) -> Path:
    """Resolve a CLI/API path relative to the Oracle repository root."""
    return (root / path).resolve() if not path.is_absolute() else path.resolve()


def _manifest_path(
    manifest_root: Path,
    path: Path,
    *,
    require_relative: bool = False,
) -> str:
    """Express a filesystem path in the manifest's declared namespace."""
    resolved_root = manifest_root.resolve()
    resolved_path = path.resolve()
    if resolved_path.is_relative_to(resolved_root):
        return resolved_path.relative_to(resolved_root).as_posix()
    if require_relative:
        raise ManifestGenerationError(
            f"Manifest path escapes declared root {resolved_root}: "
            f"{resolved_path}"
        )
    return str(resolved_path)


def _source_manifest_path(
    root: Path,
    manifest_root: Path,
    path: Path,
    *,
    require_relative: bool,
) -> str:
    """Map a repository-relative source into the manifest namespace."""
    return _manifest_path(
        manifest_root,
        root / path,
        require_relative=require_relative,
    )


def _rebase_source_locations(value: object, source_prefix: Path) -> None:
    """Rebase `path:line` provenance strings beneath a bundle source prefix."""
    if source_prefix == Path("."):
        return
    if isinstance(value, dict):
        for key, child in value.items():
            if key == "source" and isinstance(child, str):
                source_path, separator, line = child.rpartition(":")
                if separator and line.isdigit():
                    value[key] = (
                        f"{(source_prefix / source_path).as_posix()}:{line}"
                    )
                    continue
            _rebase_source_locations(child, source_prefix)
    elif isinstance(value, list):
        for child in value:
            _rebase_source_locations(child, source_prefix)


def generate_manifest(
    root: Path,
    rom_path: Optional[Path] = None,
    dev_rom_path: Optional[Path] = None,
    hooks_path: Optional[Path] = None,
    manifest_root: Optional[Path] = None,
    *, experimental_page_tile16: bool = False,
) -> dict:
    """Generate the complete hack manifest.

    Hook source:
    - `hooks_path` set: exact mode. Load z3asm hooks.json, require its
      recorded output hash to match `rom_path`, and protect exact spans.
    - `hooks_path` None: python-scan mode (asar compatibility). Scan reachable
      sources and protect estimated spans, as before.
    """
    root = root.resolve()
    explicit_manifest_root = manifest_root is not None
    manifest_root = _resolve_repo_path(
        root,
        manifest_root or root,
    )
    if explicit_manifest_root and not root.is_relative_to(manifest_root):
        raise ManifestGenerationError(
            f"Repository root {root} is outside manifest root "
            f"{manifest_root}"
        )
    source_prefix = root.relative_to(manifest_root)
    exact_mode = hooks_path is not None
    if exact_mode and rom_path is None:
        raise ManifestGenerationError(
            "Exact hook mode requires the patched ROM (--rom) that the hooks "
            "were emitted for"
        )
    if rom_path is not None:
        rom_path = _resolve_repo_path(root, rom_path)
        if not rom_path.is_file():
            raise ManifestGenerationError(
                f"Patched ROM not found: {rom_path}"
            )

    explicit_dev_rom = dev_rom_path is not None
    dev_rom_path = _resolve_repo_path(
        root,
        dev_rom_path or Path("Roms/oos168.sfc"),
    )
    if explicit_dev_rom and not dev_rom_path.is_file():
        raise ManifestGenerationError(
            f"Editable dev ROM not found: {dev_rom_path}"
        )
    if exact_mode and not dev_rom_path.is_file():
        raise ManifestGenerationError(
            f"Exact hook mode requires the editable dev ROM: {dev_rom_path}"
        )

    # Load defines for conditional compilation evaluation once; a selected
    # Lyra context re-verifies its full preparation on every load.
    defines = _load_global_defines(root)
    reachable_sources = collect_reachable_asm_sources(root, defines=defines)
    asm_sources = reachable_sources

    exact_spans: list[ExactSpan] = []
    if exact_mode:
        hooks_path = _resolve_repo_path(root, hooks_path)
        exact_spans, exact_provenance = load_exact_hooks(hooks_path, rom_path)
        hooks = [span.hook for span in exact_spans]
        hook_source = {
            "mode": "z3asm-hooks",
            "exact": True,
            "path": _manifest_path(root, hooks_path),
            "sha256": exact_provenance["hooks_sha256"],
            "patched_rom_sha256": exact_provenance["patched_rom_sha256"],
            "patched_rom_size": exact_provenance["patched_rom_size"],
            "note": "Producer-verified: hooks.json records the SHA-256 of the patched ROM it was emitted with. Yaze does not read or enforce this block.",
        }
    else:
        # Scan only the source graph assembled from Oracle_main.asm. Local
        # ignored assets and archived experiments must not claim ROM ownership.
        hooks = scan_hooks(root, asm_sources, defines=defines)
        hook_source = {
            "mode": "python-scan",
            "exact": False,
            "generator": "generate_hooks_json.scan_hooks",
            "note": "Source scan with estimated hook sizes (asar compatibility). Protected regions are approximate.",
        }

    # Build manifest sections
    manifest: dict = {
        "manifest_version": 3,
        "hack_name": "Oracle of Secrets",
        "hack_version": "dev",
        "generator": "generate_hack_manifest.py",
    }

    # Build pipeline model
    manifest["build_pipeline"] = {
        "description": "Yaze edits the dev ROM; asar patches it to produce the patched ROM. They share the same base file.",
        "dev_rom": _manifest_path(
            manifest_root,
            dev_rom_path,
            require_relative=explicit_manifest_root,
        ),
        "patched_rom": (
            _manifest_path(
                manifest_root,
                rom_path,
                require_relative=explicit_manifest_root,
            )
            if rom_path is not None
            else _source_manifest_path(
                root,
                manifest_root,
                Path("Roms/oos168x.sfc"),
                require_relative=explicit_manifest_root,
            )
        ),
        "assembler": "z3asm" if exact_mode else "asar",
        "entry_point": _source_manifest_path(
            root,
            manifest_root,
            MANIFEST_ENTRY_POINT,
            require_relative=explicit_manifest_root,
        ),
        "build_script": _source_manifest_path(
            root,
            manifest_root,
            Path("Scripts/Build/build_rom.sh"),
            require_relative=explicit_manifest_root,
        ),
        "flow": [
            "1. Yaze edits dev ROM data and tracked source artifacts, including the canonical expanded-message bundle and generated include",
            "2. asar reads the dev ROM and tracked ASM sources",
            "3. asar writes patched ROM with all org/freedata applied",
            "4. Patched ROM is the playable output",
        ],
        "key_insight": "Hook addresses in the dev ROM are overwritten by asar on every build. Yaze edits to these addresses are silently lost. The manifest identifies which addresses belong to which layer.",
    }

    # ROM metadata (patched ROM for verification, dev ROM for editing)
    rom_meta: dict = {}
    dispatch_rom_data = None
    dispatch_source = "vanilla_us_reference"
    if rom_path and rom_path.exists():
        rom_meta["path"] = _manifest_path(
            manifest_root,
            rom_path,
            require_relative=explicit_manifest_root,
        )
        try:
            data = rom_path.read_bytes()
            dispatch_rom_data = data
            dispatch_source = "patched_rom"
            rom_meta["sha1"] = hashlib.sha1(data).hexdigest()
            rom_meta["size"] = len(data)
        except OSError as exc:
            raise ManifestGenerationError(
                f"Unable to read patched ROM {rom_path}: {exc}"
            ) from exc

    # Also hash the exact editable ROM selected by the build, if it exists.
    dev_data: Optional[bytes] = None
    if dev_rom_path.exists():
        try:
            dev_data = dev_rom_path.read_bytes()
            if dispatch_rom_data is None:
                dispatch_rom_data = dev_data
                dispatch_source = "dev_rom"
            rom_meta["dev_rom_sha1"] = hashlib.sha1(dev_data).hexdigest()
            rom_meta["dev_rom_size"] = len(dev_data)
        except OSError as exc:
            raise ManifestGenerationError(
                f"Unable to read editable dev ROM {dev_rom_path}: {exc}"
            ) from exc
    manifest["rom"] = rom_meta
    manifest["hook_source"] = hook_source

    if dev_rom_path.exists():
        manifest["dungeon_stream_regions"] = derive_dungeon_stream_regions(
            dev_rom_path
        )
        editor_regions = derive_editor_managed_regions(
            dev_rom_path, experimental_page_tile16=experimental_page_tile16,
            ow_palette_tables=defines.get("ENABLE_OW_AUX_EXTENSION") == 1)
        if exact_mode:
            # Exact spans: check every byte, in every bank, against every
            # range Yaze writes.
            _validate_exact_spans_disjoint_from_editable(
                exact_spans,
                _yaze_editable_pc_ranges(
                    editor_regions, manifest["dungeon_stream_regions"]
                ),
            )
        else:
            # Estimated spans: start-address rule for expanded hooks.
            _validate_expanded_hooks_disjoint_from_editor_regions(
                hooks, editor_regions, root,
                semantic_defines=defines if experimental_page_tile16 else None,
            )
        _validate_unresolved_org_proofs(
            scan_org_directives(root, asm_sources, defines=defines),
            editor_regions,
        )
        manifest["editor_managed_regions"] = {
            "description": (
                "Exact yaze-owned dungeon metadata, custom-collision and "
                "native-overworld authoring-metadata (table 412) ranges "
                "derived from the editable dev ROM. The WaterFill "
                "tail beginning at $25:F000 remains ASM-owned, and protected "
                "hooks still take precedence."
            ),
            "regions": editor_regions,
        }
        if any(region["start"] == "0x45F400" for region in editor_regions):
            manifest["editor_managed_regions"]["description"] += (
                " The overworld palette extension's input-ROM Main/Aux/Anim/"
                "PalSet records ($45F400-$45F85F, $45F900-$45FFFF) are "
                "editor-managed."
            )

    if experimental_page_tile16 and "editor_managed_regions" in manifest:
        manifest["editor_managed_regions"]["description"] += (
            " Explicit experimental admission includes authenticated page Tile16 table 413."
        )

    # Protected regions — these are hook addresses in VANILLA banks.
    # Asar overwrites these on build, so yaze edits here are lost.
    # Separate from owned_banks which are entirely ASM-owned.
    # One-time OOSR Bank $09 sprite pointer table seeds ($09:EABC..$09:EAEB &
    # $09:EC00..$09:EC1F) are guarded by `if read2(...) == $0000` so Yaze/z3ed
    # sprite pointer writes persist; only $09:EAEC..$09:EAED (EmptySpriteList)
    # remains protected.
    def _is_oosr_editor_sprite_ptr_seed(start_pc: int, end_pc: int) -> bool:
        return (start_pc >= 0x04EABC and end_pc <= 0x04EAEC) or (
            start_pc >= 0x04EC00 and end_pc <= 0x04EC20
        )

    vanilla_hooks = [
        h
        for h in hooks
        if ((_physical_org_address(h.address) >> 16) & 0xFF) < 0x1E
        and not _is_oosr_editor_sprite_ptr_seed(
            _snes_to_pc(h.address),
            _snes_to_pc(h.address) + (h.protected_size or 8),
        )
    ]
    expanded_hooks = [
        h
        for h in hooks
        if ((_physical_org_address(h.address) >> 16) & 0xFF) >= 0x1E
    ]
    # Bank ownership — expanded banks with ownership classification
    banks = scan_bank_ownership(root, asm_sources)
    if exact_mode:
        owned_bank_numbers = {
            int(bank["bank"], 16)
            for bank in banks
            if bank.get("ownership") in OWNED_BANK_TYPES
        }
        protected_spans = [
            span
            for span in exact_spans
            if not _span_banks(span.start_pc, span.end_pc) <= owned_bank_numbers
            # Core/gfx_sheet_table.asm emits the 480-byte OOSG v2 window tables and the
            # 290-byte world-select block only to seed un-staged base ROMs; keep unclaimed
            # $5DFC00-$5DFF01 slots writable while protecting every 1-byte ASM-claimed
            # row patch from overrides/kits (the $5DFF10 lookup stays protected).
            and not (
                span.start_pc >= 0x2EFC00
                and span.end_pc <= 0x2EFF02
                and (span.end_pc - span.start_pc) > 1
            )
            and not _is_oosr_editor_sprite_ptr_seed(span.start_pc, span.end_pc)
        ]
        protected = compute_exact_protected_regions(protected_spans)
        protected_description = (
            "Exact byte spans the assembler writes on every build, in vanilla "
            "banks ($00-$1D) and in shared or unclassified expanded banks. "
            "Spans merge only when they overlap or touch; unwritten gaps stay "
            "editable. Banks marked asm_owned/asm_expansion are covered by "
            "owned_banks instead."
        )
    else:
        protected = (
            compute_protected_regions(vanilla_hooks) if vanilla_hooks else []
        )
        protected_description = "Hook addresses within vanilla ROM banks ($00-$1D). Asar patches these on every build, so yaze edits at these addresses are silently overwritten. Yaze should either skip these during save or warn the user."
    # A shared bank still needs an exact fence around the complete declared
    # helper/table reservation, including unwritten helper padding. Keep this
    # fence in both exact and source-scan manifests when its producer is active.
    if root / "Core/gfx_sheet_table.asm" in asm_sources:
        protected.append({
            "start": "0x23FC00",
            "end": "0x248000",  # mapped end of physical PC [0x11FC00,0x120000)
            "size": 0x400,
            "hook_count": 0,
            "module": "Core/gfx_sheet_table.asm reservation",
        })
        protected_description += (
            " The full $23FC00-$23FFFF helper/table reservation is also "
            "protected, including padding; the mapped endpoint grants no bank $24 storage."
        )
    # Graphics relocation: expanded 4 MiB OOSG ROMs (Core/gfx_sheet_table.asm active) use
    # dedicated shared Bank $5D slices ($5DA000-$5DBFFF 8 KiB + $5DE000-$5DFBFF 7 KiB = 15 KiB),
    # completely isolated from Bank $23 $DF-$FE base streams (Dragon Ship $FA/$FB/$FC),
    # Bank $47/$44 sheet_overrides, $5D8000-$5D9FFF dungeon BG overrides, $5DC000-$5DDFFF
    # b68.1 base-ROM Graveyard/Church/Bean sheets ($50/$4B/$81), and $5DFC00-$5DFFFF OOSG v2 tables.
    # Legacy 2 MiB ROMs and non-OOSG manifests retain Bank $23.
    has_gfx_sheet_table = root / "Core/gfx_sheet_table.asm" in asm_sources
    use_bank5d_relocation = has_gfx_sheet_table and (
        dev_data is None or len(dev_data) >= YAZE_GFX_RELOCATION_BANK5D_MIN_ROM_BYTES
    )
    if use_bank5d_relocation:
        gfx_reloc_desc = (
            "Dedicated Yaze graphics sheet relocation in shared bank $5D ($5DA000-$5DBFFF + $5DE000-$5DFBFF, 15 KiB); "
            "isolated from Bank $23 $DF-$FE base streams ($FA/$FB/$FC), D3 sheets ($23C000-$23CFFF), "
            "Bank $47/$44 sheet_overrides, $5D8000-$5D9FFF dungeon BG overrides, $5DC000-$5DDFFF base ROM "
            "Graveyard/Church/Bean sheets ($50/$4B/$81), and $5DFC00-$5DFFFF OOSG v2 tables."
        )
        gfx_reloc_regions = [dict(r) for r in YAZE_GFX_RELOCATION_BANK5D_REGIONS]
    else:
        gfx_reloc_desc = (
            "Shared bank $23 graphics relocation excludes D3 sheets at $23C000-$23CFFF "
            "and Oracle helpers/tables at $23FC00-$23FFFF."
        )
        gfx_reloc_regions = [dict(r) for r in YAZE_GFX_RELOCATION_BANK23_REGIONS]
    manifest["graphics_sheet_regions"] = {
        "description": gfx_reloc_desc,
        "allocation_regions": gfx_reloc_regions,
        "reserved_sheets": ["0x7B", "0x7C", "0x6F", "0x70"],
    }
    sheet_sources = [("source_sprite_sheets", Path("Data/graphics/source_sprite_sheets.json"),
                      Path("Core/Generated/source_sprite_sheets"), "ENABLE_SOURCE_SPRITE_SHEETS")]
    if defines.get("ENABLE_EXPANDED_GRAPHICS_TABLE") == 1 and defines.get("ENABLE_SOURCE_SPRITE_SHEETS", 1) == 1:
        sheet_sources.append(("snowpeak_graphics", Path("Data/graphics/snowpeak_sheet.json"),
                              Path("Core/Generated/source_sprite_sheets/snowpeak"), "ENABLE_EXPANDED_GRAPHICS_TABLE"))
    for metadata_key, source_sheet_spec, source_output, source_flag in sheet_sources:
        if not (root / source_sheet_spec).is_file():
            continue
        from sheet_overrides import source_metadata
        try:
            source_sheets = source_metadata(root, spec_path=source_sheet_spec,
                                            output=source_output, feature_flag=source_flag)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise ManifestGenerationError(f"Source sprite sheet metadata invalid: {exc}") from exc
        for field in ("spec", "generated_include"):
            source_sheets[field] = _source_manifest_path(
                root, manifest_root, Path(source_sheets[field]),
                require_relative=explicit_manifest_root,
            )
        # Yaze's reservations use global sheet IDs (sprite $64 + $73 = $D7).
        # Keep extra metadata outside graphics_sheet_regions: its schema is strict.
        manifest["graphics_sheet_regions"]["reserved_sheets"].extend(source_sheets["global_sheet_ids"])
        manifest[metadata_key] = source_sheets
    if root / "Core/gfx_sheet_table.asm" in asm_sources:
        world_specs = [
            (0, "LW", "$1B == 0 && world_select[$8A] == 0 (default $8A in [$00..$3F])"),
            (1, "DW", "$1B == 0 && world_select[$8A] == 1 (default $8A in [$40..$7F])"),
            (2, "Special", "$1B == 0 && world_select[$8A] == 2 (default $8A in [$80..$BF])"),
            (3, "Dungeon", "$1B != 0 && $A0 not in world_select rooms"),
            (4, "Minish", "world_select[$8A] == 4 or world_select room $A0 == 4"),
        ]
        world_claims: dict[int, list[str]] = {wid: [] for wid, _, _ in world_specs}
        for metadata_key in ("source_sprite_sheets", "snowpeak_graphics"):
            meta = manifest.get(metadata_key)
            if not isinstance(meta, dict):
                continue
            for w_key, sheet_list in meta.get("world_sheet_ids", {}).items():
                wid = int(w_key)
                for gid in sheet_list:
                    if gid not in world_claims[wid]:
                        world_claims[wid].append(gid)
        kits_asm = root / "Dungeons/Data/kits/kits.asm"
        if kits_asm in asm_sources and kits_asm.is_file():
            kit_text = kits_asm.read_text(encoding="utf-8", errors="ignore")
            for hx in re.findall(r"\bWallSel_KitSheet_([0-9A-Fa-f]{2})\b", kit_text):
                gid = f"0x{int(hx, 16):02X}"
                if gid not in world_claims[3]:
                    world_claims[3].append(gid)
        for wid in world_claims:
            world_claims[wid].sort(key=lambda s: int(s, 16))
        manifest["graphics_sheet_window"] = {
            "schema_version": 1,
            "header_magic": "OOSG",
            "header_version": 2,
            "header_snes": "0x0FFED0",
            "header_pc": "0x07FED0",
            "header_size": 32,
            "window_base": "0xDF",
            "window_count": 32,
            "default_sheet_id": "0xFF",
            "world_count": 5,
            "plane_stride": 160,
            "window_tables_snes": "0x5DFC00",
            "window_tables_pc": "0x2EFC00",
            "window_tables_size": 480,
            "layout": "plane_soa",
            "worlds": [
                {
                    "id": wid,
                    "name": wname,
                    "selector": wsel,
                    "reserved_sheets": world_claims[wid],
                }
                for wid, wname, wsel in world_specs
            ],
        }
    expanded_objects_rel = Path("Data/dungeons/expanded_objects.json")
    expanded_objects_spec = root / expanded_objects_rel
    if expanded_objects_spec.is_file() and defines.get("DISABLE_DUNGEON", 0) == 0:
        manifest["expanded_objects"] = {
            "schema_version": 1,
            "header_magic": "OOSO",
            "header_snes": "0x739000",
            "opcode": "0xF7",
            "catalog_path": _source_manifest_path(
                root,
                manifest_root,
                expanded_objects_rel,
                require_relative=explicit_manifest_root,
            ),
            "catalog_sha256": hashlib.sha256(
                expanded_objects_spec.read_bytes()
            ).hexdigest(),
        }
    dungeon_bg_spec = root / "Data/graphics/dungeon_bg_sheets.json"
    has_dungeon_bg_sheets = (
        dungeon_bg_spec.is_file() and defines.get("DISABLE_DUNGEON", 0) == 0
    )
    if has_dungeon_bg_sheets:
        import dungeon_bg_overrides
        try:
            bg_spec = dungeon_bg_overrides.read_spec(dungeon_bg_spec)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise ManifestGenerationError(f"Dungeon BG sheet metadata invalid: {exc}") from exc
        reserved = manifest["graphics_sheet_regions"]["reserved_sheets"]
        for entry in bg_spec["sheets"]:
            gid_hex = f"0x{dungeon_bg_overrides.number(entry['global_sheet']):02X}"
            if gid_hex not in reserved:
                reserved.append(gid_hex)

    if use_bank5d_relocation and dev_data is not None:
        # The full pools must be disjoint from external owners even when a
        # live sheet inside a pool would mask such a collision from the holes.
        _validate_graphics_relocation_regions(
            manifest, banks, has_gfx_sheet_table=True,
            has_dungeon_bg_sheets=has_dungeon_bg_sheets,
        )
        manifest["graphics_sheet_regions"]["allocation_regions"] = _bank5d_relocation_holes(dev_data)
    _validate_graphics_relocation_regions(
        manifest,
        banks,
        dev_data=dev_data,
        has_gfx_sheet_table=(root / "Core/gfx_sheet_table.asm" in asm_sources),
        has_dungeon_bg_sheets=has_dungeon_bg_sheets,
    )

    manifest["protected_regions"] = {
        "description": protected_description,
        "exact": exact_mode,
        "count": len(protected),
        "vanilla_hook_count": len(vanilla_hooks),
        "expanded_hook_count": len(expanded_hooks),
        "total_hooks": len(hooks),
        "regions": protected,
    }

    manifest["owned_banks"] = {
        "description": "Expanded ROM banks with ownership classification. 'asm_owned' banks are fully owned by ASM. 'shared' banks (e.g., $28 ZSCustomOverworld) contain data that yaze writes AND ASM patches on top — yaze can edit these but must rebuild after. 'asm_expansion' banks only exist in the patched ROM.",
        "ownership_types": {
            "asm_owned": "Fully owned by ASM hack — yaze should not write here",
            "shared": "Both yaze and ASM write — yaze edits base data, ASM patches hooks on top. Must rebuild after yaze save.",
            "asm_expansion": "ROM expansion bank — only exists in patched ROM, not in dev ROM",
            "ram": "WRAM variable definitions (not ROM data)",
        },
        "banks": banks,
    }

    # Message layout — the expanded message data lives in bank $2F (ASM-owned),
    # but the vanilla message region ($0E) is shared: yaze can edit vanilla messages
    # in the dev ROM, and the ASM expansion hook redirects reads for IDs >= $18D.
    messages = scan_message_layout(root)
    if messages:
        manifest["messages"] = {
            "description": "Expanded message system. Vanilla messages ($000-$18C) live in bank $0E of the dev ROM — yaze can edit these. Expanded messages ($18D+) live in ASM-owned bank $2F. Direct editor or CLI writes to expanded ROM data are not durable because the next ASM rebuild replaces bank $2F. Use the canonical source bundle and generated include instead.",
            "editing_guidance": {
                "vanilla_safe": "Message IDs $000-$18C can be edited in the dev ROM via yaze",
                "expanded_asm_owned": "Message IDs $18D+ are in ASM-owned bank $2F. Update Data/dialogue/expanded_messages.json and regenerate Core/Generated/expanded_messages.asm through Yaze source sync, rebuild with Scripts/Build/build_rom.sh 168, then reopen or reload Roms/oos168x.sfc for inspection. Do not edit the patched ROM directly.",
                "hook_address": "$0ED436 (do not overwrite — asar patches this)",
            },
            "source": {
                "format": "yaze-message-bundle",
                "version": 1,
                "canonical_bundle_path": _source_manifest_path(
                    root,
                    manifest_root,
                    EXPANDED_MESSAGE_BUNDLE,
                    require_relative=explicit_manifest_root,
                ),
                "generated_asm_include_path": _source_manifest_path(
                    root,
                    manifest_root,
                    EXPANDED_MESSAGE_ASM_INCLUDE,
                    require_relative=explicit_manifest_root,
                ),
            },
            **messages,
        }

    manifest["minecart_tracks"] = {
        "source": {
            **MINECART_TRACK_SOURCE_CONTRACT,
            "path": _source_manifest_path(
                root,
                manifest_root,
                MINECART_TRACK_SOURCE,
                require_relative=explicit_manifest_root,
            ),
        },
    }

    # The 64-word dispatch table and the hooked routines are distinct regions.
    # Some hooks use JSL/RTS instead of JML; routine spacing does not encode IDs.
    room_tags = scan_room_tags(
        root, defines, asm_sources, rom_data=dispatch_rom_data
    )
    manifest["room_tags"] = {
        "description": "Custom hole-routine hooks in bank $01, mapped to room-header tag IDs through the 64-word dispatch table. ROM vectors are authoritative when supplied; source-only inspection uses the documented ALTTP US mapping. End addresses are exclusive. routine_hooks_start/end covers the contiguous Holes0/1/3-8 entry block; routine_hook_ranges also lists the four-byte Holes2 gateway and excludes the shared native bodies between them. No hook slot is declared free without a usage audit.",
        "dispatch_table_start": "0x01C27D",
        "dispatch_table_end": "0x01C2FD",
        "dispatch_source": dispatch_source,
        "routine_hooks_start": "0x01CC00",
        "routine_hooks_end": "0x01CC20",
        "routine_hook_ranges": [
            {"start": f"0x{start:06X}", "end": f"0x{end:06X}"}
            for start, end in ROOM_TAG_ROUTINE_HOOK_RANGES
        ],
        "return_address": "0x01CC5A",
        "available_slots": [],
        "tags": room_tags,
    }

    # Feature flags — compile-time toggles that affect which hooks are active.
    # Yaze could display these in the project settings panel and optionally
    # generate Config/feature_flags.asm when toggled.
    flags = scan_feature_flags(root)
    manifest["feature_flags"] = {
        "description": "Compile-time feature toggles in Config/feature_flags.asm. These control which ASM hooks are active. Yaze can display them in the project settings and optionally write updated flag values before triggering a rebuild.",
        "config_file": _source_manifest_path(
            root,
            manifest_root,
            Path("Config/feature_flags.asm"),
            require_relative=explicit_manifest_root,
        ),
        "flags": flags,
    }

    # SRAM layout — custom variable definitions that yaze can use for
    # the RAM panel, save state inspector, and debugging overlays.
    sram = scan_sram_layout(root)
    manifest["sram"] = {
        "description": "Custom SRAM variable definitions from Core/sram.asm. These extend the vanilla ALTTP save file layout. Yaze can display variable names in the RAM panel and save state inspector instead of raw hex addresses.",
        "source_file": _source_manifest_path(
            root,
            manifest_root,
            Path("Core/sram.asm"),
            require_relative=explicit_manifest_root,
        ),
        "variable_count": len(sram),
        "variables": sram,
    }

    # Ownership evidence is additive metadata, never an editor-write grant.
    ledger_path = root / "Config/allocation_ownership.json"
    if ledger_path.is_file():
        from allocation_contracts import AllocationError, read_ledger, validate_draft
        try:
            ledger = read_ledger(ledger_path)
            draft_path = root / "Config/overworld_layout_192.draft.json"
            draft = json.loads(draft_path.read_text())
            draft_status = validate_draft(draft, current_tables=ledger['tables'])
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise ManifestGenerationError(f"Allocation metadata invalid: {exc}") from exc
        manifest["allocation_contracts"] = {
            "schema_version": 1,
            "evidence_status": "requires_validate_allocation_contracts",
            "allocation_available": False,
            "ledger_sha256": hashlib.sha256(ledger_path.read_bytes()).hexdigest(),
            "ledger": ledger,
            "draft_sha256": hashlib.sha256(draft_path.read_bytes()).hexdigest(),
            "draft": draft,
            "draft_validation": draft_status,
        }

    # Summary statistics
    manifest["summary"] = {
        "total_hooks": len(hooks),
        "protected_region_count": len(protected),
        "owned_bank_count": len(banks),
        "expanded_message_count": messages.get("expanded_range", {}).get("count", 0),
        "room_tag_count": len(room_tags),
        "feature_flag_count": len(flags),
        "sram_variable_count": len(sram),
    }

    _rebase_source_locations(manifest, source_prefix)
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Generate hack manifest for yaze editor integration"
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=Path(__file__).resolve().parents[2],
        help="Oracle repo root (default: repo root)",
    )
    parser.add_argument(
        "-o", "--output",
        type=Path,
        default=Path("Roms/hack_manifest.json"),
        help="Output path (default: Roms/hack_manifest.json)",
    )
    parser.add_argument(
        "--rom",
        type=Path,
        help=(
            "Patched ROM path for metadata "
            "(default: Roms/oos168x.sfc when present)"
        ),
    )
    parser.add_argument(
        "--dev-rom",
        type=Path,
        help=(
            "Editable base ROM selected by the build "
            "(default: Roms/oos168.sfc)"
        ),
    )
    parser.add_argument(
        "--manifest-root",
        type=Path,
        help=(
            "Filesystem root used for every path in the manifest. When set, "
            "all ROM and source paths must remain beneath this root."
        ),
    )
    parser.add_argument(
        "--pretty",
        action="store_true",
        default=True,
        help="Pretty-print JSON (default: true)",
    )
    parser.add_argument(
        "--compact",
        action="store_true",
        help="Compact JSON output (no indentation)",
    )
    # Hook source: exactly one is required; no implicit hooks.json reuse.
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument(
        "--hooks",
        type=Path,
        help=(
            "z3asm hooks.json emitted with the patched ROM. Exact mode: its "
            "rom.sha256 must match --rom, which is then required."
        ),
    )
    source.add_argument(
        "--hook-source",
        choices=("python-scan",),
        help="Scan sources for hooks with estimated sizes (asar builds).",
    )
    parser.add_argument("--experimental-page-tile16", action="store_true",
                        help="Explicitly admit authenticated revision5 page Tile16 storage")
    args = parser.parse_args()

    root = args.root.resolve()
    output = (root / args.output).resolve() if not args.output.is_absolute() else args.output

    rom_path = args.rom
    if args.hooks is not None and rom_path is None:
        print(
            "error: --hooks requires --rom (the patched ROM the hooks were "
            "emitted with)",
            file=sys.stderr,
        )
        return 2
    if rom_path is None:
        default_rom_path = root / "Roms" / "oos168x.sfc"
        rom_path = default_rom_path if default_rom_path.is_file() else None

    try:
        manifest = generate_manifest(
            root,
            rom_path,
            args.dev_rom,
            hooks_path=args.hooks,
            manifest_root=args.manifest_root,
            experimental_page_tile16=args.experimental_page_tile16,
        )
    except ManifestGenerationError as exc:
        print(f"error: cannot generate hack manifest: {exc}", file=sys.stderr)
        return 1

    # Write atomically: a failed or interrupted run keeps the previous file.
    indent = None if args.compact else 2
    temp_output = output.with_name(f".{output.name}.{os.getpid()}.tmp")
    try:
        temp_output.write_text(json.dumps(manifest, indent=indent) + "\n")
        os.replace(temp_output, output)
    finally:
        if temp_output.exists():
            temp_output.unlink()

    summary = manifest["summary"]
    print(f"Hack manifest written to {output}")
    print(f"  Hooks: {summary['total_hooks']}")
    print(f"  Protected regions: {summary['protected_region_count']}")
    print(f"  Owned banks: {summary['owned_bank_count']}")
    print(f"  Messages: {summary['expanded_message_count']}")
    print(f"  Room tags: {summary['room_tag_count']}")
    print(f"  Feature flags: {summary['feature_flag_count']}")
    print(f"  SRAM variables: {summary['sram_variable_count']}")

    return 0


if __name__ == "__main__":
    sys.exit(main())

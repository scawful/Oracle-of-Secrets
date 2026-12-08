#!/usr/bin/env python3
"""ASM-Bank Overlap Guard for ROM Packers & Build Receipts (RETRO Change I).

Prevents ROM-side sheet/map packers from writing into ASM-owned ROM banks
(such as Bank $63 PC 0x318000..0x31FFFF owned by Dungeons/Data/kits/kits.asm
and Dungeons/wall_profiles.asm, which silently clobbered Graveyard sheets
$50/$4B/$81 in b68 at build time).

Supports two complementary modes:
  1. Pre-write packer guard (`--check-range`, `--check-snes`, `--check-bank`,
     or Python API `assert_pack_range_safe(...)`):
     Checks proposed ROM write spans against compiled `.sym` ASM slices and/or
     static ASM bank-ownership spans before any ROM bytes are written.
  2. Build-time / whole-ROM verification (`--rom` [--base-rom] `--symbols`):
     Audits ROM-packed graphics sheet streams ($00CF80 base table, $23FD00
     relocated table, $5DFC00 OOSG per-world window tables) and native
     Special Overworld directory records (PC $147000) against fresh compiled
     ASM emission spans from WLA `.sym`, failing loud on any collision or
     ASM-induced stream corruption.

Usage:
  python3 Scripts/Build/check_rom_pack_overlap.py --check-range 0x318000..0x319000
  python3 Scripts/Build/check_rom_pack_overlap.py --check-snes 0xE38000..0xE39000
  python3 Scripts/Build/check_rom_pack_overlap.py --rom Roms/oos168x.sfc --base-rom Roms/oos168.sfc --symbols Roms/oos168x.sym
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import re
import sys
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
for _rel in ("Scripts/Build", "Scripts/Generate"):
    _p = str(REPO_ROOT / _rel)
    if _p not in sys.path:
        sys.path.insert(0, _p)

import check_org_overlap as coo  # noqa: E402
import lyra_native_loaders as lnl  # noqa: E402
import lz2  # noqa: E402
import sheet_table  # noqa: E402

DEFAULT_MIN_BANK = 0x20

# OOSG v2 per-world $DF-$FE window pointer arrays in Bank $5D (stride $A0)
OOSG_BANK_SNES = 0x5DFC00
OOSG_HIGH_SNES = 0x5DFCA0
OOSG_LOW_SNES = 0x5DFD40
OOSG_WORLD_COUNT = 5
OOSG_WINDOW_ROWS = 32  # $DF..$FE

# ASM source files allowed to emit graphics-sheet payload streams directly.
# Notice Dungeons/Data/kits/kits.asm is ONLY authorized for Dungeon-world
# (world=3) OOSG window rows ($F3/$F4/$FD/$FE), NEVER for base global sheets
# ($00-$DE) packed into Bank $63.
AUTHORIZED_GLOBAL_SHEET_EMITTERS = frozenset({
    "Core/gfx_sheet_table.asm",
    "Core/Generated/source_sprite_sheets/sheet_overrides.asm",
    "Core/Generated/menu_icons/menu_icon_overrides.asm",
    "Core/Generated/dungeon_bg_sheets/bg_sheet_overrides.asm",
    "Overworld/custom_gfx.asm",
    "Overworld/minish_village_sheets.asm",
})
AUTHORIZED_DUNGEON_WINDOW_EMITTERS = AUTHORIZED_GLOBAL_SHEET_EMITTERS | frozenset({
    "Dungeons/Data/kits/kits.asm",
})
AUTHORIZED_NATIVE_DIR_EMITTERS = frozenset({
    ".cache/special_overworld_native_data.asm",
    "Overworld/ZSCustomOverworld.asm",
})
AUTHORIZED_NATIVE_CODE_EMITTERS = frozenset({
    "Overworld/lyra_native_loaders.asm",
    "Overworld/lyra_actor_stream.asm",
    "Overworld/lyra_tail_events.asm",
})

# Canonical ASM-owned ROM spans in expanded banks ($20+). Used alongside fresh
# `.sym` slices and static ASM source scanning so standalone pre-write packers
# always fail loud even without a compiled `.sym` file.
# Tuples: (start_pc, end_pc_exclusive, owner_source, detail)
CANONICAL_ASM_OWNED_SPANS: tuple[tuple[int, int, str, str], ...] = (
    (0x103000, 0x108000, "Music/song_banks.asm", "Bank $20 OW song upload chain & lost_woods.asm"),
    (0x11FC00, 0x120000, "Core/gfx_sheet_table.asm", "Bank $23 top 1 KiB relocated gfx sheet helpers & pointer tables"),
    (0x12E000, 0x130000, "Dungeons/generated/water_fill_table.asm", "Bank $25 water fill table"),
    (0x140000, 0x148000, "Overworld/ZSCustomOverworld.asm", "Bank $28 ZSCustomOverworld & native directory"),
    (0x150000, 0x158000, "Sprites/Bosses/ganondorf.asm", "Bank $2A Ganondorf code/data"),
    (0x178000, 0x180000, "Core/message.asm", "Bank $2F expanded messages & progression helpers"),
    (0x180000, 0x1A8000, "Sprites/all_sprites.asm", "Banks $30-$34 sprite/overworld/dungeon ASM"),
    (0x100900, 0x102900, "Dungeons/mirror_shield_light.asm", "Bank $20 Mirror Shield lighting"),
    (0x200000, 0x210000, "Overworld/world_map.asm", "Banks $40-$41 world map & source sprite sheets"),
    (0x210000, 0x218000, "Masks/all_masks.asm", "Bank $42 masks & bestiary"),
    (0x218000, 0x21A000, "Core/Generated/menu_icons/menu_icon_overrides.asm", "Bank $43 menu icons"),
    (0x21A000, 0x21E000, "Core/Generated/source_sprite_sheets/sheet_overrides.asm", "Bank $43 source graphics overflow"),
    (0x21E000, 0x220000, "Sprites/NPCs/syrup_hut.asm", "Bank $43 Syrup hut"),
    (0x220000, 0x228000, "Dungeons/wall_profile_selector.asm", "Bank $44 docks/wall_profile_selector/sheet overflow"),
    (0x238000, 0x240000, "Core/Generated/source_sprite_sheets/sheet_overrides.asm", "Bank $47 source sprite sheets & D4 frames"),
    (0x2C6000, 0x2C7000, "Dungeons/sky_elevation.asm", "Bank $58 Sky elevation"),
    (0x2CAB00, 0x2CC000, "Sprites/NPCs/syrup_hut.asm", "Bank $59 Syrup graphic pages 0-2"),
    (0x2E8000, 0x2EA000, "Core/Generated/dungeon_bg_sheets/bg_sheet_overrides.asm", "Bank $5D Dungeon BG sheets ($5D8000-$5D9FFF)"),
    (0x2EFC00, 0x2F0000, "Core/gfx_sheet_table.asm", "Bank $5D OOSG v2 per-world $DF-$FE window tables, world-select block and lookup ($5DFC00-$5DFFFF)"),
    (0x310000, 0x318000, "Masks/all_masks.asm", "Bank $62 Shrine of Origins ($628000-$62BFFF) & ship_c3_somaria_chest ($62C000+)"),
    (0x318000, 0x320000, "Dungeons/Data/kits/kits.asm", "Bank $63 WallSel kit streams, S3 DFR1 and WallSel_Data ($63BE00-$63FFFF)"),
    (0x344000, 0x347000, "Dungeons/Data/wall_profiles/wall_profiles.asm", "Bank $68 WallSel_SlotSrc + WallSel_SlotLen ($68C000-$68EFFF)"),
    (0x368000, 0x36CB00, "Overworld/colorsub_lut.asm", "Bank $6D ColorSub Split-Channel (BG10+R5) LUT ($ED8000-$EDCAFF)"),
)

ASM_SCAN_DIRS = (
    "Core",
    "Data/graphics",
    "Dungeons",
    "Items",
    "Masks",
    "Menu",
    "Music",
    "Overworld",
    "Sprites",
    "Util",
)
ORG_HEX_RE = re.compile(r"^\s*org\s+\$([0-9A-Fa-f]{6})\b", re.IGNORECASE)
HOOK_PROTECTED_SIZE_RE = re.compile(r"\bprotected_size=(\d+)\b")
ASSERT_PC_END_RE = re.compile(
    r"^\s*assert\s+pc\(\)\s*(?:<=?|==)\s*\$([0-9A-Fa-f]{6})\b",
    re.IGNORECASE,
)


class RomPackOverlapError(RuntimeError):
    """Raised when a ROM packer target range overlaps an ASM-owned ROM span."""


@dataclass(frozen=True)
class AsmOwnedSpan:
    start_pc: int
    end_pc: int  # exclusive
    source: str
    start_line: int
    last_line: int
    kind: str  # "sym_slice" | "asm_org" | "canonical_reserve"
    detail: str = ""

    @property
    def bank(self) -> int:
        return self.start_pc >> 15

    def to_dict(self) -> dict[str, Any]:
        return {
            "bank": f"0x{self.bank:02X}",
            "start_pc": f"0x{self.start_pc:06X}",
            "end_pc": f"0x{self.end_pc:06X}",
            "start_snes": f"${coo.pc_to_snes(self.start_pc):06X}",
            "end_snes": f"${coo.pc_to_snes(max(self.start_pc, self.end_pc - 1)):06X}",
            "source": self.source,
            "lines": f"{self.start_line}-{self.last_line}" if self.start_line else "",
            "kind": self.kind,
            "detail": self.detail,
        }


@dataclass(frozen=True)
class PackRegion:
    name: str
    kind: str  # "base_sheet" | "relocated_sheet" | "oosg_window_sheet" | "native_dir" | "proposed_range"
    start_pc: int
    end_pc: int  # exclusive
    snes_addr: int
    detail: str = ""
    sheet_id: int | None = None
    world_index: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "kind": self.kind,
            "start_pc": f"0x{self.start_pc:06X}",
            "end_pc": f"0x{self.end_pc:06X}",
            "size": max(0, self.end_pc - self.start_pc),
            "snes": f"${self.snes_addr:06X}",
            "detail": self.detail,
        }


@dataclass(frozen=True)
class PackOverlapViolation:
    pack_region: PackRegion
    asm_span: AsmOwnedSpan | None
    overlap_start_pc: int
    overlap_end_pc: int
    reason: str

    def format_diagnostic(self) -> str:
        s_snes = coo.pc_to_snes(self.overlap_start_pc)
        e_snes = coo.pc_to_snes(max(self.overlap_start_pc, self.overlap_end_pc - 1))
        bank = self.overlap_start_pc >> 15
        nbytes = max(0, self.overlap_end_pc - self.overlap_start_pc)
        pr = self.pack_region
        lines = [
            f"ROM-pack overlap in Bank ${bank:02X} (PC 0x{self.overlap_start_pc:06X}..0x{self.overlap_end_pc:06X}, "
            f"SNES ${s_snes:06X}..${e_snes:06X}, {nbytes} B): {self.reason}",
            f"  Packer region : {pr.name} [{pr.kind}] PC 0x{pr.start_pc:06X}..0x{pr.end_pc:06X} (SNES ${pr.snes_addr:06X}) {pr.detail}",
        ]
        if self.asm_span is not None:
            sp = self.asm_span
            loc = f"{sp.source}:{sp.start_line}-{sp.last_line}" if sp.start_line else sp.source
            lines.append(
                f"  ASM owner     : {loc} [{sp.kind}] PC 0x{sp.start_pc:06X}..0x{sp.end_pc:06X} {sp.detail}"
            )
        return "\n".join(lines)

    def to_dict(self) -> dict[str, Any]:
        return {
            "bank": f"0x{self.overlap_start_pc >> 15:02X}",
            "overlap_start_pc": f"0x{self.overlap_start_pc:06X}",
            "overlap_end_pc": f"0x{self.overlap_end_pc:06X}",
            "overlap_bytes": max(0, self.overlap_end_pc - self.overlap_start_pc),
            "reason": self.reason,
            "pack_region": self.pack_region.to_dict(),
            "asm_span": self.asm_span.to_dict() if self.asm_span else None,
        }


def snes_to_pc(address: int) -> int | None:
    """Convert LoROM / FastROM 24-bit SNES address to unheadered PC offset."""
    bank, offset = (address >> 16) & 0xFF, address & 0xFFFF
    if bank in (0x7E, 0x7F):
        return None
    if offset < 0x8000 and not (0x40 <= (bank & 0x7F) <= 0x6F):
        return None
    return ((bank & 0x7F) << 15) | (offset & 0x7FFF)


def parse_hex_int(tok: str) -> int:
    s = tok.strip()
    if s.startswith("$"):
        return int(s[1:], 16)
    return int(s, 0)


def parse_range_spec(spec: str, *, is_snes: bool = False) -> tuple[int, int]:
    """Parse 'START..END' or 'START-END' or 'START+LEN' into (start_pc, end_pc_exclusive)."""
    s = spec.strip()
    if "+" in s:
        a_s, len_s = s.split("+", 1)
        a = parse_hex_int(a_s)
        length = parse_hex_int(len_s)
        if length <= 0:
            raise ValueError(f"Range length must be > 0: {spec!r}")
        if is_snes:
            pc_a = snes_to_pc(a)
            if pc_a is None:
                raise ValueError(f"Unmapped SNES address: {a_s!r}")
            return pc_a, pc_a + length
        return a, a + length

    sep = ".." if ".." in s else ("-" if "-" in s else None)
    if sep is None:
        val = parse_hex_int(s)
        if is_snes:
            pc_v = snes_to_pc(val)
            if pc_v is None:
                raise ValueError(f"Unmapped SNES address: {s!r}")
            return pc_v, pc_v + 1
        return val, val + 1

    a_s, b_s = s.split(sep, 1)
    a = parse_hex_int(a_s)
    b = parse_hex_int(b_s)
    if is_snes:
        pc_a = snes_to_pc(a)
        pc_b = snes_to_pc(b)
        if pc_a is None or pc_b is None:
            raise ValueError(f"Unmapped SNES address in range: {spec!r}")
        a, b = pc_a, pc_b
    if b < a:
        raise ValueError(f"Reversed range: {spec!r}")
    # Treat inclusive hex end like 0x31FFFF -> 0x320000 if end is odd/bank-end, else exclusive if already aligned.
    end_excl = b if (b > a and (b & 0x7FFF) == 0) else (b + 1 if b == a or (b & 0xFF) == 0xFF else b)
    if end_excl <= a:
        end_excl = a + 1
    return a, end_excl


def scan_static_asm_spans(root: Path = REPO_ROOT, *, min_bank: int = DEFAULT_MIN_BANK) -> list[AsmOwnedSpan]:
    """Statically scan tracked ASM sources for expanded-bank `org $XXXXXX` + `assert pc() <=` spans."""
    spans: list[AsmOwnedSpan] = []
    root = root.resolve()
    asm_files: list[Path] = []
    main_asm = root / "Oracle_main.asm"
    if main_asm.is_file():
        asm_files.append(main_asm)
    for rel_dir in ASM_SCAN_DIRS:
        d = root / rel_dir
        if d.is_dir():
            asm_files.extend(sorted(d.rglob("*.asm")))

    for path in asm_files:
        rel = path.relative_to(root).as_posix()
        try:
            lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        cur_org_pc: int | None = None
        cur_org_line = 0
        cur_org_bank = 0
        cur_org_size: int | None = None
        for lineno, raw in enumerate(lines, 1):
            code = raw.split(";", 1)[0].strip()
            if not code:
                continue
            m_org = ORG_HEX_RE.match(code)
            if m_org:
                if cur_org_pc is not None:
                    est_end = (
                        cur_org_pc + cur_org_size
                        if cur_org_size is not None and cur_org_size > 0
                        else min((cur_org_bank + 1) * 0x8000, cur_org_pc + 0x100)
                    )
                    # Close previous unbounded org in this file conservatively to protected_size (or +0x100).
                    spans.append(AsmOwnedSpan(
                        start_pc=cur_org_pc,
                        end_pc=est_end,
                        source=rel,
                        start_line=cur_org_line,
                        last_line=lineno - 1,
                        kind="asm_org",
                        detail=f"org ${coo.pc_to_snes(cur_org_pc):06X}",
                    ))
                    cur_org_pc = None
                    cur_org_size = None
                addr = int(m_org.group(1), 16)
                pc = snes_to_pc(addr)
                if pc is not None and (pc >> 15) >= min_bank:
                    cur_org_pc = pc
                    cur_org_line = lineno
                    cur_org_bank = pc >> 15
                    m_ps = HOOK_PROTECTED_SIZE_RE.search(raw)
                    cur_org_size = int(m_ps.group(1)) if m_ps else None
                continue

            m_end = ASSERT_PC_END_RE.match(code)
            if m_end and cur_org_pc is not None:
                end_addr = int(m_end.group(1), 16)
                end_bank = (end_addr >> 16) & 0x7F
                end_off = end_addr & 0xFFFF
                if end_off == 0x0000 and end_bank == cur_org_bank + 1:
                    end_pc = end_bank * 0x8000
                else:
                    end_pc = snes_to_pc(end_addr)
                if end_pc is not None and end_pc > cur_org_pc and (end_pc - cur_org_pc) <= 0x10000:
                    spans.append(AsmOwnedSpan(
                        start_pc=cur_org_pc,
                        end_pc=end_pc,
                        source=rel,
                        start_line=cur_org_line,
                        last_line=lineno,
                        kind="asm_org",
                        detail=f"org ${coo.pc_to_snes(cur_org_pc):06X}..assert ${end_addr:06X}",
                    ))
                    cur_org_pc = None
                    cur_org_size = None
        if cur_org_pc is not None:
            est_end = (
                cur_org_pc + cur_org_size
                if cur_org_size is not None and cur_org_size > 0
                else min((cur_org_bank + 1) * 0x8000, cur_org_pc + 0x100)
            )
            spans.append(AsmOwnedSpan(
                start_pc=cur_org_pc,
                end_pc=est_end,
                source=rel,
                start_line=cur_org_line,
                last_line=len(lines),
                kind="asm_org",
                detail=f"org ${coo.pc_to_snes(cur_org_pc):06X}",
            ))
    return spans


def collect_asm_owned_spans(
    *,
    symbols_path: Path | None = None,
    root: Path = REPO_ROOT,
    min_bank: int = DEFAULT_MIN_BANK,
    include_canonical: bool = True,
    include_static_scan: bool = False,
) -> list[AsmOwnedSpan]:
    """Collect ASM-owned ROM spans from `.sym`, static source scans, and canonical bank reservations."""
    spans: list[AsmOwnedSpan] = []

    if symbols_path is not None:
        slices = coo.extract_slices(symbols_path, root=root, min_bank=min_bank)
        for sl in slices:
            spans.append(AsmOwnedSpan(
                start_pc=sl.start_pc,
                end_pc=sl.end_pc,
                source=sl.start_file,
                start_line=sl.start_line,
                last_line=sl.last_line,
                kind="sym_slice",
                detail=f"emitted {sl.size} B",
            ))

    if include_static_scan or symbols_path is None:
        spans.extend(scan_static_asm_spans(root=root, min_bank=min_bank))

    if include_canonical:
        for start_pc, end_pc, source, detail in CANONICAL_ASM_OWNED_SPANS:
            if (start_pc >> 15) >= min_bank:
                spans.append(AsmOwnedSpan(
                    start_pc=start_pc,
                    end_pc=end_pc,
                    source=source,
                    start_line=0,
                    last_line=0,
                    kind="canonical_reserve",
                    detail=detail,
                ))

    return spans


def _is_authorized_overlap(region: PackRegion, span: AsmOwnedSpan) -> bool:
    """Return True only when the ASM span intentionally emits this exact packed artifact."""
    if region.kind == "proposed_range":
        return False
    if region.kind == "native_dir":
        if region.name == "native_dir_rec_300" and span.source in AUTHORIZED_NATIVE_CODE_EMITTERS:
            return True
        return span.source in AUTHORIZED_NATIVE_DIR_EMITTERS
    if region.kind == "oosg_window_sheet":
        if region.world_index == 3 and region.sheet_id in (0xF3, 0xF4, 0xFD, 0xFE):
            return span.source in AUTHORIZED_DUNGEON_WINDOW_EMITTERS
        return span.source in AUTHORIZED_GLOBAL_SHEET_EMITTERS
    if region.kind in ("base_sheet", "relocated_sheet"):
        if span.source in AUTHORIZED_GLOBAL_SHEET_EMITTERS:
            # Core/gfx_sheet_table.asm only owns the top 1 KiB helper/empty stream in Bank $23.
            return True
    return False


def check_regions_against_asm_spans(
    regions: list[PackRegion],
    asm_spans: list[AsmOwnedSpan],
) -> list[PackOverlapViolation]:
    """Return every unauthorized overlap between packed ROM regions and ASM-owned spans."""
    violations: list[PackOverlapViolation] = []
    seen: set[tuple[str, int, int, str]] = set()
    for reg in regions:
        if reg.end_pc <= reg.start_pc:
            continue
        # Prefer exact sym_slice diagnostics over coarse canonical reserves when both overlap.
        hits: list[AsmOwnedSpan] = []
        for sp in asm_spans:
            if sp.end_pc <= reg.start_pc or sp.start_pc >= reg.end_pc:
                continue
            if _is_authorized_overlap(reg, sp):
                continue
            hits.append(sp)
        if not hits:
            continue
        sym_hits = [h for h in hits if h.kind == "sym_slice"]
        chosen = sym_hits if sym_hits else hits
        for sp in chosen:
            ov_start = max(reg.start_pc, sp.start_pc)
            ov_end = min(reg.end_pc, sp.end_pc)
            key = (reg.name, ov_start, ov_end, sp.source)
            if key in seen:
                continue
            seen.add(key)
            violations.append(PackOverlapViolation(
                pack_region=reg,
                asm_span=sp,
                overlap_start_pc=ov_start,
                overlap_end_pc=ov_end,
                reason=f"{reg.name} intersects ASM-owned span in {sp.source}",
            ))
    return violations


def assert_pack_range_safe(
    start_pc: int,
    end_pc: int,
    *,
    symbols_path: Path | None = None,
    root: Path = REPO_ROOT,
    label: str = "packer",
    min_bank: int = DEFAULT_MIN_BANK,
) -> None:
    """Guard API for ROM-side packer scripts: raises RomPackOverlapError on ASM overlap."""
    if end_pc <= start_pc:
        raise ValueError(f"Invalid pack range: 0x{start_pc:06X}..0x{end_pc:06X}")
    spans = collect_asm_owned_spans(
        symbols_path=symbols_path,
        root=root,
        min_bank=min_bank,
        include_canonical=True,
        include_static_scan=True,
    )
    reg = PackRegion(
        name=label,
        kind="proposed_range",
        start_pc=start_pc,
        end_pc=end_pc,
        snes_addr=coo.pc_to_snes(start_pc),
        detail=f"{end_pc - start_pc} B write target",
    )
    violations = check_regions_against_asm_spans([reg], spans)
    if violations:
        msg = "\n".join(v.format_diagnostic() for v in violations)
        raise RomPackOverlapError(msg)


def _extract_sheet_regions(
    rom: bytes,
    layout: str,
    *,
    min_bank: int = DEFAULT_MIN_BANK,
    tag: str = "",
) -> tuple[list[PackRegion], list[dict[str, Any]]]:
    """Extract expanded-bank graphics sheet stream regions from a ROM table."""
    ext = sheet_table.stream_extents(rom, layout)
    regions: list[PackRegion] = []
    kind = "base_sheet" if layout == "base" else "relocated_sheet"
    prefix = f"{tag}:" if tag else ""
    for row in ext["rows"]:
        if (row["start_pc"] >> 15) < min_bank:
            continue
        regions.append(PackRegion(
            name=f"{prefix}{layout}_sheet_0x{row['id']:02X}",
            kind=kind,
            start_pc=row["start_pc"],
            end_pc=row["end_pc"],
            snes_addr=row["pointer"],
            detail=f"encoding={row['encoding']} decoded={row['decoded_size']}B",
            sheet_id=row["id"],
        ))
    return regions, ext["errors"]


def _extract_oosg_window_regions(
    rom: bytes,
    *,
    min_bank: int = DEFAULT_MIN_BANK,
) -> list[PackRegion]:
    """Extract expanded-bank OOSG v1 per-world $DF-$FE window sheet streams."""
    bank_pc = snes_to_pc(OOSG_BANK_SNES)
    high_pc = snes_to_pc(OOSG_HIGH_SNES)
    low_pc = snes_to_pc(OOSG_LOW_SNES)
    assert bank_pc is not None and high_pc is not None and low_pc is not None
    if low_pc + OOSG_WORLD_COUNT * OOSG_WINDOW_ROWS > len(rom):
        return []
    regions: list[PackRegion] = []
    for world in range(OOSG_WORLD_COUNT):
        for slot in range(OOSG_WINDOW_ROWS):
            idx = world * OOSG_WINDOW_ROWS + slot
            b = rom[bank_pc + idx]
            h = rom[high_pc + idx]
            l = rom[low_pc + idx]
            ptr = (b << 16) | (h << 8) | l
            if ptr == 0 or ptr == 0xFFFFFF:
                continue
            start_pc = snes_to_pc(ptr)
            if start_pc is None or (start_pc >> 15) < min_bank or start_pc >= len(rom):
                continue
            sheet_id = 0xDF + slot
            try:
                _dec, consumed = lz2.decompress(rom, start_pc)
            except Exception:
                consumed = 1
            regions.append(PackRegion(
                name=f"oosg_w{world}_sheet_0x{sheet_id:02X}",
                kind="oosg_window_sheet",
                start_pc=start_pc,
                end_pc=start_pc + max(1, consumed),
                snes_addr=ptr,
                detail=f"world={world} sheet=0x{sheet_id:02X}",
                sheet_id=sheet_id,
                world_index=world,
            ))
    return regions


def _extract_native_directory_regions(
    rom: bytes,
    *,
    min_bank: int = DEFAULT_MIN_BANK,
) -> list[PackRegion]:
    """Extract native Special Overworld directory payload spans (PC $147000)."""
    try:
        info = lnl.read_native_directory(rom, experimental_page_tile16=True)
    except Exception:
        return []
    if info is None:
        return []
    _cap, _bank, entries = info
    regions: list[PackRegion] = []
    for rec_id, (snes_addr, byte_len) in sorted(entries.items()):
        pc = snes_to_pc(snes_addr)
        if pc is None or (pc >> 15) < min_bank:
            continue
        size = max(1, int(byte_len))
        regions.append(PackRegion(
            name=f"native_dir_rec_{rec_id}",
            kind="native_dir",
            start_pc=pc,
            end_pc=pc + size,
            snes_addr=snes_addr,
            detail=f"record_id={rec_id} len={size}",
        ))
    return regions


def audit_rom_pack_overlaps(
    *,
    rom_path: Path,
    symbols_path: Path | None = None,
    base_rom_path: Path | None = None,
    root: Path = REPO_ROOT,
    min_bank: int = DEFAULT_MIN_BANK,
) -> dict[str, Any]:
    """Audit packed sheets & native directory records in a ROM against ASM-owned spans."""
    rom = rom_path.read_bytes()
    # When symbols are available, rely strictly on actual assembled `.sym` spans
    # (no false positives from inactive conditional banks); otherwise fall back
    # to canonical + static ASM spans.
    asm_spans = collect_asm_owned_spans(
        symbols_path=symbols_path,
        root=root,
        min_bank=min_bank,
        include_canonical=(symbols_path is None),
        include_static_scan=(symbols_path is None),
    )

    regions: list[PackRegion] = []
    decode_errors: list[dict[str, Any]] = []
    violations: list[PackOverlapViolation] = []

    is_relocated = sheet_table.relocated(rom)
    # 1. Inspect active sheet table(s) in the target ROM.
    if is_relocated:
        rel_regs, rel_errs = _extract_sheet_regions(rom, "relocated", min_bank=min_bank)
        regions.extend(rel_regs)
        decode_errors.extend({"layout": "relocated", **e} for e in rel_errs)
        regions.extend(_extract_oosg_window_regions(rom, min_bank=min_bank))
    else:
        base_regs, base_errs = _extract_sheet_regions(rom, "base", min_bank=min_bank)
        regions.extend(base_regs)
        decode_errors.extend({"layout": "base", **e} for e in base_errs)

    # 2. If base_rom is provided, also verify every expanded-bank base sheet
    # whose pointer is still live in the compiled ROM was not clobbered by ASM!
    if base_rom_path is not None and base_rom_path.is_file():
        base_rom = base_rom_path.read_bytes()
        base_regs, _ = _extract_sheet_regions(base_rom, "base", min_bank=min_bank, tag="base")
        for breg in base_regs:
            if breg.sheet_id is None:
                continue
            # Check whether compiled ROM still points this sheet ID at the same address.
            live_ptr = sheet_table.ptr(rom, breg.sheet_id)
            if live_ptr != breg.snes_addr:
                # ASM intentionally repointed this sheet ID (e.g. sheet_overrides.asm).
                continue
            regions.append(breg)
            # Also check if ASM overwrote the bytes of this still-referenced base sheet!
            if base_rom[breg.start_pc:breg.end_pc] != rom[breg.start_pc:breg.end_pc]:
                # Find colliding ASM span if any.
                matching = [
                    sp for sp in asm_spans
                    if sp.end_pc > breg.start_pc and sp.start_pc < breg.end_pc
                    and not _is_authorized_overlap(breg, sp)
                ]
                sp = matching[0] if matching else None
                ov_s = max(breg.start_pc, sp.start_pc) if sp else breg.start_pc
                ov_e = min(breg.end_pc, sp.end_pc) if sp else breg.end_pc
                violations.append(PackOverlapViolation(
                    pack_region=breg,
                    asm_span=sp,
                    overlap_start_pc=ov_s,
                    overlap_end_pc=ov_e,
                    reason=(
                        f"Base ROM sheet 0x{breg.sheet_id:02X} is still referenced at "
                        f"${breg.snes_addr:06X} in compiled ROM, but its payload bytes were modified at build time"
                    ),
                ))

    # 3. Inspect native Special Overworld directory records.
    regions.extend(_extract_native_directory_regions(rom, min_bank=min_bank))

    # 4. Run span intersection check across all extracted packed regions.
    violations.extend(check_regions_against_asm_spans(regions, asm_spans))

    # Deduplicate violations by (pack_region.name, overlap_start_pc, overlap_end_pc, reason)
    deduped: list[PackOverlapViolation] = []
    seen_v: set[tuple[str, int, int, str]] = set()
    for v in violations:
        key = (v.pack_region.name, v.overlap_start_pc, v.overlap_end_pc, v.reason)
        if key not in seen_v:
            seen_v.add(key)
            deduped.append(v)

    # Flag any sheet decode errors whose pointer landed in an expanded bank overlapping ASM.
    for err in decode_errors:
        sid = err.get("id")
        if sid is None:
            continue
        ptr = sheet_table.ptr(rom, sid) if err["layout"] == "relocated" else (
            (rom[sheet_table.pc(sheet_table.TBL_BANK) + sid] << 16)
            | (rom[sheet_table.pc(sheet_table.TBL_HIGH) + sid] << 8)
            | rom[sheet_table.pc(sheet_table.TBL_LOW) + sid]
        )
        pc = snes_to_pc(ptr)
        if pc is None or (pc >> 15) < min_bank:
            continue
        matching = [sp for sp in asm_spans if sp.start_pc <= pc < sp.end_pc]
        if matching:
            reg = PackRegion(
                name=f"{err['layout']}_sheet_0x{sid:02X}",
                kind="relocated_sheet" if err["layout"] == "relocated" else "base_sheet",
                start_pc=pc,
                end_pc=pc + 1,
                snes_addr=ptr,
                detail=f"decode_error={err['error']}",
                sheet_id=sid,
            )
            deduped.append(PackOverlapViolation(
                pack_region=reg,
                asm_span=matching[0],
                overlap_start_pc=pc,
                overlap_end_pc=pc + 1,
                reason=f"Sheet 0x{sid:02X} at ${ptr:06X} failed LZ2 decode inside ASM-owned {matching[0].source} ({err['error']})",
            ))

    return {
        "tool": "oos-rom-pack-overlap",
        "schema_version": 1,
        "rom": str(rom_path),
        "base_rom": str(base_rom_path) if base_rom_path else None,
        "symbols": str(symbols_path) if symbols_path else None,
        "min_bank": f"0x{min_bank:02X}",
        "asm_span_count": len(asm_spans),
        "pack_region_count": len(regions),
        "violation_count": len(deduped),
        "violations": [v.to_dict() for v in deduped],
        "_violation_objects": deduped,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rom", type=Path, default=None, help="Compiled or staged ROM to audit")
    parser.add_argument("--base-rom", type=Path, default=None, help="Optional unpatched base ROM to compare against compiled ROM")
    parser.add_argument("--symbols", type=Path, default=None, help="Fresh Asar WLA .sym file")
    parser.add_argument("--root", type=Path, default=REPO_ROOT, help="Repository root")
    parser.add_argument("--min-bank", type=lambda x: int(x, 0), default=DEFAULT_MIN_BANK, help="Minimum expanded bank (default: 0x20)")
    parser.add_argument("--check-range", action="append", default=[], help="Pre-write PC range check: START..END or START+LEN")
    parser.add_argument("--check-snes", action="append", default=[], help="Pre-write SNES range check: $E38000..$E39000 or $638000+0x1000")
    parser.add_argument("--check-bank", action="append", default=[], help="Pre-write full bank check: e.g. 0x63 or $63")
    parser.add_argument("--list-owned-banks", action="store_true", help="Print summary of ASM-owned expanded banks and exit 0")
    parser.add_argument("--label", default="rom_packer", help="Packer label for pre-write diagnostics")
    parser.add_argument("--json", action="store_true", dest="print_json", help="Emit JSON report to stdout")
    args = parser.parse_args(argv)

    if args.list_owned_banks:
        spans = collect_asm_owned_spans(
            symbols_path=args.symbols,
            root=args.root,
            min_bank=args.min_bank,
            include_canonical=True,
            include_static_scan=True,
        )
        by_bank: dict[int, set[str]] = {}
        for sp in spans:
            for b in range(sp.start_pc >> 15, ((sp.end_pc - 1) >> 15) + 1):
                by_bank.setdefault(b, set()).add(sp.source)
        if args.print_json:
            print(json.dumps({f"0x{b:02X}": sorted(srcs) for b, srcs in sorted(by_bank.items())}, indent=2))
        else:
            for b, srcs in sorted(by_bank.items()):
                print(f"Bank ${b:02X} (PC 0x{b*0x8000:06X}..0x{(b+1)*0x8000-1:06X}): {', '.join(sorted(srcs))}")
        return 0

    has_prewrite = bool(args.check_range or args.check_snes or args.check_bank)
    if not has_prewrite and args.rom is None:
        parser.error("Provide --rom, --list-owned-banks, and/or --check-range / --check-snes / --check-bank")

    all_violations: list[PackOverlapViolation] = []
    report: dict[str, Any] = {
        "tool": "oos-rom-pack-overlap",
        "schema_version": 1,
        "min_bank": f"0x{args.min_bank:02X}",
        "violations": [],
    }

    try:
        if has_prewrite:
            spans = collect_asm_owned_spans(
                symbols_path=args.symbols,
                root=args.root,
                min_bank=args.min_bank,
                include_canonical=True,
                include_static_scan=True,
            )
            proposed: list[PackRegion] = []
            for spec in args.check_range:
                s_pc, e_pc = parse_range_spec(spec, is_snes=False)
                proposed.append(PackRegion(
                    name=f"{args.label}({spec})",
                    kind="proposed_range",
                    start_pc=s_pc,
                    end_pc=e_pc,
                    snes_addr=coo.pc_to_snes(s_pc),
                    detail="pre-write PC range",
                ))
            for spec in args.check_snes:
                s_pc, e_pc = parse_range_spec(spec, is_snes=True)
                proposed.append(PackRegion(
                    name=f"{args.label}({spec})",
                    kind="proposed_range",
                    start_pc=s_pc,
                    end_pc=e_pc,
                    snes_addr=coo.pc_to_snes(s_pc),
                    detail="pre-write SNES range",
                ))
            for bank_tok in args.check_bank:
                bank = parse_hex_int(bank_tok) & 0x7F
                s_pc = bank * 0x8000
                e_pc = (bank + 1) * 0x8000
                proposed.append(PackRegion(
                    name=f"{args.label}(bank 0x{bank:02X})",
                    kind="proposed_range",
                    start_pc=s_pc,
                    end_pc=e_pc,
                    snes_addr=coo.pc_to_snes(s_pc),
                    detail=f"pre-write full Bank ${bank:02X}",
                ))
            pre_violations = check_regions_against_asm_spans(proposed, spans)
            all_violations.extend(pre_violations)
            report["prewrite_checked"] = [p.to_dict() for p in proposed]

        if args.rom is not None:
            rom_rep = audit_rom_pack_overlaps(
                rom_path=args.rom,
                symbols_path=args.symbols,
                base_rom_path=args.base_rom,
                root=args.root,
                min_bank=args.min_bank,
            )
            all_violations.extend(rom_rep.pop("_violation_objects"))
            report.update(rom_rep)
    except (OSError, ValueError) as exc:
        print(f"[-] Error: {exc}", file=sys.stderr)
        return 1

    report["violation_count"] = len(all_violations)
    report["violations"] = [v.to_dict() for v in all_violations]

    if args.print_json:
        print(json.dumps(report, indent=2))
    elif all_violations:
        print(f"[!] {len(all_violations)} ROM-pack / ASM-bank overlap(s) detected:", file=sys.stderr)
        for v in all_violations[:30]:
            print(v.format_diagnostic(), file=sys.stderr)
        if len(all_violations) > 30:
            print(f"  ... {len(all_violations) - 30} additional overlap(s)", file=sys.stderr)
    else:
        print(f"[+] No ROM-pack overlaps with ASM-owned banks (>= ${args.min_bank:02X}).")

    return 1 if all_violations else 0


if __name__ == "__main__":
    raise SystemExit(main())

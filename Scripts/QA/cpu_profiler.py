#!/usr/bin/env python3
"""SNES CPU & lag profiler for Oracle of Secrets headless Mesen2 runs.

Measures per-frame SNES execution health with minimal socket overhead:
  - NMI / game-frame counter ($7E001A) vs emulation frame ticks -> lag frames,
    lag percentage, and consecutive lag streaks.
  - BossKit load meter WRAM ($7FF380..$7FF384): scanlines past NMI (225),
    running peak, soft-line overruns (>= 205), NMI wraps ($FF), and shed frames.
  - PPU scanline / V-counter & CPU PC sampling via Mesen2 `STATEINSPECT` (with
    automatic fallback to `CPU`), plus optional `TRACE` bursts on lag spikes.
  - Fast symbol resolution against `.mlb` (`SnesPrgRom:BBAAAA:Name`, `PRG:`, `P:`,
    `SnesWorkRam:`) and WLA `.sym` (`BB:AAAA Name`) with LoROM FastROM mirror
    handling (`$80..$FF` -> `$00..$7F`).

Outputs:
  - `cpu_profile.json`: structured summary, per-phase breakdown, worst lag
    frames, top PC/symbol hotspots (overall & lag-only), bank distribution, and
    compact frame timeline.
  - `cpu_profile.md`: concise markdown report for QA / review boards.

Offline-safe: all parsing, symbol resolution, lag/streak math, hotspot
aggregation, and report emitters run without an emulator.
"""
from __future__ import annotations

import argparse
import bisect
import json
import math
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

# Oracle of Secrets WRAM addresses for frame / load telemetry
NMI_FRAME_COUNTER = 0x7E001A      # u8: increments once per completed NMI/main frame
MODULE_ADDR = 0x7E0010            # u8: main game module
SUBMODULE_ADDR = 0x7E0011         # u8: submodule
ROOM_ADDR = 0x7E00A0              # u16: underworld room ID
AREA_ADDR = 0x7E008A              # u8: overworld area ID
INDOORS_ADDR = 0x7E001B           # u8: 0=OW, 1=UW

# BossKit load meter (Sprites/Bosses/boss_kit.asm:22-27)
BOSSKIT_BASE = 0x7FF380
BOSSKIT_LEN = 5
BOSSKIT_LOAD_LINE = 0x7FF380      # scanlines past NMI (225); 0xFF = past next NMI
BOSSKIT_LOAD_PEAK = 0x7FF381      # peak load line since BossKit_Reset
BOSSKIT_SHED = 0x7FF382           # frames left refusing new garnish/attacks
BOSSKIT_SHED_COUNT = 0x7FF383     # samples over soft line (wraps u8)
BOSSKIT_QUAKE = 0x7FF384          # earthquake frames remaining
BOSSKIT_SOFT_LINE = 205           # Sprites/Bosses/boss_kit.asm !BossKit_SoftLine

# NTSC SNES frame geometry
SNES_TOTAL_SCANLINES = 262
SNES_VBLANK_START = 225

_SYM_LINE_RE = re.compile(r"^([0-9A-Fa-f]{2}):([0-9A-Fa-f]{4})\s+(\S+)$")
_MACRO_LABEL_RE = re.compile(r"^:(?:macro|anon)_")


def _parse_int(value: Any, default: int | None = None) -> int | None:
    if value is None:
        return default
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    text = str(value).strip().strip('"')
    if not text:
        return default
    try:
        if text.startswith("$"):
            return int(text[1:], 16)
        if text.lower().startswith("0x"):
            return int(text, 16)
        if all(c in "0123456789abcdefABCDEF" for c in text) and any(c in "abcdefABCDEF" for c in text):
            return int(text, 16)
        return int(text, 0)
    except ValueError:
        try:
            return int(text, 16)
        except ValueError:
            return default


def _lorom_pc_to_snes(pc_offset: int) -> int:
    """Convert a LoROM file offset (0..4MB) to a 24-bit SNES address ($BB:8000-$FFFF)."""
    bank = (pc_offset >> 15) & 0x7F
    addr = 0x8000 | (pc_offset & 0x7FFF)
    return (bank << 16) | addr


def _snes_is_rom(addr: int) -> bool:
    bank = (addr >> 16) & 0xFF
    low = addr & 0xFFFF
    if bank in (0x7E, 0x7F):
        return False
    if bank >= 0xC0:
        return True
    if 0x40 <= bank <= 0x7D:
        return True
    return low >= 0x8000


def _clean_symbol_name(name: str) -> str:
    """Strip common MLB prefix noise while keeping readable symbol identity."""
    return name.strip()


def _is_helper_local_label(name: str) -> bool:
    """Macro/anonymous sub-labels that should not shadow a parent function symbol."""
    return bool(_MACRO_LABEL_RE.match(name)) or name.startswith(":")


@dataclass(frozen=True)
class ResolvedSymbol:
    pc: int
    name: str
    symbol_addr: int
    offset: int
    bank: int

    @property
    def formatted(self) -> str:
        if self.offset == 0:
            return self.name
        return f"{self.name}+0x{self.offset:X}"

    def to_dict(self) -> dict[str, Any]:
        return {
            "pc": f"0x{self.pc:06X}",
            "symbol": self.name,
            "symbol_addr": f"0x{self.symbol_addr:06X}",
            "offset": self.offset,
            "bank": f"0x{self.bank:02X}",
            "formatted": self.formatted,
        }


class SymbolTable:
    """Fast SNES PC -> symbol resolver supporting `.mlb` and WLA `.sym` files."""

    def __init__(self, *, max_symbol_distance: int = 0x2000) -> None:
        self.max_symbol_distance = max_symbol_distance
        self._rom_entries: dict[int, str] = {}
        self._wram_entries: dict[int, str] = {}
        self._rom_addrs: list[int] = []
        self._rom_names: list[str] = []
        self._wram_addrs: list[int] = []
        self._wram_names: list[str] = []
        self._dirty = False
        self.sources: list[str] = []

    def __len__(self) -> int:
        return len(self._rom_entries) + len(self._wram_entries)

    def add(self, addr: int, name: str, *, is_wram: bool = False) -> None:
        name = _clean_symbol_name(name)
        if not name or _is_helper_local_label(name):
            return
        addr &= 0xFFFFFF
        target = self._wram_entries if (is_wram or ((addr >> 16) in (0x7E, 0x7F))) else self._rom_entries
        # Prefer primary/shorter non-local symbol names when multiple share an exact address
        existing = target.get(addr)
        if existing is None or (len(name) < len(existing) and "_" not in name[:2]):
            target[addr] = name
            self._dirty = True

    def _rebuild(self) -> None:
        if not self._dirty:
            return
        rom_sorted = sorted(self._rom_entries.items())
        self._rom_addrs = [a for a, _ in rom_sorted]
        self._rom_names = [n for _, n in rom_sorted]
        wram_sorted = sorted(self._wram_entries.items())
        self._wram_addrs = [a for a, _ in wram_sorted]
        self._wram_names = [n for _, n in wram_sorted]
        self._dirty = False

    def load_mlb_text(self, text: str, *, source: str = "<mlb>") -> int:
        added = 0
        for raw in text.splitlines():
            line = raw.strip()
            if not line or line.startswith(";"):
                continue
            parts = line.split(":")
            if len(parts) < 3:
                continue
            kind, addr_str, name = parts[0].strip(), parts[1].strip(), parts[2].strip()
            if not name or "-" in addr_str:
                # Range labels like `SnesWorkRam:7E0000-7E000F:Foo` -> anchor at start
                addr_str = addr_str.split("-", 1)[0]
            try:
                addr = int(addr_str, 16)
            except ValueError:
                continue

            if kind == "SnesPrgRom":
                # Oracle export_symbols.py emits full 24-bit SNES LoROM addresses (e.g. 2CDB58).
                # Standard Mesen2 .mlb may emit PC offsets (< 0x8000 in low 16 bits for LoROM).
                if addr < 0x8000:
                    snes_addr = _lorom_pc_to_snes(addr)
                elif (addr & 0xFFFF) < 0x8000 and (addr >> 16) < 0x40:
                    snes_addr = _lorom_pc_to_snes(addr)
                else:
                    snes_addr = addr
                self.add(snes_addr, name, is_wram=False)
                added += 1
            elif kind in ("PRG", "P"):
                # Short PRG offset (Mesen2 native LoROM PC offset)
                if addr >= 0x8000 and (addr >> 16) > 0:
                    snes_addr = addr
                else:
                    snes_addr = _lorom_pc_to_snes(addr)
                self.add(snes_addr, name, is_wram=False)
                added += 1
            elif kind in ("SnesWorkRam", "WORK", "R"):
                if addr < 0x20000:
                    addr = 0x7E0000 + addr
                self.add(addr, name, is_wram=True)
                added += 1
        self.sources.append(source)
        return added

    def load_sym_text(self, text: str, *, source: str = "<sym>") -> int:
        added = 0
        in_labels = False
        for raw in text.splitlines():
            line = raw.strip()
            if not line or line.startswith(";"):
                continue
            if line.startswith("[") and line.endswith("]"):
                in_labels = line.lower() == "[labels]"
                continue
            if not in_labels:
                continue
            m = _SYM_LINE_RE.match(line)
            if not m:
                continue
            bank = int(m.group(1), 16)
            off = int(m.group(2), 16)
            name = m.group(3)
            addr = (bank << 16) | off
            is_wram = bank in (0x7E, 0x7F)
            if not is_wram and bank == 0 and off < 0x8000:
                is_wram = True
                addr = 0x7E0000 | off
            self.add(addr, name, is_wram=is_wram)
            added += 1
        self.sources.append(source)
        return added

    def load_file(self, path: str | Path) -> int:
        p = Path(path)
        text = p.read_text(encoding="utf-8", errors="replace")
        if p.suffix.lower() == ".sym":
            return self.load_sym_text(text, source=str(p))
        return self.load_mlb_text(text, source=str(p))

    @classmethod
    def from_paths(cls, *paths: str | Path | None) -> "SymbolTable":
        table = cls()
        for path in paths:
            if path is None:
                continue
            p = Path(path)
            if p.is_file():
                table.load_file(p)
        return table

    @classmethod
    def discover(cls, rom_path: str | Path | None = None, repo_root: str | Path | None = None) -> "SymbolTable":
        """Auto-discover `.mlb` / `.sym` beside `rom_path` or in `Roms/oos168x.{mlb,sym}`."""
        candidates: list[Path] = []
        if rom_path is not None:
            rp = Path(rom_path)
            candidates.extend([
                rp.with_suffix(".mlb"),
                rp.with_suffix(".sym"),
                Path(str(rp) + ".mlb"),
            ])
        if repo_root is not None:
            rr = Path(repo_root)
            candidates.extend([
                rr / "Roms" / "oos168x.mlb",
                rr / "Roms" / "oos168x.sym",
            ])
        table = cls()
        seen: set[Path] = set()
        for cand in candidates:
            resolved = cand.resolve()
            if resolved in seen or not resolved.is_file():
                continue
            seen.add(resolved)
            table.load_file(resolved)
            if len(table) > 0:
                break
        return table

    def _lookup_sorted(self, addrs: list[int], names: list[str], target: int) -> ResolvedSymbol | None:
        if not addrs:
            return None
        idx = bisect.bisect_right(addrs, target) - 1
        if idx < 0:
            return None
        sym_addr = addrs[idx]
        # Never cross a 64KB SNES bank boundary when matching enclosing symbol
        if (sym_addr >> 16) != (target >> 16):
            return None
        dist = target - sym_addr
        if dist > self.max_symbol_distance:
            return None
        return ResolvedSymbol(
            pc=target,
            name=names[idx],
            symbol_addr=sym_addr,
            offset=dist,
            bank=(target >> 16) & 0xFF,
        )

    def resolve(self, pc: int) -> ResolvedSymbol:
        """Resolve a 24-bit SNES PC to the nearest enclosing symbol in the same bank."""
        self._rebuild()
        pc &= 0xFFFFFF
        bank = (pc >> 16) & 0xFF

        if bank in (0x7E, 0x7F):
            hit = self._lookup_sorted(self._wram_addrs, self._wram_names, pc)
            if hit is not None:
                return hit
            return ResolvedSymbol(pc=pc, name=f"WRAM_${pc:06X}", symbol_addr=pc, offset=0, bank=bank)

        # Exact bank lookup first
        hit = self._lookup_sorted(self._rom_addrs, self._rom_names, pc)
        if hit is not None:
            return hit

        # FastROM LoROM mirror: banks $80..$FF mirror $00..$7F
        if bank >= 0x80:
            mirrored = pc & 0x7FFFFF
            mhit = self._lookup_sorted(self._rom_addrs, self._rom_names, mirrored)
            if mhit is not None:
                return ResolvedSymbol(
                    pc=pc,
                    name=mhit.name,
                    symbol_addr=mhit.symbol_addr,
                    offset=mhit.offset,
                    bank=bank,
                )

        # Low WRAM mirror in banks $00..$3F / $80..$BF ($0000..$1FFF)
        if (pc & 0xFFFF) < 0x2000 and (bank <= 0x3F or (0x80 <= bank <= 0xBF)):
            wram_pc = 0x7E0000 | (pc & 0x1FFF)
            whit = self._lookup_sorted(self._wram_addrs, self._wram_names, wram_pc)
            if whit is not None:
                return ResolvedSymbol(
                    pc=pc,
                    name=whit.name,
                    symbol_addr=whit.symbol_addr,
                    offset=whit.offset,
                    bank=bank,
                )

        return ResolvedSymbol(pc=pc, name=f"bank_{bank:02X}_${pc & 0xFFFF:04X}", symbol_addr=pc, offset=0, bank=bank)


def _percentile(values: list[int | float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    k = (len(ordered) - 1) * (pct / 100.0)
    lo = math.floor(k)
    hi = math.ceil(k)
    if lo == hi:
        return float(ordered[int(k)])
    return float(ordered[lo] + (ordered[hi] - ordered[lo]) * (k - lo))


@dataclass
class FrameProfileSample:
    emu_frame: int
    delta_emu: int
    nmi_counter: int
    delta_nmi: int
    lag_frames: int
    lag_streak: int
    phase: str = ""
    module: int | None = None
    submodule: int | None = None
    room: int | None = None
    area: int | None = None
    pc: int | None = None
    symbol: str | None = None
    bank: int | None = None
    scanline: int | None = None
    ppu_cycle: int | None = None
    cpu_cycles: int | None = None
    forced_blank: bool = False
    bosskit_load_line: int | None = None
    bosskit_load_peak: int | None = None
    bosskit_shed: int | None = None
    bosskit_shed_count: int | None = None
    oam_visible: int | None = None
    trace_pcs: list[int] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "emu_frame": self.emu_frame,
            "delta_emu": self.delta_emu,
            "nmi": self.nmi_counter,
            "delta_nmi": self.delta_nmi,
            "lag_frames": self.lag_frames,
            "lag_streak": self.lag_streak,
            "phase": self.phase,
        }
        if self.module is not None:
            out["module"] = f"0x{self.module:02X}"
        if self.submodule is not None:
            out["submodule"] = f"0x{self.submodule:02X}"
        if self.room is not None:
            out["room"] = f"0x{self.room:03X}"
        if self.area is not None:
            out["area"] = f"0x{self.area:02X}"
        if self.pc is not None:
            out["pc"] = f"0x{self.pc:06X}"
        if self.symbol is not None:
            out["symbol"] = self.symbol
        if self.scanline is not None:
            out["scanline"] = self.scanline
        if self.ppu_cycle is not None:
            out["ppu_cycle"] = self.ppu_cycle
        if self.bosskit_load_line is not None:
            out["bosskit_load_line"] = self.bosskit_load_line
        if self.bosskit_shed is not None:
            out["bosskit_shed"] = self.bosskit_shed
        if self.oam_visible is not None:
            out["oam_visible"] = self.oam_visible
        if self.forced_blank:
            out["forced_blank"] = True
        return out


class CpuProfiler:
    """Per-frame SNES CPU/lag profiler with Mesen2 socket sampling and offline aggregation."""

    def __init__(
        self,
        *,
        symbols: SymbolTable | None = None,
        mlb_path: str | Path | None = None,
        sym_path: str | Path | None = None,
        sample_every: int = 1,
        sample_cpu_every: int = 1,
        sample_bosskit: bool = True,
        sample_trace_on_lag: bool = False,
        trace_burst_count: int = 64,
        keep_timeline: bool = True,
        soft_line: int = BOSSKIT_SOFT_LINE,
    ) -> None:
        if symbols is not None:
            self.symbols = symbols
        else:
            self.symbols = SymbolTable.from_paths(mlb_path, sym_path)
        self.sample_every = max(1, int(sample_every))
        self.sample_cpu_every = max(1, int(sample_cpu_every))
        self.sample_bosskit = bool(sample_bosskit)
        self.sample_trace_on_lag = bool(sample_trace_on_lag)
        self.trace_burst_count = max(1, min(100, int(trace_burst_count)))
        self.keep_timeline = bool(keep_timeline)
        self.soft_line = int(soft_line)

        self._prev_emu_frame: int | None = None
        self._prev_nmi: int | None = None
        self._prev_cpu_cycles: int | None = None
        self._tick_index = 0
        self._current_lag_streak = 0
        self.max_lag_streak = 0

        self.total_samples = 0
        self.total_emu_frames = 0
        self.total_game_frames = 0
        self.total_lag_frames = 0
        self.lag_events: list[FrameProfileSample] = []
        self.timeline: list[FrameProfileSample] = []

        self._pc_hits: Counter[str] = Counter()
        self._pc_repr_addr: dict[str, int] = {}
        self._lag_pc_hits: Counter[str] = Counter()
        self._bank_hits: Counter[int] = Counter()
        self._scanlines: list[int] = []
        self._bosskit_lines: list[int] = []
        self._bosskit_over_soft = 0
        self._bosskit_wrapped = 0
        self._bosskit_shed_frames = 0
        self._bosskit_max_peak = 0
        self._oam_counts: list[int] = []
        self._forced_blank_frames = 0
        self._cycle_deltas: list[int] = []
        self._phase_stats: dict[str, dict[str, Any]] = defaultdict(
            lambda: {
                "samples": 0,
                "emu_frames": 0,
                "game_frames": 0,
                "lag_frames": 0,
                "max_lag_streak": 0,
                "bosskit_load_max": 0,
                "scanline_max": 0,
                "oam_max": 0,
            }
        )
        self._stateinspect_supported: bool | None = None

    def reset_baseline(self, *, emu_frame: int | None = None, nmi_counter: int | None = None) -> None:
        """Reset frame/NMI deltas (e.g. after savestate load or room reset)."""
        self._prev_emu_frame = emu_frame
        self._prev_nmi = nmi_counter
        self._prev_cpu_cycles = None
        self._current_lag_streak = 0

    def _record_pc_hit(self, pc: int, *, is_lag: bool) -> ResolvedSymbol:
        res = self.symbols.resolve(pc)
        self._pc_hits[res.name] += 1
        self._pc_repr_addr.setdefault(res.name, res.symbol_addr)
        self._bank_hits[res.bank] += 1
        if is_lag:
            self._lag_pc_hits[res.name] += 1
        return res

    def record_sample(
        self,
        *,
        emu_frame: int,
        nmi_counter: int,
        phase: str = "",
        module: int | None = None,
        submodule: int | None = None,
        room: int | None = None,
        area: int | None = None,
        pc: int | None = None,
        scanline: int | None = None,
        ppu_cycle: int | None = None,
        cpu_cycles: int | None = None,
        forced_blank: bool = False,
        bosskit_bytes: bytes | bytearray | None = None,
        bosskit_load_line: int | None = None,
        bosskit_load_peak: int | None = None,
        bosskit_shed: int | None = None,
        bosskit_shed_count: int | None = None,
        oam_visible: int | None = None,
        trace_pcs: Iterable[int] | None = None,
    ) -> FrameProfileSample:
        """Record one frame sample (works both live and offline in unit tests)."""
        nmi_val = int(nmi_counter) & 0xFF
        emu_val = int(emu_frame)

        if bosskit_bytes is not None and len(bosskit_bytes) >= 4:
            if bosskit_load_line is None:
                bosskit_load_line = int(bosskit_bytes[0])
            if bosskit_load_peak is None:
                bosskit_load_peak = int(bosskit_bytes[1])
            if bosskit_shed is None:
                bosskit_shed = int(bosskit_bytes[2])
            if bosskit_shed_count is None:
                bosskit_shed_count = int(bosskit_bytes[3])

        if self._prev_emu_frame is None or self._prev_nmi is None or emu_val < self._prev_emu_frame:
            # First sample or emulator reset/state load: establish baseline, 0 lag
            delta_emu = 0
            delta_nmi = 0
            lag_frames = 0
            self._current_lag_streak = 0
        else:
            delta_emu = emu_val - self._prev_emu_frame
            delta_nmi = (nmi_val - self._prev_nmi) & 0xFF
            if delta_emu == 0:
                lag_frames = 0
            elif delta_nmi <= delta_emu:
                lag_frames = delta_emu - delta_nmi
            else:
                # NMI counter jumped (e.g., savestate or >255 gap); do not report negative lag
                lag_frames = 0

            if lag_frames > 0:
                self._current_lag_streak += lag_frames
                if self._current_lag_streak > self.max_lag_streak:
                    self.max_lag_streak = self._current_lag_streak
            elif delta_emu > 0:
                self._current_lag_streak = 0

        if cpu_cycles is not None and self._prev_cpu_cycles is not None and cpu_cycles >= self._prev_cpu_cycles:
            if delta_emu > 0:
                self._cycle_deltas.append((cpu_cycles - self._prev_cpu_cycles) // max(1, delta_emu))
        self._prev_cpu_cycles = cpu_cycles
        self._prev_emu_frame = emu_val
        self._prev_nmi = nmi_val

        self.total_samples += 1
        self.total_emu_frames += delta_emu
        self.total_game_frames += min(delta_nmi, delta_emu) if delta_emu > 0 else 0
        self.total_lag_frames += lag_frames

        resolved_name: str | None = None
        bank: int | None = None
        if pc is not None:
            res = self._record_pc_hit(pc, is_lag=(lag_frames > 0))
            resolved_name = res.formatted
            bank = res.bank

        trace_list: list[int] = []
        if trace_pcs:
            for tpc in trace_pcs:
                tpc_i = int(tpc) & 0xFFFFFF
                trace_list.append(tpc_i)
                self._record_pc_hit(tpc_i, is_lag=(lag_frames > 0))

        if scanline is not None:
            self._scanlines.append(int(scanline))
        if forced_blank:
            self._forced_blank_frames += max(1, delta_emu)
        if oam_visible is not None:
            self._oam_counts.append(int(oam_visible))

        if bosskit_load_line is not None and bosskit_load_line > 0:
            self._bosskit_lines.append(int(bosskit_load_line))
            if bosskit_load_line >= self.soft_line:
                self._bosskit_over_soft += max(1, delta_emu)
            if bosskit_load_line == 0xFF:
                self._bosskit_wrapped += max(1, delta_emu)
        if bosskit_load_peak is not None and bosskit_load_peak > self._bosskit_max_peak:
            self._bosskit_max_peak = int(bosskit_load_peak)
        if bosskit_shed is not None and bosskit_shed > 0:
            self._bosskit_shed_frames += max(1, delta_emu)

        phase_key = phase or "default"
        ps = self._phase_stats[phase_key]
        ps["samples"] += 1
        ps["emu_frames"] += delta_emu
        ps["game_frames"] += min(delta_nmi, delta_emu) if delta_emu > 0 else 0
        ps["lag_frames"] += lag_frames
        if self._current_lag_streak > ps["max_lag_streak"]:
            ps["max_lag_streak"] = self._current_lag_streak
        if bosskit_load_line is not None and bosskit_load_line > ps["bosskit_load_max"]:
            ps["bosskit_load_max"] = int(bosskit_load_line)
        if scanline is not None and scanline > ps["scanline_max"]:
            ps["scanline_max"] = int(scanline)
        if oam_visible is not None and oam_visible > ps["oam_max"]:
            ps["oam_max"] = int(oam_visible)

        sample = FrameProfileSample(
            emu_frame=emu_val,
            delta_emu=delta_emu,
            nmi_counter=nmi_val,
            delta_nmi=delta_nmi,
            lag_frames=lag_frames,
            lag_streak=self._current_lag_streak,
            phase=phase_key,
            module=module,
            submodule=submodule,
            room=room,
            area=area,
            pc=pc,
            symbol=resolved_name,
            bank=bank,
            scanline=scanline,
            ppu_cycle=ppu_cycle,
            cpu_cycles=cpu_cycles,
            forced_blank=forced_blank,
            bosskit_load_line=bosskit_load_line,
            bosskit_load_peak=bosskit_load_peak,
            bosskit_shed=bosskit_shed,
            bosskit_shed_count=bosskit_shed_count,
            oam_visible=oam_visible,
            trace_pcs=trace_list,
        )
        if lag_frames > 0:
            self.lag_events.append(sample)
        if self.keep_timeline:
            self.timeline.append(sample)
        return sample

    def _query_cpu_ppu(self, bridge: Any) -> dict[str, Any]:
        """Fetch CPU PC + PPU scanline/cycle from Mesen2 via STATEINSPECT or CPU."""
        out: dict[str, Any] = {}
        if self._stateinspect_supported is not False:
            try:
                resp = bridge.send_command("STATEINSPECT")
                if isinstance(resp, dict) and resp.get("success"):
                    data = resp.get("data", {})
                    if isinstance(data, str):
                        data = json.loads(data)
                    if isinstance(data, dict):
                        self._stateinspect_supported = True
                        cpu = data.get("cpu") or {}
                        ppu = data.get("ppu") or {}
                        sys_info = data.get("system") or {}
                        out["pc"] = _parse_int(cpu.get("pc"))
                        out["scanline"] = _parse_int(ppu.get("scanline"))
                        out["ppu_cycle"] = _parse_int(ppu.get("cycle"))
                        out["forced_blank"] = bool(ppu.get("forcedBlank", False))
                        out["cpu_cycles"] = _parse_int(sys_info.get("cycleCount"))
                        out["emu_frame"] = _parse_int(ppu.get("frame")) or _parse_int(sys_info.get("frameCount"))
                        return out
                self._stateinspect_supported = False
            except Exception:
                self._stateinspect_supported = False

        # Fallback: standard CPU command
        try:
            cpu_data = bridge.get_cpu_state() if hasattr(bridge, "get_cpu_state") else {}
            if isinstance(cpu_data, dict) and cpu_data:
                out["pc"] = _parse_int(cpu_data.get("pc"))
                out["cpu_cycles"] = _parse_int(cpu_data.get("cycles"))
        except Exception:
            pass
        return out

    def capture_trace_burst(self, bridge: Any, count: int | None = None) -> list[int]:
        """Read recent execution trace PCs from Mesen2 TRACE buffer (safe no-op if unavailable)."""
        n = min(100, max(1, int(count or self.trace_burst_count)))
        try:
            resp = bridge.send_command("TRACE", {"count": str(n)})
            if not isinstance(resp, dict) or not resp.get("success"):
                return []
            data = resp.get("data", {})
            if isinstance(data, str):
                data = json.loads(data)
            entries = data.get("entries", []) if isinstance(data, dict) else []
            pcs: list[int] = []
            for entry in entries:
                if isinstance(entry, dict) and entry.get("pc") is not None:
                    pc_val = _parse_int(entry["pc"])
                    if pc_val is not None:
                        pcs.append(pc_val)
            return pcs
        except Exception:
            return []

    def enable_mesen_trace(self, bridge: Any, *, enabled: bool = True, clear: bool = True) -> bool:
        """Toggle Mesen2 execution trace logger cleanly."""
        params: dict[str, str] = {"action": "start" if enabled else "stop", "labels": "false"}
        if enabled and clear:
            params["clear"] = "true"
        try:
            resp = bridge.send_command("TRACE", params)
            return bool(isinstance(resp, dict) and resp.get("success"))
        except Exception:
            return False

    def sample_live(
        self,
        bridge: Any,
        *,
        emu_frame: int | None = None,
        phase: str = "",
        low_wram: bytes | bytearray | None = None,
        oam_visible: int | None = None,
    ) -> FrameProfileSample | None:
        """Sample live Mesen2 bridge/session state for the current paused frame."""
        self._tick_index += 1
        if self._tick_index > 1 and (self._tick_index - 1) % self.sample_every != 0:
            return None

        if low_wram is None:
            low_wram = bridge.read_block(0x7E0000, 0x100)
        if not low_wram or len(low_wram) < 0xA2:
            return None

        nmi_counter = low_wram[0x1A]
        module = low_wram[0x10]
        submodule = low_wram[0x11]
        indoors = low_wram[0x1B]
        room = (low_wram[0xA0] | (low_wram[0xA1] << 8)) if indoors else None
        area = low_wram[0x8A] if not indoors else None

        bosskit_bytes: bytes | None = None
        if self.sample_bosskit:
            try:
                raw_bk = bridge.read_block(BOSSKIT_BASE, BOSSKIT_LEN)
                if raw_bk and len(raw_bk) >= 4:
                    bosskit_bytes = bytes(raw_bk)
            except Exception:
                bosskit_bytes = None

        # Predict whether this frame lagged so we always sample CPU/PC on lag frames
        will_check_cpu = (self._tick_index == 1) or ((self._tick_index - 1) % self.sample_cpu_every == 0)
        if emu_frame is None:
            try:
                info = bridge.get_rom_info()
                emu_frame = _parse_int(info.get("frameCount"), 0) or 0
            except Exception:
                emu_frame = self._tick_index

        predicted_lag = False
        if self._prev_emu_frame is not None and self._prev_nmi is not None and emu_frame > self._prev_emu_frame:
            d_emu = emu_frame - self._prev_emu_frame
            d_nmi = (nmi_counter - self._prev_nmi) & 0xFF
            predicted_lag = d_nmi < d_emu

        cpu_ppu: dict[str, Any] = {}
        if will_check_cpu or predicted_lag:
            cpu_ppu = self._query_cpu_ppu(bridge)
            if emu_frame == 0 and cpu_ppu.get("emu_frame"):
                emu_frame = int(cpu_ppu["emu_frame"])

        trace_pcs: list[int] = []
        if predicted_lag and self.sample_trace_on_lag:
            trace_pcs = self.capture_trace_burst(bridge)

        return self.record_sample(
            emu_frame=int(emu_frame),
            nmi_counter=nmi_counter,
            phase=phase,
            module=module,
            submodule=submodule,
            room=room,
            area=area,
            pc=cpu_ppu.get("pc"),
            scanline=cpu_ppu.get("scanline"),
            ppu_cycle=cpu_ppu.get("ppu_cycle"),
            cpu_cycles=cpu_ppu.get("cpu_cycles"),
            forced_blank=bool(cpu_ppu.get("forced_blank", False)),
            bosskit_bytes=bosskit_bytes,
            oam_visible=oam_visible,
            trace_pcs=trace_pcs,
        )

    def sample_session(self, session: Any, *, phase: str | None = None, oam_visible: int | None = None) -> FrameProfileSample | None:
        """Convenience adapter for `SceneSession` (uses `session.b`, `session.frame_count`, `session.phase`)."""
        return self.sample_live(
            session.b,
            emu_frame=session.frame_count,
            phase=phase if phase is not None else getattr(session, "phase", ""),
            oam_visible=oam_visible,
        )

    def report(self, *, top_n: int = 15, worst_n: int = 15, include_timeline: bool = False) -> dict[str, Any]:
        """Build JSON-serializable `cpu_profile.json` report."""
        total_pc_samples = sum(self._pc_hits.values())
        total_lag_pc_samples = sum(self._lag_pc_hits.values())

        def _format_hotspots(counter: Counter[str], total: int) -> list[dict[str, Any]]:
            rows = []
            for sym, hits in counter.most_common(top_n):
                addr = self._pc_repr_addr.get(sym)
                rows.append({
                    "symbol": sym,
                    "addr": f"0x{addr:06X}" if addr is not None else None,
                    "bank": f"0x{(addr >> 16) & 0xFF:02X}" if addr is not None else None,
                    "hits": hits,
                    "pct": round((100.0 * hits / total), 2) if total > 0 else 0.0,
                })
            return rows

        worst = sorted(
            self.lag_events,
            key=lambda e: (
                e.lag_frames,
                e.lag_streak,
                e.bosskit_load_line or 0,
                e.scanline or 0,
            ),
            reverse=True,
        )[:worst_n]

        lag_pct = round(100.0 * self.total_lag_frames / self.total_emu_frames, 2) if self.total_emu_frames > 0 else 0.0
        effective_fps = round(60.0 * (1.0 - (self.total_lag_frames / self.total_emu_frames)), 2) if self.total_emu_frames > 0 else 60.0

        summary: dict[str, Any] = {
            "total_samples": self.total_samples,
            "total_emu_frames": self.total_emu_frames,
            "total_game_frames": self.total_game_frames,
            "total_lag_frames": self.total_lag_frames,
            "lag_pct": lag_pct,
            "effective_fps": effective_fps,
            "lag_events": len(self.lag_events),
            "max_lag_streak": self.max_lag_streak,
            "forced_blank_frames": self._forced_blank_frames,
            "pc_samples": total_pc_samples,
            "symbol_sources": list(self.symbols.sources),
            "scanline_min": min(self._scanlines) if self._scanlines else None,
            "scanline_mean": round(sum(self._scanlines) / len(self._scanlines), 1) if self._scanlines else None,
            "scanline_p95": round(_percentile(self._scanlines, 95), 1) if self._scanlines else None,
            "scanline_max": max(self._scanlines) if self._scanlines else None,
            "bosskit_soft_line": self.soft_line,
            "bosskit_samples": len(self._bosskit_lines),
            "bosskit_load_mean": round(sum(self._bosskit_lines) / len(self._bosskit_lines), 1) if self._bosskit_lines else None,
            "bosskit_load_p95": round(_percentile(self._bosskit_lines, 95), 1) if self._bosskit_lines else None,
            "bosskit_load_max": max(self._bosskit_lines) if self._bosskit_lines else 0,
            "bosskit_load_peak_reg": self._bosskit_max_peak,
            "bosskit_over_soft_frames": self._bosskit_over_soft,
            "bosskit_wrapped_frames": self._bosskit_wrapped,
            "bosskit_shed_frames": self._bosskit_shed_frames,
            "oam_visible_max": max(self._oam_counts) if self._oam_counts else None,
            "oam_visible_mean": round(sum(self._oam_counts) / len(self._oam_counts), 1) if self._oam_counts else None,
            "cycles_per_frame_mean": round(sum(self._cycle_deltas) / len(self._cycle_deltas), 1) if self._cycle_deltas else None,
        }

        phases_out: dict[str, dict[str, Any]] = {}
        for pname, st in self._phase_stats.items():
            ef = st["emu_frames"]
            phases_out[pname] = {
                **st,
                "lag_pct": round(100.0 * st["lag_frames"] / ef, 2) if ef > 0 else 0.0,
            }

        bank_dist = [
            {
                "bank": f"0x{b:02X}",
                "hits": count,
                "pct": round(100.0 * count / total_pc_samples, 2) if total_pc_samples > 0 else 0.0,
            }
            for b, count in self._bank_hits.most_common(16)
        ]

        data: dict[str, Any] = {
            "version": 1,
            "summary": summary,
            "phases": phases_out,
            "worst_lag_frames": [e.to_dict() for e in worst],
            "top_hotspots": _format_hotspots(self._pc_hits, total_pc_samples),
            "lag_hotspots": _format_hotspots(self._lag_pc_hits, total_lag_pc_samples),
            "bank_distribution": bank_dist,
        }
        if include_timeline:
            data["timeline"] = [s.to_dict() for s in self.timeline]
        return data

    def render_markdown(self, *, top_n: int = 12, worst_n: int = 10) -> str:
        """Render a concise markdown summary of lag health and PC hotspots."""
        rep = self.report(top_n=top_n, worst_n=worst_n, include_timeline=False)
        s = rep["summary"]
        lines = [
            "# SNES CPU Profile Summary",
            "",
            "| Metric | Value |",
            "|---|---|",
            f"| Emulated frames | {s['total_emu_frames']} ({s['total_samples']} samples) |",
            f"| Lag frames ($7E001A) | {s['total_lag_frames']} ({s['lag_pct']:.2f}%, eff. {s['effective_fps']:.2f} fps) |",
            f"| Max consecutive lag streak | {s['max_lag_streak']} frames |",
            f"| BossKit load line (mean / p95 / max / peak) | {s['bosskit_load_mean']} / {s['bosskit_load_p95']} / {s['bosskit_load_max']} / {s['bosskit_load_peak_reg']} (soft={s['bosskit_soft_line']}) |",
            f"| BossKit over-soft / wrapped / shed frames | {s['bosskit_over_soft_frames']} / {s['bosskit_wrapped_frames']} / {s['bosskit_shed_frames']} |",
            f"| PPU scanline (mean / p95 / max) | {s['scanline_mean']} / {s['scanline_p95']} / {s['scanline_max']} |",
            f"| PC samples collected | {s['pc_samples']} |",
            "",
        ]

        if rep["phases"]:
            lines.extend([
                "## Per-Phase Breakdown",
                "",
                "| Phase | Emu Frames | Lag Frames | Lag % | Max Streak | BossKit Max | Scanline Max |",
                "|---|---:|---:|---:|---:|---:|---:|",
            ])
            for pname, st in rep["phases"].items():
                lines.append(
                    f"| `{pname}` | {st['emu_frames']} | {st['lag_frames']} | "
                    f"{st['lag_pct']:.2f}% | {st['max_lag_streak']} | "
                    f"{st['bosskit_load_max']} | {st['scanline_max']} |"
                )
            lines.append("")

        if rep["worst_lag_frames"]:
            lines.extend([
                "## Worst Lag Frames",
                "",
                "| Emu Frame | Phase | Room | Lag | Streak | BossKit Line | Scanline | PC / Symbol |",
                "|---:|---|---|---:|---:|---:|---:|---|",
            ])
            for row in rep["worst_lag_frames"]:
                loc = row.get("room") or row.get("area") or "-"
                sym = row.get("symbol") or row.get("pc") or "-"
                lines.append(
                    f"| {row['emu_frame']} | `{row['phase']}` | {loc} | "
                    f"{row['lag_frames']} | {row['lag_streak']} | "
                    f"{row.get('bosskit_load_line', '-')} | {row.get('scanline', '-')} | `{sym}` |"
                )
            lines.append("")
        else:
            lines.append("## Worst Lag Frames\n\n0 lag frames recorded.\n")

        if rep["lag_hotspots"]:
            lines.extend([
                "## Top Lag-Frame PC Hotspots",
                "",
                "| Symbol | Addr | Hits | Share |",
                "|---|---|---:|---:|",
            ])
            for h in rep["lag_hotspots"]:
                lines.append(f"| `{h['symbol']}` | `{h['addr'] or '-'}` | {h['hits']} | {h['pct']:.2f}% |")
            lines.append("")

        if rep["top_hotspots"]:
            lines.extend([
                "## Top Overall PC Hotspots",
                "",
                "| Symbol | Addr | Hits | Share |",
                "|---|---|---:|---:|",
            ])
            for h in rep["top_hotspots"]:
                lines.append(f"| `{h['symbol']}` | `{h['addr'] or '-'}` | {h['hits']} | {h['pct']:.2f}% |")
            lines.append("")

        return "\n".join(lines)

    def write_reports(
        self,
        out_dir: str | Path,
        *,
        json_name: str = "cpu_profile.json",
        md_name: str = "cpu_profile.md",
        include_timeline: bool = True,
    ) -> tuple[Path, Path]:
        """Write `cpu_profile.json` and `cpu_profile.md` into `out_dir`."""
        target = Path(out_dir)
        target.mkdir(parents=True, exist_ok=True)
        json_path = target / json_name
        md_path = target / md_name
        rep = self.report(include_timeline=include_timeline)
        json_path.write_text(json.dumps(rep, indent=2) + "\n", encoding="utf-8")
        md_path.write_text(self.render_markdown(), encoding="utf-8")
        return json_path, md_path


def _cli(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Resolve SNES PCs or summarize a recorded CPU profile offline.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    res = sub.add_parser("resolve", help="resolve one or more 24-bit hex PCs against an MLB/SYM file")
    res.add_argument("pcs", nargs="+", help="hex PC addresses (e.g. 0x2CDB58 808042)")
    res.add_argument("--mlb", type=Path, default=None, help="path to .mlb file")
    res.add_argument("--sym", type=Path, default=None, help="path to .sym file")

    md = sub.add_parser("summarize", help="re-render cpu_profile.md from a cpu_profile.json timeline")
    md.add_argument("profile_json", type=Path)
    md.add_argument("--mlb", type=Path, default=None)
    md.add_argument("--sym", type=Path, default=None)
    md.add_argument("--out", type=Path, default=None, help="output markdown file (default stdout)")

    args = ap.parse_args(argv)
    symbols = SymbolTable.from_paths(args.mlb, args.sym)
    if args.cmd == "resolve":
        rows = []
        for token in args.pcs:
            clean = token.strip().lstrip("$")
            if clean.lower().startswith("0x"):
                clean = clean[2:]
            try:
                pc_val = int(clean, 16)
            except ValueError:
                raise SystemExit(f"bad hex PC address: {token!r}")
            rows.append(symbols.resolve(pc_val).to_dict())
        print(json.dumps(rows, indent=2))
        return 0

    data = json.loads(args.profile_json.read_text(encoding="utf-8"))
    prof = CpuProfiler(symbols=symbols)
    for row in data.get("timeline", []):
        prof.record_sample(
            emu_frame=int(row["emu_frame"]),
            nmi_counter=int(row["nmi"]),
            phase=str(row.get("phase", "")),
            module=_parse_int(row.get("module")),
            submodule=_parse_int(row.get("submodule")),
            room=_parse_int(row.get("room")),
            area=_parse_int(row.get("area")),
            pc=_parse_int(row.get("pc")),
            scanline=_parse_int(row.get("scanline")),
            ppu_cycle=_parse_int(row.get("ppu_cycle")),
            forced_blank=bool(row.get("forced_blank", False)),
            bosskit_load_line=_parse_int(row.get("bosskit_load_line")),
            bosskit_shed=_parse_int(row.get("bosskit_shed")),
            oam_visible=_parse_int(row.get("oam_visible")),
        )
    text = prof.render_markdown()
    if args.out is not None:
        args.out.write_text(text, encoding="utf-8")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(_cli())

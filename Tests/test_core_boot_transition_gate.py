#!/usr/bin/env python3
"""Player-Eye Core / Boot / File Select / NMI Transition & Invariant LakeSNES Gate.

Fast (<30s), permanent compiled-ROM regression suite verifying:
  1. Real cold-boot 65816 execution through:
       Boot ($00) -> Title ($00/$08) -> File Select ($01) -> Name Entry ($04)
       -> LoadFile ($05) -> Link's House ($07, Room $0104, F1 & F15)
       -> Walk out front door via real D-pad controls -> Outdoors ($09, Area $33, F1 & F15)
     Asserts:
       - 0 rogue custom gameplay/sprite/mount NMI DMAs during $00..$05
       - 0 visible VBlank overruns (midframe_forced_blank_lines == 0) &
         0 active-display PPU DMAs on visible frames (incl. Name Entry $04/$03!)
       - 0 OAM overflows on visible frames ($10 >= $01, brightness > 0)
       - 0 SP stack-pointer leaks across transitions
       - 0 post-fade CGRAM snaps on steady INIDISP == $0F gameplay frames
     Optional `--filmstrip <out.png>` dumps a 2x-scaled 8-panel labeled filmstrip
     for human/agent visual review.
  2. Soft-reset / dirty-WRAM NMI module-gating stress test:
     Injects active stale gameplay flags (KORL, Horse, Korok, MagicBean,
     MirrorLight Stage 8, Attract Storybook, Mermaid/RocsCape LinkDmaPrefix)
     into live Title ($00) and File Select ($01) states and proves ZERO rogue
     custom DMAs fire and File Select Link VRAM ($4000/$4100) stays unhijacked.
  3. Global static NMI uploader module-gating invariant check across core ASM.
  4. Reusable ZSCustomOverworld / OOSOW192 Overworld Mosaic table lock checker
     (legacy $140200 + OOSOW192 table 3 @ $230240) ready to pin Justin's
     reverted mosaic table once merged.

All LakeSNES timing/VBlank/DMA metrics are labeled `unconfirmed_lakesnes_pending_mesen`.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import struct
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
QA_DIR = ROOT / "Scripts" / "QA"
if str(QA_DIR) not in sys.path:
    sys.path.insert(0, str(QA_DIR))

import lakesnes_gauntlet as lg  # noqa: E402

PROJECT_BUNDLE_ROM = Path(
    "/Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/rom"
)
RO_BASE_ROM = Path(
    os.environ.get("OOS_BASE_ROM")
    or (
        str(PROJECT_BUNDLE_ROM)
        if PROJECT_BUNDLE_ROM.is_file()
        else str(ROOT / "Roms" / "oos168.sfc")
    )
)

# Banks allowed to source PPU DMA during Boot/Title/FileSelect/Copy/Erase/NameEntry/LoadFile ($00..$05):
# - $00..$1F, $7E, $7F: vanilla ALTTP ROM banks & WRAM staging buffers
# - $0E: vanilla intro/menu data
# - $3B: GBC File Select assets
# - $58: Oracle Title screen assets (Core/title/title_screen.asm)
# - $59, $6A: Oracle File Select assets (Core/title/file_select.asm)
# - $60..$6F: ONLY if not KORL/custom gameplay (explicitly blocked below!)
# Specifically, custom gameplay banks ($20..$7D except allowlisted Title/FS banks) MUST NOT DMA in $00..$05!
ALLOWED_PREGAME_DMA_SRC_BANKS = frozenset(
    set(range(0x00, 0x20)) | {0x3B, 0x58, 0x59, 0x6A, 0x7E, 0x7F}
)

# Standard ZSCustomOverworld + OOSOW192 Mosaic Table ROM offsets (PC offsets).
LEGACY_MOSAIC_TABLE_PC = 0x140200       # $00..$9F (160 bytes)
OOSOW192_MOSAIC_TABLE_PC = 0x230240     # $00..$BF (192 bytes, OOSOW192 table 3)

# Justin's 18 original nonzero Overworld Mosaic maps (2025-12-08 .. 2026-11-22 pre-b68-1).
JUSTIN_ORIGINAL_MOSAIC_MAPS: dict[int, int] = {
    0x02: 0x01, 0x05: 0x01, 0x18: 0x01, 0x1E: 0x01, 0x29: 0x01, 0x2A: 0x02,
    0x2D: 0x01, 0x40: 0x01, 0x42: 0x01, 0x4A: 0x01, 0x4B: 0x01, 0x5E: 0x01,
    0x76: 0x01, 0x80: 0x01, 0x81: 0x01, 0x83: 0x01, 0x84: 0x02, 0x88: 0x01,
}

# 14 Mt. Crenel / Goron boundary mosaic maps explicitly approved by Justin (decisions.org L1816-1848).
JUSTIN_APPROVED_GORON_CRENEL_MOSAIC_MAPS: dict[int, int] = {
    0x2E: 0x04, 0x2F: 0x04, 0x35: 0x01, 0x36: 0x0A, 0x37: 0x08, 0x3D: 0x01, 0x3E: 0x02,
    0xA8: 0x04, 0xA9: 0x04, 0xB0: 0x09, 0xB1: 0x09, 0xB2: 0x02, 0xB9: 0x01, 0xBA: 0x02,
}


def parse_sym_labels(sym_path: Path) -> dict[str, int]:
    """Parse ONLY the `[labels]` section of an Asar .sym file."""
    labels: dict[str, int] = {}
    if not sym_path.is_file():
        return labels
    in_labels = False
    for raw in sym_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw.strip()
        if not line or line.startswith(";"):
            continue
        if line.startswith("["):
            in_labels = line.lower() == "[labels]"
            continue
        if not in_labels:
            continue
        parts = line.split(None, 1)
        if len(parts) != 2 or ":" not in parts[0]:
            continue
        bank_s, addr_s = parts[0].split(":", 1)
        try:
            addr = (int(bank_s, 16) << 16) | int(addr_s, 16)
        except ValueError:
            continue
        name = parts[1].strip()
        labels[name] = addr
        if name.startswith("Oracle_"):
            labels.setdefault(name[len("Oracle_"):], addr)
    return labels


def read_overworld_mosaic_table(rom_bytes: bytes) -> tuple[bytes, bytes]:
    """Read legacy ($140200, 160B) and OOSOW192 table 3 ($230240, 192B) mosaic tables."""
    if len(rom_bytes) < OOSOW192_MOSAIC_TABLE_PC + 192:
        raise ValueError(
            f"ROM too small ({len(rom_bytes)} B) for OOSOW192 mosaic table at 0x{OOSOW192_MOSAIC_TABLE_PC:X}"
        )
    legacy = rom_bytes[LEGACY_MOSAIC_TABLE_PC : LEGACY_MOSAIC_TABLE_PC + 160]
    ext192 = rom_bytes[OOSOW192_MOSAIC_TABLE_PC : OOSOW192_MOSAIC_TABLE_PC + 192]
    return legacy, ext192


def verify_overworld_mosaic_table_lock(
    rom_bytes: bytes,
    expected_nonzero: dict[int, int],
    *,
    require_legacy_parity: bool = True,
) -> list[str]:
    """Verify every one of the 192 Overworld maps matches `expected_nonzero` (all others 0)."""
    legacy, ext192 = read_overworld_mosaic_table(rom_bytes)
    errors: list[str] = []
    for area_id in range(192):
        exp = expected_nonzero.get(area_id, 0x00) & 0xFF
        got = ext192[area_id]
        if got != exp:
            errors.append(
                f"OOSOW192 mosaic[${area_id:02X}] = 0x{got:02X}, expected 0x{exp:02X}"
            )
        if require_legacy_parity and area_id < 160 and legacy[area_id] != got:
            errors.append(
                f"Legacy/OOSOW192 mosaic mismatch on ${area_id:02X}: "
                f"legacy=0x{legacy[area_id]:02X} vs OOSOW192=0x{got:02X}"
            )
    return errors


def _rgba_to_image(rgba: bytes, width: int = 256, height: int = 224) -> Image.Image:
    return Image.frombytes("RGBA", (width, height), rgba).convert("RGB")


def save_transition_filmstrip(
    panels: list[tuple[str, Image.Image]],
    out_path: Path,
    *,
    scale: int = 2,
    cols: int = 4,
) -> None:
    """Save a crisp >=2x nearest-neighbor labeled grid PNG for eye inspection."""
    if not panels:
        return
    pw, ph = 256 * scale, 224 * scale
    header_h = 28
    pad = 8
    rows = (len(panels) + cols - 1) // cols
    canvas_w = pad + cols * (pw + pad)
    canvas_h = pad + rows * (ph + header_h + pad)
    canvas = Image.new("RGB", (canvas_w, canvas_h), (18, 20, 26))
    draw = ImageDraw.Draw(canvas)

    for idx, (label, img) in enumerate(panels):
        r, c = divmod(idx, cols)
        x0 = pad + c * (pw + pad)
        y0 = pad + r * (ph + header_h + pad)
        draw.rectangle([x0, y0, x0 + pw - 1, y0 + header_h - 1], fill=(32, 36, 46))
        draw.text((x0 + 8, y0 + 8), label, fill=(240, 244, 248))
        up = img.resize((pw, ph), Image.Resampling.NEAREST)
        canvas.paste(up, (x0, y0 + header_h))
        draw.rectangle(
            [x0, y0, x0 + pw - 1, y0 + header_h + ph - 1],
            outline=(90, 98, 118),
            width=1,
        )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path)


def _is_rogue_pregame_dma(ev: dict[str, Any]) -> bool:
    """True if a PPU DMA during $00..$05 came from a non-allowlisted custom gameplay bank."""
    # Check VRAM ($18/$19), CGRAM ($22), or OAM ($04) PPU destinations
    if ev.get("b_adr") not in (0x04, 0x18, 0x19, 0x22):
        return False
    src_bank = (int(ev["src_addr24"]) >> 16) & 0x7F
    if src_bank not in ALLOWED_PREGAME_DMA_SRC_BANKS:
        return True
    # Also catch custom gameplay PCs (e.g. Bank $20/$34/$3A/$53/$60/$68 Slot1/KORL/Horse/Bean/MirrorLight)
    pc_bank = (int(ev["pc24"]) >> 16) & 0x7F
    if pc_bank in (0x20, 0x34, 0x3A, 0x53, 0x56, 0x60):
        # Horse_AnimBgEmitStaged_Long in Bank $68/$53 runs vanilla $0ADC->$0134 animated BG DMA on $00!
        # Only flag non-WRAM ($7E/$7F) sources OR non-AnimBG custom transfers from those banks.
        if src_bank not in (0x7E, 0x7F):
            return True
    return False


def run_cold_boot_transition_trace(
    rom_bytes: bytes,
    symbols: dict[str, int],
    *,
    capture_panels: bool = False,
) -> dict[str, Any]:
    """Run real cold-boot Boot -> Title -> FileSelect -> NameEntry -> LoadFile -> House -> Outdoors."""
    rogue_pregame_dmas: list[dict[str, Any]] = []
    visible_vblank_overruns: list[dict[str, Any]] = []
    active_display_dmas: list[dict[str, Any]] = []
    visible_oam_overflows: list[dict[str, Any]] = []
    sp_anomalies: list[dict[str, Any]] = []
    panels: list[tuple[str, Image.Image]] = []
    snapshots: dict[str, bytes] = {}
    stage_frames: dict[str, int] = {}

    def record_frame(rt: lg.LakeSnesRuntime, st: Any, stage: str) -> None:
        mod = rt.u8(lg.WRAM_MODULE)
        sub = rt.u8(lg.WRAM_SUB)
        inidisp = rt.u8(0x7E0013)
        visible = (inidisp & 0x80) == 0 and (inidisp & 0x0F) > 0
        fidx = int(st.frame_index)

        # Frame-filtered DMA log (LakeSNES dma_log records 0-based frame = frame_index - 1)
        frame_dmas = [d for d in rt.dma_log(64) if int(d["frame"]) == fidx - 1]
        if mod <= 0x05:
            for ev in frame_dmas:
                if _is_rogue_pregame_dma(ev):
                    rogue_pregame_dmas.append({
                        "stage": stage,
                        "frame": fidx,
                        "mod": mod,
                        "sub": sub,
                        "inidisp": inidisp,
                        **ev,
                    })

        # Distinguish genuine partial-screen mid-frame forced-blank overruns (0 < mid_fb < 224)
        # from intentional full-screen forced-blank load frames (mid_fb >= 224).
        mid_fb = int(st.midframe_forced_blank_lines)
        steady_stage = stage in (
            "title_steady",
            "fileselect_steady",
            "fs_created_steady",
            "house_steady",
            "outdoors_steady",
        )
        if visible and mid_fb < 224:
            if steady_stage and mid_fb > 0:
                visible_vblank_overruns.append({
                    "stage": stage,
                    "frame": fidx,
                    "mod": mod,
                    "sub": sub,
                    "inidisp": inidisp,
                    "vpos": int(st.vblank_end_vpos),
                    "mid_fb": mid_fb,
                    "dma_bytes": int(st.nmi_dma_bytes),
                })
            if int(st.active_display_ppu_dma_count) > 0:
                active_display_dmas.append({
                    "stage": stage,
                    "frame": fidx,
                    "mod": mod,
                    "sub": sub,
                    "inidisp": inidisp,
                    "count": int(st.active_display_ppu_dma_count),
                    "bytes": int(st.active_display_ppu_dma_bytes),
                    "vpos": int(st.active_display_ppu_dma_vpos),
                    "pc24": int(st.active_display_ppu_dma_pc),
                    "pc_sym": rt.sym_index.resolve(int(st.active_display_ppu_dma_pc)),
                })
            if mod >= 0x01 and int(st.oam_overflow_pc) != 0:
                visible_oam_overflows.append({
                    "stage": stage,
                    "frame": fidx,
                    "mod": mod,
                    "sub": sub,
                    "oam_overflow_pc": int(st.oam_overflow_pc),
                })

        # Stack pointer health check once past $00/$00 cold init:
        # Vanilla ALTTP uses page $01 ($0180..$01FF) in gameplay and $1E80..$1FFF in Title/FileSelect.
        if mod >= 0x01 or (mod == 0x00 and sub >= 0x02):
            sp = int(rt.cpu_state()["sp"])
            if not ((0x0180 <= sp <= 0x01FF) or (0x1E80 <= sp <= 0x1FFF)):
                sp_anomalies.append({
                    "stage": stage,
                    "frame": fidx,
                    "mod": mod,
                    "sub": sub,
                    "sp": sp,
                })

    def step_checked(rt: lg.LakeSnesRuntime, n: int, buttons: str, stage: str) -> Any:
        last = None
        for _ in range(n):
            last = rt.step(1, buttons)[0]
            record_frame(rt, last, stage)
        return last

    def grab(rt: lg.LakeSnesRuntime, title: str) -> None:
        if capture_panels:
            panels.append((title, _rgba_to_image(rt.screenshot_rgba())))

    with lg.LakeSnesRuntime(rom_bytes, symbols=symbols) as rt:
        # 1. Cold Boot -> Nintendo/Triforce Logo ($00/$02..$04) -> Title Interactive ($00/$08)
        captured_logo = False
        for _ in range(1550):
            st = step_checked(rt, 1, "", "boot_title")
            mod, sub, ini = rt.u8(lg.WRAM_MODULE), rt.u8(lg.WRAM_SUB), rt.u8(0x7E0013)
            if not captured_logo and mod == 0x00 and sub in (0x02, 0x04) and ini == 0x0F:
                px = lg.analyze_rgba_frame(rt.screenshot_rgba())
                if px["mean_luma"] >= 0.8:
                    stage_frames["boot_logo"] = int(st.frame_index)
                    grab(rt, f"1. Boot Intro ($00/${sub:02X} f={st.frame_index})")
                    captured_logo = True
            if mod == 0x00 and sub == 0x08 and ini == 0x0F:
                step_checked(rt, 15, "", "title_steady")
                stage_frames["title"] = int(rt.cpu_state()["frames"])
                snapshots["title"] = rt.save_state()
                grab(rt, f"2. Title ($00/$08 f={stage_frames['title']})")
                break
        if "title" not in snapshots:
            raise AssertionError(
                f"Failed to reach interactive Title ($00/$08): mod=${rt.u8(lg.WRAM_MODULE):02X} sub=${rt.u8(lg.WRAM_SUB):02X}"
            )

        # 2. Press START -> File Select ($01/$05 steady)
        step_checked(rt, 4, "START", "title_start")
        for _ in range(240):
            step_checked(rt, 1, "", "to_fileselect")
            if rt.u8(lg.WRAM_MODULE) == 0x01 and rt.u8(lg.WRAM_SUB) == 0x05 and rt.u8(0x7E0013) == 0x0F:
                step_checked(rt, 10, "", "fileselect_steady")
                stage_frames["fileselect"] = int(rt.cpu_state()["frames"])
                snapshots["fileselect"] = rt.save_state()
                grab(rt, f"3. File Select ($01/$05 f={stage_frames['fileselect']})")
                break
        if "fileselect" not in snapshots:
            raise AssertionError(
                f"Failed to reach File Select ($01/$05): mod=${rt.u8(lg.WRAM_MODULE):02X} sub=${rt.u8(lg.WRAM_SUB):02X}"
            )

        # 3. Press A on blank Slot 1 -> Name Entry ($04) -> confirm name -> LoadFile ($05)
        step_checked(rt, 4, "A", "fs_select_slot1")
        captured_name_entry = False
        for _ in range(180):
            step_checked(rt, 1, "", "to_nameentry")
            if rt.u8(lg.WRAM_MODULE) == 0x04 and rt.u8(0x7E0013) == 0x0F:
                step_checked(rt, 8, "", "nameentry_steady")
                stage_frames["nameentry"] = int(rt.cpu_state()["frames"])
                grab(rt, f"4. Name Entry ($04/${rt.u8(lg.WRAM_SUB):02X} f={stage_frames['nameentry']})")
                captured_name_entry = True
                break
        if not captured_name_entry:
            raise AssertionError(
                f"Failed to reach Name Entry ($04): mod=${rt.u8(lg.WRAM_MODULE):02X} sub=${rt.u8(lg.WRAM_SUB):02X}"
            )

        # Type 'A' (1 char), press START to jump to END, press A to confirm -> back to File Select -> press A to start
        step_checked(rt, 4, "A", "name_char")
        step_checked(rt, 8, "", "name_char_wait")
        step_checked(rt, 4, "START", "name_end")
        step_checked(rt, 10, "", "name_end_wait")
        step_checked(rt, 4, "A", "name_confirm")
        for _ in range(180):
            step_checked(rt, 1, "", "back_to_fs")
            if rt.u8(lg.WRAM_MODULE) == 0x01 and rt.u8(lg.WRAM_SUB) == 0x05 and rt.u8(0x7E0013) == 0x0F:
                step_checked(rt, 6, "", "fs_created_steady")
                break
        # Start the newly created file (A -> LoadFile $05 -> Intro $0C/$0D/$0E -> Link's House $07)
        step_checked(rt, 4, "A", "fs_start_file")
        captured_loadfile = False
        house_cgram_snaps: list[dict[str, Any]] = []
        for tick in range(2400):
            mod, sub, ini = rt.u8(lg.WRAM_MODULE), rt.u8(lg.WRAM_SUB), rt.u8(0x7E0013)
            btn = ""
            if mod == 0x0D:
                btn = "START" if (tick % 12) < 4 else ""
            elif mod in (0x0C, 0x0E) or rt.u8(lg.WRAM_MSG_SUB) != 0:
                btn = "A" if (tick % 8) < 3 else ""
            elif mod == 0x1B:
                btn = "A" if (tick % 12) < 4 else ""
            step_checked(rt, 1, btn, "loadfile_to_house")
            mod, sub, ini = rt.u8(lg.WRAM_MODULE), rt.u8(lg.WRAM_SUB), rt.u8(0x7E0013)
            if not captured_loadfile and mod == 0x05:
                stage_frames["loadfile"] = int(rt.cpu_state()["frames"])
                grab(rt, f"5. LoadFile ($05/${sub:02X} f={stage_frames['loadfile']})")
                captured_loadfile = True
            if mod == 0x07 and sub == 0x00 and ini == 0x0F and rt.u8(lg.WRAM_MSG_SUB) == 0:
                stage_frames["house_f1"] = int(rt.cpu_state()["frames"])
                grab(rt, f"6. House F1 ($07/$00 rm=${rt.u16(lg.WRAM_ROOM):04X})")
                base_cgram = rt.read_cgram_words()
                for f_off in range(1, 16):
                    step_checked(rt, 1, "", "house_steady")
                    cur_cgram = rt.read_cgram_words()
                    diffs = [i for i in range(256) if cur_cgram[i] != base_cgram[i]]
                    if diffs:
                        house_cgram_snaps.append({
                            "frame_offset": f_off,
                            "indices": diffs[:16],
                            "count": len(diffs),
                        })
                        base_cgram = cur_cgram
                stage_frames["house_f15"] = int(rt.cpu_state()["frames"])
                grab(rt, f"7. House F15 ($07/$00 rm=${rt.u16(lg.WRAM_ROOM):04X})")
                break
        if "house_f1" not in stage_frames:
            raise AssertionError(
                f"Failed to reach Link's House ($07/$00): mod=${rt.u8(lg.WRAM_MODULE):02X} sub=${rt.u8(lg.WRAM_SUB):02X}"
            )

        # 4. Wake from bed ($5D=$16), dismiss intro dialogue ($0E), and walk out Link's House
        # front door using real D-pad controls -> Outdoors ($09/$00)
        outdoors_cgram_snaps: list[dict[str, Any]] = []
        reached_outdoors = False
        for tick in range(900):
            mod = rt.u8(lg.WRAM_MODULE)
            sub = rt.u8(lg.WRAM_SUB)
            st5d = rt.u8(0x7E005D)
            if mod == 0x0E or rt.u8(lg.WRAM_MSG_SUB) != 0:
                btn = "A" if (tick % 6) < 2 else ""
            elif mod == 0x07 and sub == 0x00:
                if st5d == 0x16:
                    btn = "A" if (tick % 10) < 3 else ("RIGHT" if (tick % 10) == 6 else "")
                else:
                    lx = rt.u16(lg.WRAM_LINK_X)
                    if lx < 2418:
                        btn = "RIGHT"
                    elif lx > 2430:
                        btn = "LEFT"
                    else:
                        btn = "DOWN"
            else:
                btn = ""
            step_checked(rt, 1, btn, "house_to_outdoors")
            if rt.u8(lg.WRAM_MODULE) == 0x09 and rt.u8(lg.WRAM_SUB) == 0x00 and rt.u8(0x7E0013) == 0x0F:
                reached_outdoors = True
                stage_frames["outdoors_f1"] = int(rt.cpu_state()["frames"])
                # Allow 2 frames for initial weather/tilemap settle, then check 15 steady frames for bulk CGRAM snaps
                step_checked(rt, 2, "", "outdoors_settle")
                base_cgram = rt.read_cgram_words()
                for f_off in range(1, 16):
                    step_checked(rt, 1, "", "outdoors_steady")
                    cur_cgram = rt.read_cgram_words()
                    diffs = [i for i in range(256) if cur_cgram[i] != base_cgram[i]]
                    if len(diffs) >= 8:
                        outdoors_cgram_snaps.append({
                            "frame_offset": f_off,
                            "indices": diffs[:16],
                            "count": len(diffs),
                        })
                    base_cgram = cur_cgram
                stage_frames["outdoors_f15"] = int(rt.cpu_state()["frames"])
                area = rt.u8(lg.WRAM_AREA)
                grab(rt, f"8. Outdoors F15 ($09/$00 ow=${area:02X})")
                break
        if not reached_outdoors:
            raise AssertionError(
                f"Failed to walk out Link's House to Outdoors ($09/$00): "
                f"mod=${rt.u8(lg.WRAM_MODULE):02X} sub=${rt.u8(lg.WRAM_SUB):02X} "
                f"x={rt.u16(lg.WRAM_LINK_X)} y={rt.u16(lg.WRAM_LINK_Y)}"
            )

    return {
        "stage_frames": stage_frames,
        "rogue_pregame_dmas": rogue_pregame_dmas,
        "visible_vblank_overruns": visible_vblank_overruns,
        "active_display_dmas": active_display_dmas,
        "visible_oam_overflows": visible_oam_overflows,
        "sp_anomalies": sp_anomalies,
        "house_cgram_snaps": house_cgram_snaps,
        "outdoors_cgram_snaps": outdoors_cgram_snaps,
        "snapshots": snapshots,
        "panels": panels,
    }


def run_dirty_wram_soft_reset_stress(
    rom_bytes: bytes,
    symbols: dict[str, int],
    snapshots: dict[str, bytes],
) -> dict[str, Any]:
    """Inject stale active gameplay flags into Title ($00) & File Select ($01) and assert 0 rogue DMAs."""
    results: dict[str, Any] = {"rogue_dmas": [], "vram_hijack": False, "mirror_stage_after": None}

    def sym(name: str, fallback: int) -> int:
        return symbols.get(name, symbols.get(f"Oracle_{name}", fallback))

    korl_marker = sym("KORL_Marker", 0x7FF3E2)
    korl_upframe = sym("KORL_UploadedFrame", 0x7FF3D7)
    korl_palload = sym("KORL_PalLoaded", 0x7FF3D8)
    horse_marker = sym("Horse_Marker", 0x7E1EDE)
    horse_upframe = sym("Horse_UploadedFrame", 0x7E1EE4)
    horse_npcup = sym("Horse_NpcUploadedFrame", 0x7E1EE5)
    korok_vram = sym("Korok_VramState", 0x7F57D2)
    mb_magic = sym("MagicBean_Magic", 0x7F5000)
    mb_up = sym("MagicBean_PendingUpload", 0x7F5006)
    mb_rest = sym("MagicBean_PendingRestore", 0x7F5007)
    ml_stage = sym("MirrorLight_NmiStage", 0x7ECFE5)
    ml_objup = sym("MirrorLight_ObjUploaded", 0x7ECFE6)
    sb_active = 0x7FF3A0
    sb_state = 0x7FF3A1
    sb_off = 0x7FF3A6
    sb_total = 0x7FF3A8
    rocs_state = sym("RocsCape_State", 0x7FF3FC)

    with lg.LakeSnesRuntime(rom_bytes, symbols=symbols) as rt:
        # First measure clean 8-frame File Select Link VRAM ($4000..$40FF) baseline
        # so normal File Select cursor/sprite animation is not confused with VRAM hijack.
        rt.load_state(snapshots["fileselect"])
        for _ in range(8):
            rt.step(1)
        clean_fs_link_vram = rt.read_vram_bytes(0x8000, 0x200)

        for state_name in ("title", "fileselect"):
            rt.load_state(snapshots[state_name])

            # Inject dirty stale gameplay flags from a simulated mid-gameplay soft-reset
            rt.w16(korl_marker, 0x4B4C)
            rt.w8(korl_upframe, 0x00)
            rt.w8(korl_palload, 0x00)

            rt.w16(horse_marker, 0x4852)
            rt.w8(horse_upframe, 0x00)
            rt.w8(horse_npcup, 0x00)

            rt.w8(korok_vram, 0x80)

            rt.w16(mb_magic, 0x424E)
            rt.w8(mb_up, 0x01)
            rt.w8(mb_rest, 0x01)

            rt.w8(ml_stage, 0x08)
            rt.w8(ml_objup, 0x01)

            rt.w8(sb_active, 0x5A)
            rt.w8(sb_state, 0x02)
            rt.w16(sb_off, 0x0000)
            rt.w16(sb_total, 0x0800)

            # Mermaid mask ($0E) + Roc's Cape gliding bit1 ($02)
            rt.w8(0x7E02B2, 0x0E)
            rt.w8(rocs_state, 0x02)

            for _ in range(8):
                st = rt.step(1)[0]
                fidx = int(st.frame_index)
                for ev in rt.dma_log(64):
                    if int(ev["frame"]) == fidx - 1 and _is_rogue_pregame_dma(ev):
                        results["rogue_dmas"].append({"state": state_name, "frame": fidx, **ev})

            if state_name == "fileselect":
                after_link_vram = rt.read_vram_bytes(0x8000, 0x200)
                if after_link_vram != clean_fs_link_vram:
                    results["vram_hijack"] = True
                results["mirror_stage_after"] = rt.u8(ml_stage)

    return results


class TestCoreBootTransitionGate(unittest.TestCase):
    """Permanent LakeSNES + Static Invariant Gate for Core/Boot/FileSelect/NMI."""

    rom_bytes: bytes = b""
    symbols: dict[str, int] = {}
    trace: dict[str, Any] = {}
    _tmp: tempfile.TemporaryDirectory[str] | None = None

    @classmethod
    def setUpClass(cls) -> None:
        env_rom = os.environ.get("OOS_TEST_ROM")
        if env_rom:
            rom_path = Path(env_rom)
            if not rom_path.is_file():
                raise unittest.SkipTest(f"OOS_TEST_ROM absent: {rom_path}")
            cls.rom_bytes = rom_path.read_bytes()
            cls.symbols = parse_sym_labels(rom_path.with_suffix(".sym"))
            lg.compile_shim()
        else:
            # Prefer the verified published cartridge via rom_guard / gameplay_cartridge when present;
            # fall back to isolated build only on unconfigured CI hosts without a selection file.
            sel_rom: Path | None = None
            try:
                agents_dir = ROOT / "Scripts" / "Agents"
                if str(agents_dir) not in sys.path:
                    sys.path.insert(0, str(agents_dir))
                import gameplay_cartridge as gc  # noqa: E402
                if gc.selection_path().is_file():
                    sel_rom, _sha = gc.selected_cartridge()
            except Exception:
                sel_rom = None
            if sel_rom is not None and sel_rom.is_file():
                cls.rom_bytes = sel_rom.read_bytes()
                cls.symbols = parse_sym_labels(sel_rom.with_suffix(".sym"))
                lg.compile_shim()
            else:
                if not RO_BASE_ROM.is_file():
                    raise unittest.SkipTest(f"RO base ROM absent: {RO_BASE_ROM}")
                lg.compile_shim()
                cls._tmp = tempfile.TemporaryDirectory(prefix="oos-core-boot-gate-")
                built = lg.assemble_isolated_rom(RO_BASE_ROM, Path(cls._tmp.name))
                cls.rom_bytes = built.rom_bytes
                cls.symbols = built.symbols

        filmstrip_env = os.environ.get("OOS_BOOT_FILMSTRIP_OUT")
        cls.trace = run_cold_boot_transition_trace(
            cls.rom_bytes,
            cls.symbols,
            capture_panels=bool(filmstrip_env),
        )
        if filmstrip_env:
            save_transition_filmstrip(cls.trace["panels"], Path(filmstrip_env))
        cls.dirty_stress = run_dirty_wram_soft_reset_stress(
            cls.rom_bytes, cls.symbols, cls.trace["snapshots"]
        )
        json_env = os.environ.get("OOS_BOOT_JSON_OUT")
        if json_env:
            out_p = Path(json_env)
            out_p.parent.mkdir(parents=True, exist_ok=True)
            out_p.write_text(
                json.dumps(
                    {
                        "stage_frames": cls.trace["stage_frames"],
                        "rogue_pregame_dmas": cls.trace["rogue_pregame_dmas"],
                        "visible_vblank_overruns": cls.trace["visible_vblank_overruns"],
                        "active_display_dmas": cls.trace["active_display_dmas"],
                        "visible_oam_overflows": cls.trace["visible_oam_overflows"],
                        "sp_anomalies": cls.trace["sp_anomalies"],
                        "house_cgram_snaps": cls.trace["house_cgram_snaps"],
                        "outdoors_cgram_snaps": cls.trace["outdoors_cgram_snaps"],
                        "dirty_wram_stress": cls.dirty_stress,
                    },
                    indent=2,
                ),
                encoding="utf-8",
            )

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def test_01_cold_boot_title_fileselect_nameentry_house_outdoors_transitions(self) -> None:
        """[unconfirmed_lakesnes_pending_mesen] Zero rogue pregame DMAs, zero visible VBlank overruns, zero snaps."""
        tr = self.trace
        self.assertEqual(
            tr["rogue_pregame_dmas"],
            [],
            f"Rogue custom NMI DMAs fired during Boot/Title/FileSelect ($00..$05): "
            f"{tr['rogue_pregame_dmas'][:5]}",
        )
        self.assertEqual(
            tr["visible_vblank_overruns"],
            [],
            f"Visible VBlank overrun(s) (midframe forced-blank > 0) during transitions: "
            f"{tr['visible_vblank_overruns'][:5]}",
        )
        self.assertEqual(
            tr["active_display_dmas"],
            [],
            f"Active-display PPU DMA(s) on visible frames: {tr['active_display_dmas'][:5]}",
        )
        self.assertEqual(
            tr["visible_oam_overflows"],
            [],
            f"OAM overflow(s) on visible frames: {tr['visible_oam_overflows'][:5]}",
        )
        self.assertEqual(
            tr["sp_anomalies"],
            [],
            f"Stack pointer anomaly(ies) across Boot->Outdoors: {tr['sp_anomalies'][:5]}",
        )
        self.assertEqual(
            tr["house_cgram_snaps"],
            [],
            f"Post-fade CGRAM snap(s) in Link's House ($07/$00 steady INIDISP=$0F): "
            f"{tr['house_cgram_snaps'][:5]}",
        )
        self.assertEqual(
            tr["outdoors_cgram_snaps"],
            [],
            f"Post-fade bulk CGRAM snap(s) Outdoors ($09/$00 steady INIDISP=$0F): "
            f"{tr['outdoors_cgram_snaps'][:5]}",
        )

    def test_02_soft_reset_dirty_wram_nmi_module_gate_stress(self) -> None:
        """[unconfirmed_lakesnes_pending_mesen] Dirty gameplay WRAM across soft-reset triggers 0 rogue DMAs."""
        res = self.dirty_stress
        self.assertEqual(
            res["rogue_dmas"],
            [],
            f"Dirty-WRAM soft-reset triggered rogue custom DMA(s) in Title/FileSelect: "
            f"{res['rogue_dmas'][:5]}",
        )
        self.assertFalse(
            res["vram_hijack"],
            "Dirty Mermaid/RocsCape state hijacked File Select Link VRAM ($4000/$4100)!",
        )

    def test_03_static_nmi_uploader_module_gating_invariants(self) -> None:
        """Every core custom NMI uploader must enforce explicit $10 module gating in ASM."""
        checks = [
            (
                "Core/nmi_arbiter.asm",
                r"NmiArbiter_RunSlot1:.*?LDA\.b \$10 : CMP\.b #\$07",
                "NmiArbiter_RunSlot1 must gate Slot-1 & Korok on $10 in {$07,$09,$0B} at entry",
            ),
            (
                "Core/nmi_arbiter.asm",
                r"LDA\.b \$10 : CMP\.b #\$04 : BCC \.calc_budget",
                "NmiArbiter_BeginVBlank must allow Link-skip on Name Entry ($04) to prevent VBlank overrun",
            ),
            (
                "Core/nmi_arbiter.asm",
                r"\.unstaged\s+LDA\.b \$16 : CMP\.b #\$02 : BNE \.full\s+LDA\.b \$10 : CMP\.b #\$06 : BCC \.full",
                "HUD_NMIUpload_Dispatch .unstaged must gate $16==$02 shortcut on $10 >= $06",
            ),
            (
                "Masks/horse_sparse_runtime.asm",
                r"\.native.*?LDA\.b \$10 : CMP\.b #\$06 : BCC \.vanilla_link",
                "Horse_LinkDmaPrefix .native must short-circuit $10 < $06 straight to vanilla $008A12",
            ),
            (
                "Masks/horse_sparse_runtime.asm",
                r"\.not_mounted.*?LDA\.b \$10 : CMP\.b #\$05",
                "Horse_NmiUpload .not_mounted must gate Horse item/NPC restore DMAs on $10 >= $05",
            ),
            (
                "Masks/horse_sparse_runtime.asm",
                r"\.replay.*?LDA\.l KORL_Marker : CMP\.w #\$4B4C.*?JSL KORL_NmiUpload",
                "Horse_NmiUpload .replay must gate KORL_NmiUpload on $10 gameplay & KORL_Marker == $4B4C",
            ),
            (
                "Sprites/NPCs/bean_vendor.asm",
                r"MagicBean_NmiUpload_Long:.*?LDA\.b \$10 : CMP\.b #\$06",
                "MagicBean_NmiUpload_Long must gate VRAM DMAs on $10 >= $06",
            ),
            (
                "Dungeons/mirror_shield_light.asm",
                r"MirrorLight_NmiUpload:.*?CMP\.b #\$08.*?LDA\.l \$7E0010 : CMP\.b #\$06 : BCS \.run",
                "MirrorLight_NmiUpload Stage 8 must drop stale restore without DMA when $10 < $06",
            ),
            (
                "Core/Cutscene/attract_storybook.asm",
                r"Storybook_NmiStream:.*?LDA\.b \$10\s+CMP\.b #\$14\s+BNE \.fast_exit",
                "Storybook_NmiStream must gate VRAM streaming strictly to Module $14 (Attract)",
            ),
            (
                "Items/goldstar.asm",
                r"MaybeUploadBirdGraphicsToOam:.*?LDA\.b \$10 : CMP\.b #\$06 : BCC \.vanilla",
                "MaybeUploadBirdGraphicsToOam must gate Bird/Rooster VRAM DMA on $10 >= $06",
            ),
            (
                "Masks/wolf_mask.asm",
                r"WolfDig_SelectBodyDma:.*?LDA\.l \$7E0010 : CMP\.b #\$06 : BCC \.vanilla",
                "WolfDig_SelectBodyDma must gate Mole Mitts body redirect on $10 >= $06",
            ),
            (
                "Core/title/file_select.asm",
                r"org \$0CE8AD : dw \$35AE.*?org \$0CE8DF : dw \$75AE.*?org \$0CE9BF : dw \$147F.*?LDA\.b \$10 : CMP\.b #\$04 : BEQ \.name_entry.*?OracleFS_NameHdmaRG:",
                "file_select.asm must preserve Name Entry ($04) Maku Hollow frame, divider clear, and shifted HDMA",
            ),
        ]
        for rel, pattern, msg in checks:
            src = (ROOT / rel).read_text(encoding="utf-8", errors="ignore")
            self.assertRegex(src, re.compile(pattern, re.DOTALL), f"{rel}: {msg}")

    def test_04_reusable_overworld_mosaic_table_lock(self) -> None:
        """Reusable Overworld Mosaic table lock checker (legacy $140200 + OOSOW192 $230240)."""
        legacy, ext192 = read_overworld_mosaic_table(self.rom_bytes)
        # 1. Legacy $140200 ($00..$9F) and OOSOW192 table 3 ($230240[0:160]) must stay in lockstep.
        parity_mismatches = [
            f"${i:02X}: legacy=0x{legacy[i]:02X} != ext192=0x{ext192[i]:02X}"
            for i in range(160)
            if legacy[i] != ext192[i]
        ]
        self.assertEqual(
            parity_mismatches,
            [],
            f"Legacy $140200 and OOSOW192 $230240 mosaic tables diverged: {parity_mismatches[:8]}",
        )
        # 2. Wayward Village ($23, $24, $2B, $2C) must have ZERO mosaic bits in ROM table.
        for wmap in (0x23, 0x24, 0x2B, 0x2C):
            self.assertEqual(
                ext192[wmap],
                0x00,
                f"Wayward Village map ${wmap:02X} must have mosaic=0x00, got 0x{ext192[wmap]:02X}",
            )
        # 3. Self-test the lock helper against an injected 1-byte unauthorized mosaic mutation.
        cur_pin = {i: ext192[i] for i in range(192) if ext192[i] != 0}
        self.assertEqual(verify_overworld_mosaic_table_lock(self.rom_bytes, cur_pin), [])
        mutated = bytearray(self.rom_bytes)
        mutated[OOSOW192_MOSAIC_TABLE_PC + 0x23] = 0x02
        errs = verify_overworld_mosaic_table_lock(bytes(mutated), cur_pin)
        self.assertTrue(
            any("$23" in e for e in errs),
            f"Mosaic lock helper failed to detect mutation on $23: {errs}",
        )


def _cli_main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Core/Boot/FileSelect/NMI LakeSNES Transition Gate")
    parser.add_argument("--rom", type=Path, help="Compiled .sfc to audit (default: isolated build)")
    parser.add_argument("--filmstrip", type=Path, help="Output 2x-scaled 8-panel filmstrip PNG")
    parser.add_argument("--json-out", type=Path, help="Optional JSON report path")
    args, remaining = parser.parse_known_args(argv)

    if args.rom is not None:
        os.environ["OOS_TEST_ROM"] = str(args.rom)
    if args.filmstrip is not None:
        os.environ["OOS_BOOT_FILMSTRIP_OUT"] = str(args.filmstrip)

    if args.json_out is not None:
        os.environ["OOS_BOOT_JSON_OUT"] = str(args.json_out)

    suite = unittest.defaultTestLoader.loadTestsFromTestCase(TestCoreBootTransitionGate)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(_cli_main(sys.argv[1:]))

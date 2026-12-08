#!/usr/bin/env python3
"""Deterministic LakeSnes QA gauntlet scenarios for Oracle of Secrets.

Scenarios run against LakeSnesRuntime (from Scripts/QA/lakesnes_gauntlet.py),
capture 256x224 PNG keyframes + ContactPanel overview tiles, enforce confirmed
logic/state/VRAM/OAM/palette/render invariants, and tag all cycle/lag/VBlank/OAM
timing measurements with `"timing_status": "unconfirmed_lakesnes_pending_mesen"`.
"""
from __future__ import annotations

from dataclasses import dataclass
import sys
from pathlib import Path
from typing import Any, Callable

try:
    import savestate_guard
except ImportError:
    _sg_qa_dir = str(Path(__file__).resolve().parent)
    if _sg_qa_dir not in sys.path:
        sys.path.insert(0, _sg_qa_dir)
    import savestate_guard

from lakesnes_gauntlet import (
    ContactPanel,
    LakeSnesRuntime,
    OamEntry,
    SRAM_ARROWS,
    SRAM_BOW,
    SRAM_CUR_HP,
    SRAM_FLUTE,
    SRAM_FOLLOWER_ID,
    SRAM_GAME_STATE,
    SRAM_KYDROG_REMOVED,
    SRAM_MAX_HP,
    SRAM_OOSPROG2,
    SRAM_PEARL,
    SRAM_SAVED_WORLD,
    SRAM_SHIELD,
    SRAM_SWORD,
    TIMING_STATUS_UNCONFIRMED,
    WRAM_AREA,
    WRAM_BG1H,
    WRAM_BG2H,
    WRAM_BRIGHT,
    WRAM_CUR_BG_GFX,
    WRAM_CUR_PAL_OVERRIDE,
    WRAM_CUR_SPR_GFX,
    WRAM_CURRENT_ROOM_HDR0,
    WRAM_INDOORS,
    WRAM_LINK_X,
    WRAM_LINK_Y,
    WRAM_MASK,
    WRAM_MODULE,
    WRAM_MSG_SUB,
    WRAM_OVERLAY,
    WRAM_ROOM,
    WRAM_SUB,
    WRAM_TIME_HOURS,
    WRAM_TSQ,
    WRAM_CGADSUBQ,
    analyze_rgba_frame,
    save_png,
)

# Extra shared RAM addresses verified against Core/ram.asm, Core/sram.asm & Core/symbols.asm
SRAM_SIDE_QUEST2 = 0x7EF3D8       # !SideQuest2_RanchGirl = $01
WRAM_LINK_WALL_CHEAT = 0x7E037F   # LinkWallCheat (temporary traversal helper, always restored to 0)
WRAM_DARKLAMP = 0x7E0458          # DARKLAMP (1 = dark room without light)
WRAM_LIGHT_TORCHES = 0x7E045A     # LIGHT (lit torch count in room)
WRAM_SLOT1_OWNER = 0x7E022C       # Slot1_ActiveOwner (1..6)
WRAM_VBLANK_BUDGET_REM = 0x7E0230  # 2B signed VBlank_BudgetRem
WRAM_VBLANK_FRAME_SPENT = 0x7E0232  # 2B VBlank_FrameSpent
WRAM_VBLANK_MANDATORY = 0x7E0234  # 2B VBlank_MandatoryBytes
WRAM_VBLANK_YIELD_MASK = 0x7E0236  # bit0=AnimBG, bit1=Slot1, bit2=KORL
WRAM_BG_OBJ_SHEETS = 0x7EC2F8     # 8-byte BG/OBJ sheet list
WRAM_WORLDFLAG = 0x7E0FFF
WRAM_HYLIAN_GUARD_VRAM = 0x7F57D8
WRAM_WAYWARD_VRAM = 0x7F57EA
WRAM_NMI_YIELD_CNT = 0x7F5F1A     # 2B NmiArbiter_YieldCount
WRAM_NMI_ANIM_YIELD = 0x7F5F1E    # 2B NmiArbiter_AnimYieldCnt
WRAM_NMI_MODE17 = 0x7E0017        # $02 = NMI_UploadBG3Text (2,016 B)

DEFAULT_PART0_STORM = [
    {"addr": SRAM_GAME_STATE, "value": 0x00},
    {"addr": SRAM_OOSPROG2, "value": 0x90},
    {"addr": SRAM_SAVED_WORLD, "value": 0x00},
    {"addr": WRAM_WORLDFLAG, "value": 0x00},
    {"addr": SRAM_MAX_HP, "value": 0x28},
    {"addr": SRAM_CUR_HP, "value": 0x28},
]

# Post-intro Kalyxo: Story2_Part0Storm ($80) cleared (0x1D = ImpaIntro|Kydrog|ImpaLeft|LegacyHouse)
DEFAULT_POST_INTRO_KALYXO = [
    {"addr": SRAM_GAME_STATE, "value": 0x02},
    {"addr": SRAM_OOSPROG2, "value": 0x1D},
    {"addr": SRAM_SAVED_WORLD, "value": 0x00},
    {"addr": WRAM_WORLDFLAG, "value": 0x00},
    {"addr": SRAM_KYDROG_REMOVED, "value": 0x01},
    {"addr": SRAM_SWORD, "value": 0x01},
    {"addr": SRAM_SHIELD, "value": 0x01},
    {"addr": SRAM_MAX_HP, "value": 0x30},
    {"addr": SRAM_CUR_HP, "value": 0x30},
    {"addr": SRAM_FOLLOWER_ID, "value": 0x00},
]


@dataclass(frozen=True)
class ScenarioDef:
    id: str
    title: str
    fn: Callable[[LakeSnesRuntime, Path | None, str], dict[str, Any]]


def _s16(v: int) -> int:
    return v - 0x10000 if v >= 0x8000 else v


def _make_finding(
    scenario_id: str,
    code: str,
    severity: str,
    message: str,
    *,
    location: str = "",
    details: dict[str, Any] | None = None,
    confirmed: bool = True,
) -> dict[str, Any]:
    out: dict[str, Any] = {
        "scenario": scenario_id,
        "code": code,
        "severity": severity,
        "confirmed": confirmed,
        "message": message,
    }
    if not confirmed:
        out["timing_status"] = TIMING_STATUS_UNCONFIRMED
    if location:
        out["location"] = location
    if details:
        out["details"] = details
    return out


class ScenarioCtx:
    """Shared state, capture, invariant, and timing ledger for one scenario."""

    def __init__(self, sc_id: str, rt: LakeSnesRuntime, out_dir: Path | None, run_label: str):
        self.id = sc_id
        self.rt = rt
        self.out_dir = out_dir
        self.run_label = run_label
        self.findings: list[dict[str, Any]] = []
        self.panels: list[ContactPanel] = []
        self.keyframes: list[str] = []
        self.metrics: dict[str, Any] = {
            "timing_status": TIMING_STATUS_UNCONFIRMED,
            "sweeps": {},
        }

    def add_finding(
        self,
        code: str,
        severity: str,
        message: str,
        *,
        location: str = "",
        details: dict[str, Any] | None = None,
        confirmed: bool = True,
    ) -> None:
        self.findings.append(
            _make_finding(
                self.id, code, severity, message,
                location=location, details=details, confirmed=confirmed,
            )
        )

    def capture(self, name: str, subtitle: str, *, panel_status: str | None = None) -> dict[str, Any]:
        rgba = self.rt.screenshot_rgba()
        px = analyze_rgba_frame(rgba)
        if self.out_dir is not None:
            png_path = save_png(rgba, self.out_dir / self.id / f"{name}.png", scale=1)
            self.keyframes.append(str(png_path))
        status = panel_status or ("FAIL" if self.has_failures() else "PASS")
        self.panels.append(ContactPanel(label=f"{self.id}:{name}", subtitle=subtitle, rgba=rgba, status=status))
        return {"pixels": px, "rgba": rgba}

    def sweep(
        self,
        tag: str,
        buttons: str,
        frames: int,
        *,
        fail_on_lag: bool = True,
        fail_on_black_bar: bool = True,
        fail_on_vblank_overrun: bool = True,
        fail_on_active_ppu_dma: bool = True,
    ) -> dict[str, Any]:
        stats = self.rt.hold_with_stats(buttons, frames)
        stats["timing_status"] = TIMING_STATUS_UNCONFIRMED
        self.metrics["sweeps"][tag] = stats
        loc = f"area:0x{self.rt.u8(WRAM_AREA):02X}/room:0x{self.rt.u16(WRAM_ROOM):04X}"
        if fail_on_black_bar and stats["midframe_forced_blank_lines_total"] > 0:
            self.add_finding(
                f"{tag}_black_bars",
                "critical",
                f"Mid-frame forced blanking / top black bars ({stats['midframe_forced_blank_lines_total']} scanlines, max={stats['midframe_forced_blank_lines_max']})",
                location=loc,
                details={"forced_blank_pcs": stats["forced_blank_pcs"], "stats": stats},
                confirmed=True,
            )
        if fail_on_active_ppu_dma and stats.get("active_display_ppu_dma_count", 0) > 0:
            self.add_finding(
                f"{tag}_active_display_ppu_dma",
                "critical",
                (
                    f"Live active-display VRAM/CGRAM/OAM DMA while unblanked "
                    f"({stats['active_display_ppu_dma_count']} xfer(s), "
                    f"{stats['active_display_ppu_dma_bytes_total']} B, "
                    f"first vpos={stats['active_display_ppu_dma_vpos_min']})"
                ),
                location=loc,
                details={
                    "active_display_ppu_dma_pcs": stats.get("active_display_ppu_dma_pcs", []),
                    "stats": stats,
                },
                confirmed=True,
            )
        if stats["vblank_end_vpos_max"] > 261:
            self.add_finding(
                f"{tag}_vblank_overrun",
                "error" if fail_on_vblank_overrun else "warning",
                f"VBlank end vpos {stats['vblank_end_vpos_max']} > 261 (indicative LakeSNES timing)",
                location=loc,
                details=stats,
                confirmed=False,
            )
        if fail_on_lag and stats["lag_frames"] > 0:
            self.add_finding(
                f"{tag}_lag_frames",
                "error",
                f"Lag frames={stats['lag_frames']}/{frames} (active_mc avg={stats['active_mc_avg']}, max={stats['active_mc_max']}) [indicative pending Mesen]",
                location=loc,
                details=stats,
                confirmed=False,
            )
        return stats

    def check_lit_playable(self, tag: str, *, expected_modules: tuple[int, ...] = (0x07, 0x09, 0x0B)) -> dict[str, Any]:
        p = self.rt.probe(with_pixels=True)
        loc = f"mod:0x{p['module']:02X} area:0x{p['area']:02X} room:0x{p['room']:04X}"
        if p["module"] not in expected_modules:
            self.add_finding(
                f"{tag}_module", "error",
                f"Expected module {[hex(m) for m in expected_modules]}, got 0x{p['module']:02X}",
                location=loc, details={"probe": {k: v for k, v in p.items() if k != "rgba"}},
            )
        if p["bright_q"] != 0x0F or p["ppu"]["forced_blank"] != 0:
            self.add_finding(
                f"{tag}_forced_blank", "critical",
                f"Display unlit or forced blank (bright_q=0x{p['bright_q']:02X}, ppu.forced_blank={p['ppu']['forced_blank']})",
                location=loc,
            )
        if p["pixels"]["leading_black_scanlines"] > 0:
            indoors = self.rt.u8(WRAM_INDOORS) != 0
            if (not indoors) or p["pixels"]["leading_black_scanlines"] >= 16:
                self.add_finding(
                    f"{tag}_leading_black", "critical",
                    f"{p['pixels']['leading_black_scanlines']} leading black scanlines in rendered frame",
                    location=loc, details=p["pixels"],
                )
        mid_band = int(p["pixels"].get("midframe_black_band_max_rows", 0))
        if mid_band >= 2:
            self.add_finding(
                f"{tag}_midframe_black_band", "critical",
                f"Mid-frame black band of {mid_band} scanlines at y={p['pixels'].get('midframe_black_band_y', -1)}",
                location=loc, details=p["pixels"],
            )
        return p

    def has_failures(self) -> bool:
        return any(f["severity"] in ("critical", "error") for f in self.findings)

    def finalize(self, summary: str) -> dict[str, Any]:
        # Re-tag panel statuses cleanly according to final scenario verdict if still PASS
        passed = not self.has_failures()
        if not passed:
            for p in self.panels:
                if p.status == "PASS":
                    p.status = "FAIL"
        return {
            "id": self.id,
            "passed": passed,
            "timing_status": TIMING_STATUS_UNCONFIRMED,
            "summary": summary,
            "findings": self.findings,
            "metrics": self.metrics,
            "keyframes": self.keyframes,
            "_panels": self.panels,
        }


def _vram_tile_sum(rt: LakeSnesRuntime, word_addr: int, word_count: int = 16) -> int:
    return sum(rt.read_vram_words(word_addr, word_count))


def _check_oam_tile_backing(rt: LakeSnesRuntime, entry: OamEntry, obj_adr1: int = 0x4000, obj_adr2: int = 0x5000) -> bool:
    base = obj_adr2 if entry.page else obj_adr1
    words = rt.read_vram_words(base + entry.tile * 16, 16)
    return any(w != 0 for w in words)


def _walk_to_area(rt: LakeSnesRuntime, target_area: int, attempts: list[tuple[int, int, str]], *, steps: int = 16) -> dict[str, Any] | None:
    for wx, wy, btn in attempts:
        rt.set_link_pos(wx, wy)
        for _ in range(steps):
            rt.step(8, btn)
            if rt.u8(WRAM_AREA) == target_area and rt.u8(WRAM_MODULE) in (0x09, 0x0B):
                # Release movement immediately so Link does not overrun while BG2 scrolls.
                for _ in range(140):
                    if rt.u8(WRAM_SUB) == 0 and rt.u8(WRAM_BRIGHT) == 0x0F:
                        rt.step(12)
                        return rt.probe()
                    rt.step(4, "")
    return None


def _walk_noclip_to(
    rt: LakeSnesRuntime,
    target_x: int,
    target_y: int,
    *,
    y_first: bool = True,
    max_steps: int = 340,
    settle_frames: int = 20,
) -> dict[str, Any]:
    """Walk Link smoothly using temporary LinkWallCheat ($7E037F=1) so OW camera & sprites stream natively."""
    rt.w8(WRAM_LINK_WALL_CHEAT, 1)
    try:
        for _ in range(max_steps):
            x, y = rt.u16(WRAM_LINK_X), rt.u16(WRAM_LINK_Y)
            dx, dy = target_x - x, target_y - y
            if abs(dx) <= 10 and abs(dy) <= 10 and rt.u8(WRAM_SUB) == 0:
                break
            if y_first:
                btn = ("UP" if dy < 0 else "DOWN") if abs(dy) > 10 else ("LEFT" if dx < 0 else "RIGHT")
            else:
                btn = ("LEFT" if dx < 0 else "RIGHT") if abs(dx) > 10 else ("UP" if dy < 0 else "DOWN")
            rt.step(6, btn)
    finally:
        rt.w8(WRAM_LINK_WALL_CHEAT, 0)
    for _ in range(40):
        if rt.u8(WRAM_SUB) == 0 and rt.u8(WRAM_BRIGHT) == 0x0F:
            break
        rt.step(4, "")
    if settle_frames > 0:
        rt.step(settle_frames)
    return rt.probe()


def _walk_to_wayward_stand(rt: LakeSnesRuntime, target_y: int = 0x0AD8, *, settle_frames: int = 8) -> None:
    """Walk OW $23 plaza -> east road -> stand without crossing doors or the moat."""
    for x, y, y_first in ((0x0720, 0x0948, False), (0x0720, 0x09C8, True), (0x0930, 0x09C8, False)):
        _walk_noclip_to(rt, x, y, y_first=y_first, max_steps=340, settle_frames=4)
    _walk_noclip_to(rt, 0x0930, target_y, y_first=True, max_steps=340, settle_frames=settle_frames)


# ---------------------------------------------------------------------------
# 1. intro_rain_impa
# ---------------------------------------------------------------------------

def run_intro_rain_impa(rt: LakeSnesRuntime, out_dir: Path | None, run_label: str) -> dict[str, Any]:
    ctx = ScenarioCtx("intro_rain_impa", rt, out_dir, run_label)
    rt.boot_to_playable()
    rt.apply_writes([
        *DEFAULT_PART0_STORM,
        {"addr": SRAM_FOLLOWER_ID, "value": 0x01},  # Impa follower
    ])
    rt.load_overworld(0x0104, 0x33)
    # Walk slightly south/east under Part 0 storm rain so Follower Impa steps behind Link
    ctx.sweep("storm_walk", "DOWN", 20, fail_on_lag=False)
    p = ctx.check_lit_playable("ow33_storm", expected_modules=(0x09,))
    ppu = p["ppu"]

    # Collect OAM entries cleanly near Link/Impa (exclude rain particles which are chr small dots & off-body)
    oam = rt.read_oam_entries(only_visible=True)
    # Link is rendered around center-screen near his world->screen coords; Follower Impa follows closely within 40px
    link_sx = (p["x"] - ppu["bg_hscroll"][1]) & 0xFF
    link_sy = (p["y"] - ppu["bg_vscroll"][1]) & 0xFF
    near_link = [
        e for e in oam
        if abs(((e.x - link_sx + 128) & 0xFF) - 128) <= 44 and abs(e.y - link_sy) <= 44
    ]
    # Note: Follower Impa ($01 -> CHR $20/$22/$24/$26/$28/$2A.. page 0 or $04 sheet) or Sprite $76 NPC
    # Follower Impa ($01 -> OBJ4 palette == 4 per #46; broken 9846d8ac uses OBJ3 palette == 3).
    impa_tiles = [e for e in near_link if e.palette != 7 and e.large and e.page == 0]
    bad_pal_tiles = [e for e in impa_tiles if e.palette < 4]

    ctx.metrics.update({
        "overlay": f"0x{p['overlay']:02X}",
        "cgadsub": f"0x{ppu['cgadsub']:02X}",
        "tm": f"0x{ppu['tm']:02X}",
        "ts": f"0x{ppu['ts']:02X}",
        "impa_oam_candidates": [e.to_dict() for e in impa_tiles],
        "near_link_oam_palettes": sorted({e.palette for e in near_link}),
    })

    if p["overlay"] != 0x9F:
        ctx.add_finding(
            "part0_storm_overlay_missing", "error",
            f"Expected Part 0 storm overlay 0x9F on OW $33, got 0x{p['overlay']:02X}",
            location="area:0x33",
        )
    if (ppu["cgadsub"] & 0x10) == 0 or (ppu["ts"] & 0x01) == 0:
        ctx.add_finding(
            "rain_cgadsub_disabled", "error",
            f"Rain subscreen/OBJ color math inactive (CGADSUB=0x{ppu['cgadsub']:02X}, TS=0x{ppu['ts']:02X})",
            location="area:0x33",
        )
    if not impa_tiles:
        ctx.add_finding(
            "impa_follower_oam_missing", "warning",
            "No 16x16 Follower Impa OAM candidates detected near Link",
            location="area:0x33",
            details={"near_link": [e.to_dict() for e in near_link]},
        )
    elif bad_pal_tiles:
        ctx.add_finding(
            "impa_palette_below_4", "error",
            f"Impa Follower OAM uses palette {[e.palette for e in bad_pal_tiles]} (< 4), bypassing SNES $2131 color math (expected OBJ4/$04 >= 4 per #46)",
            location="area:0x33",
            details={"bad_oam": [e.to_dict() for e in bad_pal_tiles], "cgadsub": ppu["cgadsub"]},
        )

    # Also test Sprite $76 NPC Impa on OW $33 if placed nearby at (12, 10) -> ($06C0, $0CA0)
    rt.set_link_pos(0x06C0, 0x0CC0, direction=0)
    rt.step(12)
    spr_list = rt.list_active_sprites()
    npc_impa = [s for s in spr_list if s["type"] == 0x76]
    if npc_impa:
        p_npc = rt.probe()
        ppu_n = p_npc["ppu"]
        impa_sx = (npc_impa[0]["x"] - ppu_n["bg_hscroll"][1]) & 0x1FF
        impa_sy = (npc_impa[0]["y"] - ppu_n["bg_vscroll"][1]) & 0x1FF
        npc_oam = [
            e for e in rt.read_oam_entries(only_visible=True)
            if abs(e.x - impa_sx) <= 24 and abs(e.y - impa_sy) <= 32 and e.page == 1
        ]
        bad_npc = [e for e in npc_oam if e.palette < 4]
        ctx.metrics["npc_impa_sprites"] = npc_impa
        ctx.metrics["npc_impa_oam"] = [e.to_dict() for e in npc_oam]
        if bad_npc:
            ctx.add_finding(
                "impa_npc_palette_below_4", "error",
                f"NPC Impa ($76) OAM uses palette {[e.palette for e in bad_npc]} (< 4), bypassing $2131 rain color math",
                location="area:0x33", details={"bad_oam": [e.to_dict() for e in bad_npc]},
            )
    ctx.capture("ow33_storm_impa", f"CGADSUB=0x{ppu['cgadsub']:02X} ImpaPals={sorted({e.palette for e in impa_tiles})}")
    return ctx.finalize(f"OW $33 storm CGADSUB=0x{ppu['cgadsub']:02X}, Impa follower pals={sorted({e.palette for e in impa_tiles})}")


# ---------------------------------------------------------------------------
# 2. intro_stalfos_patrol
# ---------------------------------------------------------------------------
def run_intro_stalfos_patrol(rt: LakeSnesRuntime, out_dir: Path | None, run_label: str) -> dict[str, Any]:
    ctx = ScenarioCtx("intro_stalfos_patrol", rt, out_dir, run_label)
    rt.boot_to_playable()
    # Night Storm (21:00) ensures unguarded WaywardTravel_Tick (Anju/Granny $30, flags_req=0)
    # fires alongside Intro Stalfos ($3F) if GameState<2 guard is absent.
    rt.apply_writes([
        *DEFAULT_PART0_STORM,
        {"addr": SRAM_FOLLOWER_ID, "value": 0x00},
        {"addr": WRAM_TIME_HOURS, "value": 21},
    ])
    rt.load_overworld(0x00FE, 0x23)
    # Settle near 0x00FE ($0938, $0AF8) and step slightly west to observe Intro Stalfos + WaywardNpc clash
    ctx.sweep("intro_ow23_settle", "", 24, fail_on_lag=False)
    p = rt.probe()
    if p["module"] == 0x09:
        ctx.sweep("intro_ow23_walk", "LEFT", 18, fail_on_lag=False)
    p_end = rt.probe()
    sprs = rt.list_active_sprites()
    wayward = [s for s in sprs if s["type"] == 0x30]
    stalfos = [s for s in sprs if s["type"] in (0x3F, 0x42)]
    wayward_vram_state = rt.u8(WRAM_WAYWARD_VRAM)
    hylian_vram_state = rt.u8(WRAM_HYLIAN_GUARD_VRAM)
    slot1_owner = rt.u8(WRAM_SLOT1_OWNER)
    slot1_vram_words = rt.read_vram_words(0x5400, 32)
    dma = rt.dma_log(128)
    slot1_dmas = [d for d in dma if 0x5400 <= d["dst_vram_word"] < 0x5800]

    ctx.metrics.update({
        "module_end": f"0x{p_end['module']:02X}",
        "msg_sub": p_end["msg_sub"],
        "cur_spr_gfx": f"0x{p_end['cur_spr_gfx']:02X}",
        "active_sprites": sprs,
        "wayward_vram_state": f"0x{wayward_vram_state:02X}",
        "hylian_vram_state": f"0x{hylian_vram_state:02X}",
        "slot1_owner": slot1_owner,
        "slot1_dmas": [
            {"src": f"0x{d['src_addr24']:06X}", "dst": f"0x{d['dst_vram_word']:04X}", "size": d["size"], "pc": rt.sym_index.resolve(d["pc24"])}
            for d in slot1_dmas[:12]
        ],
        "slot1_sample_words": [hex(w) for w in slot1_vram_words[:16]],
    })

    if p_end["module"] != 0x09 or p_end["msg_sub"] != 0:
        ctx.add_finding(
            "intro_wayward_dialogue_hijack", "error",
            f"Intro OW $23 interrupted by module=0x{p_end['module']:02X}, msg_sub={p_end['msg_sub']} (Wayward traveler spawn during GameState<2)",
            location="area:0x23", details={"sprites": sprs},
        )
    if wayward or wayward_vram_state != 0:
        ctx.add_finding(
            "intro_wayward_slot1_clobber", "error",
            f"WaywardNpc active during GameState<2 (sprites={len(wayward)}, WaywardNpc_VramState=0x{wayward_vram_state:02X}, Slot1_Owner={slot1_owner}), clobbering Intro Stalfos Slot 1 ($5400-$57FF)",
            location="area:0x23", details={"wayward_sprites": wayward, "slot1_dmas": ctx.metrics["slot1_dmas"]},
        )
    if hylian_vram_state != 0:
        ctx.add_finding(
            "intro_hylianguard_slot1_clobber", "error",
            f"HylianGuard Slot 1 uploader activated during Intro Stalfos (VramState=0x{hylian_vram_state:02X})",
            location="area:0x23",
        )
    if not stalfos:
        ctx.add_finding(
            "intro_stalfos_missing", "error",
            f"No Intro Stalfos ($3F/$42) found active on OW $23 GameState=0 (active={[hex(s['type']) for s in sprs]})",
            location="area:0x23",
        )
    else:
        if not any(w != 0 for w in slot1_vram_words):
            ctx.add_finding("intro_stalfos_blank_slot1", "error", "VRAM Slot 1 ($5400) is blank on Intro OW $23", location="vram:0x5400")
    ctx.capture("ow23_intro_stalfos", f"spr={[hex(s['type']) for s in sprs[:5]]} WwVram=0x{wayward_vram_state:02X}")
    return ctx.finalize(f"OW $23 GameState=0: sprites={[hex(s['type']) for s in sprs]}, WaywardVram=0x{wayward_vram_state:02X}, msg_sub={p_end['msg_sub']}")


# ---------------------------------------------------------------------------
# 3. intro_farore_glade
# ---------------------------------------------------------------------------
def run_intro_farore_glade(rt: LakeSnesRuntime, out_dir: Path | None, run_label: str) -> dict[str, Any]:
    ctx = ScenarioCtx("intro_farore_glade", rt, out_dir, run_label)
    rt.boot_to_playable()
    rt.apply_writes([
        *DEFAULT_PART0_STORM,
        {"addr": SRAM_KYDROG_REMOVED, "value": 0x00},
        {"addr": SRAM_FOLLOWER_ID, "value": 0x00},
        {"addr": WRAM_TIME_HOURS, "value": 12},
    ])
    rt.load_overworld(0x00FE, 0x23)
    rt.step(12, "DOWN")
    # Walk south edge (Y=$0B30, clear of town buildings/0x626 trigger) west into OW $2A, then up toward Farore ($73)
    landed = _walk_noclip_to(rt, 0x0540, 0x0B30, y_first=True, max_steps=280, settle_frames=8)
    if landed["area"] != 0x2A:
        ctx.add_finding("farore_glade_unreachable", "critical", f"Could not cross west from OW $23 into OW $2A (landed area=0x{landed['area']:02X})", location="area:0x2A")
        ctx.capture("ow2a_unreachable", f"Cross to OW $2A landed 0x{landed['area']:02X}")
        return ctx.finalize(f"Failed to cross into OW $2A (area=0x{landed['area']:02X})")

    if landed["module"] == 0x0E or landed["msg_sub"] != 0:
        rt.dismiss_dialogue()
    _walk_noclip_to(rt, 0x0540, 0x0AD8, y_first=True, max_steps=60, settle_frames=16)
    if rt.u8(WRAM_MODULE) == 0x0E or rt.u8(WRAM_MSG_SUB) != 0:
        rt.dismiss_dialogue()
    ctx.sweep("ow2a_glade_idle", "", 12, fail_on_lag=False)
    p = ctx.check_lit_playable("ow2a_glade", expected_modules=(0x09, 0x0E))
    sprs = rt.list_active_sprites()
    farore = [s for s in sprs if s["type"] == 0x73]
    wayward_or_carp = [s for s in sprs if s["type"] == 0x30]
    oam = rt.read_oam_entries(only_visible=True)
    # Farore OAM uses CHR $86/$88/$8A/$8C/$A8/$AA/$AC on Page 1 (name_table=1, prop=$3B/$7B -> pal=5, prio=3)
    farore_chrs = {0x86, 0x88, 0x8A, 0x8C, 0xA8, 0xAA, 0xAC}
    farore_oam = [e for e in oam if e.page == 1 and e.tile in farore_chrs]
    vram_slot2_ok = any(_check_oam_tile_backing(rt, e, p["ppu"]["obj_tile_adr1"], p["ppu"]["obj_tile_adr2"]) for e in farore_oam) if farore_oam else False

    ctx.metrics.update({
        "area": f"0x{p['area']:02X}",
        "cur_spr_gfx": f"0x{p['cur_spr_gfx']:02X}",
        "sprites": sprs,
        "farore_oam": [e.to_dict() for e in farore_oam],
        "wayward_vram_state": f"0x{rt.u8(WRAM_WAYWARD_VRAM):02X}",
    })

    if wayward_or_carp:
        ctx.add_finding(
            "farore_replaced_by_carpenter", "error",
            f"Wayward/Carpenter sprite $30 active on Intro OW $2A alongside/instead of Farore: {wayward_or_carp}",
            location="area:0x2A", details={"sprites": sprs},
        )
    if not farore:
        ctx.add_finding(
            "farore_sprite_missing", "error",
            f"Farore ($73) NOT active on Intro OW $2A (active={[hex(s['type']) for s in sprs]}, cur_spr_gfx=0x{p['cur_spr_gfx']:02X})",
            location="area:0x2A", details={"sprites": sprs},
        )
    elif not farore_oam or not vram_slot2_ok:
        ctx.add_finding(
            "farore_oam_vram_garbled", "error",
            f"Farore ($73) active but missing valid Slot-2/3 Farore OAM/VRAM tiles (oam_count={len(farore_oam)}, vram_ok={vram_slot2_ok})",
            location="area:0x2A", details={"farore_oam": [e.to_dict() for e in farore_oam]},
        )

    ctx.capture("ow2a_farore", f"spr={[hex(s['type']) for s in sprs]} sg=0x{p['cur_spr_gfx']:02X}")
    return ctx.finalize(f"OW $2A farore={len(farore)} carp={len(wayward_or_carp)} oam_tiles={len(farore_oam)}")


# ---------------------------------------------------------------------------
# 4. kalyxo_docks_ow30
# ---------------------------------------------------------------------------
def run_kalyxo_docks_ow30(rt: LakeSnesRuntime, out_dir: Path | None, run_label: str) -> dict[str, Any]:
    ctx = ScenarioCtx("kalyxo_docks_ow30", rt, out_dir, run_label)
    rt.boot_to_playable()
    # Post-storm (Story2_Part0Storm == 0 via OOSPROG2=0x1D); exit 0x1B lands on OW $32 (oos168) or OW $30 (.yazeproj)
    rt.apply_writes([
        *DEFAULT_POST_INTRO_KALYXO,
        {"addr": WRAM_TIME_HOURS, "value": 12},
    ])
    p30 = rt.load_overworld(0x00FD)
    ctx.sweep("ow30_clear_idle", "", 20, fail_on_lag=False)
    p30 = ctx.check_lit_playable("ow30_clear", expected_modules=(0x09,))
    post_storm_ts = rt.u8(WRAM_TSQ)
    post_storm_cg9a = rt.u8(WRAM_CGADSUBQ)
    sheets_clear = list(rt.read_wram_block(WRAM_BG_OBJ_SHEETS, 8))
    bg_slots_3_6_clear = sheets_clear[3:7]
    bg_chr_nonzero_clear = any(w != 0 for w in rt.read_vram_words(p30["ppu"]["bg_tile_adr"][0], 256))
    ctx.capture("ow30_clear", f"area=0x{p30['area']:02X} bg=0x{p30['cur_bg_gfx']:02X} sg=0x{p30['cur_spr_gfx']:02X} ov=0x{p30['overlay']:02X}")

    # SH2-F5 check: with Story2_Part0Storm cleared (OOSPROG2 & $80 == 0), OW $30 must not retain rain $9F / TS / CGADSUB
    if p30["overlay"] == 0x9F or post_storm_ts != 0 or post_storm_cg9a != 0:
        ctx.add_finding(
            "docks_poststorm_overlay_and_cgadsub_leak", "error",
            f"SH2-F5: Post-storm OW $0x{p30['area']:02X} retained rain overlay/CGADSUB (ov=0x{p30['overlay']:02X}, TS_$1D=0x{post_storm_ts:02X}, CGADSUB_$9A=0x{post_storm_cg9a:02X})",
            location=f"area:0x{p30['area']:02X}",
        )

    # Walk East across wide Docks area ($30->$31 or $32 east) using natural walk + noclip clear of obstacles
    target_east_x = min(p30["x"] + 0x160, 0x05D0 if p30["area"] >= 0x32 else 0x03D0)
    _walk_noclip_to(rt, target_east_x, p30["y"], y_first=False, max_steps=160, settle_frames=16)
    p31 = ctx.check_lit_playable("ow31_east", expected_modules=(0x09,))
    sheets_31 = list(rt.read_wram_block(WRAM_BG_OBJ_SHEETS, 8))
    ctx.capture("ow31_east", f"area=0x{p31['area']:02X} x=0x{p31['x']:04X} sheets={[hex(x) for x in sheets_31]}")

    # Rain mode on Docks: GameState=0 + OOSPROG2=$90 Part 0 storm
    rt.apply_writes([
        *DEFAULT_PART0_STORM,
        {"addr": WRAM_TIME_HOURS, "value": 12},
    ])
    rt.load_overworld(0x00FD)
    ctx.sweep("ow30_rain_idle", "", 20, fail_on_lag=False)
    p30_rain = ctx.check_lit_playable("ow30_rain", expected_modules=(0x09,))
    sheets_rain = list(rt.read_wram_block(WRAM_BG_OBJ_SHEETS, 8))
    ctx.capture("ow30_rain", f"area=0x{p30_rain['area']:02X} ov=0x{p30_rain['overlay']:02X} cg=0x{p30_rain['ppu']['cgadsub']:02X}")

    ctx.metrics.update({
        "ow30_clear_area": f"0x{p30['area']:02X}",
        "ow30_clear_sheets": [hex(x) for x in sheets_clear],
        "ow30_clear_bg_gfx": f"0x{p30['cur_bg_gfx']:02X}",
        "ow30_clear_spr_gfx": f"0x{p30['cur_spr_gfx']:02X}",
        "poststorm_overlay": f"0x{p30['overlay']:02X}",
        "poststorm_ts_1d": f"0x{post_storm_ts:02X}",
        "poststorm_cgadsub_9a": f"0x{post_storm_cg9a:02X}",
        "ow31_area": f"0x{p31['area']:02X}",
        "ow31_sheets": [hex(x) for x in sheets_31],
        "ow30_rain_overlay": f"0x{p30_rain['overlay']:02X}",
        "ow30_rain_cgadsub": f"0x{p30_rain['ppu']['cgadsub']:02X}",
        "ow30_rain_sheets": [hex(x) for x in sheets_rain],
        "bg1h_minus_bg2h_rain": p30_rain["ppu"]["bg_hscroll"][0] - p30_rain["ppu"]["bg_hscroll"][1],
    })
    if not bg_chr_nonzero_clear:
        ctx.add_finding("ow30_bg_vram_blank", "error", "OW Docks BG tile VRAM is blank", location=f"area:0x{p30['area']:02X}")
    if any(x == 0 or x == 0xFF for x in bg_slots_3_6_clear):
        ctx.add_finding(
            "ow30_bg_slots_3_6_invalid", "error",
            f"OW Docks BG slots 3..6 invalid: {[hex(x) for x in bg_slots_3_6_clear]}",
            location=f"area:0x{p30['area']:02X}",
        )
    spr_slot_nonzero = [
        any(w != 0 for w in rt.read_vram_words(0x5000 + s * 0x400, 32))
        for s in range(4)
    ]
    ctx.metrics["spr_slot_vram_nonzero"] = spr_slot_nonzero
    if not any(spr_slot_nonzero):
        ctx.add_finding(
            "ow30_spr_slots_blank", "error",
            f"OW Docks sprite VRAM ($5000-$5FFF) completely blank under spr_gfx=0x{p30['cur_spr_gfx']:02X}",
            location=f"area:0x{p30['area']:02X}",
        )

    return ctx.finalize(f"Docks area=0x{p30['area']:02X}: bg=0x{p30['cur_bg_gfx']:02X} sg=0x{p30['cur_spr_gfx']:02X} ov=0x{p30['overlay']:02X} s0..7={[hex(x) for x in sheets_clear]}")


# ---------------------------------------------------------------------------
# 5. eon_abyss_sweep
# ---------------------------------------------------------------------------
def run_eon_abyss_sweep(rt: LakeSnesRuntime, out_dir: Path | None, run_label: str) -> dict[str, Any]:
    ctx = ScenarioCtx("eon_abyss_sweep", rt, out_dir, run_label)
    rt.boot_to_playable()
    abyss_setup = [
        {"addr": SRAM_GAME_STATE, "value": 0x02},
        {"addr": SRAM_OOSPROG2, "value": 0x1D},
        {"addr": SRAM_SAVED_WORLD, "value": 0x40},
        {"addr": WRAM_WORLDFLAG, "value": 0x01},
        {"addr": SRAM_PEARL, "value": 0x01},
        {"addr": SRAM_SWORD, "value": 0x01},
        {"addr": SRAM_SHIELD, "value": 0x01},
        {"addr": WRAM_TIME_HOURS, "value": 12},
    ]

    area_stats: dict[str, Any] = {}

    # Abyss $40 via room 0x0020
    rt.apply_writes(abyss_setup)
    rt.load_overworld(0x0020, 0x40)
    s40_idle = ctx.sweep("abyss_40_idle", "", 24, fail_on_lag=False)
    s40_walk = ctx.sweep("abyss_40_walk", "DOWN", 30, fail_on_lag=False)
    p40 = ctx.check_lit_playable("abyss_40", expected_modules=(0x09,))
    ctx.capture("abyss_40", f"mc={s40_walk['active_mc_avg']} vb={s40_walk['vblank_end_vpos_max']} lag={s40_walk['lag_frames']}")
    area_stats["0x40"] = {"idle": s40_idle, "walk": s40_walk, "area_landed": hex(p40["area"])}

    # Abyss $50 via south crossing from $40 at X=$0180 across Y=$0400 -> $0480
    _walk_noclip_to(rt, 0x0180, 0x0280, y_first=False, max_steps=160, settle_frames=8)
    p50 = _walk_noclip_to(rt, 0x0180, 0x0480, y_first=True, max_steps=160, settle_frames=20)
    if p50["area"] != 0x50:
        area_stats["0x50"] = {"area_landed": hex(p50["area"]), "from_area": "0x40"}
        ctx.add_finding("abyss_50_unreachable", "error", f"Could not cross south $40->$50 (landed 0x{p50['area']:02X})", location="area:0x50")
    else:
        s50_idle = ctx.sweep("abyss_50_idle", "", 24, fail_on_lag=False)
        s50_walk = ctx.sweep("abyss_50_walk", "DOWN", 24, fail_on_lag=False)
        ctx.check_lit_playable("abyss_50", expected_modules=(0x09,))
        ctx.capture("abyss_50", f"mc={s50_walk['active_mc_avg']} vb={s50_walk['vblank_end_vpos_max']} lag={s50_walk['lag_frames']}")
        area_stats["0x50"] = {"idle": s50_idle, "walk": s50_walk, "area_landed": "0x50"}

    # Abyss $63 via room 0x00C9 + step south off Windmill door
    rt.apply_writes(abyss_setup)
    p63 = rt.load_overworld(0x00C9, 0x63)
    rt.step(16, "DOWN")
    s63_idle = ctx.sweep("abyss_63_idle", "", 24, fail_on_lag=False)
    s63_scroll = ctx.sweep("abyss_63_walk", "LEFT", 24, fail_on_lag=False)
    ctx.check_lit_playable("abyss_63", expected_modules=(0x09,))
    ctx.capture("abyss_63", f"mc={s63_scroll['active_mc_avg']} vb={s63_scroll['vblank_end_vpos_max']} lag={s63_scroll['lag_frames']}")
    area_stats["0x63"] = {
        "idle": s63_idle,
        "walk": s63_scroll,
        "sprites": rt.list_active_sprites(),
        "area_landed": hex(p63["area"]),
    }

    # Walk west across $63 -> north into Abyss $5B (Eon Scrub $14 at world ($0670, $0650))
    _walk_noclip_to(rt, 0x0680, 0x0890, y_first=True, max_steps=200, settle_frames=8)
    p5b = _walk_noclip_to(rt, 0x0680, 0x0670, y_first=True, max_steps=200, settle_frames=20)
    if p5b["area"] != 0x5B:
        ctx.add_finding("abyss_5b_unreachable", "error", f"Could not scroll north from Abyss $63 to Abyss $5B (landed 0x{p5b['area']:02X})", location="area:0x5B")
        ctx.capture("abyss_5b_missing", f"Scroll $63->$5B landed 0x{p5b['area']:02X}")
    else:
        s5b_idle = ctx.sweep("abyss_5b_scrub_idle", "", 24, fail_on_lag=False)
        s5b_walk = ctx.sweep("abyss_5b_scrub_walk", "RIGHT", 24, fail_on_lag=False)
        ctx.check_lit_playable("abyss_5b", expected_modules=(0x09,))
        spr_5b = rt.list_active_sprites()
        scrubs = [s for s in spr_5b if s["type"] == 0x14]
        if not scrubs:
            ctx.add_finding(
                "abyss_5b_eon_scrub_missing", "error",
                f"Eon Scrub ($14) not active near ($0670,$0650) on Abyss $5B (sprites={[hex(s['type']) for s in spr_5b]})",
                location="area:0x5B",
            )
        ctx.capture("abyss_5b_scrub", f"scrub={len(scrubs)} mc={s5b_walk['active_mc_avg']} lag={s5b_walk['lag_frames']}")
        area_stats["0x5B"] = {"idle": s5b_idle, "walk": s5b_walk, "sprites": spr_5b, "scrubs": len(scrubs)}

    ctx.metrics["areas"] = area_stats
    return ctx.finalize(f"Eon Abyss ($40/$50/$5B/$63) [timing_status={TIMING_STATUS_UNCONFIRMED}]")


# ---------------------------------------------------------------------------
# 6. wayward_day_night
# ---------------------------------------------------------------------------
def run_wayward_day_night(rt: LakeSnesRuntime, out_dir: Path | None, run_label: str) -> dict[str, Any]:
    ctx = ScenarioCtx("wayward_day_night", rt, out_dir, run_label)
    rt.boot_to_playable()
    base = [
        *DEFAULT_POST_INTRO_KALYXO,
        {"addr": SRAM_SIDE_QUEST2, "value": 0x01},  # RanchGirl cured -> Milk Cart & normal Wayward schedules
    ]

    # Day (12:00) at the east-road stand: enter OW $23 at 09:00, walk to the stand, advance clock -> 12:00 so MilkCart resyncs in place
    rt.apply_writes([*base, {"addr": WRAM_TIME_HOURS, "value": 9}])
    rt.load_overworld(0x00FE, 0x23)
    _walk_to_wayward_stand(rt, 0x0AD8)
    rt.w8(WRAM_TIME_HOURS, 12)
    rt.step(20)
    s_day = ctx.sweep("ow23_day_walk", "LEFT", 30, fail_on_lag=False)
    p_day = ctx.check_lit_playable("ow23_day", expected_modules=(0x09,))
    day_sprites = rt.list_active_sprites()
    day_slot1_ok = any(w != 0 for w in rt.read_vram_words(0x5400, 64))
    ctx.capture("ow23_day", f"hr={rt.u8(WRAM_TIME_HOURS)} sg=0x{p_day['cur_spr_gfx']:02X} mc={s_day['active_mc_avg']}")

    # Night (21:00) near 0x00FE where Anju/Granny spawn
    rt.apply_writes([*base, {"addr": WRAM_TIME_HOURS, "value": 21}])
    rt.load_overworld(0x00FE, 0x23)
    s_night = ctx.sweep("ow23_night_walk", "LEFT", 30, fail_on_lag=False)
    p_night = ctx.check_lit_playable("ow23_night", expected_modules=(0x09,))
    night_slot1_ok = any(w != 0 for w in rt.read_vram_words(0x5400, 64))
    ctx.capture("ow23_night", f"hr={rt.u8(WRAM_TIME_HOURS)} sg=0x{p_night['cur_spr_gfx']:02X} mc={s_night['active_mc_avg']}")

    ctx.metrics.update({
        "day_sprites": day_sprites,
        "night_sprites": rt.list_active_sprites(),
        "day_slot1_nonzero": day_slot1_ok,
        "night_slot1_nonzero": night_slot1_ok,
        "day_cgram_row4": rt.read_cgram_words()[128 + 64:128 + 80],
    })
    if not day_slot1_ok or not night_slot1_ok:
        ctx.add_finding("wayward_slot1_blank", "error", f"Slot 1 ($5400) blank (day={day_slot1_ok}, night={night_slot1_ok})", location="area:0x23")
    return ctx.finalize(f"OW $23 Day/Night Slot1 ok={day_slot1_ok and night_slot1_ok}, lag_day={s_day['lag_frames']} lag_night={s_night['lag_frames']}")


# ---------------------------------------------------------------------------
# 7. wayward_horse_shadow_perf (#43)
# ---------------------------------------------------------------------------
def run_wayward_horse_shadow_perf(rt: LakeSnesRuntime, out_dir: Path | None, run_label: str) -> dict[str, Any]:
    ctx = ScenarioCtx("wayward_horse_shadow_perf", rt, out_dir, run_label)
    rt.boot_to_playable()
    rt.apply_writes([
        *DEFAULT_POST_INTRO_KALYXO,
        {"addr": SRAM_SIDE_QUEST2, "value": 0x01},  # RanchGirl cured -> Milk Cart spawns on OW $23 h=10..16
        {"addr": SRAM_FLUTE, "value": 0x02},
        {"addr": WRAM_TIME_HOURS, "value": 12},
    ])
    rt.load_overworld(0x00FE, 0x23)
    # 12:00: Milk Cart + MalonMarket spawn natively. Walking to the east-road milk stand ($0930, $0AD8) leaves
    # them off-camera; the 16-frame rescan brings them back. (From 09:00 the pack-2 villagers would stay live at
    # the stand and the pack guard would keep the cart out until they leave the screen.)
    _walk_to_wayward_stand(rt, 0x0AD8)
    rt.step(20)
    s_cart = ctx.sweep("milk_cart_foot", "", 30, fail_on_lag=False)
    p_cart = ctx.check_lit_playable("milk_cart_foot", expected_modules=(0x09,))
    vram_46c0 = rt.read_vram_words(0x46C0, 32)  # CHR $6C/$6D
    vram_47c0 = rt.read_vram_words(0x47C0, 32)  # CHR $7C/$7D
    oam_cart = rt.read_oam_entries(only_visible=True)
    sprites_cart = rt.list_active_sprites()
    cam_x = rt.u16(0x00E2)
    cam_y = rt.u16(0x00E8)

    def _s16(val: int) -> int:
        val &= 0xFFFF
        return val - 0x10000 if val >= 0x8000 else val

    wayward_boxes = [
        (_s16(s["x"] - cam_x), _s16(s["y"] - cam_y))
        for s in sprites_cart if s["type"] == 0x30
    ]
    cart_shadows = [
        e for e in oam_cart
        if e.page == 0 and e.tile in (0x6C, 0x6D)
        and any(abs(e.x - sx) <= 28 and 0 <= (e.y - sy) <= 24 for sx, sy in wayward_boxes)
    ]
    milk_carts = [s for s in sprites_cart if s["type"] == 0x30 and s["subtype"] == 0x00]

    # Check if any Wayward $30 sprite shadow emits 16x16 OAM referencing $6C while bottom tiles $47C0 ($7C/$7D) are blank
    oversized_shadow = [e for e in cart_shadows if e.large and not any(v != 0 for v in vram_47c0)]
    shadow_xs = sorted(e.x for e in cart_shadows)
    ctx.capture("wayward_milk_cart", f"cart={len(milk_carts)} sh={len(cart_shadows)} mc={s_cart['active_mc_avg']} lag={s_cart['lag_frames']}")

    # Mount Epona (CurrentMask = $09) and sweep in OW $23
    rt.w8(WRAM_MASK, 0x09)
    s_ridden = ctx.sweep("epona_ridden_ow23", "LEFT", 35, fail_on_lag=False)
    p_ridden = ctx.check_lit_playable("epona_ridden", expected_modules=(0x09,))
    oam_ridden = rt.read_oam_entries(only_visible=True)
    ridden_shadows = [e for e in oam_ridden if e.page == 0 and e.tile in (0x6C, 0x6D)]
    ctx.capture("wayward_epona_ridden", f"mask=0x{p_ridden['mask']:02X} sh={len(ridden_shadows)} mc={s_ridden['active_mc_avg']}")

    # Park/dismount Epona
    rt.tap("R", 4, 16)
    if rt.u8(WRAM_MASK) == 0x09:
        rt.w8(WRAM_MASK, 0x00)
    s_parked = ctx.sweep("epona_parked_ow23", "", 24, fail_on_lag=False)
    ctx.check_lit_playable("epona_parked", expected_modules=(0x09,))
    ctx.capture("wayward_epona_parked", f"mask=0x{rt.u8(WRAM_MASK):02X} spr={[hex(s['type']) for s in rt.list_active_sprites()[:5]]}")

    v46_nonzero = any(w != 0 for w in vram_46c0)
    v47_nonzero = any(w != 0 for w in vram_47c0)
    ctx.metrics.update({
        "vram_46c0_nonzero": v46_nonzero,
        "vram_47c0_nonzero": v47_nonzero,
        "milk_cart_shadows": [e.to_dict() for e in cart_shadows],
        "ridden_shadows": [e.to_dict() for e in ridden_shadows],
        "milk_cart_sprites": milk_carts,
    })

    if not milk_carts:
        ctx.add_finding("milk_cart_missing", "error", f"Milk Cart ($30 sub=0) did not spawn at OW $23 Plaza (active={[hex(s['type']) for s in sprites_cart]})", location="area:0x23")
    if not v46_nonzero:
        ctx.add_finding("shadow_46c0_blank", "error", "VRAM $46C0..$46DF (CHR $6C/$6D shadow tile) is blank/corrupted in OW $23", location="vram:0x46C0")
    if oversized_shadow:
        ctx.add_finding(
            "milk_cart_shadow_16x16_blank_lower_half", "error",
            f"Shadow OAM uses 16x16 CHR $6C ({len(oversized_shadow)} entries) while lower-half VRAM $47C0 (CHR $7C/$7D) is 0x0000",
            location="area:0x23",
            details={"shadow_oam": [e.to_dict() for e in oversized_shadow], "shadow_xs": shadow_xs},
        )

    return ctx.finalize(f"OW $23 Cart={len(milk_carts)} shadow ($46C0_ok={v46_nonzero}, $47C0_ok={v47_nonzero}), lag_cart={s_cart['lag_frames']}, lag_epona={s_ridden['lag_frames']}")


# ---------------------------------------------------------------------------
# 8. ranch_epona_and_ow11
# ---------------------------------------------------------------------------
def run_ranch_epona_and_ow11(rt: LakeSnesRuntime, out_dir: Path | None, run_label: str) -> dict[str, Any]:
    ctx = ScenarioCtx("ranch_epona_and_ow11", rt, out_dir, run_label)
    rt.boot_to_playable()
    rt.apply_writes([
        *DEFAULT_POST_INTRO_KALYXO,
        {"addr": SRAM_SIDE_QUEST2, "value": 0x01},
        {"addr": SRAM_BOW, "value": 0x02},
        {"addr": SRAM_ARROWS, "value": 30},
        {"addr": SRAM_FLUTE, "value": 0x02},
        {"addr": WRAM_TIME_HOURS, "value": 12},
    ])

    # OW $00 Toto Ranch: step clear of north door, mount Epona & use bow while riding
    rt.load_overworld(0x0003, 0x00)
    rt.step(18, "DOWN")
    rt.w8(WRAM_MASK, 0x09)
    ctx.sweep("ow00_mount_idle", "", 10, fail_on_lag=False)
    rt.tap("Y", 4, 8)  # fire bow while mounted
    s_ranch = ctx.sweep("ow00_epona_ride_bow", "RIGHT", 30, fail_on_lag=False)
    p00 = ctx.check_lit_playable("ow00_epona", expected_modules=(0x09,))
    ctx.capture("ow00_ranch_epona_bow", f"mask=0x{p00['mask']:02X} mc={s_ranch['active_mc_avg']} lag={s_ranch['lag_frames']}")
    if p00["mask"] != 0x09:
        ctx.add_finding("ow00_epona_dismounted_unexpectedly", "warning", f"Expected CurrentMask=0x09 on OW $00, got 0x{p00['mask']:02X}", location="area:0x00")

    # OW $11 Ranch Path -> walk on foot to west bridge/pass ($0238, $0540), then ride Epona west into OW $10
    rt.w8(WRAM_MASK, 0x00)
    rt.load_overworld(0x0008, 0x11)
    rt.step(12, "DOWN")
    _walk_noclip_to(rt, 0x0238, 0x0540, y_first=True, max_steps=200, settle_frames=8)
    rt.w8(WRAM_MASK, 0x09)
    s_ow11 = ctx.sweep("ow11_west_approach", "LEFT", 16, fail_on_lag=False)
    ctx.check_lit_playable("ow11_approach", expected_modules=(0x09,))
    ctx.capture("ow11_west_approach", f"x=0x{rt.u16(WRAM_LINK_X):04X} y=0x{rt.u16(WRAM_LINK_Y):04X} area=0x{rt.u8(WRAM_AREA):02X}")

    rt.w8(WRAM_MASK, 0x00)
    crossed = _walk_noclip_to(rt, 0x01D8, 0x0540, y_first=False, max_steps=120, settle_frames=16)
    rt.w8(WRAM_MASK, 0x09)
    rt.step(6)
    crossed = rt.probe()
    ctx.metrics.update({
        "ow00_mask": f"0x{p00['mask']:02X}",
        "ow11_crossed_to_ow10": crossed["area"] == 0x10,
        "ow11_final_area": f"0x{crossed['area']:02X}",
    })
    ctx.capture("ow11_crossed", f"area=0x{crossed['area']:02X} x=0x{crossed['x']:04X}")
    if crossed["area"] != 0x10:
        ctx.add_finding("ow11_west_crossing_stalled", "error", f"Did not cross OW $11 -> OW $10 (final area=0x{crossed['area']:02X})", location="area:0x11")

    return ctx.finalize(f"Ranch $00 + OW $11 crossing ok={ctx.metrics['ow11_crossed_to_ow10']}, lag00={s_ranch['lag_frames']}")


# ---------------------------------------------------------------------------
# 9. potion_shop_rm0109
# ---------------------------------------------------------------------------
def _read_room_hdr0_from_rom(rom: bytes, room_id: int) -> tuple[int, int]:
    """Resolve expanded room header PC offset via $22:8000 (PC 0x110000) pointer table."""
    ptr_off = 0x110000 + room_id * 2
    snes_lo = rom[ptr_off] | (rom[ptr_off + 1] << 8)
    hdr_pc = ((0x22 & 0x7F) * 0x8000) + (snes_lo - 0x8000)
    return hdr_pc, rom[hdr_pc]


def run_potion_shop_rm0109(rt: LakeSnesRuntime, out_dir: Path | None, run_label: str) -> dict[str, Any]:
    ctx = ScenarioCtx("potion_shop_rm0109", rt, out_dir, run_label)
    rt.boot_to_playable()
    rt.apply_writes(DEFAULT_POST_INTRO_KALYXO)
    rt.enter_entrance(0x4C, 0x0109)
    ctx.sweep("rm0109_settle", "", 20, fail_on_lag=False)
    p = ctx.check_lit_playable("rm0109", expected_modules=(0x07,))
    hdr_pc, rom_hdr0 = _read_room_hdr0_from_rom(rt.rom_bytes, 0x0109)
    rom_is_dark = rom_hdr0 & 0x01
    darklamp = rt.u8(WRAM_DARKLAMP)
    lit_torches = rt.u8(WRAM_LIGHT_TORCHES)
    shot = ctx.capture("rm0109_potion_shop", f"hdr0=0x{rom_hdr0:02X} dl={darklamp} luma={p['pixels']['mean_luma']}")

    ctx.metrics.update({
        "room": f"0x{p['room']:04X}",
        "rom_hdr_pc": f"0x{hdr_pc:06X}",
        "rom_hdr_byte0": f"0x{rom_hdr0:02X}",
        "is_dark": rom_is_dark,
        "wram_darklamp": darklamp,
        "wram_light_torches": lit_torches,
        "pixels": shot["pixels"],
    })
    if rom_is_dark != 0 or darklamp != 0:
        ctx.add_finding(
            "rm0109_is_dark_flag_set", "error",
            f"Potion Shop Rm $0109 has dark bit set (ROM 0x{hdr_pc:06X} hdr0=0x{rom_hdr0:02X}, WRAM DARKLAMP={darklamp}; expected 0x00)",
            location="room:0x0109",
        )
    if shot["pixels"]["mean_luma"] < 12.0 or shot["pixels"]["non_black_ratio"] < 0.25:
        ctx.add_finding(
            "rm0109_dark_render", "critical",
            f"Potion Shop Rm $0109 rendered pitch-dark (mean_luma={shot['pixels']['mean_luma']}, non_black_ratio={shot['pixels']['non_black_ratio']})",
            location="room:0x0109", details=shot["pixels"],
        )
    return ctx.finalize(f"Rm $0109 rom_hdr0=0x{rom_hdr0:02X} darklamp={darklamp} luma={shot['pixels']['mean_luma']}")


# ---------------------------------------------------------------------------
# 10. wayward_talk_dialogue_nmi (#49)
# ---------------------------------------------------------------------------
def run_wayward_talk_dialogue_nmi(rt: LakeSnesRuntime, out_dir: Path | None, run_label: str) -> dict[str, Any]:
    ctx = ScenarioCtx("wayward_talk_dialogue_nmi", rt, out_dir, run_label)
    rt.boot_to_playable()
    rt.apply_writes([
        *DEFAULT_POST_INTRO_KALYXO,
        {"addr": SRAM_SIDE_QUEST2, "value": 0x01},
        {"addr": WRAM_TIME_HOURS, "value": 9},
    ])
    rt.load_overworld(0x00FE, 0x23)
    # Walk cleanly to the east-road stand and advance clock -> 12:00 so MalonMarket/MilkCart spawn beside Link
    _walk_to_wayward_stand(rt, 0x0AD4)
    rt.w8(WRAM_TIME_HOURS, 12)
    rt.step(20)
    sprs = rt.list_active_sprites()
    targets = [s for s in sprs if s["type"] == 0x30]
    if targets:
        # Prefer stationary Milk Cart ($00) or MalonMarket ($01) so Link talks reliably
        stationary = [s for s in targets if s["subtype"] in (0, 1)]
        npc = stationary[0] if stationary else targets[0]
        _walk_noclip_to(rt, npc["x"], npc["y"] + 20, y_first=False, max_steps=40, settle_frames=4)
        rt.step(6, "UP")

    yield_before = rt.u16(WRAM_NMI_YIELD_CNT)
    anim_yield_before = rt.u16(WRAM_NMI_ANIM_YIELD)

    # Talk with A to open authentic dialogue ($17=$02 BG3 text transfer), and arm pending Slot-1 upload ($80)
    rt.tap("A", 4, 10)
    if rt.u8(WRAM_MODULE) != 0x0E and rt.u8(WRAM_MSG_SUB) == 0:
        # Fallback if NPC dialogue didn't open on first tap: step slightly closer facing UP and tap A again
        rt.step(4, "UP")
        rt.tap("A", 4, 10)
    rt.w8(WRAM_WAYWARD_VRAM, 0x80)
    burst_stats = ctx.sweep("dialogue_m17_02_burst", "", 8, fail_on_lag=False)
    yield_mask = rt.u8(WRAM_VBLANK_YIELD_MASK)
    budget_rem = _s16(rt.u16(WRAM_VBLANK_BUDGET_REM))
    mandatory_bytes = rt.u16(WRAM_VBLANK_MANDATORY)
    spent_bytes = rt.u16(WRAM_VBLANK_FRAME_SPENT)
    yield_after = rt.u16(WRAM_NMI_YIELD_CNT)
    anim_yield_after = rt.u16(WRAM_NMI_ANIM_YIELD)
    ctx.capture("wayward_talk_dialogue", f"mod=0x{rt.u8(WRAM_MODULE):02X} spent={spent_bytes} mand={mandatory_bytes} yld={yield_after - yield_before}")

    rt.dismiss_dialogue()
    ctx.check_lit_playable("wayward_after_talk", expected_modules=(0x09, 0x0E))

    ctx.metrics.update({
        "wayward_sprites": targets,
        "yield_delta": yield_after - yield_before,
        "anim_yield_delta": anim_yield_after - anim_yield_before,
        "last_yield_mask": f"0x{yield_mask:02X}",
        "last_budget_rem": budget_rem,
        "last_mandatory_bytes": mandatory_bytes,
        "last_frame_spent_bytes": spent_bytes,
        "burst_stats": burst_stats,
    })

    if spent_bytes > max(3072, mandatory_bytes):
        ctx.add_finding(
            "nmi_arbiter_budget_overflow", "error",
            f"Optional NMI DMA added past mandatory floor during dialogue burst (spent={spent_bytes}, mandatory={mandatory_bytes}, rem={budget_rem})",
            location="area:0x23", details=ctx.metrics,
        )
    if not targets:
        ctx.add_finding("wayward_talk_no_npc", "error", "No Wayward $30 villager spawned near Plaza", location="area:0x23")
    if (yield_after - yield_before) == 0 and mandatory_bytes >= 3072:
        ctx.add_finding(
            "nmi_arbiter_failed_to_yield_slot1", "error",
            "Slot 1 uploader did not yield under $17=$02 VBlank contention",
            location="area:0x23", details=ctx.metrics,
        )

    return ctx.finalize(f"OW $23 dialogue NMI: spent={spent_bytes}/{mandatory_bytes}B yield_delta={yield_after - yield_before} [timing={TIMING_STATUS_UNCONFIRMED}]")


# ---------------------------------------------------------------------------
# 11. vasu_ring_shop_rm0102 (#49, #51, #55)
# ---------------------------------------------------------------------------
def _inspect_entrance_door_map(rom: bytes, ent_id: int) -> dict[str, Any]:
    """Read ROM EntranceData.room ($0F:8000 if expanded else $02:C813) and OW Door Screens ($1B:B96F)."""
    expanded_rooms = rom[0x01599F:0x0159A6] == b"\x22\x08\xf0\x0f\xbd\x00\x80"
    room_base = 0x078000 if expanded_rooms else 0x014813
    room = rom[room_base + ent_id * 2] | (rom[room_base + ent_id * 2 + 1] << 8)
    door_areas: list[str] = []
    for i in range(0x81):
        tile = rom[0xDB96F + 0x81 * 2 + i * 2] | (rom[0xDB96F + 0x81 * 2 + i * 2 + 1] << 8)
        if tile != 0xFFFF and rom[0xDB96F + 0x81 * 4 + i] == ent_id:
            area = rom[0xDB96F + i * 2] | (rom[0xDB96F + i * 2 + 1] << 8)
            door_areas.append(f"0x{area:02X}")
    return {"entrance": f"0x{ent_id:02X}", "room": f"0x{room:04X}", "door_areas": door_areas}


def run_vasu_ring_shop_rm0102(rt: LakeSnesRuntime, out_dir: Path | None, run_label: str) -> dict[str, Any]:
    ctx = ScenarioCtx("vasu_ring_shop_rm0102", rt, out_dir, run_label)
    rt.boot_to_playable()

    # Room $0102 is a shared two-half interior:
    #   - SE half (X >= $0500, Ent $7C): Vasu Ring Shop ($D7 sub 0 Vasu + sub 1 Error)
    #   - SW half (X <  $0500, Ent $40): Sick Boy / Bug Net Kid ($1F -> Pegasus Shoes)
    # Part A: SE half (Ent $7C) on Eon Abyss + cached OW $63 door return (no Exit #55 hijack to $23)
    rt.apply_writes([
        *DEFAULT_POST_INTRO_KALYXO,
        {"addr": SRAM_SAVED_WORLD, "value": 0x40},
        {"addr": WRAM_WORLDFLAG, "value": 0x01},
    ])
    # Load OW $63 (Village of Yesterwind) via Windmill exit and step UP back into the doorway
    # so Overworld_CacheEntrance populates a real native OW $63 return cache ($7EC140-$7EC171).
    rt.load_overworld(0x00C9, 0x63)
    rt.step(30, ("UP",))
    rt._until(lambda: rt.u8(0x7E0010) == 0x07 and rt.u8(0x7E0011) == 0, 300, 2)
    ow63_cache_area = rt.u16(0x7EC140)

    rt.enter_entrance(0x7C, 0x0102)
    ctx.sweep("rm0102_ent7c_settle", "", 20, fail_on_lag=False)
    p = ctx.check_lit_playable("rm0102_ent7c", expected_modules=(0x07,))
    ent7c_link_x = rt.u16(0x7E0022)
    sprs = rt.list_active_sprites()
    vasu_main = [s for s in sprs if s["type"] == 0xD7 and s["subtype"] == 0]
    error_npc = [s for s in sprs if s["type"] == 0xD7 and s["subtype"] == 1]
    oam = rt.read_oam_entries(only_visible=True)
    # Vasu ($D7 sub=0) uses CHR $20/$00 page 1 (Slot 0 $C4); Error ($D7 sub=1) uses CHR $80 page 1 (Slot 2 $B5)
    vasu_oam = [e for e in oam if e.page == 1 and e.tile in (0x00, 0x20)]
    error_oam = [e for e in oam if e.page == 1 and e.tile == 0x80]
    vasu_vram_ok = any(_check_oam_tile_backing(rt, e, p["ppu"]["obj_tile_adr1"], p["ppu"]["obj_tile_adr2"]) for e in vasu_oam) if vasu_oam else False
    error_vram_ok = any(_check_oam_tile_backing(rt, e, p["ppu"]["obj_tile_adr1"], p["ppu"]["obj_tile_adr2"]) for e in error_oam) if error_oam else False
    sheets = [hex(x) for x in rt.read_wram_block(WRAM_BG_OBJ_SHEETS, 8)]
    ctx.capture("rm0102_vasu_abyss_ent7c", f"ss=0x{p['cur_spr_gfx']:02X} v={len(vasu_main)} e={len(error_npc)}")

    # Walk south out of Vasu SE half -> must return to cached OW $63 (not hijacked by Exit #55 to $23!)
    rt.step(60, ("DOWN",))
    rt._until(lambda: rt.u8(0x7E0010) == 0x09 and rt.u8(0x7E0011) == 0, 300, 2)
    rt.step(10)
    ent7c_exit_area = rt.u8(WRAM_AREA)
    ent7c_exit_world = rt.u8(WRAM_WORLDFLAG)

    # Part B: SW half (Ent $40, Sick Boy / Bug Net Kid) on Light World + cached OW $23 return
    ent40_info = _inspect_entrance_door_map(rt.rom_bytes, 0x40)
    ent7c_info = _inspect_entrance_door_map(rt.rom_bytes, 0x7C)
    rt.apply_writes(DEFAULT_POST_INTRO_KALYXO)
    rt.load_overworld(0x00FE, 0x23)
    rt.step(30, ("UP",))
    rt._until(lambda: rt.u8(0x7E0010) == 0x07 and rt.u8(0x7E0011) == 0, 300, 2)
    ow23_cache_area = rt.u16(0x7EC140)

    rt.enter_entrance(0x40, 0x0102)
    ctx.sweep("rm0102_ent40_settle", "", 20, fail_on_lag=False)
    p40 = ctx.check_lit_playable("rm0102_ent40", expected_modules=(0x07,))
    ent40_link_x = rt.u16(0x7E0022)
    sprs40 = rt.list_active_sprites()
    sick_boy = [s for s in sprs40 if s["type"] == 0x1F]
    ctx.capture("rm0102_sickboy_lw_ent40", f"x=0x{ent40_link_x:04X} sb={len(sick_boy)}")

    rt.step(60, ("DOWN",))
    rt._until(lambda: rt.u8(0x7E0010) == 0x09 and rt.u8(0x7E0011) == 0, 300, 2)
    rt.step(10)
    ent40_exit_area = rt.u8(WRAM_AREA)
    ent40_exit_world = rt.u8(WRAM_WORLDFLAG)

    ctx.metrics.update({
        "room": f"0x{p['room']:04X}",
        "cur_spr_gfx": f"0x{p['cur_spr_gfx']:02X}",
        "sprites": sprs,
        "vasu_main": vasu_main,
        "error_npc": error_npc,
        "sick_boy": sick_boy,
        "bg_obj_sheets": sheets,
        "vasu_oam": [e.to_dict() for e in vasu_oam],
        "error_oam": [e.to_dict() for e in error_oam],
        "vasu_vram_ok": vasu_vram_ok,
        "error_vram_ok": error_vram_ok,
        "ent7c_rom": ent7c_info,
        "ent40_rom": ent40_info,
        "ent7c_link_x": f"0x{ent7c_link_x:04X}",
        "ent40_link_x": f"0x{ent40_link_x:04X}",
        "ow63_cache_area": f"0x{ow63_cache_area:04X}",
        "ent7c_exit_area": f"0x{ent7c_exit_area:02X}",
        "ent7c_exit_world": ent7c_exit_world,
        "ow23_cache_area": f"0x{ow23_cache_area:04X}",
        "ent40_exit_area": f"0x{ent40_exit_area:02X}",
        "ent40_exit_world": ent40_exit_world,
    })
    if ent7c_link_x < 0x0500:
        ctx.add_finding(
            "ent7c_wrong_half_rm0102", "error",
            f"Ent $7C (Vasu) landed in SW half (x=0x{ent7c_link_x:04X} < 0x0500) instead of SE half",
            location="entrance:0x7C",
        )
    if ent40_link_x >= 0x0500:
        ctx.add_finding(
            "ent40_wrong_half_rm0102", "error",
            f"Ent $40 (Sick Boy) landed in SE half (x=0x{ent40_link_x:04X} >= 0x0500) instead of SW half",
            location="entrance:0x40",
        )
    if not vasu_main or not error_npc:
        ctx.add_finding(
            "vasu_or_error_d7_missing", "error",
            f"Expected Vasu ($D7 sub=0) and Error ($D7 sub=1) in Rm $0102 via Ent $7C, active={[(hex(s['type']), s['subtype']) for s in sprs]}",
            location="room:0x0102",
        )
    elif not vasu_vram_ok or not error_vram_ok:
        ctx.add_finding(
            "vasu_or_error_oam_vram_blank", "error",
            f"Vasu/Error OAM VRAM check failed (vasu_ok={vasu_vram_ok}, error_ok={error_vram_ok}, sg=0x{p['cur_spr_gfx']:02X})",
            location="room:0x0102",
        )
    if not sick_boy:
        ctx.add_finding(
            "sick_boy_1f_missing", "error",
            f"Expected Bug Net Kid ($1F) in Rm $0102 SW half via Ent $40, active={[(hex(s['type']), s['subtype']) for s in sprs40]}",
            location="room:0x0102",
        )
    if ow63_cache_area != 0x0063 or ent7c_exit_area != 0x63 or ent7c_exit_world != 1:
        ctx.add_finding(
            "rm0102_ent7c_exit_crossworld_leak", "error",
            f"Exiting Rm $0102 SE half (Ent $7C) from cached OW 0x{ow63_cache_area:04X} warped to OW 0x{ent7c_exit_area:02X} (world={ent7c_exit_world}) instead of OW $63 (world=1)",
            location="room:0x0102",
        )
    if ow23_cache_area != 0x0023 or ent40_exit_area != 0x23 or ent40_exit_world != 0:
        ctx.add_finding(
            "rm0102_ent40_exit_crossworld_leak", "error",
            f"Exiting Rm $0102 SW half (Ent $40) from cached OW 0x{ow23_cache_area:04X} warped to OW 0x{ent40_exit_area:02X} (world={ent40_exit_world}) instead of OW $23 (world=0)",
            location="room:0x0102",
        )

    return ctx.finalize(
        f"Rm $0102 SE(Ent $7C x=0x{ent7c_link_x:04X}->OW 0x{ent7c_exit_area:02X} V={len(vasu_main)} E={len(error_npc)}) "
        f"SW(Ent $40 x=0x{ent40_link_x:04X}->OW 0x{ent40_exit_area:02X} SB={len(sick_boy)})"
    )


# ---------------------------------------------------------------------------
# 12. savemenu_vblank (#78)
# ---------------------------------------------------------------------------
def run_savemenu_vblank(rt: LakeSnesRuntime, out_dir: Path | None, run_label: str) -> dict[str, Any]:
    ctx = ScenarioCtx("savemenu_vblank", rt, out_dir, run_label)
    rt.boot_to_playable()
    rt.apply_writes(DEFAULT_POST_INTRO_KALYXO)
    rt.load_overworld(0x00FE, 0x23)
    ow_state = rt.save_state()

    def _run_case(name: str, *, force_dirty: bool) -> dict[str, int]:
        rt.step(2, "SELECT")
        rt.step(1)
        max_fb = 0
        max_vb = 0
        max_dma = 0
        for _ in range(31):
            if force_dirty:
                rt.w8(0x7E0015, 1)
                rt.w8(0x7E0016, 1)
            st = rt.step(1)[0]
            max_fb = max(max_fb, int(st.midframe_forced_blank_lines))
            max_vb = max(max_vb, int(st.vblank_end_vpos))
            max_dma = max(max_dma, int(st.nmi_dma_bytes))
        ctx.capture(f"savemenu_{name}", f"fb={max_fb} vb={max_vb} dma={max_dma}")
        if max_fb > 0 or max_vb > 253 or max_dma > 3450:
            ctx.add_finding(
                f"savemenu_{name}_vblank_overrun",
                "critical" if max_fb > 0 else "error",
                f"SaveMenu ({name}) exceeded VBlank budget: fb={max_fb}, vb={max_vb} (<=253), dma={max_dma} (<=3450)",
                location="module:0x0E/0x0B",
                details={"max_fb": max_fb, "max_vb": max_vb, "max_dma": max_dma, "timing_status": TIMING_STATUS_UNCONFIRMED},
            )
        rt.step(12)
        rt.tap("A", 4, 16)
        rt._until(lambda: rt.u8(WRAM_MODULE) == 0x09 and rt.u8(WRAM_SUB) == 0x00, 120, 4)
        mod, sub, skip_oam = rt.u8(WRAM_MODULE), rt.u8(WRAM_SUB), rt.u8(0x7E0710)
        if mod != 0x09 or sub != 0x00 or skip_oam != 0:
            ctx.add_finding(
                f"savemenu_{name}_continue_failed",
                "error",
                f"SaveMenu ({name}) Continue failed to restore OW cleanly: mod=0x{mod:02X} sub=0x{sub:02X} $0710={skip_oam}",
                location="module:0x0E/0x0B",
            )
        return {"max_fb": max_fb, "max_vb": max_vb, "max_dma": max_dma}

    plain = _run_case("plain", force_dirty=False)
    savestate_guard.require_matching_savestate_bytes(ow_state, rom_sha256=rt.rom_sha256)
    rt.load_state(ow_state)
    dirty = _run_case("dirty", force_dirty=True)
    ctx.metrics.update({
        "timing_status": TIMING_STATUS_UNCONFIRMED,
        "plain": plain,
        "dirty": dirty,
    })
    return ctx.finalize(
        f"SaveMenu plain(vb={plain['max_vb']},dma={plain['max_dma']}) dirty(vb={dirty['max_vb']},dma={dirty['max_dma']}) [unconfirmed_lakesnes_pending_mesen]"
    )


def run_malon_driver_ow11(rt: LakeSnesRuntime, out_dir: Path | None, run_label: str) -> dict[str, Any]:
    """Malon drives the milk cart on the OW $11 road (17-19), parks near Link; the villages keep the parked cart + Malon."""
    ctx = ScenarioCtx("malon_driver_ow11", rt, out_dir, run_label)
    rt.boot_to_playable()
    base = [*DEFAULT_POST_INTRO_KALYXO, {"addr": SRAM_SIDE_QUEST2, "value": 0x01}]
    west_x, east_x = 0x0380, 0x03B8  # WaywardSub_MalonDriver_Main road-leg ends

    def wayward() -> list[dict[str, int]]:
        return [s for s in rt.list_active_sprites() if s["type"] == 0x30]

    def driver() -> dict[str, int] | None:
        found = [s for s in wayward() if s["subtype"] == 0x13]
        if not found:
            return None
        s = found[0]
        slot = s["slot"]
        return {"x": s["x"], "y": s["y"], "facing": rt.u8(0x7E0DA0 + slot) & 1,
                "frame": rt.u8(0x7E0D90 + slot), "rest": rt.u8(0x7E0E00 + slot)}

    def driver_oam(d: dict[str, int]) -> list[list[int]]:
        # Visible OAM near the cart: body = page 1 $40..$6F, shadows = page 0 $6C (16x16).
        sx, sy = d["x"] - rt.u16(0x7E00E2), d["y"] - rt.u16(0x7E00E8)
        return [[e.tile, e.page, int(e.large)] for e in rt.read_oam_entries(only_visible=True)
                if sx - 24 <= e.x <= sx + 40 and sy - 24 <= e.y <= sy + 24
                and ((e.page == 1 and 0x40 <= e.tile <= 0x6F) or (e.page == 0 and e.tile == 0x6C))]

    # OW $11 at 17:00: the entrance is north of the road. Watch from 56 px north of the road
    # (outside the driver's 64 x 48 px park box) so she drives the whole leg.
    rt.apply_writes([*base, {"addr": WRAM_TIME_HOURS, "value": 17}])
    rt.load_overworld(0x0008, 0x11)
    rt.step(12, "DOWN")
    _walk_noclip_to(rt, 0x0390, 0x0530, y_first=False, max_steps=120, settle_frames=4)
    pack = rt.u8(0x7F57F1)
    vram_state = rt.u8(0x7F57EA)
    drivers = [s for s in wayward() if s["subtype"] == 0x13]
    # Page-0 $6C 16x16 = $6C/$6D/$7C/$7D: the shadow's lower half must be blank.
    shadow_lower = rt.read_vram_bytes(0x8000 + 0x7C * 32, 64)
    shadow_top = rt.read_vram_bytes(0x8000 + 0x6C * 32, 64)

    track: list[dict[str, int]] = []
    shots: dict[str, int] = {}
    oam_by_shot: dict[str, list[list[int]]] = {}
    prev = None
    for i in range(170):  # <= 1360 frames: west rest -> east -> east rest -> west -> west rest
        d = driver()
        if d is None:
            break
        d["t"] = i * 8
        track.append(d)
        moving = prev is not None and d["x"] != prev["x"]
        name = None
        if moving and d["facing"] == 1 and "drive_east_1" not in shots:
            name = "drive_east_1"
        elif moving and d["facing"] == 1 and "drive_east_1" in shots and "drive_east_2" not in shots and i - shots["drive_east_1"] >= 6:
            name = "drive_east_2"
        elif not moving and d["rest"] and d["facing"] == 0 and d["x"] == east_x and "east_rest" not in shots:
            name = "east_rest"
        elif moving and d["facing"] == 0 and "drive_west" not in shots:
            name = "drive_west"
        elif "drive_west" in shots and d["rest"] and d["x"] == west_x and "west_rest" not in shots:
            name = "west_rest"
        if name:
            shots[name] = i
            oam_by_shot[name] = driver_oam(d)
            ctx.check_lit_playable(f"ow11_{name}", expected_modules=(0x09,))
            ctx.capture(f"ow11_{name}", f"x=${d['x']:04X} facing={'E' if d['facing'] else 'W'} frame={d['frame']} rest={d['rest']} oam={len(oam_by_shot[name])}")
            if name == "west_rest":
                break
        prev = d
        rt.step(8)

    # Link walks round the west side to just south of the cart: inside the park box she stops
    # (standing frame A) wherever she is, then talk with A from below.
    _walk_noclip_to(rt, 0x0340, 0x0530, y_first=False, max_steps=60, settle_frames=4)
    _walk_noclip_to(rt, 0x0340, 0x0590, y_first=True, max_steps=60, settle_frames=4)
    _walk_noclip_to(rt, 0x0388, 0x0590, y_first=False, max_steps=60, settle_frames=4)
    rt.w8(0x7E0E00 + (drivers[0]["slot"] if drivers else 0), 0)  # no end rest: only Link keeps her parked
    rt.step(4)
    park_a = driver()
    rt.step(48)
    park_b = driver()
    if park_b is not None:
        oam_by_shot["parked_near"] = driver_oam(park_b)
    ctx.capture("ow11_parked_near", f"x=${(park_b or {}).get('x', 0):04X} frame={(park_b or {}).get('frame')} rest={(park_b or {}).get('rest')} link=(${rt.u16(WRAM_LINK_X):04X},${rt.u16(0x7E0020):04X})")
    rt.step(32, "UP")
    rt.tap("A", 4, 30)
    talk = rt.probe()
    ctx.capture("ow11_driver_talk", f"module=0x{talk['module']:02X} msg_sub={talk['msg_sub']}")
    for _ in range(12):
        rt.tap("A", 4, 20)

    # OW $23 at 12:00: parked cart + standing Malon at the east-road stand (unchanged; the rescan
    # brings them back on camera after the walk; from 09:00 pack 2 would stay live at the stand).
    rt.apply_writes([*base, {"addr": WRAM_TIME_HOURS, "value": 12}])
    rt.load_overworld(0x00FE, 0x23)
    _walk_to_wayward_stand(rt, 0x0AD8)
    rt.step(24)
    village23 = sorted(s["subtype"] for s in wayward())
    pack23 = rt.u8(0x7F57F1)
    ctx.check_lit_playable("ow23_village", expected_modules=(0x09,))
    ctx.capture("ow23_village", f"hr=12 pack={pack23} subtypes={[hex(s) for s in village23]}")

    xs = [d["x"] for d in track]
    moving_frames = sorted({d["frame"] for a, d in zip(track, track[1:]) if d["x"] != a["x"]})
    resting_frames = sorted({d["frame"] for a, d in zip(track, track[1:]) if d["x"] == a["x"]})
    ctx.metrics.update({
        "ow11_drivers": drivers,
        "ow11_pack": pack,
        "ow11_vram_state": vram_state,
        "ow11_track": track,
        "ow11_x_range": [min(xs), max(xs)] if xs else None,
        "ow11_shots": shots,
        "ow11_oam": oam_by_shot,
        "ow11_moving_frames": moving_frames,
        "ow11_resting_frames": resting_frames,
        "ow11_park": [park_a, park_b],
        "shadow_6c_top_nonzero": any(shadow_top[:32]),
        "shadow_7c_7d_blank": not any(shadow_lower),
        "ow11_talk_module": f"0x{talk['module']:02X}",
        "ow23_subtypes": village23,
        "ow23_pack": pack23,
    })
    if len(drivers) != 1:
        ctx.add_finding("malon_driver_missing", "error", f"Expected one $30/$13 on OW $11 at 17:00, got {drivers}", location="area:0x11")
    if pack != 0x05 or vram_state != 0x01:
        ctx.add_finding("malon_driver_pack", "error", f"Slot 1 pack={pack} state={vram_state}, expected pack 5 loaded", location="area:0x11")
    missing = [n for n in ("drive_east_1", "drive_east_2", "east_rest", "drive_west", "west_rest") if n not in shots]
    if missing:
        ctx.add_finding("malon_driver_route", "error", f"Road leg never reached {missing}; shots={shots}", location="area:0x11")
    if xs and (min(xs) < west_x or max(xs) > east_x):
        ctx.add_finding("malon_driver_off_road", "error", f"X range {min(xs):#06x}..{max(xs):#06x} left ${west_x:04X}..${east_x:04X}", location="area:0x11")
    if len(moving_frames) < 2 or resting_frames != [0]:
        ctx.add_finding("malon_driver_trot", "error", f"Trot frames while moving={moving_frames}, while stopped={resting_frames} (want >=2 / [0])", location="area:0x11")
    for n, tiles in oam_by_shot.items():
        if len(tiles) != 7 or sum(1 for t in tiles if t[1] == 0) != 1:
            ctx.add_finding("malon_driver_oam", "error", f"{n}: expected 6 body + 1 hoof-shadow OAM, got {tiles}", location="area:0x11")
    if not (park_a and park_b and park_a["x"] == park_b["x"] and park_b["frame"] == 0):
        ctx.add_finding("malon_driver_no_park", "error", f"Link beside the cart: {park_a} -> {park_b}", location="area:0x11")
    if any(shadow_lower):
        ctx.add_finding("malon_driver_shadow_tile", "warning", "Page-0 $7C/$7D not blank: 16x16 $6C shadow shows extra pixels", location="area:0x11")
    if talk["module"] != 0x0E:
        ctx.add_finding("malon_driver_no_talk", "warning", f"A beside the driver left module=0x{talk['module']:02X}", location="area:0x11")
    if village23 != [0x00, 0x01] or pack23 != 0x00:
        ctx.add_finding("village_cart_changed", "error", f"OW $23 12:00 subtypes={village23} pack={pack23}, expected cart+Malon on pack 0", location="area:0x23")
    return ctx.finalize(f"OW $11 driver={len(drivers)} x={[hex(v) for v in ctx.metrics['ow11_x_range'] or []]} shots={list(shots)} park={bool(park_b and park_b['frame'] == 0)}; OW $23 {village23}")


# ---------------------------------------------------------------------------
# wayward_villager_collision: every live Wayward $30 subtype is solid but never traps Link
# ---------------------------------------------------------------------------
# Drawn art box per subtype, (x0, x1, y0, y1) relative to SprX/SprY (from the drawers in
# Sprites/NPCs/wayward_villager.asm). Default = 16x24 villager (16x16 top at y-8 + 8x8 row).
_WAYWARD_ART = {
    0x00: (-16, 32, -16, 16),  # milk cart (48x32)
    0x13: (-16, 32, -16, 16),  # Malon driving the cart (48x32)
    0x02: (-8, 24, -16, 16),   # pack peddler (32x32)
    0x10: (-4, 20, -16, 16),   # Talon (24x32)
}
_WAYWARD_NO_TALK = {0x00}      # the parked milk cart only pets (SFX), it has no message
_LINK_FACE = {"UP": 0x00, "DOWN": 0x02, "LEFT": 0x04, "RIGHT": 0x06}


def _wayward_art_box(spr: dict[str, int]) -> tuple[int, int, int, int]:
    x0, x1, y0, y1 = _WAYWARD_ART.get(spr["subtype"], (0, 16, -8, 16))
    return spr["x"] + x0, spr["x"] + x1, spr["y"] + y0, spr["y"] + y1


def _wayward_settle(rt: LakeSnesRuntime, max_frames: int = 400) -> dict[str, int] | None:
    """Wait until Link is free (module $09/$00, no message, no item-get/cutscene lock), tapping A
    through any message a talk chained (shop results, item gets). Returns the stuck state, or None."""
    for _ in range(max_frames // 4):
        mod, sub = rt.u8(WRAM_MODULE), rt.u8(0x7E0011)
        if mod == 0x09 and sub == 0 and rt.u8(WRAM_MSG_SUB) == 0 and rt.u8(0x7E02E4) == 0 and rt.u8(0x7E005D) == 0:
            return None
        if mod == 0x0E:
            rt.tap("A", 4, 2)
        else:
            rt.step(4)
    return {"module": rt.u8(WRAM_MODULE), "submodule": rt.u8(0x7E0011), "msg": rt.u8(WRAM_MSG_SUB),
            "02E4": rt.u8(0x7E02E4), "5D": rt.u8(0x7E005D)}


def _wayward_probe_npc(rt: LakeSnesRuntime, ctx: ScenarioCtx, spr: dict[str, int], tag: str) -> dict[str, Any]:
    """Walk Link into the villager from all four sides, talk, then start him inside its box.

    Sides run with LinkWallCheat on so only the sprite stops Link (terrain is checked by the
    inside-box escape, which runs with real collision).
    """
    slot, sub = spr["slot"], spr["subtype"]
    ax0, ax1, ay0, ay1 = _wayward_art_box(spr)
    cx = (ax0 + ax1) // 2 - 8          # Link X centred on the art
    sides = {
        "south": (cx, ay1 + 12, "UP"),
        "north": (cx, ay0 - 40, "DOWN"),
        "west": (ax0 - 40, spr["y"], "RIGHT"),
        "east": (ax1 + 24, spr["y"], "LEFT"),
    }
    out: dict[str, Any] = {"subtype": sub, "slot": slot, "x": spr["x"], "y": spr["y"], "sides": {}, "escape": {},
                           "stuck": {}}
    _walk_noclip_to(rt, cx, ay1 + 24, y_first=False, max_steps=200, settle_frames=4)
    for side, (px, py, btn) in sides.items():
        stuck = _wayward_settle(rt)
        if stuck:
            out["stuck"][side] = stuck
        rt.w8(WRAM_LINK_WALL_CHEAT, 1)
        rt.set_link_pos(px, py, _LINK_FACE[btn])
        rt.step(6)
        rt.step(48, btn)
        rt.w8(WRAM_LINK_WALL_CHEAT, 0)
        lx, ly = rt.u16(WRAM_LINK_X), rt.u16(WRAM_LINK_Y)
        sx_now = rt.u8(0x7E0D10 + slot) | (rt.u8(0x7E0D30 + slot) << 8)
        sy_now = rt.u8(0x7E0D00 + slot) | (rt.u8(0x7E0D20 + slot) << 8)
        # Link's 8x8 foot box ($22+4, $20+8) against the lower half of the drawn art, where the
        # villager is now (Malon's cart may have driven since the probe started).
        bx0, bx1, by0, by1 = _wayward_art_box({**spr, "x": sx_now, "y": sy_now})
        in_art = (lx + 12 > bx0 and lx + 4 < bx1 and ly + 16 > (by0 + by1) // 2 and ly + 8 < by1)
        travelled = abs(lx - px) + abs(ly - py)
        talked = None
        if sub not in _WAYWARD_NO_TALK:
            rt.tap("A", 4, 2)
            talked = False
            for _ in range(8):
                if rt.u8(WRAM_MODULE) == 0x0E:
                    talked = True
                    break
                rt.step(4)
            if side in ("north", "south"):
                ctx.capture(f"{tag}_{side}", f"sub=${sub:02X} link=(${lx:04X},${ly:04X}) spr=(${sx_now:04X},${sy_now:04X}) talk={talked}")
            rt.dismiss_dialogue(24)
            rt.step(4)
            rt.w8(0x7E0F10 + slot, 0)   # talk cooldown, so the next side tests cleanly
        out["sides"][side] = {"link": [lx, ly], "rel": [lx - sx_now, ly - sy_now], "travelled": travelled,
                              "in_art": in_art, "talk": talked}
    # Inside-box escape with real collision: Link starts on the sprite anchor (where an hour-tick
    # spawn or an Epona dismount leaves him) and must be able to walk out.
    stuck = _wayward_settle(rt)
    if stuck:
        out["stuck"]["escape"] = stuck
    for btn in ("UP", "DOWN", "LEFT", "RIGHT"):
        rt.set_link_pos(spr["x"], spr["y"] - 4, _LINK_FACE[btn])
        rt.step(4)
        x0, y0 = rt.u16(WRAM_LINK_X), rt.u16(WRAM_LINK_Y)
        rt.step(32, btn)
        out["escape"][btn] = abs(rt.u16(WRAM_LINK_X) - x0) + abs(rt.u16(WRAM_LINK_Y) - y0)
    rt.step(4)
    return out


def _wayward_live(rt: LakeSnesRuntime) -> list[dict[str, int]]:
    return sorted((s for s in rt.list_active_sprites() if s["type"] == 0x30), key=lambda s: s["subtype"])


def _wayward_overlaps(live: list[dict[str, int]]) -> list[list[int]]:
    """Pairs of live villagers whose drawn art boxes intersect."""
    pairs = []
    for i, a in enumerate(live):
        for b in live[i + 1:]:
            a0, a1, a2, a3 = _wayward_art_box(a)
            b0, b1, b2, b3 = _wayward_art_box(b)
            if a0 < b1 and b0 < a1 and a2 < b3 and b2 < a3:
                pairs.append([a["subtype"], b["subtype"]])
    return pairs


def run_wayward_villager_collision(rt: LakeSnesRuntime, out_dir: Path | None, run_label: str) -> dict[str, Any]:
    """Every Wayward $30 subtype blocks Link without trapping him, and talks from every side."""
    ctx = ScenarioCtx("wayward_villager_collision", rt, out_dir, run_label)
    rt.boot_to_playable()
    base = [*DEFAULT_POST_INTRO_KALYXO, {"addr": SRAM_SIDE_QUEST2, "value": 0x01}]
    results: list[dict[str, Any]] = []
    sets: dict[str, list[int]] = {}
    overlaps: dict[str, list[list[int]]] = {}

    def probe_set(tag: str) -> None:
        live = _wayward_live(rt)
        sets[tag] = [s["subtype"] for s in live]
        overlaps[tag] = _wayward_overlaps(live)
        ctx.check_lit_playable(tag, expected_modules=(0x09,))
        for spr in sorted(live, key=lambda s: s["subtype"] == 0x02):  # peddler (shop prompt) last
            res = _wayward_probe_npc(rt, ctx, spr, f"{tag}_s{spr['subtype']:02X}")
            res["set"] = tag
            results.append(res)

    # 1. OW $11 17:00: Malon drives the cart. First the real hazard: Link stands on her spawn
    #    point when the clock reaches 17:00. She must wait until he steps away (and if a
    #    build does spawn her on him, he must at least be able to walk out).
    rt.apply_writes([*base, {"addr": WRAM_TIME_HOURS, "value": 16}])
    rt.load_overworld(0x0008, 0x11)
    rt.step(12, "DOWN")
    _walk_noclip_to(rt, 0x0380, 0x0564, y_first=False, max_steps=160, settle_frames=4)
    rt.set_link_pos(0x0380, 0x0564)
    rt.step(4)
    rt.w8(WRAM_TIME_HOURS, 17)
    rt.step(24)
    spawn_on_link = [s for s in _wayward_live(rt) if s["subtype"] == 0x13]
    tick_escape: dict[str, int] = {}
    if spawn_on_link:
        for btn in ("UP", "LEFT", "DOWN", "RIGHT"):
            x0, y0 = rt.u16(WRAM_LINK_X), rt.u16(WRAM_LINK_Y)
            rt.step(40, btn)
            tick_escape[btn] = abs(rt.u16(WRAM_LINK_X) - x0) + abs(rt.u16(WRAM_LINK_Y) - y0)
    _walk_noclip_to(rt, 0x0330, 0x0570, y_first=False, max_steps=160, settle_frames=4)
    rt.step(24)
    spawn_after_leave = [s for s in _wayward_live(rt) if s["subtype"] == 0x13]
    ctx.capture("ow11_tick_spawn", f"on_link={[(hex(s['x']), hex(s['y'])) for s in spawn_on_link]} "
                f"escape={tick_escape} after_leave={[(hex(s['x']), hex(s['y'])) for s in spawn_after_leave]}")
    probe_set("ow11_h17")

    # 2. OW $23 at 12:00 (pack 0: cart + standing Malon); the walk to the stand culls them and the
    #    rescan brings them back. (From 09:00, pack 2 would stay live at the stand by design.)
    rt.apply_writes([*base, {"addr": WRAM_TIME_HOURS, "value": 12}])
    rt.load_overworld(0x00FE, 0x23)
    _walk_to_wayward_stand(rt, 0x0AD8)
    rt.step(24)
    probe_set("ow23_h12")

    # 3. OW $23 at 15:00 (pack 1: peddler, postman, carpenter, wise elder).
    rt.apply_writes([*base, {"addr": WRAM_TIME_HOURS, "value": 15}])
    rt.load_overworld(0x00FE, 0x23)
    rt.step(24)
    probe_set("ow23_h15")

    # 4. OW $23 at 21:00 (pack 2: Anju, Talon, MC elder, granny).
    rt.apply_writes([*base, {"addr": WRAM_TIME_HOURS, "value": 21}])
    rt.load_overworld(0x00FE, 0x23)
    rt.step(24)
    probe_set("ow23_h21")

    # 5. OW $00 Toto Ranch at 07:00 (cart + Malon) and 12:00 (Talon + dairy hand, pack 3).
    for hour in (7, 12):
        rt.apply_writes([*base, {"addr": WRAM_TIME_HOURS, "value": hour}])
        rt.load_overworld(0x0003, 0x00)
        rt.step(18, "DOWN")
        probe_set(f"ow00_h{hour:02d}")

    # 6. Plaza villagers, the way a player meets them: enter OW $23 by the east road at the
    #    scheduled hour (their spots are off-camera there, so the engine culls them) and walk
    #    over with the clock unchanged; the 16-frame rescan must bring each one in.
    #    Last, and the peddler last within its set: after its shop dialogue LakeSnes leaves
    #    the overworld in module $08 on master too, so nothing may run after it.
    plaza_missing: dict[str, list[str]] = {}
    for tag, hour, (sx, sy), want_subs in (("ow23_plaza_h21", 21, (0x0760, 0x0A60), (0x0B, 0x11)),
                                           ("ow23_plaza_h15", 15, (0x0720, 0x0980), (0x02, 0x03, 0x0F))):
        rt.apply_writes([*base, {"addr": WRAM_TIME_HOURS, "value": hour}])
        rt.load_overworld(0x00FE, 0x23)
        rt.step(24)
        _walk_noclip_to(rt, 0x0720, 0x0948, y_first=False, max_steps=340, settle_frames=4)
        _walk_noclip_to(rt, sx, sy, y_first=True, max_steps=340, settle_frames=4)
        rt.step(40)
        live_subs = {s["subtype"] for s in _wayward_live(rt)}
        plaza_missing[tag] = [hex(s) for s in want_subs if s not in live_subs]
        probe_set(tag)

    covered = sorted({r["subtype"] for r in results})
    ctx.metrics.update({"sets": sets, "overlaps": overlaps, "results": results, "covered_subtypes": covered,
                        "tick_spawn_driver": spawn_on_link, "tick_spawn_escape": tick_escape,
                        "tick_spawn_after_leave": spawn_after_leave, "plaza_missing": plaza_missing})
    for tag, missing in plaza_missing.items():
        if missing:
            ctx.add_finding("plaza_villager_missing", "error", f"{tag}: walked over at the scheduled hour, still missing {missing}", location=tag)
    if spawn_on_link:
        ctx.add_finding("tick_spawn_on_link", "error", f"Driver spawned on Link at 17:00 (escape {tick_escape})", location="area:0x11")
        if max(tick_escape.values()) < 8:
            ctx.add_finding("tick_spawn_trap", "error", f"Driver spawned on Link at 17:00 and he cannot walk out: {tick_escape}", location="area:0x11")
    if not spawn_after_leave:
        ctx.add_finding("tick_spawn_missing", "error", "No $30/$13 on OW $11 at 17:00 after Link left her spawn point", location="area:0x11")
    for tag, pairs in overlaps.items():
        if pairs:
            ctx.add_finding("villager_overlap", "error", f"{tag}: art boxes overlap {pairs}", location=tag)
    for r in results:
        loc = f"{r['set']}:sub${r['subtype']:02X}"
        if r["stuck"]:
            ctx.add_finding("probe_unsettled", "warning", f"Link still locked before probe steps: {r['stuck']}", location=loc)
        if max(r["escape"].values()) < 8:
            ctx.add_finding("villager_trap", "error", f"Link started on the anchor cannot walk out: {r['escape']}", location=loc)
        for side, s in r["sides"].items():
            if s["in_art"]:
                ctx.add_finding("villager_walk_into_art", "error", f"{side}: Link stood in the drawn body at rel {s['rel']}", location=loc)
            if s["talk"] is False:
                ctx.add_finding("villager_no_talk", "error", f"{side}: A while facing the villager opened no message (rel {s['rel']})", location=loc)
    want = [0x00, 0x01, 0x02, 0x03, 0x04, 0x06, 0x0B, 0x0F, 0x10, 0x11, 0x12, 0x13]  # roster subtypes with placements
    missing = [hex(s) for s in want if s not in covered]
    if missing:
        ctx.add_finding("villager_not_covered", "warning", f"Subtypes never live in the probe sets: {missing}; sets={sets}")
    talks = sum(1 for r in results for s in r["sides"].values() if s["talk"])
    return ctx.finalize(f"{len(results)} villagers {[hex(s) for s in covered]}, {talks} talks, spawn on Link={len(spawn_on_link)} after leaving={len(spawn_after_leave)}")


SCENARIOS: list[ScenarioDef] = [
    ScenarioDef("intro_rain_impa", "Part 0 Storm Rain + Impa Color Math", run_intro_rain_impa),
    ScenarioDef("intro_stalfos_patrol", "Intro OW $23 Stalfos Patrol & Slot-1 Integrity", run_intro_stalfos_patrol),
    ScenarioDef("intro_farore_glade", "Intro OW $2A Farore ($73) Integrity", run_intro_farore_glade),
    ScenarioDef("kalyxo_docks_ow30", "Kalyxo Docks OW $30/$31 Clear, Scroll & Rain", run_kalyxo_docks_ow30),
    ScenarioDef("eon_abyss_sweep", "Eon Abyss $40/$50/$5B/$63 & Eon Scrub ($14)", run_eon_abyss_sweep),
    ScenarioDef("wayward_day_night", "Wayward Village OW $23 Day & Night", run_wayward_day_night),
    ScenarioDef("wayward_horse_shadow_perf", "Wayward OW $23 Milk Cart & Epona Shadow/Perf", run_wayward_horse_shadow_perf),
    ScenarioDef("ranch_epona_and_ow11", "Toto Ranch Epona Bow & OW $11 West Crossing", run_ranch_epona_and_ow11),
    ScenarioDef("malon_driver_ow11", "Malon Drives the Milk Cart on OW $11 (17-19) & Village Cart Unchanged", run_malon_driver_ow11),
    ScenarioDef("wayward_villager_collision", "Wayward $30 Villagers Block, Talk From Every Side & Never Trap Link", run_wayward_villager_collision),
    ScenarioDef("potion_shop_rm0109", "Potion Shop Rm $0109 Lighting & Dark Bit", run_potion_shop_rm0109),
    ScenarioDef("wayward_talk_dialogue_nmi", "Wayward Talk Dialogue $17=$02 NmiArbiter Yield", run_wayward_talk_dialogue_nmi),
    ScenarioDef("vasu_ring_shop_rm0102", "Vasu Ring Shop Rm $0102 Sheet & OAM", run_vasu_ring_shop_rm0102),
    ScenarioDef("savemenu_vblank", "SELECT SaveMenu Plain/Dirty VBlank & Continue", run_savemenu_vblank),
]


def select_scenarios(scenario_filter: list[str] | None) -> list[ScenarioDef]:
    if not scenario_filter:
        return list(SCENARIOS)
    wanted = {s.strip() for s in scenario_filter if s.strip()}
    by_id = {sc.id: sc for sc in SCENARIOS}
    unknown = sorted(wanted - set(by_id))
    if unknown:
        raise ValueError(f"Unknown scenario id(s): {unknown}. Available: {list(by_id)}")
    return [sc for sc in SCENARIOS if sc.id in wanted]


def execute_scenario(
    sc_def: ScenarioDef,
    rt: LakeSnesRuntime,
    *,
    out_dir: Path | None = None,
    run_label: str = "run",
) -> dict[str, Any]:
    return sc_def.fn(rt, out_dir, run_label)

#!/usr/bin/env python3
"""Compiled 65816 CPU unit tests + hover math & staging contract tests for Deku Flower Hover.

Exercises the real Asar-assembled 65816 bytes on LakeSnes for:
  1. P1 A-burrow vs Grab/Dash preemptive suppression in Items/tap_roll.asm ($079C36):
     - Deku Link ($02B2=1) on Deku Flower ($71!=0) with X=2 (Dash) or X=3 (Wall Grab)
       exits cleanly to $079C4C (STZ $3B : RTS) with $F6 intact and zero TapRoll arming
     - Signs (X=4), Chests (X=5), off-flower Deku ($71=0), and non-Deku forms pass through
  2. Belt-and-suspenders DekuLeaf_CanBurrow / DekuLeaf_CancelGrabRace + Chained Flower
     Updraft Boost in Sprites/Objects/deku_leaf.asm:
     - Same-frame $5D=$11 Dash race clears $5D/$5E/$0372/$0374/$02F1/$036C/$0306/$50&$01/$3B&$80
     - Same-frame $0376=1 Wall Grab race clears $0376/$036C/$0306/$030A/$030B/$030D/$50&$01/$3B&$80
     - Steady wall-grab ($0376=1, $F6=0) refuses burrow
     - Gliding ($5D=$0A, $70=$01, FallTimer<$E0) over a second fresh $77 refreshes
       FallTimer=$FF, lifts LinkZ=$12, clears $25, queues SFX2.$21, and latches SprMiscB=1
       (1 boost per flower per flight, no misfire on launch flower when FallTimer>=$E0)
  3. Snappy Deku Launch + Deep Water / Spike Floor / Sea Current hover immunity in
     Masks/deku_mask.asm & Masks/zora_mask.asm:
     - DekuLaunch_EnsureLaunchWings sets snappy $031D=$09, $3D=$04, $0362=$0363=$24 (Moosh untouched)
     - DekuLaunch_CheckSwishSfx plays SFX3.$23 at step $0A for Deku ($04 for Moosh)
     - DekuLaunch_TryApexHover seamlessly enters hover at parabola apex for Deku (Moosh C=0)
     - DekuHover_TileBehavior_DeepWater, DekuHover_TileBehavior_SpikeFloor, and
       ZoraSwim_TileBehavior_SeaCurrent bypass water/spikes/currents while hovering ($5D=$0A, $70!=0)
       and resume vanilla behavior immediately on landing
  4. Masks/mask_routines.asm hover loop, single-tap bomb drop, OW+UW pit-slip hooks,
     screen-seam cleanup, and universal anti-stuck DekuFloating guard
  5. Overworld/sky_tile_types.asm Deku Swamp bog Tile8 $0153 -> $08 (Deep Water) override
     scoped strictly to outdoors ($1B=0) on $2E/$2F/$A8/$A9
  6. Scripts/Proposals/stage_deku_hover_spots_20261122.py physics, VRAM Slot-2 conflict rules,
     live & integrated spot budgets, dungeon blueprint, and live-ROM write guard
"""
from __future__ import annotations

import ctypes as C
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

TESTS_DIR = Path(__file__).resolve().parent
ROOT = TESTS_DIR.parent


def deku_flight_defines() -> str:
    """The !DekuFlight_* tuning defines from Core/link.asm (the build defines them there)."""
    lines = (ROOT / "Core/link.asm").read_text().splitlines()
    return "\n".join(ln for ln in lines if ln.startswith("!DekuFlight_")) + "\n"


def deku_flight(name: str) -> int:
    for ln in deku_flight_defines().splitlines():
        key, _, val = ln.partition("=")
        if key.strip() == f"!DekuFlight_{name}":
            return int(val.split(";")[0].strip().lstrip("$"), 16)
    raise KeyError(name)
for p in (TESTS_DIR, ROOT / "Scripts" / "Proposals"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from d4_compiled_fight_check import Cpu, Fixture  # noqa: E402
import stage_deku_hover_spots_20261122 as stage_spots  # noqa: E402


def find_lakesnes() -> Path:
    candidates = [
        Path(os.environ["OOS_LAKESNES"]) if os.environ.get("OOS_LAKESNES") else None,
        ROOT.parent / "lakesnes",
        Path("/Users/scawful/src/hobby/lakesnes"),
    ]
    for cand in candidates:
        if cand and (cand / "snes/cpu.c").is_file():
            return cand
    raise RuntimeError("Could not locate lakesnes (set OOS_LAKESNES)")


def build_cpu_lib(work_dir: Path) -> C.CDLL:
    lakesnes = find_lakesnes()
    lib_path = work_dir / "cpu_deku_hover.dylib"
    subprocess.run(
        [
            "cc",
            "-shared",
            "-fPIC",
            "-O2",
            str(lakesnes / "snes/cpu.c"),
            str(lakesnes / "snes/statehandler.c"),
            "-o",
            str(lib_path),
        ],
        check=True,
    )
    lib = C.CDLL(str(lib_path))
    lib.cpu_init.restype = C.POINTER(Cpu)
    lib.cpu_runOpcode.argtypes = [C.POINTER(Cpu)]
    lib.cpu_free.argtypes = [C.POINTER(Cpu)]
    return lib


def _extract_block(path: Path, start_marker: str, end_marker: str | None = None) -> str:
    lines = path.read_text().splitlines()
    start = next(i for i, ln in enumerate(lines) if ln.strip().startswith(start_marker))
    if end_marker is not None:
        end = next(i for i in range(start + 1, len(lines)) if ln_matches(lines[i], end_marker))
        return "\n".join(lines[start:end]) + "\n"
    depth = 0
    seen_open = False
    for i in range(start, len(lines)):
        depth += lines[i].count("{") - lines[i].count("}")
        if "{" in lines[i]:
            seen_open = True
        if seen_open and depth == 0:
            return "\n".join(lines[start : i + 1]) + "\n"
    raise RuntimeError(f"Unclosed block {start_marker} in {path}")


def ln_matches(line: str, marker: str) -> bool:
    return line.strip().startswith(marker)


# Fixed stub addresses in synthetic ROM
STUB_OAM_A = 0x0DBA80
STUB_OAM_B = 0x0DBA84
STUB_OAM_C = 0x0DBA88
STUB_PREP_OAM = 0x06E416
STUB_DEFER_OAM = 0x06F864
STUB_POOF = 0x05AB9C
STUB_SPARKLE = 0x058008
STUB_CANT_PASS = 0x1EF4F3
STUB_SFX2_PAN = 0x0DBB7C
STUB_CARDINAL_COLL = 0x07F100
STUB_VEL_DRAG = 0x07F200
STUB_INDOOR_CAM = 0x07F120
STUB_CANCEL_DASH = 0x0790B0
STUB_ADD_BOMB = 0x09811F
STUB_MOOSH_END = 0x35F700
STUB_RESET_SWIM = 0x07983A
STUB_DASH_DUST = 0x098FC1
STUB_LINK_TRANSFORM = 0x3A8100
STUB_SPR_EXEC = 0x0684DA
STUB_COLOR_SUB = 0x3A8200

# WRAM call counters recorded by stubs
CNT_SFX2 = 0x7E1F00
LAST_SFX2 = 0x7E1F01
CNT_POOF = 0x7E1F02
CNT_SPARKLE = 0x7E1F03
CNT_BOMB = 0x7E1F04
CNT_MOOSH_END = 0x7E1F05
HIT_9C4C = 0x7E1F06
HIT_VANILLA_9C3B = 0x7E1F07
CAPTURED_A = 0x7E1F08
CNT_DUST = 0x7E1F09
LAST_DUST_A = 0x7E1F0A
CNT_VEL_DRAG = 0x7E1F0B
CNT_COLL = 0x7E1F0C
COLL_AFTER_VEL = 0x7E1F0D
COLL_DYX_NZ = 0x7E1F0E
CNT_ROLLER_FROM_LINK = 0x7E1F0F
CNT_ROLLER_TO_LINK = 0x7E1F10
CAPTURED_CAM_40 = 0x7E1F11
CAPTURED_CAM_41 = 0x7E1F12


def _assemble_combined_fixture(folder: Path) -> tuple[bytes, dict[str, int]]:
    folder.mkdir(parents=True, exist_ok=True)
    image = bytearray(b"\x00" * 0x400000)

    def put_rom(snes_addr: int, data: bytes) -> None:
        pc = ((snes_addr >> 16) & 0x7F) * 0x8000 + (snes_addr & 0x7FFF)
        image[pc : pc + len(data)] = data

    # Preimages asserted by Items/tap_roll.asm
    put_rom(0x079C36, bytes.fromhex("F0 14 8E 6C 03"))
    put_rom(0x078020, bytes.fromhex("6B"))
    put_rom(0x0680FA, bytes.fromhex("8B 4B AB A5"))
    put_rom(0x0993F3, bytes.fromhex("8B 4B AB 20"))
    put_rom(0x098FBA, bytes.fromhex("8B 4B AB A2"))
    put_rom(0x008A5C, bytes.fromhex("A9 7E 8D 04 43"))
    put_rom(0x07E227, bytes([0x18] * 30))

    # Vanilla OverworldTileTypes table at $0E9459: Tile8 $0153 = $02 (solid in vanilla!)
    ow_tt_stub = bytearray(0x200)
    ow_tt_stub[0x153] = 0x02
    ow_tt_stub[0x040] = 0x00
    put_rom(0x0E9459, bytes(ow_tt_stub))

    # Preimages asserted by Overworld/sky_tile_types.asm (skip hook orgs, assemble helper directly)
    rom_path = folder / "deku_hover_fixture.sfc"
    rom_path.write_bytes(image)

    # Extract real Bank $35 Deku mask helpers (up to org $07A64B)
    dm_lines = (ROOT / "Masks/deku_mask.asm").read_text().splitlines()
    dm_cut = next(i for i, ln in enumerate(dm_lines) if ln.strip().startswith("org $07A64B"))
    (folder / "deku_b35.asm").write_text(deku_flight_defines() + "\n".join(dm_lines[:dm_cut]) + "\n")

    # Extract real ZoraSwim_TileBehavior_SeaCurrent from Masks/zora_mask.asm
    zora_sea = _extract_block(ROOT / "Masks/zora_mask.asm", "ZoraSwim_TileBehavior_SeaCurrent:")
    (folder / "zora_sea.asm").write_text(zora_sea)

    # Extract real HandleMovement, DekuLink_HoverBasedOnInput, DekuHover_StartDrop,
    # DekuHover_TickDrop, DekuHover_CancelCleanup, DekuLink_SkipPitSlip, and
    # DekuLink_CancelBeforeTransition from Masks/mask_routines.asm
    handle_mov = _extract_block(ROOT / "Masks/mask_routines.asm", "HandleMovement:")
    hover_loop = _extract_block(ROOT / "Masks/mask_routines.asm", "DekuLink_HoverBasedOnInput:")
    hover_start_drop = _extract_block(ROOT / "Masks/mask_routines.asm", "DekuHover_StartDrop:")
    hover_tick_drop = _extract_block(ROOT / "Masks/mask_routines.asm", "DekuHover_TickDrop:")
    hover_cleanup = _extract_block(ROOT / "Masks/mask_routines.asm", "DekuHover_CancelCleanup:")
    skip_pit = _extract_block(ROOT / "Masks/mask_routines.asm", "DekuLink_SkipPitSlip:")
    cancel_trans = _extract_block(ROOT / "Masks/mask_routines.asm", "DekuLink_CancelBeforeTransition:")
    (folder / "mask_hover_slice.asm").write_text(
        "\n".join([
            handle_mov,
            hover_loop,
            hover_start_drop,
            hover_tick_drop,
            hover_cleanup,
            skip_pit,
            cancel_trans,
        ])
        + "\n"
    )

    # Extract real CheckIfPlayerIsOn from Sprites/Objects/minecart.asm
    check_on = _extract_block(ROOT / "Sprites/Objects/minecart.asm", "CheckIfPlayerIsOn:")
    (folder / "check_on.asm").write_text(check_on)

    # Extract real Mask_LoadSp7PaletteTimed from Masks/mask_routines.asm
    mask_pal = _extract_block(ROOT / "Masks/mask_routines.asm", "Mask_LoadSp7PaletteTimed:")
    (folder / "mask_pal.asm").write_text(mask_pal)

    # Extract real SkyTileType from Overworld/sky_tile_types.asm
    sky_tt = _extract_block(ROOT / "Overworld/sky_tile_types.asm", "SkyTileType:")
    (folder / "sky_tt.asm").write_text(sky_tt)

    # Extract real DekuLeaf_NmiUpload from Sprites/Objects/deku_flower_gfx.asm
    nmi_upload = _extract_block(ROOT / "Sprites/Objects/deku_flower_gfx.asm", "DekuLeaf_NmiUpload:")
    (folder / "deku_flower_nmi.asm").write_text("DekuLeaf_PadGfxStart = $32C000\n" + nmi_upload)

    asm = folder / "deku_hover_fixture.asm"
    asm.write_text(
        f"""lorom
!DEBUG = 0
!LOG_SPRITES = 0
!LOG_ITEMS = 0
!DISABLE_ITEMS = 0
!ENABLE_HORSE_FORM = 0
!ENABLE_SKY_OVERWORLD_ROUTE = 0
!SPECIAL_OVERWORLD_NATIVE = 0
!SPECIAL_OVERWORLD_SEMANTIC_ENABLED = 0
!SPECIAL_OVERWORLD_SOURCE_ATTRIBUTES_ENABLED = 0
!ENABLE_OCARINA_SONG_TINT = 0

macro sprite_log_begin(name, flag)
endmacro
macro sprite_log_end(name, flag)
endmacro
macro log_end(name, flag)
endmacro
macro a8()
  SEP #$20
endmacro
macro a16()
  REP #$20
endmacro
macro m8()
  SEP #$20
endmacro
macro m16()
  REP #$20
endmacro
macro Set_Sprite_Properties(prep, main)
endmacro
macro StartOnFrame(f)
  LDA.w SprFrame, X : CMP.b #<f> : BCS + : LDA.b #<f> : STA.w SprFrame, X : +
endmacro
macro PlayAnimation(start, end, speed)
  LDA.w SprFrame, X : CMP.b #<start> : BCS + : LDA.b #<start> : STA.w SprFrame, X : +
endmacro

; Shared WRAM symbols matching Core/symbols.asm, Core/link.asm & Core/ram.asm
!CurrentMask = $02B2
!LinkGraphics = $BC
LinkY = $20
LinkX = $22
LinkFaceDir = $2F
FallTimer = $5C
DekuFloating = $70
DekuHover = $71
FrameCounter = $1A
AreaIndex = $8A
SprFreeze = $02E4
DragXL = $0B7C
DragXH = $0B7D
DragYL = $0B7E
DragYH = $0B7F
InCutScene = $7E037B
DekuStick_State = $7E046D
HeavySword_DizzyTimer = $7FF3D2
KORL_Mounted = $7FF3D4
KORL_Marker = $7FF3E2
FeatherFlip_Marker = $7FF3F4
FeatherFlip_Active = $7FF3F9
GustJar_State = $7E0273
SwitchHookOwned = $7EF3AE
ItemBindingButton = $7E02B6
GameState = $7EF3C5
CameraCache = $7E0618
Horse_State = $7E1EE0
Horse_Marker = $7E1EDE
DekuLeaf_VramState = $7F57F5
DekuLeaf_LastArea = $7F57F6
DekuLeaf_LastInd = $7F57F7
struct TimeState $7EC000
  .SubColor: skip 2
endstruct
ColorSubEffect = ${STUB_COLOR_SUB:06X}
Sprite_DekuLeaf = $77

SprY = $0D00
SprX = $0D10
SprYH = $0D20
SprXH = $0D30
SprAction = $0D80
SprFrame = $0D90
SprMiscA = $0DA0
SprMiscB = $0DB0
SprGfx = $0DC0
SprState = $0DD0
SprMiscC = $0DE0
SprTimerA = $0DF0
SprTimerB = $0E00
SprType = $0E20
SprSubtype = $0E30
SprNbrOAM = $0E40
SprMiscD = $0E90
SprMiscE = $0EB0
SprDefl = $0CAA
SprTimerD = $0EE0
SprBulletproof = $0BA0
SprCachedX = $0FD8
SprCachedY = $0FDA

OAM_AllocateFromRegionA = ${STUB_OAM_A:06X}
OAM_AllocateFromRegionB = ${STUB_OAM_B:06X}
OAM_AllocateFromRegionC = ${STUB_OAM_C:06X}
Sprite_PrepOamCoord = ${STUB_PREP_OAM:06X}
Sprite_OAM_AllocateDeferToPlayer = ${STUB_DEFER_OAM:06X}
Sprite_SpawnPoofGarnish = ${STUB_POOF:06X}
Sprite_SpawnSparkleGarnish = ${STUB_SPARKLE:06X}
Sprite_PlayerCantPassThrough = ${STUB_CANT_PASS:06X}
SpriteSFX_QueueSFX2WithPan = ${STUB_SFX2_PAN:06X}
Link_HandleCardinalCollision_Long = ${STUB_CARDINAL_COLL:06X}
Link_HandleVelocityAndSandDrag = ${STUB_VEL_DRAG:06X}
HandleIndoorCameraAndDoors = ${STUB_INDOOR_CAM:06X}
Link_CancelDash = ${STUB_CANCEL_DASH:06X}
Link_ResetSwimmingState = ${STUB_RESET_SWIM:06X}
Link_TransformMask = ${STUB_LINK_TRANSFORM:06X}
Moosh_EndHover = ${STUB_MOOSH_END:06X}
Sprite_CheckActive = $06E400
JumpTableLocal = $008781
ResetToLinkGraphics = $3A8100
LoadDayNightPaletteEffect = $3A8300
DekuLeaf_EnsureVramLoaded = $3A8310

; Instrument Bank $07 targets for TapRoll_OnAPressHook
org $079C3B
  ; Vanilla continuation when TapRoll_OnAPressHook returns via RTL to $079C3A+1
  STA.l ${CAPTURED_A:06X}
  LDA.b #$01 : STA.l ${HIT_VANILLA_9C3B:06X}
  RTS

org $079C4C
  ; Vanilla abort path (STZ $3B : RTS) taken when Deku-on-flower suppresses X=2/X=3
  STA.l ${CAPTURED_A:06X}
  LDA.b #$01 : STA.l ${HIT_9C4C:06X}
  STZ.b $3B
  RTS

; Helper entry in Bank $07 to exercise the real JSL @ $079C36 with JSR return frame
org $079D00
Test_Call_079C36:
  JSR $9C36
  RTL

; Instrument stubs
org ${STUB_OAM_A:06X} : RTL
org ${STUB_OAM_B:06X} : RTL
org ${STUB_OAM_C:06X} : RTL
org ${STUB_PREP_OAM:06X} : RTL
org ${STUB_DEFER_OAM:06X} : RTL
org ${STUB_CANT_PASS:06X} : RTL
org ${STUB_CARDINAL_COLL:06X}
  LDA.l ${CNT_VEL_DRAG:06X} : BEQ +
    LDA.b #$01 : STA.l ${COLL_AFTER_VEL:06X}
  +
  LDA.b $30 : ORA.b $31 : STA.l ${COLL_DYX_NZ:06X}
  LDA.l ${CNT_COLL:06X} : INC A : STA.l ${CNT_COLL:06X}
  RTL
org ${STUB_VEL_DRAG:06X}
  PHB : PHK : PLB
  REP #$20
  LDA.b $20 : CLC : ADC.w $0B7E : STA.b $20
  LDA.b $22 : CLC : ADC.w $0B7C : STA.b $22
  SEP #$20
  LDA.b $20 : SEC : SBC.b $00 : STA.b $30
  LDA.b $22 : SEC : SBC.b $01 : STA.b $31
  LDA.l ${CNT_VEL_DRAG:06X} : INC A : STA.l ${CNT_VEL_DRAG:06X}
  PLB
  RTL
org ${STUB_INDOOR_CAM:06X}
  LDA.b $40 : STA.l ${CAPTURED_CAM_40:06X}
  LDA.b $41 : STA.l ${CAPTURED_CAM_41:06X}
  RTL
org $06F2AA
  LDA.l ${CNT_ROLLER_FROM_LINK:06X} : INC A : STA.l ${CNT_ROLLER_FROM_LINK:06X}
  RTL
org $06F121
  LDA.l ${CNT_ROLLER_TO_LINK:06X} : INC A : STA.l ${CNT_ROLLER_TO_LINK:06X}
  RTL
org ${STUB_CANCEL_DASH:06X} : RTL
org ${STUB_RESET_SWIM:06X} : RTL
org ${STUB_DASH_DUST:06X}
  STA.l ${LAST_DUST_A:06X}
  LDA.l ${CNT_DUST:06X} : INC A : STA.l ${CNT_DUST:06X}
  RTL
org ${STUB_LINK_TRANSFORM:06X} : RTL
org ${STUB_COLOR_SUB:06X} : RTL
org $06E400 : RTL
org $008781 : RTL
org $3A8300 : RTL
org $3A8310 : RTL

; Cross-file labels referenced by Sprites/Objects/deku_leaf.asm
RootNexus_Device_Long:
RootNexus_Device_Prep:
RocsCape_TryDekuFlowerUpdraft:
  RTL

org ${STUB_SFX2_PAN:06X}
  STA.l ${LAST_SFX2:06X}
  LDA.l ${CNT_SFX2:06X} : INC A : STA.l ${CNT_SFX2:06X}
  RTL

org ${STUB_POOF:06X}
  LDA.l ${CNT_POOF:06X} : INC A : STA.l ${CNT_POOF:06X}
  RTL

org ${STUB_SPARKLE:06X}
  LDA.l ${CNT_SPARKLE:06X} : INC A : STA.l ${CNT_SPARKLE:06X}
  RTL

org ${STUB_ADD_BOMB:06X}
  LDA.l ${CNT_BOMB:06X} : INC A : STA.l ${CNT_BOMB:06X}
  RTL

org ${STUB_MOOSH_END:06X}
  STZ.b $5D
  LDA.l ${CNT_MOOSH_END:06X} : INC A : STA.l ${CNT_MOOSH_END:06X}
  RTL

; Assemble real Items/tap_roll.asm (includes $079C36 hook)
incsrc "{ROOT / 'Items/tap_roll.asm'}"

; Assemble real Bank $35 Masks/deku_mask.asm helpers
org $358000
incsrc "{folder / 'deku_b35.asm'}"

; Assemble real Bank $36 ZoraSwim_TileBehavior_SeaCurrent
org $36F000
incsrc "{folder / 'zora_sea.asm'}"

; Assemble real Bank $3A Masks/mask_routines.asm hover routines
org $3AA000
incsrc "{folder / 'mask_pal.asm'}"
incsrc "{folder / 'mask_hover_slice.asm'}"

; Assemble real Bank $34 GetOverworldTileType
org $34C000
incsrc "{folder / 'sky_tt.asm'}"

; Assemble real Bank $31 Sprites/Objects/deku_leaf.asm
org $318000
incsrc "{folder / 'check_on.asm'}"
incsrc "{ROOT / 'Sprites/Objects/deku_leaf.asm'}"

; Assemble real Bank $32 Sprites/Objects/deku_flower_gfx.asm NMI uploader
org $32B000
incsrc "{folder / 'deku_flower_nmi.asm'}"
"""
    )

    sym_path = folder / "deku_hover_fixture.sym"
    res = subprocess.run(
        ["asar", "--no-title-check", f"--symbols-path={sym_path}", "--symbols=wla", str(asm), str(rom_path)],
        capture_output=True,
        text=True,
        errors="replace",
        cwd=str(ROOT),
    )
    if res.returncode != 0:
        raise AssertionError(f"Asar failed:\nSTDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}")

    syms: dict[str, int] = {}
    for line in sym_path.read_text().splitlines():
        m = re.match(r"^([0-9A-Fa-f]{2}):([0-9A-Fa-f]{4})\s+(\S+)$", line.strip())
        if m:
            syms[m.group(3)] = (int(m.group(1), 16) << 16) | int(m.group(2), 16)
    return rom_path.read_bytes(), syms


def _run_jsl(
    lib: C.CDLL,
    rom: bytes,
    syms: dict[str, int],
    addr: int,
    *,
    a: int = 0,
    x: int = 0,
    y: int = 0,
    m16: bool = False,
    x16: bool = False,
    dbr: int = 0x7E,
    setup=None,
) -> tuple[Fixture, dict[str, int]]:
    fx = Fixture(lib, rom, syms)
    fx.stubs.clear()
    try:
        if setup:
            setup(fx)
        fx.cpu.dp = 0x0000
        fx.cpu.db = dbr
        fx.cpu.e = False
        fx.cpu.mf = not m16
        fx.cpu.xf = not x16
        fx.cpu.a = a & (0xFFFF if m16 else 0xFF)
        fx.cpu.x = x & (0xFFFF if x16 else 0xFF)
        fx.cpu.y = y & (0xFFFF if x16 else 0xFF)
        # Push synthetic RTL return $00:0000 -> returns to $00:0001
        fx.ram[0x01FF] = 0x00
        fx.ram[0x01FE] = 0x00
        fx.ram[0x01FD] = 0x00
        fx.cpu.sp = 0x01FC
        fx.cpu.k = (addr >> 16) & 0xFF
        fx.cpu.pc = addr & 0xFFFF
        for _ in range(10000):
            if fx.cpu.k == 0x00 and fx.cpu.pc == 0x0001:
                break
            lib.cpu_runOpcode(fx.p)
        else:
            raise AssertionError(f"JSL ${addr:06X} did not return (stuck at ${fx.cpu.k:02X}:{fx.cpu.pc:04X})")
        regs = {
            "a": fx.cpu.a,
            "x": fx.cpu.x,
            "y": fx.cpu.y,
            "c": int(fx.cpu.c),
            "z": int(fx.cpu.z),
            "sp": fx.cpu.sp,
        }
        return fx, regs
    finally:
        lib.cpu_free(fx.p)


def _run_jsr(
    lib: C.CDLL,
    rom: bytes,
    syms: dict[str, int],
    addr: int,
    *,
    a: int = 0,
    x: int = 0,
    y: int = 0,
    dbr: int = 0x7E,
    setup=None,
) -> tuple[Fixture, dict[str, int]]:
    fx = Fixture(lib, rom, syms)
    fx.stubs.clear()
    try:
        if setup:
            setup(fx)
        fx.cpu.dp = 0x0000
        fx.cpu.db = dbr
        fx.cpu.e = False
        fx.cpu.mf = True
        fx.cpu.xf = True
        fx.cpu.a = a & 0xFF
        fx.cpu.x = x & 0xFF
        fx.cpu.y = y & 0xFF
        ret_pc = 0x1E00
        fx.ram[0x01FF] = ((ret_pc - 1) >> 8) & 0xFF
        fx.ram[0x01FE] = (ret_pc - 1) & 0xFF
        fx.cpu.sp = 0x01FD
        fx.cpu.k = (addr >> 16) & 0xFF
        fx.cpu.pc = addr & 0xFFFF
        for _ in range(10000):
            if fx.cpu.k == ((addr >> 16) & 0xFF) and fx.cpu.pc == ret_pc:
                break
            lib.cpu_runOpcode(fx.p)
        else:
            raise AssertionError(f"JSR ${addr:06X} did not return (stuck at ${fx.cpu.k:02X}:{fx.cpu.pc:04X})")
        regs = {
            "a": fx.cpu.a & 0xFF,
            "x": fx.cpu.x & 0xFF,
            "y": fx.cpu.y & 0xFF,
            "c": int(fx.cpu.c),
            "z": int(fx.cpu.z),
            "sp": fx.cpu.sp,
        }
        return fx, regs
    finally:
        lib.cpu_free(fx.p)


class DekuFlowerHoverCpuTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory(prefix="oos_deku_hover_")
        cls.work_dir = Path(cls._tmp.name)
        cls.lib = build_cpu_lib(cls.work_dir)
        cls.rom, cls.syms = _assemble_combined_fixture(cls.work_dir)

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()

    # ------------------------------------------------------------------
    # 1. P1 Bugfix: Preemptive A-burrow vs Dash (X=2) & Grab (X=3) Guard
    # ------------------------------------------------------------------

    def test_taproll_hook_suppresses_dash_and_grab_for_deku_on_flower(self) -> None:
        entry = self.syms["Test_Call_079C36"]
        for x_ability in (2, 3):
            with self.subTest(ability_x=x_ability):
                def setup(fx: Fixture) -> None:
                    fx.ram[0x02B2] = 0x01  # Deku Link
                    fx.ram[0x0071] = 0x01  # Standing on Deku Flower
                    fx.ram[0x00F6] = 0x80  # Fresh A-press
                    fx.ram[0x003B] = 0x80  # Pretend dirty $3B before abort

                fx, regs = _run_jsl(self.lib, self.rom, self.syms, entry, a=0x01, x=x_ability, dbr=0x07, setup=setup)
                self.assertEqual(fx.ram[HIT_9C4C & 0xFFFF], 1, "Must jump cleanly to $079C4C abort")
                self.assertEqual(fx.ram[HIT_VANILLA_9C3B & 0xFFFF], 0, "Must NOT execute vanilla Dash/Grab")
                self.assertEqual(fx.ram[0x003B], 0, "$079C4C must clear $3B")
                self.assertEqual(fx.ram[0x00F6], 0x80, "Must preserve $F6 bit 7 for Sprite_DekuLeaf_Main")
                self.assertEqual(regs["sp"], 0x01FF, "Stack must balance cleanly")

    def test_taproll_hook_preserves_signs_chests_and_off_flower_deku(self) -> None:
        entry = self.syms["Test_Call_079C36"]
        # Signs (X=4), Chests (X=5), Lift (X=1) on flower MUST fall through with A preserved
        for x_ability in (1, 4, 5):
            with self.subTest(on_flower_x=x_ability):
                def setup(fx: Fixture) -> None:
                    fx.ram[0x02B2] = 0x01
                    fx.ram[0x0071] = 0x01

                fx, _ = _run_jsl(self.lib, self.rom, self.syms, entry, a=0x05, x=x_ability, dbr=0x07, setup=setup)
                self.assertEqual(fx.ram[HIT_VANILLA_9C3B & 0xFFFF], 1)
                self.assertEqual(fx.ram[HIT_9C4C & 0xFFFF], 0)
                self.assertEqual(fx.ram[CAPTURED_A & 0xFFFF], 0x05)

        # Deku Link OFF flower ($71=0) with X=2/X=3 MUST pass through normally
        for x_ability in (2, 3):
            with self.subTest(off_flower_x=x_ability):
                def setup(fx: Fixture) -> None:
                    fx.ram[0x02B2] = 0x01
                    fx.ram[0x0071] = 0x00

                fx, _ = _run_jsl(self.lib, self.rom, self.syms, entry, a=0x03, x=x_ability, dbr=0x07, setup=setup)
                self.assertEqual(fx.ram[HIT_VANILLA_9C3B & 0xFFFF], 1)
                self.assertEqual(fx.ram[HIT_9C4C & 0xFFFF], 0)
                self.assertEqual(fx.ram[CAPTURED_A & 0xFFFF], 0x03)

    # ------------------------------------------------------------------
    # 2. Sprites/Objects/deku_leaf.asm: Same-frame Fallback + Chained Updraft
    # ------------------------------------------------------------------

    def _place_deku_on_flower(self, fx: Fixture, slot: int = 0) -> None:
        # Place Link and flower slot at identical world coordinates (224, 208)
        fx.ram[0x0022] = 0xE0
        fx.ram[0x0023] = 0x00
        fx.ram[0x0020] = 0xD0
        fx.ram[0x0021] = 0x00
        fx.ram[0x0D10 + slot] = 0xE0
        fx.ram[0x0D30 + slot] = 0x00
        fx.ram[0x0D00 + slot] = 0xD0
        fx.ram[0x0D20 + slot] = 0x00
        fx.ram[0x0FD8] = 0xE0  # SprCachedX lo
        fx.ram[0x0FD9] = 0x00  # SprCachedX hi
        fx.ram[0x0FDA] = 0xD0  # SprCachedY lo
        fx.ram[0x0FDB] = 0x00  # SprCachedY hi
        fx.ram[0x0E20 + slot] = 0x77
        fx.ram[0x0DD0 + slot] = 0x09
        fx.ram[0x008A] = 0x2D  # OW $2D (not $3D Whirlpool)
        fx.ram[0x02B2] = 0x01  # Deku Link

    def test_deku_leaf_same_frame_dash_and_wall_grab_fallback(self) -> None:
        main_addr = self.syms["WaitForPlayer"]

        # Case A: same-frame $5D=$11 Dash race with all stale latches dirty
        def setup_dash(fx: Fixture) -> None:
            self._place_deku_on_flower(fx)
            fx.ram[0x005D] = 0x11
            fx.ram[0x005E] = 0x04
            fx.ram[0x0372] = 0x01
            fx.ram[0x0374] = 0x20
            fx.ram[0x02F1] = 0x40
            fx.ram[0x036C] = 0x02
            fx.ram[0x0306] = 0x02
            fx.ram[0x0050] = 0x01
            fx.ram[0x003B] = 0x80
            fx.ram[0x00F6] = 0x80  # fresh A-press

        fx, _ = _run_jsr(self.lib, self.rom, self.syms, main_addr, x=0, dbr=0x31, setup=setup_dash)
        self.assertEqual(fx.ram[0x004B], 0x0C, "Must enter hidden burrow state ($4B=$0C)")
        for addr in (0x005D, 0x005E, 0x0372, 0x0374, 0x02F1, 0x036C, 0x0306):
            self.assertEqual(fx.ram[addr], 0, f"Dash latch ${addr:04X} must be cleared")
        self.assertEqual(fx.ram[0x0050] & 0x01, 0)
        self.assertEqual(fx.ram[0x003B] & 0x80, 0)

        # Case B: same-frame $0376=1 Wall/Bush Grab race ($5D==0!)
        def setup_grab(fx: Fixture) -> None:
            self._place_deku_on_flower(fx)
            fx.ram[0x005D] = 0x00
            fx.ram[0x0376] = 0x01
            fx.ram[0x036C] = 0x03
            fx.ram[0x0306] = 0x03
            fx.ram[0x030A] = 0x02
            fx.ram[0x030B] = 0x04
            fx.ram[0x030D] = 0x01
            fx.ram[0x0050] = 0x01
            fx.ram[0x003B] = 0x80
            fx.ram[0x00F6] = 0x80

        fx, _ = _run_jsr(self.lib, self.rom, self.syms, main_addr, x=0, dbr=0x31, setup=setup_grab)
        self.assertEqual(fx.ram[0x004B], 0x0C, "Must burrow cleanly on same-frame wall-grab race")
        for addr in (0x0376, 0x036C, 0x0306, 0x030A, 0x030B, 0x030D):
            self.assertEqual(fx.ram[addr], 0, f"Wall-grab latch ${addr:04X} must be cleared")

        # Case C: steady wall-grab ($0376=1 with $F6=0, no new A-press) MUST NOT burrow
        def setup_steady_grab(fx: Fixture) -> None:
            self._place_deku_on_flower(fx)
            fx.ram[0x0376] = 0x01
            fx.ram[0x00F6] = 0x00

        fx, _ = _run_jsr(self.lib, self.rom, self.syms, main_addr, x=0, dbr=0x31, setup=setup_steady_grab)
        self.assertEqual(fx.ram[0x004B], 0x00, "Steady wall-grab without A-press must NOT burrow")
        self.assertEqual(fx.ram[0x0376], 0x01)

    def test_chained_flower_updraft_boost_and_latch(self) -> None:
        main_addr = self.syms["WaitForPlayer"]

        # Gliding ($5D=$0A, $70=1, FallTimer=$60 < $E0) over fresh second flower -> updraft boost!
        def setup_midflight(fx: Fixture) -> None:
            self._place_deku_on_flower(fx, slot=1)
            fx.ram[0x005D] = 0x0A
            fx.ram[0x0070] = 0x01
            fx.ram[0x005C] = 0x60
            fx.ram[0x0024] = 0x08
            fx.ram[0x0025] = 0x01
            fx.ram[0x0DB0 + 1] = 0x00  # SprMiscB fresh

        fx, _ = _run_jsr(self.lib, self.rom, self.syms, main_addr, x=1, dbr=0x31, setup=setup_midflight)
        self.assertEqual(fx.ram[0x005C], deku_flight("HoverTime"), "Chained updraft must refresh FallTimer to the hover time")
        self.assertEqual(fx.ram[0x0024], deku_flight("HoverZ"), "Chained updraft must lift LinkZ to the hover height")
        self.assertEqual(fx.ram[0x0025], 0x00, "Chained updraft must clear LinkZH")
        self.assertEqual(fx.ram[CNT_SFX2 & 0xFFFF], 1, "Must queue SFX2.$21 updraft whoosh")
        self.assertEqual(fx.ram[LAST_SFX2 & 0xFFFF], 0x21)
        self.assertEqual(fx.ram[0x0DB0 + 1], 0x01, "Must latch SprMiscB=1 (max 1 boost per flight)")

        # Second frame hovering over SAME flower (SprMiscB=1) -> NO second boost!
        def setup_latched(fx: Fixture) -> None:
            setup_midflight(fx)
            fx.ram[0x0DB0 + 1] = 0x01

        fx2, _ = _run_jsr(self.lib, self.rom, self.syms, main_addr, x=1, dbr=0x31, setup=setup_latched)
        self.assertEqual(fx2.ram[0x005C], 0x60, "Latched flower must NOT re-boost same flight")
        self.assertEqual(fx2.ram[CNT_SFX2 & 0xFFFF], 0)

        # Launch origin guard: FallTimer=$F0 (>= $E0) must NOT trigger spurious updraft SFX
        def setup_origin_guard(fx: Fixture) -> None:
            setup_midflight(fx)
            fx.ram[0x005C] = 0xF0

        fx3, _ = _run_jsr(self.lib, self.rom, self.syms, main_addr, x=1, dbr=0x31, setup=setup_origin_guard)
        self.assertEqual(fx3.ram[0x005C], 0xF0, "Must not boost while FallTimer >= $E0")
        self.assertEqual(fx3.ram[CNT_SFX2 & 0xFFFF], 0)

    # ------------------------------------------------------------------
    # 3. Snappy Deku Launch + Deep Water / Spike / Sea Current Immunity
    # ------------------------------------------------------------------

    def test_snappy_deku_launch_preserves_moosh(self) -> None:
        wings_addr = self.syms["DekuLaunch_EnsureLaunchWings"]
        swish_addr = self.syms["DekuLaunch_CheckSwishSfx"]
        apex_addr = self.syms["DekuLaunch_TryApexHover"]

        # Deku fresh launch ($5D=$0A, $02B2=1, $031D=0) sets $031D=$09, $3D=$04, $0362=$0363=$24
        def setup_deku_launch(f: Fixture) -> None:
            f.ram[0x02B2] = 0x01
            f.ram[0x005D] = 0x0A

        fx, _ = _run_jsl(self.lib, self.rom, self.syms, wings_addr, setup=setup_deku_launch)
        self.assertEqual(fx.ram[0x0070], 0x02)
        self.assertEqual(fx.ram[0x005C], 0xFF)
        self.assertEqual(fx.ram[0x031D], 0x09)
        self.assertEqual(fx.ram[0x003D], 0x04)
        self.assertEqual(fx.ram[0x0362], deku_flight("LaunchVel"))
        self.assertEqual(fx.ram[0x0363], deku_flight("LaunchVel"))

        # Moosh ($02B2=$07) untouched
        def setup_moosh_launch(f: Fixture) -> None:
            f.ram[0x02B2] = 0x07
            f.ram[0x005D] = 0x0A

        fx_m, _ = _run_jsl(self.lib, self.rom, self.syms, wings_addr, setup=setup_moosh_launch)
        self.assertEqual(fx_m.ram[0x0070], 0x00)
        self.assertEqual(fx_m.ram[0x031D], 0x00)

        # Swish SFX step check: $0A is C=1 for Deku, C=0 for Moosh; $04 is C=1 for Moosh
        _, r_deku = _run_jsl(self.lib, self.rom, self.syms, swish_addr, x=0x0A, setup=lambda f: f.ram.__setitem__(0x02B2, 0x01))
        _, r_moosh_0a = _run_jsl(self.lib, self.rom, self.syms, swish_addr, x=0x0A, setup=lambda f: f.ram.__setitem__(0x02B2, 0x07))
        _, r_moosh_04 = _run_jsl(self.lib, self.rom, self.syms, swish_addr, x=0x04, setup=lambda f: f.ram.__setitem__(0x02B2, 0x07))
        self.assertEqual(r_deku["c"], 1)
        self.assertEqual(r_moosh_0a["c"], 0)
        self.assertEqual(r_moosh_04["c"], 1)

        # Apex hover transition: Deku enters hover (C=1, Z=$12, $70=1, $4D=0), Moosh returns C=0
        def setup_deku_apex(fx_a: Fixture) -> None:
            fx_a.ram[0x02B2] = 0x01
            fx_a.ram[0x004D] = 0x02
            fx_a.ram[0x0029] = 0xF8

        fx_ap, r_ap = _run_jsl(self.lib, self.rom, self.syms, apex_addr, setup=setup_deku_apex)
        self.assertEqual(r_ap["c"], 1)
        self.assertEqual(fx_ap.ram[0x031D], 0x0B)
        self.assertEqual(fx_ap.ram[0x0324], 0x01)
        self.assertEqual(fx_ap.ram[0x0070], 0x01)
        self.assertEqual(fx_ap.ram[0x005C], deku_flight("HoverTime"))
        self.assertEqual(fx_ap.ram[0x0024], deku_flight("HoverZ"))
        self.assertEqual(fx_ap.ram[0x004D], 0x00)
        self.assertEqual(fx_ap.ram[0x0029], 0x00)

        fx_map, r_map = _run_jsl(
            self.lib, self.rom, self.syms, apex_addr, setup=lambda f: f.ram.__setitem__(0x02B2, 0x07)
        )
        self.assertEqual(r_map["c"], 0)
        self.assertEqual(fx_map.ram[0x031D], 0x00)

    def test_hover_immunity_over_deep_water_spikes_and_sea_currents(self) -> None:
        dw_addr = self.syms["DekuHover_TileBehavior_DeepWater"]
        sp_addr = self.syms["DekuHover_TileBehavior_SpikeFloor"]
        sc_addr = self.syms["ZoraSwim_TileBehavior_SeaCurrent"]

        # Deep Water: hovering skips $0341; grounded sets $0341
        def setup_dw(hovering: bool):
            def _s(fx: Fixture) -> None:
                fx.ram[0x005D] = 0x0A if hovering else 0x00
                fx.ram[0x0070] = 0x01 if hovering else 0x00
                fx.ram[0x000A] = 0x04
                fx.ram[0x000B] = 0x00
            return _s

        fx_h, _ = _run_jsl(self.lib, self.rom, self.syms, dw_addr, m16=True, x16=True, dbr=0x07, setup=setup_dw(True))
        fx_g, _ = _run_jsl(self.lib, self.rom, self.syms, dw_addr, m16=True, x16=True, dbr=0x07, setup=setup_dw(False))
        self.assertEqual(fx_h.ram[0x0341], 0x00, "Hovering must NOT flag Deep Water $0341")
        self.assertEqual(fx_g.ram[0x0341], 0x04, "Grounded must still flag Deep Water $0341")

        # Spike Floor: hovering returns $0080 (safe); grounded reads $0403 & $0080 (=0)
        _, r_sph = _run_jsl(self.lib, self.rom, self.syms, sp_addr, m16=True, x16=True, dbr=0x07, setup=setup_dw(True))
        _, r_spg = _run_jsl(self.lib, self.rom, self.syms, sp_addr, m16=True, x16=True, dbr=0x07, setup=setup_dw(False))
        self.assertEqual(r_sph["a"], 0x0080, "Hovering must bypass Spike Floor damage")
        self.assertEqual(r_spg["a"], 0x0000, "Grounded must still take Spike Floor damage")

        # Sea Current: hovering skips $03F1 & $0341; grounded sets both
        fx_sch, _ = _run_jsl(
            self.lib, self.rom, self.syms, sc_addr, a=0x1000, m16=True, x16=True, dbr=0x07, setup=setup_dw(True)
        )
        fx_scg, _ = _run_jsl(
            self.lib, self.rom, self.syms, sc_addr, a=0x1000, m16=True, x16=True, dbr=0x07, setup=setup_dw(False)
        )
        self.assertEqual(fx_sch.ram[0x03F2], 0x00)
        self.assertEqual(fx_sch.ram[0x0341], 0x00)
        self.assertEqual(fx_scg.ram[0x03F2], 0x10)
        self.assertEqual(fx_scg.ram[0x0341], 0x04)

    def test_hover_passes_water_edge_tile02_but_blocks_cliffs_and_grounded(self) -> None:
        ow_tt_addr = self.syms["DekuHover_FilterWaterEdge"]

        def run_case(tile8: int, tiletype: int, hovering: bool, *, indoors: int = 0, area: int = 0x2D) -> int:
            def setup_tile(fx: Fixture) -> None:
                fx.ram[0x001B] = indoors
                fx.ram[0x008A] = area
                fx.ram[0x005D] = 0x0A if hovering else 0x00
                fx.ram[0x0070] = 0x01 if hovering else 0x00
                fx.ram[0x0006] = tile8 & 0xFF
                fx.ram[0x0007] = (tile8 >> 8) & 0xFF

            _, regs = _run_jsl(
                self.lib,
                self.rom,
                self.syms,
                ow_tt_addr,
                a=tiletype,
                m16=False,
                x16=False,
                dbr=0x07,
                setup=setup_tile,
            )
            return regs["a"] & 0xFF

        # Water-bank shoreline Tile8s ($01C6..$01D5 with TileType $02) become passable ($00) while hovering
        for tile8 in (0x01C6, 0x01C8, 0x01CC, 0x01D5, 0x1DC8, 0x5DCC):
            self.assertEqual(
                run_case(tile8, 0x02, hovering=True),
                0x00,
                f"Hovering over water-edge Tile8 ${tile8:04X} (type $02) must pass as $00",
            )
            self.assertEqual(
                run_case(tile8, 0x02, hovering=False),
                0x02,
                f"Grounded walk at water-edge Tile8 ${tile8:04X} must keep solid $02",
            )

        # Top water-bank lip Tile8 ($01CE with TileType $1A/$1B on 0x31D) passes as $00 while hovering, keeps cliffs ($01B6) solid
        for tt in (0x1A, 0x1B):
            self.assertEqual(run_case(0x1DCE, tt, hovering=True), 0x00)
            self.assertEqual(run_case(0x1DCE, tt, hovering=False), tt)
            self.assertEqual(run_case(0x01B6, tt, hovering=True), tt)

        # Deku Village ($A8/$A9) island shoreline Tile8 ($0142) passes ONLY outdoors on $A8/$A9 while hovering
        for area in (0xA8, 0xA9):
            self.assertEqual(run_case(0x0142, 0x02, hovering=True, area=area), 0x00)
            self.assertEqual(run_case(0x0142, 0x02, hovering=False, area=area), 0x02)
        self.assertEqual(run_case(0x0142, 0x02, hovering=True, area=0x2D), 0x02)
        self.assertEqual(run_case(0x0142, 0x02, hovering=True, indoors=1, area=0xA8), 0x02)

        # Cliffs/walls/houses ($0114, $00C8) and TileType $01 stay solid while hovering
        for tile8, tt in ((0x0114, 0x02), (0x00C8, 0x02), (0x01C8, 0x01)):
            self.assertEqual(
                run_case(tile8, tt, hovering=True),
                tt,
                f"Hovering at solid Tile8 ${tile8:04X} (type ${tt:02X}) must keep collision",
            )

    # ------------------------------------------------------------------
    # 4. Masks/mask_routines.asm: Hover Loop, Single-Tap Bomb, Pit Slip, Seam
    # ------------------------------------------------------------------

    def test_hover_loop_clears_splash_and_uses_single_tap_bomb(self) -> None:
        hover_addr = self.syms["DekuLink_HoverBasedOnInput"]

        # Held Y ($F0=$40) with $F4=0 must NOT drop bomb, and MUST clear $0351 shallow splash
        def setup_held(fx: Fixture) -> None:
            fx.ram[0x005D] = 0x0A
            fx.ram[0x0070] = 0x01
            fx.ram[0x005C] = 0x80
            fx.ram[0x0351] = 0x01  # stale shallow water splash
            fx.ram[0x00F0] = 0x40  # Y held
            fx.ram[0x00F4] = 0x00  # NOT freshly pressed

        fx, _ = _run_jsl(self.lib, self.rom, self.syms, hover_addr, setup=setup_held)
        self.assertEqual(fx.ram[0x0351], 0x00, "Hovering must suppress shallow-water splash $0351")
        self.assertEqual(fx.ram[CNT_BOMB & 0xFFFF], 0, "Held Y ($F0) must NOT spam bombs")

        # Fresh Y tap ($F4=$40) drops exactly 1 bomb
        def setup_tap(fx_t: Fixture) -> None:
            setup_held(fx_t)
            fx_t.ram[0x00F4] = 0x40

        fx2, _ = _run_jsl(self.lib, self.rom, self.syms, hover_addr, setup=setup_tap)
        self.assertEqual(fx2.ram[CNT_BOMB & 0xFFFF], 1, "Fresh Y tap ($F4) must drop 1 bomb")

        # Screen-seam CancelBeforeTransition cleanly resets hover Z, state, and spin latches
        trans_addr = self.syms["DekuLink_CancelBeforeTransition"]

        def setup_seam(fx_s: Fixture) -> None:
            fx_s.ram[0x005D] = 0x0A
            fx_s.ram[0x0070] = 0x01
            fx_s.ram[0x0024] = 0x12
            fx_s.ram[0x0324] = 0x01
            fx_s.ram[0x031C] = 0x04
            fx_s.ram[0x031D] = 0x0B
            fx_s.ram[0x0027] = 0x05
            fx_s.ram[0x0028] = 0x05

        fx_s, _ = _run_jsl(self.lib, self.rom, self.syms, trans_addr, dbr=0x07, setup=setup_seam)
        self.assertEqual(fx_s.ram[0x005D], 0x00)
        self.assertEqual(fx_s.ram[0x0070], 0x00)
        self.assertEqual(fx_s.ram[0x0324], 0x00)
        self.assertEqual(fx_s.ram[0x031C], 0x00)
        self.assertEqual(fx_s.ram[0x031D], 0x00)
        self.assertEqual(fx_s.ram[0x0024], 0xFF)
        self.assertEqual(fx_s.ram[0x0025], 0xFF)
        self.assertEqual(fx_s.ram[0x0029], 0xFF)
        self.assertEqual(fx_s.ram[0x002C], 0x00)
        self.assertEqual(fx_s.ram[CNT_DUST & 0xFFFF], 0, "Transition cleanup must not spawn landing dust")
        self.assertEqual(fx_s.ram[0x0027], 0x00)
        self.assertEqual(fx_s.ram[0x0028], 0x00)

    def test_mm_hover_speed_order_warnings_and_accelerating_drop(self) -> None:
        hover_addr = self.syms["DekuLink_HoverBasedOnInput"]
        dw_addr = self.syms["DekuHover_TileBehavior_DeepWater"]
        sp_addr = self.syms["DekuHover_TileBehavior_SpikeFloor"]

        def step_jsl(
            fx: Fixture,
            addr: int,
            *,
            m16: bool = False,
            x16: bool = False,
            dbr: int = 0x3A,
        ) -> dict[str, int]:
            fx.cpu.dp = 0x0000
            fx.cpu.db = dbr
            fx.cpu.e = False
            fx.cpu.mf = not m16
            fx.cpu.xf = not x16
            fx.ram[0x01FF] = 0x00
            fx.ram[0x01FE] = 0x00
            fx.ram[0x01FD] = 0x00
            fx.cpu.sp = 0x01FC
            fx.cpu.k = (addr >> 16) & 0xFF
            fx.cpu.pc = addr & 0xFFFF
            for _ in range(10000):
                if fx.cpu.k == 0x00 and fx.cpu.pc == 0x0001:
                    break
                self.lib.cpu_runOpcode(fx.p)
            else:
                raise AssertionError(f"JSL ${addr:06X} did not return")
            return {"a": fx.cpu.a}

        # 1. Cardinal speed (~1.5 px/f alternating +1/+2 via $1A&1) vs Diagonal (1 px/axis = 1.41 px/f)
        #    AND verifies VelDrag executes BEFORE CardinalCollision with cleared $0B7C..$0B7F.
        def run_hover_frames(f0_mask: int, frames: int, fall_start: int = 0xC0) -> Fixture:
            fx = Fixture(self.lib, self.rom, self.syms)
            fx.stubs.clear()
            fx.ram[0x005D] = 0x0A
            fx.ram[0x0070] = 0x01
            fx.ram[0x005C] = fall_start
            fx.ram[0x0024] = 0x16
            fx.ram[0x0025] = 0x00
            fx.ram[0x0022] = 0x00
            fx.ram[0x0023] = 0x01  # LinkX = $0100
            fx.ram[0x0020] = 0x00
            fx.ram[0x0021] = 0x01  # LinkY = $0100
            fx.ram[0x00F0] = f0_mask
            for fc in range(frames):
                fx.ram[0x001A] = fc
                step_jsl(fx, hover_addr, dbr=0x3A)
            return fx

        fx_card = run_hover_frames(0x01, 10)  # Hold Right for 10 frames: 5*(1+2) = 15 px
        dx_card = (fx_card.ram[0x0022] | (fx_card.ram[0x0023] << 8)) - 0x0100
        self.assertEqual(dx_card, 15, "Cardinal hover speed must advance 15 px in 10 frames (1.5 px/f)")
        self.assertEqual(fx_card.ram[0x002F], 0x06)
        self.assertEqual(fx_card.ram[0x0040], 0x01, "High byte $40 must cache LinkY high ($21) for indoor camera")
        self.assertEqual(fx_card.ram[0x0041], 0x01, "High byte $41 must cache LinkX high ($23) for indoor camera")
        self.assertEqual(bytes(fx_card.ram[0x0B7C:0x0B80]), b"\x00\x00\x00\x00", "Must clear $0B7C..$0B7F after apply")
        self.assertEqual(fx_card.ram[COLL_AFTER_VEL & 0xFFFF], 1, "Link_HandleVelocityAndSandDrag must precede collision")
        self.assertNotEqual(fx_card.ram[COLL_DYX_NZ & 0xFFFF], 0, "$30/$31 must be nonzero entering CardinalCollision")

        fx_diag = run_hover_frames(0x05, 10)  # Hold Right+Down for 10 frames: 10 px X, 10 px Y
        dx_diag = (fx_diag.ram[0x0022] | (fx_diag.ram[0x0023] << 8)) - 0x0100
        dy_diag = (fx_diag.ram[0x0020] | (fx_diag.ram[0x0021] << 8)) - 0x0100
        self.assertEqual((dx_diag, dy_diag), (10, 10), "Diagonal hover must advance 1 px/axis (1.41 px/f)")

        # 2. MM 3-phase altitude hold + audio warning cadence:
        #    Phase 1 ($50..$FE): no SFX2.$21; Phase 2a ($20..$4F): SFX2.$21 on %16==0; Phase 2b (<$20): SFX2.$21 on %8==0
        fx_p1 = run_hover_frames(0x00, 1, fall_start=0x82)  # $82 -> $81 (not %64)
        self.assertEqual((fx_p1.ram[0x005C], fx_p1.ram[0x0024], fx_p1.ram[0x012E]), (0x81, 0x16, 0x00))

        fx_p2a = run_hover_frames(0x00, 1, fall_start=0x31)  # $31 -> $30 (%16==0 -> warning + sink)
        self.assertEqual((fx_p2a.ram[0x005C], fx_p2a.ram[0x0024], fx_p2a.ram[0x012E]), (0x30, 0x15, 0x21))

        fx_p2b = run_hover_frames(0x00, 1, fall_start=0x19)  # $19 -> $18 (%8==0 -> urgent + sink)
        self.assertEqual((fx_p2b.ram[0x005C], fx_p2b.ram[0x0024], fx_p2b.ram[0x012E]), (0x18, 0x15, 0x21))

        # 3. Fast accelerating Z gravity drop (manual B cancel from Z=$16 AND FallTimer=1->0 from Z=$0E)
        #    Must drop smoothly via $70=$03 / $4D=$02, remain protected while Z>0, then land in <=9 frames with dust + thud!
        for label, init_ft, init_z, f0 in (("manual_B", 0xA0, 0x16, 0x80), ("timeout", 0x01, 0x0E, 0x00)):
            with self.subTest(drop_mode=label):
                fx = Fixture(self.lib, self.rom, self.syms)
                fx.stubs.clear()
                fx.ram[0x005D] = 0x0A
                fx.ram[0x0070] = 0x01
                fx.ram[0x005C] = init_ft
                fx.ram[0x0024] = init_z
                fx.ram[0x0025] = 0x00
                fx.ram[0x00F0] = f0
                step_jsl(fx, hover_addr, dbr=0x3A)
                self.assertEqual(fx.ram[0x0070], 0x03, f"{label}: drop must enter DekuFloating=$03")
                self.assertEqual(fx.ram[0x004D], 0x02, f"{label}: drop must set airborne $4D=$02")
                self.assertEqual(fx.ram[0x0029], 0xE0, f"{label}: initial drop vel must be $E0 (-2 px/f)")
                self.assertEqual(fx.ram[0x012F], 0x23, f"{label}: drop release cues SFX3.$23")
                self.assertEqual(fx.ram[0x0024], init_z, f"{label}: must NOT 1-frame snap Z to 0 on trigger")

                # Verify DeepWater & SpikeFloor immunity remain active while still airborne in $70=$03!
                fx.ram[0x000A] = 0x04
                step_jsl(fx, dw_addr, m16=True, x16=True, dbr=0x07)
                self.assertEqual(fx.ram[0x0341], 0x00, f"{label}: airborne drop must still skip deep water")
                r_sp = step_jsl(fx, sp_addr, m16=True, x16=True, dbr=0x07)
                self.assertEqual(r_sp["a"], 0x0080, f"{label}: airborne drop must still bypass spikes")

                # Release B and tick until landing (must land in <= 10 frames vs >300 old slow fall!)
                fx.ram[0x00F0] = 0x00
                fx.ram[0x012E] = 0x00
                z_trace = [fx.ram[0x0024]]
                frames_to_land = 0
                for _ in range(12):
                    frames_to_land += 1
                    step_jsl(fx, hover_addr, dbr=0x3A)
                    if fx.ram[0x0070] == 0x00:
                        break
                    z_trace.append(fx.ram[0x0024])
                self.assertEqual(fx.ram[0x0070], 0x00, f"{label}: failed to land within 12 frames ({z_trace})")
                self.assertLessEqual(frames_to_land, 9, f"{label}: drop took too long ({frames_to_land}f)")
                self.assertTrue(all(b < a for a, b in zip(z_trace, z_trace[1:])), f"{label}: Z must monotonically fall: {z_trace}")
                self.assertEqual(fx.ram[CNT_DUST & 0xFFFF], 1, f"{label}: touchdown must spawn DashDust $1E")
                self.assertEqual(fx.ram[LAST_DUST_A & 0xFFFF], 0x1E)
                self.assertEqual(fx.ram[0x012E], 0x21, f"{label}: touchdown must play SFX2.$21 thud")
                self.assertEqual((fx.ram[0x005D], fx.ram[0x004D]), (0x00, 0x00))
                self.assertEqual((fx.ram[0x0024], fx.ram[0x0025], fx.ram[0x0029]), (0xFF, 0xFF, 0xFF))

    def test_pit_slip_skip_and_static_ow_uw_hooks(self) -> None:
        pit_addr = self.syms["DekuLink_SkipPitSlip"]
        _, r_h = _run_jsl(self.lib, self.rom, self.syms, pit_addr, setup=lambda f: f.ram.__setitem__(0x005D, 0x0A))
        _, r_g = _run_jsl(self.lib, self.rom, self.syms, pit_addr, setup=lambda f: f.ram.__setitem__(0x005D, 0x05))
        self.assertEqual(r_h["a"] & 0xFF, 0x00)
        self.assertEqual(r_h["z"], 1, "Hovering ($5D=$0A) must return Z=1 to skip pit slip")
        self.assertEqual(r_g["z"], 1, "Vanilla pit state $05 must still match CMP #$05 (Z=1)")

        src = (ROOT / "Masks/mask_routines.asm").read_text()
        for hook_addr in ("$07C729", "$07BCEE", "$07BECC", "$07C903"):
            self.assertIn(f"org {hook_addr}", src, f"Missing pit-slip hook at {hook_addr}")
        self.assertIn("LDA.b DekuFloating : BEQ +", src, "Missing LinkMain_FrameHook anti-stuck guard")

    def test_roller_damage_hook_skips_high_hover_and_burrowed_preserves_ground(self) -> None:
        roller_addr = self.syms["DekuHover_RollerCheckDamage"]

        def run_case(*, link_state: int = 0, floating: int = 0, z: int = 0, mask: int = 1, hide: int = 0) -> tuple[Fixture, dict[str, int]]:
            def setup(fx: Fixture) -> None:
                fx.ram[0x005D] = link_state
                fx.ram[0x0070] = floating
                fx.ram[0x0024] = z
                fx.ram[0x02B2] = mask
                fx.ram[0x004B] = hide
                fx.ram[0x0DF0 + 2] = 0x37  # SprTimerA[slot=2]
            return _run_jsl(self.lib, self.rom, self.syms, roller_addr, x=2, dbr=0x05, setup=setup)

        # Hovering high (Z >= $0C): skips damage, returns SprTimerA[X]
        fx_hi, r_hi = run_case(link_state=0x0A, floating=1, z=0x0C)
        self.assertEqual((fx_hi.ram[CNT_ROLLER_FROM_LINK & 0xFFFF], fx_hi.ram[CNT_ROLLER_TO_LINK & 0xFFFF]), (0, 0))
        self.assertEqual(r_hi["a"] & 0xFF, 0x37)

        # Hovering low (Z = $0B < $0C): resumes ground contact damage
        fx_lo, r_lo = run_case(link_state=0x0A, floating=1, z=0x0B)
        self.assertEqual((fx_lo.ram[CNT_ROLLER_FROM_LINK & 0xFFFF], fx_lo.ram[CNT_ROLLER_TO_LINK & 0xFFFF]), (1, 1))
        self.assertEqual(r_lo["a"] & 0xFF, 0x37)

        # Burrowed inside Deku Flower (mask=1, $4B=$0C): skips damage
        fx_bur, r_bur = run_case(mask=1, hide=0x0C)
        self.assertEqual((fx_bur.ram[CNT_ROLLER_FROM_LINK & 0xFFFF], fx_bur.ram[CNT_ROLLER_TO_LINK & 0xFFFF]), (0, 0))
        self.assertEqual(r_bur["a"] & 0xFF, 0x37)

        # Grounded Deku (mask=1, $4B=0) and non-Deku hidden ($4B=$0C, mask=0): takes damage
        fx_gnd, _ = run_case(mask=1, hide=0x00)
        self.assertEqual((fx_gnd.ram[CNT_ROLLER_FROM_LINK & 0xFFFF], fx_gnd.ram[CNT_ROLLER_TO_LINK & 0xFFFF]), (1, 1))
        fx_non, _ = run_case(mask=0, hide=0x0C)
        self.assertEqual((fx_non.ram[CNT_ROLLER_FROM_LINK & 0xFFFF], fx_non.ram[CNT_ROLLER_TO_LINK & 0xFFFF]), (1, 1))

    def test_hover_and_moosh_cache_pre_move_high_bytes_for_quadrant_camera(self) -> None:
        hover_addr = self.syms["DekuLink_HoverBasedOnInput"]

        # Place Link at ($01FF, $02FF) with stale $40/$41=0 and move Right+Down across
        # a 256px indoor quadrant boundary ($01FF -> $0200, $02FF -> $0300).
        # HandleIndoorCameraAndDoors MUST observe pre-move high bytes $40=$02, $41=$01!
        def setup_cross(fx: Fixture) -> None:
            fx.ram[0x005D] = 0x0A
            fx.ram[0x0070] = 0x01
            fx.ram[0x005C] = 0x80
            fx.ram[0x0024] = 0x16
            fx.ram[0x0022] = 0xFF
            fx.ram[0x0023] = 0x01  # LinkX = $01FF
            fx.ram[0x0020] = 0xFF
            fx.ram[0x0021] = 0x02  # LinkY = $02FF
            fx.ram[0x0040] = 0x00  # stale high bytes before frame
            fx.ram[0x0041] = 0x00
            fx.ram[0x00F0] = 0x05  # Right + Down (diagonal +1/+1)

        fx, _ = _run_jsl(self.lib, self.rom, self.syms, hover_addr, dbr=0x3A, setup=setup_cross)
        self.assertEqual(fx.ram[0x0023], 0x02, "LinkX high byte must advance to $02")
        self.assertEqual(fx.ram[0x0021], 0x03, "LinkY high byte must advance to $03")
        self.assertEqual(fx.ram[CAPTURED_CAM_40 & 0xFFFF], 0x02, "Pre-move LinkYH must be cached in $40 for camera")
        self.assertEqual(fx.ram[CAPTURED_CAM_41 & 0xFFFF], 0x01, "Pre-move LinkXH must be cached in $41 for camera")

        # Verify Moosh_AirStateTick .state_flutter applies the same $40/$41 pre-move cache
        moosh_src = (ROOT / "Masks/form_abilities.asm").read_text()
        self.assertIn("LDA.b $21 : STA.b $40", moosh_src, "Moosh flutter must cache $21 -> $40 before camera")
        self.assertIn("LDA.b $23 : STA.b $41", moosh_src, "Moosh flutter must cache $23 -> $41 before camera")

    def test_indoor_deku_leaf_prep_sets_sprdefl_bit7_overworld_preserves(self) -> None:
        prep_addr = self.syms["Sprite_DekuLeaf_Prep"]

        def setup_prep(indoors: int):
            def _s(fx: Fixture) -> None:
                fx.ram[0x001B] = indoors
                fx.ram[0x008A] = 0x2D  # non-whirlpool area
                fx.ram[0x0CAA + 3] = 0x04  # existing SprDefl bits
            return _s

        fx_in, _ = _run_jsl(self.lib, self.rom, self.syms, prep_addr, x=3, dbr=0x31, setup=setup_prep(1))
        self.assertEqual(fx_in.ram[0x0CAA + 3], 0x84, "Indoor Deku Flower must set SprDefl bit 7 to survive quadrant spawn")

        fx_ow, _ = _run_jsl(self.lib, self.rom, self.syms, prep_addr, x=3, dbr=0x31, setup=setup_prep(0))
        self.assertEqual(fx_ow.ram[0x0CAA + 3], 0x04, "Overworld Deku Flower must preserve SprDefl without bit 7")

    def test_deku_leaf_nmi_upload_defers_during_door_transition_submodules(self) -> None:
        nmi_addr = self.syms["DekuLeaf_NmiUpload"]

        # Mid-transition ($10=$07, $11=$02): must fast-exit without flipping DekuLeaf_VramState $80 -> $81
        def setup_nmi(submod: int):
            def _s(fx: Fixture) -> None:
                fx.ram[0x0010] = 0x07
                fx.ram[0x0011] = submod
                fx.ram[0x0ADC] = 0x00
                fx.ram[0x0ADD] = 0x10
                # DekuLeaf_VramState is at $7F57F5 -> offset 0x157F5 in 128KB WRAM
                fx.ram[0x157F5] = 0x80
            return _s

        fx_mid, _ = _run_jsl(self.lib, self.rom, self.syms, nmi_addr, x16=True, dbr=0x00, setup=setup_nmi(0x02))
        self.assertEqual(fx_mid.ram[0x157F5], 0x80, "NMI uploader must defer while $11 != 0 (dungeon door transition)")

        # Settled gameplay ($10=$07, $11=$00): runs Stage 1 and advances DekuLeaf_VramState $80 -> $81
        fx_ok, _ = _run_jsl(self.lib, self.rom, self.syms, nmi_addr, x16=True, dbr=0x00, setup=setup_nmi(0x00))
        self.assertEqual(fx_ok.ram[0x157F5], 0x81, "NMI uploader must advance Stage 1 ($80 -> $81) once $11 == 0")

    # ------------------------------------------------------------------
    # 5. Overworld/sky_tile_types.asm: Deku Swamp Bog Tile8 $0153 -> $08
    # ------------------------------------------------------------------

    def test_swamp_bog_tile8_override_scoped_strictly_to_deku_swamp(self) -> None:
        tt_addr = self.syms["SkyTileType"]

        for area in (0x2E, 0xA8, 0xA9):
            with self.subTest(swamp_area=f"0x{area:02X}"):
                def setup_sw(fx: Fixture, a=area) -> None:
                    fx.ram[0x001B] = 0x00  # outdoors
                    fx.ram[0x008A] = a

                _, r = _run_jsl(self.lib, self.rom, self.syms, tt_addr, x=0x0153, m16=True, x16=True, setup=setup_sw)
                self.assertEqual(r["a"] & 0xFF, 0x08, f"Tile8 $0153 on $0x{area:02X} must map to $08 Deep Water")

        # The palace bush and indoor tiles retain their native solid type.
        for label, area, indoors in (("ow2d", 0x2D, 0), ("palace_bush", 0x2F, 0), ("indoors_a8", 0xA8, 1)):
            with self.subTest(non_swamp=label):
                def setup_other(fx: Fixture, a=area, ind=indoors) -> None:
                    fx.ram[0x001B] = ind
                    fx.ram[0x008A] = a

                _, r = _run_jsl(self.lib, self.rom, self.syms, tt_addr, x=0x0153, m16=True, x16=True, setup=setup_other)
                self.assertEqual(r["a"] & 0xFF, 0x02, f"Tile8 $0153 on {label} must keep vanilla $02")


class DekuHoverMathAndStagingTests(unittest.TestCase):
    def test_physics_constants_and_slot2_vram_rules(self) -> None:
        self.assertEqual(stage_spots.MAX_HOVER_FLIGHT_PX, 255)
        self.assertEqual(stage_spots.DEFAULT_MARGIN_PX, 64)
        self.assertIn(0x91, stage_spots.SLOT2_CONFLICT_SPRITES)  # StalfosKnight D2 $7F
        for safe_spr in (0x14, 0x86, 0xA0, 0xF1, 0xF2):
            self.assertNotIn(safe_spr, stage_spots.SLOT2_CONFLICT_SPRITES)

    def test_live_and_integrated_spot_budgets_and_phase_parity(self) -> None:
        for mode in ("live", "integrated"):
            spots = stage_spots.build_spots(mode)
            self.assertGreaterEqual(len(spots), 13)
            ids = set()
            for s in spots:
                self.assertNotIn(s.spot_id, ids)
                ids.add(s.spot_id)
                self.assertEqual(s.phases, (1, 2), f"{s.spot_id} must keep Day+Night parity")
                dist_px = max(abs(s.land_x - s.launch_x), abs(s.land_y - s.launch_y)) * 16
                self.assertGreater(dist_px, 0)
                self.assertLessEqual(
                    dist_px + stage_spots.DEFAULT_MARGIN_PX,
                    stage_spots.MAX_HOVER_FLIGHT_PX,
                    f"{s.spot_id} ({dist_px}px) exceeds safe margin budget",
                )

    def test_dungeon_blueprint_and_live_rom_guard(self) -> None:
        bp = {b.spot_id: b for b in stage_spots.build_dungeon_blueprint()}
        self.assertEqual(bp["d2_room5f_sw_pit_lesson"].status, "recommended")
        self.assertTrue(bp["d2_room5f_sw_pit_lesson"].slot2_safe)
        self.assertEqual(bp["d2_room4e_north_chest_pit"].status, "recommended")
        self.assertTrue(bp["d2_room4e_north_chest_pit"].slot2_safe)
        self.assertEqual(bp["d2_room7f_excluded_stalfos_slot2"].status, "excluded")
        self.assertFalse(bp["d2_room7f_excluded_stalfos_slot2"].slot2_safe)
        self.assertEqual(bp["sop_excluded_sequence_and_theme"].status, "excluded")
        self.assertEqual(bp["soc_excluded_peg_switches_and_oam"].status, "excluded")

        for forbidden in (
            Path("/tmp/Oracle-of-Secrets.yazeproj/rom"),
            Path("/tmp/Roms/oos168.sfc"),
            Path("/tmp/DevBuilds/test.sfc"),
        ):
            with self.assertRaises(RuntimeError):
                stage_spots._guard_output_path(forbidden)


if __name__ == "__main__":
    unittest.main()

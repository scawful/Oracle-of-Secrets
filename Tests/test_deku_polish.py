#!/usr/bin/env python3
"""Compiled 65816 CPU unit tests & art contract checks for Deku Polish:
  1. Majora's Mask Spinning Deku Flower Hover Wings (Masks/deku_mask.asm +
     Horse_NmiUpload tail chain in Masks/horse_sparse_runtime.asm +
     Data/graphics/items/deku_flower_wings.4bpp)
  2. Deku Flower ($77, Sprites/Objects/deku_leaf.asm) burrow/approach/launch
     pulse, multi-flower $71 safety, 4-leaf Region C launch burst, and $3D
     Whirlpool preservation
  3. Deku Scrub NPCs ($A0, Sprites/NPCs/deku_scrub.asm) + cleaned Sheet 0x33
     (Data/graphics/spr33.txt) Butler & Princess 2-frame out-of-phase idle
     animations and Withered ($F2) preservation

Executes real Asar-assembled 65816 bytes on Lakesnes' CPU core.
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
for p in (TESTS_DIR, ROOT / "Scripts" / "Generate"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from _lakesnes_cache import find_lakesnes as _cache_find_lakesnes, load_lakesnes_lib  # noqa: E402
from d4_compiled_fight_check import Cpu, Fixture  # noqa: E402
import build_deku_wings_art as wings_art  # noqa: E402
import build_deku_npcs_sheet as npcs_art  # noqa: E402


def find_lakesnes() -> Path:
    path = _cache_find_lakesnes(root=ROOT, required=True)
    assert path is not None
    return path


def build_cpu_lib(work_dir: Path) -> C.CDLL:
    del work_dir
    lib = load_lakesnes_lib(root=ROOT, cpu_cls=Cpu)
    assert lib is not None
    return lib

# Stubbed vanilla SNES routines
STUB_OAM_A = 0x0DBA80
STUB_OAM_B = 0x0DBA84
STUB_OAM_C = 0x0DBA88
STUB_PREP_OAM = 0x06E416
STUB_DEFER_OAM = 0x06F864
STUB_POOF_GARNISH = 0x05AB9C
STUB_SPARKLE_GARNISH = 0x058008
STUB_CANT_PASS = 0x1EF4F3
STUB_SOLICITED_MSG = 0x05E1A7
STUB_UNCOND_MSG = 0x05E219
STUB_CHECK_ACTIVE = 0x06E400
STUB_COLOR_SUB = 0x35F7E0
STUB_JUMP_TABLE = 0x008781
STUB_RESET_GFX = 0x3A8100
STUB_SFX2_PAN = 0x0DBB7C


def _assemble_fixture(folder: Path) -> tuple[bytes, dict[str, int]]:
    folder.mkdir(parents=True, exist_ok=True)
    image = bytearray(b"\xFF" * 0x2C0000)

    def put_rom(snes_addr: int, data: bytes):
        pc = ((snes_addr >> 16) & 0x7F) * 0x8000 + (snes_addr & 0x7FFF)
        image[pc:pc + len(data)] = data

    # Preimages asserted by Masks/horse_form.asm & Masks/horse_sparse_runtime.asm
    put_rom(0x008A0C, bytes.fromhex("A0 00 41 8C 16 21"))
    put_rom(0x008B5C, bytes.fromhex("A2 00 04 8E 05 43 A9 01 8D 0B 42"))
    put_rom(0x08A41B, bytes.fromhex("A5 72 91 90 C8"))
    put_rom(0x0DA191, bytes.fromhex("A0 00 A5 11"))

    rom_path = folder / "deku_fixture.sfc"
    rom_path.write_bytes(image)

    # Extract only the Deku bank-$35 block of Masks/deku_mask.asm (up to assert pc() <= $35F800)
    # so we don't need Bank 07 LinkItem_DekuMask symbols, while assembling the exact unmodified
    # DekuWings_NmiUpload, DekuWings_DrawHoverOam, and DekuFlowerWingsGfx bytes!
    deku_mask_lines = (ROOT / "Masks/deku_mask.asm").read_text().splitlines()
    cut_idx = next(i for i, ln in enumerate(deku_mask_lines) if ln.strip().startswith("org $07A64B"))
    deku_b35_asm = folder / "deku_b35.asm"
    deku_b35_asm.write_text(deku_flight_defines() + "\n".join(deku_mask_lines[:cut_idx]) + "\n")

    # Minimal CheckIfPlayerIsOn matching Sprites/Objects/minecart.asm:1242 verbatim
    minecart_lines = (ROOT / "Sprites/Objects/minecart.asm").read_text().splitlines()
    chk_start = next(i for i, ln in enumerate(minecart_lines) if ln.strip() == "CheckIfPlayerIsOn:")
    chk_end = next(i for i in range(chk_start + 1, len(minecart_lines)) if minecart_lines[i].strip() == "}")
    check_on_src = "\n".join(minecart_lines[chk_start:chk_end + 1])

    # Extract real Mask_LoadSp7PaletteTimed and DekuLink_SpinOrRecoil from Masks/mask_routines.asm
    mr_lines = (ROOT / "Masks/mask_routines.asm").read_text().splitlines()
    def _extract_mr_block(label: str) -> str:
        st = next(i for i, ln in enumerate(mr_lines) if ln.strip() == label)
        dp, en = 0, st
        for i in range(st, len(mr_lines)):
            dp += mr_lines[i].count("{") - mr_lines[i].count("}")
            if dp == 0 and i > st and "}" in mr_lines[i]:
                en = i
                break
        return "\n".join(mr_lines[st:en + 1])

    # Real A4 origin capture shared by Mirror_TryToWarp and the $3D Whirlpool
    sq_lines = (ROOT / "Overworld/special_overworld_quality.asm").read_text().splitlines()
    sq_st = next(i for i, ln in enumerate(sq_lines) if ln.strip() == "AbyssVortex_CaptureOrigin:")
    sq_en = next(i for i in range(sq_st + 2, len(sq_lines)) if sq_lines[i].strip() == "}")
    capture_origin_src = "\n".join(sq_lines[sq_st:sq_en + 1])

    mask_pal_helper = _extract_mr_block("Mask_LoadSp7PaletteTimed:")
    deku_spin_or_recoil = _extract_mr_block("DekuLink_SpinOrRecoil:")

    asm = folder / "deku_fixture.asm"
    asm.write_text(f"""lorom
!DEBUG = 0
!LOG_SPRITES = 0
!DISABLE_ITEMS = 0
!DISABLE_OVERWORLD = 0
!ENABLE_HORSE_FORM = 1
!ENABLE_HORSE_PARK_ANYWHERE = 0
!ENABLE_OCARINA_SONG_TINT = 0

macro sprite_log_begin(name, flag)
endmacro
macro sprite_log_end(name, flag)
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
macro GotoAction(a)
  LDA.b #<a> : STA.w SprAction, X
endmacro
macro ShowSolicitedMessage(msg)
  LDA.b #(<msg>&$FF) : LDY.b #(<msg>>>8) : JSL Sprite_ShowSolicitedMessage
endmacro
macro ShowUnconditionalMessage(msg)
  LDA.b #(<msg>&$FF) : LDY.b #(<msg>>>8) : JSL Sprite_ShowMessageUnconditional
endmacro

; Shared symbols matching Core/symbols.asm, Core/link.asm & Masks/all_masks.asm
!CurrentMask = $02B2
LinkFaceDir = $2F
FallTimer = $5C
DekuFloating = $70
DekuHover = $71
FrameCounter = $1A
AreaIndex = $8A
SongFlag = $FE
SideQuestProg = $7EF3D7
SideQuestProg2 = $7EF3D8
Crystals = $7EF37A
InCutScene = $7E0FFC
struct TimeState $7EC000
  .SubColor: skip 2
endstruct

Sprite_DekuLeaf = $77
Sprite_DekuScrubNPCs = $A0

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

; Horse WRAM symbols (for Horse_NmiUpload tail chain verification)
Horse_Marker = $7E1EDE
Horse_State = $7E1EE0
Horse_JumpTimer = $7E1EE1
Horse_JumpCooldown = $7E1EE2
Horse_JumpDir = $7E1EE3
Horse_JumpZ = $7E1EE4
Horse_AnimTimer = $7E1EE5
Horse_Frame = $7E1EE6
Horse_UploadedFrame = $7E1EE7
Horse_NpcActive = $7E1EE8
Horse_NpcFrame = $7E1EE9
Horse_NpcUploadedFrame = $7E1EEA
Horse_PalLoaded = $7E1EEB
Horse_DismountCooldown = $7E1EEC
Horse_HasAnchor = $7E1EED
Horse_JumpStep = $7E1EEE
Horse_PushTimer = $7E1EEF
Horse_JumpStartX = $7E1EF0
Horse_JumpStartY = $7E1EF2
Horse_JumpEndX = $7E1EF4
Horse_JumpEndY = $7E1EF6
Horse_AnchorX = $7E1EF8
Horse_AnchorY = $7E1EFA
Horse_NpcSlot = $7E1EFC
Horse_InteractDelay = $7E1EFD
DekuLeaf_VramState = $7F57F5
DekuLeaf_LastArea = $7F57F6
DekuLeaf_LastInd = $7F57F7

OAM_AllocateFromRegionA = ${STUB_OAM_A:06X}
OAM_AllocateFromRegionB = ${STUB_OAM_B:06X}
OAM_AllocateFromRegionC = ${STUB_OAM_C:06X}
Sprite_PrepOamCoord = ${STUB_PREP_OAM:06X}
Sprite_OAM_AllocateDeferToPlayer = ${STUB_DEFER_OAM:06X}
Sprite_SpawnPoofGarnish = ${STUB_POOF_GARNISH:06X}
Sprite_SpawnSparkleGarnish = ${STUB_SPARKLE_GARNISH:06X}
Sprite_PlayerCantPassThrough = ${STUB_CANT_PASS:06X}
Sprite_ShowSolicitedMessage = ${STUB_SOLICITED_MSG:06X}
Sprite_ShowMessageUnconditional = ${STUB_UNCOND_MSG:06X}
Sprite_CheckActive = ${STUB_CHECK_ACTIVE:06X}
ColorSubEffect = ${STUB_COLOR_SUB:06X}
ResetToLinkGraphics = ${STUB_RESET_GFX:06X}
Link_ReceiveItem = ${STUB_RESET_GFX:06X}
SpriteSFX_QueueSFX2WithPan = ${STUB_SFX2_PAN:06X}

; Vanilla JumpTableLocal ($008781): M=8, X=8, A=index; stack = [ret_lo, ret_hi, ret_bank]
org ${STUB_JUMP_TABLE:06X}
JumpTableLocal:
  REP #$20
  AND.w #$00FF : ASL A : STA.b $0A
  SEP #$20
  PLA : STA.b $0C
  PLA : STA.b $0D
  PLA : STA.b $0E
  REP #$20
  LDA.b $0C : INC A : CLC : ADC.b $0A : STA.b $0C
  LDA.b [$0C] : STA.b $0C
  SEP #$20
  JML [$000C]

Horse_RanchActorsSafe:
  SEC : RTL

Horse_AnimBgShouldSkip:
  CLC : RTL

; Synthetic LoadDayNightPaletteEffect matching Overworld/time_system.asm ABI (M=16, X=16):
; writes raw word outdoors at daytime/indoors/pause, or halves brightness at night hour $14 outdoors.
org $30FE20
LoadDayNightPaletteEffect:
  PHA
  SEP #$20
  LDA.b $1B : BNE .raw
  LDA.b $10 : CMP.b #$05 : BCC .raw : CMP.b #$12 : BCS .raw
  LDA.l $7EE000 : CMP.b #$14 : BNE .raw
    REP #$20 : PLA
    AND.w #$7BDE : LSR A
    STA.l $7EC300, X
    RTL
.raw
  REP #$20 : PLA
  STA.l $7EC300, X
  RTL

; Synthetic $0DA40B / $0DA435 pose capture targets for DekuLink_SpinOrRecoil tests
DekuPose_OutY   = $7E1F10
DekuPose_OutStep = $7E1F11
DekuPose_Path   = $7E1F12 ; 1=$0DA40B (.spin), 2=$0DA435 (.pose)
org $0DA40B
  TYA : STA.l DekuPose_OutY
  LDA.b $02 : STA.l DekuPose_OutStep
  LDA.b #$01 : STA.l DekuPose_Path
  RTL
org $0DA435
  TYA : STA.l DekuPose_OutY
  LDA.b $02 : STA.l DekuPose_OutStep
  LDA.b #$02 : STA.l DekuPose_Path
  RTL

; Moosh air/hover stubs if DekuLink_SpinOrRecoil takes Moosh branch
Moosh_SelectAirPose:
  LDY.b #$1C
Moosh_SelectHoverFrame:
  RTL

; Cross-file labels referenced by Sprites/Objects/deku_leaf.asm
RootNexus_Device_Long:
RootNexus_Device_Prep:
RocsCape_TryDekuFlowerUpdraft:
  RTL

; Bank $3A DekuLink_SpinOrRecoil slice
org $3A8000
{deku_spin_or_recoil}

; Real Overworld/special_overworld_quality.asm AbyssVortex_CaptureOrigin (A4)
SpecialOverworld_VortexWorld = $7EC138
org $3A9000
{capture_origin_src}

; Bank $35: real Masks/deku_mask.asm Bank-$35 code + Data/graphics/items/deku_flower_wings.4bpp
org $35F000
{mask_pal_helper}
incsrc "{deku_b35_asm.as_posix()}"

; Bank $31: real Sprites/Objects/deku_leaf.asm & Sprites/NPCs/deku_scrub.asm + CheckIfPlayerIsOn
org $318000
{check_on_src}
incsrc "{(ROOT / 'Sprites/Objects/deku_leaf.asm').as_posix()}"
incsrc "{(ROOT / 'Sprites/NPCs/deku_scrub.asm').as_posix()}"

; Bank $32: real Sprites/Objects/deku_flower_gfx.asm (MM Deku Flower VRAM streamer + 512B art)
org $328000
incsrc "{(ROOT / 'Sprites/Objects/deku_flower_gfx.asm').as_posix()}"

; Bank $53: real Masks/horse_sparse_runtime.asm (to test Horse_NmiUpload -> DekuWings_NmiUpload chain!)
org $538000
HorseGraphics:
  fillbyte $00 : fill 512
HorseItemRestore:
  fillbyte $00 : fill 384
HorseRanchRestore:
  fillbyte $00 : fill 1024
HorseNpcTail:
  fillbyte $00 : fill 512
!Horse_MagicMarker = $4852
!Horse_MaskId = $09
!Horse_FrameCount = 19
!Horse_NpcHeadOffset = 0
HorseFrame_GroupPointers:
  fillbyte $00 : fill 256
HorseFrame_Count:
  fillbyte $06 : fill 20
Horse_DmaRider:
Horse_DmaPart4Narrow:
  RTS
incsrc "{(ROOT / 'Masks/horse_sparse_runtime.asm').as_posix()}"
""")

    res = subprocess.run(
        ["asar", "--no-title-check", "--fix-checksum=off", "--symbols=wla",
         f"-I{ROOT}", f"-I{ROOT / 'Masks'}",
         str(asm), str(rom_path)],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
    )
    assert res.returncode == 0, f"asar failed:\n{res.stdout}\n{res.stderr}"
    labels = {
        m[3]: int(m[1] + m[2], 16)
        for m in re.finditer(r"(?m)^([\da-fA-F]{2}):([\da-fA-F]{4}) (\S+)$", rom_path.with_suffix(".sym").read_text())
    }
    return rom_path.read_bytes(), labels


class DekuFixture(Fixture):
    def __init__(self, lib, rom: bytes, labels: dict[str, int]):
        super().__init__(lib, rom, labels)
        self.stubs = {
            STUB_OAM_A: "oam_a",
            STUB_OAM_B: "oam_b",
            STUB_OAM_C: "oam_c",
            STUB_PREP_OAM: "prep_oam",
            STUB_DEFER_OAM: "defer_oam",
            STUB_POOF_GARNISH: "poof",
            STUB_SPARKLE_GARNISH: "sparkle",
            STUB_CANT_PASS: "cant_pass",
            STUB_SOLICITED_MSG: "sol_msg",
            STUB_UNCOND_MSG: "uncond_msg",
            STUB_CHECK_ACTIVE: "check_active",
            STUB_COLOR_SUB: "color_sub",
            STUB_RESET_GFX: "reset_gfx",
            STUB_SFX2_PAN: "sfx2",
        }
        self.sfx2: list[int] = []
        self.oam_allocs: list[tuple[str, int, int, int]] = []
        self._oam_b_off = 0x0180
        self._oam_c_off = 0x0000
        self._oam_a_off = 0x0060
        self._oam_defer_off = 0x0080
        self.poof_count = 0
        self.sparkle_count = 0
        self.cant_pass_count = 0
        self.solicited_msgs: list[int] = []
        self.prep_oam_onscreen = True
        self.prep_oam_sx = 120
        self.prep_oam_sy = 100
        self.hw_regs: dict[int, int] = {
            0x2116: 0, 0x2117: 0,
            0x4302: 0, 0x4303: 0, 0x4304: 0x7E,
            0x4305: 0, 0x4306: 0,
        }
        self.vram = bytearray(0x10000)
        self.dma_transfers: list[tuple[int, int, int, bytes]] = []

    def write(self, a: int, v: int):
        bank, lo = a >> 16, a & 0xFFFF
        if (bank & 0x7F) < 0x40 and lo in (0x2116, 0x2117, 0x4302, 0x4303, 0x4304, 0x4305, 0x4306, 0x420B):
            if lo == 0x420B:
                if v & 0x01:
                    vram_word = self.hw_regs[0x2116] | (self.hw_regs[0x2117] << 8)
                    src_lo = self.hw_regs[0x4302] | (self.hw_regs[0x4303] << 8)
                    src_bank = self.hw_regs[0x4304]
                    src24 = (src_bank << 16) | src_lo
                    length = self.hw_regs[0x4305] | (self.hw_regs[0x4306] << 8)
                    if length == 0:
                        length = 0x10000
                    payload = bytearray(length)
                    for i in range(length):
                        payload[i] = self.read(src24 + i)
                    vram_byte = (vram_word * 2) & 0xFFFF
                    for i in range(length):
                        self.vram[(vram_byte + i) & 0xFFFF] = payload[i]
                    self.dma_transfers.append((vram_word, src24, length, bytes(payload)))
                    new_src = (src_lo + length) & 0xFFFF
                    self.hw_regs[0x4302] = new_src & 0xFF
                    self.hw_regs[0x4303] = new_src >> 8
                    self.hw_regs[0x4305] = 0
                    self.hw_regs[0x4306] = 0
                    new_vw = (vram_word + length // 2) & 0xFFFF
                    self.hw_regs[0x2116] = new_vw & 0xFF
                    self.hw_regs[0x2117] = new_vw >> 8
                return
            self.hw_regs[lo] = v & 0xFF
            return
        super().write(a, v)

    def read(self, a: int) -> int:
        bank, lo = a >> 16, a & 0xFFFF
        if (bank & 0x7F) < 0x40 and lo in self.hw_regs:
            return self.hw_regs[lo]
        return super().read(a)

    def _alloc_region(self, region: str, off: int, size: int) -> int:
        low_addr = 0x0800 + off
        hi_addr = 0x0A20 + (off >> 2)
        self.ram[0x90] = low_addr & 0xFF
        self.ram[0x91] = low_addr >> 8
        self.ram[0x92] = hi_addr & 0xFF
        self.ram[0x93] = hi_addr >> 8
        self.oam_allocs.append((region, size, low_addr, hi_addr))
        # Mimic vanilla $0DBB0A..$0DBB58 clobbering $0C..$0F and leaving Y non-zero!
        self.ram[0x0C] = 0x55
        self.ram[0x0D] = 0xAA
        self.ram[0x0E] = size & 0xFF
        self.ram[0x0F] = 0x00
        self.cpu.y = 0x90
        return off + size

    def _handle_stub(self, kind: str) -> None:
        if kind == "oam_a":
            size = self.cpu.a & 0xFF
            self._oam_a_off = self._alloc_region("A", self._oam_a_off, size)
        elif kind == "oam_b":
            size = self.cpu.a & 0xFF
            self._oam_b_off = self._alloc_region("B", self._oam_b_off, size)
        elif kind == "oam_c":
            size = self.cpu.a & 0xFF
            self._oam_c_off = self._alloc_region("C", self._oam_c_off, size)
        elif kind == "defer_oam":
            self._oam_defer_off = self._alloc_region("D", self._oam_defer_off, 16)
        elif kind == "prep_oam":
            sx = self.prep_oam_sx & 0xFFFF
            sy = self.prep_oam_sy & 0xFFFF
            self.ram[0x00] = sx & 0xFF
            self.ram[0x01] = sx >> 8
            self.ram[0x02] = sy & 0xFF
            self.ram[0x03] = sy >> 8
            self.cpu.c = not self.prep_oam_onscreen
        elif kind == "poof":
            self.poof_count += 1
        elif kind == "sparkle":
            self.sparkle_count += 1
        elif kind == "cant_pass":
            self.cant_pass_count += 1
        elif kind == "sol_msg":
            msg = (self.cpu.a & 0xFF) | ((self.cpu.y & 0xFF) << 8)
            self.solicited_msgs.append(msg)
            self.cpu.c = False
        elif kind == "check_active":
            self.cpu.c = True
        elif kind == "sfx2":
            self.sfx2.append(self.cpu.a & 0xFF)

    def close(self) -> None:
        if self.p:
            self.lib.cpu_free(self.p)
            self.p = None

    def run_jsl(self, name: str, *, a: int = 0, x: int = 0, y: int = 0,
                db: int = 0x00, mf: bool = True, xf: bool = True, limit: int = 40000) -> int:
        addr = self.labels[name]
        self.cpu.a = a
        self.cpu.x = x
        self.cpu.y = y
        self.cpu.db = db
        self.cpu.mf = mf
        self.cpu.xf = xf
        self.cpu.k = addr >> 16
        self.cpu.pc = addr & 0xFFFF
        # Push synthetic RTL return $00:0000 (stop sentinel $000001)
        self.ram[0x01FF] = 0x00
        self.ram[0x01FE] = 0x00
        self.ram[0x01FD] = 0x00
        self.cpu.sp = 0x01FC
        steps = 0
        while steps < limit:
            pc24 = (self.cpu.k << 16) | self.cpu.pc
            if pc24 == 0x000001:
                return steps
            if pc24 in self.stubs:
                self._handle_stub(self.stubs[pc24])
                # Execute RTL from stub
                lo = self.ram[self.cpu.sp + 1]
                hi = self.ram[self.cpu.sp + 2]
                bk = self.ram[self.cpu.sp + 3]
                self.cpu.sp += 3
                ret = ((bk << 16) | (hi << 8) | lo) + 1
                self.cpu.k = (ret >> 16) & 0xFF
                self.cpu.pc = ret & 0xFFFF
                steps += 1
                continue
            self.lib.cpu_runOpcode(self.cpu)
            steps += 1
        raise AssertionError(f"{name} hit step limit ({limit}) at ${self.cpu.k:02X}:{self.cpu.pc:04X}")

    def read_oam_slots(self, low_addr: int, hi_addr: int, count: int) -> list[tuple[int, int, int, int, int]]:
        out = []
        for i in range(count):
            base = low_addr + i * 4
            out.append((
                self.ram[base],
                self.ram[base + 1],
                self.ram[base + 2],
                self.ram[base + 3],
                self.ram[hi_addr + i],
            ))
        return out


class DekuPolishTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = tempfile.TemporaryDirectory(prefix="oos_deku_test_")
        cls.lib = build_cpu_lib(Path(cls.tmp.name))
        cls.rom, cls.labels = _assemble_fixture(Path(cls.tmp.name) / "asm")

    @classmethod
    def tearDownClass(cls) -> None:
        cls.tmp.cleanup()

    def make_fx(self) -> DekuFixture:
        fx = DekuFixture(self.lib, self.rom, self.labels)
        self.addCleanup(fx.close)
        return fx

    # ------------------------------------------------------------------
    # 1. Deku Flower-Leaves Art & NMI Uploader (Bank $35 code + Bank $38 GFX)
    # ------------------------------------------------------------------
    def test_wings_art_binary_matches_generator_and_sp7_bounds(self):
        raw = wings_art.build_4bpp()
        self.assertEqual(len(raw), 1536)
        self.assertEqual((ROOT / "Data/graphics/items/deku_flower_wings.4bpp").read_bytes(), raw)
        # All 12 frames (6 Front/Back + 6 Side Profile) must be distinct
        frames = [raw[i * 128:(i + 1) * 128] for i in range(12)]
        self.assertEqual(len(set(frames)), 12)
        # Front/Back frames (0..5): stem anchors down into Deku Link's raised red gloves
        # (cols 12..15, rows 10..15) while keeping face-clearance cols 14..15 clear on rows 0..7.
        for name, rows in wings_art.FRONT_FRAMES:
            grid = wings_art.parse_grid(name, rows)
            grip_pixels = sum(1 for r in range(10, 16) for c in range(12, 16) if grid[r][c] != 0)
            self.assertGreaterEqual(grip_pixels, 10, f"{name}: missing bottom-inner stem grip pixels")
            face_intrusions = sum(1 for r in range(0, 8) for c in range(14, 16) if grid[r][c] != 0)
            self.assertEqual(face_intrusions, 0, f"{name}: blossom intrudes into face-clearance cols 14..15")
        # Side Profile frames (6..11): strictly ONE centered overhead flower (stem cols 7..10 down to row 15)
        # and S5 Flap-Down keeps Deku Link's snout/face cols 0..6 empty on rows 9..15.
        for name, rows in wings_art.SIDE_FRAMES:
            grid = wings_art.parse_grid(name, rows)
            stem_pixels = sum(1 for r in range(9, 16) for c in range(7, 11) if grid[r][c] != 0)
            self.assertGreaterEqual(stem_pixels, 12, f"{name}: missing centered overhead side stem pixels (cols 7..10)")
            if name == "side5_flap_down":
                face_left = sum(1 for r in range(9, 16) for c in range(0, 7) if grid[r][c] != 0)
                self.assertEqual(face_left, 0, f"{name}: drooping wing intrudes into snout/face cols 0..6 rows 9..15")

    def test_nmi_upload_fast_exits_when_not_deku_hovering(self):
        cases = [
            ("DekuFloating=0",     0, 0x01, 0x0A, 0x09),
            ("Dropped freefall=3", 3, 0x01, 0x0A, 0x09),
            ("Human mask=0",       1, 0x00, 0x0A, 0x09),
            ("Zora mask=2",        1, 0x02, 0x0A, 0x09),
            ("Moosh mask=7",       1, 0x07, 0x0A, 0x09),
            ("Non-hover state=0",  1, 0x01, 0x00, 0x09),
            ("Pause menu mod=$0E", 1, 0x01, 0x0A, 0x0E),
            ("Title mod=$00",      1, 0x01, 0x0A, 0x00),
        ]
        for label, flt, mask, state, mod in cases:
            with self.subTest(case=label):
                fx = self.make_fx()
                fx.ram[0x70] = flt
                fx.ram[0x02B2] = mask
                fx.ram[0x5D] = state
                fx.ram[0x10] = mod
                fx.hw_regs[0x4304] = 0x7E
                fx.hw_regs[0x4302] = 0x34
                fx.hw_regs[0x4303] = 0x12
                steps = fx.run_jsl("DekuWings_NmiUpload", x=0x1122, y=0x3344, db=0x00, mf=True, xf=False)
                self.assertEqual(fx.dma_transfers, [])
                self.assertEqual(fx.hw_regs[0x4304], 0x7E)
                self.assertEqual(fx.hw_regs[0x4302] | (fx.hw_regs[0x4303] << 8), 0x1234)
                self.assertEqual(fx.cpu.x, 0x1122)
                self.assertEqual(fx.cpu.y, 0x3344)
                if flt == 0:
                    self.assertLessEqual(steps, 4, "Fast-path when DekuFloating==0 should exit immediately")

    def test_nmi_upload_phase1_spin_and_phase2_flap_frames_and_dma_restore(self):
        expected_bin = (ROOT / "Data/graphics/items/deku_flower_wings.4bpp").read_bytes()
        # Verify BOTH Front/Back ($00 Up / $02 Down -> base 0) and Side Profile ($04 Left / $06 Right -> base 6)
        dir_banks = [
            ("Up",    0x00, 0),
            ("Down",  0x02, 0),
            ("Left",  0x04, 6),
            ("Right", 0x06, 6),
        ]
        # Phase 1: FallTimer >= $50 -> spin frames (0..3 or 6..9) via base + (($1A >> 1) & 3)
        for mod in (0x07, 0x09, 0x0B):
            for dir_name, dval, base in dir_banks:
                for frame_off in range(4):
                    with self.subTest(phase=1, module=f"${mod:02X}", dir=dir_name, frame=base + frame_off):
                        fx = self.make_fx()
                        fx.ram[0x70] = 1
                        fx.ram[0x02B2] = 0x01
                        fx.ram[0x5D] = 0x0A
                        fx.ram[0x10] = mod
                        fx.ram[0x2F] = dval
                        fx.ram[0x5C] = 0xC0 if frame_off != 0 else 0x50
                        fx.ram[0x1A] = frame_off * 2
                        fx.ram[0x0ADC] = 0x80
                        fx.ram[0x0ADD] = 0xA4
                        fx.run_jsl("DekuWings_NmiUpload", x=0xBEEF, y=0xCAFE, db=0x00, mf=True, xf=False)

                        self.assertEqual(len(fx.dma_transfers), 2)
                        top_vw, top_src, top_len, top_data = fx.dma_transfers[0]
                        bot_vw, bot_src, bot_len, bot_data = fx.dma_transfers[1]
                        self.assertEqual((top_vw, top_len), (0x4070, 64))
                        self.assertEqual((bot_vw, bot_len), (0x4170, 64))
                        self.assertEqual(top_src >> 16, 0x38)
                        self.assertEqual(bot_src >> 16, 0x38)
                        exp_idx = base + frame_off
                        exp_frame = expected_bin[exp_idx * 128:(exp_idx + 1) * 128]
                        self.assertEqual(top_data, exp_frame[:64])
                        self.assertEqual(bot_data, exp_frame[64:128])
                        self.assertEqual(bytes(fx.vram[0x80E0:0x8120]), exp_frame[:64])
                        self.assertEqual(bytes(fx.vram[0x82E0:0x8320]), exp_frame[64:128])
                        self.assertEqual(fx.hw_regs[0x4304], 0x7E)
                        self.assertEqual(fx.hw_regs[0x4302] | (fx.hw_regs[0x4303] << 8), 0xA480)
                        self.assertEqual(fx.cpu.x, 0xBEEF)
                        self.assertEqual(fx.cpu.y, 0xCAFE)
                        self.assertTrue(fx.cpu.mf)
                        self.assertFalse(fx.cpu.xf)

        # Phase 2a ($20..$4F): 4-frame cadence Flap-Up (base+4) <-> Flap-Down (base+5)
        for dir_name, dval, base in dir_banks:
            for fall_timer in (0x4F, 0x38, 0x20):
                for fc, off in ((0x00, 4), (0x02, 4), (0x04, 5), (0x06, 5), (0x08, 4)):
                    with self.subTest(phase="2a", dir=dir_name, fall=f"${fall_timer:02X}", fc=fc):
                        fx = self.make_fx()
                        fx.ram[0x70] = 1
                        fx.ram[0x02B2] = 0x01
                        fx.ram[0x5D] = 0x0A
                        fx.ram[0x10] = 0x09
                        fx.ram[0x2F] = dval
                        fx.ram[0x5C] = fall_timer
                        fx.ram[0x1A] = fc
                        fx.ram[0x0ADC] = 0x80
                        fx.ram[0x0ADD] = 0xA4
                        fx.run_jsl("DekuWings_NmiUpload", db=0x00, mf=True, xf=False)
                        exp_idx = base + off
                        exp_frame = expected_bin[exp_idx * 128:(exp_idx + 1) * 128]
                        self.assertEqual(fx.dma_transfers[0][3] + fx.dma_transfers[1][3], exp_frame)

        # Phase 2b (< $20): frantic 2-frame cadence Flap-Up (base+4) <-> Flap-Down (base+5)
        for dir_name, dval, base in dir_banks:
            for fall_timer in (0x1F, 0x14, 0x01):
                for fc, off in ((0x00, 4), (0x01, 4), (0x02, 5), (0x03, 5), (0x04, 4)):
                    with self.subTest(phase="2b", dir=dir_name, fall=f"${fall_timer:02X}", fc=fc):
                        fx = self.make_fx()
                        fx.ram[0x70] = 1
                        fx.ram[0x02B2] = 0x01
                        fx.ram[0x5D] = 0x0A
                        fx.ram[0x10] = 0x09
                        fx.ram[0x2F] = dval
                        fx.ram[0x5C] = fall_timer
                        fx.ram[0x1A] = fc
                        fx.ram[0x0ADC] = 0x80
                        fx.ram[0x0ADD] = 0xA4
                        fx.run_jsl("DekuWings_NmiUpload", db=0x00, mf=True, xf=False)
                        exp_idx = base + off
                        exp_frame = expected_bin[exp_idx * 128:(exp_idx + 1) * 128]
                        self.assertEqual(fx.dma_transfers[0][3] + fx.dma_transfers[1][3], exp_frame)

    def test_horse_nmi_upload_tail_chains_deku_wings(self):
        expected_bin = (ROOT / "Data/graphics/items/deku_flower_wings.4bpp").read_bytes()
        for dir_name, dval, exp_idx in (("Down", 0x02, 2), ("Left", 0x04, 8)):
            with self.subTest(dir=dir_name):
                fx = self.make_fx()
                # Horse marker uninit -> takes fast .replay path -> animated tile DMA -> DekuWings_NmiUpload
                fx.ram[0x70] = 1
                fx.ram[0x02B2] = 0x01
                fx.ram[0x5D] = 0x0A
                fx.ram[0x10] = 0x09
                fx.ram[0x2F] = dval
                fx.ram[0x5C] = 0xC0  # Phase 1 steady levitation spin
                fx.ram[0x1A] = 0x04  # spin frame +2 (F2 on Down, S2=8 on Left)
                fx.ram[0x0ADC] = 0x00
                fx.ram[0x0ADD] = 0x90
                fx.ram[0x0134] = 0x00
                fx.ram[0x0135] = 0x38
                fx.run_jsl("Horse_NmiUpload", y=0x5566, db=0x00, mf=True, xf=False)
                # Expect animated tile DMA (1024B to $3800) + 2 Deku Wings DMAs (64B to $4070 & $4170)
                self.assertEqual(len(fx.dma_transfers), 3)
                self.assertEqual((fx.dma_transfers[0][0], fx.dma_transfers[0][2]), (0x3800, 0x0400))
                self.assertEqual((fx.dma_transfers[1][0], fx.dma_transfers[1][2]), (0x4070, 64))
                self.assertEqual((fx.dma_transfers[2][0], fx.dma_transfers[2][2]), (0x4170, 64))
                self.assertEqual(
                    fx.dma_transfers[1][3] + fx.dma_transfers[2][3],
                    expected_bin[exp_idx * 128:(exp_idx + 1) * 128],
                )
                self.assertEqual(fx.hw_regs[0x4304], 0x7E)
                self.assertEqual(fx.hw_regs[0x4302] | (fx.hw_regs[0x4303] << 8), 0x9000)
                self.assertEqual(fx.cpu.y, 0x5566)

    def test_wings_draw_hover_oam_overhead_all_4_dirs_single_side_and_2phase_flap(self):
        # Per-facing hand-anchored Deku Flower-Leaf layout:
        #   - Up/Down:    2 OAM slots (8 B) — symmetric twin flowers at dx=+-13, dy=-5 (gloves Y=9..10)
        #   - Left/Right: 1 OAM slot  (4 B) — ONE single centered flower at dx=0, dy=-8 (above cap crown)
        front_back = [
            ("Up",   0x00, -13, -5, 0x2E, +13, -5, 0x6E),
            ("Down", 0x02, -13, -5, 0x2E, +13, -5, 0x6E),
        ]
        side_single = [
            ("Left",  0x04, 0, -8, 0x2E),
            ("Right", 0x06, 0, -8, 0x6E),
        ]
        # Phase 1: FallTimer = $C0; test both carry_dy=0 ($1A=$00) and carry_dy=+1 ($1A=$08)
        for fc, exp_carry_dy in ((0x00, 0), (0x08, 1)):
            for name, dval, dx0, dy0, attr0, dx1, dy1, attr1 in front_back:
                with self.subTest(phase=1, fc=fc, dir=name):
                    fx = self.make_fx()
                    fx.ram[0x10] = 0x09
                    fx.ram[0x11] = 0x00
                    fx.ram[0x22] = 0x80; fx.ram[0x23] = 0x01  # LinkX = $0180
                    fx.ram[0x20] = 0x70; fx.ram[0x21] = 0x01  # LinkY = $0170
                    fx.ram[0xE2] = 0x00; fx.ram[0xE3] = 0x01  # CamX  = $0100 -> SX = 128
                    fx.ram[0xE8] = 0x00; fx.ram[0xE9] = 0x01  # CamY  = $0100 -> SY = 112
                    fx.ram[0x24] = 0x12; fx.ram[0x25] = 0x00  # AirZ  = 18 -> SY_air = 94
                    fx.ram[0x2F] = dval
                    fx.ram[0x5C] = 0xC0                       # Phase 1 steady levitation
                    fx.ram[0xEE] = 0x00                       # prio $20
                    fx.ram[0x1A] = fc                         # ($1A >> 3) & 1 -> carry_dy
                    canary = bytes(range(0xA0, 0xB0))
                    fx.ram[0x00:0x10] = canary

                    fx.run_jsl("DekuWings_DrawHoverOam", x=0x33, y=0x05, db=0x0D, mf=True, xf=True)

                    self.assertEqual(bytes(fx.ram[0x00:0x10]), canary)
                    self.assertEqual(fx.cpu.db, 0x0D)
                    self.assertEqual(fx.cpu.x, 0x33)
                    self.assertEqual(fx.cpu.y, 0x05)
                    self.assertEqual(len(fx.oam_allocs), 1)
                    region, size, low_addr, hi_addr = fx.oam_allocs[0]
                    self.assertEqual((region, size), ("C", 8))
                    slots = fx.read_oam_slots(low_addr, hi_addr, 2)
                    self.assertEqual(slots[0], (128 + dx0, 94 + dy0 + exp_carry_dy, 0x07, attr0, 0x02))
                    self.assertEqual(slots[1], (128 + dx1, 94 + dy1 + exp_carry_dy, 0x07, attr1, 0x02))

            for name, dval, dx0, dy0, attr0 in side_single:
                with self.subTest(phase=1, fc=fc, dir=name):
                    fx = self.make_fx()
                    fx.ram[0x10] = 0x09
                    fx.ram[0x11] = 0x00
                    fx.ram[0x22] = 0x80; fx.ram[0x23] = 0x01
                    fx.ram[0x20] = 0x70; fx.ram[0x21] = 0x01
                    fx.ram[0xE2] = 0x00; fx.ram[0xE3] = 0x01
                    fx.ram[0xE8] = 0x00; fx.ram[0xE9] = 0x01
                    fx.ram[0x24] = 0x12; fx.ram[0x25] = 0x00
                    fx.ram[0x2F] = dval
                    fx.ram[0x5C] = 0xC0
                    fx.ram[0xEE] = 0x00
                    fx.ram[0x1A] = fc
                    canary = bytes(range(0xA0, 0xB0))
                    fx.ram[0x00:0x10] = canary

                    fx.run_jsl("DekuWings_DrawHoverOam", x=0x33, y=0x05, db=0x0D, mf=True, xf=True)

                    self.assertEqual(bytes(fx.ram[0x00:0x10]), canary)
                    self.assertEqual(fx.cpu.db, 0x0D)
                    self.assertEqual(fx.cpu.x, 0x33)
                    self.assertEqual(fx.cpu.y, 0x05)
                    self.assertEqual(len(fx.oam_allocs), 1)
                    region, size, low_addr, hi_addr = fx.oam_allocs[0]
                    self.assertEqual((region, size), ("C", 4))  # strictly 1 OAM slot!
                    slots = fx.read_oam_slots(low_addr, hi_addr, 1)
                    self.assertEqual(slots[0], (128 + dx0, 94 + dy0 + exp_carry_dy, 0x07, attr0, 0x02))

        # Phase 2a ($38) & Phase 2b ($14): compact Flap-Up (-1px) / Flap-Down (+1px) + carry_dy
        # Plus Phase 2b +-1px horizontal shudder (-1 if $1A&1==0, +1 if $1A&1==1), no splay!
        flap_cases = [
            ("2a_up",      0x38, 0x00, -1, 0,  0),
            ("2a_down",    0x38, 0x04, +1, 0,  0),
            ("2b_up_shL",  0x14, 0x00, -1, 0, -1),
            ("2b_dn_shR",  0x14, 0x03, +1, 0, +1),
            ("2b_up_c1",   0x14, 0x04, -1, 1, -1),
        ]
        for dname, dval, dy0 in (("Up", 0x00, -5), ("Down", 0x02, -5)):
            for label, ft, fc, bob_y, carry_dy, shx in flap_cases:
                with self.subTest(dir=dname, flap=label):
                    fx = self.make_fx()
                    fx.ram[0x10] = 0x09
                    fx.ram[0x22] = 0x80; fx.ram[0x23] = 0x01
                    fx.ram[0x20] = 0x70; fx.ram[0x21] = 0x01
                    fx.ram[0xE2] = 0x00; fx.ram[0xE3] = 0x01
                    fx.ram[0xE8] = 0x00; fx.ram[0xE9] = 0x01
                    fx.ram[0x24] = 0x12; fx.ram[0x25] = 0x00
                    fx.ram[0x2F] = dval
                    fx.ram[0x5C] = ft
                    fx.ram[0x1A] = fc
                    fx.run_jsl("DekuWings_DrawHoverOam", db=0x0D)
                    region, size, low_addr, hi_addr = fx.oam_allocs[0]
                    self.assertEqual((region, size), ("C", 8))
                    slots = fx.read_oam_slots(low_addr, hi_addr, 2)
                    self.assertEqual(slots[0], (128 + shx - 13, 94 + dy0 + bob_y + carry_dy, 0x07, 0x2E, 0x02))
                    self.assertEqual(slots[1], (128 + shx + 13, 94 + dy0 + bob_y + carry_dy, 0x07, 0x6E, 0x02))

        for dname, dval, attr0 in (("Left", 0x04, 0x2E), ("Right", 0x06, 0x6E)):
            for label, ft, fc, bob_y, carry_dy, shx in flap_cases:
                with self.subTest(dir=dname, flap=label):
                    fx = self.make_fx()
                    fx.ram[0x10] = 0x09
                    fx.ram[0x22] = 0x80; fx.ram[0x23] = 0x01
                    fx.ram[0x20] = 0x70; fx.ram[0x21] = 0x01
                    fx.ram[0xE2] = 0x00; fx.ram[0xE3] = 0x01
                    fx.ram[0xE8] = 0x00; fx.ram[0xE9] = 0x01
                    fx.ram[0x24] = 0x12; fx.ram[0x25] = 0x00
                    fx.ram[0x2F] = dval
                    fx.ram[0x5C] = ft
                    fx.ram[0x1A] = fc
                    fx.run_jsl("DekuWings_DrawHoverOam", db=0x0D)
                    region, size, low_addr, hi_addr = fx.oam_allocs[0]
                    self.assertEqual((region, size), ("C", 4))
                    slots = fx.read_oam_slots(low_addr, hi_addr, 1)
                    self.assertEqual(slots[0], (128 + shx, 94 - 8 + bob_y + carry_dy, 0x07, attr0, 0x02))

    def test_deku_spin_or_recoil_raises_arms_0d_carrying_and_recoil_on_drop(self):
        # 1. Hovering ($70=$01): draws twin wings, sets Y=$0D (Carrying) and step [0,1,0,4] in $02!
        step_table = (0x00, 0x01, 0x00, 0x04)
        for ft, shift, mode in ((0xC0, 3, "Phase1"), (0x14, 2, "Phase2b_fast")):
            for idx in range(4):
                with self.subTest(mode=mode, idx=idx):
                    fx = self.make_fx()
                    fx.ram[0x10] = 0x09
                    fx.ram[0x70] = 0x01
                    fx.ram[0x02B2] = 0x01
                    fx.ram[0x5C] = ft
                    fx.ram[0x1A] = idx << shift
                    fx.ram[0x2F] = 0x02
                    fx.ram[0x22] = 0x80; fx.ram[0x20] = 0x70; fx.ram[0x24] = 0x16
                    fx.run_jsl("DekuLink_SpinOrRecoil", db=0x0D, mf=True, xf=True)
                    self.assertEqual(fx.ram[0x1F10], 0x0D, "Hovering Deku must use raised-arms $0D Carrying pose")
                    self.assertEqual(fx.ram[0x1F11], step_table[idx], "0D Carrying step must track [0,1,0,4]")
                    self.assertEqual(fx.ram[0x1F12], 0x02, "Must jump to $0DA435")
                    self.assertEqual(len(fx.oam_allocs), 1, "Must also render DekuWings_DrawHoverOam")

        # 2. Launch rise ($70=$02): uses Y=$0D step 0 + wings
        fx_l = self.make_fx()
        fx_l.ram[0x10] = 0x09; fx_l.ram[0x70] = 0x02; fx_l.ram[0x02B2] = 0x01; fx_l.ram[0x1A] = 0x0C
        fx_l.ram[0x22] = 0x80; fx_l.ram[0x20] = 0x70
        fx_l.run_jsl("DekuLink_SpinOrRecoil", db=0x0D)
        self.assertEqual((fx_l.ram[0x1F10], fx_l.ram[0x1F11], len(fx_l.oam_allocs)), (0x0D, 0x00, 1))

        # 3. Dropped freefall ($70=$03): NO wings drawn, startled Y=$05 Recoil with $02=0!
        fx_d = self.make_fx()
        fx_d.ram[0x10] = 0x09; fx_d.ram[0x70] = 0x03; fx_d.ram[0x02B2] = 0x01; fx_d.ram[0x02] = 0x04
        fx_d.run_jsl("DekuLink_SpinOrRecoil", db=0x0D)
        self.assertEqual(fx_d.ram[0x1F10], 0x05, "Freefall drop ($70=$03) must switch to $05 Recoil pose")
        self.assertEqual(fx_d.ram[0x1F11], 0x00, "Drop recoil must zero $02 step")
        self.assertEqual(fx_d.oam_allocs, [], "Freefall drop must not emit overhead propeller wings")

    def test_wings_draw_hover_oam_hidden_and_left_edge_clip(self):
        # Hidden via $4B=$0C or $55=1 -> zero OAM allocated
        for addr, val in ((0x4B, 0x0C), (0x55, 0x01), (0x11, 0x02)):
            fx = self.make_fx()
            fx.ram[0x10] = 0x09
            fx.ram[addr] = val
            fx.run_jsl("DekuWings_DrawHoverOam", db=0x0D)
            self.assertEqual(fx.oam_allocs, [], f"Expected no OAM when ${addr:02X}=${val:02X}")

        # Left-edge smooth clipping: Down (dx0=-13, dx1=+13), SX=4 -> Left X=-9 ($F7, hi=$03), Right X=17 (hi=$02)
        fx = self.make_fx()
        fx.ram[0x10] = 0x09
        fx.ram[0x2F] = 0x02
        fx.ram[0x5C] = 0xC0
        fx.ram[0x22] = 0x04; fx.ram[0x20] = 0x50; fx.ram[0x24] = 0x10
        fx.run_jsl("DekuWings_DrawHoverOam", db=0x0D)
        _, _, low_addr, hi_addr = fx.oam_allocs[0]
        slots = fx.read_oam_slots(low_addr, hi_addr, 2)
        self.assertEqual((slots[0][0], slots[0][4]), (0xF7, 0x03))  # X=-9 with X-msb=1
        self.assertEqual((slots[1][0], slots[1][4]), (17, 0x02))

        # Full off-left clip: Down + Phase 2b shudder_x=+1 ($1A=$02->0, wait $1A=$03->shudder=+1);
        # Test $1A=$00 (shudder=-1): SX=-4 -> -4 - 1 - 13 = -18 (clipped!), Right X=-4 - 1 + 13 = 8
        fx2 = self.make_fx()
        fx2.ram[0x10] = 0x09
        fx2.ram[0x2F] = 0x02
        fx2.ram[0x5C] = 0x14
        fx2.ram[0x1A] = 0x00  # Phase 2b shudder_x=-1 -> dx0=-14, dx1=+12
        fx2.ram[0x22] = 0xFC; fx2.ram[0x23] = 0xFF  # LinkSX = -4 -> Left X = -18 (clipped!)
        fx2.ram[0x20] = 0x50; fx2.ram[0x24] = 0x10
        fx2.run_jsl("DekuWings_DrawHoverOam", db=0x0D)
        _, _, low2, hi2 = fx2.oam_allocs[0]
        slots2 = fx2.read_oam_slots(low2, hi2, 2)
        self.assertEqual(slots2[0][1], 0xF0)        # Left wing cleanly clipped offscreen
        self.assertEqual((slots2[1][0], slots2[1][4]), (8, 0x02))  # Right wing at -4 - 1 + 13 = 8

        # Side Right smooth partial left-edge clip (1 slot): SX=-4 -> X=-4 ($FC, hi=$03)
        fx3 = self.make_fx()
        fx3.ram[0x10] = 0x09
        fx3.ram[0x2F] = 0x06  # Right: single centered slot at dx=0
        fx3.ram[0x5C] = 0xC0
        fx3.ram[0x22] = 0xFC; fx3.ram[0x23] = 0xFF
        fx3.ram[0x20] = 0x50; fx3.ram[0x24] = 0x10
        fx3.run_jsl("DekuWings_DrawHoverOam", db=0x0D)
        region3, size3, low3, hi3 = fx3.oam_allocs[0]
        self.assertEqual((region3, size3), ("C", 4))
        slots3 = fx3.read_oam_slots(low3, hi3, 1)
        self.assertEqual((slots3[0][0], slots3[0][4]), (0xFC, 0x03))  # X=-4 with X-msb=1

        # Side Left full off-left clip (1 slot): SX=-16 -> clipped ($F0)
        fx4 = self.make_fx()
        fx4.ram[0x10] = 0x09
        fx4.ram[0x2F] = 0x04
        fx4.ram[0x5C] = 0xC0
        fx4.ram[0x22] = 0xF0; fx4.ram[0x23] = 0xFF
        fx4.ram[0x20] = 0x50; fx4.ram[0x24] = 0x10
        fx4.run_jsl("DekuWings_DrawHoverOam", db=0x0D)
        _, size4, low4, hi4 = fx4.oam_allocs[0]
        self.assertEqual(size4, 4)
        slots4 = fx4.read_oam_slots(low4, hi4, 1)
        self.assertEqual(slots4[0][1], 0xF0)

    def test_deku_launch_ensure_wings_unhides_and_holds_petals(self):
        # 1. Launching Deku Link ($02B2=1, $5D=$0A) from burrowed state ($4B=$0C, DekuFloating=0):
        #    unhides Link ($4B -> 0), activates launch-petals mode (DekuFloating -> $02), primes FallTimer=$FF.
        fx = self.make_fx()
        fx.ram[0x02B2] = 0x01
        fx.ram[0x5D] = 0x0A
        fx.ram[0x4B] = 0x0C
        fx.ram[0x70] = 0x00
        fx.ram[0x5C] = 0x00
        fx.run_jsl("DekuLaunch_EnsureLaunchWings", db=0x07)
        self.assertEqual(fx.ram[0x4B], 0x00, "Launch must unhide burrowed Link immediately on frame 0")
        self.assertEqual(fx.ram[0x70], 0x02, "Launch rise must enter DekuFloating=$02 holding-petals state")
        self.assertEqual(fx.ram[0x5C], 0xFF, "Launch rise must prime FallTimer=$FF")

        # 2. Once step $0B transitions DekuFloating -> $01 (hover glide), EnsureLaunchWings preserves $01 & FallTimer!
        fx.ram[0x70] = 0x01
        fx.ram[0x5C] = 0x38
        fx.run_jsl("DekuLaunch_EnsureLaunchWings", db=0x07)
        self.assertEqual(fx.ram[0x70], 0x01)
        self.assertEqual(fx.ram[0x5C], 0x38)

        # 3. Non-Deku forms (Moosh $07, Human $00) & non-launch states ($5D=0) remain untouched!
        for mask, state in ((0x07, 0x0A), (0x00, 0x0A), (0x01, 0x00)):
            fx_noop = self.make_fx()
            fx_noop.ram[0x02B2] = mask
            fx_noop.ram[0x5D] = state
            fx_noop.ram[0x4B] = 0x0C
            fx_noop.ram[0x70] = 0x00
            fx_noop.ram[0x5C] = 0x11
            fx_noop.run_jsl("DekuLaunch_EnsureLaunchWings", db=0x07)
            self.assertEqual((fx_noop.ram[0x4B], fx_noop.ram[0x70], fx_noop.ram[0x5C]), (0x0C, 0x00, 0x11))

        # 4. During launch rise (DekuFloating=$02), DekuWings_NmiUpload streams Phase 1 spin frames
        #    (0..3 Front/Back, 6..9 Side) into $4070/$4170 even when FallTimer == 0!
        expected_bin = (ROOT / "Data/graphics/items/deku_flower_wings.4bpp").read_bytes()
        for dval, frame_base in ((0x02, 0), (0x06, 6)):
            for fc, spin_idx in ((0x00, 0), (0x02, 1), (0x04, 2), (0x06, 3)):
                with self.subTest(launch_nmi_dir=dval, fc=fc):
                    fx_nmi = self.make_fx()
                    fx_nmi.ram[0x70] = 0x02  # launch rise
                    fx_nmi.ram[0x02B2] = 0x01
                    fx_nmi.ram[0x5D] = 0x0A
                    fx_nmi.ram[0x10] = 0x09
                    fx_nmi.ram[0x5C] = 0x00  # even with FallTimer=0, launch must stay in Phase 1 spin!
                    fx_nmi.ram[0x2F] = dval
                    fx_nmi.ram[0x1A] = fc
                    fx_nmi.run_jsl("DekuWings_NmiUpload", db=0x00, xf=False)
                    self.assertEqual(len(fx_nmi.dma_transfers), 2)
                    self.assertEqual([t[0] for t in fx_nmi.dma_transfers], [0x4070, 0x4170])
                    fi = frame_base + spin_idx
                    self.assertEqual(fx_nmi.dma_transfers[0][3] + fx_nmi.dma_transfers[1][3],
                                     expected_bin[fi * 128:(fi + 1) * 128])

        # 5. During launch rise (DekuFloating=$02), DekuWings_DrawHoverOam renders overhead spinning
        #    petals cleanly across rising AirZ ($00, $0C, $18, even with $25=$FF!) & FallTimer=0!
        for dval, dy0, exp_slots in (
            (0x02, -5, 2),  # Down: twin overhead flowers at dx=-13/+13, dy=-5
            (0x04, -8, 1),  # Left: single centered overhead flower at dx=0, dy=-8
        ):
            for air_z, z_hi in ((0x00, 0x00), (0x0C, 0xFF), (0x18, 0x00)):
                with self.subTest(launch_oam_dir=dval, air_z=air_z, z_hi=z_hi):
                    fx_oam = self.make_fx()
                    fx_oam.ram[0x10] = 0x09
                    fx_oam.ram[0x70] = 0x02  # launch rise
                    fx_oam.ram[0x5C] = 0x00  # forces Phase 1 levitate via DekuFloating==$02 (no panic splay)
                    fx_oam.ram[0x1A] = 0x00  # bob_y = 0
                    fx_oam.ram[0x22] = 0x80; fx_oam.ram[0x23] = 0x01
                    fx_oam.ram[0x20] = 0x70; fx_oam.ram[0x21] = 0x01
                    fx_oam.ram[0xE2] = 0x00; fx_oam.ram[0xE3] = 0x01
                    fx_oam.ram[0xE8] = 0x00; fx_oam.ram[0xE9] = 0x01
                    fx_oam.ram[0x24] = air_z; fx_oam.ram[0x25] = z_hi
                    fx_oam.ram[0x2F] = dval
                    fx_oam.run_jsl("DekuWings_DrawHoverOam", db=0x0D)
                    region, size, low_addr, hi_addr = fx_oam.oam_allocs[0]
                    self.assertEqual((region, size), ("C", exp_slots * 4))
                    slots = fx_oam.read_oam_slots(low_addr, hi_addr, exp_slots)
                    exp_y = (0x70 - air_z) + dy0
                    if exp_slots == 2:
                        self.assertEqual(slots[0], (128 - 13, exp_y, 0x07, 0x2E, 0x02))
                        self.assertEqual(slots[1], (128 + 13, exp_y, 0x07, 0x6E, 0x02))
                    else:
                        self.assertEqual(slots[0], (128, exp_y, 0x07, 0x2E, 0x02))

    # ------------------------------------------------------------------
    # 2. Deku Flower ($77, Sprites/Objects/deku_leaf.asm) Polish
    # ------------------------------------------------------------------
    def test_deku_leaf_burrow_launch_burst_and_multiflower_safety(self):
        fx = self.make_fx()
        slot0, slot1 = 0, 1
        # Place Flower 0 at (160, 160) and Flower 1 at (240, 160)
        fx.ram[0x8A] = 0x2D  # Tail Pond (not $3D whirlpool)
        fx.ram[0x7F57F5 - 0x7E0000] = 0x01  # DekuLeaf_VramState resident for burrow/launch draw tests
        fx.ram[0x7F57F6 - 0x7E0000] = 0x2D
        fx.ram[0x7F57F7 - 0x7E0000] = 0x00
        fx.ram[0x02B2] = 0x01  # Deku Link
        fx.ram[0x22] = 160; fx.ram[0x23] = 0
        fx.ram[0x20] = 160; fx.ram[0x21] = 0

        # Frame 1: Deku Link walks onto Flower 0 without pressing A -> $71=1, SprMiscA=1,
        # stays visible on the open pad ($4B=0, SprMiscE=0, Open Pad tiles $80/$82)
        fx.ram[0x0FD8] = 160; fx.ram[0x0FD9] = 0
        fx.ram[0x0FDA] = 160; fx.ram[0x0FDB] = 0
        fx.ram[0x22] = 162; fx.ram[0x20] = 161
        fx.ram[0x1A] = 1
        fx.oam_allocs.clear()
        fx.run_jsl("Sprite_DekuLeaf_Long", x=slot0, db=0x31)
        self.assertEqual(fx.ram[0x71], 1)
        self.assertEqual(fx.ram[0x4B], 0)
        self.assertEqual(fx.ram[0x0DA0 + slot0], 1)  # SprMiscA
        self.assertEqual(fx.ram[0x0DE0 + slot0], 1)  # SprMiscC (within 40px)
        self.assertEqual(fx.ram[0x0EB0 + slot0], 0)  # SprMiscE (not burrowed yet)
        self.assertEqual(fx.poof_count, 0)
        self.assertEqual(fx.sparkle_count, 0)
        _, _, b_walk, hi_walk = fx.oam_allocs[0]
        self.assertEqual([s[2] for s in fx.read_oam_slots(b_walk, hi_walk, 4)], [0x80, 0x80, 0x82, 0x82])

        # Same frame: Flower 1 (far away) runs -> must NOT clobber $71!
        fx.ram[0x0FD8] = 240; fx.ram[0x0FD9] = 0
        fx.ram[0x0FDA] = 160; fx.ram[0x0FDB] = 0
        fx.run_jsl("Sprite_DekuLeaf_Long", x=slot1, db=0x31)
        self.assertEqual(fx.ram[0x71], 1, "Unrelated flower must not clobber $71")
        self.assertEqual(fx.ram[0x0DE0 + slot1], 0, "Far flower proximity flag must stay 0")

        # Frame 2: Press A ($F6=$80) on Flower 0 -> burrows inside, snaps to flower center,
        # plays SFX2 $21, spawns 1 sparkle (0 poof!) and draws Coiled Bud ($A0/$A2)
        fx.ram[0x0FD8] = 160; fx.ram[0x0FDA] = 160
        fx.ram[0xF6] = 0x80
        fx.ram[0x1A] = 2
        fx.oam_allocs.clear()
        fx.run_jsl("Sprite_DekuLeaf_Long", x=slot0, db=0x31)
        fx.ram[0xF6] = 0x00
        self.assertEqual(fx.ram[0x4B], 0x0C)
        self.assertEqual(fx.ram[0x0EB0 + slot0], 1)  # SprMiscE burrowed
        self.assertEqual((fx.ram[0x22], fx.ram[0x20]), (160, 160))
        self.assertEqual(fx.poof_count, 0, "Burrowing must use sparkle, not dust puff")
        self.assertEqual(fx.sparkle_count, 1)
        self.assertEqual(fx.sfx2, [0x21])

        # Frame 3: Still burrowed at FrameCounter=3 -> sparkle throttled (no spam!)
        fx.ram[0x1A] = 3
        fx.run_jsl("Sprite_DekuLeaf_Long", x=slot0, db=0x31)
        self.assertEqual(fx.poof_count, 0)
        self.assertEqual(fx.sparkle_count, 1, "Burrowed sparkle must throttle instead of firing every frame")

        # Frame 4: Deku Link launches ($5D = $0A) -> triggers launch burst ONCE (SprMiscD = $18, poof+sparkle)
        fx.ram[0x5D] = 0x0A
        fx.ram[0x1A] = 4
        fx.oam_allocs.clear()
        fx.run_jsl("Sprite_DekuLeaf_Long", x=slot0, db=0x31)
        self.assertEqual(fx.ram[0x0DB0 + slot0], 1)     # SprMiscB latched
        self.assertEqual(fx.ram[0x0E90 + slot0], 0x18)  # SprMiscD = 24-frame burst
        self.assertEqual(fx.poof_count, 1)
        self.assertEqual(fx.sparkle_count, 2)

        # Next frame: launch burst draws Region B (4 flower tiles) + Region C (4 leaf flutter particles)!
        fx.oam_allocs.clear()
        fx.run_jsl("Sprite_DekuLeaf_Long", x=slot0, db=0x31)
        self.assertEqual(fx.ram[0x0E90 + slot0], 0x17)
        self.assertEqual([(r, s) for r, s, _, _ in fx.oam_allocs], [("B", 16), ("C", 16)])
        # Verify the 4 launch leaves use Page-0 resident tiles $72/$62 & Pal 1 ($32 base)
        _, _, c_low, c_hi = fx.oam_allocs[1]
        leaves = fx.read_oam_slots(c_low, c_hi, 4)
        for lx, ly, ch, attr, hi in leaves:
            self.assertIn(ch, (0xE4, 0xE5))
            self.assertEqual(attr & 0x3F, 0x32)
            self.assertEqual(hi, 0x00)
        # Must NOT re-trigger launch burst while $5D remains $0A
        self.assertEqual(fx.sparkle_count, 2)

        # Leaving Flower 0 clears $71, SprMiscA, and $4B cleanly
        fx.ram[0x22] = 200
        fx.ram[0x5D] = 0x00
        fx.run_jsl("Sprite_DekuLeaf_Long", x=slot0, db=0x31)
        self.assertEqual(fx.ram[0x71], 0)
        self.assertEqual(fx.ram[0x4B], 0)
        self.assertEqual(fx.ram[0x0DA0 + slot0], 0)
        self.assertEqual(fx.ram[0x0DB0 + slot0], 0)  # launch latch re-armed
        self.assertEqual(fx.ram[0x0EB0 + slot0], 0)  # SprMiscE burrow-hide latch cleared

    def test_deku_leaf_burrow_invisibility_launch_open_and_anti_stuck_safety(self):
        slot0, slot1 = 0, 1

        def setup_burrowed():
            fx = self.make_fx()
            fx.ram[0x10] = 0x09
            fx.ram[0x8A] = 0x2D
            fx.ram[0x7F57F5 - 0x7E0000] = 0x01  # DekuLeaf_VramState resident
            fx.ram[0x7F57F6 - 0x7E0000] = 0x2D
            fx.ram[0x7F57F7 - 0x7E0000] = 0x00
            fx.ram[0x02B2] = 0x01
            fx.ram[0x22] = 160; fx.ram[0x20] = 160
            fx.ram[0x24] = 0xFF; fx.ram[0x25] = 0xFF  # real SNES grounded sentinel
            fx.ram[0x0FD8] = 160; fx.ram[0x0FDA] = 160
            fx.ram[0x1A] = 1
            fx.run_jsl("Sprite_DekuLeaf_Prep", x=slot0, db=0x31)
            # Frame 1: walk onto flower -> stays open & visible ($4B=0, SprMiscE=0, $71=1)
            fx.run_jsl("Sprite_DekuLeaf_Long", x=slot0, db=0x31)
            self.assertEqual(fx.ram[0x71], 1)
            self.assertEqual(fx.ram[0x4B], 0x00)
            self.assertEqual(fx.ram[0x0EB0 + slot0], 0)
            # Frame 2: press A ($F6=$80) -> burrows inside (SprMiscE=1, $4B=$0C)
            fx.ram[0xF6] = 0x80
            fx.run_jsl("Sprite_DekuLeaf_Long", x=slot0, db=0x31)
            fx.ram[0xF6] = 0x00
            self.assertEqual(fx.ram[0x4B], 0x0C)
            self.assertEqual(fx.ram[0x0EB0 + slot0], 1)
            # Frame 3: steady burrow -> Flower 0 draws Coiled Bud ($A0/$A2) with Link hidden ($4B=$0C)
            fx.oam_allocs.clear()
            fx.ram[0x1A] = 2
            fx.run_jsl("Sprite_DekuLeaf_Long", x=slot0, db=0x31)
            _, _, low, hi = fx.oam_allocs[0]
            self.assertEqual([s[2] for s in fx.read_oam_slots(low, hi, 4)], [0xA0, 0xA0, 0xA2, 0xA2])
            self.assertEqual(fx.ram[0x4B], 0x0C)
            return fx

        # A. Far Flower 1 must NEVER clear Flower 0's burrow hide ($4B=$0C)
        fx = setup_burrowed()
        fx.ram[0x0FD8] = 240; fx.ram[0x0FDA] = 160
        fx.run_jsl("Sprite_DekuLeaf_Long", x=slot1, db=0x31)
        self.assertEqual(fx.ram[0x4B], 0x0C, "Far flower must not clear active burrow invisibility")
        self.assertEqual(fx.ram[0x0EB0 + slot1], 0)

        # B. Launch ($5D=$0A): unhides Link, flower immediately springs OPEN ($80/$82) during recoil
        #    (age < 4 AND after SprMiscD hits 0 while Link rises vertically over the flower!)
        fx.ram[0x0FD8] = 160; fx.ram[0x0FDA] = 160
        fx.ram[0x5D] = 0x0A
        fx.run_jsl("DekuLaunch_EnsureLaunchWings", db=0x07)
        self.assertEqual((fx.ram[0x4B], fx.ram[0x70]), (0x00, 0x02))
        fx.oam_allocs.clear()
        fx.run_jsl("Sprite_DekuLeaf_Long", x=slot0, db=0x31)
        self.assertEqual((fx.ram[0x4B], fx.ram[0x0EB0 + slot0]), (0x00, 0x00))
        _, _, low_open0, hi_open0 = fx.oam_allocs[0]
        self.assertEqual([s[2] for s in fx.read_oam_slots(low_open0, hi_open0, 4)], [0x80, 0x80, 0x82, 0x82],
                         "Flower must spring open on frame 0 of launch")

        # Next frame (age=0 < 4 recoil compress +2px): STILL Open Pad ($80/$82) + 4 Region C leaves!
        fx.oam_allocs.clear()
        fx.run_jsl("Sprite_DekuLeaf_Long", x=slot0, db=0x31)
        self.assertEqual([(r, s) for r, s, _, _ in fx.oam_allocs], [("B", 16), ("C", 16)])
        _, _, low_rec, hi_rec = fx.oam_allocs[0]
        self.assertEqual([s[2] for s in fx.read_oam_slots(low_rec, hi_rec, 4)], [0x80, 0x80, 0x82, 0x82],
                         "Launch recoil must stay Open Pad, never closed Coiled Bud")

        # Post-burst vertical rise (SprMiscD=0, $5D=$0A, AirZ=$18): stays Open Pad & Link visible!
        fx.ram[0x0E90 + slot0] = 0
        fx.ram[0x24] = 0x18; fx.ram[0x25] = 0x00
        fx.oam_allocs.clear()
        fx.run_jsl("Sprite_DekuLeaf_Long", x=slot0, db=0x31)
        _, _, low_rise, hi_rise = fx.oam_allocs[0]
        self.assertEqual([s[2] for s in fx.read_oam_slots(low_rise, hi_rise, 4)], [0x80, 0x80, 0x82, 0x82],
                         "Flower must never snap back to Coiled Bud while Link launches above it")
        self.assertEqual(fx.ram[0x4B], 0x00)

        # C. Midair descent over flower after hover cancel ($5D=0, $25=$FF, $24=$12): stays visible & Open Pad
        fx.ram[0x5D] = 0x00
        fx.ram[0x24] = 0x12; fx.ram[0x25] = 0xFF
        fx.oam_allocs.clear()
        fx.run_jsl("Sprite_DekuLeaf_Long", x=slot0, db=0x31)
        _, _, low_desc, hi_desc = fx.oam_allocs[0]
        self.assertEqual([s[2] for s in fx.read_oam_slots(low_desc, hi_desc, 4)], [0x80, 0x80, 0x82, 0x82])
        self.assertEqual(fx.ram[0x4B], 0x00, "Airborne Link descending over flower must remain visible")

        # D. Anti-stuck-invisible checks for every non-launch exit from burrowed state:
        exit_cases = [
            ("walk_off",      lambda f: f.ram.__setitem__(0x22, 200)),
            ("unequip_mask",  lambda f: f.ram.__setitem__(0x02B2, 0x00)),
            ("r_transform",   lambda f: f.ram.__setitem__(0x0C4E, 0x01)),
            ("damage_recoil", lambda f: f.ram.__setitem__(0x4D, 0x01)),
        ]
        for label, mutate in exit_cases:
            with self.subTest(exit_case=label):
                fx_e = setup_burrowed()
                mutate(fx_e)
                fx_e.oam_allocs.clear()
                fx_e.run_jsl("Sprite_DekuLeaf_Long", x=slot0, db=0x31)
                self.assertEqual(fx_e.ram[0x4B], 0x00, f"{label}: Link must unhide immediately")
                self.assertEqual(fx_e.ram[0x0EB0 + slot0], 0, f"{label}: SprMiscE latch must clear")
                # Next frame draw confirms Open Pad ($80/$82)
                fx_e.oam_allocs.clear()
                fx_e.run_jsl("Sprite_DekuLeaf_Long", x=slot0, db=0x31)
                _, _, low_e, hi_e = fx_e.oam_allocs[0]
                self.assertEqual([s[2] for s in fx_e.read_oam_slots(low_e, hi_e, 4)], [0x80, 0x80, 0x82, 0x82])

        # E. Pre-existing external cutscene $4B=$0C is never clobbered when walking over, pressing A, & leaving
        fx_cut = self.make_fx()
        fx_cut.ram[0x8A] = 0x2D
        fx_cut.ram[0x02B2] = 0x01
        fx_cut.ram[0x4B] = 0x0C  # already hidden by an unrelated cutscene
        fx_cut.ram[0x22] = 160; fx_cut.ram[0x20] = 160
        fx_cut.ram[0x0FD8] = 160; fx_cut.ram[0x0FDA] = 160
        fx_cut.ram[0xF6] = 0x80
        fx_cut.run_jsl("Sprite_DekuLeaf_Long", x=slot0, db=0x31)
        fx_cut.ram[0xF6] = 0x00
        self.assertEqual(fx_cut.ram[0x0EB0 + slot0], 0, "Must not claim ownership of external $4B=$0C")
        fx_cut.ram[0x22] = 200
        fx_cut.run_jsl("Sprite_DekuLeaf_Long", x=slot0, db=0x31)
        self.assertEqual(fx_cut.ram[0x4B], 0x0C, "Must not clobber external cutscene $4B=$0C on exit")

        # F. Manual unburrow with B ($F4=$80) or A ($F6=$80) pops Link back out onto Open Pad without launching
        for btn_label, reg in (("B", 0xF4), ("A", 0xF6)):
            with self.subTest(unburrow_btn=btn_label):
                fx_u = setup_burrowed()
                fx_u.ram[reg] = 0x80
                fx_u.run_jsl("Sprite_DekuLeaf_Long", x=slot0, db=0x31)
                fx_u.ram[reg] = 0x00
                self.assertEqual(fx_u.ram[0x4B], 0x00, f"{btn_label}: unburrow must unhide Link")
                self.assertEqual(fx_u.ram[0x0EB0 + slot0], 0x00, f"{btn_label}: unburrow must clear SprMiscE")
                self.assertEqual(fx_u.ram[0x71], 0x01, f"{btn_label}: $71 must stay armed for Y launch")
                self.assertEqual(fx_u.ram[0x5D], 0x00, f"{btn_label}: unburrow must not launch")
                # Next frame draw confirms Open Pad ($80/$82) and stays open (no accidental re-burrow)
                fx_u.oam_allocs.clear()
                fx_u.run_jsl("Sprite_DekuLeaf_Long", x=slot0, db=0x31)
                _, _, low_u, hi_u = fx_u.oam_allocs[0]
                self.assertEqual([s[2] for s in fx_u.read_oam_slots(low_u, hi_u, 4)], [0x80, 0x80, 0x82, 0x82],
                                 f"{btn_label}: unburrow must reopen flower on next draw")
                self.assertEqual(fx_u.ram[0x0EB0 + slot0], 0x00)
                self.assertEqual(fx_u.ram[0x4B], 0x00)

        # G. Same-frame Player_Main Grab ($5D=$11) race when A ($F6=$80) is pressed on Open Pad or while burrowed
        fx_race = self.make_fx()
        fx_race.ram[0x8A] = 0x2D
        fx_race.ram[0x02B2] = 0x01
        fx_race.ram[0x24] = 0xFF; fx_race.ram[0x25] = 0xFF
        fx_race.ram[0x22] = 160; fx_race.ram[0x20] = 160
        fx_race.ram[0x0FD8] = 160; fx_race.ram[0x0FDA] = 160
        fx_race.run_jsl("Sprite_DekuLeaf_Prep", x=slot0, db=0x31)
        # Simulate Player_Main entering $5D=$11 Grab before Sprite_DekuLeaf_Long runs on same frame A is pressed
        fx_race.ram[0x5D] = 0x11
        fx_race.ram[0x5E] = 0x01
        fx_race.ram[0x50] = 0x01
        fx_race.ram[0x0372] = 0x01
        fx_race.ram[0x0374] = 0x01
        fx_race.ram[0xF6] = 0x80
        fx_race.run_jsl("Sprite_DekuLeaf_Long", x=slot0, db=0x31)
        fx_race.ram[0xF6] = 0x00
        self.assertEqual(fx_race.ram[0x0EB0 + slot0], 1, "Same-frame $5D=$11 Grab race must still burrow on A")
        self.assertEqual(fx_race.ram[0x4B], 0x0C)
        self.assertEqual((fx_race.ram[0x5D], fx_race.ram[0x5E], fx_race.ram[0x50]), (0, 0, 0))
        self.assertEqual((fx_race.ram[0x0372], fx_race.ram[0x0374]), (0, 0))
        self.assertEqual(fx_race.sfx2, [0x21])

        # Pressing A while already burrowed with same-frame $5D=$11 must unburrow cleanly
        fx_race.ram[0x5D] = 0x11
        fx_race.ram[0x5E] = 0x01
        fx_race.ram[0x50] = 0x01
        fx_race.ram[0x0372] = 0x01
        fx_race.ram[0x0374] = 0x01
        fx_race.ram[0xF6] = 0x80
        fx_race.run_jsl("Sprite_DekuLeaf_Long", x=slot0, db=0x31)
        fx_race.ram[0xF6] = 0x00
        self.assertEqual(fx_race.ram[0x0EB0 + slot0], 0, "Same-frame $5D=$11 Grab race must still unburrow on A")
        self.assertEqual(fx_race.ram[0x4B], 0x00)
        self.assertEqual((fx_race.ram[0x5D], fx_race.ram[0x5E], fx_race.ram[0x50]), (0, 0, 0))
        self.assertEqual((fx_race.ram[0x0372], fx_race.ram[0x0374]), (0, 0))
        self.assertEqual(fx_race.sfx2, [0x21, 0x21])

        # Steady $5D=$11 with $F6=0 (no fresh A press) must clear burrow hide & refuse burrow
        fx_steady = setup_burrowed()
        fx_steady.ram[0x5D] = 0x11
        fx_steady.ram[0xF6] = 0x00
        fx_steady.oam_allocs.clear()
        fx_steady.run_jsl("Sprite_DekuLeaf_Long", x=slot0, db=0x31)
        self.assertEqual(fx_steady.ram[0x0EB0 + slot0], 0, "Steady $5D=$11 without A press must clear burrow")
        self.assertEqual(fx_steady.ram[0x4B], 0x00)
        _, _, low_st, hi_st = fx_steady.oam_allocs[0]
        self.assertEqual([s[2] for s in fx_steady.read_oam_slots(low_st, hi_st, 4)], [0x80, 0x80, 0x82, 0x82])

    def test_deku_leaf_whirlpool_path_untouched(self):
        fx = self.make_fx()
        fx.ram[0x8A] = 0x3D  # Beach Whirlpool area
        fx.ram[0x0D80] = 1   # SprAction = 1 (Whirlpool)
        fx.ram[0x0D90] = 0   # SprFrame = 0
        fx.ram[0x0E90] = 0x10  # even if SprMiscD were nonzero, whirlpool must ignore it
        fx.run_jsl("Sprite_DekuLeaf_Long", x=0, db=0x31)
        # Only Region B (16B = 4 tiles) drawn, NEVER Region C launch burst!
        self.assertEqual([(r, s) for r, s, _, _ in fx.oam_allocs], [("B", 16)])
        _, _, b_low, b_hi = fx.oam_allocs[0]
        slots = fx.read_oam_slots(b_low, b_hi, 4)
        self.assertEqual([s[2] for s in slots], [0xE6, 0xE4, 0xC6, 0xC4])
        self.assertTrue(all(s[3] == 0x29 for s in slots))
        self.assertEqual(fx.get(0x7F57F5), 0x00, "Whirlpool ($3D) must never arm DekuLeaf VRAM upload")

    def test_whirlpool_arms_return_vortex_both_directions(self):
        """$3D Loom Beach -> $7D must arm VortexWorld=$40 and save the origin so $7D
        spawns the $6C return vortex on the landing (beta3_jabu_route_2026-12-03)."""
        cases = (
            (0x3D, 0x00, 0x40),  # Kalyxo whirlpool -> Eon Abyss
            (0x7D, 0x40, 0x01),  # Abyss whirlpool -> Kalyxo
            (0x9D, 0x00, 0x00),  # Special overworld: no vortex
        )
        for area, want_7b, want_vortex in cases:
            with self.subTest(area=f"${area:02X}"):
                fx = self.make_fx()
                fx.ram[0x10] = 0x09
                fx.ram[0x11] = 0x00
                fx.ram[0x8A] = area
                fx.ram[0x0D80] = 1   # SprAction = Whirlpool
                fx.ram[0x0DD0] = 0x09
                fx.ram[0x0AAB] = 1   # swimming under / mask dive armed
                fx.ram[0x02B2] = 0
                fx.ram[0xC138] = 0x00
                for addr, word in ((0x0FD8, 0x0B88), (0x0FDA, 0x0F15), (0x22, 0x0B88), (0x20, 0x0F15)):
                    fx.ram[addr] = word & 0xFF
                    fx.ram[addr + 1] = word >> 8
                fx.run_jsl("Sprite_DekuLeaf_Long", x=0, db=0x31)
                self.assertEqual(fx.ram[0x11], 0x23, "whirlpool must start the mirror-style warp")
                self.assertEqual(fx.ram[0x5D], 0x14)
                self.assertEqual(fx.ram[0x7B], want_7b)
                self.assertEqual(fx.get(0x7EC138), want_vortex, "VortexWorld after whirlpool")
                if want_vortex:
                    self.assertEqual(
                        (fx.ram[0x1ABF], fx.ram[0x1ACF], fx.ram[0x1ADF], fx.ram[0x1AEF]),
                        (0x88, 0x0B, 0x15, 0x0F),
                        "origin X/Y saved for Sprite_ReinitWarpVortex",
                    )

    def test_deku_flower_mm_art_vram_streamer_and_bud_frame(self):
        import importlib.util

        spec = importlib.util.spec_from_file_location(
            "build_deku_flower_art", ROOT / "Scripts/Generate/build_deku_flower_art.py"
        )
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        expected_bin = mod.build_4bpp_bytes()
        self.assertEqual((ROOT / "Data/graphics/items/deku_flower_pad.4bpp").read_bytes(), expected_bin)

        fx = self.make_fx()
        slot = 0
        fx.ram[0x10] = 0x09  # Overworld active module
        fx.ram[0x1B] = 0x00  # Outdoors
        fx.ram[0x8A] = 0x2D  # Tail Pond
        fx.ram[0x0FD8] = 160; fx.ram[0x0FDA] = 160
        fx.ram[0x22] = 240; fx.ram[0x20] = 160  # Far from flower
        fx.ram[0x02B2] = 0x01  # Deku Link

        # Frame 1 (far, idle): arms VRAM stage $80 and skips OAM while pending (P1-6 ready-gate)
        fx.run_jsl("Sprite_DekuLeaf_Long", x=slot, db=0x31)
        self.assertEqual(fx.get(0x7F57F5), 0x80)
        self.assertEqual(fx.get(0x7F57F6), 0x2D)
        self.assertEqual(fx.get(0x7F57F7), 0x00)
        self.assertEqual(fx.oam_allocs, [], "Must not flash uninitialized Slot-2 tiles before DekuLeaf_VramState == 1")

        # Stage 1 NMI DMA ($80 -> $81): streams Open Pad 256B -> $5800/$5900/$5820/$5920
        fx.dma_transfers.clear()
        fx.run_jsl("DekuLeaf_NmiUpload", db=0x00, xf=False)
        self.assertEqual(fx.get(0x7F57F5), 0x81)
        self.assertEqual([(v, n) for v, _, n, _ in fx.dma_transfers], [(0x5800, 64), (0x5900, 64), (0x5820, 64), (0x5920, 64)])
        self.assertEqual(b"".join(b for _, _, _, b in fx.dma_transfers), expected_bin[0:256])

        # Stage $81 still mid-stream: Draw continues to gate OAM until $01
        fx.oam_allocs.clear()
        fx.run_jsl("Sprite_DekuLeaf_Long", x=slot, db=0x31)
        self.assertEqual(fx.oam_allocs, [], "Must wait for Stage 2 before drawing")

        # Stage 2 NMI DMA ($81 -> $01): streams Coiled Bud 256B -> $5A00/$5B00/$5A20/$5B20
        fx.dma_transfers.clear()
        fx.run_jsl("DekuLeaf_NmiUpload", db=0x00, xf=False)
        self.assertEqual(fx.get(0x7F57F5), 0x01)
        self.assertEqual([(v, n) for v, _, n, _ in fx.dma_transfers], [(0x5A00, 64), (0x5B00, 64), (0x5A20, 64), (0x5B20, 64)])
        self.assertEqual(b"".join(b for _, _, _, b in fx.dma_transfers), expected_bin[256:512])

        # Stage 3 NMI (already resident $01): 0 DMA, and Draw now renders Open Pad ($80/$82)!
        fx.dma_transfers.clear()
        fx.run_jsl("DekuLeaf_NmiUpload", db=0x00, xf=False)
        self.assertEqual(fx.dma_transfers, [])
        fx.oam_allocs.clear()
        fx.run_jsl("Sprite_DekuLeaf_Long", x=slot, db=0x31)
        _, _, b_low, b_hi = fx.oam_allocs[0]
        open_slots = fx.read_oam_slots(b_low, b_hi, 4)
        self.assertEqual([s[2] for s in open_slots], [0x80, 0x80, 0x82, 0x82])
        self.assertEqual([s[3] for s in open_slots], [0x23, 0x63, 0x63, 0x23])

        # Deku Link presses A -> sets SprMiscE=1, then next frame draws Coiled Bud ($A0/$A2, $23/$63)
        fx.ram[0x22] = 160; fx.ram[0x20] = 160
        fx.ram[0xF6] = 0x80
        fx.run_jsl("Sprite_DekuLeaf_Long", x=slot, db=0x31)
        fx.ram[0xF6] = 0x00
        fx.oam_allocs.clear()
        fx.run_jsl("Sprite_DekuLeaf_Long", x=slot, db=0x31)
        _, _, b_low2, b_hi2 = fx.oam_allocs[0]
        bud_slots = fx.read_oam_slots(b_low2, b_hi2, 4)
        self.assertEqual([s[2] for s in bud_slots], [0xA0, 0xA0, 0xA2, 0xA2])
        self.assertEqual([s[3] for s in bud_slots], [0x23, 0x63, 0x63, 0x23])

        # Human Link ($02B2 == 0) walking over keeps Open Pad ($80/$82)
        fx.ram[0x02B2] = 0x00
        fx.oam_allocs.clear()
        fx.run_jsl("Sprite_DekuLeaf_Long", x=slot, db=0x31)
        _, _, b_low3, b_hi3 = fx.oam_allocs[0]
        human_slots = fx.read_oam_slots(b_low3, b_hi3, 4)
        self.assertEqual([s[2] for s in human_slots], [0x80, 0x80, 0x82, 0x82])

        # Entering dungeon room ($1B = 1, $A0 = 0x20) invalidates cache -> re-arms $80
        fx.ram[0x1B] = 0x01
        fx.ram[0xA0] = 0x20
        fx.ram[0xA1] = 0x00
        fx.run_jsl("Sprite_DekuLeaf_Prep", x=slot, db=0x31)
        self.assertEqual(fx.get(0x7F57F5), 0x80)
        self.assertEqual(fx.get(0x7F57F6), 0x20)
        self.assertEqual(fx.get(0x7F57F7), 0x80)

    # ------------------------------------------------------------------
    # 3. Deku Scrub NPCs ($A0, Sprites/NPCs/deku_scrub.asm) & Sheet 0x33
    # ------------------------------------------------------------------
    def test_sheet33_source_art_and_blank_col_b_preserved(self):
        grid = npcs_art.build_grid()
        self.assertEqual((ROOT / "Data/graphics/spr33.txt").read_text(),
                         __import__("sheet_codec").grid_to_text(grid))
        # Col $B ($0B/$1B/$2B/$3B -> x=88..95) remains 100% blank
        self.assertTrue(all(grid[y][x] == 0 for y in range(32) for x in range(88, 96)))
        # Butler idle1 head ($09/$0A/$19/$1A) & Princess idle1 body ($29/$2A/$39/$3A) are populated
        self.assertGreater(sum(1 for y in range(16) for x in range(72, 88) if grid[y][x] != 0), 80)
        self.assertGreater(sum(1 for y in range(16, 32) for x in range(72, 88) if grid[y][x] != 0), 80)

    def test_deku_scrub_prep_and_butler_princess_2frame_idle_toggling(self):
        # 1. Prep initializes Butler (sub=1 -> act 5, frame 3) and Princess (sub=2 -> act 6, frame 4)
        fx = self.make_fx()
        fx.ram[0x8A] = 0x00
        fx.ram[0x0E30 + 0] = 1  # Butler
        fx.ram[0x0E30 + 1] = 2  # Princess
        fx.run_jsl("Sprite_DekuScrub_Prep", x=0, db=0x31)
        fx.run_jsl("Sprite_DekuScrub_Prep", x=1, db=0x31)
        self.assertEqual((fx.ram[0x0D80 + 0], fx.ram[0x0D90 + 0]), (5, 3))
        self.assertEqual((fx.ram[0x0D80 + 1], fx.ram[0x0D90 + 1]), (6, 4))

        # Peacetime areas $2E (Butler -> act 7, frame 3) and $2F (Princess -> act 8, frame 4)
        fx.ram[0x8A] = 0x2E
        fx.run_jsl("Sprite_DekuScrub_Prep", x=2, db=0x31)
        self.assertEqual((fx.ram[0x0D80 + 2], fx.ram[0x0D90 + 2]), (7, 3))
        fx.ram[0x8A] = 0x2F
        fx.run_jsl("Sprite_DekuScrub_Prep", x=3, db=0x31)
        self.assertEqual((fx.ram[0x0D80 + 3], fx.ram[0x0D90 + 3]), (8, 4))

        # 2. Butler idle toggling across FrameCounter & $3F (< $30 -> F3, >= $30 -> F5)
        for act, expected_msg in ((5, 0x080), (7, 0x1B9)):
            fx = self.make_fx()
            fx.ram[0x0D80] = act
            fx.ram[0x1A] = 0x10  # open eyes -> frame 3
            fx.run_jsl("Sprite_DekuScrub_Long", x=0, db=0x31)
            self.assertEqual(fx.ram[0x0D90], 3)
            self.assertIn(expected_msg, fx.solicited_msgs)

            fx.oam_allocs.clear()
            fx.ram[0x1A] = 0x35  # blink/bob -> frame 5
            fx.run_jsl("Sprite_DekuScrub_Long", x=0, db=0x31)
            self.assertEqual(fx.ram[0x0D90], 5)
            # Run one more draw pass on frame 5 to inspect emitted OAM tiles!
            fx.oam_allocs.clear()
            fx.run_jsl("Sprite_DekuScrub_Long", x=0, db=0x31)
            _, _, low_addr, hi_addr = fx.oam_allocs[0]
            slots = fx.read_oam_slots(low_addr, hi_addr, 4)
            # Frame 5 draws head $09 (H-mirrored $7B/$3B at dy=-11) in front (slots 0,1), body $25/$24 behind (slots 2,3)
            self.assertEqual([s[2] for s in slots], [0x09, 0x09, 0x25, 0x24])
            self.assertEqual([s[3] for s in slots], [0x7B, 0x3B, 0x3B, 0x3B])
            self.assertEqual([s[1] for s in slots], [89, 89, 104, 104])  # sy=100: -11=89, +4=104

        # 3. Princess idle toggling (out-of-phase +$20: $1A=$00 -> F4, $1A=$15 -> F6)
        for act, expected_msg in ((6, 0x0C3), (8, 0x1BA)):
            fx = self.make_fx()
            fx.ram[0x0D80] = act
            fx.ram[0x1A] = 0x00  # ($00+$20)&$3F = $20 < $30 -> frame 4
            fx.run_jsl("Sprite_DekuScrub_Long", x=0, db=0x31)
            self.assertEqual(fx.ram[0x0D90], 4)
            self.assertIn(expected_msg, fx.solicited_msgs)

            fx.ram[0x1A] = 0x15  # ($15+$20)&$3F = $35 >= $30 -> frame 6
            fx.run_jsl("Sprite_DekuScrub_Long", x=0, db=0x31)
            self.assertEqual(fx.ram[0x0D90], 6)
            fx.oam_allocs.clear()
            fx.run_jsl("Sprite_DekuScrub_Long", x=0, db=0x31)
            _, _, low_addr, hi_addr = fx.oam_allocs[0]
            slots = fx.read_oam_slots(low_addr, hi_addr, 4)
            # Frame 6 draws dipped crown $07 (dy=-11) + blinked face/dress $29 (dy=+4), H-mirrored
            self.assertEqual([s[2] for s in slots], [0x07, 0x29, 0x07, 0x29])
            self.assertEqual([s[3] for s in slots], [0x7B, 0x7B, 0x3B, 0x3B])
            self.assertEqual([s[1] for s in slots], [89, 104, 89, 104])

        # 4. Withered Deku (state 4) remains intact on frame 2 ($20/$00/$02/$22)
        fx = self.make_fx()
        fx.ram[0x0D80] = 4
        fx.ram[0x0D90] = 2
        fx.ram[0x1A] = 0x35
        fx.run_jsl("Sprite_DekuScrub_Long", x=0, db=0x31)
        self.assertEqual(fx.ram[0x0D90], 2)
        _, _, low_addr, hi_addr = fx.oam_allocs[0]
        slots = fx.read_oam_slots(low_addr, hi_addr, 4)
        self.assertEqual([s[2] for s in slots], [0x22, 0x02, 0x00, 0x20])

    def test_mask_load_sp7_palette_timed_day_night_and_indoor(self):
        # UpdateDekuPalette must route through Mask_LoadSp7PaletteTimed:
        #   - Outdoors night ($1B=0, $10=9, Hour=$14): halves BGR555 words
        #   - Indoors night ($1B=1, $10=9, Hour=$14): keeps full brightness
        #   - Word 15 ($0000) always skips ColorSubEffect and stays $0000
        fx = self.make_fx()
        word_at = lambda addr: fx.get(addr) | (fx.get(addr + 1) << 8)
        fx.ram[0x10] = 0x09
        fx.ram[0x1B] = 0x00
        fx.put(0x7EE000, 0x14)
        fx.run_jsl("UpdateDekuPalette", db=0x35)
        self.assertEqual(word_at(0x7EC6E0), (0x6739 & 0x7BDE) >> 1)
        self.assertEqual(word_at(0x7EC4E0), (0x6739 & 0x7BDE) >> 1)
        self.assertEqual(word_at(0x7EC6E0 + 30), 0x0000)

        fx.ram[0x1B] = 0x01
        fx.run_jsl("UpdateDekuPalette", db=0x35)
        self.assertEqual(word_at(0x7EC6E0), 0x6739)
        self.assertEqual(word_at(0x7EC4E0), 0x6739)


if __name__ == "__main__":
    unittest.main()

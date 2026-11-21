#!/usr/bin/env python3
"""Compiled 65816 LakeSnes tests for Minish Cap Tap-to-Roll + Pegasus Boots Hold Tuning.

Assembles the real:
  - Items/tap_roll.asm       (Bank $5E $5E9000 + Data/graphics/link/tap_roll.4bpp + $079C36 hook)
  - Items/jump_feather.asm   (Bank $5F $5FE800 + $0DA94B DrawPose hook + FeatherFlip_NmiUpload chain)
  - Items/gust_jar.asm       (Bank $34 GustJar_NmiUpload -> FeatherFlip_NmiUpload -> TapRoll_NmiUpload)
  - Masks/bunny_hood.asm     (Bank $20 $20AF20 LinkState_BunnyHoodRun -> TapRoll_GetSubVel chain)
into a synthetic 4 MiB LoROM image and executes real 65816 instructions on LakeSnes.

Covers:
  1. Art generator --check, 5,376 B ($1500) 4BPP SP-7 Mail palette invariants, and Python<->ASM OAM table parity
  2. Tap-and-release A (<=11f) launches 4-direction full-scale 2-OAM-tile roll (18f active @ $24 + 6f kneel
     recovery @ $0C, SFX2.$21, ground shadow preserved, shield suppressed, bit-exact 256 B NMI VRAM upload,
     zero dropable VRAM writes, clean native Link restoration on completion) both with and without Boots
  3. Hold A (>=12f) skips roll and enters tuned Pegasus Boots charge ($0374=$22 = 34f -> 46f total hold,
     +14f over vanilla 32f); holding A without Boots disarms quietly
  4. All A-interactables (Lift, Grab/Pull, Sign, Chest, Statue, Rupee, Prayer, Carry, Toss), NPC dialogue
     opening on Frame 0 ($10=$0E + $1A continuity guard), stairs/ladders, ice, Somaria, Gust Jar, Deku Stick,
     Hurricane Spin dizzy, sword swing/charge, and cutscenes cleanly bypass TapRoll
  5. GBC Link ($02B2=$06 / $BC=$3B / $02E0=1), all Masks ($01-$09 incl. Bunny Hood, Moosh, Garo, Epona),
     Swimming, and KORL mount cleanly bypass TapRoll and keep native behavior & velocity untouched
  6. Solid wall stall (2 blocked frames), knockback, pit, water, ledge hop, doorway, scroll, safe/unsafe $0E
     pause overlays, offscreen edge clipping, color-math room, invisible Link, and cold-boot garbage safety
  7. Bank $5E / Bank $5F / Bank $2B zero-regression and static wiring source contracts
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
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))
if str(ROOT / "Scripts/Generate") not in sys.path:
    sys.path.insert(0, str(ROOT / "Scripts/Generate"))

from d4_compiled_fight_check import Cpu, Fixture  # noqa: E402
import build_roll_art as roll_art  # noqa: E402

LAKESNES_CANDIDATES = [
    Path(os.environ.get("OOS_LAKESNES", "")) if os.environ.get("OOS_LAKESNES") else None,
    ROOT.parent / "lakesnes",
    Path("/Users/scawful/src/hobby/lakesnes"),
]


def find_lakesnes() -> Path:
    for p in LAKESNES_CANDIDATES:
        if p and (p / "snes/cpu.c").is_file():
            return p
    raise RuntimeError("Could not locate lakesnes (set OOS_LAKESNES)")


# Exact transient WRAM addresses from Core/symbols.asm & Items/tap_roll.asm
TAP_MARKER = 0x7FF3B0
TAP_STATE = 0x7FF3B2
TAP_TIMER = 0x7FF3B3
TAP_DIR = 0x7FF3B4
TAP_FRAME = 0x7FF3B5
TAP_ACTIVE = 0x7FF3B6
TAP_LAST_FRAME = 0x7FF3B7
TAP_PREV_X = 0x7FF3B8
TAP_PREV_Y = 0x7FF3B9
TAP_STALL = 0x7FF3BA
FLIP_ROLL_TAG = 0x7FF3BB
TAP_MAGIC = 0x524C

TAP_WINDOW = 11
TAP_BOOTS_CHARGE = 0x22
TAP_ACTIVE_FRAMES = 18
TAP_RECOVER_FRAMES = 6
TAP_BONK_FRAMES = 8
TAP_BONK_SHAKE = 5
TAP_SPEED = 0x24
TAP_RECOVER_SPEED = 0x0C
TAP_BONK_SPEED_HI = 0x10
TAP_BONK_SPEED_LO = 0x0C
TAP_SLOSH_SPEED = 0x1B
TAP_SLOSH_RECOVER = 0x0A
TAP_BONK_SLOSH_HI = 0x0E
TAP_BONK_SLOSH_LO = 0x0A
TAP_SFX = 0x21
TAP_BONK_SFX = 0x03

FEATHER_MARKER = 0x7FF3F4
FEATHER_ACTIVE = 0x7FF3F9
KORL_MOUNTED = 0x7FF3D4
KORL_MARKER = 0x7FF3E2
KORL_MAGIC = 0x4B4C
HEAVY_DIZZY = 0x7FF3D2
GUST_STATE = 0x7E0273
DEKU_STICK_STATE = 0x7E046D  # matches Core/ram.asm DekuStick_State
IN_CUTSCENE = 0x7E037B

# Vanilla stub targets
STUB_RESET_SWIM = 0x07983A
STUB_FINAL_ADJ = 0x0DAA18
STUB_CANCEL_DASH = 0x0790B0
STUB_SPR_EXEC_SINGLE = 0x0684DA
STUB_HORSE_SPEED = 0x5EE800
STUB_LINK_TRANSFORM = 0x3A8100

PROTECTED_VRAM_RANGES = [
    ("Link Aux top ($04)", 0x4040, 0x4050),
    ("Link Aux bot ($14)", 0x4140, 0x4150),
    ("Sword top ($05/$06)", 0x4050, 0x4070),
    ("Sword bot ($15/$16)", 0x4150, 0x4170),
    ("Shield/DekuWings/GustJar top ($07)", 0x4070, 0x4080),
    ("Shield/DekuWings/GustJar bot ($17)", 0x4170, 0x4180),
    ("Rupee top ($0B)", 0x40B0, 0x40C0),
    ("Rupee bot ($1B)", 0x41B0, 0x41C0),
    ("Receipt/Bird top ($0E-$0F)", 0x40E0, 0x4100),
    ("Receipt/Bird bot ($1E-$1F)", 0x41E0, 0x4200),
    ("Follower/P2 top ($20-$25)", 0x4200, 0x4260),
    ("Follower/P2 bot ($30-$35)", 0x4300, 0x4360),
    ("Boomerang top ($26)", 0x4260, 0x4280),
    ("Boomerang bot ($36)", 0x4360, 0x4380),
    ("Shadow/Heart top ($28-$29)", 0x4280, 0x42A0),
    ("Shadow/Heart bot ($38-$39)", 0x4380, 0x43A0),
    ("Arrows top ($2A-$2D)", 0x42A0, 0x42E0),
    ("Arrows bot ($3A-$3D)", 0x43A0, 0x43E0),
    ("Bombchu top ($2E-$2F)", 0x42E0, 0x4300),
    ("Bombchu bot ($3E-$3F)", 0x43E0, 0x4400),
]

EXPECTED_TIMELINE = [
    0, 0, 0,
    1, 1, 1,
    2, 2, 2,
    3, 3, 3,
    4, 4, 4,
    5, 5, 5,
]


def _assemble_tap_roll_rom(folder: Path) -> tuple[bytes, dict[str, int]]:
    folder.mkdir(parents=True, exist_ok=True)
    image = bytearray(b"\x00" * 0x400000)

    def put_rom(snes_addr: int, data: bytes) -> None:
        pc = ((snes_addr >> 16) & 0x7F) * 0x8000 + (snes_addr & 0x7FFF)
        image[pc : pc + len(data)] = data

    # Preimages asserted by Items/tap_roll.asm
    put_rom(0x079C36, bytes.fromhex("F0 14 8E 6C 03"))
    put_rom(0x078020, bytes.fromhex("6B"))  # vanilla Bank $07 RTL trampoline
    put_rom(0x0680FA, bytes.fromhex("8B 4B AB A5"))  # vanilla Prepare_ApplyRumbleToSprites
    put_rom(0x0993F3, bytes.fromhex("8B 4B AB 20"))  # vanilla AncillaAdd_DashTremor
    put_rom(0x098FBA, bytes.fromhex("8B 4B AB A2"))  # vanilla AncillaAdd_DashDust
    put_rom(0x008A5C, bytes.fromhex("A9 7E 8D 04 43"))  # vanilla $008A5C Link DMA continuation

    # Vanilla SubVelocityValues at $07E227 (mirrored at $87E227)
    put_rom(
        0x07E227,
        bytes([
            0x18, 0x10, 0x0A, 0x18, 0x10, 0x08, 0x08, 0x04,
            0x0C, 0x10, 0x09, 0x19, 0x14, 0x0D, 0x10, 0x08,
            0x40, 0x2A, 0x10, 0x08, 0x04, 0x02, 0x30, 0x18,
            0x20, 0x15, 0xF0, 0x00, 0xF0, 0x01,
        ]),
    )

    # Preimages asserted by Items/jump_feather.asm
    put_rom(0x0DA94B, bytes.fromhex("C2 30 A6 72"))
    put_rom(0x0DA114, bytes.fromhex("28 A1 38 A1"))
    put_rom(0x0DA128, bytes([0x00, 0x08, 0x10, 0x18] * 4))
    put_rom(0x0DA138, bytes([0x04, 0x0C, 0x14, 0x1C] * 4))

    # Preimages asserted by Items/gust_jar.asm
    put_rom(0x0DA435, bytes.fromhex("8C 54 03 C0 05"))
    put_rom(0x0683A1, bytes.fromhex("8E A0 0F 20 E2 84"))
    put_rom(0x08832D, bytes.fromhex("8E A0 0F BD 4A 0C"))
    put_rom(STUB_SPR_EXEC_SINGLE, bytes.fromhex("6B"))
    put_rom(STUB_RESET_SWIM, bytes.fromhex("6B"))

    rom_path = folder / "tap_roll_fixture.sfc"
    rom_path.write_bytes(image)

    asm = folder / "tap_roll_fixture.asm"
    asm.write_text(
        f"""lorom
!DISABLE_ITEMS = 0
!ENABLE_HORSE_FORM = 1
!LOG_ITEMS = 0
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

; Core symbols matching Core/symbols.asm & Core/ram.asm
!CurrentMask = $02B2
!LinkGraphics = $BC
InCutScene = $7E037B
DekuStick_State = ${DEKU_STICK_STATE:06X}
HeavySword_DizzyTimer = ${HEAVY_DIZZY:06X}
Link_ResetSwimmingState = ${STUB_RESET_SWIM:06X}
Link_TransformMask = ${STUB_LINK_TRANSFORM:06X}
SwitchHookOwned = $7EF3AE
ItemBindingButton = $7E02B6
GameState = $7EF3C5
CameraCache = $7E0618
Link_CancelDash = ${STUB_CANCEL_DASH:06X}
TimeState_SubColor_unused = $7E0660
struct TimeState $7E0660
  .SubColor: skip 2
endstruct
ColorSubEffect = $3A8200
Sprite_IceBlock = $D5
Sprite_SwapDiamond = $D6
!Stone_Marker = $E6
SprY = $0D00
SprX = $0D10
SprYH = $0D20
SprXH = $0D30
SprYSpeed = $0D40
SprXSpeed = $0D50
SprYRound = $0D60
SprXRound = $0D70
SprFrame = $0D90
SprState = $0DD0
SprTimerA = $0DF0
SprType = $0E20
SprSubtype = $0E30
SprNbrOAM = $0E40
SprHealth = $0E50
SprGfxProps = $0E60
SprRecoil = $0EA0
SprFloor = $0F20
SprYRecoil = $0F30
SprXRecoil = $0F40
SprHitbox = $0F60
SprHeight = $0F70
SprTimerF = $0F80
SprStunTimer = $0B58
SprDefl = $0CAA
SprMiscA = $0DA0
SprMiscC = $0DC0
SprDeath = $0E80
SprBulletproof = $0BA0
Stone_SwitchX = $2B8000
Stone_SwitchY = $2B8008
Ancilla_CheckSpriteCollision_long = $088D68
ApplyLinksMovementToCamera = $028053
Overworld_OperateCameraScroll_Long = $028053
SpriteSFX_QueueSFX2WithPan = $028053
Sprite_GetTileAttr = $028053

; TapRoll WRAM equates matching Core/symbols.asm
!TAP_ROLL_WRAM_DEFINED = 1
TapRoll_Marker     = ${TAP_MARKER:06X}
TapRoll_State      = ${TAP_STATE:06X}
TapRoll_Timer      = ${TAP_TIMER:06X}
TapRoll_Dir        = ${TAP_DIR:06X}
TapRoll_Frame      = ${TAP_FRAME:06X}
TapRoll_Active     = ${TAP_ACTIVE:06X}
TapRoll_LastFrame  = ${TAP_LAST_FRAME:06X}
TapRoll_PrevX      = ${TAP_PREV_X:06X}
TapRoll_PrevY      = ${TAP_PREV_Y:06X}
TapRoll_StallCount = ${TAP_STALL:06X}

; Stubs for Epona speed, vanilla Link_PerformDash ($07B281), and Link_HandleAPress exits
org ${STUB_HORSE_SPEED:06X}
HorseSpeed_GetSubVel:
  LDA.b #$33
  CLC
  RTL

; Minimal authentic vanilla Link_PerformDash ($07B281) mirroring usdasm bank_07.asm:10371-10410
org $07B281
Vanilla_Link_PerformDash:
  LDA.w $02F5 : BNE .exit
  LDA.w $0314 : ORA.w $02EC : BNE .exit
  BIT.w $0308 : BMI .exit
  STZ.b $3B
  LDA.b #$1D : STA.w $0374
  LDA.b #$40 : STA.w $02F1
  LDA.b #$11 : STA.b $5D
  LDA.b #$01 : STA.w $0372
  LDA.b $3A : AND.b #$80 : STA.b $3A
  STZ.w $0308 : STZ.w $0301
  STZ.b $48 : STZ.b $6B
  LDA.b #$01 : STA.l $7E1F95 ; Test_PerformDashCalled
.exit
  RTS

; Link_HandleAPress continuation after $079C36 hook:
; $079C3B = vanilla dispatch performed (STX $036C already executed) -> Test_APressDispatched = 1
org $079C3B
  LDA.b #$01 : STA.l $7E1F93 ; Test_APressDispatched
  RTL

; $079C4C = vanilla .no_a_press (STZ $3B : RTS -> in fixture record flag & RTL)
org $079C4C
  STZ.b $3B
  LDA.b #$01 : STA.l $7E1F94 ; Test_APressNoA
  RTL

; Assemble real Masks/bunny_hood.asm (tests $20AF20 LinkState_BunnyHoodRun -> TapRoll_GetSubVel!)
org $07F800
pushpc
org $37F000
Mask_LoadSp7PaletteTimed:
  RTL
incsrc "{(ROOT / 'Masks/bunny_hood.asm').as_posix()}"
pullpc

; Assemble real Items/tap_roll.asm BEFORE jump_feather.asm (exact Oracle_main.asm order!)
incsrc "{(ROOT / 'Items/tap_roll.asm').as_posix()}"

; Assemble real Items/jump_feather.asm (chains DrawPose + NmiUpload to TapRoll!)
incsrc "{(ROOT / 'Items/jump_feather.asm').as_posix()}"

; Assemble real Items/gust_jar.asm (chains GustJar_NmiUpload -> FeatherFlip_NmiUpload -> TapRoll_NmiUpload!)
incsrc "{(ROOT / 'Items/gust_jar.asm').as_posix()}"

; LinkOAM_DrawPose ($0DA94B) harness exits
org $0DA94F
  SEP #$30
  LDA.b #$01 : STA.l $7E1F90 ; Test_PoseVanillaFlag
  TXA : STA.l $7E1F92
  RTL

org ${STUB_FINAL_ADJ:06X}
  SEP #$30
  LDA.b #$01 : STA.l $7E1F91 ; Test_PoseCustomFlag
  RTL

; Observable harness stubs for vanilla Prepare_ApplyRumbleToSprites ($0680FA) &
; AncillaAdd_DashTremor ($0993F3) installed AFTER Items/tap_roll.asm asserts their preimages.
org $0680FA
Test_Prepare_ApplyRumbleToSprites:
  PHB : PHK : PLB
  LDA.l $7E1F96 : INC A : STA.l $7E1F96 ; Test_RumbleCallCount
  LDA.b $2F : STA.l $7E1F97             ; Test_RumbleFacing
  ; Simulate vanilla ApplyRumbleToSprites popping an Overworld tree apple in slot 0 ($0CAA=$02, $0E90=1)
  LDA.w $0CAA : AND.b #$02 : BEQ .no_apple
  LDA.w $0E90 : BEQ .no_apple
    STZ.w $0E90
    LDA.b #$30 : STA.w $0F80            ; apple hops out of tree!
    LDA.b #$10 : STA.w $0D50
    LDA.b #$30 : STA.w $0EE0
    LDA.b #$FF : STA.w $0B58
    LDA.b #$30 : STA.w $012F            ; vanilla SFX3.$30 (overwritten by SFX3.$03 unless $1B/$32)
  .no_apple
  PLB
  RTL

org $0993F3
Test_AncillaAdd_DashTremor:
  PHB : PHK : PLB
  STA.l $7E1F9A                         ; Test_TremorArgA (expect $1D)
  TYA : STA.l $7E1F9B                   ; Test_TremorArgY (expect $01)
  LDA.l $7E1F98 : INC A : STA.l $7E1F98 ; Test_TremorCallCount
  LDA.l $7E1F99 : BNE .full             ; Test_TremorForceFull -> return C=1
    LDX.b #$02                          ; allocate ancilla slot 2
    LDA.b #$10 : STA.w $0C5E, X         ; vanilla 16-frame charge before TapRoll trims to 5f!
    PLB : CLC : RTL
  .full
  PLB : SEC : RTL

org $098FBA
Test_AncillaAdd_DashDust:
  PHB : PHK : PLB
  STA.l $7E1FA1                         ; Test_DashDustArgA (expect $1E)
  TYA : STA.l $7E1FA2                   ; Test_DashDustArgY (expect $00)
  LDA.l $7E1FA0 : INC A : STA.l $7E1FA0 ; Test_DashDustCallCount
  PLB : CLC : RTL

; $008A0C In-Place Link DMA Prefix continuation harnesses (installed AFTER preimage asserts):
org $008A12
  LDA.b #$01 : STA.l $7E1F9C ; Test_DmaNative8A12
  RTL

org $008A5C
  LDA.b #$01 : STA.l $7E1F9D ; Test_DmaCont8A5C
  STX.w $1F9E                ; capture 16-bit X
  RTL
"""
    )

    res = subprocess.run(
        [
            "asar",
            "--no-title-check",
            "--fix-checksum=off",
            "--symbols=wla",
            f"-I{ROOT}",
            f"-I{ROOT / 'Items'}",
            str(asm),
            str(rom_path),
        ],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
    )
    assert res.returncode == 0, f"asar failed:\n{res.stdout}\n{res.stderr}"
    labels = {
        m[3]: int(m[1] + m[2], 16)
        for m in re.finditer(
            r"(?m)^([\da-fA-F]{2}):([\da-fA-F]{4}) (\S+)$",
            rom_path.with_suffix(".sym").read_text(),
        )
    }
    return rom_path.read_bytes(), labels


class TapRollFixture(Fixture):
    def __init__(self, lib, rom: bytes, labels: dict[str, int]):
        super().__init__(lib, rom, labels)
        self.stubs = {}
        self.hw_regs: dict[int, int] = {
            0x2116: 0,
            0x2117: 0,
            0x4302: 0,
            0x4303: 0,
            0x4304: 0x7E,
            0x4305: 0,
            0x4306: 0,
        }
        self.vram = bytearray(0x10000)
        self.dma_transfers: list[tuple[int, int, int]] = []

    @property
    def dma_src_bank(self) -> int:
        return self.hw_regs[0x4304]

    @dma_src_bank.setter
    def dma_src_bank(self, v: int) -> None:
        self.hw_regs[0x4304] = v & 0xFF

    @property
    def dma_src_lo(self) -> int:
        return self.hw_regs[0x4302]

    @property
    def dma_src_hi(self) -> int:
        return self.hw_regs[0x4303]

    def write(self, addr: int, val: int) -> None:
        bank = (addr >> 16) & 0xFF
        off = addr & 0xFFFF
        if bank in (0x00, 0x7E) or (bank < 0x40 and off < 0x6000):
            if off in (0x2116, 0x2117, 0x4302, 0x4303, 0x4304, 0x4305, 0x4306):
                self.hw_regs[off] = val & 0xFF
                return
            if off == 0x420B:
                if val & 0x01:
                    vm = self.hw_regs[0x2116] | (self.hw_regs[0x2117] << 8)
                    src_lo = self.hw_regs[0x4302] | (self.hw_regs[0x4303] << 8)
                    src_bank = self.hw_regs[0x4304]
                    size = self.hw_regs[0x4305] | (self.hw_regs[0x4306] << 8)
                    if size == 0:
                        size = 0x10000
                    payload = bytes(self.read((src_bank << 16) | ((src_lo + i) & 0xFFFF)) for i in range(size))
                    vbyte = (vm * 2) & 0xFFFF
                    self.vram[vbyte : vbyte + size] = payload
                    self.dma_transfers.append((vm, (src_bank << 16) | src_lo, size))
                    new_src = (src_lo + size) & 0xFFFF
                    self.hw_regs[0x4302] = new_src & 0xFF
                    self.hw_regs[0x4303] = (new_src >> 8) & 0xFF
                    new_vm = (vm + (size // 2)) & 0xFFFF
                    self.hw_regs[0x2116] = new_vm & 0xFF
                    self.hw_regs[0x2117] = (new_vm >> 8) & 0xFF
                    self.hw_regs[0x4305] = 0
                    self.hw_regs[0x4306] = 0
                return
        super().write(addr, val)

    def reset_mc_human(self, *, direction: int = 0x02, boots: bool = True) -> None:
        for i in range(len(self.ram)):
            self.ram[i] = 0
        self.put(0x7E0010, 0x09)  # Overworld
        self.put(0x7E0011, 0x00)
        self.put(0x7E001A, 0x10)  # frame counter
        self.put(0x7E0020, 0x80)  # Link Y = $0180
        self.put(0x7E0021, 0x01)
        self.put(0x7E0022, 0x80)  # Link X = $0180
        self.put(0x7E0023, 0x01)
        self.put(0x7E0024, 0xFF)  # Grounded Z
        self.put(0x7E0025, 0xFF)
        self.put(0x7E002F, direction)
        self.put(0x7E005D, 0x00)  # LinkState_Default
        self.put(0x7E0065, 0x20)  # BG priority
        self.put(0x7E00BC, 0x10)  # 16-bit MC Link GFX
        self.put(0x7E00E2, 0x10)  # BG scroll X = $0110 -> SX = $70
        self.put(0x7E00E3, 0x01)
        self.put(0x7E00E8, 0x20)  # BG scroll Y = $0120 -> SY = $60
        self.put(0x7E00E9, 0x01)
        self.put(0x7E02B2, 0x00)  # !CurrentMask = Human
        self.put(0x7E02E0, 0x00)  # Not bunny
        self.put(0x7E0347, 0x0E)  # SP-7 Mail palette
        self.put(0x7E0352, 0x20)  # OAM slot base offset ($20 -> $0820 Head, $0824 Body)
        self.put(0x7E0ADC, 0x34)
        self.put(0x7E0ADD, 0x12)
        self.put(0x7EF379, 0xE4 if boots else 0xE0)  # AbilityFlags (bit 2 = $04 Pegasus Boots)
        # Seed shadow sentinel OAM slot ($081C) and protected VRAM
        self.put(0x7E081C, 0x70)
        self.put(0x7E081D, 0x72)
        self.put(0x7E081E, 0x28)
        self.put(0x7E081F, 0x24)
        self.seed_protected_vram()

    def seed_protected_vram(self) -> None:
        for i in range(len(self.vram)):
            self.vram[i] = 0xA5
        self.dma_transfers.clear()
        self.dma_src_bank = 0x7E

    def assert_protected_vram_untouched(self) -> None:
        for name, w_start, w_end in PROTECTED_VRAM_RANGES:
            b0, b1 = w_start * 2, w_end * 2
            slice_bytes = self.vram[b0:b1]
            if any(b != 0xA5 for b in slice_bytes):
                raise AssertionError(
                    f"Protected VRAM {name} (${w_start:04X}-${w_end - 1:04X}) was clobbered!"
                )

    def call_jsl(
        self,
        addr: int,
        *,
        a: int = 0,
        x: int = 0,
        y: int = 0,
        db: int = 0x07,
        mf: int = 1,
        xf: int = 1,
        max_steps: int = 20000,
    ) -> Cpu:
        c = self.cpu
        c.a, c.x, c.y = a, x, y
        c.db, c.dp = db, 0
        c.mf, c.xf = mf, xf
        c.c = c.z = c.n = c.v = c.d = False
        c.sp = 0x01F0
        sp0 = c.sp
        self.put(sp0, 0x00)
        self.put(sp0 - 1, 0x6F)
        self.put(sp0 - 2, 0xFF)
        c.sp -= 3
        c.k = (addr >> 16) & 0xFF
        c.pc = addr & 0xFFFF
        for _ in range(max_steps):
            pc = (c.k << 16) | c.pc
            if pc == 0x007000:
                if c.sp != sp0:
                    raise AssertionError(f"Stack imbalance at ${addr:06X}: sp=${c.sp:04X} != ${sp0:04X}")
                return c
            self.lib.cpu_runOpcode(self.p)
        raise AssertionError(f"Instruction ceiling exceeded at ${addr:06X} (pc=${(c.k<<16)|c.pc:06X})")

    def press_a_hook(self, *, action_x: int = 0x02, ability_a: int = 0x04) -> tuple[bool, bool]:
        """Executes real $079C36 hook (TapRoll_OnAPressHook) and returns (dispatched, no_a_press)."""
        self.put(0x7E1F93, 0)
        self.put(0x7E1F94, 0)
        self.put(0x7E1F95, 0)
        self.put(0x7E00F6, self.ram[0x00F6] | 0x80)
        self.put(0x7E00F2, self.ram[0x00F2] | 0x80)
        self.call_jsl(0x079C36, a=ability_a, x=action_x, db=0x07, mf=1, xf=1)
        return bool(self.ram[0x1F93]), bool(self.ram[0x1F94])

    def tick_roll(self) -> None:
        self.put(0x7E001A, (self.ram[0x001A] + 1) & 0xFF)
        self.call_jsl(self.addr("TapRoll_FrameTick"), db=0x07, mf=1, xf=1)

    def query_subvel(self, vel_x: int = 0x00) -> int:
        c = self.call_jsl(self.addr("LinkState_BunnyHoodRun"), a=0, x=vel_x, db=0x07, mf=1, xf=1)
        assert not c.c, "LinkState_BunnyHoodRun/TapRoll_GetSubVel must exit with C=0"
        return c.a & 0xFF

    def draw_pose_hook(self) -> tuple[bool, bool]:
        self.put(0x7E1F90, 0)
        self.put(0x7E1F91, 0)
        self.put(0x7E1F92, 0)
        self.call_jsl(0x0DA94B, a=0, x=0, y=0, db=0x0D, mf=1, xf=1)
        return bool(self.ram[0x1F90]), bool(self.ram[0x1F91])

    def run_nmi_upload(self) -> list[tuple[int, int, int]]:
        """Run legacy GustJar_NmiUpload -> FeatherFlip_NmiUpload tail (must perform 0 Roll/Flip DMA)."""
        self.dma_transfers.clear()
        self.dma_src_bank = 0x7E
        c = self.call_jsl(self.addr("GustJar_NmiUpload"), a=0x55, x=0x1234, y=0x5678, db=0x00, mf=1, xf=0)
        assert (c.a & 0xFF) == 0x55, "NMI upload clobbered A"
        assert c.x == 0x1234 and c.y == 0x5678, "NMI upload clobbered X/Y"
        assert c.db == 0x00, "NMI upload clobbered DBR"
        return list(self.dma_transfers)

    def run_dma_prefix(self) -> tuple[bool, bool, list[tuple[int, int, int]], int, int]:
        """Run chained FeatherFlip_LinkDmaPrefix -> TapRoll_LinkDmaPrefix in exact $008A0C entry state.
        Returns (cont_8a5c, native_8a12, dma_transfers, x_out, vmaddr_out)."""
        self.dma_transfers.clear()
        self.put(0x7E1F9C, 0)
        self.put(0x7E1F9D, 0)
        self.put(0x7E1F9E, 0xEF)
        self.put(0x7E1F9F, 0xBE)
        self.hw_regs[0x2116] = 0x00
        self.hw_regs[0x2117] = 0x00
        self.hw_regs[0x4304] = 0x10  # Link GFX bank from $008A01
        self.call_jsl(self.addr("FeatherFlip_LinkDmaPrefix"), a=0x10, x=0x1234, y=0x5678, db=0x00, mf=1, xf=0)
        x_out = self.ram[0x1F9E] | (self.ram[0x1F9F] << 8)
        vm = self.hw_regs[0x2116] | (self.hw_regs[0x2117] << 8)
        return (
            bool(self.ram[0x1F9D]),
            bool(self.ram[0x1F9C]),
            list(self.dma_transfers),
            x_out,
            vm,
        )


class TapRollTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        lakesnes = find_lakesnes()
        cls.tmp = tempfile.TemporaryDirectory(prefix="oos_tap_roll_")
        tmp_path = Path(cls.tmp.name)
        so = tmp_path / "libcpu.so"
        subprocess.run(
            [
                "cc",
                "-O2",
                "-shared",
                "-fPIC",
                str(lakesnes / "snes/cpu.c"),
                str(lakesnes / "snes/statehandler.c"),
                "-o",
                str(so),
            ],
            check=True,
        )
        cls.lib = C.CDLL(str(so))
        cls.lib.cpu_init.restype = C.POINTER(Cpu)
        cls.lib.cpu_init.argtypes = [C.c_void_p, C.c_void_p, C.c_void_p, C.c_void_p]
        cls.lib.cpu_reset.argtypes = [C.POINTER(Cpu)]
        cls.lib.cpu_runOpcode.argtypes = [C.POINTER(Cpu)]
        cls.rom, cls.labels = _assemble_tap_roll_rom(tmp_path)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.tmp.cleanup()

    def make_fixture(self) -> TapRollFixture:
        return TapRollFixture(self.lib, self.rom, self.labels)

    def test_art_generator_and_palette_invariants(self) -> None:
        r = subprocess.run(
            [sys.executable, str(ROOT / "Scripts/Generate/build_roll_art.py"), "--check"],
            capture_output=True,
            text=True,
        )
        self.assertEqual(r.returncode, 0, msg=f"build_roll_art.py --check failed:\n{r.stdout}\n{r.stderr}")
        raw = (ROOT / "Data/graphics/link/tap_roll.4bpp").read_bytes()
        self.assertEqual(len(raw), 5376)
        self.assertEqual(raw, roll_art.build_4bpp())

        for spec in roll_art.ALL_FRAMES:
            t0, t1 = roll_art.split_into_two_tiles(spec)
            used = {px for tile in (t0, t1) for row in tile for px in row if px != 0}
            self.assertNotIn(15, used, f"{spec.name} uses forbidden index 15")
            self.assertTrue(used & {9, 10, 11, 12}, f"{spec.name} must use SP-7 Mail tunic shades 9..12")

        # Verify exact Python <-> compiled ROM OAM offset tables across all 21 frames
        def read_s8(label: str) -> list[int]:
            addr = self.labels[label]
            pc = ((addr >> 16) & 0x7F) * 0x8000 + (addr & 0x7FFF)
            vals = list(self.rom[pc : pc + 21])
            return [v - 256 if v >= 128 else v for v in vals]

        self.assertEqual(read_s8("TapRoll_Tile0X"), [s.oam_offsets[0] for s in roll_art.ALL_FRAMES])
        self.assertEqual(read_s8("TapRoll_Tile0Y"), [s.oam_offsets[1] for s in roll_art.ALL_FRAMES])
        self.assertEqual(read_s8("TapRoll_Tile1X"), [s.oam_offsets[2] for s in roll_art.ALL_FRAMES])
        self.assertEqual(read_s8("TapRoll_Tile1Y"), [s.oam_offsets[3] for s in roll_art.ALL_FRAMES])

    def test_tap_and_release_a_launches_4dir_roll_oam_vram_and_recovery(self) -> None:
        raw_art = (ROOT / "Data/graphics/link/tap_roll.4bpp").read_bytes()
        # (facing_dir, dir_base, dpad_bit, expect_hflip, boots_owned, move_dx, move_dy)
        cases = [
            (0x02, 0,  0x04, False, True,   0,  2),  # Down (with Boots)
            (0x00, 14, 0x08, False, False,  0, -2),  # Up (WITHOUT Boots -> still rolls!)
            (0x04, 7,  0x02, False, True,  -2,  0),  # Left
            (0x06, 7,  0x01, True,  False,  2,  0),  # Right (H-flip + mirrored dx)
        ]

        for direction, dir_base, dpad_bit, expect_hflip, boots, mdx, mdy in cases:
            with self.subTest(direction=direction, boots=boots):
                f = self.make_fixture()
                f.reset_mc_human(direction=direction, boots=boots)

                # Frame 0: Press A in open space (X=2) -> arms State=1, leaves $F6 untouched, no dash!
                dispatched, no_a = f.press_a_hook(action_x=0x02, ability_a=0x04 if boots else 0x00)
                self.assertFalse(dispatched)
                self.assertTrue(no_a)
                self.assertEqual(f.ram[0x00F6] & 0x80, 0x80, "$F6 bit 7 must stay intact for Frame 0 NPC talk")
                self.assertEqual(f.ram[0x10000 + (TAP_STATE & 0xFFFF)], 1)
                self.assertEqual(f.ram[0x10000 + (TAP_TIMER & 0xFFFF)], 1)
                self.assertEqual(f.ram[0x10000 + (TAP_ACTIVE & 0xFFFF)], 0)
                self.assertEqual(f.ram[0x005D], 0x00, "Must NOT jump into LinkState_Dashing during tap window")
                self.assertEqual(f.ram[0x0372], 0x00)

                # Hold A for 3 frames (frames 1..3), then release on frame 4!
                for h in range(2, 5):
                    f.put(0x7E00F2, 0x80)
                    f.tick_roll()
                    self.assertEqual(f.ram[0x10000 + (TAP_STATE & 0xFFFF)], 1)
                    self.assertEqual(f.ram[0x10000 + (TAP_TIMER & 0xFFFF)], h)
                    self.assertEqual(f.ram[0x005D], 0x00)

                # Release A! Provide noisy player buttons (Start=$10 + B=$80 + wrong D-pad) to verify masking
                f.put(0x7E00F2, 0x00)
                f.put(0x7E00F6, 0x40)  # X button noise
                f.put(0x7E00F0, 0xD0)  # B+Y+Start noise
                f.put(0x7E00F4, 0xD0)
                f.tick_roll()

                # Roll launched immediately on release frame!
                self.assertEqual(f.ram[0x10000 + (TAP_STATE & 0xFFFF)], 2)
                self.assertEqual(f.ram[0x10000 + (TAP_TIMER & 0xFFFF)], TAP_ACTIVE_FRAMES)
                self.assertEqual(f.ram[0x10000 + (TAP_ACTIVE & 0xFFFF)], 1)
                self.assertEqual(f.ram[0x012E], TAP_SFX, "Must queue crisp agile tumble whoosh SFX2.$21")
                self.assertEqual(f.ram[0x00F0], 0x10 | dpad_bit, "Must lock D-pad to roll dir, strip B/Y, keep Start")
                self.assertEqual(f.ram[0x00F4], 0x10, "Must strip B/Y/D-pad new presses, keep Start")
                self.assertEqual(f.ram[0x00F2], 0x00, "Must strip A/X/L/R held")
                self.assertEqual(f.ram[0x00F6], 0x00, "Must strip A/X/L/R new presses")

                # Verify velocity overrides during State 2
                self.assertEqual(f.query_subvel(0x00), TAP_SPEED)
                self.assertEqual(f.query_subvel(0x0C), TAP_SLOSH_SPEED)
                self.assertEqual(f.query_subvel(0x02), 0x0A, "Non-ground/slosh index must fall back to vanilla")

                # Verify all 18 active frames + 6 recovery frames = 24 rendered frames
                seen_frames: list[int] = []
                prev_uploaded_frame: int | None = None
                upload_frames = 0
                zero_dma_frames = 0
                for step in range(TAP_ACTIVE_FRAMES + TAP_RECOVER_FRAMES):
                    if step > 0:
                        # Simulate Link moving along roll axis under vanilla Link_HandleVelocity
                        f.put(0x7E0022, (f.ram[0x0022] + mdx) & 0xFF)
                        f.put(0x7E0020, (f.ram[0x0020] + mdy) & 0xFF)
                        f.put(0x7E00F0, 0x00)
                        f.put(0x7E00F2, 0x00)
                        f.tick_roll()

                    expected_state = 2 if step < TAP_ACTIVE_FRAMES else 3
                    expected_sub = EXPECTED_TIMELINE[step] if step < TAP_ACTIVE_FRAMES else 6
                    expected_frame = dir_base + expected_sub
                    seen_frames.append(expected_frame)

                    self.assertEqual(f.ram[0x10000 + (TAP_STATE & 0xFFFF)], expected_state)
                    self.assertEqual(f.ram[0x10000 + (TAP_FRAME & 0xFFFF)], expected_frame)
                    self.assertEqual(f.ram[0x10000 + (TAP_ACTIVE & 0xFFFF)], 1)

                    # Velocity during recovery drops cleanly to $0C / $0A
                    if expected_state == 3:
                        self.assertEqual(f.query_subvel(0x00), TAP_RECOVER_SPEED)
                        self.assertEqual(f.query_subvel(0x0C), TAP_SLOSH_RECOVER)

                    # Shield check in M16/X16 must see C=1 and preserve 16-bit X/Y high bytes!
                    c_act = f.call_jsl(
                        f.addr("TapRoll_IsActive"), a=0xBEEF, x=0x1122, y=0x3344, db=0x0D, mf=0, xf=0
                    )
                    self.assertTrue(c_act.c)
                    self.assertEqual((c_act.a, c_act.x, c_act.y), (0xBEEF, 0x1122, 0x3344))

                    # DrawPose hook ($0DA94B) emits BOTH 16x16 OAM tiles & preserves shadow
                    vanilla_hit, custom_hit = f.draw_pose_hook()
                    self.assertFalse(vanilla_hit)
                    self.assertTrue(custom_hit)
                    # Ground shadow at $081C untouched!
                    self.assertEqual(list(f.ram[0x081C:0x0820]), [0x70, 0x72, 0x28, 0x24])

                    spec = roll_art.ALL_FRAMES[expected_frame]
                    dx0, dy0, dx1, dy1 = spec.oam_offsets
                    if expect_hflip:
                        dx0, dx1 = -dx0, -dx1
                    base_sx = ((f.ram[0x0023] << 8) | f.ram[0x0022]) - 0x0110
                    base_sy = ((f.ram[0x0021] << 8) | f.ram[0x0020]) - 0x0120
                    expect_attr = (0x20 | 0x0E) | (0x40 if expect_hflip else 0x00)
                    # Tile 0 (Head slot $0820, CHR $00)
                    self.assertEqual(f.ram[0x0820], (base_sx + dx0) & 0xFF)
                    self.assertEqual(f.ram[0x0821], (base_sy + dy0) & 0xFF)
                    self.assertEqual(f.ram[0x0822], 0x00)
                    self.assertEqual(f.ram[0x0823], expect_attr)
                    self.assertEqual(f.ram[0x0A28], 0x02)
                    # Tile 1 (Body slot $0824, CHR $02)
                    self.assertEqual(f.ram[0x0824], (base_sx + dx1) & 0xFF)
                    self.assertEqual(f.ram[0x0825], (base_sy + dy1) & 0xFF)
                    self.assertEqual(f.ram[0x0826], 0x02)
                    self.assertEqual(f.ram[0x0827], expect_attr)
                    self.assertEqual(f.ram[0x0A29], 0x02)

                    # In-Place $008A0C Prefix DMA: 256 B ONLY on pose change, 0 B on held frames!
                    cont_8a5c, native_8a12, dmas, x_out, vm_out = f.run_dma_prefix()
                    self.assertTrue(cont_8a5c, f"step {step}: must skip vanilla 320 B -> $008A5C")
                    self.assertFalse(native_8a12)
                    self.assertEqual(x_out, 0x0040, "Must leave X=$0040 for $008A5C")
                    self.assertEqual(vm_out, 0x4050, "Must leave VMADDR=$4050 for $008A5C")
                    self.assertEqual(f.ram[0x10000 + (FLIP_ROLL_TAG & 0xFFFF)], 0x80 | expected_frame)
                    if expected_frame != prev_uploaded_frame:
                        upload_frames += 1
                        self.assertEqual(len(dmas), 2)
                        self.assertEqual((dmas[0][0], dmas[0][2]), (0x4000, 0x80))
                        self.assertEqual((dmas[1][0], dmas[1][2]), (0x4100, 0x80))
                        art_slice = raw_art[expected_frame * 256 : (expected_frame + 1) * 256]
                        self.assertEqual(bytes(f.vram[0x8000:0x8080]), art_slice[0:128])
                        self.assertEqual(bytes(f.vram[0x8200:0x8280]), art_slice[128:256])
                        prev_uploaded_frame = expected_frame
                    else:
                        zero_dma_frames += 1
                        self.assertEqual(dmas, [], f"step {step}: held roll pose must perform 0 B DMA!")
                    f.assert_protected_vram_untouched()
                    # Legacy tail NmiUpload must perform 0 redundant DMA!
                    self.assertEqual(f.run_nmi_upload(), [])

                self.assertEqual(len(seen_frames), 24)
                self.assertEqual(upload_frames, 7, "24f roll has exactly 7 pose changes (0..6)")
                self.assertEqual(zero_dma_frames, 17, "17 held roll frames must perform 0 B DMA")

                # Frame 25: recovery timer hits 0 -> restores native Link & $008A12 fallback!
                f.tick_roll()
                self.assertEqual(f.ram[0x1FA0], 1, "Entering dry-ground recovery must spawn 1 dash-dust puff")
                self.assertEqual((f.ram[0x1FA1], f.ram[0x1FA2]), (0x1E, 0x00))
                self.assertEqual(f.ram[0x10000 + (TAP_STATE & 0xFFFF)], 0)
                self.assertEqual(f.ram[0x10000 + (TAP_ACTIVE & 0xFFFF)], 0)
                self.assertEqual(f.query_subvel(0x00), 0x18, "Vanilla walk velocity $18 must restore")
                vanilla_hit, custom_hit = f.draw_pose_hook()
                self.assertTrue(vanilla_hit)
                self.assertFalse(custom_hit)
                cont_8a5c, native_8a12, dmas, _, vm_out = f.run_dma_prefix()
                self.assertFalse(cont_8a5c)
                self.assertTrue(native_8a12, "Idle prefix must fall through to vanilla $008A12")
                self.assertEqual(vm_out, 0x4100)
                self.assertEqual(dmas, [])
                self.assertEqual(f.ram[0x10000 + (FLIP_ROLL_TAG & 0xFFFF)], 0xFF)

        # Shallow water / tall grass ($0351 != 0) must skip DashDust on recovery
        f_wet = self.make_fixture()
        f_wet.reset_mc_human(direction=0x00)
        f_wet.put(0x7E0351, 0x01)
        f_wet.press_a_hook(action_x=0x02, ability_a=0x00)
        f_wet.put(0x7E00F2, 0x00)
        f_wet.tick_roll()
        for step in range(TAP_ACTIVE_FRAMES - 1):
            f_wet.put(0x7E0020, (f_wet.ram[0x0020] - 2) & 0xFF)
            f_wet.tick_roll()
        f_wet.put(0x7E0020, (f_wet.ram[0x0020] - 2) & 0xFF)
        f_wet.tick_roll()
        self.assertEqual(f_wet.ram[0x10000 + (TAP_STATE & 0xFFFF)], 3)
        self.assertEqual(f_wet.ram[0x1FA0], 0, "Shallow water / tall grass ($0351 != 0) must skip dash dust")

    def test_hold_a_skips_roll_and_enters_tuned_pegasus_boots_charge(self) -> None:
        # Case 1: Holding A past 11f window with Pegasus Boots enters Link_PerformDash with $0374=$22!
        f = self.make_fixture()
        f.reset_mc_human(direction=0x06, boots=True)
        dispatched, no_a = f.press_a_hook(action_x=0x02, ability_a=0x04)
        self.assertFalse(dispatched)
        self.assertTrue(no_a)

        # Frames 1..10 (Timer 2..11): quiet hold window — NO dash charge, NO roll!
        for expected_timer in range(2, TAP_WINDOW + 1):
            f.put(0x7E00F2, 0x80)
            f.tick_roll()
            self.assertEqual(f.ram[0x10000 + (TAP_STATE & 0xFFFF)], 1)
            self.assertEqual(f.ram[0x10000 + (TAP_TIMER & 0xFFFF)], expected_timer)
            self.assertEqual(f.ram[0x005D], 0x00, f"Dash must stay deferred on hold frame {expected_timer}")
            self.assertEqual(f.ram[0x0372], 0x00)
            self.assertEqual(f.ram[0x1F95], 0x00)

        # Frame 11 (12th frame holding A): threshold crossed -> enters vanilla Link_PerformDash with $0374=$22!
        f.put(0x7E00F2, 0x80)
        f.tick_roll()
        self.assertEqual(f.ram[0x10000 + (TAP_STATE & 0xFFFF)], 0)
        self.assertEqual(f.ram[0x10000 + (TAP_ACTIVE & 0xFFFF)], 0)
        self.assertEqual(f.ram[0x1F95], 1, "Vanilla Link_PerformDash ($07B281) must be called")
        self.assertEqual(f.ram[0x005D], 0x11, "LinkState_Dashing must engage")
        self.assertEqual(f.ram[0x0372], 0x01)
        self.assertEqual(f.ram[0x02F1], 0x40)
        self.assertEqual(f.ram[0x036C], 0x02)
        self.assertEqual(f.ram[0x0374], TAP_BOOTS_CHARGE, "Charge timer must be tuned to $22 (34f -> 46f total)")
        # Total hold before dash launch = 11 window + 34 charge + 1 launch = 46f (+14f vs vanilla 32f)
        self.assertEqual(TAP_WINDOW + TAP_BOOTS_CHARGE + 1, 46)

        # Case 2: Releasing A right at the 11th frame boundary STILL triggers Tap-to-Roll!
        f2 = self.make_fixture()
        f2.reset_mc_human(direction=0x02, boots=True)
        f2.press_a_hook(action_x=0x02, ability_a=0x04)
        for _ in range(TAP_WINDOW - 1):
            f2.put(0x7E00F2, 0x80)
            f2.tick_roll()
        self.assertEqual(f2.ram[0x10000 + (TAP_TIMER & 0xFFFF)], TAP_WINDOW)
        f2.put(0x7E00F2, 0x00)  # release right on frame 11!
        f2.tick_roll()
        self.assertEqual(f2.ram[0x10000 + (TAP_STATE & 0xFFFF)], 2)
        self.assertEqual(f2.ram[0x10000 + (TAP_ACTIVE & 0xFFFF)], 1)
        self.assertEqual(f2.ram[0x005D], 0x00)

        # Case 3: Holding A >= 12f WITHOUT Pegasus Boots disarms silently (no dash, no roll)
        f3 = self.make_fixture()
        f3.reset_mc_human(direction=0x02, boots=False)
        f3.press_a_hook(action_x=0x02, ability_a=0x00)
        for _ in range(TAP_WINDOW):
            f3.put(0x7E00F2, 0x80)
            f3.tick_roll()
        self.assertEqual(f3.ram[0x10000 + (TAP_STATE & 0xFFFF)], 0)
        self.assertEqual(f3.ram[0x10000 + (TAP_ACTIVE & 0xFFFF)], 0)
        self.assertEqual(f3.ram[0x005D], 0x00)
        self.assertEqual(f3.ram[0x1F95], 0)

    def test_interactables_npc_dialogue_and_carrying_never_hijacked(self) -> None:
        # 1. Every non-open-space A action (X != 2) passes through immediately with zero delay
        for action_x in (0x00, 0x01, 0x03, 0x04, 0x05, 0x06, 0x07):
            f = self.make_fixture()
            f.reset_mc_human(direction=0x00, boots=True)
            dispatched, no_a = f.press_a_hook(action_x=action_x, ability_a=0x40)
            self.assertTrue(dispatched, f"Action X={action_x} must dispatch vanilla immediately")
            self.assertFalse(no_a)
            self.assertEqual(f.ram[0x036C], action_x)
            self.assertEqual(f.ram[0x10000 + (TAP_STATE & 0xFFFF)], 0)

            # Also verify ability_a == 0 branches to .no_a_press cleanly
            f2 = self.make_fixture()
            f2.reset_mc_human(direction=0x00, boots=True)
            dispatched2, no_a2 = f2.press_a_hook(action_x=action_x, ability_a=0x00)
            self.assertFalse(dispatched2)
            self.assertTrue(no_a2)
            self.assertEqual(f2.ram[0x10000 + (TAP_STATE & 0xFFFF)], 0)

        # 2. NPC Dialogue opened on Frame 0 ($10=$0E, $11=$02):
        #    (a) In-Place DMA Prefix during $10=$0E immediately disarms State=1 & falls through to $008A12
        f_npc = self.make_fixture()
        f_npc.reset_mc_human(direction=0x00, boots=True)
        f_npc.press_a_hook(action_x=0x02, ability_a=0x04)
        self.assertEqual(f_npc.ram[0x10000 + (TAP_STATE & 0xFFFF)], 1)
        f_npc.put(0x7E0010, 0x0E)
        f_npc.put(0x7E0011, 0x02)
        cont_npc, nat_npc, dmas_npc, _, vm_npc = f_npc.run_dma_prefix()
        self.assertFalse(cont_npc)
        self.assertTrue(nat_npc)
        self.assertEqual(vm_npc, 0x4100)
        self.assertEqual(dmas_npc, [])
        self.assertEqual(f_npc.ram[0x10000 + (TAP_STATE & 0xFFFF)], 0, "Prefix on $0E must disarm TapRoll State=1")
        self.assertEqual(f_npc.ram[0x10000 + (FLIP_ROLL_TAG & 0xFFFF)], 0xFF)

        #    (b) Even without NMI disarm, $1A continuity gap (>=2f) after dialogue close cancels State=1!
        f_gap = self.make_fixture()
        f_gap.reset_mc_human(direction=0x00, boots=True)
        f_gap.press_a_hook(action_x=0x02, ability_a=0x04)
        self.assertEqual(f_gap.ram[0x10000 + (TAP_STATE & 0xFFFF)], 1)
        f_gap.put(0x7E001A, (f_gap.ram[0x001A] + 20) & 0xFF)  # dialogue lasted 20 frames
        f_gap.put(0x7E00F2, 0x00)  # A released on dialogue close
        f_gap.tick_roll()
        self.assertEqual(f_gap.ram[0x10000 + (TAP_STATE & 0xFFFF)], 0, "$1A gap must prevent post-dialogue roll")
        self.assertEqual(f_gap.ram[0x10000 + (TAP_ACTIVE & 0xFFFF)], 0)

        # 3. Grounded blockers must never arm TapRoll
        blockers = [
            ("carrying $0308", 0x7E0308, 0x80),
            ("grabbing $0376", 0x7E0376, 0x01),
            ("pulling $0377", 0x7E0377, 0x01),
            ("stairs/ladder $57", 0x7E0057, 0x01),
            ("ice floor $034A", 0x7E034A, 0x01),
            ("deep water $0345", 0x7E0345, 0x01),
            ("Somaria platform $02F5", 0x7E02F5, 0x01),
            ("poof $02E1", 0x7E02E1, 0x01),
            ("brandish $02DA", 0x7E02DA, 0x01),
            ("cutscene $02E4", 0x7E02E4, 0x01),
            ("InCutScene", IN_CUTSCENE, 0x01),
            ("doorway $6C", 0x7E006C, 0x01),
            ("recoil $4D", 0x7E004D, 0x01),
            ("jump timer $46", 0x7E0046, 0x10),
            ("pit $5B", 0x7E005B, 0x01),
            ("sword swing/charge $3C", 0x7E003C, 0x09),
            ("Y-item $0301", 0x7E0301, 0x01),
            ("Y-item2 $037A", 0x7E037A, 0x01),
            ("Gust Jar active", GUST_STATE, 0x01),
            ("Hurricane dizzy", HEAVY_DIZZY, 0x10),
            ("Deku Stick drawn", DEKU_STICK_STATE, 0x01),
            ("Liftable sprite $0314", 0x7E0314, 0x01),
            ("Moving floor $02EC", 0x7E02EC, 0x01),
        ]
        for label, addr, val in blockers:
            with self.subTest(blocker=label):
                f = self.make_fixture()
                f.reset_mc_human(direction=0x02, boots=True)
                f.put(addr, val)
                dispatched, no_a = f.press_a_hook(action_x=0x02, ability_a=0x04)
                self.assertTrue(dispatched, f"Blocker {label} must bypass TapRoll to vanilla")
                self.assertFalse(no_a)
                self.assertEqual(f.ram[0x10000 + (TAP_STATE & 0xFFFF)], 0)

    def test_gbc_masks_swimming_korl_and_epona_cleanly_bypass_roll(self) -> None:
        forms = [
            ("GBC Link ($06/$3B)", 0x06, 0x3B, 0x00, False, 0x00),
            ("GBC sheet ($00/$3B)", 0x00, 0x3B, 0x00, False, 0x00),
            ("Vanilla Bunny ($02E0=1)", 0x00, 0x10, 0x01, False, 0x00),
            ("Deku Mask ($01)", 0x01, 0x35, 0x00, False, 0x00),
            ("Zora Mask ($02)", 0x02, 0x36, 0x00, False, 0x00),
            ("Wolf Mask ($03)", 0x03, 0x38, 0x00, False, 0x00),
            ("Bunny Hood ($04)", 0x04, 0x37, 0x00, False, 0x00),
            ("Minish Form ($05)", 0x05, 0x39, 0x00, False, 0x00),
            ("Moosh ($07)", 0x07, 0x33, 0x00, False, 0x00),
            ("Garo Mask ($08)", 0x08, 0x10, 0x00, False, 0x00),
            ("Epona Mount ($09)", 0x09, 0x10, 0x00, False, 0x00),
            ("Swimming ($5D=$04)", 0x00, 0x10, 0x00, False, 0x04),
            ("KORL Mounted", 0x00, 0x10, 0x00, True, 0x00),
        ]
        for label, mask, gfx, bunny, korl, state5d in forms:
            with self.subTest(form=label):
                f = self.make_fixture()
                f.reset_mc_human(direction=0x02, boots=True)
                f.put(0x7E02B2, mask)
                f.put(0x7E00BC, gfx)
                f.put(0x7E02E0, bunny)
                f.put(0x7E005D, state5d)
                if korl:
                    f.put(KORL_MARKER, KORL_MAGIC & 0xFF)
                    f.put(KORL_MARKER + 1, KORL_MAGIC >> 8)
                    f.put(KORL_MOUNTED, 1)

                dispatched, no_a = f.press_a_hook(action_x=0x02, ability_a=0x04)
                self.assertTrue(dispatched, f"{label} must bypass TapRoll to vanilla immediately")
                self.assertFalse(no_a)
                self.assertEqual(f.ram[0x10000 + (TAP_STATE & 0xFFFF)], 0)
                self.assertEqual(f.ram[0x10000 + (TAP_ACTIVE & 0xFFFF)], 0)

                vanilla_hit, custom_hit = f.draw_pose_hook()
                self.assertTrue(vanilla_hit)
                self.assertFalse(custom_hit)
                self.assertEqual(f.run_nmi_upload(), [])
                f.assert_protected_vram_untouched()

        # Verify Bunny Hood ($04) & Epona ($09) velocities are 100% preserved
        f_bh = self.make_fixture()
        f_bh.reset_mc_human(direction=0x02, boots=True)
        f_bh.put(0x7E02B2, 0x04)
        self.assertEqual(f_bh.query_subvel(0x00), 0x20, "Bunny Hood walk speed $20 must stay intact")

        f_ep = self.make_fixture()
        f_ep.reset_mc_human(direction=0x02, boots=True)
        f_ep.put(0x7E02B2, 0x09)
        self.assertEqual(f_ep.query_subvel(0x00), 0x33, "Epona HorseSpeed_GetSubVel must stay intact")

    def test_wall_tree_bonk_mini_recoil_apple_shake_and_rear_wall(self) -> None:
        raw_art = (ROOT / "Data/graphics/link/tap_roll.4bpp").read_bytes()
        # (facing_dir, dir_base, opp_dpad_bit, expect_hflip, recoil_dx_sign, recoil_dy_sign)
        cases = [
            (0x00, 14, 0x04, False,  0,  1),  # Up -> recoils Down (+Y)
            (0x02,  0, 0x08, False,  0, -1),  # Down -> recoils Up (-Y)
            (0x04,  7, 0x01, False,  1,  0),  # Left -> recoils Right (+X)
            (0x06,  7, 0x02, True,  -1,  0),  # Right -> recoils Left (-X)
        ]

        expected_hop_y = [2, 2, 1, 1, 0, 0, 0, 0]  # Timer 8,7,6,5,4,3,2,1

        for direction, dir_base, opp_bit, expect_hflip, rdx, rdy in cases:
            with self.subTest(direction=direction):
                f = self.make_fixture()
                f.reset_mc_human(direction=direction, boots=True)
                # Stage an Overworld bonkable tree apple in sprite slot 0 ($0CAA=$02, $0E90=$01)
                f.put(0x7E0CAA, 0x02)
                f.put(0x7E0E90, 0x01)
                f.put(0x7E0F80, 0x00)

                # Launch roll
                f.press_a_hook(action_x=0x02, ability_a=0x04)
                f.put(0x7E00F2, 0x00)
                f.tick_roll()
                self.assertEqual(f.ram[0x10000 + (TAP_STATE & 0xFFFF)], 2)

                # Move 2 clean frames forward -> StallCount remains 0, no bonk!
                for _ in range(2):
                    f.put(0x7E0022, (f.ram[0x0022] - 2 * rdx) & 0xFF)
                    f.put(0x7E0020, (f.ram[0x0020] - 2 * rdy) & 0xFF)
                    f.tick_roll()
                    self.assertEqual(f.ram[0x10000 + (TAP_STATE & 0xFFFF)], 2)
                    self.assertEqual(f.ram[0x10000 + (TAP_STALL & 0xFFFF)], 0)
                    self.assertEqual(f.ram[0x1F96], 0)

                bonk_x0 = (f.ram[0x0023] << 8) | f.ram[0x0022]
                bonk_y0 = (f.ram[0x0021] << 8) | f.ram[0x0020]

                # 1st blocked frame -> StallCount=1, still State 2 (no false bonk)
                f.tick_roll()
                self.assertEqual(f.ram[0x10000 + (TAP_STATE & 0xFFFF)], 2)
                self.assertEqual(f.ram[0x10000 + (TAP_STALL & 0xFFFF)], 1)
                self.assertEqual(f.ram[0x1F96], 0)

                # 2nd blocked frame -> BONK IMPACT! State 2 -> 4!
                f.tick_roll()
                self.assertEqual(f.ram[0x10000 + (TAP_STATE & 0xFFFF)], 4)
                self.assertEqual(f.ram[0x10000 + (TAP_TIMER & 0xFFFF)], TAP_BONK_FRAMES)
                self.assertEqual(f.ram[0x10000 + (TAP_ACTIVE & 0xFFFF)], 1)
                self.assertEqual(f.ram[0x10000 + (TAP_FRAME & 0xFFFF)], dir_base + 6)
                # Vanilla tree-apple shake fired ONCE with exact facing and popped slot 0 apple!
                self.assertEqual(f.ram[0x1F96], 1, "Prepare_ApplyRumbleToSprites must fire once on bonk")
                self.assertEqual(f.ram[0x1F97], direction)
                self.assertEqual(f.ram[0x0E90], 0x00, "Tree apple must be shaken loose ($0E90->0)")
                self.assertEqual(f.ram[0x0F80], 0x30, "Tree apple must pop upward ($0F80=$30)")
                # Micro screen-shake fired ONCE with ANCILLA 1D (Y=1) and trimmed from $10 to 5f!
                self.assertEqual(f.ram[0x1F98], 1, "AncillaAdd_DashTremor must fire once on bonk")
                self.assertEqual(f.ram[0x1F9A], 0x1D)
                self.assertEqual(f.ram[0x1F9B], 0x01)
                self.assertEqual(f.ram[0x0C5E + 2], TAP_BONK_SHAKE, "DashTremor timer must be trimmed to 5f")
                # Classic ALTTP bonk thud SFX3.$03 queued
                self.assertEqual(f.ram[0x012F], TAP_BONK_SFX)

                # Simulate all 8 frames of State 4 bonk mini-recoil with exact 1/16 subpixel integration!
                sub_accum = 0
                total_px = 0
                for step in range(TAP_BONK_FRAMES):
                    if step > 0:
                        f.tick_roll()

                    self.assertEqual(f.ram[0x10000 + (TAP_STATE & 0xFFFF)], 4)
                    self.assertEqual(f.ram[0x10000 + (TAP_TIMER & 0xFFFF)], TAP_BONK_FRAMES - step)
                    self.assertEqual(f.ram[0x002F], direction, "Link must keep facing the obstacle during recoil")
                    self.assertEqual(f.ram[0x00F0] & 0x0F, opp_bit, "Recoil must feed OPPOSITE D-pad bit into collision")

                    # Check exact ground + shallow-water sub-velocities
                    vel = f.query_subvel(0x00)
                    slosh_vel = f.query_subvel(0x0C)
                    if step < 4:
                        self.assertEqual(vel, TAP_BONK_SPEED_HI)
                        self.assertEqual(slosh_vel, TAP_BONK_SLOSH_HI)
                    else:
                        self.assertEqual(vel, TAP_BONK_SPEED_LO)
                        self.assertEqual(slosh_vel, TAP_BONK_SLOSH_LO)

                    # Verify DrawPose renders kneel pose 6 with exact 2->1->0 px bump-hop lift & shadow intact
                    vanilla_hit, custom_hit = f.draw_pose_hook()
                    self.assertFalse(vanilla_hit)
                    self.assertTrue(custom_hit)
                    self.assertEqual(list(f.ram[0x081C:0x0820]), [0x70, 0x72, 0x28, 0x24])
                    spec = roll_art.ALL_FRAMES[dir_base + 6]
                    dx0, dy0, dx1, dy1 = spec.oam_offsets
                    if expect_hflip:
                        dx0, dx1 = -dx0, -dx1
                    cur_x = (f.ram[0x0023] << 8) | f.ram[0x0022]
                    cur_y = (f.ram[0x0021] << 8) | f.ram[0x0020]
                    base_sx = cur_x - 0x0110
                    base_sy = cur_y - 0x0120 - expected_hop_y[step]
                    self.assertEqual(f.ram[0x0820], (base_sx + dx0) & 0xFF)
                    self.assertEqual(f.ram[0x0821], (base_sy + dy0) & 0xFF)
                    self.assertEqual(f.ram[0x0824], (base_sx + dx1) & 0xFF)
                    self.assertEqual(f.ram[0x0825], (base_sy + dy1) & 0xFF)

                    # In-Place $008A0C Prefix DMA: 256 B on bonk frame 0 (kneel pose 6), 0 B on held frames 1..7!
                    cont_b, nat_b, dmas, x_b, vm_b = f.run_dma_prefix()
                    self.assertTrue(cont_b and not nat_b)
                    self.assertEqual((x_b, vm_b), (0x0040, 0x4050))
                    self.assertEqual(f.ram[0x10000 + (FLIP_ROLL_TAG & 0xFFFF)], 0x80 | (dir_base + 6))
                    if step == 0:
                        self.assertEqual(len(dmas), 2)
                        art_slice = raw_art[(dir_base + 6) * 256 : (dir_base + 7) * 256]
                        self.assertEqual(bytes(f.vram[0x8000:0x8080]), art_slice[0:128])
                        self.assertEqual(bytes(f.vram[0x8200:0x8280]), art_slice[128:256])
                    else:
                        self.assertEqual(dmas, [], f"Bonk held frame {step} must perform 0 B DMA!")
                    f.assert_protected_vram_untouched()

                    # Advance Link backward by fixed-point vel / 16 (and simulate vanilla turning $2F backward!)
                    sub_accum += vel
                    step_px = sub_accum >> 4
                    sub_accum &= 0x0F
                    total_px += step_px
                    new_x = cur_x + rdx * step_px
                    new_y = cur_y + rdy * step_px
                    f.put(0x7E0022, new_x & 0xFF)
                    f.put(0x7E0023, (new_x >> 8) & 0xFF)
                    f.put(0x7E0020, new_y & 0xFF)
                    f.put(0x7E0021, (new_y >> 8) & 0xFF)
                    f.put(0x7E002F, direction ^ 0x02)  # even if moving anim turned $2F, next tick restores it!

                # Exact gentle mini-recoil distance: 7 px (strictly 6..8 px, <= 10 px, NOT Boots' 24-36 px!)
                end_x = (f.ram[0x0023] << 8) | f.ram[0x0022]
                end_y = (f.ram[0x0021] << 8) | f.ram[0x0020]
                self.assertEqual(total_px, 7)
                self.assertEqual(end_x - bonk_x0, rdx * 7)
                self.assertEqual(end_y - bonk_y0, rdy * 7)
                self.assertLessEqual(total_px, 10)

                # Frame 9 (Timer 1->0): cleanly restores State=0, Active=0, facing obstacle, vanilla speed & pose!
                f.tick_roll()
                self.assertEqual(f.ram[0x10000 + (TAP_STATE & 0xFFFF)], 0)
                self.assertEqual(f.ram[0x10000 + (TAP_ACTIVE & 0xFFFF)], 0)
                self.assertEqual(f.ram[0x002F], direction, "Must finish facing the obstacle, never spun 180 deg")
                self.assertEqual(f.query_subvel(0x00), 0x18)
                vanilla_hit, custom_hit = f.draw_pose_hook()
                self.assertTrue(vanilla_hit)
                self.assertFalse(custom_hit)
                self.assertEqual(f.run_nmi_upload(), [])

        # Rear-wall safety: if blocked behind Link for 2 consecutive frames during State 4, abort cleanly!
        f_rear = self.make_fixture()
        f_rear.reset_mc_human(direction=0x06, boots=True)
        f_rear.press_a_hook(action_x=0x02, ability_a=0x04)
        f_rear.put(0x7E00F2, 0x00)
        f_rear.tick_roll()
        f_rear.tick_roll()  # Stall 1
        f_rear.tick_roll()  # Stall 2 -> State 4 bonk!
        self.assertEqual(f_rear.ram[0x10000 + (TAP_STATE & 0xFFFF)], 4)
        # Rear wall holds Link stationary on recoil frame 1 & frame 2
        f_rear.tick_roll()  # Rear Stall 1
        self.assertEqual(f_rear.ram[0x10000 + (TAP_STATE & 0xFFFF)], 4)
        self.assertEqual(f_rear.ram[0x10000 + (TAP_STALL & 0xFFFF)], 1)
        f_rear.tick_roll()  # Rear Stall 2 -> clean abort to State 0 facing obstacle!
        self.assertEqual(f_rear.ram[0x10000 + (TAP_STATE & 0xFFFF)], 0)
        self.assertEqual(f_rear.ram[0x10000 + (TAP_ACTIVE & 0xFFFF)], 0)
        self.assertEqual(f_rear.ram[0x002F], 0x06)

        # Preserve secret chime SFX3.$1B / special SFX3.$32 AND handle full ancilla slots (C=1) safely!
        for special_sfx in (0x1B, 0x32):
            f_sfx = self.make_fixture()
            f_sfx.reset_mc_human(direction=0x00, boots=True)
            f_sfx.put(0x7E1F99, 1)  # force AncillaAdd_DashTremor full (C=1)
            f_sfx.put(0x7E0C5E + 2, 0x77)  # sentinel in unrelated slot 2
            f_sfx.press_a_hook(action_x=0x02, ability_a=0x04)
            f_sfx.put(0x7E00F2, 0x00)
            f_sfx.tick_roll()
            f_sfx.tick_roll()
            f_sfx.put(0x7E012F, special_sfx)
            f_sfx.tick_roll()  # bonk!
            self.assertEqual(f_sfx.ram[0x10000 + (TAP_STATE & 0xFFFF)], 4)
            self.assertEqual(f_sfx.ram[0x012F], special_sfx, f"Must preserve SFX3.${special_sfx:02X}")
            self.assertEqual(f_sfx.ram[0x0C5E + 2], 0x77, "Full ancilla C=1 must not clobber $0C5E,X")

    def test_wall_collision_knockback_pit_water_and_pause_edge_cases(self) -> None:
        def start_active_roll() -> TapRollFixture:
            f = self.make_fixture()
            f.reset_mc_human(direction=0x06, boots=True)
            f.press_a_hook(action_x=0x02, ability_a=0x04)
            f.put(0x7E00F2, 0x00)
            f.tick_roll()
            self.assertEqual(f.ram[0x10000 + (TAP_STATE & 0xFFFF)], 2)
            return f

        # 1. Solid wall collision enters State 4 bonk mini-recoil and mid-bonk knockback aborts immediately
        f_wall = start_active_roll()
        for _ in range(2):
            f_wall.put(0x7E0022, (f_wall.ram[0x0022] + 2) & 0xFF)
            f_wall.tick_roll()
            self.assertEqual(f_wall.ram[0x10000 + (TAP_STATE & 0xFFFF)], 2)
            self.assertEqual(f_wall.ram[0x10000 + (TAP_STALL & 0xFFFF)], 0)
        f_wall.tick_roll()  # 1st blocked frame -> StallCount=1
        self.assertEqual(f_wall.ram[0x10000 + (TAP_STATE & 0xFFFF)], 2)
        self.assertEqual(f_wall.ram[0x10000 + (TAP_STALL & 0xFFFF)], 1)
        f_wall.tick_roll()  # 2nd blocked frame -> enters State 4 bonk mini-recoil!
        self.assertEqual(f_wall.ram[0x10000 + (TAP_STATE & 0xFFFF)], 4)
        self.assertEqual(f_wall.ram[0x10000 + (TAP_ACTIVE & 0xFFFF)], 1)
        # Hazard mid-bonk ($4D=1 enemy knockback) must abort State 4 immediately!
        f_wall.put(0x7E004D, 0x01)
        f_wall.tick_roll()
        self.assertEqual(f_wall.ram[0x10000 + (TAP_STATE & 0xFFFF)], 0)
        self.assertEqual(f_wall.ram[0x10000 + (TAP_ACTIVE & 0xFFFF)], 0)
        self.assertEqual(f_wall.run_nmi_upload(), [])

        # 2. Mid-roll hazard aborts
        hazards = [
            ("knockback $4D=1", 0x7E004D, 0x01),
            ("pit $5B=1", 0x7E005B, 0x01),
            ("deep water $0345=1", 0x7E0345, 0x01),
            ("ledge hop $5D=$0B", 0x7E005D, 0x0B),
            ("doorway $6C=1", 0x7E006C, 0x01),
            ("cutscene InCutScene=1", IN_CUTSCENE, 0x01),
            ("room scroll $11=1", 0x7E0011, 0x01),
            ("mask swap $02B2=1", 0x7E02B2, 0x01),
        ]
        for label, addr, val in hazards:
            with self.subTest(hazard=label):
                f = start_active_roll()
                f.put(addr, val)
                f.tick_roll()
                self.assertEqual(f.ram[0x10000 + (TAP_STATE & 0xFFFF)], 0)
                self.assertEqual(f.ram[0x10000 + (TAP_ACTIVE & 0xFFFF)], 0)
                vanilla_hit, custom_hit = f.draw_pose_hook()
                self.assertTrue(vanilla_hit)
                self.assertFalse(custom_hit)
                self.assertEqual(f.run_nmi_upload(), [])

        # 3. Safe $0E pause holds roll frozen; unsafe $0E suppresses OAM/DMA
        f_pause = start_active_roll()
        t_before = f_pause.ram[0x10000 + (TAP_TIMER & 0xFFFF)]
        f_pause.put(0x7E0010, 0x0E)
        f_pause.put(0x7E0011, 0x01)  # safe pause overlay
        f_pause.tick_roll()
        self.assertEqual(f_pause.ram[0x10000 + (TAP_TIMER & 0xFFFF)], t_before)
        self.assertEqual(f_pause.ram[0x10000 + (TAP_ACTIVE & 0xFFFF)], 1)
        vanilla_hit, custom_hit = f_pause.draw_pose_hook()
        self.assertTrue(custom_hit)

        f_pause.put(0x7E0011, 0x07)
        f_pause.put(0x7E0200, 0x01)  # unsafe fade-in
        vanilla_hit2, custom_hit2 = f_pause.draw_pose_hook()
        self.assertTrue(vanilla_hit2)
        self.assertFalse(custom_hit2)
        self.assertEqual(f_pause.run_nmi_upload(), [])

        # 4. Offscreen edge clipping, invisible Link ($4B=$0C), and color-math room ($0347=$00)
        f_edge = start_active_roll()
        f_edge.put(0x7E0022, 0xFC)  # LinkSX = $00FC - $0110 = -20 (offscreen left)
        f_edge.put(0x7E0023, 0x00)
        f_edge.draw_pose_hook()
        self.assertEqual(f_edge.ram[0x0821], 0xF0)
        self.assertEqual(f_edge.ram[0x0825], 0xF0)

        f_inv = start_active_roll()
        f_inv.put(0x7E004B, 0x0C)
        f_inv.draw_pose_hook()
        self.assertEqual(f_inv.ram[0x0821], 0xF0)
        self.assertEqual(f_inv.ram[0x0825], 0xF0)
        self.assertEqual(f_inv.ram[0x0A28], 0x01)
        self.assertEqual(f_inv.ram[0x0A29], 0x01)

        f_cm = start_active_roll()
        f_cm.put(0x7E0347, 0x00)  # color-math room palette 0
        f_cm.draw_pose_hook()
        self.assertEqual(f_cm.ram[0x0823], 0x20 | 0x40)  # priority $20 | Right H-flip $40 | SP-0
        self.assertEqual(f_cm.ram[0x0827], 0x20 | 0x40)

        # 5. Cold-boot WRAM garbage safety (bad marker must never arm OAM/DMA/vel!)
        f_g = self.make_fixture()
        f_g.reset_mc_human(direction=0x02, boots=True)
        f_g.put(TAP_MARKER, 0xDE)
        f_g.put(TAP_MARKER + 1, 0xAD)
        f_g.put(TAP_STATE, 2)
        f_g.put(TAP_TIMER, 12)
        f_g.put(TAP_ACTIVE, 1)
        self.assertEqual(f_g.query_subvel(0x00), 0x18)
        vanilla_hit, custom_hit = f_g.draw_pose_hook()
        self.assertTrue(vanilla_hit)
        self.assertFalse(custom_hit)
        self.assertEqual(f_g.run_nmi_upload(), [])
        f_g.tick_roll()
        self.assertEqual(f_g.ram[0x10000 + (TAP_MARKER & 0xFFFF)], TAP_MAGIC & 0xFF)
        self.assertEqual(f_g.ram[0x10000 + ((TAP_MARKER + 1) & 0xFFFF)], TAP_MAGIC >> 8)
        self.assertEqual(f_g.ram[0x10000 + (TAP_STATE & 0xFFFF)], 0)
        self.assertEqual(f_g.ram[0x10000 + (TAP_ACTIVE & 0xFFFF)], 0)

    def test_cross_mode_dedup_cache_invalidation_roll_vs_flip(self) -> None:
        """Zero-gap switch between Roll frame 0 ($80) and Flip frame 0 ($00) must never collide in cache."""
        roll_bytes = (ROOT / "Data/graphics/link/tap_roll.4bpp").read_bytes()
        flip_bytes = (ROOT / "Data/graphics/link/feather_flip.4bpp").read_bytes()
        f = self.make_fixture()
        f.reset_mc_human(direction=0x02, boots=True)

        # 1. Start Roll Down frame 0 -> tag $80 uploads Roll frame 0 (256 B); next held frame = 0 B!
        f.press_a_hook(action_x=0x02, ability_a=0x04)
        f.put(0x7E00F2, 0x00)
        f.tick_roll()
        cont1, nat1, d1, x1, vm1 = f.run_dma_prefix()
        self.assertTrue(cont1 and not nat1 and (x1, vm1) == (0x0040, 0x4050))
        self.assertEqual(len(d1), 2)
        self.assertEqual(f.ram[0x10000 + (FLIP_ROLL_TAG & 0xFFFF)], 0x80)
        self.assertEqual(bytes(f.vram[0x8000:0x8080]), roll_bytes[0:128])

        cont1b, _, d1b, _, _ = f.run_dma_prefix()
        self.assertTrue(cont1b and d1b == [])

        # 2. Zero-gap switch straight to FeatherFlip Down frame 0 (tag $00 != $80) -> MUST upload Flip frame 0!
        f.put(0x7E005D, 0x02)
        f.put(0x7E004D, 0x02)
        f.put(FEATHER_MARKER, 0x4C)
        f.put(FEATHER_MARKER + 1, 0x46)
        f.put(0x7FF3F6, 29)   # FeatherFlip_Timer
        f.put(0x7FF3F7, 0)    # FeatherFlip_Frame = 0
        f.put(0x7FF3F8, 0x02) # FeatherFlip_Dir = Down
        f.put(FEATHER_ACTIVE, 1)
        cont2, nat2, d2, x2, vm2 = f.run_dma_prefix()
        self.assertTrue(cont2 and not nat2 and (x2, vm2) == (0x0040, 0x4050))
        self.assertEqual(len(d2), 2, "Disjoint tag $00 != $80 must force immediate Flip upload")
        self.assertEqual(f.ram[0x10000 + (FLIP_ROLL_TAG & 0xFFFF)], 0x00)
        self.assertEqual(bytes(f.vram[0x8000:0x8080]), flip_bytes[0:128])

        # Held Flip frame 0 -> 0 B DMA!
        cont2b, _, d2b, _, _ = f.run_dma_prefix()
        self.assertTrue(cont2b and d2b == [])

        # 3. Direct switch back to Roll Down frame 0 (tag $80 != $00) -> MUST re-upload Roll frame 0!
        f.put(FEATHER_ACTIVE, 0)
        f.put(0x7E005D, 0x00)
        f.put(0x7E004D, 0x00)
        cont3, nat3, d3, x3, vm3 = f.run_dma_prefix()
        self.assertTrue(cont3 and not nat3 and (x3, vm3) == (0x0040, 0x4050))
        self.assertEqual(len(d3), 2, "Disjoint tag $80 != $00 must force immediate Roll re-upload")
        self.assertEqual(f.ram[0x10000 + (FLIP_ROLL_TAG & 0xFFFF)], 0x80)
        self.assertEqual(bytes(f.vram[0x8000:0x8080]), roll_bytes[0:128])

        # 4. Return to idle -> falls through to $008A12 and resets tag to $FF!
        f.put(TAP_ACTIVE, 0)
        cont4, nat4, d4, _, vm4 = f.run_dma_prefix()
        self.assertFalse(cont4)
        self.assertTrue(nat4 and vm4 == 0x4100 and d4 == [])
        self.assertEqual(f.ram[0x10000 + (FLIP_ROLL_TAG & 0xFFFF)], 0xFF)

    def test_bank_and_wiring_source_contracts(self) -> None:
        start = self.labels["TapRoll_Bank5EStart"]
        end = self.labels["TapRoll_Bank5EEnd"]
        gfx_start = self.labels["TapRoll_Gfx"]
        gfx_end = self.labels["TapRoll_GfxEnd"]
        self.assertEqual(start, 0x5E9000)
        self.assertLessEqual(end, 0x5EE000)
        self.assertEqual(gfx_start >> 16, 0x5E)
        self.assertEqual((gfx_end - 1) >> 16, 0x5E)
        self.assertEqual(gfx_end - gfx_start, 0x1500)

        sym_txt = (ROOT / "Core/symbols.asm").read_text(encoding="utf-8")
        all_items_txt = (ROOT / "Items/all_items.asm").read_text(encoding="utf-8")
        feather_txt = (ROOT / "Items/jump_feather.asm").read_text(encoding="utf-8")
        mask_txt = (ROOT / "Masks/mask_routines.asm").read_text(encoding="utf-8")
        bunny_txt = (ROOT / "Masks/bunny_hood.asm").read_text(encoding="utf-8")
        korl_txt = (ROOT / "Masks/korl_mount.asm").read_text(encoding="utf-8")

        self.assertIn("TapRoll_Marker     = $7FF3B0", sym_txt)
        self.assertIn('incsrc "Items/tap_roll.asm"', all_items_txt)
        self.assertLess(
            all_items_txt.index('incsrc "Items/tap_roll.asm"'),
            all_items_txt.index('incsrc "Items/jump_feather.asm"'),
        )
        self.assertIn("JML FeatherFlip_LinkDmaPrefix", korl_txt)
        self.assertIn("JML TapRoll_DrawPose", feather_txt)
        self.assertIn("JML TapRoll_LinkDmaPrefix", feather_txt)
        self.assertIn("JSL TapRoll_IsActive", mask_txt)
        self.assertIn("JSL TapRoll_FrameTick", mask_txt)
        self.assertIn("JML TapRoll_GetSubVel", bunny_txt)


if __name__ == "__main__":
    unittest.main()

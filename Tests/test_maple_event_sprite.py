#!/usr/bin/env python3
"""Compiled 65816 LakeSNES + static regression tests for World-Aware Maple Event ($EA, Bank $74):
  - Yaze editable round-trip parity (`maple_event_lw` & `maple_event_abyss_gbc`)
  - Bank $74 placement ($74B000-$74FFFF), zero PHK:PLB, Dream Hut Room $000F preservation
  - Outdoor enemy kill hook ($06:F923 -> MapleKillCount) + register/flag preservation
  - Strict spawn gates (KillCount/DebugTrigger, GameState>=2, $1B==0, WORLDFLAG $00/$40,
    InCutScene/$02E4==0, Slot1/Korok mutual exclusion)
  - 8-stage Slot-1 NMI Arbiter DMA ($5400-$57FF, 256 B/f) for LW vs Eon Abyss + DBR/$4304/$4302 restore
  - SP-6 palette snapshot, world-aware sync (Day/Night LW vs True Colors Abyss), and exact restore
  - Full event loop (FlyIn -> harmless collision bump -> Crash+Drops -> Scramble scoop ->
    RecoverBroom -> Escape cleanup) + Abyss UFO Tractor Beam tier (MapleMeetings >= 3)
"""
from __future__ import annotations

import ctypes as C
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from d4_compiled_fight_check import Cpu  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Scripts/Generate"))
import build_maple_event_sheets as maple_art  # noqa: E402
import sync_yaze_editable_art as ysync  # noqa: E402

SPR_Y, SPR_X, SPR_YH, SPR_XH = 0x0D00, 0x0D10, 0x0D20, 0x0D30
SPR_YVEL, SPR_XVEL = 0x0D40, 0x0D50
SPR_ACTION, SPR_FRAME, SPR_MISCA, SPR_MISCB = 0x0D80, 0x0D90, 0x0DA0, 0x0DB0
SPR_STATE, SPR_MISCC, SPR_TIMERA, SPR_TYPE = 0x0DD0, 0x0DE0, 0x0DF0, 0x0E20
SPR_PROPS0, SPR_DEFL = 0x0E40, 0x0E60
SPR_TIMERE, SPR_HEIGHT, SPR_TIMERF = 0x0F10, 0x0F70, 0x0F80
SPR_FALL = 0x0B6B
SPR_BUMP = 0x0CD2

CAM_X, CAM_Y = 0x00E2, 0x00E8
LINK_Y, LINK_X = 0x0020, 0x0022
INPAIN, JUMPING, LINK_STATE = 0x0046, 0x004D, 0x005D
OAM, OAM_HI = 0x0800, 0x0A20
LINK_HP = 0x7EF36D

WORLDFLAG = 0x7EF3CA
GAMESTATE = 0x7EF3C5
INCUTSCENE = 0x7EF303
MAPLE_KILL_COUNT = 0x7EF457
MAPLE_MEETINGS = 0x7EF458

SLOT1_ACTIVE_OWNER = 0x7E022C
SLOT1_STAGE = 0x7E022D
SLOT1_SUBSTATE = 0x7E022E
NMI_CUSTOM_DMA_USED = 0x7F57D1
KOROK_VRAM_STATE = 0x7F57D2

ME_VRAM_STATE = 0x7F5A58
ME_LAST_AREA = 0x7F5A59
ME_LAST_WORLD = 0x7F5A5A
ME_PAL_SYNCED = 0x7F5A5B
ME_PAL_HOUR = 0x7F5A5C
ME_PAL_SAVED = 0x7F5A5D
ME_SAVED_PAL_BUF = 0x7F5A5E
ME_DEBUG_TRIGGER = 0x7F5A7C
ME_COOLDOWN = 0x7F5A7D
ME_KILL_HOOK_SEEN = 0x7F5A7E
ME_ACTIVE_SLOT = 0x7F5A7F
ME_DROP_SLOTS = 0x7F5A84

PALB_SPR6A = 0x7EC4C0
PAL_SPR6A = 0x7EC6C0


def find_lakesnes() -> Path | None:
    for cand in (
        ROOT.parent / "lakesnes",
        ROOT.parent.parent / "lakesnes",
        Path("/Users/scawful/src/hobby/lakesnes"),
    ):
        if (cand / "snes" / "cpu.c").is_file():
            return cand
    return None


def parse_sym(sym_path: Path) -> dict[str, int]:
    labels: dict[str, int] = {}
    for line in sym_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        m = re.match(r"^([0-9A-Fa-f]{2}):([0-9A-Fa-f]{4})\s+(\S+)$", line.strip())
        if m and ":" not in m.group(3):
            labels[m.group(3)] = (int(m.group(1), 16) << 16) | int(m.group(2), 16)
    return labels


def lorom_pc(addr: int) -> int:
    return ((addr >> 16) & 0x7F) * 0x8000 + (addr & 0x7FFF)


# Build an isolated test harness compiling Core/nmi_arbiter.asm + Sprites/NPCs/maple_event.asm cleanly
ISOLATED_ASM = r"""
lorom
incsrc "Util/macros.asm"
incsrc "Config/feature_flags.asm"
incsrc "Config/module_flags.asm"
!DISABLE_ITEMS = 0
!SPECIAL_OVERWORLD_NATIVE = 0
!NMI_TIME_SYSTEM = 1
!ENABLE_NMI_ARBITER = 1

incsrc "Core/structs.asm"
incsrc "Core/ram.asm"

namespace Oracle
{
  incsrc "Core/sram.asm"
  incsrc "Core/symbols.asm"
  incsrc "Core/sprite_macros.asm"
  incsrc "Sprites/sprite_registry_ids.asm"

  Sprite_CheckActive        = $318000
  LoadDayNightPaletteEffect = $348642
  SpritePrep_LoadProperties = $0DB818
  Ocarina_SongLearned_Bank6A = $6AFFF0
  HUD_NMIUpload = $6CFFF0
  HUD_StripAndMoonTiles = $6CE000
  HUD_StripAndSunTiles = $6CE800

  org $02C200
  Horse_CheckAreaGfx: : RTL

  org $308000
  incsrc "Core/sprite_new_table.asm"

  incsrc "Sprites/NPCs/maple_event.asm"

  org $688000
  incsrc "Core/nmi_arbiter.asm"

  ; Vanilla Bank $06 enemy bump damage + recoil mirror ($06:F3DB, $06:F688)
  org $06F3DB
  MapleTest_EnemyDamagePlusRecoil:
    LDA.w $031F
    ORA.w $037B
    BNE .no_damage
    LDA.b #$13
    STA.b $46
    LDA.b #$18
    JSR MapleTest_ApplyRecoilToLink
    LDA.b #$01
    STA.b $4D
    LDA.w $0CD2,X
    AND.b #$0F
    STA.b $00
    ASL A
    ADC.b $00
    CLC
    ADC.l $7EF35B
    TAY
    LDA.w MapleTest_BumpDamageGroups,Y
    STA.w $0373
  .no_damage
    RTS

  MapleTest_EnemyDamagePlusRecoil_Long:
    PHB
    PHK
    PLB
    JSR MapleTest_EnemyDamagePlusRecoil
    PLB
    RTL

  MapleTest_BumpDamageGroups:
    db $02, $01, $01
    db $04, $04, $04
    db $00, $00, $00
    db $08, $04, $02

  MapleTest_ApplyRecoilToLink:
    PHA
    JSL Sprite_ProjectSpeedTowardsPlayer
    LDA.b $00
    STA.b $27
    LDA.b $01
    STA.b $28
    PLA
    LSR A
    STA.b $29
    STZ.b $24
    STZ.b $25
    RTS

  ; Vanilla Bank $07 Link damage + recoil handler mirror ($07:807F, $07:8102, $07:86B5)
  org $07F000
  MapleTest_LinkDamagePass:
    LDA.w $0373
    BEQ .done
    LDA.b $55
    BEQ .no_cape
    STZ.w $0373
    STZ.b $4D
    STZ.b $46
    BRA .done
  .no_cape
    LDA.w $037B
    BNE .done
    LDA.w $0373
    STA.b $00
    STZ.w $0373
    LDA.w $031F
    BNE .have_iframes
    LDA.b #$3A
    STA.w $031F
  .have_iframes
    LDA.l $7EF36D
    SEC
    SBC.b $00
    BEQ .dead
    CMP.b #$A8
    BCC .alive
  .dead
    LDA.b #$00
    STA.w $031F
  .alive
    STA.l $7EF36D
  .done
    RTL

  MapleTest_LinkStatePass:
    LDA.b $5D
    CMP.b #$02
    BNE .check_default
    BRL .recoil

  .check_default
    LDA.b $4D
    BEQ .default_control
    STZ.b $25
    LDA.b #$02
    STA.b $5D
    BRL .recoil

  .default_control
    LDA.b #$FF
    STA.b $24
    STA.b $25
    STA.b $29
    STZ.w $02C6
    LDA.b $F0
    AND.b #$0F
    STA.b $67
    STA.b $26
    BEQ .default_done
    LDY.b #$00
    BIT.b #$08
    BNE .set_facing
    LDY.b #$02
    BIT.b #$04
    BNE .set_facing
    LDY.b #$04
    BIT.b #$02
    BNE .set_facing
    LDY.b #$06
  .set_facing
    STY.b $2F
  .default_done
    RTL

  .recoil
    LDA.b $20 : STA.b $3E
    LDA.b $21 : STA.b $40
    LDA.b $22 : STA.b $3F
    LDA.b $23 : STA.b $41
    JSR MapleTest_HandleChangeInZVelocity
    STZ.b $50
    STZ.w $0351
    LDA.b $24
    BPL .recoil_timer
    LDA.b $29
    BPL .recoil_timer
    INC.w $02C6
    LDA.w $02C6
    CMP.b #$04
    BEQ .done_bouncing
    TAX
    LDA.w $02C7
  .shift
    LSR A
    DEX
    BEQ .shift
    STA.b $29
    BNE .recoil_timer
  .done_bouncing
    LDA.b #$03
    STA.w $02C6
  .recoil_timer
    STZ.b $68
    STZ.b $69
    STZ.b $6A
    JSR MapleTest_HandleRecoiling
    DEC.b $46
    LDA.b $46
    BEQ .delay
  .airborne
    BRL .recoil_velocity
  .delay
    INC A
    STA.b $46
    LDA.b $24
    AND.b #$FE
    BEQ .no_height
    BPL .airborne
  .no_height
    LDA.b $29
    BPL .airborne
    LDA.b $4D
    BEQ .reset_and_velocity
    STZ.w $037B
    LDA.b $5D
    STA.b $72
    STZ.b $3C
    STZ.b $3A
    STZ.b $3D
    STZ.b $79
    STZ.b $5D
    STZ.b $24
    STZ.b $25
    STZ.b $4D
    STZ.b $5E
    STZ.b $50
    STZ.w $0301
    STZ.w $037A
    STZ.w $0300
    STZ.w $037B
    STZ.w $0360
    STZ.b $27
    STZ.b $28
  .reset_and_velocity
    STZ.b $2E
    STZ.b $46
  .recoil_velocity
    LDA.b $46
    CMP.b #$21
    BCC .apply_vel
    DEC.w $02C5
    BPL .finish_recoil
    LSR A
    LSR A
    LSR A
    LSR A
    STA.w $02C5
  .apply_vel
    JSR MapleTest_IntegrateRecoilXYZ
  .finish_recoil
    STZ.b $25
    RTL

  MapleTest_HandleChangeInZVelocity:
    LDX.b #$02
    LDA.b $5D
    CMP.b #$05
    BNE .not_somaria
    LDX.b #$01
  .not_somaria
    STX.b $00
    LDA.b $29
    BPL .apply
    LDA.b $24
    BEQ .exit
    BPL .apply
    LDA.b #$FF
    STA.b $24
    STA.b $25
    STA.b $29
    RTS
  .apply
    LDA.b $29
    SEC
    SBC.b $00
    STA.b $29
  .exit
    RTS

  MapleTest_HandleRecoiling:
    STZ.b $67
    LDY.b #$08
    LDA.b $27
    BEQ .no_vert
    BMI .set_vert
    LDY.b #$04
  .set_vert
    JSR .axis
  .no_vert
    LDY.b #$02
    LDA.b $28
    BEQ .done
    BMI .axis
    LDY.b #$01
  .axis
    TYA
    ORA.b $67
    STA.b $67
    STA.b $26
  .done
    RTS

  MapleTest_IntegrateRecoilXYZ:
    LDA.b $20 : STA.b $00 : STA.b $3E
    LDA.b $22 : STA.b $01 : STA.b $3F
    LDA.b $21 : STA.b $02 : STA.b $40
    LDA.b $23 : STA.b $03 : STA.b $41
    LDY.b #$02
    LDX.b #$04
    LDA.b $4D
    BNE .loop
    LDY.b #$01
    LDX.b #$02
  .loop
    LDA.w $0027,Y
    ASL A
    ASL A
    ASL A
    ASL A
    CLC
    ADC.w $002A,Y
    STA.w $002A,Y
    PHY
    PHP
    LDA.w $0027,Y
    LSR A
    LSR A
    LSR A
    LSR A
    CMP.b #$08
    LDY.b #$00
    BCC .pos
    ORA.b #$F0
    LDY.b #$FF
  .pos
    PLP
    ADC.b $20,X
    STA.b $20,X
    TYA
    ADC.b $21,X
    STA.b $21,X
    PLY
    DEY
    DEX
    DEX
    BPL .loop
    RTS
}
"""

_LIB = None
_TMP = None


def lakesnes_lib():
    global _LIB, _TMP
    if _LIB is not None:
        return _LIB
    src = find_lakesnes()
    if src is None:
        return None
    _TMP = tempfile.TemporaryDirectory(prefix="oos-maple-lakesnes-")
    so = Path(_TMP.name) / "libcpu.dylib"
    subprocess.run(
        ["cc", "-shared", "-fPIC", "-O2",
         str(src / "snes" / "cpu.c"), str(src / "snes" / "statehandler.c"),
         "-o", str(so)],
        check=True,
    )
    lib = C.CDLL(str(so))
    lib.cpu_init.argtypes = [C.c_void_p, C.c_void_p, C.c_void_p, C.c_void_p]
    lib.cpu_init.restype = C.POINTER(Cpu)
    lib.cpu_runOpcode.argtypes = [C.POINTER(Cpu)]
    lib.cpu_runOpcode.restype = C.c_int
    _LIB = lib
    return lib


def build_test_rom() -> tuple[bytes, dict[str, int], str]:
    asar = shutil.which("asar")
    if not asar:
        raise AssertionError("asar binary required")
    with tempfile.TemporaryDirectory(prefix="oos-maple-test-") as tmp:
        td = Path(tmp)
        src, rom, sym = td / "main.asm", td / "test.sfc", td / "test.sym"
        src.write_text(ISOLATED_ASM, encoding="utf-8")
        buf = bytearray(0x400000)
        # Seed preimage for $06:F923 hook (`LDA $0E20,X : CMP #$BE`)
        buf[lorom_pc(0x06F923):lorom_pc(0x06F928)] = bytes([0xBD, 0x20, 0x0E, 0xC9, 0xBE])
        # Seed return RTS/RTL at $06:F928 for death hook test
        buf[lorom_pc(0x06F928)] = 0x6B
        # Seed nmi_arbiter baseline bytes
        buf[lorom_pc(0x0089E0):lorom_pc(0x0089E7)] = bytes([0xC2, 0x10, 0xA9, 0x80, 0x8D, 0x15, 0x21])
        buf[lorom_pc(0x008A0C):lorom_pc(0x008A12)] = bytes([0xA0, 0x00, 0x41, 0x8C, 0x16, 0x21])
        buf[lorom_pc(0x008B5C):lorom_pc(0x008B67)] = bytes([0xA2, 0x00, 0x04, 0x8E, 0x05, 0x43, 0xA9, 0x01, 0x8D, 0x0B, 0x42])
        buf[lorom_pc(0x00FA06):lorom_pc(0x00FA0B)] = bytes([0x64, 0x16, 0x9C, 0x10, 0x07])
        buf[lorom_pc(0x0DB818)] = 0x6B  # SpritePrep_LoadProperties stub RTL
        buf[lorom_pc(0x00805D):lorom_pc(0x008061)] = bytes([0x64, 0x12, 0x80, 0xD3])  # nmi_arbiter.asm:36 frame-ready preimage
        buf[lorom_pc(0x0089EC):lorom_pc(0x0089EF)] = bytes([0x4C, 0x67, 0x8B])  # nmi_arbiter.asm:46 skip-sprite JMP
        rom.write_bytes(buf)
        res = subprocess.run(
            [asar, "--no-title-check", "--fix-checksum=off", "-I" + str(ROOT),
             "--symbols=wla", f"--symbols-path={sym}", str(src), str(rom)],
            cwd=str(ROOT), capture_output=True, text=True, errors="replace",
        )
        if res.returncode != 0:
            raise AssertionError(f"asar failed:\n{res.stdout}\n{res.stderr}")
        return rom.read_bytes(), parse_sym(sym), res.stdout + res.stderr


class Harness:
    def __init__(self, lib, rom: bytes, labels: dict[str, int]):
        self.lib = lib
        self.rom = bytearray(rom)
        self.labels = labels
        self.ram = bytearray(0x20000)
        self.vram = bytearray(0x10000)
        self.io: dict[int, int] = {}
        self.stubs: dict[int, object] = {}
        self.dma_transfers: list[tuple[int, int, int]] = []
        self.shadow_calls = 0
        self.next_drop_slot = 5
        self._read_cb = C.CFUNCTYPE(C.c_uint8, C.c_void_p, C.c_uint32)(lambda _, a: self.read(a))
        self._write_cb = C.CFUNCTYPE(None, C.c_void_p, C.c_uint32, C.c_uint8)(lambda _, a, v: self.write(a, v))
        self._idle_cb = C.CFUNCTYPE(None, C.c_void_p, C.c_bool)(lambda *_: None)
        self.p = lib.cpu_init(None, self._read_cb, self._write_cb, self._idle_cb)
        self.cpu = self.p.contents
        self._install_stubs()

    def addr(self, name: str) -> int:
        if name in self.labels:
            return self.labels[name]
        return self.labels[f"Oracle_{name}"]

    @staticmethod
    def ram_offset(addr: int) -> int | None:
        bank = (addr >> 16) & 0xFF
        lo = addr & 0xFFFF
        if bank in (0x7E, 0x7F):
            return addr - 0x7E0000
        if (bank & 0x7F) < 0x40 and lo < 0x2000:
            return lo
        return None

    def read(self, addr: int) -> int:
        if addr in self.stubs:
            return 0x6B
        off = self.ram_offset(addr)
        if off is not None:
            return self.ram[off]
        bank = (addr >> 16) & 0xFF
        lo = addr & 0xFFFF
        if (bank & 0x7F) < 0x40 and lo in self.io:
            return self.io[lo]
        if addr & 0x8000:
            pc = lorom_pc(addr)
            return self.rom[pc] if pc < len(self.rom) else 0
        return 0

    def write(self, addr: int, val: int) -> None:
        val &= 0xFF
        off = self.ram_offset(addr)
        if off is not None:
            self.ram[off] = val
            return
        bank = (addr >> 16) & 0xFF
        lo = addr & 0xFFFF
        if (bank & 0x7F) >= 0x40:
            raise AssertionError(f"Illegal MMIO write ${val:02X} to ${addr:06X} (DBR >= $40!)")
        if 0x2100 <= lo <= 0x43FF:
            self.io[lo] = val
            if lo == 0x420B and (val & 0x01):
                vm = self.io.get(0x2116, 0) | (self.io.get(0x2117, 0) << 8)
                src = (self.io.get(0x4302, 0)
                       | (self.io.get(0x4303, 0) << 8)
                       | (self.io.get(0x4304, 0) << 16))
                sz = self.io.get(0x4305, 0) | (self.io.get(0x4306, 0) << 8)
                self.dma_transfers.append((vm, src, sz))
                vbyte = vm * 2
                src_bank = (src >> 16) & 0xFF
                if src_bank in (0x7E, 0x7F):
                    ram_off = src - 0x7E0000
                    self.vram[vbyte:vbyte + sz] = self.ram[ram_off:ram_off + sz]
                else:
                    pc0 = lorom_pc(src)
                    self.vram[vbyte:vbyte + sz] = self.rom[pc0:pc0 + sz]

    def get(self, addr: int) -> int:
        return self.read(addr)

    def get16(self, addr: int) -> int:
        return self.get(addr) | (self.get(addr + 1) << 8)

    def put(self, addr: int, val: int) -> None:
        self.write(addr, val)

    def put16(self, addr: int, val: int) -> None:
        self.put(addr, val & 0xFF)
        self.put(addr + 1, (val >> 8) & 0xFF)

    def set_link(self, x: int, y: int) -> None:
        self.put16(LINK_X, x)
        self.put16(LINK_Y, y)

    def _install_stubs(self) -> None:
        def check_active(h: "Harness") -> None:
            h.cpu.c = h.get(SPR_STATE + (h.cpu.x & 0xFF)) == 0x09

        def prep_oam(h: "Harness") -> None:
            slot = h.cpu.x & 0xFF
            sx = (h.get(SPR_X + slot) | (h.get(SPR_XH + slot) << 8)) - h.get16(CAM_X)
            sy = (h.get(SPR_Y + slot) | (h.get(SPR_YH + slot) << 8)) - h.get16(CAM_Y) - h.get(SPR_HEIGHT + slot)
            h.cpu.c = not (-32 <= (sx if sx < 0x8000 else sx - 0x10000) < 280 and -32 <= (sy if sy < 0x8000 else sy - 0x10000) < 250)
            h.put16(0x00, sx & 0xFFFF)
            h.put16(0x02, sy & 0xFFFF)

        def alloc_oam(h: "Harness") -> None:
            h.put16(0x90, OAM)
            h.put16(0x92, OAM_HI)
            for i in range(16):
                h.put(OAM + i * 4 + 1, 0xF0)

        def draw_shadow(h: "Harness") -> None:
            h.shadow_calls += 1

        def project_speed(h: "Harness") -> None:
            slot = h.cpu.x & 0xFF
            spd = h.cpu.a & 0xFF
            mx = h.get(SPR_X + slot) | (h.get(SPR_XH + slot) << 8)
            my = h.get(SPR_Y + slot) | (h.get(SPR_YH + slot) << 8)
            lx = h.get16(LINK_X)
            ly = h.get16(LINK_Y)
            dx, dy = lx - mx, ly - my
            xv = (spd if dx > 0 else (-spd if dx < 0 else 0)) & 0xFF
            yv = (spd if dy > 0 else (-spd if dy < 0 else 0)) & 0xFF
            h.put(0x00, yv)
            h.put(0x01, xv)

        def move_long(h: "Harness") -> None:
            slot = h.cpu.x & 0xFF
            vx = h.get(SPR_XVEL + slot)
            vy = h.get(SPR_YVEL + slot)
            svx = (vx - 256 if vx >= 128 else vx) / 16.0
            svy = (vy - 256 if vy >= 128 else vy) / 16.0
            mx = (h.get(SPR_X + slot) | (h.get(SPR_XH + slot) << 8)) + round(svx)
            my = (h.get(SPR_Y + slot) | (h.get(SPR_YH + slot) << 8)) + round(svy)
            h.put(SPR_X + slot, mx & 0xFF)
            h.put(SPR_XH + slot, (mx >> 8) & 0xFF)
            h.put(SPR_Y + slot, my & 0xFF)
            h.put(SPR_YH + slot, (my >> 8) & 0xFF)

        def spawn_dyn(h: "Harness") -> None:
            spr_id = h.cpu.a & 0xFF
            for cand in range(15, -1, -1):
                if cand != (h.cpu.x & 0xFF) and h.get(SPR_STATE + cand) == 0:
                    h.put(SPR_TYPE + cand, spr_id)
                    h.put(SPR_STATE + cand, 0x09)
                    h.cpu.y = cand
                    h.cpu.n = False
                    return
            h.cpu.y = 0xFF
            h.cpu.n = True

        def day_night(h: "Harness") -> None:
            color = h.cpu.a & 0x7FFF
            idx = h.cpu.x & 0xFFFF
            # Realistic daytime vs slight night dim for testing palette LUT wiring
            hour = h.get(0x7EE000)
            out_c = (color & 0x7BDE) >> 1 if hour >= 18 else color
            h.put16(0x7EC300 + idx, out_c)
            h.cpu.a = out_c

        def jump_table_local(h: "Harness") -> None:
            idx = (h.cpu.a & 0xFF) * 2
            sp = h.cpu.sp
            ret_lo = h.ram[sp + 1]
            ret_hi = h.ram[sp + 2]
            ret_bk = h.ram[sp + 3]
            h.cpu.sp = (sp + 3) & 0xFFFF
            tbl_addr = (ret_bk << 16) | (((ret_lo | (ret_hi << 8)) + 1) & 0xFFFF)
            target = h.read(tbl_addr + idx) | (h.read(tbl_addr + idx + 1) << 8)
            h.cpu.k = ret_bk
            h.cpu.pc = target

        self.stubs = {
            0x318000: check_active,
            0x06E416: prep_oam,
            0x06F864: alloc_oam,
            0x06DC54: draw_shadow,
            0x06EA1A: project_speed,
            0x1D808C: move_long,
            0x1DF65D: spawn_dyn,
            0x348642: day_night,
            0x008781: jump_table_local,
        }

    def run_jsl(self, addr: int, *, a=0, x=0, y=0, m8=True, x8=True, dbr=0) -> None:
        c = self.cpu
        c.e = False
        c.mf, c.xf = m8, x8
        c.a = a & 0xFFFF
        c.x = (x & 0xFF) if x8 else (x & 0xFFFF)
        c.y = (y & 0xFF) if x8 else (y & 0xFFFF)
        c.dp = 0
        c.db = dbr
        self.ram[0x1FFD] = 0xAD
        self.ram[0x1FFE] = 0xFE
        self.ram[0x1FFF] = 0x30
        c.sp = 0x1FFC
        c.k = (addr >> 16) & 0xFF
        c.pc = addr & 0xFFFF
        sentinel = 0x30FEAE
        for _ in range(250000):
            pc24 = (c.k << 16) | c.pc
            if pc24 == sentinel:
                return
            if pc24 in self.stubs:
                self.stubs[pc24](self)
            self.lib.cpu_runOpcode(self.p)
        raise AssertionError(f"Timeout running ${addr:06X}, last pc=${c.k:02X}:{c.pc:04X}")

    def read_oam_entries(self, max_slots: int = 15) -> list[tuple[int, int, int, int]]:
        out = []
        for i in range(max_slots):
            y = self.get(OAM + i * 4 + 1)
            if y == 0xF0:
                continue
            out.append((
                self.get(OAM + i * 4),
                y,
                self.get(OAM + i * 4 + 2),
                self.get(OAM + i * 4 + 3),
            ))
        return out


class MapleEventSpriteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.lib = lakesnes_lib()
        assert cls.lib is not None, "LakeSnes C library required"
        cls.rom, cls.syms, cls.build_log = build_test_rom()

    def make_ow_harness(self, *, world: int = 0x00, area: int = 0x03, hour: int = 12) -> Harness:
        h = Harness(self.lib, self.rom, self.syms)
        h.put(0x0010, 0x09)
        h.put(0x0011, 0x00)
        h.put(0x001B, 0x00)
        h.put(0x008A, area)
        h.put(GAMESTATE, 0x02)
        h.put(INCUTSCENE, 0x00)
        h.put(0x02E4, 0x00)
        h.put(WORLDFLAG, world)
        h.put(0x7EE000, hour)
        h.put(ME_ACTIVE_SLOT, 0xFF)
        h.put16(0x0ADC, 0xA000)
        h.put16(CAM_X, 0x0200)
        h.put16(CAM_Y, 0x0200)
        h.set_link(0x0280, 0x0280)
        for i in range(15):
            h.put16(PALB_SPR6A + 2 + i * 2, 0x1111 + i)
            h.put16(PAL_SPR6A + 2 + i * 2, 0x1111 + i)
        return h

    def test_01_art_roundtrip_and_bank74_isolation(self) -> None:
        ok_lw, msg_lw = maple_art._check_bundle("maple_event_lw", maple_art.LW_PATHS, range(16))
        self.assertTrue(ok_lw, msg_lw)
        ok_gbc, msg_gbc = maple_art._check_bundle("maple_event_abyss_gbc", maple_art.GBC_PATHS, range(7))
        self.assertTrue(ok_gbc, msg_gbc)
        for aid in ("maple_event_lw", "maple_event_abyss_gbc"):
            ok, msg = ysync.check_asset(ysync.get_asset_entry(aid))
            self.assertTrue(ok, msg)

        src = (ROOT / "Sprites/NPCs/maple_event.asm").read_text(encoding="utf-8")
        self.assertNotIn("PHK", src, "Bank $74 code must never execute PHK:PLB")
        self.assertGreaterEqual(self.syms["Oracle_MapleEvent_Bank74Start"], 0x74B000)
        self.assertLessEqual(self.syms["Oracle_MapleEvent_Bank74End"], 0x750000)

    def test_02_enemy_kill_hook_filtering_and_register_parity(self) -> None:
        h = self.make_ow_harness(world=0x00)
        # Valid outdoor enemy (Octorok $08, non-harmless, non-boss)
        h.put(SPR_TYPE + 2, 0x08)
        h.put(SPR_PROPS0 + 2, 0x02)
        h.put(SPR_FALL + 2, 0x00)
        h.run_jsl(0x06F923, x=2, dbr=0x06)
        self.assertEqual(h.get(MAPLE_KILL_COUNT), 1)
        self.assertFalse(h.cpu.z, "Non-$BE sprite must clear Zero flag")

        # Valid Abyss enemy ($40)
        h.put(WORLDFLAG, 0x40)
        h.run_jsl(0x06F923, x=2, dbr=0x06)
        self.assertEqual(h.get(MAPLE_KILL_COUNT), 2)

        # $BE parity check (must preserve Z=1 when $0E20,X == $BE)
        h.put(SPR_TYPE + 2, 0xBE)
        h.run_jsl(0x06F923, x=2, dbr=0x06)
        self.assertEqual(h.get(MAPLE_KILL_COUNT), 3)
        self.assertTrue(h.cpu.z, "$BE sprite must leave Zero flag set")

        # Filtered cases: indoor, Special OW world/$8A>=$80, GameState<2, Harmless, Boss, Maple ($EA)
        for setup in (
            lambda: h.put(0x001B, 0x01),
            lambda: (h.put(0x001B, 0x00), h.put(WORLDFLAG, 0x80)),
            lambda: (h.put(WORLDFLAG, 0x00), h.put(0x008A, 0x82)),
            lambda: (h.put(0x008A, 0x03), h.put(GAMESTATE, 0x01)),
            lambda: (h.put(GAMESTATE, 0x02), h.put(SPR_PROPS0 + 2, 0x82)),
            lambda: (h.put(SPR_PROPS0 + 2, 0x02), h.put(SPR_FALL + 2, 0x02)),
            lambda: (h.put(SPR_FALL + 2, 0x00), h.put(SPR_TYPE + 2, 0xEA)),
        ):
            setup()
            h.run_jsl(0x06F923, x=2, dbr=0x06)
            self.assertEqual(h.get(MAPLE_KILL_COUNT), 3)

    def test_03_spawn_gates_and_slot1_mutual_exclusion(self) -> None:
        tick = self.syms["Oracle_MapleEvent_FrameTick"]

        # Blocked cases
        for label, mutate in (
            ("below_kill_threshold", lambda h: h.put(MAPLE_KILL_COUNT, 29)),
            ("gamestate_lt2", lambda h: (h.put(MAPLE_KILL_COUNT, 30), h.put(GAMESTATE, 1))),
            ("indoors", lambda h: (h.put(MAPLE_KILL_COUNT, 30), h.put(0x001B, 1))),
            ("special_ow_80", lambda h: (h.put(MAPLE_KILL_COUNT, 30), h.put(WORLDFLAG, 0x80))),
            ("special_ow_area_82", lambda h: (h.put(MAPLE_KILL_COUNT, 30), h.put(0x008A, 0x82))),
            ("submodule_nonzero", lambda h: (h.put(MAPLE_KILL_COUNT, 30), h.put(0x0011, 1))),
            ("cutscene_active", lambda h: (h.put(MAPLE_KILL_COUNT, 30), h.put(INCUTSCENE, 1))),
            ("slot1_busy", lambda h: (h.put(MAPLE_KILL_COUNT, 30), h.put(SLOT1_ACTIVE_OWNER, 2))),
            ("competing_npc_alive", lambda h: (h.put(MAPLE_KILL_COUNT, 30), h.put(SPR_STATE + 4, 9), h.put(SPR_TYPE + 4, 0x30))),
        ):
            h = self.make_ow_harness(world=0x00)
            mutate(h)
            h.run_jsl(tick)
            self.assertEqual(h.get(ME_ACTIVE_SLOT), 0xFF, f"Gate failed to block spawn: {label}")
            self.assertNotEqual(h.get(SLOT1_ACTIVE_OWNER), 7, f"Slot1 leaked to Maple: {label}")

        # Eligible spawn at 30 kills
        h = self.make_ow_harness(world=0x00)
        h.put(MAPLE_KILL_COUNT, 30)
        h.run_jsl(tick)
        slot = h.get(ME_ACTIVE_SLOT)
        self.assertLess(slot, 16)
        self.assertEqual(h.get(SPR_TYPE + slot), 0xEA)
        self.assertEqual(h.get(SLOT1_ACTIVE_OWNER), 7)

    def test_04_nmi_8stage_dma_and_sp6_snapshot_restore(self) -> None:
        arbiter = self.syms["Oracle_MapleEvent_ArbiterStage"]
        tick = self.syms["Oracle_MapleEvent_FrameTick"]
        cleanup = self.syms["Oracle_MapleEvent_CleanupSlot1AndPalette"]

        for world, expected_4bpp in (
            (0x00, maple_art.LW_PATHS["compiled_4bpp"].read_bytes()),
            (0x40, maple_art.GBC_PATHS["compiled_4bpp"].read_bytes()),
        ):
            h = self.make_ow_harness(world=world, hour=12)
            orig_sp6 = [h.get16(PALB_SPR6A + 2 + i * 2) for i in range(15)]
            h.put(ME_DEBUG_TRIGGER, 1)
            h.run_jsl(tick)
            self.assertEqual(h.get(ME_PAL_SAVED), 1)

            # Verify SP-6 updated with Maple's exact palette
            pal_words = maple_art.LW_PALETTE_WORDS if world == 0x00 else maple_art.GBC_PALETTE_WORDS
            for i in range(15):
                self.assertEqual(h.get16(PAL_SPR6A + 2 + i * 2), pal_words[i + 1])

            # Drive all 8 NMI Slot-1 DMA stages (256 B/f -> VRAM $5400-$57FF)
            for st in range(8):
                self.assertEqual(h.get(ME_VRAM_STATE), 0x80 | st)
                h.put(NMI_CUSTOM_DMA_USED, 0)
                h.run_jsl(arbiter, m8=True, x8=False, dbr=0x00)
                self.assertEqual(h.get(NMI_CUSTOM_DMA_USED), 1)
                self.assertEqual(h.io[0x4304], 0x7E)
                self.assertEqual(h.io[0x4302] | (h.io[0x4303] << 8), 0xA000)

            self.assertEqual(h.get(ME_VRAM_STATE), 0x01)
            self.assertEqual(bytes(h.vram[0xA800:0xB000]), expected_4bpp)

            # Area transition triggers clean Slot-1 & SP-6 restoration!
            h.put(0x008A, 0x04)
            h.run_jsl(tick)
            self.assertEqual(h.get(ME_VRAM_STATE), 0x00)
            self.assertEqual(h.get(SLOT1_ACTIVE_OWNER), 0x00)
            self.assertEqual(h.get(ME_PAL_SAVED), 0x00)
            for i in range(15):
                self.assertEqual(h.get16(PALB_SPR6A + 2 + i * 2), orig_sp6[i])
                self.assertEqual(h.get16(PAL_SPR6A + 2 + i * 2), orig_sp6[i])

    def test_05_full_event_loop_lw_and_abyss_ufo_tier(self) -> None:
        tick = self.syms["Oracle_MapleEvent_FrameTick"]
        spr_main = self.syms["Oracle_Sprite_MapleEvent_Long"]
        arbiter = self.syms["Oracle_MapleEvent_ArbiterStage"]

        for world, meetings, expect_ufo in ((0x00, 0, False), (0x40, 0, False), (0x40, 3, True)):
            h = self.make_ow_harness(world=world)
            h.put(MAPLE_KILL_COUNT, 30)
            h.put(MAPLE_MEETINGS, meetings)
            h.run_jsl(tick)
            slot = h.get(ME_ACTIVE_SLOT)
            self.assertEqual(h.get(SPR_MISCB + slot), 1 if expect_ufo else 0)

            # Finish 8-stage VRAM stream
            for _ in range(8):
                h.run_jsl(arbiter, m8=True, x8=False, dbr=0x00)
            self.assertEqual(h.get(ME_VRAM_STATE), 0x01)

            saw_crash = False
            saw_scramble = False
            saw_escape = False
            saw_ufo_beam = False
            saw_bump = False
            for f in range(900):
                h.put(0x001A, f & 0xFF)
                h.run_jsl(tick)
                if h.get(SPR_STATE + slot) == 0:
                    break
                h.run_jsl(spr_main, x=slot)
                act = h.get(SPR_ACTION + slot)
                oam = h.read_oam_entries()
                if act == 0 and any(ch in (0x79, 0x7B, 0x7D) for _, _, ch, _ in oam):
                    saw_ufo_beam = True
                if act == 1:
                    saw_crash = True
                    if h.get(0x004D) == 0x01:
                        saw_bump = True
                if act == 2:
                    saw_scramble = True
                if act == 4:
                    saw_escape = True

            self.assertTrue(saw_crash, f"world={world:02X} never entered Crash")
            self.assertTrue(saw_scramble, f"world={world:02X} never entered Scramble")
            self.assertTrue(saw_escape, f"world={world:02X} never entered Escape")
            self.assertTrue(saw_bump, f"world={world:02X} never applied harmless bonk")
            if expect_ufo:
                self.assertTrue(saw_ufo_beam, "Abyss meetings>=3 never rendered UFO tractor beam OAM")
            self.assertEqual(h.get(SPR_STATE + slot), 0, "MapleEvent did not despawn cleanly")
            self.assertEqual(h.get(MAPLE_MEETINGS), meetings + 1)
            self.assertEqual(h.get(MAPLE_KILL_COUNT), 0)
            self.assertEqual(h.get(SLOT1_ACTIVE_OWNER), 0)

    def test_06_dream_hut_room0f_maple_unmodified(self) -> None:
        sym_path = ROOT / "Roms/oos168x.sym"
        rom_path = ROOT / "Roms/oos168x.sfc"
        if not (sym_path.is_file() and rom_path.is_file()):
            self.skipTest("Built Roms/oos168x.sfc required")
        syms = parse_sym(sym_path)
        self.assertIn("Oracle_Sprite_Maple_Draw", syms)
        self.assertIn("Oracle_MapleHandler", syms)
        self.assertNotEqual(syms["Oracle_Sprite_MapleEvent_Long"], syms["Oracle_Sprite_Maple_Draw"])

    def _setup_flyin_maple(
        self,
        h: Harness,
        dx: int,
        dy: int,
        *,
        slot: int = 14,
        height: int = 0x08,
        timer_a: int = 4,
        incoming_timer: int | None = 0,
    ) -> None:
        lx, ly = h.get16(LINK_X), h.get16(LINK_Y)
        mx, my = (lx + dx) & 0xFFFF, (ly + dy) & 0xFFFF
        h.put(ME_VRAM_STATE, 0x01)
        h.put(ME_PAL_SYNCED, 0x01)
        h.put(ME_PAL_HOUR, 12)
        h.put(ME_LAST_WORLD, 0x00)
        h.put(ME_ACTIVE_SLOT, slot)
        h.put(SPR_TYPE + slot, 0xEA)
        h.put(SPR_STATE + slot, 0x09)
        h.put(SPR_ACTION + slot, 0x00)
        h.put(SPR_TIMERA + slot, timer_a)
        h.put(SPR_HEIGHT + slot, height)
        h.put(SPR_X + slot, mx & 0xFF)
        h.put(SPR_XH + slot, (mx >> 8) & 0xFF)
        h.put(SPR_Y + slot, my & 0xFF)
        h.put(SPR_YH + slot, (my >> 8) & 0xFF)
        h.put(0x001A, 0x01)
        h.put(0x012E, 0x00)
        if incoming_timer is not None:
            h.put(INPAIN, incoming_timer)

    def _drive_recoil_to_landing(self, h: Harness, counter: int, speed: int) -> tuple[int, int]:
        state_pass = self.syms["Oracle_MapleTest_LinkStatePass"]
        h.put(0x0010, 0x09)
        h.put(0x0024, 0xFF)
        h.put(0x002C, 0x00)
        h.put(0x02C5, 0x00)
        h.put(0x02C6, counter)
        h.put(0x02C7, speed)
        first_timer = -1
        for step in range(1, 301):
            h.run_jsl(state_pass)
            self.assertEqual(h.get(0x0373), 0, "Harmless bump must never queue damage")
            cur = h.get(INPAIN)
            if step == 1:
                first_timer = cur
            if cur == 0:
                for addr in (JUMPING, LINK_STATE, INPAIN, 0x0027, 0x0028):
                    self.assertEqual(h.get(addr), 0, f"Recoil landing left ${addr:04X} nonzero")
                return step, first_timer
            self.assertEqual(h.get(LINK_STATE), 2)
            self.assertEqual(h.get(JUMPING), 1)
        self.fail("Recoil handler did not land within 300 calls")

    def test_07_harmless_bump_recoil_timer_and_controls(self) -> None:
        # Keep Bank $74 allocation strictly below Minecart 4BPP ($74D280)
        self.assertLessEqual(self.syms["Oracle_MapleEvent_Bank74End"], 0x74D280)

        spr_main = self.syms["Oracle_Sprite_MapleEvent_Long"]
        state_pass = self.syms["Oracle_MapleTest_LinkStatePass"]
        expected_matrix = {
            (0, 24): {0: 9, 1: 9, 8: 9, 19: 24},
            (3, 24): {0: 5, 1: 5, 8: 8, 19: 19},
            (0, 8): {0: 10, 1: 10, 8: 10, 19: 19},
            (0, 0): {0: 8, 1: 8, 8: 8, 19: 19},
        }
        for (counter, speed), row in expected_matrix.items():
            for incoming_timer, expected_calls in row.items():
                h = self.make_ow_harness(world=0x00)
                self._setup_flyin_maple(h, 12, 10, incoming_timer=incoming_timer)
                h.run_jsl(spr_main, x=14)
                self.assertEqual(h.get(SPR_ACTION + 14), 1)
                self.assertEqual(h.get(JUMPING), 1)
                self.assertEqual(h.get(0x0029), 0x08)
                self.assertEqual(h.get(0x012E), 0x05)
                self.assertEqual(h.get(INPAIN), 1 if incoming_timer == 0 else incoming_timer)

                calls, first_timer = self._drive_recoil_to_landing(h, counter, speed)
                expected_first = 1 if incoming_timer in (0, 1) else incoming_timer - 1
                self.assertEqual(
                    (calls, first_timer),
                    (expected_calls, expected_first),
                    f"bounce=({counter},{speed}) incoming={incoming_timer}",
                )
                if incoming_timer == 0:
                    self.assertLessEqual(calls, 10)
                    self.assertNotEqual(first_timer, 255)

                h.put(0x00F0, 0x08)
                h.run_jsl(state_pass)
                self.assertEqual(h.get(LINK_STATE), 0)
                self.assertEqual(h.get(0x0026), 0x08)
                self.assertEqual(h.get(0x0067), 0x08)
                self.assertEqual(h.get(0x002F), 0x00)

        facing_by_mask = {8: 0, 4: 2, 2: 4, 1: 6}
        for dx, dy in ((12, 10), (12, -10), (-12, 10), (-12, -10)):
            for mask in (0, 1, 2, 4, 8):
                h = self.make_ow_harness(world=0x00)
                self._setup_flyin_maple(h, dx, dy, incoming_timer=0)
                h.run_jsl(spr_main, x=14)
                self.assertEqual(h.get(0x0028), 0xE8 if dx > 0 else 0x18)
                self.assertEqual(h.get(0x0027), 0xE8 if dy > 0 else 0x18)
                self.assertEqual(h.get(INPAIN), 1)
                calls, first_timer = self._drive_recoil_to_landing(h, 0, 24)
                self.assertEqual((calls, first_timer), (9, 1))
                h.put(0x00F0, mask)
                h.run_jsl(state_pass)
                self.assertEqual(h.get(LINK_STATE), 0)
                self.assertEqual(h.get(0x0026), mask)
                self.assertEqual(h.get(0x0067), mask)
                if mask:
                    self.assertEqual(h.get(0x002F), facing_by_mask[mask])

    def test_08_enemy_damage_and_non_bump_paths_unchanged(self) -> None:
        spr_main = self.syms["Oracle_Sprite_MapleEvent_Long"]
        enemy_hit = self.syms["Oracle_MapleTest_EnemyDamagePlusRecoil_Long"]
        damage_pass = self.syms["Oracle_MapleTest_LinkDamagePass"]
        state_pass = self.syms["Oracle_MapleTest_LinkStatePass"]

        for dx, dy in ((9, 10), (9, -10), (-9, 10), (-9, -10)):
            for guard, simultaneous in ((0, False), (1, False), (2, False), (3, False), (0, True)):
                h = self.make_ow_harness(world=0x00)
                lx, ly = h.get16(LINK_X), h.get16(LINK_Y)
                ex, ey = (lx + dx) & 0xFFFF, (ly + dy) & 0xFFFF
                h.put(SPR_TYPE + 12, 0x08)
                h.put(SPR_BUMP + 12, 0x01)
                h.put(SPR_STATE + 12, 0x09)
                h.put(SPR_X + 12, ex & 0xFF)
                h.put(SPR_XH + 12, (ex >> 8) & 0xFF)
                h.put(SPR_Y + 12, ey & 0xFF)
                h.put(SPR_YH + 12, (ey >> 8) & 0xFF)
                h.put(LINK_HP, 24)
                h.put(0x031F, 1 if (guard & 1) else 0)
                h.put(0x037B, 1 if (guard & 2) else 0)

                h.run_jsl(enemy_hit, x=12)
                self.assertEqual(h.cpu.db, 0)
                self.assertEqual(
                    (h.get(INPAIN), h.get(JUMPING), h.get(0x0373)),
                    (0, 0, 0) if guard else (19, 1, 4),
                )
                if simultaneous:
                    self._setup_flyin_maple(h, 12, 10, incoming_timer=None)
                    h.run_jsl(spr_main, x=14)
                    self.assertEqual(h.get(SPR_ACTION + 14), 1)
                    self.assertEqual(h.get(INPAIN), 19)
                    self.assertEqual(h.get(0x0373), 4)
                    self.assertEqual(h.get(0x012E), 0x05)

                h.run_jsl(damage_pass)
                self.assertEqual(h.get(LINK_HP), 24 if guard else 20)
                if not guard:
                    self.assertEqual(h.get(0x031F), 58)
                h.run_jsl(state_pass)
                self.assertEqual(h.get(INPAIN), 0 if guard else 18)
                self.assertEqual(h.get(LINK_STATE), 0 if guard else 2)

        # Distance miss, height miss, and timeout paths must never seed INPAIN or set JUMPING
        non_bump_cases = (
            ("miss_dx", 24, 10, 0x08, 4, 0),
            ("miss_dy", 10, 24, 0x08, 4, 0),
            ("miss_height", 12, 10, 0x16, 4, 0),
            ("timeout", 12, 10, 0x08, 0, 1),
        )
        for label, dx, dy, height, timer_a, expect_action in non_bump_cases:
            for incoming_timer in (0, 8):
                h = self.make_ow_harness(world=0x00)
                self._setup_flyin_maple(
                    h, dx, dy, height=height, timer_a=timer_a, incoming_timer=incoming_timer,
                )
                h.run_jsl(spr_main, x=14)
                self.assertEqual(h.get(SPR_ACTION + 14), expect_action, label)
                self.assertEqual(h.get(INPAIN), incoming_timer, f"{label} timer={incoming_timer}")
                self.assertEqual(h.get(JUMPING), 0, f"{label} timer={incoming_timer}")
                self.assertEqual(h.get(0x012E), 0, f"{label} timer={incoming_timer}")


if __name__ == "__main__":
    unittest.main()

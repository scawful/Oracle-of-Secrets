"""Compiled 65816 and source contract tests for Wave 2A minecart mechanics.

Covers:
1. SwitchRam relocation off NmiArbiter ($0230 -> $0240..$025F).
2. Plane-aware SprFloor lookups and boarding / toss guards.
3. Mid-ride Roc's Feather jump-out (Bank $6C $6CCA00), DBR=0x00 contract,
   dual X/Y bindings, Fierce Deity / doorway / unowned guards, and empty
   coasting docking without resetting player state.
"""
from __future__ import annotations

from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
MINECART_ASM = ROOT / "Sprites/Objects/minecart.asm"
SYMBOLS_ASM = ROOT / "Core/symbols.asm"
SWITCH_ASM = ROOT / "Sprites/Objects/switch_track.asm"
WARDROBE_ASM = ROOT / "Menu/menu_wardrobe.asm"
FEATHER_ASM = ROOT / "Items/jump_feather.asm"


def _extract_routine(text: str, name: str) -> str:
    start = text.index(f"{name}:\n{{")
    end = text.index("\n}", start) + 2
    return text[start:end]


def _load_symbols() -> dict[str, int]:
    syms: dict[str, int] = {
        "North": 0,
        "East": 1,
        "South": 2,
        "West": 3,
        "Up": 0,
        "Down": 1,
        "Left": 2,
        "Right": 3,
        "Sprite_Minecart": 0xA3,
    }
    for path in (SYMBOLS_ASM, MINECART_ASM):
        for name, hexval in re.findall(
            r"^\s*(!?\w+)\s*=\s*\$([0-9A-Fa-f]+)", path.read_text(), re.M
        ):
            syms[name] = int(hexval, 16)
    return syms


class Wave2ACpu:
    """Deterministic 65816 runner supporting Bank $6C JSL/RTL/DBR execution."""

    def __init__(self, rom: bytes, jump_stub_addr: int, stop_stub_addrs: dict[int, str] | None = None):
        self.rom = rom
        self.mem: dict[int, int] = {}
        self.jump_stub_addr = jump_stub_addr
        self.stop_stub_addrs = stop_stub_addrs or {}
        self.jump_calls: list[dict[str, int]] = []
        self.stop_calls: list[str] = []

        self.a = 0
        self.x = 0
        self.y = 0
        self.dbr = 0x6C
        self.m16 = False
        self.c = False
        self.z = False
        self.n = False

    def _bank_off(self, full_addr: int) -> int:
        bank = (full_addr >> 16) & 0xFF
        off = full_addr & 0xFFFF
        return (bank & 0x7F) * 0x8000 + (off - 0x8000)

    def _u8_pc(self, pc: int) -> tuple[int, int]:
        return self.rom[self._bank_off(pc)], pc + 1

    def _u16_pc(self, pc: int) -> tuple[int, int]:
        off = self._bank_off(pc)
        return self.rom[off] | (self.rom[off + 1] << 8), pc + 2

    def _u24_pc(self, pc: int) -> tuple[int, int]:
        off = self._bank_off(pc)
        return self.rom[off] | (self.rom[off + 1] << 8) | (self.rom[off + 2] << 16), pc + 3

    def _eff_wram(self, addr: int) -> int:
        # LowRAM $0000-$1FFF is mirrored only in System/LoROM banks, not Bank $6C ROM-side
        # if DBR wasn't set; preserve non-mirrored distinction so DBR bugs fail loudly!
        addr16 = addr & 0xFFFF
        if addr16 < 0x2000:
            if (self.dbr & 0x7F) <= 0x3F or (0x80 <= self.dbr <= 0xBF):
                return 0x7E0000 + addr16
            return (self.dbr << 16) + addr16
        return (self.dbr << 16) + addr16

    def _nz(self, val: int, wide: bool) -> None:
        mask = 0xFFFF if wide else 0xFF
        sign = 0x8000 if wide else 0x80
        v = val & mask
        self.z = v == 0
        self.n = bool(v & sign)

    def _read(self, full_addr: int, wide: bool) -> int:
        v0 = self.mem.get(full_addr, 0)
        if not wide:
            return v0
        v1 = self.mem.get(full_addr + 1, 0)
        return v0 | (v1 << 8)

    def _write(self, full_addr: int, val: int, wide: bool) -> None:
        self.mem[full_addr] = val & 0xFF
        if wide:
            self.mem[full_addr + 1] = (val >> 8) & 0xFF

    def _pack_p(self) -> int:
        return (
            (0x80 if self.n else 0)
            | (0x20 if self.m16 else 0)
            | 0x10
            | (0x02 if self.z else 0)
            | (0x01 if self.c else 0)
        )

    def _unpack_p(self, p: int) -> None:
        self.n = bool(p & 0x80)
        self.m16 = bool(p & 0x20)
        self.z = bool(p & 0x02)
        self.c = bool(p & 0x01)

    def run_rtl(self, entry_pc: int, slot: int, init_dbr: int = 0x31) -> bool:
        self.x = slot & 0xFF
        self.y = 0
        self.dbr = init_dbr
        self.m16 = False
        self.c = False
        stack: list[int] = []
        call_stack: list[int] = []
        pc = entry_pc

        def branch(cond: bool, cur_pc: int) -> int:
            off, next_pc = self._u8_pc(cur_pc)
            if off >= 0x80:
                off -= 0x100
            return (next_pc + off) if cond else next_pc

        for _ in range(400):
            op, pc = self._u8_pc(pc)
            if op == 0x8B:  # PHB
                stack.append(self.dbr)
            elif op == 0xAB:  # PLB
                self.dbr = stack.pop()
            elif op == 0x4B:  # PHK
                stack.append((pc - 1) >> 16)
            elif op == 0x48:  # PHA
                if self.m16:
                    stack.append((self.a >> 8) & 0xFF)
                    stack.append(self.a & 0xFF)
                else:
                    stack.append(self.a & 0xFF)
            elif op == 0x68:  # PLA
                if self.m16:
                    lo = stack.pop()
                    hi = stack.pop()
                    self.a = lo | (hi << 8)
                else:
                    self.a = (self.a & 0xFF00) | stack.pop()
                self._nz(self.a, self.m16)
            elif op == 0xDA:  # PHX
                stack.append(self.x & 0xFF)
            elif op == 0xFA:  # PLX
                self.x = stack.pop()
                self._nz(self.x, False)
            elif op == 0x5A:  # PHY
                stack.append(self.y & 0xFF)
            elif op == 0x7A:  # PLY
                self.y = stack.pop()
                self._nz(self.y, False)
            elif op == 0x08:  # PHP
                stack.append(self._pack_p())
            elif op == 0x28:  # PLP
                self._unpack_p(stack.pop())
            elif op == 0xC2:  # REP
                imm, pc = self._u8_pc(pc)
                if imm & 0x20:
                    self.m16 = True
            elif op == 0xE2:  # SEP
                imm, pc = self._u8_pc(pc)
                if imm & 0x20:
                    self.m16 = False
            elif op == 0x38:  # SEC
                self.c = True
            elif op == 0x18:  # CLC
                self.c = False
            elif op == 0x8A:  # TXA
                if self.m16:
                    self.a = self.x & 0xFF
                else:
                    self.a = (self.a & 0xFF00) | (self.x & 0xFF)
                self._nz(self.a, self.m16)
            elif op == 0xA8:  # TAY
                self.y = self.a & 0xFF
                self._nz(self.y, False)
            elif op == 0xBB:  # TYX (X8)
                self.x = self.y
                self._nz(self.x, False)
            elif op == 0x0A:  # ASL A
                if self.m16:
                    self.c = bool(self.a & 0x8000)
                    self.a = (self.a << 1) & 0xFFFF
                else:
                    self.c = bool(self.a & 0x80)
                    self.a = (self.a & 0xFF00) | ((self.a << 1) & 0xFF)
                self._nz(self.a, self.m16)
            elif op == 0xEB:  # XBA
                lo = self.a & 0xFF
                hi = (self.a >> 8) & 0xFF
                self.a = (lo << 8) | hi
                self._nz(self.a & 0xFF, False)
            elif op == 0xA9:  # LDA #imm
                if self.m16:
                    val, pc = self._u16_pc(pc)
                    self.a = val
                else:
                    val, pc = self._u8_pc(pc)
                    self.a = (self.a & 0xFF00) | val
                self._nz(self.a, self.m16)
            elif op == 0xA5:  # LDA dp
                dp, pc = self._u8_pc(pc)
                val = self._read(0x7E0000 + dp, self.m16)
                self.a = val if self.m16 else ((self.a & 0xFF00) | val)
                self._nz(self.a, self.m16)
            elif op in (0xAD, 0xBD, 0xB9):  # LDA abs[,X|,Y]
                addr, pc = self._u16_pc(pc)
                if op == 0xBD:
                    addr += self.x
                elif op == 0xB9:
                    addr += self.y
                val = self._read(self._eff_wram(addr), self.m16)
                self.a = val if self.m16 else ((self.a & 0xFF00) | val)
                self._nz(self.a, self.m16)
            elif op == 0xAE:  # LDX abs
                addr, pc = self._u16_pc(pc)
                self.x = self._read(self._eff_wram(addr), False)
                self._nz(self.x, False)
            elif op == 0xE0:  # CPX #imm
                rhs, pc = self._u8_pc(pc)
                lhs = self.x & 0xFF
                self.c = lhs >= rhs
                self._nz(lhs - rhs, False)
            elif op == 0xC0:  # CPY #imm (X8)
                rhs, pc = self._u8_pc(pc)
                self.c = self.y >= rhs
                self._nz(self.y - rhs, False)
            elif op == 0xAF:  # LDA.l
                addr24, pc = self._u24_pc(pc)
                val = self._read(addr24, self.m16)
                self.a = val if self.m16 else ((self.a & 0xFF00) | val)
                self._nz(self.a, self.m16)
            elif op == 0x85:  # STA dp
                dp, pc = self._u8_pc(pc)
                self._write(0x7E0000 + dp, self.a, self.m16)
            elif op == 0x9F:  # STA long,X
                addr, pc = self._u24_pc(pc)
                self._write(addr + self.x, self.a, self.m16)
            elif op in (0x8D, 0x9D, 0x99):  # STA abs[,X|,Y]
                addr, pc = self._u16_pc(pc)
                if op == 0x9D:
                    addr += self.x
                elif op == 0x99:
                    addr += self.y
                self._write(self._eff_wram(addr), self.a, self.m16)
            elif op == 0x64:  # STZ dp
                dp, pc = self._u8_pc(pc)
                self._write(0x7E0000 + dp, 0, self.m16)
            elif op in (0x9C, 0x9E):  # STZ abs[,X]
                addr, pc = self._u16_pc(pc)
                if op == 0x9E:
                    addr += self.x
                self._write(self._eff_wram(addr), 0, self.m16)
            elif op == 0x05:  # ORA dp
                dp, pc = self._u8_pc(pc)
                v = self._read(0x7E0000 + dp, self.m16)
                if self.m16:
                    self.a |= v
                else:
                    self.a = (self.a & 0xFF00) | ((self.a & 0xFF) | v)
                self._nz(self.a, self.m16)
            elif op == 0x09:  # ORA #imm
                if self.m16:
                    imm, pc = self._u16_pc(pc)
                    self.a |= imm
                else:
                    imm, pc = self._u8_pc(pc)
                    self.a = (self.a & 0xFF00) | ((self.a & 0xFF) | imm)
                self._nz(self.a, self.m16)
            elif op == 0x29:  # AND #imm
                if self.m16:
                    imm, pc = self._u16_pc(pc)
                    self.a &= imm
                else:
                    imm, pc = self._u8_pc(pc)
                    self.a = (self.a & 0xFF00) | ((self.a & 0xFF) & imm)
                self._nz(self.a, self.m16)
            elif op == 0xC9:  # CMP #imm
                if self.m16:
                    rhs, pc = self._u16_pc(pc)
                    lhs = self.a & 0xFFFF
                else:
                    rhs, pc = self._u8_pc(pc)
                    lhs = self.a & 0xFF
                self.c = lhs >= rhs
                self._nz(lhs - rhs, self.m16)
            elif op == 0xCD:  # CMP abs
                addr, pc = self._u16_pc(pc)
                rhs = self._read(self._eff_wram(addr), self.m16)
                lhs = self.a & (0xFFFF if self.m16 else 0xFF)
                self.c = lhs >= rhs
                self._nz(lhs - rhs, self.m16)
            elif op == 0xF0:
                pc = branch(self.z, pc)
            elif op == 0xD0:
                pc = branch(not self.z, pc)
            elif op == 0xB0:
                pc = branch(self.c, pc)
            elif op == 0x90:
                pc = branch(not self.c, pc)
            elif op == 0x80:
                pc = branch(True, pc)
            elif op == 0x20:  # JSR abs (within current bank)
                target16, pc = self._u16_pc(pc)
                full_target = (pc & 0xFF0000) | target16
                if full_target in self.stop_stub_addrs:
                    self.stop_calls.append(self.stop_stub_addrs[full_target])
                else:
                    call_stack.append(pc)
                    pc = full_target
            elif op == 0x60:  # RTS
                if not call_stack:
                    return self.c
                pc = call_stack.pop()
            elif op == 0x22:  # JSL long
                target24, pc = self._u24_pc(pc)
                if target24 == self.jump_stub_addr:
                    self.jump_calls.append(
                        {
                            "dbr": self.dbr,
                            "slot_x": self.x,
                            "floor_ee": self._read(0x7E00EE, False),
                            "link_in_cart": self._read(0x7E0035, False),
                            "held_f0": self._read(0x7E00F0, False),
                        }
                    )
                    # Assert LinkItem_JumpFeather sees DBR mirroring LowRAM ($00).
                    assert self.dbr == 0x00, f"Expected DBR=$00 before JSL LinkItem_JumpFeather, got ${self.dbr:02X}"
                    # Mirror JumpFeather state updates and deliberately clobber X/Y to prove caller saves X.
                    self._write(0x7E005D, 0x02, False)
                    self._write(0x7E004D, 0x02, False)
                    self._write(0x7E0046, 0x20, False)
                    self._write(0x7E0029, 0x24, False)
                    self._write(0x7E02C7, 0x24, False)
                    f0 = self._read(0x7E00F0, False)
                    vx = 0x10 if (f0 & 0x01) else (0xF0 if (f0 & 0x02) else 0)
                    vy = 0x10 if (f0 & 0x04) else (0xF0 if (f0 & 0x08) else 0)
                    self._write(0x7E0027, vy, False)
                    self._write(0x7E0028, vx, False)
                    self.x = 0xAA
                    self.y = 0xBB
                elif target24 in self.stop_stub_addrs:
                    self.stop_calls.append(self.stop_stub_addrs[target24])
                else:
                    raise AssertionError(f"Unexpected JSL target ${target24:06X}")
            elif op == 0x6B:  # RTL
                assert len(stack) == 0, f"Unbalanced stack on RTL: {stack}"
                return self.c
            else:
                raise AssertionError(f"Unhandled opcode ${op:02X} at pc=${pc - 1:06X}")
        raise AssertionError("Routine did not return within 400 steps")


class TestMinecartWave2A(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        asar = shutil.which("asar")
        if not asar:
            raise unittest.SkipTest("asar not on PATH")
        minecart_text = MINECART_ASM.read_text()
        syms = _load_symbols()
        cls.syms = syms
        defs = "\n".join(
            f"{k} = ${v:04X}" if k.startswith("!") else f"{k} = ${v:06X}"
            for k, v in syms.items()
            if (k.startswith("!") or k in {"SprY", "SprX", "SprYH", "SprXH", "SprFloor", "SprDefl", "SprAction", "SprMiscB", "SprMiscD", "SprMiscF", "SprMiscG", "SprTimerA", "SprTimerD", "SprYSpeed", "SprXSpeed", "SprSubtype", "SprCachedX", "SprCachedY", "North", "East", "South", "West"})
        )
        # Keep only explicit 16-bit vs 24-bit equates cleanly.
        asm = f"""lorom
org $008000
DragYL = $0B7C
DragYH = $0B7D
DragXL = $0B7E
DragXH = $0B7F
LinkSomaria = $02F5
RocsFeather = $7EF34D
ItemBindingSavedVersion = $7EF3B9
ItemBindingSavedX = $7EF3BB
{defs}
!MinecartTrackX = $0768
!MinecartTrackY = $07A8
!MinecartTrackRoom = $0728
Minecart_RubbleParking = $7EDB40
!MinecartLeavingYardStop = SprMiscD
!MinecartJunctionLatch = SprMiscF

org $008100
LinkItem_JumpFeather:
  RTL
RoundCoords:
  RTS

StopCart_Entry:
{_extract_routine(minecart_text, "StopCart")}

org $6CCA00
{_extract_routine(minecart_text, "Minecart_TryMidRideFeatherJump")}
{_extract_routine(minecart_text, "Minecart_CheckCoastingBounds")}
{_extract_routine(minecart_text, "Minecart_OnPlayerFeatherJump")}
"""
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "wave2a.asm"
            rom = Path(td) / "wave2a.sfc"
            sym = Path(td) / "wave2a.sym"
            src.write_text(asm)
            rom.write_bytes(b"\x00" * 0x400000)
            res = subprocess.run(
                [asar, "--no-title-check", f"--symbols-path={sym}", "--symbols=wla", str(src), str(rom)],
                capture_output=True,
                text=True,
            )
            if res.returncode != 0:
                raise AssertionError(f"asar failed:\n{res.stdout}\n{res.stderr}")
            cls.rom = rom.read_bytes()
            cls.labels: dict[str, int] = {}
            for line in sym.read_text().splitlines():
                m = re.match(r"^([0-9A-Fa-f]{2}):([0-9A-Fa-f]{4})\s+(\S+)$", line.strip())
                if m:
                    cls.labels[m.group(3)] = (int(m.group(1), 16) << 16) | int(m.group(2), 16)

    def test_switch_ram_relocated_off_nmi_arbiter(self) -> None:
        sym_text = SYMBOLS_ASM.read_text()
        sw_text = SWITCH_ASM.read_text()
        self.assertRegex(sym_text, r"SwitchRam_Start\s*=\s*\$7E0240")
        self.assertRegex(sym_text, r"SwitchRam_End\s*=\s*\$7E0260")
        self.assertIn("SwitchRam = $0240", sw_text)
        self.assertNotIn("SwitchRam = $0230", sw_text)

    def test_plane_aware_sprfloor_and_boarding_guards(self) -> None:
        mc_text = MINECART_ASM.read_text()
        wb_text = WARDROBE_ASM.read_text()

        # Zero hardcoded LDA.b #$00 : JSL Sprite_GetTileAttr calls remain.
        self.assertEqual(
            len(re.findall(r"LDA\.b #\$00\s*:\s*JSL Sprite_GetTileAttr", mc_text)),
            0,
            "Found plane-blind LDA.b #$00 : JSL Sprite_GetTileAttr",
        )
        self.assertGreaterEqual(
            len(re.findall(r"LDA\.w SprFloor,\s*X\s*:\s*JSL Sprite_GetTileAttr", mc_text)),
            4,
        )
        can_board = _extract_routine(mc_text, "CheckIfPlayerCanBoard")
        self.assertIn("LDA.w SprMiscG, X : BNE", can_board)
        self.assertIn("LDA.w SprFloor, X : CMP.b $EE : BNE", can_board)

        stop_tiles = _extract_routine(mc_text, "CheckForStopTiles")
        self.assertIn("CMP.b #!MinecartCoastFlag : BEQ", stop_tiles)
        self.assertIn("MINECART_WAVE2_BANK6C", wb_text)

    def test_midride_feather_jump_y_and_x_and_guards(self) -> None:
        jump_fn = self.labels["Minecart_TryMidRideFeatherJump"]
        jump_stub = self.labels["LinkItem_JumpFeather"]
        spr_floor = 0x7E0000 + self.syms["SprFloor"]
        spr_misc_b = 0x7E0000 + self.syms["SprMiscB"]
        spr_misc_g = 0x7E0000 + self.syms["SprMiscG"]
        spr_timer_a = 0x7E0000 + self.syms["SprTimerA"]

        # 1. Y-bound Feather jump out while riding West (slot=3) with no D-pad held -> coast & -$14 X vel.
        cpu = Wave2ACpu(self.rom, jump_stub)
        cpu.mem[0x7E0035] = 1         # !LinkInCart
        cpu.mem[0x7E07EA] = 3         # !MinecartCurrent
        cpu.mem[0x7EF34D] = 1         # RocsFeather owned
        cpu.mem[0x7E00F4] = 0x40      # Y pressed
        cpu.mem[0x7E0202] = 0x11      # Roc's Feather on Y
        cpu.mem[spr_floor + 3] = 0x01 # SprFloor[3] = BG2 lower plane
        cpu.mem[spr_misc_b + 3] = 0x03# SprMiscB[3] = West
        cpu.mem[0x7E0B7C] = 0x55      # DragYL nonzero
        cpu.mem[0x7E02F5] = 0x02      # LinkSomaria

        self.assertTrue(cpu.run_rtl(jump_fn, slot=3))
        self.assertEqual(len(cpu.jump_calls), 1)
        self.assertEqual(cpu.x, 3, "X register must be preserved across LinkItem_JumpFeather")
        self.assertEqual(cpu.dbr, 0x31, "DBR must be restored on exit")
        self.assertEqual(cpu.mem[0x7E0035], 0)
        self.assertEqual(cpu.mem[0x7E02F5], 0)
        self.assertEqual(cpu.mem[0x7E07EA], 0)
        self.assertEqual(cpu.mem[0x7E00EE], 1, "$EE must sync to SprFloor, X")
        self.assertEqual(cpu.mem[spr_misc_g + 3], 2, "SprMiscG must become !MinecartCoastFlag")
        self.assertEqual(cpu.mem[spr_timer_a + 3], 0x24, "SprTimerA reboard cooldown missing")
        self.assertEqual(cpu.mem[0x7E0B7C], 0)
        self.assertEqual(cpu.mem[0x7E005D], 2)
        self.assertEqual(cpu.mem[0x7E004D], 2)
        self.assertEqual(cpu.mem[0x7E0028], 0xEC, "Expected West forward takeoff -$14")

        # 2. X-bound Feather with Fierce Deity mask ($0D) + held North ($F0=$08) -> preserves held jump.
        cpu_x = Wave2ACpu(self.rom, jump_stub)
        cpu_x.mem[0x7E0035] = 1
        cpu_x.mem[0x7E07EA] = 2
        cpu_x.mem[0x7EF34D] = 1
        cpu_x.mem[0x7E02B2] = 0x0D     # Fierce Deity Mask
        cpu_x.mem[0x7E00F6] = 0x40     # X pressed
        cpu_x.mem[0x7EF3B9] = 1        # ItemBindingSavedVersion
        cpu_x.mem[0x7EF3BB] = 0x11     # ItemBindingSavedX = Feather
        cpu_x.mem[0x7E00F0] = 0x08     # Holding Up
        cpu_x.mem[spr_misc_b + 2] = 0x01 # East cart

        self.assertTrue(cpu_x.run_rtl(jump_fn, slot=2))
        self.assertEqual(cpu_x.mem[0x7E0027], 0xF0, "Held D-pad must preserve LinkItem_JumpFeather axis")
        self.assertEqual(cpu_x.mem[0x7E0028], 0x00)

        # 3. Reject FD Y press (belongs to Astral Helix Tempest) when Feather isn't on X.
        cpu_fd_y = Wave2ACpu(self.rom, jump_stub)
        cpu_fd_y.mem[0x7E0035] = 1
        cpu_fd_y.mem[0x7E07EA] = 2
        cpu_fd_y.mem[0x7EF34D] = 1
        cpu_fd_y.mem[0x7E02B2] = 0x0D
        cpu_fd_y.mem[0x7E00F4] = 0x40
        cpu_fd_y.mem[0x7E0202] = 0x11
        self.assertFalse(cpu_fd_y.run_rtl(jump_fn, slot=2))
        self.assertEqual(cpu_fd_y.mem.get(spr_misc_g + 2, 0), 0)

        # 4. Reject unowned RocsFeather = 0 and already airborne $46 != 0.
        for bad_addr, bad_val in ((0x7EF34D, 0), (0x7E0046, 8), (0x7E006C, 1)):
            cpu_bad = Wave2ACpu(self.rom, jump_stub)
            cpu_bad.mem[0x7E0035] = 1
            cpu_bad.mem[0x7E07EA] = 1
            cpu_bad.mem[0x7EF34D] = 1
            cpu_bad.mem[0x7E00F4] = 0x40
            cpu_bad.mem[0x7E0202] = 0x11
            cpu_bad.mem[bad_addr] = bad_val
            self.assertFalse(cpu_bad.run_rtl(jump_fn, slot=1))
            self.assertEqual(len(cpu_bad.jump_calls), 0)

    def test_coasting_bounds_and_stop_cart_preservation(self) -> None:
        bounds_fn = self.labels["Minecart_CheckCoastingBounds"]
        stop_fn = self.labels["StopCart"]
        round_stub = self.labels["RoundCoords"]
        spr_x = 0x7E0000 + self.syms["SprX"]
        spr_xh = 0x7E0000 + self.syms["SprXH"]
        spr_y = 0x7E0000 + self.syms["SprY"]
        spr_yh = 0x7E0000 + self.syms["SprYH"]
        spr_misc_g = 0x7E0000 + self.syms["SprMiscG"]

        def set_xy(cpu: Wave2ACpu, slot: int, x: int, y: int) -> None:
            cpu.mem[spr_x + slot] = x & 0xFF
            cpu.mem[spr_xh + slot] = (x >> 8) & 0xFF
            cpu.mem[spr_y + slot] = y & 0xFF
            cpu.mem[spr_yh + slot] = (y >> 8) & 0xFF

        for x, y, expected in (
            (0x0F00, 0x1100, False),  # local (256, 256) in center of room $87/$98
            (0x0E08, 0x1100, True),   # local_x = 8 < $14
            (0x0FF0, 0x1100, True),   # local_x = $1F0 >= $1EC
            (0x0F00, 0x1008, True),   # local_y = 8 < $14
            (0x0F00, 0x11F4, True),   # local_y = $1F4 >= $1EC
        ):
            cpu = Wave2ACpu(self.rom, 0)
            set_xy(cpu, 1, x, y)
            self.assertEqual(cpu.run_rtl(bounds_fn, slot=1), expected, f"bounds failed for ({x:#x}, {y:#x})")
            self.assertEqual(cpu.x, 1)

        # Coasting StopCart must clear SprMiscG[4] and SprDefl[4] bit 7 without clobbering active Cart #2 in Link's vars.
        spr_defl = 0x7E0000 + self.syms["SprDefl"]
        cpu_stop = Wave2ACpu(self.rom, 0, {round_stub: "RoundCoords"})
        cpu_stop.mem[spr_misc_g + 4] = 2   # coasting empty cart in slot 4
        cpu_stop.mem[spr_defl + 4] = 0x80
        cpu_stop.mem[0x7E0035] = 1         # Link now riding slot 2
        cpu_stop.mem[0x7E02F5] = 2
        cpu_stop.mem[0x7E07EA] = 2
        cpu_stop.run_rtl(stop_fn, slot=4, init_dbr=0x00)
        self.assertEqual(cpu_stop.mem[spr_misc_g + 4], 0)
        self.assertEqual(cpu_stop.mem[spr_defl + 4], 0)
        self.assertEqual(cpu_stop.mem[0x7E0035], 1)
        self.assertEqual(cpu_stop.mem[0x7E02F5], 2)
        self.assertEqual(cpu_stop.mem[0x7E07EA], 2)

    def test_on_player_feather_jump_dismount_and_fast_exit(self) -> None:
        feather_txt = FEATHER_ASM.read_text()
        self.assertIn("MINECART_WAVE2_BANK6C", feather_txt)
        self.assertIn("JSL Minecart_OnPlayerFeatherJump", feather_txt)

        hook_fn = self.labels["Minecart_OnPlayerFeatherJump"]
        spr_floor = 0x7E0000 + self.syms["SprFloor"]
        spr_defl = 0x7E0000 + self.syms["SprDefl"]
        spr_act = 0x7E0000 + self.syms["SprAction"]
        spr_misc_b = 0x7E0000 + self.syms["SprMiscB"]
        spr_misc_g = 0x7E0000 + self.syms["SprMiscG"]
        spr_timer_a = 0x7E0000 + self.syms["SprTimerA"]

        # 1. On foot (!LinkInCart == 0): fast exit leaves everything untouched, preserves X & DBR.
        cpu_foot = Wave2ACpu(self.rom, 0)
        cpu_foot.mem[0x7E0035] = 0
        cpu_foot.mem[spr_misc_g + 5] = 0
        cpu_foot.run_rtl(hook_fn, slot=7, init_dbr=0x07)
        self.assertEqual(cpu_foot.x, 7)
        self.assertEqual(cpu_foot.dbr, 0x07)
        self.assertEqual(cpu_foot.mem[spr_misc_g + 5], 0)

        # 2. Moving East cart (slot=13, Act=3, SprMiscB=1, SprFloor=1), no D-pad held -> coast & +$14 X vel.
        cpu_ride = Wave2ACpu(self.rom, 0)
        cpu_ride.mem[0x7E0035] = 1
        cpu_ride.mem[0x7E02F5] = 2
        cpu_ride.mem[0x7E07EA] = 13
        cpu_ride.mem[spr_floor + 13] = 1
        cpu_ride.mem[spr_act + 13] = 3
        cpu_ride.mem[spr_misc_b + 13] = 1
        cpu_ride.mem[0x7E0B7C] = 0x44
        cpu_ride.mem[0x7E0027] = 0x00
        cpu_ride.mem[0x7E0028] = 0x00
        cpu_ride.run_rtl(hook_fn, slot=9, init_dbr=0x07)
        self.assertEqual(cpu_ride.x, 9, "Caller X must be preserved")
        self.assertEqual(cpu_ride.dbr, 0x07, "Caller DBR must be preserved")
        self.assertEqual(cpu_ride.mem[0x7E0035], 0)
        self.assertEqual(cpu_ride.mem[0x7E02F5], 0)
        self.assertEqual(cpu_ride.mem[0x7E07EA], 0)
        self.assertEqual(cpu_ride.mem[0x7E0B7C], 0)
        self.assertEqual(cpu_ride.mem[0x7E00EE], 1)
        self.assertEqual(cpu_ride.mem[spr_misc_g + 13], 2)
        self.assertEqual(cpu_ride.mem[spr_defl + 13], 0x80)
        self.assertEqual(cpu_ride.mem[spr_timer_a + 13], 0x24)
        self.assertEqual(cpu_ride.mem[0x7E0028], 0x14, "Expected East forward momentum +$14")

        # 3. Held D-pad ($F0=$08 Up) must preserve existing LinkItem_JumpFeather axis velocity ($27=0xF0).
        cpu_held = Wave2ACpu(self.rom, 0)
        cpu_held.mem[0x7E0035] = 1
        cpu_held.mem[0x7E02F5] = 2
        cpu_held.mem[0x7E07EA] = 4
        cpu_held.mem[spr_act + 4] = 5  # MoveWest
        cpu_held.mem[spr_misc_b + 4] = 3
        cpu_held.mem[0x7E00F0] = 0x08
        cpu_held.mem[0x7E0027] = 0xF0
        cpu_held.mem[0x7E0028] = 0x00
        cpu_held.run_rtl(hook_fn, slot=2, init_dbr=0x07)
        self.assertEqual(cpu_held.mem[0x7E0027], 0xF0)
        self.assertEqual(cpu_held.mem[0x7E0028], 0x00)
        self.assertEqual(cpu_held.mem[spr_misc_g + 4], 2)


if __name__ == "__main__":
    unittest.main()

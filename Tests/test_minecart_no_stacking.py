"""Compiled 65816 checks for minecart spawn deduplication and bumper collision.

Assembles the unmodified Minecart_HasOtherCartAtCoords and
Minecart_CheckOtherCartCollision routines from Sprites/Objects/minecart.asm
via asar and runs both through a deterministic 65816 subset interpreter.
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
TRACKS_ASM = ROOT / "Sprites/Objects/data/minecart_tracks.asm"


def _load_symbols() -> dict[str, int]:
    syms: dict[str, int] = {
        "Sprite_Minecart": 0xA3,
        "North": 0,
        "East": 1,
        "South": 2,
        "West": 3,
    }
    for path in (SYMBOLS_ASM, MINECART_ASM):
        for name, hexval in re.findall(
            r"^\s*(!?\w+)\s*=\s*\$([0-9A-Fa-f]+)", path.read_text(), re.M
        ):
            val = int(hexval, 16)
            syms[name] = val & 0xFFFF if (val >> 16) == 0x7E else val
    return syms


def _extract_routine(name: str) -> str:
    text = MINECART_ASM.read_text()
    start = text.index(f"{name}:\n{{")
    end = text.index("\n}", start) + 2
    return text[start:end]


def _assemble_guard(routine_name: str) -> bytes:
    asar = shutil.which("asar")
    if not asar:
        raise RuntimeError("asar is required on PATH")
    syms = _load_symbols()
    defs = "\n".join(
        f"{k} = ${v:04X}"
        for k, v in syms.items()
        if not k.startswith("!")
    )
    body = _extract_routine(routine_name)
    asm = f"""lorom
org $008000
macro GotoAction(action)
  LDA.b #<action> : STA.w SprAction, X
endmacro
{defs}
  RTS ; sentinel stubs at $008000
Minecart_SetDirectionNorth:
  LDA.b #North : STA.w SprMiscB, X : RTS
Minecart_SetDirectionEast:
  LDA.b #East  : STA.w SprMiscB, X : RTS
Minecart_SetDirectionSouth:
  LDA.b #South : STA.w SprMiscB, X : RTS
Minecart_SetDirectionWest:
  LDA.b #West  : STA.w SprMiscB, X : RTS
Entry:
{body}
"""
    with tempfile.TemporaryDirectory() as td:
        src = Path(td) / f"{routine_name}.asm"
        rom = Path(td) / f"{routine_name}.sfc"
        src.write_text(asm)
        rom.write_bytes(b"\x00" * 0x8000)
        res = subprocess.run([asar, "--no-title-check", str(src), str(rom)], capture_output=True, text=True)
        if res.returncode != 0:
            raise AssertionError(f"asar failed for {routine_name}:\n{res.stdout}\n{res.stderr}")
        return rom.read_bytes()


class MiniCpu:
    """Minimal M8/M16 X8 65816 runner for assembled Bank $31 helpers."""

    def __init__(self, code: bytes, syms: dict[str, int]):
        self.code = code
        self.syms = syms
        self.mem = bytearray(0x10000)
        self.a = 0
        self.x = 0
        self.y = 0
        self.c = False
        self.z = False
        self.n = False
        self.m16 = False

    def set_cart(self, slot: int, *, state: int = 9, spr_type: int = 0xA3,
                 action: int = 0, floor: int = 0, misc_g: int = 0, height: int = 0,
                 misc_b: int = 0, x: int = 0, y: int = 0) -> None:
        s = self.syms
        self.mem[s["SprState"] + slot] = state
        self.mem[s["SprType"] + slot] = spr_type
        self.mem[s["SprAction"] + slot] = action
        self.mem[s["SprFloor"] + slot] = floor
        self.mem[s["SprMiscG"] + slot] = misc_g
        self.mem[s["SprHeight"] + slot] = height
        self.mem[s["SprMiscB"] + slot] = misc_b
        self.mem[s["SprX"] + slot] = x & 0xFF
        self.mem[s["SprXH"] + slot] = (x >> 8) & 0xFF
        self.mem[s["SprY"] + slot] = y & 0xFF
        self.mem[s["SprYH"] + slot] = (y >> 8) & 0xFF

    def _nz(self, val: int, wide: bool) -> None:
        mask = 0xFFFF if wide else 0xFF
        msb = 0x8000 if wide else 0x80
        v = val & mask
        self.z = (v == 0)
        self.n = bool(v & msb)

    def _u16(self, pc: int) -> int:
        return self.code[pc] | (self.code[pc + 1] << 8)

    def run(self, start_pc: int, slot: int) -> tuple[bool, int]:
        self.x = slot & 0xFF
        self.m16 = False
        pc = start_pc
        stack: list[int] = []

        def branch(cond: bool, npc: int) -> int:
            if not cond:
                return npc + 1
            off = self.code[npc]
            return npc + 1 + (off - 256 if off >= 0x80 else off)

        for _ in range(2000):
            op = self.code[pc]
            pc += 1
            if op == 0x8A:  # TXA
                self.a = (self.a & 0xFF00) | self.x
                self._nz(self.a, False)
            elif op == 0x98:  # TYA
                self.a = (self.a & 0xFF00) | self.y
                self._nz(self.a, False)
            elif op == 0xEB:  # XBA
                lo, hi = self.a & 0xFF, (self.a >> 8) & 0xFF
                self.a = (lo << 8) | hi
                self._nz(self.a, False)
            elif op == 0x88:  # DEY
                self.y = (self.y - 1) & 0xFF
                self._nz(self.y, False)
            elif op == 0x38:  # SEC
                self.c = True
            elif op == 0x18:  # CLC
                self.c = False
            elif op == 0xC2:  # REP #imm
                if self.code[pc] & 0x20:
                    self.m16 = True
                pc += 1
            elif op == 0xE2:  # SEP #imm
                if self.code[pc] & 0x20:
                    self.m16 = False
                pc += 1
            elif op == 0xA0:  # LDY #imm
                self.y = self.code[pc]
                self._nz(self.y, False)
                pc += 1
            elif op == 0xA9:  # LDA #imm
                if self.m16:
                    self.a = self._u16(pc)
                    pc += 2
                else:
                    self.a = (self.a & 0xFF00) | self.code[pc]
                    pc += 1
                self._nz(self.a, self.m16)
            elif op == 0xA5:  # LDA dp
                dp = self.code[pc]
                pc += 1
                if self.m16:
                    self.a = self.mem[dp] | (self.mem[dp + 1] << 8)
                else:
                    self.a = (self.a & 0xFF00) | self.mem[dp]
                self._nz(self.a, self.m16)
            elif op in (0xBD, 0xB9, 0xAD):  # LDA abs[,X|,Y]
                addr = self._u16(pc)
                pc += 2
                if op == 0xBD:
                    addr += self.x
                elif op == 0xB9:
                    addr += self.y
                if self.m16:
                    self.a = self.mem[addr] | (self.mem[addr + 1] << 8)
                else:
                    self.a = (self.a & 0xFF00) | self.mem[addr]
                self._nz(self.a, self.m16)
            elif op == 0x85:  # STA dp
                dp = self.code[pc]
                pc += 1
                self.mem[dp] = self.a & 0xFF
                if self.m16:
                    self.mem[dp + 1] = (self.a >> 8) & 0xFF
            elif op in (0x8D, 0x9D):  # STA abs[,X]
                addr = self._u16(pc) + (self.x if op == 0x9D else 0)
                pc += 2
                self.mem[addr] = self.a & 0xFF
                if self.m16:
                    self.mem[addr + 1] = (self.a >> 8) & 0xFF
            elif op == 0x19:  # ORA abs, Y
                addr = self._u16(pc) + self.y
                pc += 2
                self.a = (self.a & 0xFF00) | ((self.a & 0xFF) | self.mem[addr])
                self._nz(self.a, False)
            elif op in (0xC9, 0xC5):  # CMP #imm / dp
                if op == 0xC9:
                    if self.m16:
                        rhs = self._u16(pc)
                        pc += 2
                    else:
                        rhs = self.code[pc]
                        pc += 1
                else:
                    dp = self.code[pc]
                    pc += 1
                    rhs = (self.mem[dp] | (self.mem[dp + 1] << 8)) if self.m16 else self.mem[dp]
                mask = 0xFFFF if self.m16 else 0xFF
                lhs = self.a & mask
                diff = lhs - rhs
                self.c = lhs >= rhs
                self._nz(diff, self.m16)
            elif op == 0x69:  # ADC #imm (M16)
                rhs = self._u16(pc) if self.m16 else self.code[pc]
                pc += 2 if self.m16 else 1
                mask = 0xFFFF if self.m16 else 0xFF
                total = (self.a & mask) + rhs + (1 if self.c else 0)
                self.c = total > mask
                self.a = (total & mask) if self.m16 else ((self.a & 0xFF00) | (total & 0xFF))
                self._nz(self.a, self.m16)
            elif op == 0xE5:  # SBC dp
                dp = self.code[pc]
                pc += 1
                rhs = (self.mem[dp] | (self.mem[dp + 1] << 8)) if self.m16 else self.mem[dp]
                mask = 0xFFFF if self.m16 else 0xFF
                lhs = self.a & mask
                total = lhs - rhs - (0 if self.c else 1)
                self.c = total >= 0
                self.a = (total & mask) if self.m16 else ((self.a & 0xFF00) | (total & 0xFF))
                self._nz(self.a, self.m16)
            elif op == 0xF0:
                pc = branch(self.z, pc)
            elif op == 0xD0:
                pc = branch(not self.z, pc)
            elif op == 0xB0:
                pc = branch(self.c, pc)
            elif op == 0x90:  # BCC
                pc = branch(not self.c, pc)
            elif op == 0x30:  # BMI
                pc = branch(self.n, pc)
            elif op == 0x10:
                pc = branch(not self.n, pc)
            elif op == 0x80:
                pc = branch(True, pc)
            elif op == 0x4C:  # JMP abs
                pc = self._u16(pc) - 0x8000
            elif op == 0x20:  # JSR abs
                target = self._u16(pc) - 0x8000
                stack.append(pc + 2)
                pc = target
            elif op == 0x60:  # RTS
                if not stack:
                    self.assert_x = self.x
                    return self.c, self.x
                pc = stack.pop()
            else:
                raise AssertionError(f"Unhandled opcode ${op:02X} at pc=${pc-1+0x8000:04X}")
        raise AssertionError("Guard did not return")


def _entry_offset(code: bytes) -> int:
    # Assemble places 1-byte RTS ($60) + 4x 6-byte SetDirection* stubs ($8000 + 1 + 24 = $8019).
    return 25


class TestMinecartNoStacking(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.syms = _load_symbols()
        cls.spawn_code = _assemble_guard("Minecart_HasOtherCartAtCoords")
        cls.bump_code = _assemble_guard("Minecart_CheckOtherCartCollision")
        cls.entry = _entry_offset(cls.spawn_code)

    def test_source_wiring_and_retired_tracks(self):
        asm_text = MINECART_ASM.read_text()
        self.assertIn("JSR Minecart_HasOtherCartAtCoords", asm_text)
        self.assertIn("JSR Minecart_CheckOtherCartCollision", asm_text)
        tracks_text = TRACKS_ASM.read_text()
        self.assertIn("dw $0098, $0000, $0000, $0088", tracks_text)
        self.assertIn("dw $00D9, $00D8, $0079, $0000", tracks_text)
        self.assertIn("dw $1310, $1090, $1270, $15A0", tracks_text)

    def test_spawn_dedup_kills_duplicate_and_ignores_non_conflicting(self):
        # Overlap within +-15px triggers SEC and preserves X.
        cpu = MiniCpu(self.spawn_code, self.syms)
        cpu.set_cart(2, x=0x0E40, y=0x1360)
        cpu.set_cart(5, x=0x0E48, y=0x1358)
        hit, rx = cpu.run(self.entry, slot=5)
        self.assertTrue(hit)
        self.assertEqual(rx, 5)
        self.assertFalse(cpu.m16)

        # Dormant action 7 ($88 shared stop) is ignored -> CLC.
        cpu = MiniCpu(self.spawn_code, self.syms)
        cpu.set_cart(2, x=0x1160, y=0x10D0, action=7)
        cpu.set_cart(5, x=0x1160, y=0x10D0)
        hit, _ = cpu.run(self.entry, slot=5)
        self.assertFalse(hit)

        # Separate floor is ignored -> CLC.
        cpu = MiniCpu(self.spawn_code, self.syms)
        cpu.set_cart(2, x=0x1160, y=0x10D0, floor=1)
        cpu.set_cart(5, x=0x1160, y=0x10D0, floor=0)
        hit, _ = cpu.run(self.entry, slot=5)
        self.assertFalse(hit)

        # Cart 16px away does not conflict -> CLC.
        cpu = MiniCpu(self.spawn_code, self.syms)
        cpu.set_cart(2, x=0x1160, y=0x10D0)
        cpu.set_cart(5, x=0x1170, y=0x10D0)
        hit, _ = cpu.run(self.entry, slot=5)
        self.assertFalse(hit)

    def test_moving_cart_bounces_all_four_directions_and_separates(self):
        cases = (
            # (dir_before, dx, dy, expected_dir_after, expected_action_after)
            (0, 0, -12, 2, 4),   # North -> South (action 4)
            (1, 12, 0, 3, 5),    # East -> West (action 5)
            (2, 0, 12, 0, 2),    # South -> North (action 2)
            (3, -12, 0, 1, 3),   # West -> East (action 3)
        )
        for d_in, dx, dy, d_out, act_out in cases:
            with self.subTest(direction=d_in):
                cpu = MiniCpu(self.bump_code, self.syms)
                bx, by = 0x1000, 0x1200
                cpu.set_cart(1, x=bx + dx, y=by + dy, action=0)
                cpu.set_cart(4, x=bx, y=by, action=d_in + 2, misc_b=d_in)
                hit, rx = cpu.run(self.entry, slot=4)
                self.assertTrue(hit)
                self.assertEqual(rx, 4)
                self.assertEqual(cpu.mem[self.syms["SprMiscB"] + 4], d_out)
                self.assertEqual(cpu.mem[self.syms["SprAction"] + 4], act_out)
                self.assertEqual(cpu.mem[0x012E], 0x0A)
                self.assertFalse(cpu.m16)

                # Next frame: moving away along reversed vector must not re-trigger.
                cpu.mem[0x012E] = 0
                hit2, _ = cpu.run(self.entry, slot=4)
                self.assertFalse(hit2)
                self.assertEqual(cpu.mem[0x012E], 0)

        # Dormant action 7 in path is ignored (preserves Goron88 T10 return).
        cpu = MiniCpu(self.bump_code, self.syms)
        cpu.set_cart(3, x=0x1160, y=0x10D0, action=7)
        cpu.set_cart(6, x=0x116C, y=0x10D0, action=5, misc_b=3)
        hit, _ = cpu.run(self.entry, slot=6)
        self.assertFalse(hit)


if __name__ == "__main__":
    unittest.main()

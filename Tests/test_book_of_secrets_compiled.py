#!/usr/bin/env python3
"""Compiled 65816 CPU unit tests for Oracle of Secrets MQ-06 Option C:
  (i)   $1B castle bridge triggers ONLY in moat-approach / $02ED plaque range
        and restores reading pose ($037A = #$20) + sets $04C6 = #$02.
  (ii)  CheckForBook (Sprites/Objects/pedestal.asm) accepts Book ($0E) on both
        Y and X bindings, rejects Somaria ($0F), preserves AreaIndex==#$30 RTL
        ABI, and dispatches extensible plaques ($1E/$36/$4B/$1B/$91/$B0/$A6).
  (iii) Indoor Field Secret Scroll lookup matches ScrollsFound ($7EF3BF) for
        D1-D8 and renders each dungeon's translated scroll message ID cleanly.
  (iv)  Away-from-plaque / uncollected-scroll fallback emits soft SFX3.$20
        ($012F = #$20) without corrupting $04C6.
  (v)   Sprites/NPCs/mermaid.asm wires !Scroll_D8_SkyTower ($80) into
        LibrarianHandler's .scroll_bits/.scroll_messages table ($023D) and
        requires $FF for Librarian_CheckForAllMaps while keeping D1-D7 intact.
"""
from __future__ import annotations

import ctypes as C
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

from _lakesnes_cache import find_lakesnes as _cache_find_lakesnes, load_lakesnes_lib  # noqa: E402
from d4_compiled_fight_check import Cpu  # noqa: E402


def find_lakesnes() -> Path:
    path = _cache_find_lakesnes(root=ROOT, required=True)
    assert path is not None
    return path


def lorom_pc(addr: int) -> int:
    return (((addr >> 16) & 0x7F) << 15) | (addr & 0x7FFF)


def extract_table(path: Path, start_label: str, end_marker: str) -> str:
    txt = path.read_text(encoding="utf-8")
    i = txt.index(start_label + ":")
    j = txt.index(end_marker, i)
    return txt[i:j]


# Exact vanilla hook bytes asserted by Items/item_bindings_dispatch.asm + pedestals
VANILLA_BYTES = {
    0x07B07B: bytes([0xA5, 0xF4, 0x29, 0x40]),  # CheckYButtonPress: LDA $F4 : AND #$40
    0x0288F9: bytes([0xA5, 0xF6, 0x29, 0x40]),  # Dungeon X map read
    0x02A55A: bytes([0xA5, 0xF6, 0x29, 0x40]),  # Overworld X map read
    0x08DCBE: bytes([0x24, 0xF4, 0x50, 0x0B]),  # Ancilla31_CaneOfByrna
    0x008781: bytes.fromhex(                    # JumpTableLocal
        "84037A8400C23029FF000AA8688501C8B7008500E230A403DC0000"
    ),
    0x07A493: bytes([0x60]),                    # LinkItem_Book RTS exit
    0x1EE058: bytes.fromhex("AD7A0329DF8D7A03"),  # LDA $037A : AND #$DF : STA $037A
    0x1EE05F: bytes.fromhex("A58AC930F03AA52F"),  # LDA $8A : CMP #$30 : BEQ $1EE09F : LDA $2F
    0x1EE09F: bytes.fromhex("A9A560"),          # Mountain plaque marker (LDA #$A5 : RTS)
}

SCROLL_CASE_EXPECTATIONS = [
    # (dungeon_name, $040C, ScrollsFound bit, expected_msg_id)
    ("D1 Mushroom Grotto", 0x0C, 0x01, 0x0199),
    ("D2 Tail Palace",     0x0A, 0x02, 0x019A),
    ("D3 Kalyxo Castle",   0x10, 0x04, 0x019B),
    ("D4 Zora Temple",     0x16, 0x08, 0x019C),
    ("D5 Glacia Estate",   0x12, 0x10, 0x019D),
    ("D6 Goron Mines",     0x0E, 0x20, 0x019E),
    ("D7 Dragon Ship",     0x18, 0x40, 0x019F),
    ("D8 Sky Tower",       0x04, 0x80, 0x02A2),
]


def _assemble_harness(folder: Path) -> tuple[bytes, dict[str, int]]:
    folder.mkdir(parents=True, exist_ok=True)
    rom = bytearray(b"\xFF" * (0x60 * 0x8000))
    for addr, raw in VANILLA_BYTES.items():
        pc = lorom_pc(addr)
        rom[pc : pc + len(raw)] = raw

    img_path = folder / "book_harness.sfc"
    img_path.write_bytes(rom)
    sym_path = folder / "book_harness.sym"
    asm_path = folder / "book_harness.asm"

    select_path = ROOT / "Menu" / "menu_select_item.asm"
    menu_item_index = extract_table(select_path, "Menu_ItemIndex", "Menu_ItemIndex_End:") + "Menu_ItemIndex_End:\n"
    menu_addr_long = extract_table(select_path, "Menu_AddressLong", "GotoNextItem_Local:")

    mermaid_src = (ROOT / "Sprites" / "NPCs" / "mermaid.asm").read_text(encoding="utf-8")
    lib_chunk = mermaid_src[
        mermaid_src.index("  !LibrarianMsg_TeachSongOfSecrets") : mermaid_src.index("Sprite_Mermaid_Draw:")
    ]
    lib_chunk = lib_chunk.replace("    }\r\n  }\r\n}\r\n\r\nLibrarian_CheckForAllMaps:", "    }\r\n  }\r\n\r\nLibrarian_CheckForAllMaps:")
    lib_chunk = lib_chunk.replace("    }\n  }\n}\n\nLibrarian_CheckForAllMaps:", "    }\n  }\n\nLibrarian_CheckForAllMaps:")

    asm_src = f"""lorom
incsrc "Util/macros.asm"
incsrc "Config/module_flags.asm"
incsrc "Config/feature_flags.asm"
!DISABLE_ITEMS = 0
!DISABLE_SPRITES = 0
!DISABLE_MASKS = 0
!ENABLE_GOLDSTAR_CELL = 1
!ENABLE_HORSE_FORM = 0
!LOG_ITEMS = 0
!LOG_SPRITES = 0
!OCARINA_SONGS_ENGINE_INCLUDED = 1
!CurrentMask = $02B2

incsrc "Core/structs.asm"
incsrc "Core/ram.asm"
namespace Oracle
{{
incsrc "Core/sram.asm"
incsrc "Core/symbols.asm"
incsrc "Core/sprite_macros.asm"
incsrc "Sprites/sprite_registry_ids.asm"

; Menu tables required by ItemBindings_RestoreY in item_bindings_dispatch.asm
org $2D8000
{menu_item_index}
{menu_addr_long}

; Dual-item bindings (real adapter + Minish filter + dispatcher)
org $548800
Slingshot_IsActiveLong:
  CLC
  RTL
incsrc "Items/item_bindings_adapter.asm"
incsrc "Items/minish_item_size.asm"
incsrc "Items/item_bindings_dispatch.asm"

; Book of Secrets in Bank $2B (preserves pushpc/pullpc pairing)
org $2B8800
pushpc
incsrc "Items/book_of_secrets.asm"
pullpc
Book_Bank2B_After:

; Pedestal plaque & Librarian handler in Bank $30
org $308000
incsrc "Sprites/Objects/pedestal.asm"
Pedestal_Bank30_After:

Sprite_Librarian_Wrapper:
{{
  JMP LibrarianHandler
{lib_chunk}

Librarian_CanTeachSongOfSecrets_Long:
  CLC
  RTL
Librarian_FinishSongOfSecrets_Long:
  RTL
}}
"""
    asm_path.write_text(asm_src, encoding="utf-8")

    res = subprocess.run(
        [
            "asar",
            "--no-title-check",
            "--fix-checksum=off",
            f"-I{ROOT}",
            "--symbols=wla",
            f"--symbols-path={sym_path}",
            str(asm_path),
            str(img_path),
        ],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
    )
    assert res.returncode == 0, f"Asar assembly failed:\n{res.stdout}\n{res.stderr}"

    labels = {
        m[3]: (int(m[1], 16) << 16) | int(m[2], 16)
        for m in re.finditer(
            r"(?m)^([\da-fA-F]{2}):([\da-fA-F]{4}) (\S+)$",
            sym_path.read_text(encoding="utf-8"),
        )
    }
    return img_path.read_bytes(), labels


class BookCpuFixture:
    """Self-contained LakeSnes 65816 runner with stubbable vanilla routines."""

    def __init__(self, lib: C.CDLL, rom: bytes, labels: dict[str, int]):
        self.lib = lib
        self.rom = rom
        self.labels = labels
        self.ram = bytearray(0x20000)
        self.stubs: dict[int, tuple[str, object | None, bool]] = {}
        self.msgs: list[int] = []
        self.solicited_msgs: list[int] = []
        self._r_cb = C.CFUNCTYPE(C.c_uint8, C.c_void_p, C.c_uint32)(self._read)
        self._w_cb = C.CFUNCTYPE(None, C.c_void_p, C.c_uint32, C.c_uint8)(self._write)
        self._i_cb = C.CFUNCTYPE(None, C.c_void_p, C.c_bool)(lambda _, __: None)
        self.p = lib.cpu_init(None, self._r_cb, self._w_cb, self._i_cb)
        self.cpu = self.p.contents
        self._install_default_stubs()

    def _install_default_stubs(self) -> None:
        def on_uncond_msg(fx: BookCpuFixture):
            msg_id = ((fx.cpu.y & 0xFF) << 8) | (fx.cpu.a & 0xFF)
            fx.msgs.append(msg_id)
            fx.put(0x1CF0, fx.cpu.a & 0xFF)
            fx.put(0x1CF1, fx.cpu.y & 0xFF)
            fx.put(0x10, 0x0E)

        def on_solicited_msg(fx: BookCpuFixture):
            msg_id = ((fx.cpu.y & 0xFF) << 8) | (fx.cpu.a & 0xFF)
            fx.solicited_msgs.append(msg_id)
            fx.put(0x1CF0, fx.cpu.a & 0xFF)
            fx.put(0x1CF1, fx.cpu.y & 0xFF)
            fx.cpu.c = bool(fx.get(0x02FF) & 0x01)

        def on_damage_check(fx: BookCpuFixture):
            fx.cpu.c = bool(fx.get(0x02FE) & 0x01)

        self.stubs[0x05E219] = ("Sprite_ShowMessageUnconditional", on_uncond_msg, False)
        self.stubs[0x05E1A7] = ("Sprite_ShowSolicitedMessageIfPlayerFacing", on_solicited_msg, False)
        self.stubs[0x06F121] = ("Sprite_CheckDamageToPlayer", on_damage_check, False)
        self.stubs[0x1EF4F3] = ("Sprite_PlayerCantPassThrough", None, False)

    def sym(self, name: str) -> int:
        for cand in (f"Oracle_{name}", name):
            if cand in self.labels:
                return self.labels[cand]
        raise KeyError(name)

    def reset(self, db: int = 0x00) -> None:
        self.ram[:] = b"\x00" * len(self.ram)
        self.msgs.clear()
        self.solicited_msgs.clear()
        for f in ("c", "z", "v", "n", "i", "d", "e", "waiting", "stopped",
                  "irqWanted", "nmiWanted", "intWanted", "resetWanted"):
            setattr(self.cpu, f, False)
        self.cpu.mf = True
        self.cpu.xf = True
        self.cpu.dp = 0
        self.cpu.db = db
        self.cpu.a = 0
        self.cpu.x = 0
        self.cpu.y = 0
        self.cpu.sp = 0x01FF

    def get(self, addr: int) -> int:
        bank, lo = (addr >> 16) & 0xFF, addr & 0xFFFF
        if bank in (0x7E, 0x7F):
            return self.ram[addr - 0x7E0000]
        if (bank & 0x7F) < 0x40 and lo < 0x2000:
            return self.ram[lo]
        raise ValueError(f"Non-WRAM read ${addr:06X}")

    def word16(self, addr: int) -> int:
        return self.get(addr) | (self.get(addr + 1) << 8)

    def put(self, addr: int, val: int) -> None:
        bank, lo = (addr >> 16) & 0xFF, addr & 0xFFFF
        if bank in (0x7E, 0x7F):
            self.ram[addr - 0x7E0000] = val & 0xFF
        elif (bank & 0x7F) < 0x40 and lo < 0x2000:
            self.ram[lo] = val & 0xFF
        else:
            raise ValueError(f"Non-WRAM write ${addr:06X}")

    def put16(self, addr: int, val: int) -> None:
        self.put(addr, val & 0xFF)
        self.put(addr + 1, (val >> 8) & 0xFF)

    def _read(self, _, addr: int) -> int:
        if addr in self.stubs:
            _, handler, is_rts = self.stubs[addr]
            if self.cpu.k == ((addr >> 16) & 0xFF) and self.cpu.pc == ((addr + 1) & 0xFFFF):
                if handler is not None:
                    handler(self)
            return 0x60 if is_rts else 0x6B
        bank, lo = (addr >> 16) & 0xFF, addr & 0xFFFF
        if bank in (0x7E, 0x7F):
            return self.ram[addr - 0x7E0000]
        if (bank & 0x7F) < 0x40 and lo < 0x2000:
            return self.ram[lo]
        if lo >= 0x8000:
            pc = lorom_pc(addr)
            if 0 <= pc < len(self.rom):
                return self.rom[pc]
        return 0

    def _write(self, _, addr: int, val: int) -> None:
        bank, lo = (addr >> 16) & 0xFF, addr & 0xFFFF
        if bank in (0x7E, 0x7F):
            self.ram[addr - 0x7E0000] = val & 0xFF
        elif (bank & 0x7F) < 0x40 and lo < 0x2000:
            self.ram[lo] = val & 0xFF

    def run_jsl(self, target: int | str, db: int = 0x00, a: int = 0, x: int = 0, y: int = 0, limit: int = 2000) -> int:
        addr = self.sym(target) if isinstance(target, str) else target
        c = self.cpu
        c.mf = True
        c.xf = True
        c.db = db
        c.dp = 0
        c.a = a & 0xFF
        c.x = x & 0xFF
        c.y = y & 0xFF
        ret = 0x00FFFE
        sp = c.sp
        self.ram[sp] = 0x00
        self.ram[sp - 1] = 0xFF
        self.ram[sp - 2] = 0xFE
        c.sp = sp - 3
        c.k = addr >> 16
        c.pc = addr & 0xFFFF
        for _ in range(limit):
            if ((c.k << 16) | c.pc) == (ret + 1):
                self.assert_widths_m8_x8()
                return c.a & 0xFF
            self.lib.cpu_runOpcode(self.p)
        raise AssertionError(f"JSL {target} timed out at ${(c.k << 16) | c.pc:06X}")

    def run_jsr_until(self, entry: int, stop_addr: int, db: int = 0x07, a: int = 0, x: int = 0, limit: int = 2000) -> int:
        c = self.cpu
        c.mf = True
        c.xf = True
        c.db = db
        c.dp = 0
        c.a = a & 0xFF
        c.x = x & 0xFF
        sp = c.sp
        c.k = entry >> 16
        c.pc = entry & 0xFFFF
        for _ in range(limit):
            cur = (c.k << 16) | c.pc
            if cur == stop_addr:
                if c.sp != sp or not c.mf or not c.xf:
                    raise AssertionError(f"Entry ${entry:06X} left SP={c.sp:#x} M={c.mf} X={c.xf}")
                return c.a & 0xFF
            self.lib.cpu_runOpcode(self.p)
        raise AssertionError(f"Entry ${entry:06X} did not reach ${stop_addr:06X} (at ${(c.k << 16) | c.pc:06X})")

    def run_jsr(self, target: int | str, db: int = 0x30, a: int = 0, x: int = 0, limit: int = 2000) -> int:
        addr = self.sym(target) if isinstance(target, str) else target
        c = self.cpu
        c.mf = True
        c.xf = True
        c.db = db
        c.dp = 0
        c.a = a & 0xFF
        c.x = x & 0xFF
        ret_lo = 0xFFF0
        sp = c.sp
        self.ram[sp] = (ret_lo >> 8) & 0xFF
        self.ram[sp - 1] = ret_lo & 0xFF
        c.sp = sp - 2
        c.k = addr >> 16
        c.pc = addr & 0xFFFF
        for _ in range(limit):
            if c.k == (addr >> 16) and c.pc == ((ret_lo + 1) & 0xFFFF):
                return c.a & 0xFF
            self.lib.cpu_runOpcode(self.p)
        raise AssertionError(f"JSR {target} timed out at ${(c.k << 16) | c.pc:06X}")

    def assert_widths_m8_x8(self) -> None:
        if not self.cpu.mf or not self.cpu.xf:
            raise AssertionError(f"Expected 8-bit M/X on exit, got M={self.cpu.mf} X={self.cpu.xf}")

    def close(self) -> None:
        if self.p:
            self.lib.cpu_free(self.p)
            self.p = None


class BookOfSecretsOptionCTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.lib = load_lakesnes_lib(find_lakesnes())
        cls._tmp = tempfile.TemporaryDirectory(prefix="oos-book-option-c-")
        cls.rom, cls.labels = _assemble_harness(Path(cls._tmp.name))

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()

    def make_fx(self, db: int = 0x00) -> BookCpuFixture:
        fx = BookCpuFixture(self.lib, self.rom, self.labels)
        fx.reset(db=db)
        self.addCleanup(fx.close)
        return fx

    def _run_book(self, fx: BookCpuFixture) -> None:
        entry = fx.sym("LinkItem_BookOfSecrets")
        fx.run_jsr_until(entry, 0x07A493, db=0x07)

    # -------------------------------------------------------------------------
    # Bank $2B & hook structure
    # -------------------------------------------------------------------------
    def test_bank2b_pairing_and_no_legacy_l_toggle(self) -> None:
        self.assertEqual(self.labels["Oracle_LinkItem_BookOfSecrets"] >> 16, 0x2B)
        self.assertEqual(self.labels["Oracle_Book_Bank2B_After"] >> 16, 0x2B)
        self.assertGreater(
            self.labels["Oracle_Book_Bank2B_After"],
            self.labels["Oracle_LinkItem_BookOfSecrets"],
        )
        book_src = (ROOT / "Items" / "book_of_secrets.asm").read_text(encoding="utf-8")
        self.assertNotIn("Dungeon_RevealSecrets", book_src)

    # -------------------------------------------------------------------------
    # (i) $1B Castle Bridge strictly anchored to moat approach or $02ED
    # -------------------------------------------------------------------------
    def test_castle_bridge_triggers_only_in_moat_approach_or_plaque(self) -> None:
        # Inclusive corners and center inside [$06C8, $0728] x [$06B8, $0718] trigger
        for x, y in [(0x06F0, 0x06E0), (0x06C8, 0x06B8), (0x0728, 0x0718)]:
            with self.subTest(in_box=(hex(x), hex(y))):
                fx = self.make_fx()
                fx.put(0x1B, 0x00)
                fx.put(0x8A, 0x1B)
                fx.put(0x04C6, 0x00)
                fx.put(0xB0, 0x03)
                fx.put(0xC8, 0x09)
                fx.put16(0x22, x)
                fx.put16(0x20, y)
                fx.put16(0x0618, 0x0710)
                self._run_book(fx)
                self.assertEqual(fx.get(0x04C6), 0x02)
                self.assertEqual(fx.get(0x037A), 0x20)
                self.assertEqual(fx.get(0xB0), 0x00)
                self.assertEqual(fx.get(0xC8), 0x00)
                self.assertEqual(fx.word16(0x0632), 0x0710)

        # Just outside box & southern courtyard on OW $1B must NOT trigger bridge
        for x, y in [(0x06C7, 0x06E0), (0x0729, 0x06E0), (0x06F0, 0x06B7), (0x06F0, 0x0719), (0x06F0, 0x07A0)]:
            with self.subTest(out_of_box=(hex(x), hex(y))):
                fx = self.make_fx()
                fx.put(0x1B, 0x00)
                fx.put(0x8A, 0x1B)
                fx.put(0x04C6, 0x00)
                fx.put16(0x22, x)
                fx.put16(0x20, y)
                self._run_book(fx)
                self.assertEqual(fx.get(0x04C6), 0x00)
                self.assertEqual(fx.get(0x037A), 0x00)
                self.assertEqual(fx.get(0x012F), 0x20)

        # $02ED (PLAQUED) triggers $1B bridge even outside coord box
        fx_p = self.make_fx()
        fx_p.put(0x8A, 0x1B)
        fx_p.put(0x02ED, 0x01)
        fx_p.put16(0x22, 0x0610)
        fx_p.put16(0x20, 0x07D0)
        fx_p.put16(0x0618, 0x0690)
        self._run_book(fx_p)
        self.assertEqual(fx_p.get(0x04C6), 0x02)
        self.assertEqual(fx_p.get(0x037A), 0x20)
        self.assertEqual(fx_p.word16(0x0632), 0x0690)

        # Already opened castle overlay ($7EF29B & $20) does not replay
        fx_open = self.make_fx()
        fx_open.put(0x8A, 0x1B)
        fx_open.put16(0x22, 0x06F0)
        fx_open.put16(0x20, 0x06E0)
        fx_open.put(0x7EF280 + 0x1B, 0x20)
        self._run_book(fx_open)
        self.assertEqual(fx_open.get(0x04C6), 0x00)
        self.assertEqual(fx_open.get(0x012F), 0x20)

    # -------------------------------------------------------------------------
    # (ii) CheckForBook: Y & X Book ($0E), rejects Somaria ($0F), plaques & ABI
    # -------------------------------------------------------------------------
    def test_check_for_book_accepts_y_and_x_book_and_rejects_somaria(self) -> None:
        # 1. Y-bound Book ($0E) + Y press on Goron Desert ($36)
        fx_y = self.make_fx(db=0x1E)
        fx_y.put(0x2F, 0x00)
        fx_y.put(0x02FE, 0x01)
        fx_y.put(0x8A, 0x36)
        fx_y.put(0x0202, 0x0E)
        fx_y.put(0x7EF34E, 0x01)
        fx_y.put(0xF4, 0x40)
        fx_y.put(0x0300, 0x05)
        fx_y.put(0x012E, 0x11)
        fx_y.run_jsl("CheckForBook", db=0x1E, x=0x04)
        self.assertFalse(fx_y.cpu.z, "Area $36 must return Z=0 for $1EE063 BEQ $30")
        self.assertEqual(fx_y.cpu.x & 0xFF, 0x04, "Sprite slot X must be preserved")
        self.assertEqual(fx_y.get(0x037A), 0x20)
        self.assertEqual(fx_y.get(0x0300), 0x00)
        self.assertEqual(fx_y.get(0x012E), 0x00)
        self.assertEqual(fx_y.get(0x02ED), 0x01)
        self.assertEqual(fx_y.msgs, [0x029C])

        # 2. X-bound Book ($0E) via active ItemBindings_Route latch (Y holds Somaria $0F!)
        fx_x_latch = self.make_fx(db=0x1E)
        fx_x_latch.put(0x2F, 0x00)
        fx_x_latch.put(0x02FE, 0x01)
        fx_x_latch.put(0x8A, 0x4B)
        fx_x_latch.put(0x0202, 0x0F)     # Somaria on Y
        fx_x_latch.put(0x7EF350, 0x01)   # Owns Somaria
        fx_x_latch.put(0x7EF34E, 0x01)   # Owns Book
        fx_x_latch.put(0x7EF3B9, 0x01)   # ItemBindingSavedVersion
        fx_x_latch.put(0x7EF3BA, 0x0F)
        fx_x_latch.put(0x7EF3BB, 0x0E)   # SavedX = Book
        fx_x_latch.put(0xF6, 0x40)       # Pressing X
        action = fx_x_latch.run_jsl("ItemBindings_Route", db=0x00)
        self.assertTrue(fx_x_latch.cpu.c)
        self.assertEqual(action, 0x0C)
        fx_x_latch.put(0x0303, action)
        fx_x_latch.run_jsl("CheckForBook", db=0x1E, x=0x03)
        self.assertEqual(fx_x_latch.cpu.x & 0xFF, 0x03)
        self.assertEqual(fx_x_latch.get(0x037A), 0x20)
        self.assertEqual(fx_x_latch.get(0x02ED), 0x01)
        self.assertEqual(fx_x_latch.msgs, [0x029D])

        # 3. X-bound Book ($0E) even when ItemBindingButton latch is idle
        fx_x_idle = self.make_fx(db=0x1E)
        fx_x_idle.put(0x2F, 0x00)
        fx_x_idle.put(0x02FE, 0x01)
        fx_x_idle.put(0x8A, 0x91)        # Shrine of Wisdom
        fx_x_idle.put(0x0202, 0x01)      # Bow on Y
        fx_x_idle.put(0x7EF34E, 0x01)
        fx_x_idle.put(0x7EF3B9, 0x01)
        fx_x_idle.put(0x7EF3BB, 0x0E)    # SavedX = Book
        fx_x_idle.put(0xF6, 0x40)        # Pressing X
        fx_x_idle.run_jsl("CheckForBook", db=0x1E, x=0x02)
        self.assertEqual(fx_x_idle.get(0x037A), 0x20)
        self.assertEqual(fx_x_idle.msgs, [0x029E])

        # 4. Somaria ($0F) on Y + Y/X/A press MUST be rejected (no Book pose, no translated msg)
        for btn_addr, btn_val, expected_msgs in [
            (0xF4, 0x40, []),            # Y press with Somaria -> rejected
            (0xF6, 0x40, []),            # X press without Book on X -> rejected
            (0xF6, 0x80, [0x00B6]),      # A press without Book -> undeciphered Hylian only
        ]:
            with self.subTest(somaria=(hex(btn_addr), hex(btn_val))):
                fx_s = self.make_fx(db=0x1E)
                fx_s.put(0x2F, 0x00)
                fx_s.put(0x02FE, 0x01)
                fx_s.put(0x8A, 0x36)
                fx_s.put(0x0202, 0x0F)   # Somaria!
                fx_s.put(btn_addr, btn_val)
                fx_s.run_jsl("CheckForBook", db=0x1E)
                self.assertEqual(fx_s.get(0x037A), 0x00, "Somaria $0F must never set Book pose")
                self.assertEqual(fx_s.msgs, expected_msgs)

        # 5. Conflicting active X latch owning Somaria ($0F) rejects even if SavedX=$0E
        fx_sx = self.make_fx(db=0x1E)
        fx_sx.put(0x2F, 0x00)
        fx_sx.put(0x02FE, 0x01)
        fx_sx.put(0x8A, 0x4B)
        fx_sx.put(0x7EF34E, 0x01)
        fx_sx.put(0x7EF3B9, 0x01)
        fx_sx.put(0x7EF3BB, 0x0E)
        fx_sx.put(0x7E02B6, 0x02)        # X active
        fx_sx.put(0x7E02B4, 0x0F)        # Logical = Somaria
        fx_sx.put(0x7E02B5, 0x12)        # Action = Somaria
        fx_sx.put(0x0303, 0x12)
        fx_sx.put(0xF6, 0x40)
        fx_sx.run_jsl("CheckForBook", db=0x1E)
        self.assertEqual(fx_sx.get(0x037A), 0x00)
        self.assertEqual(fx_sx.msgs, [])

    def test_pedestal_plaques_shrines_zora_castle_and_area30_abi(self) -> None:
        # Shrines ($91, $B0, $A6) & Zora ($1E) Book dispatch
        for area, expected_msg in [
            (0x91, 0x029E),
            (0xB0, 0x029F),
            (0xA6, 0x02A0),
            (0x1E, 0x02A1),
        ]:
            with self.subTest(area=hex(area)):
                fx = self.make_fx(db=0x1E)
                fx.put(0x2F, 0x00)
                fx.put(0x02FE, 0x01)
                fx.put(0x8A, area)
                fx.put(0x0202, 0x0E)
                fx.put(0xF4, 0x40)
                fx.run_jsl("CheckForBook", db=0x1E)
                self.assertEqual(fx.get(0x037A), 0x20)
                self.assertEqual(fx.get(0x02ED), 0x01)
                self.assertEqual(fx.msgs, [expected_msg])

        # Zora Temple ($1E) SongFlag == 3 waterfall opening preserved without blocking msg
        fx_z = self.make_fx(db=0x1E)
        fx_z.put(0x2F, 0x00)
        fx_z.put(0x02FE, 0x01)
        fx_z.put(0x8A, 0x1E)
        fx_z.put(0xFE, 0x03)            # SongFlag = 3
        fx_z.run_jsl("CheckForBook", db=0x1E)
        self.assertEqual(fx_z.get(0x04C6), 0x01)
        self.assertEqual(fx_z.get(0xFE), 0x00)
        self.assertEqual(fx_z.msgs, [])

        # Kalyxo Castle moat ($1B) PedestalPlaque starts overlay + reads seal
        fx_c = self.make_fx(db=0x1E)
        fx_c.put(0x2F, 0x00)
        fx_c.put(0x02FE, 0x01)
        fx_c.put(0x8A, 0x1B)
        fx_c.put(0x0202, 0x0E)
        fx_c.put(0xF4, 0x40)
        fx_c.put16(0x0618, 0x06D0)
        fx_c.run_jsl("CheckForBook", db=0x1E)
        self.assertEqual(fx_c.get(0x04C6), 0x02)
        self.assertEqual(fx_c.get(0x02ED), 0x01)
        self.assertEqual(fx_c.word16(0x0632), 0x06D0)
        self.assertEqual(fx_c.msgs, [0x029B])

        # Full Sprite_B3 ($1EE05F): AreaIndex==#$30 branches to Mountain plaque ($1EE09F)
        fx_30 = self.make_fx(db=0x1E)
        fx_30.put(0x8A, 0x30)
        a_out = fx_30.run_jsr(0x1EE05F, db=0x1E)
        self.assertEqual(a_out, 0xA5)

        # AreaIndex != #$30 exits at $1EE065 RTS without running vanilla Somaria/msg clobber
        fx_36 = self.make_fx(db=0x1E)
        fx_36.put(0x2F, 0x00)
        fx_36.put(0x02FE, 0x01)
        fx_36.put(0x8A, 0x36)
        fx_36.put(0x0202, 0x0F)          # Somaria $0F must stay ignored after RTL too!
        fx_36.put(0xF6, 0x80)            # A press -> $00B6 only, no vanilla overwrite
        fx_36.run_jsr(0x1EE05F, db=0x1E)
        self.assertEqual(fx_36.get(0x037A), 0x00)
        self.assertEqual(fx_36.msgs, [0x00B6])

    # -------------------------------------------------------------------------
    # (iii) Indoor Field Secret Scroll dispatch (D1-D8 against ScrollsFound)
    # -------------------------------------------------------------------------
    def test_indoor_field_secret_scroll_d1_through_d8(self) -> None:
        for name, dungeon_id, scroll_bit, expected_msg in SCROLL_CASE_EXPECTATIONS:
            with self.subTest(dungeon=name, scroll_found=True):
                fx = self.make_fx()
                fx.put(0x1B, 0x01)             # Indoors
                fx.put(0x040C, dungeon_id)
                fx.put(0x7EF3BF, scroll_bit)   # ScrollsFound
                self._run_book(fx)
                self.assertEqual(fx.get(0x037A), 0x20)
                self.assertEqual(fx.msgs, [expected_msg])
                self.assertEqual(fx.word16(0x1CF0), expected_msg)
                self.assertEqual(fx.get(0x04C6), 0x00)
                self.assertEqual(fx.get(0x7EF398), 0x00, "Field read must not clobber Librarian Scrolls ($7EF398)")

            with self.subTest(dungeon=name, scroll_found=False):
                fx_miss = self.make_fx()
                fx_miss.put(0x1B, 0x01)
                fx_miss.put(0x040C, dungeon_id)
                fx_miss.put(0x7EF3BF, 0xFF ^ scroll_bit)  # All other scrolls found, not this one
                self._run_book(fx_miss)
                self.assertEqual(fx_miss.get(0x037A), 0x00)
                self.assertEqual(fx_miss.msgs, [])
                self.assertEqual(fx_miss.get(0x012F), 0x20)

        # Non-dungeon indoor ID (cave/house $00, mini-dungeon $20) falls back to soft SFX
        for non_dungeon in (0x00, 0x20):
            with self.subTest(non_dungeon=hex(non_dungeon)):
                fx_cave = self.make_fx()
                fx_cave.put(0x1B, 0x01)
                fx_cave.put(0x040C, non_dungeon)
                fx_cave.put(0x7EF3BF, 0xFF)
                self._run_book(fx_cave)
                self.assertEqual(fx_cave.msgs, [])
                self.assertEqual(fx_cave.get(0x012F), 0x20)

    # -------------------------------------------------------------------------
    # (iv) Away-from-plaque fallback SFX without corrupting $04C6
    # -------------------------------------------------------------------------
    def test_away_from_plaque_fallback_sfx_preserves_overlay(self) -> None:
        for area, overlay_init in [(0x00, 0x00), (0x23, 0x05), (0x1B, 0x00)]:
            with self.subTest(area=hex(area), overlay_init=overlay_init):
                fx = self.make_fx()
                fx.put(0x1B, 0x00)
                fx.put(0x8A, area)
                fx.put(0x04C6, overlay_init)
                fx.put16(0x22, 0x0100)
                fx.put16(0x20, 0x0100)
                self._run_book(fx)
                self.assertEqual(fx.get(0x04C6), overlay_init)
                self.assertEqual(fx.get(0x012F), 0x20)
                self.assertEqual(fx.get(0x037A), 0x00)
                self.assertEqual(fx.msgs, [])

    # -------------------------------------------------------------------------
    # (v) Librarian D8 ($80) scroll translation in Sprites/NPCs/mermaid.asm
    # -------------------------------------------------------------------------
    def test_mermaid_librarian_wires_d8_scroll_80(self) -> None:
        mermaid_src = (ROOT / "Sprites" / "NPCs" / "mermaid.asm").read_text(encoding="utf-8")
        self.assertIn("!Scroll_D8_SkyTower", mermaid_src)
        self.assertIn("dw !LibrarianMsg_ScrollD8", mermaid_src)
        self.assertIn("CMP.b #$FF : BEQ .all_scrolls", mermaid_src)
        for msg in ("$0199", "$019A", "$019B", "$019C", "$019D", "$019E", "$019F"):
            self.assertIn(f"dw {msg}", mermaid_src)

        # With Scrolls=$7F (D1-D7 done) and ScrollsFound=$FF (D8 just found!),
        # Librarian must still offer and translate D8 -> $023D!
        fx = self.make_fx(db=0x30)
        fx.put(0x7EF398, 0x7F)           # Scrolls: D1-D7 already translated
        fx.put(0x7EF3BF, 0xFF)           # ScrollsFound: D8 ($80) now found
        fx.put(0x02FF, 0x01)             # Solicited msg confirms talk

        # Step 0: LibrarianIdle -> offers translation ($01A0), advances to action 1
        fx.run_jsr("Sprite_Librarian_Wrapper", db=0x30, x=0)
        self.assertEqual(fx.solicited_msgs, [0x01A0])
        self.assertEqual(fx.get(0x0D80), 1)

        # Step 1: Librarian_CheckResponse ($1CE8=0 -> translate -> action 2)
        fx.put(0x1CE8, 0x00)
        fx.run_jsr("Sprite_Librarian_Wrapper", db=0x30, x=0)
        self.assertEqual(fx.get(0x0D80), 2)

        # Step 2: Librarian_OfferTranslation -> matches bit $80 (index 7), updates Scrolls=$FF
        fx.run_jsr("Sprite_Librarian_Wrapper", db=0x30, x=0)
        self.assertEqual(fx.get(0x7EF398), 0xFF)
        self.assertEqual(fx.get(0x0ED0), 7)   # SprMiscG ($0ED0) = index 7 (D8)
        self.assertEqual(fx.get(0x0D80), 3)

        # Step 3: Librarian_TranslateScroll -> shows $02A2 (A=$A2, Y=$02 -> NOT clobbered to $01!)
        fx.msgs.clear()
        fx.run_jsr("Sprite_Librarian_Wrapper", db=0x30, x=0)
        self.assertEqual(fx.msgs, [0x02A2])
        self.assertEqual(fx.word16(0x1CF0), 0x02A2)

        # Finish translation -> returns to idle (0)
        fx.run_jsr("Sprite_Librarian_Wrapper", db=0x30, x=0)
        self.assertEqual(fx.get(0x0D80), 0)

        # Next talk with Scrolls=$FF now sees CheckForAllMaps -> $01A3
        fx.solicited_msgs.clear()
        fx.run_jsr("Sprite_Librarian_Wrapper", db=0x30, x=0)
        self.assertEqual(fx.solicited_msgs, [0x01A3])


if __name__ == "__main__":
    unittest.main(verbosity=2)

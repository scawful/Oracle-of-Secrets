"""Compiled ROM & LakeSNES 65816 tests for Volcanic Old Man escort and Goldstar fixes."""
from __future__ import annotations

import ctypes as C
from pathlib import Path
import re
import sys
import unittest

_TESTS_DIR = Path(__file__).resolve().parent
if str(_TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(_TESTS_DIR))
from _lakesnes_cache import find_lakesnes as _cache_find_lakesnes, load_lakesnes_lib  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
ROM_PATH = ROOT / "Roms" / "oos168x.sfc"
SYM_PATH = ROOT / "Roms" / "oos168x.sym"
LAKESNES_DIR = _cache_find_lakesnes(root=ROOT)


def snes_to_pc(address: int) -> int:
    bank = (address >> 16) & 0x7F
    offset = address & 0x7FFF
    return (bank << 15) | offset


def load_symbols(sym_path: Path) -> dict[str, int]:
    labels: dict[str, int] = {}
    for m in re.finditer(
        r"(?m)^([0-9A-Fa-f]{2}):([0-9A-Fa-f]{4})\s+(\S+)$",
        sym_path.read_text(encoding="utf-8"),
    ):
        labels[m.group(3)] = (int(m.group(1), 16) << 16) | int(m.group(2), 16)
    return labels


def unpack_lz2(rom: bytes, pc_start: int) -> bytes:
    """Decompress Nintendo LZ2 stream (used for DMGTABLE at $03E800)."""
    out = bytearray()
    pos = pc_start
    while True:
        hdr = rom[pos]
        pos += 1
        if hdr == 0xFF:
            return bytes(out)
        cmd = hdr >> 5
        length = (hdr & 0x1F) + 1
        if cmd == 7:
            cmd = (hdr >> 2) & 7
            length = (((hdr & 3) << 8) | rom[pos]) + 1
            pos += 1
        if cmd == 0:
            out.extend(rom[pos : pos + length])
            pos += length
        elif cmd == 1:
            b = rom[pos]
            pos += 1
            out.extend([b] * length)
        elif cmd == 2:
            b0, b1 = rom[pos], rom[pos + 1]
            pos += 2
            for i in range(length):
                out.append(b0 if (i & 1) == 0 else b1)
        elif cmd == 3:
            b = rom[pos]
            pos += 1
            for i in range(length):
                out.append((b + i) & 0xFF)
        elif cmd == 4:
            off = (rom[pos] << 8) | rom[pos + 1]
            pos += 2
            for i in range(length):
                out.append(out[off + i])
        else:
            raise ValueError(f"Unsupported LZ2 cmd {cmd} at 0x{pos:X}")


class RomRunner:
    """Minimal LakeSNES 65816 execution harness over compiled oos168x ROM."""

    def __init__(self, lib: C.CDLL, rom: bytes, labels: dict[str, int]) -> None:
        self.lib = lib
        self.rom = rom
        self.labels = labels
        self.ram = bytearray(0x20000)
        self.traps: dict[int, object] = {}
        self.calls: list[int] = []
        self.read_cb = C.CFUNCTYPE(C.c_uint8, C.c_void_p, C.c_uint32)(lambda _, a: self._read(a))
        self.write_cb = C.CFUNCTYPE(None, C.c_void_p, C.c_uint32, C.c_uint8)(
            lambda _, a, v: self._write(a, v)
        )
        self.idle_cb = C.CFUNCTYPE(None, C.c_void_p, C.c_bool)(lambda *_: None)
        self.p = lib.cpu_init(None, self.read_cb, self.write_cb, self.idle_cb)
        self.cpu = self.p.contents
        self.reset_cpu()

    def reset_cpu(self) -> None:
        for flag in (
            "c", "z", "v", "n", "i", "d", "e",
            "waiting", "stopped", "irqWanted", "nmiWanted", "intWanted", "resetWanted",
        ):
            setattr(self.cpu, flag, False)
        self.cpu.mf = True
        self.cpu.xf = True
        self.cpu.dp = 0
        self.cpu.sp = 0x1FF
        self.cpu.a = 0
        self.cpu.x = 0
        self.cpu.y = 0
        self.cpu.db = 0

    def close(self) -> None:
        if self.p:
            self.lib.cpu_free(self.p)
            self.p = None

    def sym(self, name: str) -> int:
        for cand in (name, f"Oracle_{name}"):
            if cand in self.labels:
                return self.labels[cand]
        raise KeyError(name)

    @staticmethod
    def _ram_off(a: int) -> int | None:
        bank = a >> 16
        lo = a & 0xFFFF
        if bank in (0x7E, 0x7F):
            return a - 0x7E0000
        if (bank & 0x7F) < 0x40 and lo < 0x2000:
            return lo
        return None

    def _read(self, a: int) -> int:
        if a in self.traps:
            return 0x6B  # RTL
        off = self._ram_off(a)
        if off is not None:
            return self.ram[off]
        if a & 0x8000:
            pc = snes_to_pc(a)
            return self.rom[pc] if pc < len(self.rom) else 0
        return 0

    def _write(self, a: int, v: int) -> None:
        off = self._ram_off(a)
        if off is not None:
            self.ram[off] = v & 0xFF

    def get(self, a: int) -> int:
        off = self._ram_off(a)
        assert off is not None, hex(a)
        return self.ram[off]

    def put(self, a: int, v: int) -> None:
        off = self._ram_off(a)
        assert off is not None, hex(a)
        self.ram[off] = v & 0xFF

    def put16(self, a: int, v: int) -> None:
        self.put(a, v & 0xFF)
        self.put(a + 1, (v >> 8) & 0xFF)

    def trap_jsl(self, addr: int, fn) -> None:
        self.traps[addr] = fn

    def _run_until(self, done_pred, max_steps: int = 8000) -> int:
        c = self.cpu
        for _ in range(max_steps):
            if done_pred():
                return (c.k << 16) | c.pc
            pc24 = (c.k << 16) | c.pc
            if pc24 in self.traps:
                self.traps[pc24](self)
            self.lib.cpu_runOpcode(self.p)
        raise AssertionError(f"Step budget exceeded at ${c.k:02X}:{c.pc:04X}")

    def call_jsl(
        self,
        entry: int,
        *,
        a: int = 0,
        x: int = 0,
        y: int = 0,
        db: int | None = None,
        m8: bool = True,
        x8: bool = True,
        stop_addrs: set[int] | None = None,
    ) -> int:
        c = self.cpu
        c.mf = m8
        c.xf = x8
        c.a = a
        c.x = x
        c.y = y
        c.db = (entry >> 16) if db is None else db
        c.k = entry >> 16
        c.pc = entry & 0xFFFF
        sentinel_bank, sentinel_pc = 0x20, 0x7000
        self.put(c.sp, sentinel_bank)
        self.put(c.sp - 1, ((sentinel_pc - 1) >> 8) & 0xFF)
        self.put(c.sp - 2, (sentinel_pc - 1) & 0xFF)
        c.sp -= 3
        stops = stop_addrs or set()
        return self._run_until(
            lambda: (c.k == sentinel_bank and c.pc == sentinel_pc) or ((c.k << 16) | c.pc) in stops
        )

    def call_jsr(
        self,
        entry: int,
        *,
        a: int = 0,
        x: int = 0,
        y: int = 0,
        db: int | None = None,
        m8: bool = True,
        x8: bool = True,
    ) -> int:
        c = self.cpu
        c.mf = m8
        c.xf = x8
        c.a = a
        c.x = x
        c.y = y
        c.db = (entry >> 16) if db is None else db
        c.k = entry >> 16
        c.pc = entry & 0xFFFF
        sentinel_pc = 0x7000
        self.put(c.sp, ((sentinel_pc - 1) >> 8) & 0xFF)
        self.put(c.sp - 1, (sentinel_pc - 1) & 0xFF)
        c.sp -= 2
        return self._run_until(lambda: c.k == (entry >> 16) and c.pc == sentinel_pc)


@unittest.skipUnless(
    ROM_PATH.is_file() and SYM_PATH.is_file() and LAKESNES_DIR is not None,
    "requires compiled Roms/oos168x.sfc, Roms/oos168x.sym, and LakeSNES",
)
class CompiledOldManGoldstarTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.rom = ROM_PATH.read_bytes()
        cls.labels = load_symbols(SYM_PATH)
        cls.lib = load_lakesnes_lib(root=ROOT)

    def _runner(self) -> RomRunner:
        r = RomRunner(self.lib, self.rom, self.labels)
        self.addCleanup(r.close)
        return r

    def _u16(self, addr: int) -> int:
        pc = snes_to_pc(addr)
        return self.rom[pc] | (self.rom[pc + 1] << 8)

    def test_rom_tables_spawn05_d1_trigger_and_dmgtable(self) -> None:
        # 1. Bank $02 Save & Quit Spawn[05] (!Spawn_OldManCave) points at $00D0 / Ent $4F
        self.assertEqual(self._u16(0x02DB78), 0x00D0)
        self.assertEqual(self._u16(0x02DC4A), 0x004F)
        self.assertEqual(self._u16(0x02DBBE), 0x0000)  # XScroll
        self.assertEqual(self._u16(0x02DBCC), 0x1B10)  # YScroll
        self.assertEqual(self._u16(0x02DBDA), 0x1BD8)  # Link Y
        self.assertEqual(self._u16(0x02DBE8), 0x0078)  # Link X
        self.assertEqual(self._u16(0x02DBF6), 0x0187)  # Cam Y
        self.assertEqual(self._u16(0x02DC04), 0x007F)  # Cam X
        quads_pc = snes_to_pc(0x02DBA4)
        self.assertEqual(self.rom[quads_pc : quads_pc + 8], bytes([0x1B, 0x1A, 0x1B, 0x1B, 0x00, 0x00, 0x00, 0x01]))

        # 2. Follower_HandleTriggerData .coordinates_uw entry #3 ($00D1 msg $9B) sits in BL->BR doorway
        #    Header $09A4C8 has 7 room word entries ($0E bytes) -> .coordinates_uw at $09A4D6, 10 bytes each.
        e3 = snes_to_pc(0x09A4D6 + 2 * 10)
        words = [int.from_bytes(self.rom[e3 + i : e3 + i + 2], "little") for i in range(0, 10, 2)]
        self.assertEqual(words, [0x1B78, 0x0270, 0x0004, 0x009B, 0x0004])

        # 3. DMGTABLE ($03E800 -> $7F6000) + DamageSubclassValue ($0DB8F1 + class*8 + subclass):
        #    Freezor (0xA1) stays 0 HP (Fire Rod immunity); Twinrova (0xCE) keeps class 2 = 4 HP;
        #    Stalfos Knight (0x91) & Pengator (0x99) double from class 2 (4 HP) to class 3 (8 HP).
        dmg = unpack_lz2(self.rom, snes_to_pc(0x03E800))
        amt = self.rom[snes_to_pc(0x0DB8F1) : snes_to_pc(0x0DB8F1) + 0x40]
        def dmg_hp(spr_id: int, dmg_class: int) -> int:
            b = dmg[spr_id * 8 + (dmg_class // 2)]
            subclass = (b >> 4) if (dmg_class & 1) == 0 else (b & 0x0F)
            return amt[(dmg_class << 3) | subclass]

        self.assertEqual(dmg_hp(0xA1, 2), 0)   # Freezor immune to Goldstar
        self.assertEqual(dmg_hp(0xA1, 3), 0)
        self.assertEqual(dmg_hp(0xCE, 2), 4)   # Twinrova preserves 4 HP
        self.assertEqual(dmg_hp(0x91, 2), 4)   # Stalfos Knight base class 2 = 4 HP
        self.assertEqual(dmg_hp(0x91, 3), 8)   # Stalfos Knight boosted class 3 = 8 HP
        self.assertEqual(dmg_hp(0x99, 2), 4)   # Pengator base class 2 = 4 HP
        self.assertEqual(dmg_hp(0x99, 3), 8)   # Pengator boosted class 3 = 8 HP

    def test_oldman_expanded_prep_16bit_room_and_follower_checks(self) -> None:
        r = self._runner()
        entry = r.sym("OldMan_ExpandedPrep")

        for follower, room, expected_c in (
            (0x04, 0x00E4, False),  # Escorting Old Man arriving home ($00E4) -> CLC (stays home)
            (0x04, 0x01E4, True),   # High byte $01 ($01E4) must NOT spoof home $00E4 -> SEC
            (0x04, 0x00D0, True),   # Rescue cave $00D0 -> SEC
            (0x04, 0x00D1, True),   # Exit cave $00D1 -> SEC
            (0x00, 0x00E4, True),   # No follower -> SEC
            (0x05, 0x00E4, True),   # Different follower -> SEC
        ):
            r.reset_cpu()
            r.put(0x7EF3CC, follower)
            r.put16(0xA0, room)
            r.call_jsl(entry, db=0x2C, m8=True, x8=True)
            self.assertEqual(r.cpu.c, expected_c, f"follower={follower:#x} room={room:#06x}")

    def test_oldman_spriteprep_despawn_and_no_follower_cycle(self) -> None:
        r = self._runner()
        prep = r.sym("SpritePrep_OldMan")
        load_gfx = r.sym("LoadFollowerGraphics")
        slot = 3

        # Case 1: Quest already completed (migrated GoldstarOwned=1, ver=$A5) -> despawns without LoadFollowerGraphics
        gfx_calls: list[int] = []
        r.trap_jsl(load_gfx, lambda _: gfx_calls.append(1))
        r.put(0x7EF3AA, 0xA5)
        r.put(0x7EF3A9, 1)
        r.put(0x7EF3CC, 0)
        r.put(0x0DD0 + slot, 0x09)
        r.put16(0xA0, 0x00D0)
        r.call_jsl(prep, x=slot, m8=True, x8=True)
        self.assertEqual(r.get(0x0DD0 + slot), 0)
        self.assertEqual(r.get(0x7EF3CC), 0)
        self.assertEqual(gfx_calls, [])

        # Case 2: Legacy save ($7EF342 == 2, ver=$00) migrates GoldstarOwned=1, $7EF342=1, ver=$A5 and despawns
        r.ram[:] = bytes(len(r.ram))
        gfx_calls.clear()
        r.put(0x7EF342, 2)
        r.put(0x0DD0 + slot, 0x09)
        r.put16(0xA0, 0x00D0)
        r.call_jsl(prep, x=slot, m8=True, x8=True)
        self.assertEqual(r.get(0x7EF3A9), 1)
        self.assertEqual(r.get(0x7EF3AA), 0xA5)
        self.assertEqual(r.get(0x7EF342), 1)
        self.assertEqual(r.get(0x0DD0 + slot), 0)
        self.assertEqual(gfx_calls, [])

        # Case 3: Fresh Old Man in $00D0 (GoldstarOwned=0, Follower=0) loads follower GFX and resets $7EF3CC=0
        r.ram[:] = bytes(len(r.ram))
        gfx_calls.clear()
        seen_follower_in_gfx: list[int] = []
        r.trap_jsl(load_gfx, lambda runner: seen_follower_in_gfx.append(runner.get(0x7EF3CC)))
        r.put(0x0DD0 + slot, 0x09)
        r.put16(0xA0, 0x00D0)
        r.call_jsl(prep, x=slot, m8=True, x8=True)
        self.assertEqual(seen_follower_in_gfx, [0x04])
        self.assertEqual(r.get(0x7EF3CC), 0x00)
        self.assertEqual(r.get(0x0DD0 + slot), 0x09)

        # Case 4: Escorted Old Man (Follower=$04) arriving in home $00E4 switches SprSubtype ($0E80,X) = 2
        r.ram[:] = bytes(len(r.ram))
        r.put(0x7EF3CC, 0x04)
        r.put(0x0DD0 + slot, 0x09)
        r.put16(0xA0, 0x00E4)
        r.call_jsl(prep, x=slot, m8=True, x8=True)
        self.assertEqual(r.get(0x0E80 + slot), 0x02)

    def test_oldman_spawn_quest_bit_and_home_dialogue_selector(self) -> None:
        r = self._runner()

        # 1. Start escort -> !Spawn_OldManCave ($05) + !SideQuest_OldManMountain ($10 in $7EF3D7)
        r.put(0x7EF3D7, 0xA5)
        r.call_jsl(r.sym("OldMan_SetMountainSpawnAndQuest"), m8=True, x8=True)
        self.assertEqual(r.get(0x7EF3C8), 0x05)
        self.assertEqual(r.get(0x7EF3D7), 0xB5)

        # 2. Complete escort (Goldstar receipt) -> default spawn $01 + preserves quest bit $10
        r.call_jsl(r.sym("OldMan_CompleteMountainQuest"), m8=True, x8=True)
        self.assertEqual(r.get(0x7EF3C8), 0x01)
        self.assertEqual(r.get(0x7EF3D7), 0xB5)

        # 3. OldMan_SelectHomeMessage ignores vanilla Moon Pearl ($7EF357) and checks migrated GoldstarOwned
        sel = r.sym("OldMan_SelectHomeMessage")
        for pearl, goldstar, ver, legacy_hook, exp_y in (
            (0, 0, 0xA5, 0, 0),  # Pre-Goldstar -> msg $9E
            (1, 0, 0xA5, 0, 0),  # Vanilla Moon Pearl must NOT advance Old Man home dialogue
            (0, 1, 0xA5, 0, 1),  # Post-Goldstar -> msg $9F
            (0, 0, 0x00, 2, 1),  # Legacy hookshot slot=2 migrates to GoldstarOwned=1 -> msg $9F
        ):
            r.ram[:] = bytes(len(r.ram))
            r.put(0x7EF357, pearl)
            r.put(0x7EF3A9, goldstar)
            r.put(0x7EF3AA, ver)
            r.put(0x7EF342, legacy_hook)
            r.call_jsl(sel, m8=True, x8=True)
            self.assertEqual(r.cpu.y & 0xFF, exp_y, f"pearl={pearl} goldstar={goldstar} legacy={legacy_hook}")
            if legacy_hook == 2:
                self.assertEqual(r.get(0x7EF3A9), 1)
                self.assertEqual(r.get(0x7EF3AA), 0xA5)
                self.assertEqual(r.get(0x7EF342), 1)

        # 4. Receipt $13 (Goldstar) + receipt $0A (Hookshot) keep both weapons cleanly
        keep = r.sym("ItemReceipt_KeepGoldstar")
        r.ram[:] = bytes(len(r.ram))
        r.put(0x00, 0x42); r.put(0x01, 0xF3); r.put(0x02, 0x7E)
        r.put(0x7EF342, 0x01)  # Existing Hookshot
        r.call_jsl(keep, a=0x02, y=0x13, m8=True, x8=True)
        self.assertEqual(r.get(0x7EF3A9), 1)
        self.assertEqual(r.get(0x7EF3AA), 0xA5)
        self.assertEqual(r.get(0x7EF342), 1)
        # Subsequent Hookshot receipt $0A does NOT overwrite GoldstarOwned
        r.call_jsl(keep, a=0x01, y=0x0A, m8=True, x8=True)
        self.assertEqual(r.get(0x7EF3A9), 1)
        self.assertEqual(r.get(0x7EF342), 1)

    def test_entrance_follower_allows_oldman_04(self) -> None:
        r = self._runner()
        chk = r.sym("FindEntrance_CheckFollowerAllowed")

        for follower, x_pos, exp_denied in (
            (0x04, 0x0000, False),  # Old Man allowed through caves/entrances!
            (0x05, 0x0000, False),  # Old Man variant
            (0x00, 0x0000, False),  # No follower
            (0x03, 0x0000, True),   # Disallowed follower
            (0x07, 0x0040, True),   # Follower $07 west of gate denied
            (0x07, 0x0076, False),  # Follower $07 east >= $76 allowed
        ):
            r.ram[:] = bytes(len(r.ram))
            r.put(0x7EF3CC, follower)
            r.call_jsr(chk, x=x_pos, db=0x34, m8=False, x8=False)
            self.assertEqual(r.cpu.c, exp_denied, f"follower={follower:#x} x={x_pos:#x}")

    def test_goldstar_x_binding_oam_spin_and_d5_damage(self) -> None:
        r = self._runner()

        # 1. HookMaskCheck uses $0303 (active item regardless of Y vs X button)
        hook_mask = r.sym("HookMaskCheck")
        for action, toggle, y_val, exp_lo in (
            (0x0E, 2, 0x12, 0x4A),  # X or Y active Goldstar -> morning star tile $4A
            (0x0E, 1, 0x12, 0x12),  # Hookshot toggle=1 -> keeps vanilla Y
            (0x00, 2, 0x12, 0x12),  # Inactive -> keeps vanilla Y
        ):
            r.ram[:] = bytes(len(r.ram))
            r.put(0x0303, action)
            r.put(0x1E79, toggle)
            r.put16(0x0109, 0x3300)
            r.call_jsl(hook_mask, y=y_val, m8=False, x8=True)
            self.assertEqual(r.cpu.a & 0xFFFF, 0x3300 | exp_lo)

        # 2. LinkOAM_GoldstarWeaponTiles replaces $221A -> $241E via $0303 when Goldstar is active
        oam_tiles = r.sym("LinkOAM_GoldstarWeaponTiles")
        for action, toggle, exp_tile in (
            (0x0E, 2, 0x241E),  # Goldstar active on $0303 (Y or X) -> morning star GFX
            (0x0E, 1, 0x221A),  # Hookshot toggle -> vanilla tile
            (0x00, 2, 0x221A),  # Not hookshot state -> vanilla tile
        ):
            r.ram[:] = bytes(len(r.ram))
            r.put(0x0303, action)
            r.put(0x1E79, toggle)
            r.call_jsl(oam_tiles, y=186, db=0x0D, m8=True, x8=True)
            self.assertEqual(r.cpu.a & 0xFFFF, exp_tile)

        # 3. ApplyGoldstarDamageClass reads $0303 and boosts D5 Stalfos Knight ($91) & Pengator ($99) to $03
        #    while preserving $02 for Twinrova ($CE) and ordinary sprites
        dmg_fn = r.sym("ApplyGoldstarDamageClass")
        dmg_calls: list[int] = []
        r.trap_jsl(0x06ED25, lambda runner: dmg_calls.append(runner.cpu.a & 0xFF))
        slot = 4
        for spr_type, toggle, action, vanilla_a, exp_class in (
            (0x91, 2, 0x0E, 0x00, 0x03),  # Stalfos Knight + X/Y Goldstar -> heavy class $03
            (0x99, 2, 0x0E, 0x00, 0x03),  # Pengator + X/Y Goldstar -> heavy class $03
            (0xCE, 2, 0x0E, 0x00, 0x02),  # Twinrova keeps class $02 (4 HP)
            (0x55, 2, 0x0E, 0x00, 0x02),  # Generic enemy -> class $02
            (0x91, 1, 0x0E, 0x00, 0x00),  # Hookshot -> passes vanilla stun class $00
            (0x91, 2, 0x00, 0x01, 0x01),  # Non-$0E item -> passes caller class $01
        ):
            dmg_calls.clear()
            r.ram[:] = bytes(len(r.ram))
            r.put(0x0303, action)
            r.put(0x1E79, toggle)
            r.put(0x0E20 + slot, spr_type)
            r.call_jsl(dmg_fn, a=vanilla_a, x=slot, db=0x2B, m8=True, x8=True)
            self.assertEqual(dmg_calls, [exp_class], f"spr={spr_type:#x} toggle={toggle}")

        # 4. HookshotChain_AncillaDraw spin button check uses ItemBindingButton ($7E02B6) -> $F2 (X) or $F0 (Y)
        #    Routine_22D9A0 continues spinning; Routine_22DBD0 launches/retracts the morning star.
        spin_stop = r.sym("Routine_22D9A0")
        launch_stop = r.sym("Routine_22DBD0")
        spin_btn = r.sym("HookshotChain_AncillaDraw_spin_button_check")
        for btn_id, f0, f2, exp_stop in (
            (2, 0x00, 0x40, spin_stop),    # X bound & X held -> keep spinning
            (2, 0x40, 0x00, launch_stop),  # X bound & X released (even with Y held!) -> launch!
            (1, 0x40, 0x00, spin_stop),    # Y bound & Y held -> keep spinning
            (1, 0x00, 0x40, launch_stop),  # Y bound & Y released (even with X held!) -> launch!
        ):
            r.ram[:] = bytes(len(r.ram))
            r.put(0x7E02B6, btn_id)
            r.put(0xF0, f0)
            r.put(0xF2, f2)
            # Push dummy return/Run directly via _run_until from spin_btn
            r.reset_cpu()
            r.cpu.mf = True
            r.cpu.xf = True
            r.cpu.db = 0x2B
            r.cpu.k = spin_btn >> 16
            r.cpu.pc = spin_btn & 0xFFFF
            hit = r._run_until(lambda: ((r.cpu.k << 16) | r.cpu.pc) in {spin_stop, launch_stop}, 100)
            self.assertEqual(hit, exp_stop, f"btn={btn_id} f0={f0:#x} f2={f2:#x}")

    def test_goldstar_gfx_transfer_preserves_hookshot_buffer(self) -> None:
        # Goldstar -> Hookshot switch: the Hookshot's four orientation tiles live
        # at $7E9AC0..$7E9BBF. The Goldstar head is drawn from $7EA180 and the NMI
        # uploader streams handle + chain straight from ROM, so the per-frame
        # transfer must queue the handle and leave the Hookshot buffer untouched
        # (Dec 12 fix 7c3bac15 on codex/quests-1212; master wrote 4x64 B here).
        r = self._runner()
        transfer = r.sym("LinkItem_BallChain_GfxTransfer")
        art = bytes(range(256))
        for direction in (0, 2, 4, 6):
            with self.subTest(direction=direction):
                r.ram[:] = bytes(len(r.ram))
                r.reset_cpu()
                for i, value in enumerate(art):
                    r.put(0x7E9AC0 + i, value)
                r.put(0x2F, direction)
                r.call_jsl(transfer, db=transfer >> 16, m8=True, x8=True)
                handle = r.sym("GFX_D6C0" if direction >= 4 else "GFX_D6A0")
                self.assertEqual(
                    bytes(r.get(0x7E9AC0 + i) for i in range(256)), art,
                    "Hookshot tile buffer $7E9AC0..$7E9BBF overwritten",
                )
                self.assertEqual(r.get(0x7F5F26), 1)  # Goldstar_NmiPending
                self.assertEqual(r.get(0x7F5F27) | (r.get(0x7F5F28) << 8), handle & 0xFFFF)
                self.assertEqual(r.cpu.db, transfer >> 16, "DBR must be preserved")


if __name__ == "__main__":
    unittest.main()

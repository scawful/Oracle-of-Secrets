#!/usr/bin/env python3
"""Compiled 65816 (LakeSnes) + contract tests for STR-01 Abyss intro return.

Exercises real assembled code from:
  - Sprites/NPCs/maku_tree.asm (GirlMaku_Interact -> GirlMaku_TryTalk -> GirlMaku_ReturnHome)
  - Sprites/Objects/collectible.asm (SwordShield items-only pickup + AbyssIntro_ReturnHome_Step)
  - Sprites/NPCs/eon_owl.asm (Sprite_EonOwl_Prep / Sprite_EonOwl_Long gating on !GirlMakuArea $5A)
  - Overworld/storm.asm (Part0Storm_CarryClearIfStorm clearing on SavedWorld == $00)

Zero writes to shared Roms/ or .yazeproj/rom.
"""
from __future__ import annotations

import ctypes as C
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_wolfos_combat import (  # noqa: E402
    find_asar,
    get_lakesnes_lib,
    lorom_pc,
    parse_sym,
)

ROOT = Path(__file__).resolve().parents[1]

# Direct-page & WRAM addresses
MODE = 0x0010
SUBMODE = 0x0011
INIDISPQ = 0x0013
LINK_Y = 0x0020
LINK_X = 0x0022
LINK_DIR = 0x002F
JUMPING = 0x004D
LINK_DO = 0x005D
AREA_INDEX = 0x008A
CGRAM_SUB_C = 0x009A
CGRAM_FIXED = 0x009C
CGRAM_FIXED2 = 0x009D
CGRAM_FIXED3 = 0x009E
ROOM_ID = 0x00A0
SUBSUB = 0x00B0
LINK_GFX = 0x00BC
SFX2_PORT = 0x012E
CONT_GAME = 0x010A
JOY_NEW_A = 0x00F6
LINK_FLOOR = 0x00EE

CURRENT_MASK = 0x02B2
PLAYER_LOCK = 0x02E4
ITEM_RECEIPT_FLAG = 0x02E9
LINK_DAMAGE_LOCK = 0x037B
BRANDISH_HOLD = 0x03EF
RESPAWN_MODE = 0x04AA
CAM_SCROLL_TRIG0 = 0x0696
CAM_SCROLL_TRIG1 = 0x0698
FORCE_SPIN = 0x0FFC
WORLD_FLAG_MIRROR = 0x0FFF

# Sprite tables (8-bit X indexed)
SPR_Y = 0x0D00
SPR_X = 0x0D10
SPR_YH = 0x0D20
SPR_XH = 0x0D30
SPR_ACTION = 0x0D80
SPR_FRAME = 0x0D90
SPR_MISCA = 0x0DA0
SPR_MISCB = 0x0DB0
SPR_STATE = 0x0DD0
SPR_TIMERA = 0x0DF0
SPR_NBROAM = 0x0E40
SPR_MISCE = 0x0EB0
SPR_TIMERE = 0x0F10
SPR_FLOOR = 0x0F20

# SRAM / extended WRAM
SWORD = 0x7EF359
SHIELD = 0x7EF35A
MOON_PEARL = 0x7EF357
CRYSTALS = 0x7EF37A
SWORD_STORY_BLADE = 0x7EF3BC
SWORD_SLOT_FLAGS = 0x7EF3BD
EON_OWL_FLAGS = 0x7EF3A7
HUD_REDRAW = 0x0016
STORY_PROGRESS2 = 0x7EF3C6
SAVED_WORLD = 0x7EF3CA
OVERWORLD_MUSIC_CACHE = 0x7EC900
OW_CACHE_MIRROR = 0x7EC140

GIRL_MAKU_AREA = 0x5A
ABYSS_INTRO_CACHE_ROOM = 0x0150
EON_OWL_SWORD_TALKED = 0x02
STORY2_KYDROG_ENCOUNTER = 0x04
STORY2_PART0_STORM = 0x80


def _build_str01_rom() -> tuple[bytes, dict[str, int]]:
    asar = find_asar()
    assert asar, "asar binary required"

    asm_source = """lorom
incsrc "Util/macros.asm"
incsrc "Config/module_flags.asm"
incsrc "Config/feature_flags.asm"
incsrc "Core/structs.asm"
incsrc "Core/ram.asm"

namespace Oracle
{
incsrc "Core/link.asm"
incsrc "Core/sram.asm"
incsrc "Core/symbols.asm"
incsrc "Core/sprite_macros.asm"
incsrc "Sprites/sprite_registry_ids.asm"

!OverworldMusicCache = $7EC900
!OverworldMusicLightCount = $0040
!OverworldMusicSpecialIndex = $0080
SwitchHookReceipt_Id = $4D

NewMainSprFunction     = $308000
NewSprPrepFunction     = $308010
NewSprRoutinesLong     = $309000
NewSprPrepRoutinesLong = $309400

; Stubs for engine helpers not assembled into this unit ROM
Sprite_CheckActive               = $3EFE00
Sprite_Move                      = $3EFE10
SelectReactionMessage            = $3EFE20
UpdateMapIcon                    = $3EFE30
Ocarina_SongLearned_Long         = $3EFE40
Ocarina_GrantSong_Long           = $3EFE50
Ocarina_SongLearned_Bank6A       = $6AF000
SkyWatchLog_GrantFromGarrisonOwl = $6AF010
ShieldWorld_SyncBoth             = $3EFE60
Tunic_SetWorn                    = $2BFF80

org JumpTableLocal
  REP #$30
  AND.w #$00FF : ASL A : TAY
  PLA : INC A : STA.b $00
  SEP #$20
  PLA : STA.b $02 : PHA
  REP #$20
  LDA.b [$00], Y : DEC A : PHA
  SEP #$30
  RTL

org $30A000
incsrc "Sprites/NPCs/maku_tree.asm"

org $2C8000
incsrc "Sprites/Objects/collectible.asm"

org $37F200
incsrc "Sprites/NPCs/eon_owl.asm"

org $348000
incsrc "Overworld/storm.asm"

org $2B8000
incsrc "Menu/menu_sword_slots.asm"
}
namespace off
"""

    with tempfile.TemporaryDirectory(prefix="oos-str01-asm-") as td:
        tmp = Path(td)
        rom_path = tmp / "str01_test.sfc"
        buf = bytearray(0x400000)  # 4 MiB LoROM (covers through bank $7F, incl. $6A)
        # Seed preimage asserted by Overworld/storm.asm at $02AC12
        pc_02ac12 = lorom_pc(0x02AC12)
        buf[pc_02ac12 : pc_02ac12 + 6] = bytes.fromhex("AFC5F37EC902")
        rom_path.write_bytes(buf)

        src_path = tmp / "main.asm"
        src_path.write_text(asm_source, encoding="utf-8")
        sym_path = tmp / "str01_test.sym"
        res = subprocess.run(
            [
                asar,
                "--no-title-check",
                "--fix-checksum=off",
                "-I" + str(ROOT),
                "--symbols=wla",
                f"--symbols-path={sym_path}",
                str(src_path),
                str(rom_path),
            ],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            errors="replace",
        )
        if res.returncode != 0:
            raise AssertionError(f"asar failed:\nSTDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}")
        return rom_path.read_bytes(), parse_sym(sym_path)


class Str01Harness:
    """LakeSnes 65816 execution harness with DBR/stack/M-X ABI verification."""

    def __init__(self, lib, rom: bytes, labels: dict[str, int]):
        self.lib = lib
        self.rom = rom
        self.labels = labels
        self.ram = bytearray(0x20000)
        self.stubs: dict[int, str] = {}
        self.stub_handlers: dict[str, callable] = {}
        self.calls: list[tuple[str, int, int, int]] = []
        self.messages: list[int] = []
        self.received_items: list[tuple[int, int]] = []
        self.link_busy = False
        self.damage_to_player_hit = False
        self.prep_oam_offscreen = True
        self.song_learned = False
        self.bad_writes: list[tuple[int, int]] = []

        self._read_cb = C.CFUNCTYPE(C.c_uint8, C.c_void_p, C.c_uint32)(lambda _, a: self.read(a))
        self._write_cb = C.CFUNCTYPE(None, C.c_void_p, C.c_uint32, C.c_uint8)(lambda _, a, v: self.write(a, v))
        self._idle_cb = C.CFUNCTYPE(None, C.c_void_p, C.c_bool)(lambda *_: None)
        self.p = lib.cpu_init(None, self._read_cb, self._write_cb, self._idle_cb)
        self.cpu = self.p.contents
        self._install_default_stubs()

    def close(self) -> None:
        if self.p:
            self.lib.cpu_free(self.p)
            self.p = None

    def addr(self, name: str) -> int:
        if name in self.labels:
            return self.labels[name]
        return self.labels[f"Oracle_{name}"]

    @staticmethod
    def ram_offset(a: int) -> int | None:
        bank = (a >> 16) & 0xFF
        lo = a & 0xFFFF
        if bank in (0x7E, 0x7F):
            return a - 0x7E0000
        if (bank & 0x7F) < 0x40 and lo < 0x2000:
            return lo
        return None

    def read(self, a: int) -> int:
        if a in self.stubs:
            return 0x6B  # RTL
        off = self.ram_offset(a)
        if off is not None:
            return self.ram[off]
        if a & 0x8000:
            pc = lorom_pc(a)
            return self.rom[pc] if pc < len(self.rom) else 0
        return 0

    def write(self, a: int, v: int) -> None:
        v &= 0xFF
        off = self.ram_offset(a)
        if off is not None:
            self.ram[off] = v
            return
        self.bad_writes.append((a, v))

    def get(self, a: int) -> int:
        return self.read(a)

    def get16(self, a: int) -> int:
        return self.get(a) | (self.get(a + 1) << 8)

    def put(self, a: int, v: int) -> None:
        off = self.ram_offset(a)
        assert off is not None, f"Non-RAM address {a:06X}"
        self.ram[off] = v & 0xFF

    def put16(self, a: int, v: int) -> None:
        self.put(a, v & 0xFF)
        self.put(a + 1, (v >> 8) & 0xFF)

    def set_spr_pos(self, slot: int, x: int, y: int) -> None:
        self.put(SPR_X + slot, x & 0xFF)
        self.put(SPR_XH + slot, (x >> 8) & 0xFF)
        self.put(SPR_Y + slot, y & 0xFF)
        self.put(SPR_YH + slot, (y >> 8) & 0xFF)

    def set_link_pos(self, x: int, y: int) -> None:
        self.put16(LINK_X, x)
        self.put16(LINK_Y, y)

    def add_stub(self, name: str, handler=None) -> None:
        a = self.addr(name)
        self.stubs[a] = name
        if handler is not None:
            self.stub_handlers[name] = handler

    def _install_default_stubs(self) -> None:
        def _check_active(h: Str01Harness):
            h.cpu.c = h.get(SPR_STATE + (h.cpu.x & 0xFF)) == 0x09

        def _prep_oam(h: Str01Harness):
            h.cpu.c = h.prep_oam_offscreen
            slot = h.cpu.x & 0xFF
            h.put16(0x00, h.get(SPR_X + slot))
            h.put16(0x02, h.get(SPR_Y + slot))
            h.put16(0x90, 0x0800)
            h.put16(0x92, 0x0A20)

        def _check_busy(h: Str01Harness):
            h.cpu.c = h.link_busy

        def _msg_uncond(h: Str01Harness):
            mid = (h.cpu.a & 0xFF) | ((h.cpu.y & 0xFF) << 8)
            h.messages.append(mid)

        def _msg_solicit(h: Str01Harness):
            h.cpu.c = False

        def _dmg_to_player(h: Str01Harness):
            h.cpu.c = h.damage_to_player_hit

        def _receive_item(h: Str01Harness):
            item_id = h.cpu.y & 0xFF
            receipt_flag = h.get(ITEM_RECEIPT_FLAG)
            h.received_items.append((item_id, receipt_flag))
            if item_id == 0x00:
                h.put(SWORD, max(1, h.get(SWORD)))
                h.put(SHIELD, max(1, h.get(SHIELD)))

        def _song_learned(h: Str01Harness):
            h.cpu.c = h.song_learned

        def _nop(h: Str01Harness):
            pass

        def _raw_stub(addr: int, name: str):
            self.stubs[addr] = name
            self.stub_handlers[name] = _nop

        _raw_stub(0x00D2C8, "DecompressSwordGraphics_Long")
        _raw_stub(0x00D308, "DecompressShieldGraphics_Long")
        _raw_stub(0x1BED03, "Palettes_Load_Sword_Long")
        self.add_stub("ShieldWorld_SyncBoth", _nop)
        self.add_stub("Tunic_SetWorn", _nop)

        self.add_stub("Sprite_CheckActive", _check_active)
        self.add_stub("Sprite_Move", _nop)
        self.add_stub("Sprite_PrepOamCoord", _prep_oam)
        self.add_stub("Sprite_OAM_AllocateDeferToPlayer", _nop)
        self.add_stub("Sprite_DrawShadow", _nop)
        self.add_stub("Sprite_PlayerCantPassThrough", _nop)
        self.add_stub("Link_CancelDash", _nop)
        self.add_stub("CheckIfLinkIsBusy", _check_busy)
        self.add_stub("Sprite_ShowMessageUnconditional", _msg_uncond)
        self.add_stub("Sprite_ShowSolicitedMessageIfPlayerFacing", _msg_solicit)
        self.add_stub("SelectReactionMessage", _nop)
        self.add_stub("UpdateMapIcon", _nop)
        self.add_stub("Sprite_CheckDamageToPlayer", _dmg_to_player)
        self.add_stub("Link_ReceiveItem", _receive_item)
        self.add_stub("ThrownSprite_TileAndSpriteInteraction_long", _nop)
        self.add_stub("AbyssIntro_VictorySpinLong", _nop)
        self.add_stub("AbyssIntro_TerminateInteractives", _nop)
        self.add_stub("AncillaAdd_VictorySpin", _nop)
        self.add_stub("Ocarina_SongLearned_Long", _song_learned)
        self.add_stub("Ocarina_GrantSong_Long", _nop)
        self.add_stub("Ocarina_SongLearned_Bank6A", _song_learned)
        self.add_stub("SkyWatchLog_GrantFromGarrisonOwl", _nop)

    def _run(
        self,
        addr: int,
        *,
        is_jsr: bool,
        bank: int,
        x: int = 0,
        y: int = 0,
        a: int = 0,
        db: int = 0x22,
        m16: bool = False,
        x16: bool = False,
        max_steps: int = 20000,
    ) -> int:
        sentinel_bank = bank if is_jsr else 0x00
        sentinel_pc = 0x7000 if is_jsr else 0x1FFE
        self.cpu.db = db & 0xFF
        self.cpu.mf = not m16
        self.cpu.xf = not x16
        self.cpu.dp = 0
        self.cpu.a = a & (0xFFFF if m16 else 0xFF)
        self.cpu.x = x & (0xFFFF if x16 else 0xFF)
        self.cpu.y = y & (0xFFFF if x16 else 0xFF)
        for flag in ("c", "z", "v", "n", "i", "d", "e", "waiting", "stopped"):
            setattr(self.cpu, flag, False)
        ret = sentinel_pc - 1
        if is_jsr:
            self.ram[0x01FF] = (ret >> 8) & 0xFF
            self.ram[0x01FE] = ret & 0xFF
            self.cpu.sp = 0x01FD
        else:
            self.ram[0x01FF] = sentinel_bank
            self.ram[0x01FE] = (ret >> 8) & 0xFF
            self.ram[0x01FD] = ret & 0xFF
            self.cpu.sp = 0x01FC
        self.cpu.k = (addr >> 16) & 0xFF
        self.cpu.pc = addr & 0xFFFF

        for steps in range(1, max_steps + 1):
            if self.cpu.k == sentinel_bank and self.cpu.pc == sentinel_pc:
                assert self.cpu.sp == 0x01FF, f"Stack imbalance after ${addr:06X}: sp=${self.cpu.sp:04X}"
                assert self.cpu.mf == (not m16) and self.cpu.xf == (not x16), (
                    f"Width imbalance after ${addr:06X}: mf={self.cpu.mf} xf={self.cpu.xf}"
                )
                assert self.cpu.db == (db & 0xFF), (
                    f"DBR imbalance after ${addr:06X}: db=${self.cpu.db:02X} != ${db & 0xFF:02X}"
                )
                assert not self.bad_writes, f"Unexpected non-WRAM writes: {self.bad_writes}"
                return steps
            cur = (self.cpu.k << 16) | self.cpu.pc
            if cur in self.stubs:
                sname = self.stubs[cur]
                self.calls.append((sname, self.cpu.a, self.cpu.x, self.cpu.y))
                if sname in self.stub_handlers:
                    self.stub_handlers[sname](self)
            self.lib.cpu_runOpcode(self.p)
        raise AssertionError(f"Routine ${addr:06X} hung at {self.cpu.k:02X}:{self.cpu.pc:04X}")

    def call_jsl(
        self,
        name: str,
        *,
        x: int = 0,
        y: int = 0,
        a: int = 0,
        db: int = 0x22,
        m16: bool = False,
        x16: bool = False,
    ) -> int:
        addr = self.addr(name)
        return self._run(addr, is_jsr=False, bank=(addr >> 16) & 0xFF, x=x, y=y, a=a, db=db, m16=m16, x16=x16)

    def call_jsr(self, name: str, *, bank: int, x: int = 0, y: int = 0, a: int = 0) -> int:
        addr = self.addr(name)
        return self._run(addr, is_jsr=True, bank=bank, x=x, y=y, a=a, db=bank)


class TestStr01AbyssIntroReturn(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.lib = get_lakesnes_lib()
        if cls.lib is None:
            raise unittest.SkipTest("LakeSnes C CPU source not found")
        if find_asar() is None:
            raise unittest.SkipTest("asar binary not found")
        cls.rom, cls.labels = _build_str01_rom()

    def make(self) -> Str01Harness:
        return Str01Harness(self.lib, self.rom, self.labels)

    def _setup_girl_maku(self, h: Str01Harness, slot: int = 2) -> None:
        h.put(AREA_INDEX, GIRL_MAKU_AREA)
        h.put(SPR_STATE + slot, 0x09)
        h.put(SPR_FLOOR + slot, 0x00)
        h.put(LINK_FLOOR, 0x00)
        h.set_spr_pos(slot, 0x0200, 0x0200)
        # Just south of Girl Maku's push box (BoxB=+8, TalkPad=+12 -> dy=+10 talks without blocking)
        h.set_link_pos(0x01F8, 0x01FA)
        h.put(MODE, 0x09)
        h.put(SAVED_WORLD, 0x40)
        h.put(SWORD, 0x01)

    def test_girl_maku_full_return_home_lifecycle_and_abi(self) -> None:
        h = self.make()
        self.addCleanup(h.close)
        slot = 2

        # 1. Prep on $5A initializes OAM count & clears SprMiscB/SprMiscE while preserving caller DBR.
        h.put(AREA_INDEX, GIRL_MAKU_AREA)
        h.put(SPR_MISCB + slot, 0x77)
        h.put(SPR_MISCE + slot, 0x77)
        h.call_jsl("Sprite_MakuTree_Prep", x=slot, db=0x25)
        self.assertEqual(h.get(SPR_NBROAM + slot), 0x8B)
        self.assertEqual(h.get(SPR_MISCB + slot), 0x00)
        self.assertEqual(h.get(SPR_MISCE + slot), 0x00)

        # 2. Interact -> TryTalk: with SavedWorld=$40, Sword=1, A pressed -> msg $0233 & SprMiscE=1.
        self._setup_girl_maku(h, slot=slot)
        h.put(JOY_NEW_A, 0x80)
        h.put(CGRAM_SUB_C, 0x2B)
        h.put(CURRENT_MASK, 0x06)  # Exercise GBC form reset in .go
        h.call_jsl("Sprite_MakuTree_Long", x=slot, db=0x25)
        self.assertEqual(h.cpu.x, slot)
        self.assertEqual(h.messages, [0x0233])
        self.assertEqual(h.get(SPR_TIMERE + slot), 0x40)
        self.assertEqual(h.get(SPR_MISCE + slot), 0x01)
        self.assertEqual(h.get(SAVED_WORLD), 0x40)
        self.assertEqual(h.get(MODE), 0x09)

        # 3. GirlMaku_ReturnHome waits while dialogue mode ($10 == $0E) is open.
        h.put(JOY_NEW_A, 0x00)
        h.put(MODE, 0x0E)
        h.call_jsl("Sprite_MakuTree_Long", x=slot, db=0x25)
        self.assertEqual(h.get(SPR_MISCE + slot), 0x01)
        self.assertEqual(h.get(SPR_MISCB + slot), 0x00)
        self.assertEqual(h.get(SAVED_WORLD), 0x40)

        # 4. Dialogue closes ($10 = $09): promotes SprMiscE -> 2 and enters AbyssIntro_ReturnHome_Step.
        #    Step 0 (.spin) triggers victory spin ancilla and advances SprMiscB 0 -> 1.
        h.put(MODE, 0x09)
        h.call_jsl("Sprite_MakuTree_Long", x=slot, db=0x25)
        self.assertEqual(h.cpu.x, slot)
        self.assertEqual(h.get(SPR_MISCE + slot), 0x02)
        self.assertEqual(h.get(SPR_MISCB + slot), 0x01)
        self.assertEqual(h.get(FORCE_SPIN), 0x01)
        self.assertEqual(h.get(LINK_DIR), 0x02)
        spin_calls = [c[0] for c in h.calls]
        self.assertIn("AbyssIntro_VictorySpinLong", spin_calls)
        self.assertIn("AbyssIntro_TerminateInteractives", spin_calls)
        self.assertIn("AncillaAdd_VictorySpin", spin_calls)

        # 5. Step 1 (.sword_up): Link idle ($5D=0) -> locks player & arms hold timer $20, SprMiscB -> 2.
        h.call_jsl("Sprite_MakuTree_Long", x=slot, db=0x25)
        self.assertEqual(h.cpu.x, slot)
        self.assertEqual(h.get(SPR_MISCB + slot), 0x02)
        self.assertEqual(h.get(SPR_TIMERA + slot), 0x20)
        self.assertEqual(h.get(BRANDISH_HOLD), 0x01)
        self.assertEqual(h.get(PLAYER_LOCK), 0x01)
        self.assertEqual(h.get(LINK_DAMAGE_LOCK), 0x01)
        self.assertEqual(h.get(SFX2_PORT), 0x2C)

        # 6. Step 2 (.hold): waits while SprTimerA != 0, then saves $9A and starts flash ($20), SprMiscB -> 3.
        h.put(SPR_TIMERA + slot, 0x01)
        h.call_jsl("Sprite_MakuTree_Long", x=slot, db=0x25)
        self.assertEqual(h.get(SPR_MISCB + slot), 0x02)
        h.put(SPR_TIMERA + slot, 0x00)
        h.call_jsl("Sprite_MakuTree_Long", x=slot, db=0x25)
        self.assertEqual(h.get(SPR_MISCB + slot), 0x03)
        self.assertEqual(h.get(SPR_MISCA + slot), 0x2B)
        self.assertEqual(h.get(SPR_TIMERA + slot), 0x20)
        self.assertEqual(h.get(SFX2_PORT), 0x01)

        # 7. Step 3 (.flash): ramps white palette and advances SprMiscB -> 4 with timer $08.
        h.put(SPR_TIMERA + slot, 0x10)
        h.call_jsl("Sprite_MakuTree_Long", x=slot, db=0x25)
        self.assertEqual(h.get(SPR_MISCB + slot), 0x03)
        self.assertEqual(h.get(CGRAM_SUB_C), 0x3F)
        self.assertEqual(h.get(CGRAM_FIXED), 0x30)
        h.put(SPR_TIMERA + slot, 0x00)
        h.call_jsl("Sprite_MakuTree_Long", x=slot, db=0x25)
        self.assertEqual(h.get(SPR_MISCB + slot), 0x04)
        self.assertEqual(h.get(SPR_TIMERA + slot), 0x08)

        # 8. Step 4 (.go): waits for SprTimerA == 0, then copies AbyssIntro_Cache, clears SavedWorld,
        #    resets GBC form, restores Module $08 onto cache room $0150, and clears SprState.
        h.put(SPR_TIMERA + slot, 0x01)
        h.call_jsl("Sprite_MakuTree_Long", x=slot, db=0x25)
        self.assertEqual(h.get(SAVED_WORLD), 0x40)
        self.assertEqual(h.get(MODE), 0x09)

        h.put(SPR_TIMERA + slot, 0x00)
        h.put(SUBMODE, 0x05)
        h.put(SUBSUB, 0x03)
        h.put(CONT_GAME, 0x01)
        h.put(RESPAWN_MODE, 0x01)
        h.put(WORLD_FLAG_MIRROR, 0x40)
        h.call_jsl("Sprite_MakuTree_Long", x=slot, db=0x25)
        self.assertEqual(h.cpu.x, slot)
        self.assertEqual(h.get(SAVED_WORLD), 0x00)
        self.assertEqual(h.get(WORLD_FLAG_MIRROR), 0x00)
        self.assertEqual(h.get(CURRENT_MASK), 0x00)
        self.assertEqual(h.get(LINK_GFX), 0x10)
        self.assertEqual(h.get(MODE), 0x08)
        self.assertEqual(h.get(SUBMODE), 0x00)
        self.assertEqual(h.get(SUBSUB), 0x00)
        self.assertEqual(h.get16(ROOM_ID), ABYSS_INTRO_CACHE_ROOM)
        self.assertEqual(h.get(INIDISPQ), 0x80)
        self.assertEqual(h.get(CGRAM_SUB_C), 0x2B)
        self.assertEqual(h.get(PLAYER_LOCK), 0x00)
        self.assertEqual(h.get(BRANDISH_HOLD), 0x00)
        self.assertEqual(h.get(LINK_DAMAGE_LOCK), 0x00)
        self.assertEqual(h.get(FORCE_SPIN), 0x00)
        self.assertEqual(h.get(SPR_STATE + slot), 0x00)
        # Cached LW $2A coordinates (Y=$0AB0, X=$0530, Area=$002A)
        self.assertEqual(h.get16(OW_CACHE_MIRROR + 0x00), 0x002A)
        self.assertEqual(h.get16(OW_CACHE_MIRROR + 0x08), 0x0AB0)
        self.assertEqual(h.get16(OW_CACHE_MIRROR + 0x0A), 0x0530)

    def test_girl_maku_front_approach_talk_band(self) -> None:
        # Link walking straight up stops with feet at dy=+16 (root tiles block him).
        # The talk band (BoxB+TalkPad = 20) must include that spot; dy=+20 stays far.
        slot = 3
        for feet_dy, dx, want in ((16, 0, [0x0233]), (19, 0, [0x0233]), (20, 0, []),
                                  (16, -67, [0x0233]), (16, 68, [])):
            with self.subTest(feet_dy=feet_dy, dx=dx):
                h = self.make()
                self.addCleanup(h.close)
                self._setup_girl_maku(h, slot=slot)
                h.put(SAVED_WORLD, 0x00)
                h.put(SWORD, 0x01)
                # $04 = $22+8-SprX, $06 = $20+16-SprY; sprite origin is (0x200, 0x200).
                h.set_link_pos(0x0200 + dx - 8, 0x0200 + feet_dy - 16)
                h.put(JOY_NEW_A, 0x80)
                h.call_jsr("GirlMaku_Interact", bank=0x30, x=slot)
                self.assertEqual(h.messages, want)
                # Outside the push-out box (BoxB=8): no drag offsets applied.
                self.assertEqual(h.get16(0x0B7E), 0x0000)

    def test_girl_maku_try_talk_and_return_home_gating(self) -> None:
        slot = 3

        # Missing Abyss lock (SavedWorld=$00): talks but does NOT arm SprMiscE.
        h = self.make()
        self.addCleanup(h.close)
        self._setup_girl_maku(h, slot=slot)
        h.put(SAVED_WORLD, 0x00)
        h.put(SWORD, 0x01)
        h.put(JOY_NEW_A, 0x80)
        h.call_jsr("GirlMaku_Interact", bank=0x30, x=slot)
        self.assertEqual(h.messages, [0x0233])
        self.assertEqual(h.get(SPR_MISCE + slot), 0x00)

        # Missing Sword (Sword=$00, SavedWorld=$40): talks but does NOT arm SprMiscE.
        h = self.make()
        self.addCleanup(h.close)
        self._setup_girl_maku(h, slot=slot)
        h.put(SAVED_WORLD, 0x40)
        h.put(SWORD, 0x00)
        h.put(JOY_NEW_A, 0x80)
        h.call_jsr("GirlMaku_Interact", bank=0x30, x=slot)
        self.assertEqual(h.messages, [0x0233])
        self.assertEqual(h.get(SPR_MISCE + slot), 0x00)

        # Out of range: does not talk and does not arm.
        h = self.make()
        self.addCleanup(h.close)
        self._setup_girl_maku(h, slot=slot)
        h.set_link_pos(0x01F8, 0x0250)
        h.put(JOY_NEW_A, 0x80)
        h.call_jsr("GirlMaku_Interact", bank=0x30, x=slot)
        self.assertEqual(h.messages, [])
        self.assertEqual(h.get(SPR_MISCE + slot), 0x00)

        # Armed SprMiscE=1 cancels cleanly if Sword is lost before dialogue closes.
        h = self.make()
        self.addCleanup(h.close)
        self._setup_girl_maku(h, slot=slot)
        h.put(SPR_MISCE + slot, 0x01)
        h.put(SWORD, 0x00)
        h.put(MODE, 0x09)
        h.call_jsr("GirlMaku_ReturnHome", bank=0x30, x=slot)
        self.assertEqual(h.get(SPR_MISCE + slot), 0x00)
        self.assertEqual(h.get(MODE), 0x09)

        # Direct AbyssIntro_ReturnHome_Step call checks DBR preservation from arbitrary caller bank.
        h = self.make()
        self.addCleanup(h.close)
        h.put(SAVED_WORLD, 0x40)
        h.put(SPR_STATE + slot, 0x09)
        h.put(SPR_MISCB + slot, 0x04)
        h.put(SPR_TIMERA + slot, 0x00)
        h.call_jsl("AbyssIntro_ReturnHome_Step", x=slot, db=0x37)
        self.assertEqual(h.get(SAVED_WORLD), 0x00)
        self.assertEqual(h.get(MODE), 0x08)

    def test_rock_meat_pickup_only_on_lupo_with_glove(self) -> None:
        h = self.make()
        self.addCleanup(h.close)
        slot = 4
        for area in (0xB0, 0xB1, 0xB8, 0xB9, 0x36):
            h.put(AREA_INDEX, area)
            h.put(SPR_ACTION + slot, 0)
            h.call_jsl("Sprite_Collectible_Prep", x=slot)
            self.assertEqual(h.get(SPR_ACTION + slot), 0)
        h.put(AREA_INDEX, 0x5E)
        h.put(SPR_STATE + slot, 9)
        h.call_jsl("Sprite_Collectible_Prep", x=slot)
        self.assertEqual(h.get(SPR_ACTION + slot), 3)
        for glove, contact, count, result, state in (
            (0, True, 4, 4, 9), (1, False, 4, 4, 9),
            (1, True, 4, 5, 0), (2, True, 255, 255, 0),
        ):
            h.put(0x7EF354, glove)
            h.put(0x7EF38F, count)
            h.put(SPR_STATE + slot, 9)
            h.damage_to_player_hit = contact
            h.call_jsl("Sprite_Collectible_Long", x=slot)
            self.assertEqual(h.get(0x7EF38F), result)
            self.assertEqual(h.get(SPR_STATE + slot), state)

    def test_sword_pickup_despawns_cleanly_without_warp_action(self) -> None:
        slot = 4

        # Prep on $58 with no sword equips action 2 (SwordShield) and keeps SprState=9.
        h = self.make()
        self.addCleanup(h.close)
        h.put(AREA_INDEX, 0x58)
        h.put(SWORD, 0x00)
        h.put(SPR_STATE + slot, 0x09)
        h.call_jsl("Sprite_Collectible_Prep", x=slot, db=0x19)
        self.assertEqual(h.get(SPR_ACTION + slot), 0x02)
        self.assertEqual(h.get(SPR_STATE + slot), 0x09)

        # No contact -> item remains alive at SprAction=2, SprState=9.
        h.put(SAVED_WORLD, 0x40)
        h.put(MODE, 0x09)
        h.damage_to_player_hit = False
        h.call_jsl("Sprite_Collectible_Long", x=slot, db=0x19)
        self.assertEqual(h.get(SPR_STATE + slot), 0x09)
        self.assertEqual(h.get(SPR_ACTION + slot), 0x02)
        self.assertEqual(h.received_items, [])

        # Contact -> Link_ReceiveItem(Y=0, $02E9=0), immediate Sword/Shield/slot sync,
        # SprState cleared to 0, SprAction NOT set to 4.
        h.damage_to_player_hit = True
        h.put(ITEM_RECEIPT_FLAG, 0x5A)
        h.put(HUD_REDRAW, 0x00)
        h.call_jsl("Sprite_Collectible_Long", x=slot, db=0x19)
        self.assertEqual(h.received_items, [(0x00, 0x00)])
        self.assertEqual(h.get(SWORD), 0x01)
        self.assertEqual(h.get(SHIELD), 0x01)
        self.assertEqual(h.get(SWORD_STORY_BLADE), 0x01)
        self.assertEqual(h.get(SWORD_SLOT_FLAGS) & 0x80, 0x80)
        self.assertEqual(h.get(HUD_REDRAW), 0x01)
        sync_calls = [c[0] for c in h.calls]
        for expected_fn in (
            "DecompressSwordGraphics_Long",
            "DecompressShieldGraphics_Long",
            "Palettes_Load_Sword_Long",
            "ShieldWorld_SyncBoth",
        ):
            self.assertIn(expected_fn, sync_calls)
        self.assertEqual(h.get(SPR_STATE + slot), 0x00)
        self.assertEqual(h.get(SPR_ACTION + slot), 0x02)
        self.assertNotEqual(h.get(SPR_ACTION + slot), 0x04)
        self.assertEqual(h.get(SAVED_WORLD), 0x40)
        self.assertEqual(h.get(MODE), 0x09)

        # Prep on $58 when sword already owned despawns immediately.
        h.put(SPR_STATE + slot, 0x09)
        h.call_jsl("Sprite_Collectible_Prep", x=slot, db=0x19)
        self.assertEqual(h.get(SPR_STATE + slot), 0x00)

    def test_eon_owl_gates_on_girl_maku_area_5a(self) -> None:
        slot = 5

        # $5A with no sword & EonOwl_SwordTalked clear -> spawns (SprState stays $09).
        h = self.make()
        self.addCleanup(h.close)
        h.put(AREA_INDEX, GIRL_MAKU_AREA)
        h.put(SWORD, 0x00)
        h.put(EON_OWL_FLAGS, 0x00)
        h.put(SPR_STATE + slot, 0x09)
        h.call_jsl("Sprite_EonOwl_Prep", x=slot, db=0x14)
        self.assertEqual(h.get(SPR_STATE + slot), 0x09)

        # $5A with Sword != 0 -> despawns (SprState cleared to $00).
        h.put(SWORD, 0x01)
        h.put(SPR_STATE + slot, 0x09)
        h.call_jsl("Sprite_EonOwl_Prep", x=slot, db=0x14)
        self.assertEqual(h.get(SPR_STATE + slot), 0x00)

        # $5A with EonOwl_SwordTalked already set -> despawns (once per save).
        h.put(SWORD, 0x00)
        h.put(EON_OWL_FLAGS, EON_OWL_SWORD_TALKED)
        h.put(SPR_STATE + slot, 0x09)
        h.call_jsl("Sprite_EonOwl_Prep", x=slot, db=0x14)
        self.assertEqual(h.get(SPR_STATE + slot), 0x00)

        # Legacy map $50 (Owl $0A still placed there until the layout lane moves it
        # to $5A) keeps the same gate: no sword + not talked spawns, otherwise despawns.
        for sword, flags, want in ((0x00, 0x00, 0x09), (0x01, 0x00, 0x00),
                                   (0x00, EON_OWL_SWORD_TALKED, 0x00)):
            with self.subTest(area=0x50, sword=sword, flags=flags):
                h.put(AREA_INDEX, 0x50)
                h.put(SWORD, sword)
                h.put(EON_OWL_FLAGS, flags)
                h.put(SPR_STATE + slot, 0x09)
                h.call_jsl("Sprite_EonOwl_Prep", x=slot, db=0x14)
                self.assertEqual(h.get(SPR_STATE + slot), want)

        # Unrelated map ($2A) is never gated by the sword/talked check.
        h.put(AREA_INDEX, 0x2A)
        h.put(SWORD, 0x01)
        h.put(EON_OWL_FLAGS, EON_OWL_SWORD_TALKED)
        h.put(SPR_STATE + slot, 0x09)
        h.call_jsl("Sprite_EonOwl_Prep", x=slot, db=0x14)
        self.assertEqual(h.get(SPR_STATE + slot), 0x09)

        # Talking to Owl on $5A sets EonOwl_SwordTalked ($02), shows $00E6, and enters fly-away ($02).
        h = self.make()
        self.addCleanup(h.close)
        h.put(AREA_INDEX, GIRL_MAKU_AREA)
        h.put(SPR_STATE + slot, 0x09)
        h.put(SPR_ACTION + slot, 0x00)
        h.set_spr_pos(slot, 0x0200, 0x0200)
        h.set_link_pos(0x0210, 0x0210)  # within !EonOwl_TalkDistance (80 px)
        h.call_jsl("Sprite_EonOwl_Long", x=slot, db=0x14)
        self.assertEqual(h.get(SPR_ACTION + slot), 0x01)
        h.call_jsl("Sprite_EonOwl_Long", x=slot, db=0x14)
        self.assertEqual(h.messages, [0x00E6])
        self.assertEqual(h.get(EON_OWL_FLAGS) & EON_OWL_SWORD_TALKED, EON_OWL_SWORD_TALKED)
        self.assertEqual(h.get(SPR_TIMERA + slot), 0xC0)
        self.assertEqual(h.get(SPR_ACTION + slot), 0x02)

        # On an unrelated map ($2A), EonOwl_IntroDialogue shows $00E6 without setting EonOwl_SwordTalked.
        h = self.make()
        self.addCleanup(h.close)
        h.put(AREA_INDEX, 0x2A)
        h.put(SPR_STATE + slot, 0x09)
        h.put(SPR_ACTION + slot, 0x01)
        h.call_jsl("Sprite_EonOwl_Long", x=slot, db=0x14)
        self.assertEqual(h.messages, [0x00E6])
        self.assertEqual(h.get(EON_OWL_FLAGS), 0x00)

        # Talking on legacy $50 also sets EonOwl_SwordTalked (no respawn loop).
        h = self.make()
        self.addCleanup(h.close)
        h.put(AREA_INDEX, 0x50)
        h.put(SPR_STATE + slot, 0x09)
        h.put(SPR_ACTION + slot, 0x00)
        h.set_spr_pos(slot, 0x0200, 0x0200)
        h.set_link_pos(0x0210, 0x0210)
        h.call_jsl("Sprite_EonOwl_Long", x=slot, db=0x14)
        h.call_jsl("Sprite_EonOwl_Long", x=slot, db=0x14)
        self.assertEqual(h.messages, [0x00E6])
        self.assertEqual(h.get(EON_OWL_FLAGS) & EON_OWL_SWORD_TALKED, EON_OWL_SWORD_TALKED)

    def test_storm_clear_keys_on_saved_world_compiled(self) -> None:
        h = self.make()
        self.addCleanup(h.close)
        h.put(AREA_INDEX, 0x2A)
        h.put(STORY_PROGRESS2, STORY2_PART0_STORM | STORY2_KYDROG_ENCOUNTER)
        h.put(SAVED_WORLD, 0x40)
        h.put(OVERWORLD_MUSIC_CACHE + 0x2A, 0x17)

        # SavedWorld == $40 keeps storm bit set and returns C=0 (storm active).
        h.call_jsl("Part0Storm_CarryClearIfStorm", db=0x02)
        self.assertFalse(h.cpu.c)
        self.assertEqual(h.get(STORY_PROGRESS2) & STORY2_PART0_STORM, STORY2_PART0_STORM)
        self.assertEqual(h.get(OVERWORLD_MUSIC_CACHE + 0x2A), 0x17)

        # SavedWorld == $00 (after Girl Maku return home) clears storm bit & rain nibble, C=1.
        h.put(SAVED_WORLD, 0x00)
        h.call_jsl("Part0Storm_CarryClearIfStorm", db=0x02)
        self.assertTrue(h.cpu.c)
        self.assertEqual(h.get(STORY_PROGRESS2) & STORY2_PART0_STORM, 0x00)
        self.assertEqual(h.get(OVERWORLD_MUSIC_CACHE + 0x2A), 0x07)

    def test_sword_tier_menu_names_and_empty_guard_compiled(self) -> None:
        tile_to_char = {
            0x2550: "A", 0x2551: "B", 0x2552: "C", 0x2553: "D", 0x2554: "E",
            0x2555: "F", 0x2556: "G", 0x2557: "H", 0x2558: "I", 0x255A: "K",
            0x255B: "L", 0x255C: "M", 0x255D: "N", 0x255E: "O", 0x2561: "R",
            0x2562: "S", 0x2563: "T", 0x2564: "U", 0x2566: "W", 0x20F5: "_",
        }
        # 1. master's labels (Menu/menu_sword_slots.asm, unchanged by this lane):
        #    1=FIGHTER_SWORD_, 2-3=MEADOW_BLADE__, 4=MASTER_SWORD__.
        for sb, want in (
            (1, "FIGHTER_SWORD_"),
            (2, "MEADOW_BLADE__"),
            (3, "MEADOW_BLADE__"),
            (4, "MASTER_SWORD__"),
        ):
            with self.subTest(story_blade=sb):
                h = self.make()
                self.addCleanup(h.close)
                h.put(SWORD_STORY_BLADE, sb)
                h.put(SWORD_SLOT_FLAGS, 0x80)
                h.call_jsl("SwordSlots_Name", x=0x30, db=0x2D)
                got = "".join(tile_to_char[h.get16(0x7E1692 + i * 2)] for i in range(14))
                self.assertEqual(got, want)

        # 2. Unarmed (Sword=0) blocks both sword slots cleanly without corrupting stack/select.
        for slot in (24, 25):
            h = self.make()
            self.addCleanup(h.close)
            h.put(SWORD, 0x00)
            h.put(SWORD_STORY_BLADE, 0x01)
            h.put(SWORD_SLOT_FLAGS, 0x81)
            h.call_jsl("SwordSlots_Variant", a=slot, db=0x2D)
            self.assertEqual(h.cpu.a & 0xFF, 0x00)
            h.call_jsl("SwordSlots_Select", a=slot, db=0x2D)
            self.assertEqual(h.get(SWORD), 0x00)

    def test_abyss_return_vortex_6c_lifecycle_hooks_present(self) -> None:
        # Runtime 65816 LakeSnes coverage for $6C lives in Tests/test_special_ow_quality.py.
        vortex = (ROOT / "Overworld/special_overworld_quality.asm").read_text(encoding="utf-8")
        for sym in (
            "AbyssVortex_CaptureOrigin:",
            "SpecialOverworld_ReinitWarpVortex:",
            "AbyssVortex_Sprite6CWorldCheck:",
            "AbyssVortex_ConsumeOnEnter:",
        ):
            self.assertIn(sym, vortex)


if __name__ == "__main__":
    unittest.main()

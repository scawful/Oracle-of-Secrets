#!/usr/bin/env python3
"""Compiled 65816 LakeSNES & audio-calibration test suite for Ocarina Cooldown & 6-Song Quests.

Verifies:
  1. Exact Bank $1A SPC700 duration calibration: Ocarina_CooldownTable[0..5] strictly
     outlasts every song's real SPC700 tick duration (+ >= 5 NTSC-frame release tail)
     so cross-channel SFX1/SFX2/SFX3 overlap and InitSFX1 Voice-7 dual ownership
     (spc.asm:2447-2486) cannot occur.
  2. Allocation contract registration for SongBits ($7EF3B1), Ocarina WRAM ($7EC9DD-$7EC9DF),
     and Bank $6A engine slice ($6AA000-$6AAFFF).
  3. Live LakeSNES 65816 hardware proof (runs on standalone real-ASM build by default,
     OR directly against a full 4 MiB compiled ROM when OOS_FULL_ROM / OOS_FULL_SYM are set):
     - Per-song cooldown lockout (160/168/134/188/136/170 frames), $03F0=$80 fresh-cast
       contract (Garo/VillageDog), frame-1 decrement to $7F, cross-channel quick-switch
       blocking during cooldown, and immediate clean playback upon expiry.
     - Unequipped item / mask swap mid-song still completes cooldown & restores BGM ($F3).
     - Damage knockback ($4D=$01) releases flute hold ($03F0/$3A bit 6) immediately while
       preserving audio cooldown & $F3 restore; external $03F0 zeroing never wraps $00->$FF.
     - Area/room/file-load/Soaring transitions (ResetOcarinaFlag / Ocarina_ResetState_Long)
       clear cooldown and restore BGM ($F3) for immediate zero-softlock replay.
     - Refused-song audio leak fixes: refused Epona never leaks SFX1.$1B ($012D==0),
       refused Storms clears SongFlag/cooldown/ducking, active LW Travel Bird ignores replay.
     - Complete 6-song quest grant suite + Sky Soaring + out-of-order SongBits ($7EF3B1)
       monotonicity & legacy-save migration (Epona/Ranch Girl, Healing/Mask Salesman
       auto-grant fix, Storms/Windmill Guy SongFlag==1 trigger, Soaring/Kaepora without
       skipping Storms, Time/Maple Rm $000F, Secrets/Librarian Rm $0107, Sky Soaring).
"""
from __future__ import annotations

import ctypes as C
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

TESTS_DIR = Path(__file__).resolve().parent
ROOT = TESTS_DIR.parent
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))

from d4_compiled_fight_check import Cpu  # noqa: E402
from test_sfx_ocarina_hotfixes import (  # noqa: E402
    TICK_MS,
    assemble_ocarina_bank1a,
    decode_sfx_stream,
)

NTSC_FRAME_MS = 1000.0 / 60.0988138974405  # 16.63926 ms/frame

# WRAM / SRAM constants
DP_INDOORS = 0x001B
DP_Y_HOLD = 0x003A
DP_LINK_RECOIL = 0x004D
DP_OW_AREA = 0x008A
DP_JOY1_NEW = 0x00F4
DP_SONG_FLAG = 0x00FE

WRAM_MUSIC_CMD = 0x7E012C
WRAM_SFX1 = 0x7E012D
WRAM_SFX2 = 0x7E012E
WRAM_SFX3 = 0x7E012F
WRAM_CURRENT_SONG = 0x7E030F
WRAM_FLUTE_TIMER = 0x7E03F0
WRAM_SUBSCREEN_AREA = 0x7E040A
WRAM_ANCILLA_ID = 0x7E0C4A
WRAM_SPR_ACTION = 0x7E0D80
WRAM_SPR_STATE = 0x7E0DD0
WRAM_SPR_TIMER_A = 0x7E0DF0
WRAM_SPR_MISCD = 0x7E0E90
WRAM_SPR_MISCE = 0x7E0EB0
WRAM_DIALOG_CHOICE = 0x7E1CE8
WRAM_OCARINA_COOLDOWN = 0x7EC9DD
WRAM_OCARINA_BGM_DUCKED = 0x7EC9DE
WRAM_OCARINA_ACTIVE_SONG = 0x7EC9DF
WRAM_RAIN_FLAG = 0x7EE00E

SRAM_FLUTE = 0x7EF34C
SRAM_SCROLLS = 0x7EF398
SRAM_SAVED_SONG = 0x7EF3AB
SRAM_SONG_BITS = 0x7EF3B1
SRAM_SKY_SOARING = 0x7EF3B2
SRAM_SCROLLS_FOUND = 0x7EF3BF
SRAM_SIDEQUEST2 = 0x7EF3D8
SRAM_DREAMS = 0x7EF410

# Vanilla stub targets
ADDR_LINK_RECEIVE_ITEM = 0x0791B3
ADDR_PLAYER_DO_SFX2 = 0x078028
ADDR_CHECK_NEW_Y = 0x07B073
ADDR_ADD_TRAVEL_BIRD = 0x0994FE
ADDR_RELOAD_OVERLAY = 0x02B1F4
ADDR_SPRITE_SHOW_SOLICITED = 0x05E1A7
ADDR_SPRITE_SHOW_UNCOND = 0x05E219
ADDR_SPRITE_CANT_PASS = 0x1EF4F3

EXPECTED_COOLDOWNS = {
    1: 160,  # Healing  (280 ticks = 153.85f)
    2: 168,  # Storms   (294 ticks = 161.55f)
    3: 134,  # Soaring  (230 ticks = 126.38f)
    4: 194,  # Time     (340 ticks = 186.82f)
    5: 136,  # Secrets  (232 ticks = 127.48f)
    6: 170,  # Epona    (296 ticks = 162.64f)
}


def lorom_pc(addr: int) -> int:
    return (((addr >> 16) & 0x7F) << 15) | (addr & 0x7FFF)


def find_lakesnes() -> Path | None:
    env = os.environ.get("OOS_LAKESNES")
    cands = [Path(env)] if env else []
    cands.extend([
        ROOT.parent / "lakesnes",
        ROOT.parent.parent / "lakesnes",
        Path("/Users/scawful/src/hobby/lakesnes"),
    ])
    for cand in cands:
        if (cand / "snes" / "cpu.c").is_file():
            return cand
    return None


def find_asar() -> str:
    found = os.environ.get("ASAR_BIN") or shutil.which("asar") or shutil.which("z3asm")
    if found:
        return found
    fb = Path("/Users/scawful/src/third_party/asar-repo/build/asar/bin/asar")
    if fb.is_file():
        return str(fb)
    raise AssertionError("asar binary required")


def parse_sym(sym_path: Path) -> dict[str, int]:
    labels: dict[str, int] = {}
    for line in sym_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        m = re.match(r"^([0-9A-Fa-f]{2}):([0-9A-Fa-f]{4})\s+(\S+)$", line.strip())
        if m and ":" not in m.group(3):
            labels[m.group(3)] = (int(m.group(1), 16) << 16) | int(m.group(2), 16)
    return labels


_LIB = None
_LIB_TMP = None


def get_lakesnes_lib() -> C.CDLL:
    global _LIB, _LIB_TMP
    if _LIB is not None:
        return _LIB
    src = find_lakesnes()
    if src is None:
        raise AssertionError("LakeSNES source tree not found")
    _LIB_TMP = tempfile.TemporaryDirectory(prefix="oos-ocarina-lakesnes-")
    so_path = Path(_LIB_TMP.name) / "libcpu.dylib"
    subprocess.run(
        [
            "cc", "-shared", "-fPIC", "-O2",
            str(src / "snes" / "cpu.c"),
            str(src / "snes" / "statehandler.c"),
            "-o", str(so_path),
        ],
        check=True,
    )
    lib = C.CDLL(str(so_path))
    lib.cpu_init.argtypes = [C.c_void_p, C.c_void_p, C.c_void_p, C.c_void_p]
    lib.cpu_init.restype = C.POINTER(Cpu)
    lib.cpu_runOpcode.argtypes = [C.POINTER(Cpu)]
    lib.cpu_runOpcode.restype = C.c_int
    _LIB = lib
    return lib


def build_standalone_test_rom() -> tuple[bytes, dict[str, int]]:
    """Assemble real production Ocarina & Song Quest ASM into a standalone test ROM."""
    asm = r"""
lorom
incsrc "Util/macros.asm"
incsrc "Config/module_flags.asm"
incsrc "Config/feature_flags.asm"
!DISABLE_ITEMS = 0
!DISABLE_SPRITES = 0
!DISABLE_MASKS = 0
!ENABLE_HORSE_FORM = 1
!ENABLE_HORSE_PARK_ANYWHERE = 1
!ENABLE_OCARINA_SONG_TINT = 0
!ENABLE_SKY_OVERWORLD_ROUTE = 1
!SKY_WATCH_LOG_GARRISON_HELPER = 1
!SPECIAL_OVERWORLD_NATIVE = 0
!LOG_ITEMS = 0

incsrc "Core/structs.asm"
incsrc "Core/ram.asm"
namespace Oracle
{
incsrc "Core/sram.asm"
incsrc "Core/symbols.asm"
incsrc "Core/sprite_macros.asm"
incsrc "Sprites/sprite_registry_ids.asm"

!OCARINA_SONGS_ENGINE_INCLUDED = 1
incsrc "Items/ocarina_songs_engine.asm"

; Vanilla JumpTableLocal at $008781
org $008781
  db $84,$03,$7A,$84,$00,$C2,$30,$29,$FF,$00,$0A,$A8,$68,$85,$01,$C8,$B7,$00,$85,$00,$E2,$30,$A4,$03,$DC,$00,$00

; Stubs for external vanilla/other-module routines (intercepted by LakeSNES)
AbyssSoaring_Open = $3AFE00
SpecialSoaring_Open = $3AFE04
HorseCall_Long = $3AFE08
Link_TransformMoosh = $3AFE0C
MagicBean_WaterCurrentSpot_Long = $3AFE10
ColorSubEffect_green = $3AFE20
Sprite_CheckActive = $3AFE30
Sprite_Move = $3AFE40
SpriteDraw_RaceGameLady = $3AFE44
RanchGirl_SellMilk_Long = $3AFE48
DreamFX_Run = $3AFE50
!DreamPower_WakeLive = $BEEF
Player_DoSfx2 = $078028
Link_CheckNewY_ButtonPress = $07B073
Link_ReceiveItem = $0791B3
Sprite_CheckIfActive_Bank1A = $1AF954
"""
    # Extract verbatim production sections from Items/ocarina.asm (LinkItem_NewFlute,
    # Ocarina_Sfx2AndRestoreDuck, Ocarina_RestoreBgmDuck_Long, OcarinaEffect_SummonStorms,
    # ResetOcarinaFlag, UpdateFluteSong_Long, Ocarina_SongLearned_Long, Ocarina_ValidSong_Long,
    # OcarinaEffect_Epona) plus Items/song_secrets_stone.asm (OcarinaEffect_Secrets) and
    # Items/sky_watch_log.asm (SkyWatchLog_GrantFromGarrisonOwl).
    ocarina_src = (ROOT / "Items" / "ocarina.asm").read_text(encoding="utf-8")
    flute_chunk = ocarina_src[ocarina_src.index("ReturnFromFluteHook:") : ocarina_src.index("Link_HandleCardinalCollision_Long:")]
    restore_chunk = ocarina_src[ocarina_src.index("Ocarina_RestoreBgmDuck_Near:") : ocarina_src.index("; Dungeons/hot_floor.asm")]
    storms_chunk = ocarina_src[ocarina_src.index("OcarinaEffect_SummonStorms:") : ocarina_src.index("PlayThunderAndRain:")]
    reset_to_epona = ocarina_src[ocarina_src.index("ResetOcarinaFlag:") : ocarina_src.index('incsrc "Items/song_secrets_stone.asm"')]

    secrets_src = (ROOT / "Items" / "song_secrets_stone.asm").read_text(encoding="utf-8")
    secrets_chunk = secrets_src[secrets_src.index("!Secrets_Tag =") : secrets_src.index("; Native room-tag")]

    sky_src = (ROOT / "Items" / "sky_watch_log.asm").read_text(encoding="utf-8")
    sky_chunk = sky_src[sky_src.index("if defined(\"ENABLE_SKY_OVERWORLD_ROUTE\")") :]

    # Extract NPC quest handlers verbatim from production ASM
    ranch_src = (ROOT / "Sprites" / "NPCs" / "ranch_girl.asm").read_text(encoding="utf-8")
    ranch_chunk = ranch_src[ranch_src.index("RanchGirl_Message:") : ranch_src.index("pushpc")]

    ms_src = (ROOT / "Sprites" / "NPCs" / "mask_salesman.asm").read_text(encoding="utf-8")
    ms_chunk = ms_src[ms_src.index("InquiryHandler:") : ms_src.index("  ; 0x05 - Offer Stone Mask")]

    wg_src = (ROOT / "Sprites" / "NPCs" / "windmill_guy.asm").read_text(encoding="utf-8")
    wg_chunk = wg_src[wg_src.index("Sprite_WindmillGuy_Main:") : wg_src.index("; =========================================================\n; Room $00C9")]

    owl_src = (ROOT / "Sprites" / "NPCs" / "eon_owl.asm").read_text(encoding="utf-8")
    owl_kaepora = owl_src[owl_src.index("KaeporaGaebora_Respond:") : owl_src.index("FlyAwaySpeed =")]
    owl_garrison = owl_src[owl_src.index("!EonOwl_Garrison_SoaringMsg") :]

    maple_src = (ROOT / "Sprites" / "NPCs" / "maple.asm").read_text(encoding="utf-8")
    maple_chunk = maple_src[maple_src.index("!DreamMsg_WisdomNarration") : maple_src.index("Sprite_PutLinkToSleep:")]

    mermaid_src = (ROOT / "Sprites" / "NPCs" / "mermaid.asm").read_text(encoding="utf-8")
    lib_chunk = mermaid_src[mermaid_src.index("  ; Song of Secrets quest grant") : mermaid_src.index("Sprite_Mermaid_Draw:")]
    # Strip trailing unmatched `}` closing Sprite_Mermaid_Main around LibrarianHandler
    lib_chunk = lib_chunk.replace("    }\r\n  }\r\n}\r\n\r\nLibrarian_CheckForAllMaps:", "    }\r\n  }\r\n\r\nLibrarian_CheckForAllMaps:")
    lib_chunk = lib_chunk.replace("    }\n  }\n}\n\nLibrarian_CheckForAllMaps:", "    }\n  }\n\nLibrarian_CheckForAllMaps:")

    full_asm = (
        asm
        + "\nAddTravelBird = $0994FE\nAddWeathervaneExplosion = $098D11\n"
        + "Overworld_ReloadSubscreenOverlayAndAdvance_long = $02B1F4\n"
        + "org $07FB00\n"
        + flute_chunk
        + "\n"
        + restore_chunk
        + "\norg $2B8000\n"
        + storms_chunk
        + "\n"
        + reset_to_epona
        + "\n"
        + secrets_chunk
        + "\n"
        + sky_chunk
        + "\norg $308000\n"
        + ranch_chunk
        + "\nSprite_MaskSalesman_Main:\n{\n  LDA.w SprAction, X\n  JSL JumpTableLocal\n"
        + "  dw InquiryHandler, NoOcarina, HasOcarina, TeachLinkSong\n"
        + "  dw DummyAction, DummyAction, DummyAction, DummyAction\n"
        + ms_chunk
        + "\n  DummyAction:\n  RTS\n}\n"
        + wg_chunk
        + "\n"
        + owl_kaepora
        + "\n"
        + owl_garrison
        + "\nSprite_PutLinkToSleep:\n  RTS\nLink_HandleDreams:\n  RTS\n"
        + maple_chunk
        + "\n"
        + lib_chunk
        + "\norg $3AFE80\n"
        + "Weather_IsAmbientRainHere_Long:\n  CLC\n  RTL\n"
        + "Weather_OnSongDismiss:\nWeather_OnSongSummon:\n  RTL\n"
        + "Weather_CanSummonHere:\n"
        + "  LDA.w $8A\n"
        + "  CMP.b #$05 : BEQ .deny\n"
        + "  CMP.b #$06 : BEQ .deny\n"
        + "  CMP.b #$07 : BEQ .deny\n"
        + "  CMP.b #$10 : BEQ .deny\n"
        + "  CMP.b #$18 : BEQ .deny\n"
        + "  CMP.b #$28 : BEQ .deny\n"
        + "  CMP.b #$29 : BEQ .deny\n"
        + "  CMP.b #$2E : BEQ .deny\n"
        + "  CMP.b #$2F : BEQ .deny\n"
        + "  SEC\n  RTL\n.deny\n  CLC\n  RTL\n"
        + "\n}\n"
    )

    with tempfile.TemporaryDirectory(prefix="oos-ocarina-harness-") as td_str:
        td = Path(td_str)
        src_path = td / "ocarina_harness.asm"
        rom_path = td / "ocarina_harness.sfc"
        sym_path = td / "ocarina_harness.sym"
        src_path.write_text(full_asm, encoding="utf-8")
        rom_path.write_bytes(b"\x00" * 0x400000)
        res = subprocess.run(
            [
                find_asar(), "--no-title-check", "--fix-checksum=off",
                "-I" + str(ROOT),
                "--symbols=wla", f"--symbols-path={sym_path}",
                str(src_path), str(rom_path),
            ],
            cwd=str(ROOT), capture_output=True, text=True,
        )
        assert res.returncode == 0, f"asar failed:\n{res.stdout}\n{res.stderr}"
        return rom_path.read_bytes(), parse_sym(sym_path)


class LakeSnesCpu:
    """Deterministic 65816 executor backed by real LakeSNES snes/cpu.c."""

    def __init__(self, lib: C.CDLL, rom: bytes, labels: dict[str, int]):
        self.lib = lib
        self.rom = rom
        self.labels = labels
        self.ram = bytearray(0x20000)
        self.stubs: dict[int, tuple[str, object | None, bool]] = {}
        self.calls: list[str] = []
        self.msgs: list[int] = []
        self.sfx2_calls: list[int] = []
        self._r_cb = C.CFUNCTYPE(C.c_uint8, C.c_void_p, C.c_uint32)(self._read)
        self._w_cb = C.CFUNCTYPE(None, C.c_void_p, C.c_uint32, C.c_uint8)(self._write)
        self._i_cb = C.CFUNCTYPE(None, C.c_void_p, C.c_bool)(lambda _, __: None)
        self.p = lib.cpu_init(None, self._r_cb, self._w_cb, self._i_cb)
        self.cpu = self.p.contents
        self.reset()

    def close(self) -> None:
        if self.p:
            self.lib.cpu_free(self.p)
            self.p = None

    def sym(self, name: str) -> int:
        for cand in (f"Oracle_{name}", name):
            if cand in self.labels:
                return self.labels[cand]
        raise KeyError(name)

    def clear(self) -> None:
        self.ram[:] = b"\x00" * len(self.ram)
        self.calls.clear()
        self.msgs.clear()
        self.sfx2_calls.clear()
        self.stubs.clear()

    def reset(self, db: int = 0x00, m8: bool = True, x8: bool = True) -> None:
        for f in ("c", "z", "v", "n", "i", "d", "e", "waiting", "stopped",
                  "irqWanted", "nmiWanted", "intWanted", "resetWanted"):
            setattr(self.cpu, f, False)
        self.cpu.mf = m8
        self.cpu.xf = x8
        self.cpu.dp = 0
        self.cpu.db = db
        self.cpu.a = 0
        self.cpu.x = 0
        self.cpu.y = 0
        self.cpu.sp = 0x01FF

    def get(self, a: int) -> int:
        bank, lo = (a >> 16) & 0xFF, a & 0xFFFF
        if bank in (0x7E, 0x7F):
            return self.ram[a - 0x7E0000]
        if (bank & 0x7F) < 0x40 and lo < 0x2000:
            return self.ram[lo]
        raise ValueError(f"Non-WRAM read ${a:06X}")

    def put(self, a: int, v: int) -> None:
        bank, lo = (a >> 16) & 0xFF, a & 0xFFFF
        if bank in (0x7E, 0x7F):
            self.ram[a - 0x7E0000] = v & 0xFF
        elif (bank & 0x7F) < 0x40 and lo < 0x2000:
            self.ram[lo] = v & 0xFF
        else:
            raise ValueError(f"Non-WRAM write ${a:06X}")

    def stub(self, target: int, name: str, handler=None, rts: bool = False) -> None:
        self.stubs[target] = (name, handler, rts)

    def _read(self, _, a: int) -> int:
        if a in self.stubs:
            name, handler, is_rts = self.stubs[a]
            # LakeSNES snes/cpu.c post-increments cpu->pc before calling cpu_read
            if self.cpu.k == ((a >> 16) & 0xFF) and self.cpu.pc == ((a + 1) & 0xFFFF):
                self.calls.append(name)
                if handler is not None:
                    handler(self)
            return 0x60 if is_rts else 0x6B
        bank, lo = (a >> 16) & 0xFF, a & 0xFFFF
        if bank in (0x7E, 0x7F):
            return self.ram[a - 0x7E0000]
        if (bank & 0x7F) < 0x40 and lo < 0x2000:
            return self.ram[lo]
        if lo >= 0x8000:
            pc = lorom_pc(a)
            if 0 <= pc < len(self.rom):
                return self.rom[pc]
        return 0

    def _write(self, _, a: int, v: int) -> None:
        bank, lo = (a >> 16) & 0xFF, a & 0xFFFF
        if bank in (0x7E, 0x7F):
            self.ram[a - 0x7E0000] = v & 0xFF
        elif (bank & 0x7F) < 0x40 and lo < 0x2000:
            self.ram[lo] = v & 0xFF

    def call_jsl(self, target: int, *, a: int = 0, x: int = 0, y: int = 0,
                 db: int = 0x00, m8: bool = True, x8: bool = True, max_ops: int = 5000) -> None:
        self.reset(db=db, m8=m8, x8=x8)
        self.cpu.a, self.cpu.x, self.cpu.y = a, x, y
        # Push sentinel 24-bit return $00:0000 - 1 => $00:FFFF
        self.put(0x01FF, 0x00)
        self.put(0x01FE, 0xFF)
        self.put(0x01FD, 0xFE)
        self.cpu.sp = 0x01FC
        self.cpu.k = (target >> 16) & 0xFF
        self.cpu.pc = target & 0xFFFF
        for _ in range(max_ops):
            if self.cpu.k == 0x00 and self.cpu.pc == 0xFFFF:
                return
            self.lib.cpu_runOpcode(self.p)
        raise AssertionError(f"JSL ${target:06X} did not return within {max_ops} ops (at ${self.cpu.k:02X}:{self.cpu.pc:04X})")

    def call_jsr(self, target: int, *, a: int = 0, x: int = 0, y: int = 0,
                 db: int | None = None, m8: bool = True, x8: bool = True, max_ops: int = 5000) -> None:
        bank = (target >> 16) & 0xFF
        self.reset(db=bank if db is None else db, m8=m8, x8=x8)
        self.cpu.a, self.cpu.x, self.cpu.y = a, x, y
        # Push sentinel 16-bit return $FFFF - 1 => $FFFE
        self.put(0x01FF, 0xFF)
        self.put(0x01FE, 0xFE)
        self.cpu.sp = 0x01FD
        self.cpu.k = bank
        self.cpu.pc = target & 0xFFFF
        for _ in range(max_ops):
            if self.cpu.k == bank and self.cpu.pc == 0xFFFF:
                return
            self.lib.cpu_runOpcode(self.p)
        raise AssertionError(f"JSR ${target:06X} did not return within {max_ops} ops (at ${self.cpu.k:02X}:{self.cpu.pc:04X})")


class TestOcarinaAudioCalibrationAndContracts(unittest.TestCase):
    def test_cooldown_table_strictly_outlasts_all_six_spc700_melodies(self) -> None:
        rom1a, labels1a = assemble_ocarina_bank1a()
        stream_specs = [
            (1, "Song_of_Healing", labels1a["Song_of_Healing"]),
            (2, "Song_of_Storms", labels1a["Song_of_Storms"]),
            (3, "Song_of_Soaring", labels1a["Song_of_Soaring"]),
            (4, "Song_of_Time", labels1a["Song_of_Time"]),
            (5, "Song_of_Secrets", labels1a["Song_of_Secrets"]),
            (6, "Epona_Song", labels1a["Epona_Song"]),
        ]
        engine_src = (ROOT / "Items" / "ocarina_songs_engine.asm").read_text(encoding="utf-8")
        m = re.search(r"Ocarina_CooldownTable:\s*\n\s*db\s+([0-9,\s]+)", engine_src)
        self.assertIsNotNone(m, "Ocarina_CooldownTable not found")
        table = [int(v.strip()) for v in m.group(1).split(",")]
        self.assertEqual(len(table), 6)

        for song_id, name, addr in stream_specs:
            decoded = decode_sfx_stream(rom1a, addr)
            exact_frames = (decoded["total_ticks"] * TICK_MS) / NTSC_FRAME_MS
            cooldown = table[song_id - 1]
            self.assertEqual(cooldown, EXPECTED_COOLDOWNS[song_id], name)
            self.assertGreaterEqual(
                cooldown,
                math.ceil(exact_frames) + 5,
                f"{name}: cooldown {cooldown}f must exceed {exact_frames:.2f}f + 5f tail",
            )
            self.assertLessEqual(cooldown, 200, f"{name}: cooldown {cooldown}f excessively long")

    def test_allocation_ownership_ledger_has_songbits_wram_and_bank6a_claims(self) -> None:
        ledger = json.loads((ROOT / "Config" / "allocation_ownership.json").read_text(encoding="utf-8"))
        by_id = {c["id"]: c for c in ledger["claims"]}
        self.assertEqual((by_id["SongBits"]["base"], by_id["SongBits"]["size"]), (0x7EF3B1, 1))
        self.assertEqual(
            (by_id["ocarina_cooldown_state"]["base"], by_id["ocarina_cooldown_state"]["size"]),
            (0x7EC9DD, 3),
        )
        self.assertEqual(
            (by_id["ocarina_songs_engine_bank6a"]["base"], by_id["ocarina_songs_engine_bank6a"]["size"]),
            (0x6AA000, 4096),
        )


class TestOcarinaCooldownAndGrantsCompiled(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.lib = get_lakesnes_lib()
        full_rom = os.environ.get("OOS_FULL_ROM")
        full_sym = os.environ.get("OOS_FULL_SYM")
        if full_rom and full_sym:
            cls.rom = Path(full_rom).read_bytes()
            cls.labels = parse_sym(Path(full_sym))
            cls.mode = "full-rom"
        else:
            cls.rom, cls.labels = build_standalone_test_rom()
            cls.mode = "standalone-real-asm"

    def new_cpu(self) -> LakeSnesCpu:
        return LakeSnesCpu(self.lib, self.rom, self.labels)

    def _wire_flute_stubs(self, c: LakeSnesCpu, *, y_pressed: list[bool],
                          horse_accept: list[bool] | None = None) -> None:
        def _check_y(cpu: LakeSnesCpu) -> None:
            if y_pressed[0]:
                cpu.put(DP_Y_HOLD, cpu.get(DP_Y_HOLD) | 0x40)
                cpu.cpu.c = True
            else:
                cpu.cpu.c = False

        c.stub(ADDR_CHECK_NEW_Y, "CheckNewY", _check_y, rts=True)
        c.stub(ADDR_PLAYER_DO_SFX2, "PlayerDoSfx2", lambda cpu: c.sfx2_calls.append(cpu.cpu.a & 0xFF), rts=True)
        c.stub(ADDR_RELOAD_OVERLAY, "ReloadOverlay")
        c.stub(ADDR_ADD_TRAVEL_BIRD, "AddTravelBird")
        c.stub(c.sym("Link_TransformMoosh"), "TransformMoosh")
        c.stub(c.sym("HorseCall_Long"), "HorseCall",
               lambda cpu: setattr(cpu.cpu, "c", bool(horse_accept and horse_accept[0])))
        if "Oracle_MagicBean_WaterCurrentSpot_Long" in c.labels or "MagicBean_WaterCurrentSpot_Long" in c.labels:
            c.stub(c.sym("MagicBean_WaterCurrentSpot_Long"), "MagicBeanWater")

    def _is_song_learned(self, c: LakeSnesCpu, song: int) -> bool:
        c.call_jsl(c.sym("Ocarina_SongLearned_Long"), a=song, db=0x2D)
        return bool(c.cpu.c)

    # ------------------------------------------------------------------
    # Part A: Audio Cooldown, Cross-Channel Protection, Knockback & Resets
    # ------------------------------------------------------------------
    def test_01_per_song_cooldown_blocks_rapid_mash_and_cross_channel_switch(self) -> None:
        c = self.new_cpu()
        try:
            song_sfx = {
                1: (WRAM_SFX2, 0x13),
                2: (WRAM_SFX2, 0x2F),
                3: (WRAM_SFX2, 0x3E),
                4: (WRAM_SFX3, 0x27),
                5: (WRAM_SFX1, 0x19),
                6: (WRAM_SFX1, 0x1B),
            }
            for song_id, (sfx_addr, sfx_val) in song_sfx.items():
                with self.subTest(song=song_id, mode=self.mode):
                    c.clear()
                    y_pressed = [True]
                    self._wire_flute_stubs(c, y_pressed=y_pressed, horse_accept=[True])
                    c.put(SRAM_FLUTE, 0x07)
                    c.put(SRAM_SONG_BITS, 0xBF)          # All 6 songs learned
                    c.put(SRAM_SIDEQUEST2, 0x02)         # Epona learned
                    c.put(0x7EF412, 0x01)                # TravelSpotsVisited = 1 (LW Soaring)
                    c.put(DP_INDOORS, 0x00)
                    c.put(DP_OW_AREA, 0x23)              # Wayward Village (allows all songs)
                    c.put(WRAM_CURRENT_SONG, song_id)
                    c.put(SRAM_SAVED_SONG, song_id)

                    # Frame 0: Cast song
                    c.call_jsr(c.sym("LinkItem_NewFlute"), db=0x07)
                    self.assertEqual(c.get(WRAM_FLUTE_TIMER), 0x80, "Must set $03F0=$80 on cast frame (Garo/Dog contract)")
                    self.assertEqual(c.get(WRAM_OCARINA_COOLDOWN), EXPECTED_COOLDOWNS[song_id])
                    self.assertEqual(c.get(WRAM_OCARINA_ACTIVE_SONG), song_id)
                    self.assertEqual(c.get(WRAM_OCARINA_BGM_DUCKED), 0x01)
                    self.assertEqual(c.get(WRAM_MUSIC_CMD), 0xF2, "BGM must duck to $F2 on cast")
                    self.assertEqual(c.get(sfx_addr), sfx_val, f"Song {song_id} must emit expected SFX")

                    # Clear NMI-consumed queues to detect any illegal re-trigger
                    for q in (WRAM_MUSIC_CMD, WRAM_SFX1, WRAM_SFX2, WRAM_SFX3):
                        c.put(q, 0x00)

                    # Frame 1: tick via LinkMain_FrameHook -> $03F0 must drop to $7F immediately
                    c.call_jsl(c.sym("Ocarina_FrameTick_Long"), db=0x07)
                    self.assertEqual(c.get(WRAM_FLUTE_TIMER), 0x7F)
                    self.assertEqual(c.get(WRAM_OCARINA_COOLDOWN), EXPECTED_COOLDOWNS[song_id] - 1)

                    # Advance through entire cooldown window, attempting rapid replay &
                    # cross-channel song switching (e.g. SFX2 -> SFX1 Secrets/Epona -> SFX3 Time)
                    total = EXPECTED_COOLDOWNS[song_id]
                    for frame in range(2, total):
                        c.call_jsl(c.sym("Ocarina_FrameTick_Long"), db=0x07)
                        if frame in (10, 60, 128, 130, total - 1):
                            # Switch to a song on a DIFFERENT SPC700 channel and mash Y!
                            alt_song = 5 if song_id in (1, 2, 3, 4) else 4
                            c.put(WRAM_CURRENT_SONG, alt_song)
                            c.put(SRAM_SAVED_SONG, alt_song)
                            y_pressed[0] = True
                            c.call_jsr(c.sym("LinkItem_NewFlute"), db=0x07)
                            self.assertEqual(c.get(WRAM_SFX1), 0x00, f"Cross-channel SFX1 leaked on frame {frame}")
                            self.assertEqual(c.get(WRAM_SFX2), 0x00, f"Cross-channel SFX2 leaked on frame {frame}")
                            self.assertEqual(c.get(WRAM_SFX3), 0x00, f"Cross-channel SFX3 leaked on frame {frame}")
                            self.assertEqual(c.get(WRAM_MUSIC_CMD), 0x00, f"Premature BGM restore on frame {frame}")
                            if frame >= 128:
                                # Post-flute-hold debounce must cleanly release $3A bit 6
                                self.assertEqual(c.get(DP_Y_HOLD) & 0x40, 0x00)

                    # Exact expiry frame: cooldown hits 0 and BGM restores ($F3)
                    c.call_jsl(c.sym("Ocarina_FrameTick_Long"), db=0x07)
                    self.assertEqual(c.get(WRAM_OCARINA_COOLDOWN), 0x00)
                    self.assertEqual(c.get(WRAM_OCARINA_ACTIVE_SONG), 0x00)
                    self.assertEqual(c.get(WRAM_OCARINA_BGM_DUCKED), 0x00)
                    self.assertEqual(c.get(WRAM_MUSIC_CMD), 0xF3, "BGM must restore to $F3 on exact cooldown expiry")

                    # Next frame: switching to another channel song succeeds immediately!
                    c.put(WRAM_MUSIC_CMD, 0x00)
                    next_song = 4 if song_id != 4 else 5
                    c.put(WRAM_CURRENT_SONG, next_song)
                    c.put(SRAM_SAVED_SONG, next_song)
                    y_pressed[0] = True
                    c.call_jsr(c.sym("LinkItem_NewFlute"), db=0x07)
                    self.assertEqual(c.get(WRAM_OCARINA_COOLDOWN), EXPECTED_COOLDOWNS[next_song])
                    self.assertEqual(c.get(WRAM_MUSIC_CMD), 0xF2)
        finally:
            c.close()

    def test_02_unequipped_item_knockback_external_zero_and_transition_resets(self) -> None:
        c = self.new_cpu()
        try:
            # (a) Unequipped Ocarina mid-song (never calling LinkItem_NewFlute again) still restores BGM $F3
            c.clear()
            y_pressed = [True]
            self._wire_flute_stubs(c, y_pressed=y_pressed)
            c.put(SRAM_FLUTE, 0x07)
            c.put(SRAM_SONG_BITS, 0xBF)
            c.put(WRAM_CURRENT_SONG, 4)  # Song of Time (188 frames)
            c.put(SRAM_SAVED_SONG, 4)
            c.call_jsr(c.sym("LinkItem_NewFlute"), db=0x07)
            c.put(WRAM_MUSIC_CMD, 0x00)
            for _ in range(194):
                c.call_jsl(c.sym("Ocarina_FrameTick_Long"), db=0x07)
            self.assertEqual(c.get(WRAM_FLUTE_TIMER), 0x00)
            self.assertEqual(c.get(DP_Y_HOLD) & 0x40, 0x00)
            self.assertEqual(c.get(WRAM_OCARINA_COOLDOWN), 0x00)
            self.assertEqual(c.get(WRAM_MUSIC_CMD), 0xF3)

            # (b) Link damage knockback ($4D=$01) releases $03F0 & $3A bit 6 immediately,
            #     while keeping Ocarina_Cooldown ticking to protect SPC700 audio & restore $F3.
            c.clear()
            self._wire_flute_stubs(c, y_pressed=[True])
            c.put(SRAM_FLUTE, 0x07)
            c.put(SRAM_SONG_BITS, 0xBF)
            c.put(WRAM_CURRENT_SONG, 1)  # Healing (160 frames)
            c.put(SRAM_SAVED_SONG, 1)
            c.call_jsr(c.sym("LinkItem_NewFlute"), db=0x07)
            c.put(WRAM_MUSIC_CMD, 0x00)
            c.put(DP_LINK_RECOIL, 0x01)
            c.call_jsl(c.sym("Ocarina_FrameTick_Long"), db=0x07)
            self.assertEqual(c.get(WRAM_FLUTE_TIMER), 0x00, "Damage recoil must release $03F0 pose lock")
            self.assertEqual(c.get(DP_Y_HOLD) & 0x40, 0x00, "Damage recoil must release $3A bit 6")
            self.assertEqual(c.get(WRAM_OCARINA_COOLDOWN), 159, "Audio cooldown must keep protecting SPC700")
            self.assertEqual(c.get(WRAM_OCARINA_BGM_DUCKED), 0x01)

            # (c) External $03F0 clear ($09ACB8 Ancilla_TerminateSelectInteractives) never wraps $00->$FF
            c.put(DP_LINK_RECOIL, 0x00)
            c.put(WRAM_FLUTE_TIMER, 0x00)
            c.put(DP_Y_HOLD, 0x40)
            c.call_jsr(c.sym("LinkItem_NewFlute"), db=0x07)
            self.assertEqual(c.get(WRAM_FLUTE_TIMER), 0x00, "Must never underflow $03F0 to $FF")
            self.assertEqual(c.get(DP_Y_HOLD) & 0x40, 0x00)

            # (d) OW scroll (ResetOcarinaFlag) & room/file transitions (Ocarina_ResetState_Long)
            #     clear cooldown + restore $F3 and allow immediate replay!
            for reset_label in ("ResetOcarinaFlag", "Ocarina_ResetState_Long"):
                with self.subTest(reset=reset_label):
                    c.clear()
                    self._wire_flute_stubs(c, y_pressed=[True])
                    c.put(SRAM_FLUTE, 0x07)
                    c.put(SRAM_SONG_BITS, 0xBF)
                    c.put(WRAM_CURRENT_SONG, 4)
                    c.put(SRAM_SAVED_SONG, 4)
                    c.call_jsr(c.sym("LinkItem_NewFlute"), db=0x07)
                    self.assertEqual(c.get(WRAM_OCARINA_COOLDOWN), 194)
                    c.put(WRAM_MUSIC_CMD, 0x00)
                    c.put(WRAM_SFX3, 0x00)
                    c.call_jsl(c.sym(reset_label), db=0x00)
                    self.assertEqual(c.get(WRAM_OCARINA_COOLDOWN), 0x00)
                    self.assertEqual(c.get(WRAM_FLUTE_TIMER), 0x00)
                    self.assertEqual(c.get(DP_Y_HOLD) & 0x40, 0x00)
                    self.assertEqual(c.get(WRAM_MUSIC_CMD), 0xF3)
                    # Immediate replay works on next frame!
                    c.put(WRAM_MUSIC_CMD, 0x00)
                    c.call_jsr(c.sym("LinkItem_NewFlute"), db=0x07)
                    self.assertEqual(c.get(WRAM_SFX3), 0x27)
                    self.assertEqual(c.get(WRAM_OCARINA_COOLDOWN), 194)
        finally:
            c.close()

    def test_03_refused_song_audio_leaks_fixed(self) -> None:
        c = self.new_cpu()
        try:
            # (a) Refused Epona (HorseCall_Long C=0) must NOT emit SFX1.$1B ($012D == 0)!
            c.clear()
            self._wire_flute_stubs(c, y_pressed=[True], horse_accept=[False])
            c.put(SRAM_FLUTE, 0x07)
            c.put(SRAM_SONG_BITS, 0xBF)
            c.put(SRAM_SIDEQUEST2, 0x02)
            c.put(DP_INDOORS, 0x01)
            c.put(WRAM_CURRENT_SONG, 6)
            c.put(SRAM_SAVED_SONG, 6)
            c.call_jsr(c.sym("LinkItem_NewFlute"), db=0x07)
            self.assertEqual(c.get(WRAM_SFX1), 0x00, "Refused Epona must NEVER leak SFX1.$1B!")
            self.assertEqual(c.get(WRAM_SFX2), 0x3C, "Refused Epona must emit only SFX2.$3C")
            self.assertEqual(c.get(WRAM_MUSIC_CMD), 0xF3)
            self.assertEqual(c.get(WRAM_OCARINA_COOLDOWN), 0x00)
            self.assertEqual(c.get(WRAM_FLUTE_TIMER), 0x00)
            self.assertEqual(c.get(DP_Y_HOLD) & 0x40, 0x00)

            # (b) Refused Storms (blocked area $2E with rain off) must clear cooldown, SongFlag & ducking
            c.clear()
            self._wire_flute_stubs(c, y_pressed=[True])
            c.put(SRAM_FLUTE, 0x07)
            c.put(SRAM_SONG_BITS, 0xBF)
            c.put(DP_OW_AREA, 0x2E)
            c.put(WRAM_RAIN_FLAG, 0x00)
            c.put(WRAM_CURRENT_SONG, 2)
            c.put(SRAM_SAVED_SONG, 2)
            c.call_jsr(c.sym("LinkItem_NewFlute"), db=0x07)
            self.assertEqual(c.get(WRAM_SFX2), 0x3C)
            self.assertEqual(c.get(DP_SONG_FLAG), 0x00, "Refused Storms must clear SongFlag")
            self.assertEqual(c.get(WRAM_MUSIC_CMD), 0xF3, "Refused Storms must restore BGM duck")
            self.assertEqual(c.get(WRAM_OCARINA_COOLDOWN), 0x00)
            self.assertEqual(c.get(WRAM_FLUTE_TIMER), 0x00)
            self.assertEqual(c.get(DP_Y_HOLD) & 0x40, 0x00)

            # (c) Active LW Travel Bird ($0C4A=$27) ignores Soaring replay cleanly
            c.clear()
            self._wire_flute_stubs(c, y_pressed=[True])
            c.put(SRAM_FLUTE, 0x07)
            c.put(SRAM_SONG_BITS, 0xBF)
            c.put(DP_INDOORS, 0x00)
            c.put(DP_OW_AREA, 0x23)
            c.put(WRAM_ANCILLA_ID + 2, 0x27)
            c.put(WRAM_CURRENT_SONG, 3)
            c.put(SRAM_SAVED_SONG, 3)
            c.call_jsr(c.sym("LinkItem_NewFlute"), db=0x07)
            self.assertEqual(c.get(WRAM_SFX2), 0x00, "Active bird must not re-trigger Soaring SFX")
            self.assertEqual(c.get(WRAM_OCARINA_COOLDOWN), 0x00)
            self.assertEqual(c.get(DP_Y_HOLD) & 0x40, 0x00)
        finally:
            c.close()

    # ------------------------------------------------------------------
    # Part B: All 6 Song Quests, Sky Soaring, & SongBits Monotonicity
    # ------------------------------------------------------------------
    def test_04_songbits_legacy_fallback_and_lossless_migration(self) -> None:
        c = self.new_cpu()
        try:
            # Legacy save: SongBits == 0, Flute == 4 (Healing+Storms+Soaring), no Epona
            c.clear()
            c.put(SRAM_FLUTE, 0x04)
            c.put(SRAM_SONG_BITS, 0x00)
            c.put(SRAM_SIDEQUEST2, 0x00)
            self.assertEqual([self._is_song_learned(c, s) for s in range(1, 7)],
                             [True, True, True, False, False, False])

            # Granting Song 4 (Time) migrates legacy 1..3 cleanly into SongBits ($80|$0F=$8F)
            c.call_jsl(c.sym("Ocarina_GrantSong_Long"), a=4, db=0x30)
            self.assertEqual(c.get(SRAM_SONG_BITS), 0x8F)
            self.assertEqual(c.get(SRAM_FLUTE), 0x05)
            self.assertEqual([self._is_song_learned(c, s) for s in range(1, 7)],
                             [True, True, True, True, False, False])
        finally:
            c.close()

    def test_05_all_six_song_quests_and_sky_soaring_out_of_order_safe(self) -> None:
        c = self.new_cpu()
        try:
            c.clear()
            talk_accept = [False]

            def _solicited(cpu: LakeSnesCpu) -> None:
                if talk_accept[0]:
                    cpu.msgs.append((cpu.cpu.a & 0xFF) | ((cpu.cpu.y & 0xFF) << 8))
                    cpu.cpu.c = True
                else:
                    cpu.cpu.c = False

            def _uncond(cpu: LakeSnesCpu) -> None:
                cpu.msgs.append((cpu.cpu.a & 0xFF) | ((cpu.cpu.y & 0xFF) << 8))

            c.stub(ADDR_SPRITE_SHOW_SOLICITED, "ShowSolicited", _solicited)
            c.stub(ADDR_SPRITE_SHOW_UNCOND, "ShowUncond", _uncond)
            c.stub(ADDR_SPRITE_CANT_PASS, "CantPass")
            c.stub(c.sym("Link_ReceiveItem"), "ReceiveItem")

            # --- 1) The Ranch Girl gives the Ocarina, then teaches Epona on a return visit. ---
            c.put(WRAM_SPR_MISCD + 0, 0x01)
            c.call_jsl(c.sym("RanchGirl_TeachSong"), x=0, db=0x30)
            self.assertEqual(c.get(SRAM_FLUTE), 0x01)
            self.assertFalse(self._is_song_learned(c, 6))
            c.put(0x7EF301, 1)  # Deku Mask quest complete on the human return visit
            c.call_jsl(c.sym("RanchGirl_Message"), x=0, db=0x30)
            self.assertEqual(c.get(SRAM_SIDEQUEST2) & 0x02, 0x02)
            self.assertEqual(c.get(SRAM_SONG_BITS), 0xA0)
            self.assertEqual([self._is_song_learned(c, s) for s in range(1, 7)],
                             [False, False, False, False, False, True])

            # --- 2) Song 4: Maple (Rm $000F) BEFORE Healing/Storms/Soaring! ---
            # Blocked before completing any Pendant Dream (Dreams == 0)
            c.put(SRAM_DREAMS, 0x00)
            c.call_jsl(c.sym("Maple_CanTeachSongOfTime_Long"), db=0x30)
            self.assertFalse(c.cpu.c, "Maple must require >= 1 completed Pendant Dream")

            # Complete Dream 1 (Wisdom) -> Maple teaches Song of Time on solicited talk
            c.put(SRAM_DREAMS, 0x01)
            c.put(WRAM_SPR_ACTION + 1, 0x00)
            talk_accept[0] = False
            c.call_jsr(c.sym("MapleHandler"), x=1, db=0x30)
            self.assertEqual(c.get(WRAM_SPR_ACTION + 1), 0x00, "Must not auto-grant Song of Time")
            talk_accept[0] = True
            c.call_jsr(c.sym("MapleHandler"), x=1, db=0x30)
            self.assertEqual(c.get(WRAM_SPR_ACTION + 1), 0x0A)
            # Box closes -> Action $0A grants Song 4 + SFX3.$27
            c.put(WRAM_SFX3, 0x00)
            c.call_jsr(c.sym("MapleHandler"), x=1, db=0x30)
            self.assertEqual(c.get(WRAM_SPR_ACTION + 1), 0x00)
            self.assertEqual(c.get(WRAM_SFX3), 0x27, "Maple must emit centered SFX3.$27")
            self.assertEqual(c.get(SRAM_SONG_BITS), 0xA8)
            self.assertEqual(c.get(SRAM_FLUTE), 0x01, "Early Song of Time must NOT bump Flute>=4 (protects OW $0E Kaepora!)")
            self.assertEqual([self._is_song_learned(c, s) for s in range(1, 7)],
                             [False, False, False, True, False, True])

            # --- 3) Song 5: Librarian (Rm $0107) BEFORE Healing/Storms/Soaring! ---
            c.put(SRAM_SCROLLS, 0x00)
            c.call_jsl(c.sym("Librarian_CanTeachSongOfSecrets_Long"), db=0x30)
            self.assertFalse(c.cpu.c, "Librarian must require >= 1 translated Secret Scroll")

            # After translating D1 scroll -> Librarian teaches Song of Secrets on talk
            c.put(SRAM_SCROLLS, 0x01)
            c.put(SRAM_SCROLLS_FOUND, 0x01)
            c.put(WRAM_SPR_ACTION + 2, 0x00)
            talk_accept[0] = True
            c.call_jsr(c.sym("LibrarianHandler"), x=2, db=0x30)
            self.assertEqual(c.get(WRAM_SPR_ACTION + 2), 0x05)
            c.put(WRAM_SFX1, 0x00)
            c.call_jsr(c.sym("LibrarianHandler"), x=2, db=0x30)
            self.assertEqual(c.get(WRAM_SPR_ACTION + 2), 0x00)
            self.assertEqual(c.get(WRAM_SFX1), 0x19, "Librarian must emit centered SFX1.$19")
            self.assertEqual(c.get(SRAM_SONG_BITS), 0xB8)
            self.assertEqual(c.get(SRAM_FLUTE), 0x01, "Early Song of Secrets must NOT bump Flute>=4!")
            self.assertEqual([self._is_song_learned(c, s) for s in range(1, 7)],
                             [False, False, False, True, True, True])

            # --- 4) Song 1: Mask Salesman (Rm $011F) auto-grant bug FIXED ---
            c.put(WRAM_SPR_ACTION + 3, 0x00)
            talk_accept[0] = False
            c.call_jsr(c.sym("Sprite_MaskSalesman_Main"), x=3, db=0x30)
            self.assertEqual(c.get(WRAM_SPR_ACTION + 3), 0x02)
            # Frame 2 with talk_accept=False MUST stay at Action 2 (no auto-grant!)
            c.call_jsr(c.sym("Sprite_MaskSalesman_Main"), x=3, db=0x30)
            self.assertEqual(c.get(WRAM_SPR_ACTION + 3), 0x02, "Mask Salesman must NOT auto-grant without A-press!")
            self.assertFalse(self._is_song_learned(c, 1))
            # Now player talks -> Action 2 -> 3 -> grants Song 1 + centered SFX2.$13
            talk_accept[0] = True
            c.call_jsr(c.sym("Sprite_MaskSalesman_Main"), x=3, db=0x30)
            self.assertEqual(c.get(WRAM_SPR_ACTION + 3), 0x03)
            c.put(WRAM_SFX2, 0x00)
            c.call_jsr(c.sym("Sprite_MaskSalesman_Main"), x=3, db=0x30)
            self.assertEqual(c.get(WRAM_SPR_ACTION + 3), 0x00)
            self.assertEqual(c.get(WRAM_SFX2), 0x13)
            self.assertEqual(c.get(SRAM_FLUTE), 0x02)
            self.assertEqual(c.get(SRAM_SIDEQUEST2) & 0x04, 0x04)
            self.assertEqual(c.get(SRAM_SONG_BITS), 0xB9)

            # --- 5) Sky Soaring Garrison Owl MUST refuse before Song 3 (even with Songs 4+5!) ---
            c.put(DP_OW_AREA, 0x8B)
            c.put(SRAM_SKY_SOARING, 0x00)
            talk_accept[0] = True
            c.call_jsl(c.sym("EonOwl_Garrison_Main"), x=4, db=0x37)
            self.assertEqual(c.get(SRAM_SKY_SOARING), 0x00, "Garrison Owl must require Song of Soaring!")

            # --- 6) Song 3: Kaepora (OW $0E) teaches Soaring WITHOUT unlocking skipped Song 2! ---
            c.put(WRAM_DIALOG_CHOICE, 0x01)  # "Yes, totally!" -> player_said_no branch
            c.put(WRAM_SFX2, 0x00)
            c.call_jsr(c.sym("KaeporaGaebora_Respond"), x=4, db=0x37)
            self.assertEqual(c.get(WRAM_SFX2), 0x3E, "Kaepora must emit centered SFX2.$3E")
            self.assertEqual(c.get(SRAM_SONG_BITS), 0xBD)
            self.assertGreaterEqual(c.get(SRAM_FLUTE), 0x04)
            self.assertEqual(
                [self._is_song_learned(c, s) for s in range(1, 7)],
                [True, False, True, True, True, True],
                "Learning Soaring must NEVER falsely unlock skipped Song of Storms!",
            )

            # --- 7) Sky Soaring Garrison Owl now succeeds & emits SFX2.$3E ---
            c.put(DP_OW_AREA, 0x8B)
            c.put(WRAM_SFX2, 0x00)
            talk_accept[0] = True
            c.call_jsl(c.sym("EonOwl_Garrison_Main"), x=4, db=0x37)
            self.assertEqual(c.get(SRAM_SKY_SOARING), 0xA5)
            self.assertEqual(c.get(WRAM_SFX2), 0x3E)

            # --- 8) Song 2: Windmill Guy (Rm $00C9) requires playing Song of Healing! ---
            c.put(WRAM_SPR_ACTION + 5, 0x00)
            c.put(WRAM_SPR_MISCD + 5, 0x00)
            c.put(WRAM_SPR_MISCE + 5, 0x00)
            c.put(DP_SONG_FLAG, 0x00)
            c.msgs.clear()
            talk_accept[0] = True
            c.call_jsr(c.sym("Sprite_WindmillGuy_Main"), x=5, db=0x30)
            self.assertEqual(c.msgs, [0x01D6], "Must show $1D6 hint until Song of Healing is played")
            self.assertFalse(self._is_song_learned(c, 2))
            self.assertEqual(c.get(WRAM_SPR_ACTION + 5), 0x00)
            self.assertEqual(c.get(WRAM_SPR_MISCE + 5), 0x00)

            # Now Link plays Song of Healing inside Room $00C9 (SongFlag = $01)
            c.put(DP_SONG_FLAG, 0x01)
            c.msgs.clear()
            c.call_jsr(c.sym("Sprite_WindmillGuy_Main"), x=5, db=0x30)
            self.assertEqual(c.msgs, [0x01D7], "Playing Song of Healing must trigger $1D7")
            self.assertEqual(c.get(DP_SONG_FLAG), 0x00)
            self.assertEqual(c.get(WRAM_SPR_MISCD + 5), 0x01)
            self.assertEqual(c.get(WRAM_SPR_ACTION + 5), 0x00, "Must keep SprAction==0 (Honeycomb safety)")
            self.assertEqual(c.get(WRAM_SPR_MISCE + 5), 0x00, "Must keep SprMiscE==0 (GoodBee safety)")

            # First active frame after $1D7 closes: grants Song 2 + centered SFX2.$2F!
            c.put(WRAM_SFX2, 0x00)
            c.call_jsr(c.sym("Sprite_WindmillGuy_Main"), x=5, db=0x30)
            self.assertEqual(c.get(WRAM_SFX2), 0x2F)
            self.assertEqual(c.get(SRAM_SONG_BITS), 0xBF)
            self.assertEqual(
                [self._is_song_learned(c, s) for s in range(1, 7)],
                [True, True, True, True, True, True],
                "All 6 Ocarina songs legitimately earned and unlocked!",
            )
            # Subsequent talk shows $1D8
            c.msgs.clear()
            c.call_jsr(c.sym("Sprite_WindmillGuy_Main"), x=5, db=0x30)
            self.assertEqual(c.msgs, [0x01D8])
        finally:
            c.close()

    def test_06_full_rom_quest_menu_sees_early_time_and_secrets_songs(self) -> None:
        if self.mode != "full-rom":
            self.skipTest("Full-ROM Quest menu verification runs when OOS_FULL_ROM is set")
        c = self.new_cpu()
        try:
            c.clear()
            # Player earned ONLY Epona (6), Time (4), Secrets (5) -> Flute == 1, SongBits == $B8
            c.put(SRAM_FLUTE, 0x01)
            c.put(SRAM_SONG_BITS, 0xB8)
            c.put(SRAM_SIDEQUEST2, 0x02)
            c.put(WRAM_CURRENT_SONG, 0x00)
            c.put(SRAM_SAVED_SONG, 0x00)

            # UpdateFluteSong_Long picks lowest learned song (Song 4 = Time)
            c.call_jsl(c.sym("UpdateFluteSong_Long"), db=0x2D)
            self.assertEqual(c.get(WRAM_CURRENT_SONG), 4)
            self.assertEqual(c.get(SRAM_SAVED_SONG), 4)

            # QuestSongs_Init highlights slot 4 (Song 4 = Time in Menu_SongOrder: 6,1,2,3,4,5)
            c.call_jsl(c.sym("QuestSongs_Init"), db=0x2D)
            self.assertEqual(c.get(0x7E020B), 4, "QuestSongs_Init must select Song 4 (slot 4)")

            # Press Right -> steps directly to slot 5 (Song 5 = Secrets)
            c.put(DP_JOY1_NEW, 0x01)
            c.call_jsl(c.sym("QuestSongs_Move"), db=0x2D)
            self.assertTrue(c.cpu.c)
            self.assertEqual(c.get(0x7E020B), 5, "QuestSongs_Move Right must step to Song 5 (slot 5)")

            # Press Left twice -> skips unlearned slots 3,2,1 straight to slot 0 (Song 6 = Epona)!
            c.put(DP_JOY1_NEW, 0x02)
            c.call_jsl(c.sym("QuestSongs_Move"), db=0x2D)
            self.assertEqual(c.get(0x7E020B), 4)
            c.put(DP_JOY1_NEW, 0x02)
            c.call_jsl(c.sym("QuestSongs_Move"), db=0x2D)
            self.assertTrue(c.cpu.c)
            self.assertEqual(c.get(0x7E020B), 0, "QuestSongs_Move Left must skip unlearned 3,2,1 to Epona (slot 0)")
        finally:
            c.close()


if __name__ == "__main__":
    unittest.main()

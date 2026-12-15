"""Wave 2 Act III tests: $006F Master Sword fix, Dream 3 Courage controller,
Beat 25 Farore Pedestal handoff, and indexed Pedestal Plaque table.

Runs both static source-contract checks and compiled-65816 LakeSNES proofs
against OOS_TEST_ROM/OOS_TEST_SYM (or Roms/oos168x.{sfc,sym} if present).
"""
from __future__ import annotations

import os
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ROM_PATH = Path(os.environ.get("OOS_TEST_ROM") or (ROOT / "Roms" / "oos168x.sfc"))
SYM_PATH = Path(os.environ.get("OOS_TEST_SYM") or (ROOT / "Roms" / "oos168x.sym"))

from Tests.test_finale_ganon_credits import (  # noqa: E402
    Compiled65816Harness,
    load_symbols,
    snes_to_pc,
)

# Minimal ALTTP glyph table for decoding MasterSword_06F bytes directly from ROM.
_DECODE_GLYPHS = {
    **{i: chr(ord("A") + i) for i in range(26)},
    **{0x1A + i: chr(ord("a") + i) for i in range(26)},
    0x3E: "!",
    0x3F: "?",
    0x41: ".",
    0x42: ",",
    0x51: "'",
    0x59: " ",
}


def decode_alttp_text(data: bytes) -> str:
    out: list[str] = []
    i = 0
    while i < len(data):
        b = data[i]
        i += 1
        if b == 0x7F:
            break
        if b in (0x6B, 0x7A):  # [W:xx], [S:xx]
            i += 1
            continue
        if b in (0x73, 0x75, 0x76):  # [V], [2], [3]
            out.append(" ")
            continue
        if b == 0x7E:  # [K]
            continue
        if b in _DECODE_GLYPHS:
            out.append(_DECODE_GLYPHS[b])
        else:
            raise AssertionError(f"Unexpected glyph byte ${b:02X}")
    return re.sub(r"\s+", " ", "".join(out)).strip()


class Wave2SourceContractTests(unittest.TestCase):
    def test_006f_master_sword_approved_text_and_bank6a_bounds(self) -> None:
        org = (ROOT / "Core/messages.org").read_text(encoding="utf-8")
        m = re.search(r"\*\* 6F - Master Sword\n(.*?)\n\n\*\* 70", org, re.S)
        self.assertIsNotNone(m, "Could not locate ** 6F - Master Sword in Core/messages.org")
        block = m.group(1)
        self.assertIn("Source-owned: Core/minish_tutorials.asm", block)
        self.assertIn("You've obtained the legendary", block)
        self.assertIn("Master Sword! With it, you can", block)
        self.assertIn("shatter the veil of the[K]", block)
        self.assertIn("[V]Eon Abyss!", block)
        self.assertNotIn("save Farore", block)

        mt = (ROOT / "Core/minish_tutorials.asm").read_text(encoding="utf-8")
        self.assertIn("MasterSword_06F:", mt)
        self.assertIn("LDA.w #MasterSword_06F : STA.l $7F71C0+($06F*3)", mt)
        self.assertIn("LDA.b #MasterSword_06F>>16 : STA.l $7F71C2+($06F*3)", mt)
        self.assertIn("assert pc() <= $6A9F00", mt)

    def test_dream3_courage_controller_and_bank6a_bounds(self) -> None:
        maple = (ROOT / "Sprites/NPCs/maple.asm").read_text(encoding="utf-8")
        self.assertIn("!Dream3_WakeMsg          = $02C7", maple)
        self.assertIn("!Dream3_WakeMsg&$FF", maple)
        self.assertIn("!Dream3_WakeMsg>>8", maple)
        self.assertIn("LDA.b #$55 : STA.l LASTSPRSET3", maple)
        self.assertIn("LDA.b #$42 : STA.l LASTSPRSET1", maple)  # Kydrog silhouette sheet
        self.assertIn("LDA.w CurrentDream : CMP.b #$02 : BCC +", maple)

        dr = (ROOT / "Sprites/NPCs/dream_rooms.asm").read_text(encoding="utf-8")
        self.assertIn("JSL DreamRoom_CourageStage", dr)
        self.assertIn("JSL DreamCourage_Stage", dr)

        # Dream 3 scene: the Captain's approved C1-C3 ($2C4-$2C6) through the
        # Power script engine; Maple's wake line $2C7.
        dp = (ROOT / "Sprites/NPCs/dream_power.asm").read_text(encoding="utf-8")
        self.assertIn("!DreamMsg_CourageFirst = $02C4", dp)
        self.assertIn("DreamCourage_Stage:", dp)
        self.assertIn(".courage\n  db !DP_OpFall, $00", dp)
        self.assertIn("org $6A9F00 ; @manifest-org-bank=$6A", dr)
        self.assertIn("assert pc() <= $6AA000", dr)

    def test_beat25_pedestal_handoff_source_contracts(self) -> None:
        farore = (ROOT / "Sprites/NPCs/farore.asm").read_text(encoding="utf-8")
        self.assertIn("!FarorePedestal_Area        = $40", farore)
        self.assertIn("!FaroreMsg_Beat25Handoff    = $02C8", farore)
        self.assertIn("Farore_Beat25Pedestal_Prep_Long:", farore)
        self.assertIn("Farore_Beat25Pedestal_Main_Long:", farore)
        self.assertIn("assert pc() <= $6DDF00", farore)
        self.assertNotIn("TODO:\n;   - Add post-rescue states (8+) for Hall of Secrets NPC ($B6 = 3)\n;   - Master Sword pedestal transfer scene (beat 25)", farore)

    def test_pedestal_plaque_unified_indexed_table(self) -> None:
        ped = (ROOT / "Sprites/Objects/pedestal.asm").read_text(encoding="utf-8")
        for sym in (
            "!PedestalMsg_CastleMoat     = $029B",
            "!PedestalMsg_GoronDesert    = $029C",
            "!PedestalMsg_Fortress       = $029D",
            "!PedestalMsg_ShrineWisdom   = $029E",
            "!PedestalMsg_ShrinePower    = $029F",
            "!PedestalMsg_ShrineCourage  = $02A0",
            "!PedestalMsg_ZoraTemple     = $02A1",
            "!PedestalMsg_Hylian         = $00B6",
            "PedestalPlaque_Areas:",
            "db $1B, $36, $4B, $91, $B0, $A6, $1E",
            "PedestalPlaque_Messages:",
        ):
            self.assertIn(sym, ped)


class Wave2Compiled65816Tests(unittest.TestCase):
    lib = None
    rom: bytes = b""
    labels: dict[str, int] = {}

    @classmethod
    def setUpClass(cls) -> None:
        if not (ROM_PATH.is_file() and SYM_PATH.is_file()):
            raise unittest.SkipTest("Compiled ROM/symbols not present (set OOS_TEST_ROM/OOS_TEST_SYM)")
        cls.lib = Compiled65816Harness.get_lib()
        if cls.lib is None:
            raise unittest.SkipTest("LakeSNES shared library unavailable")
        cls.rom = ROM_PATH.read_bytes()
        cls.labels = load_symbols(SYM_PATH)

    def _make(self, db: int = 0x30) -> Compiled65816Harness:
        return Compiled65816Harness(self.lib, self.rom, self.labels, default_db=db)

    def test_compiled_006f_pointer_and_verbatim_decode(self) -> None:
        h = self._make(db=0x7E)
        try:
            mtp = self.labels["Oracle_MinishTutorialPointers"]
            ms6f = self.labels["Oracle_MasterSword_06F"]
            self.assertTrue(0x6A9800 <= mtp < 0x6A9F00, f"mtp={mtp:#x}")
            self.assertTrue(0x6A9800 <= ms6f < 0x6A9F00, f"ms6f={ms6f:#x}")

            # Seed $026B sentinel to verify $0EC copy too
            h.ram[0x171C0 + 0x26B * 3 + 0] = 0x78
            h.ram[0x171C0 + 0x26B * 3 + 1] = 0x56
            h.ram[0x171C0 + 0x26B * 3 + 2] = 0x2F

            cpu = h.cpu
            cpu.mf = False
            cpu.xf = False
            cpu.a = 0x1234
            cpu.db = 0x0E
            cpu.k = 0x0E
            cpu.pc = 0xD447  # JML MinishTutorialPointers
            sp0 = cpu.sp
            h.put(sp0, 0x0E)
            h.put(sp0 - 1, 0x6F)
            h.put(sp0 - 2, 0xFF)
            h.put(sp0 - 3, 0x7E)
            cpu.sp = sp0 - 4
            for _ in range(5000):
                if ((cpu.k << 16) | cpu.pc) == 0x0E7000:
                    break
                self.lib.cpu_runOpcode(h.p)
            self.assertEqual((cpu.k << 16) | cpu.pc, 0x0E7000)
            self.assertEqual(cpu.sp, sp0)
            self.assertEqual(cpu.db, 0x7E)
            self.assertTrue(cpu.mf and cpu.xf)

            off = 0x171C0 + 0x06F * 3
            got_ptr = h.ram[off] | (h.ram[off + 1] << 8) | (h.ram[off + 2] << 16)
            self.assertEqual(got_ptr, ms6f)

            pc = snes_to_pc(ms6f)
            decoded = decode_alttp_text(self.rom[pc:pc + 128])
            self.assertEqual(
                decoded,
                "You've obtained the legendary Master Sword! With it, you can shatter the veil of the Eon Abyss!",
            )

            # Confirm sibling overrides ($173, $070, $138) remained intact
            for mid, sym in (
                (0x173, "Oracle_FinaleTriforceSpeech_173"),
                (0x070, "Oracle_FaroreMeadowBlade_070"),
                (0x138, "Oracle_FaroreCrystalRescue_138"),
            ):
                base = 0x171C0 + mid * 3
                val = h.ram[base] | (h.ram[base + 1] << 8) | (h.ram[base + 2] << 16)
                self.assertEqual(val, self.labels[sym])
        finally:
            h.close()

    def test_compiled_dream3_courage_stage_return_and_wake(self) -> None:
        h = self._make(db=0x09)
        try:
            courage_stage = self.labels["Oracle_DreamRoom_CourageStage"]
            self.assertTrue(0x6A9F00 <= courage_stage < 0x6AA000, f"courage_stage={courage_stage:#x}")

            # 1. DreamRoom_Stage with CurrentDream=2, room=$0031, DreamReturnTimer=120
            # Stub DreamRoom_LoadSheets so we don't hit PPU DMA in synthetic CPU
            load_sheets = self.labels["Oracle_DreamRoom_LoadSheets"]
            load_sheets_calls = 0
            h.stubs[load_sheets] = "DreamRoom_LoadSheets"
            orig_handle = h.handle_stub

            def _hook_stub(name: str) -> None:
                nonlocal load_sheets_calls
                if name == "DreamRoom_LoadSheets":
                    load_sheets_calls += 1
                    return
                orig_handle(name)

            h.handle_stub = _hook_stub  # type: ignore[method-assign]

            cur_dream = self.labels["Oracle_CurrentDream"]
            dream_timer = self.labels["Oracle_DreamReturnTimer"]
            h.put(0x7E0010, 0x07)  # Module 07
            h.put(0x7E0011, 0x15)  # Module07_15 warp swap
            h.put16(0x7E010E, 0x0068)  # Dream Hut entrance
            h.put(cur_dream, 0x02)  # Dream_Courage
            h.put(dream_timer, 0x78)  # active dream
            h.put16(0x7E048E, 0x0031)  # room $0031 being loaded
            h.put(0x7E00A9, 0x01)
            h.put(0x7E00AA, 0x01)
            h.put(0x7E00EE, 0x01)
            h.put(0x7E0476, 0x01)

            h.call("DreamRoom_Stage", long_return=True, db=0x09)
            self.assertEqual(load_sheets_calls, 1)
            self.assertEqual(h.get16(0x7E0022), 0x0278)
            # DreamCourage_Stage: Link hidden at screen y 48 (camera $0600 + $30)
            self.assertEqual(h.get16(0x7E0020), 0x0630)
            self.assertEqual(h.get(0x7E004B), 0x0C)
            # Actors in slots 0-2: Captain, Captain (becomes the silhouette), director
            self.assertEqual([h.get(0x7E0E20 + i) for i in range(3)], [0x73, 0x73, 0x73])
            self.assertEqual([h.get(0x7E0E30 + i) for i in range(3)], [0xD1, 0xD1, 0xD4])
            self.assertEqual([h.get(0x7E0DD0 + i) for i in range(3)], [0x08, 0x08, 0x08])
            self.assertEqual(h.get16(0x7E00E2), 0x0200)
            self.assertEqual(h.get16(0x7E00E8), 0x0600)
            self.assertEqual(h.get(0x7E00A9), 0x00)
            self.assertEqual(h.get(0x7E00AA), 0x00)
            self.assertEqual(h.get(0x7E00EE), 0x00)
            self.assertEqual(h.get(0x7E0476), 0x00)

            # 2. Direct call to DreamRoom_CourageStage re-arms zero DreamReturnTimer
            h.put(dream_timer, 0x00)
            h.call("DreamRoom_CourageStage", long_return=True, db=0x09)
            self.assertEqual(h.get(dream_timer), 120)

            # 3. DreamReturn_Begin with CurrentDream=2 sets Dreams |= $04 + WakeLine + entrance $0068
            dreams_sram = self.labels["Oracle_Dreams"]
            wake_line = self.labels["Oracle_DreamPower_WakeLine"]
            h.put(cur_dream, 0x02)
            h.put(dreams_sram, 0x03)  # Wisdom + Power already done
            h.put16(wake_line, 0x0000)
            h.put(0x7E00AE, 0x3D)
            h.put(0x7E00AF, 0x3D)
            h.call("DreamReturn_Begin", long_return=False, db=0x30)
            self.assertEqual(h.get(dreams_sram), 0x07)
            self.assertEqual(h.get16(wake_line), 0xD2A6)  # !DreamPower_WakeLive
            self.assertEqual(h.get16(0x7E010E), 0x0068)
            self.assertEqual(h.get(0x7E0011), 0x19)  # MirrorFade
            self.assertEqual(h.get(0x7E012E), 0x33)  # Warp SFX
            self.assertEqual(h.get(0x7E00AE), 0x00)
            self.assertEqual(h.get(0x7E00AF), 0x00)

            # 4. Maple_SayWakeLine clears WakeLine and dispatches !Dream3_WakeMsg ($02C7)
            shown_msgs: list[int] = []
            show_uncond = self.labels["Oracle_Sprite_ShowMessageUnconditional"]
            h.stubs[show_uncond] = "ShowMsgUncond"

            def _hook_msg(name: str) -> None:
                if name == "ShowMsgUncond":
                    shown_msgs.append(((h.cpu.y & 0xFF) << 8) | (h.cpu.a & 0xFF))
                    return
                _hook_stub(name)

            h.handle_stub = _hook_msg  # type: ignore[method-assign]
            h.put(cur_dream, 0x02)
            h.call("Maple_SayWakeLine", long_return=False, db=0x30)
            self.assertEqual(h.get16(wake_line), 0x0000)
            self.assertEqual(shown_msgs, [0x02C7])
        finally:
            h.close()

    def test_compiled_beat25_pedestal_handoff_state_machine(self) -> None:
        h = self._make(db=0x30)
        try:
            prep_addr = self.labels["Oracle_Farore_Beat25Pedestal_Prep_Long"]
            main_addr = self.labels["Oracle_Farore_Beat25Pedestal_Main_Long"]
            self.assertTrue(0x6DD880 <= prep_addr < 0x6DDF00)
            self.assertTrue(0x6DD880 <= main_addr < 0x6DDF00)

            talk_grant = False
            talk_msgs: list[int] = []
            show_sol = self.labels["Oracle_Sprite_ShowSolicitedMessage"]
            h.stubs[show_sol] = "ShowSolicited"
            orig_handle = h.handle_stub

            def _hook_talk(name: str) -> None:
                if name == "ShowSolicited":
                    talk_msgs.append(((h.cpu.y & 0xFF) << 8) | (h.cpu.a & 0xFF))
                    h.cpu.c = talk_grant
                    return
                orig_handle(name)

            h.handle_stub = _hook_talk  # type: ignore[method-assign]

            slot = 4
            # Negative control 1: Pre-D7 (GameState=2, Pendants=$07) -> despawns
            h.put(0x7EF3C5, 0x02)
            h.put(0x7EF374, 0x07)
            h.put(0x7E0DD0 + slot, 0x09)
            h.call("Farore_Beat25Pedestal_Prep_Long", x=slot, long_return=True, db=0x30)
            self.assertEqual(h.get(0x7E0DD0 + slot), 0x00)

            # Negative control 2: Missing Pendant of Courage (GameState=3, Pendants=$03) -> despawns
            h.put(0x7EF3C5, 0x03)
            h.put(0x7EF374, 0x03)
            h.put(0x7E0DD0 + slot, 0x09)
            h.call("Farore_Beat25Pedestal_Prep_Long", x=slot, long_return=True, db=0x30)
            self.assertEqual(h.get(0x7E0DD0 + slot), 0x00)

            # Positive flow: post-D7 + all 3 Pendants + heavy sword owned ($81)
            # Even with VillageElderMet ($10) set from Act I, Beat 25 must NOT be skipped!
            h.put(0x7EF3C5, 0x03)
            h.put(0x7EF374, 0x07)
            h.put(0x7EF3D6, 0x10)  # StoryProgress: !Story_VillageElderMet already set
            h.put(0x7EF359, 0x02)  # Meadow Blade
            h.put(0x7EF3BC, 0x02)  # SwordStoryBlade
            h.put(0x7EF3BD, 0x81)  # Heavy sword owned + initialized
            h.put(0x7E0DD0 + slot, 0x09)
            h.call("Farore_Beat25Pedestal_Prep_Long", x=slot, long_return=True, db=0x30)
            self.assertEqual(h.get(0x7E0DD0 + slot), 0x09)
            self.assertEqual(h.get(0x7E0D80 + slot), 0x09)  # !FaroreAction_PedestalWait

            # Wait state: player talks -> triggers $02C8 and enters Channel ($0A)
            talk_grant = True
            h.call("Farore_Beat25Pedestal_Main_Long", x=slot, long_return=True, db=0x30)
            self.assertEqual(talk_msgs, [0x02C8])
            self.assertEqual(h.get(0x7E0D80 + slot), 0x0A)
            self.assertEqual(h.get(0x7E0DF0 + slot), 0x28)  # SprTimerA

            # Channel state with timer > 0: holds state, does not fire chime yet
            h.put(0x7E012F, 0x00)
            h.put(0x7E0DF0 + slot, 0x05)
            h.call("Farore_Beat25Pedestal_Main_Long", x=slot, long_return=True, db=0x30)
            self.assertEqual(h.get(0x7E0D80 + slot), 0x0A)
            self.assertEqual(h.get(0x7EF3D6) & 0x20, 0x00)
            self.assertEqual(h.get(0x7E012F), 0x00)

            # Channel state timer == 0 (after CsDir_Active finishes): fires SFX $1B, sets !Story_MasterSword ($20), preserves VillageElderMet ($10) & SwordSlotFlags=$81
            h.put(0x7FF780, 0x00)  # CsDir_Active = 0 (cutscene script completed)
            h.put(0x7E0DF0 + slot, 0x00)
            h.call("Farore_Beat25Pedestal_Main_Long", x=slot, long_return=True, db=0x30)
            self.assertEqual(h.get(0x7E012F), 0x1B)
            self.assertEqual(h.get(0x7EF3D6) & 0x30, 0x30)
            self.assertEqual(h.get(0x7E0D80 + slot), 0x0B)  # Done
            self.assertEqual(h.get(0x7EF359), 0x02)  # does not prematurely force Sword=4 before pull
            self.assertEqual(h.get(0x7EF3BD), 0x81)  # heavy sword untouched

            # Post-pull sync check: if Sword==4 on channel finish, SwordStoryBlade aligns to 4, heavy preserved
            h.put(0x7EF359, 0x04)
            h.put(0x7EF3BC, 0x02)
            h.put(0x7EF3BD, 0x81)
            h.put(0x7E0D80 + slot, 0x0A)
            h.put(0x7E0DF0 + slot, 0x00)
            h.call("Farore_Beat25Pedestal_Main_Long", x=slot, long_return=True, db=0x30)
            self.assertEqual(h.get(0x7EF3BC), 0x04)
            self.assertEqual(h.get(0x7EF3BD), 0x81)

            # Done state ($0B): talks cleanly without re-firing SFX $27
            h.put(0x7E012F, 0x00)
            talk_msgs.clear()
            h.call("Farore_Beat25Pedestal_Main_Long", x=slot, long_return=True, db=0x30)
            self.assertEqual(talk_msgs, [0x02C9])
            self.assertEqual(h.get(0x7E012F), 0x00)
        finally:
            h.close()

    def test_compiled_pedestal_plaque_table_lookup_and_side_effects(self) -> None:
        h = self._make(db=0x30)
        try:
            areas_addr = self.labels["Oracle_PedestalPlaque_Areas"]
            msgs_addr = self.labels["Oracle_PedestalPlaque_Messages"]
            areas = list(self.rom[snes_to_pc(areas_addr):snes_to_pc(areas_addr) + 7])
            self.assertEqual(areas, [0x1B, 0x36, 0x4B, 0x91, 0xB0, 0xA6, 0x1E])
            msgs = [
                int.from_bytes(self.rom[snes_to_pc(msgs_addr) + 2 * i:snes_to_pc(msgs_addr) + 2 * i + 2], "little")
                for i in range(7)
            ]
            expected_plaque_msgs = [0x029B, 0x029C, 0x029D, 0x029E, 0x029F, 0x02A0, 0x02A1]
            self.assertEqual(msgs, expected_plaque_msgs)

            shown: list[int] = []
            show_uncond = self.labels["Oracle_Sprite_ShowMessageUnconditional"]
            h.stubs[show_uncond] = "ShowMsg"
            orig_handle = h.handle_stub

            def _hook(name: str) -> None:
                if name == "ShowMsg":
                    shown.append(((h.cpu.y & 0xFF) << 8) | (h.cpu.a & 0xFF))
                    return
                orig_handle(name)

            h.handle_stub = _hook  # type: ignore[method-assign]

            # 1. All 7 areas with Book held (Y=1) dispatch approved table message ($029B..$02A1)
            for area, expected_msg in zip(areas, expected_plaque_msgs):
                shown.clear()
                h.put(0x7E008A, area)
                h.put(0x7EF29E, 0x20)  # Zora already opened so it reads plaque
                h.put(0x7EF280 + 0x1B, 0x20)  # Castle moat already opened
                h.put(0x7E04C6, 0x00)
                h.call("PedestalPlaque", y=1, long_return=False, db=0x30)
                self.assertEqual(shown, [expected_msg], f"Area ${area:02X} failed Book read")

            # 2. Castle Moat ($1B) unopened triggers drawbridge ($04C6=2) + CameraCache + msg $029B
            shown.clear()
            h.put(0x7E008A, 0x1B)
            h.put(0x7EF280 + 0x1B, 0x00)
            h.put(0x7E04C6, 0x00)
            h.put16(0x7E0618, 0x0345)
            h.call("PedestalPlaque", y=1, long_return=False, db=0x30)
            self.assertEqual(h.get(0x7E04C6), 0x02)
            self.assertEqual(h.get16(self.labels["Oracle_CameraCache"]), 0x0345)
            self.assertEqual(shown, [0x029B])

            # 3. Zora Temple ($1E) unopened with SongFlag==3 triggers $04C6=1, clears SongFlag, no msg
            shown.clear()
            h.put(0x7E008A, 0x1E)
            h.put(0x7EF29E, 0x00)
            h.put(0x7E04C6, 0x00)
            song_flag = self.labels["Oracle_SongFlag"]
            h.put(song_flag, 0x03)
            h.call("PedestalPlaque", y=1, long_return=False, db=0x30)
            self.assertEqual(h.get(0x7E04C6), 0x01)
            self.assertEqual(h.get(song_flag), 0x00)
            self.assertEqual(shown, [])

            # 4. Unread (Y=0, A pressed $F6=$80) on unmapped area shows !PedestalMsg_Hylian ($00B6)
            shown.clear()
            h.put(0x7E008A, 0x05)
            h.put(0x7E00F6, 0x80)
            h.call("PedestalPlaque", y=0, long_return=False, db=0x30)
            self.assertEqual(shown, [0x00B6])
        finally:
            h.close()


if __name__ == "__main__":
    unittest.main()

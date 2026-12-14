#!/usr/bin/env python3
"""Focused contract + compiled 65816 tests for Act III dialogue bindings ($0281-$0288),
OOSD Crypt/Armory registry hygiene, and non-temp Sky Soaring unlock
(!ENABLE_BETA1_TEMP_UNLOCKS = 0).
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Tests"))

from _lakesnes_cache import find_lakesnes, load_lakesnes_lib
from d4_compiled_fight_check import Cpu, Fixture

SRAM_FLUTE = 0x7EF34C
SRAM_SWORD = 0x7EF359
SRAM_SKY_SOAR = 0x7EF3B2
SRAM_SONG_BITS = 0x7EF3B9
SRAM_OWL_FLAGS = 0x7EF42F
OW_AREA = 0x7E008A
SUBSCREEN_AREA = 0x7E040A
MSG_LO = 0x7F5FE0
MSG_HI = 0x7F5FE1
MSG_COUNT = 0x7F5FE2


class Act3DialogueGatesTests(unittest.TestCase):
    def test_expanded_dungeons_crypt_and_armory_hygiene(self) -> None:
        reg = json.loads((ROOT / "Data/dungeons/expanded_dungeons.json").read_text(encoding="utf-8"))
        by_id = {entry["id"]: entry for entry in reg["dungeons"]}

        crypt = by_id["0x24"]
        self.assertEqual(crypt["name"], "Graveyard Shadow Crypt")
        self.assertEqual(crypt.get("rooms"), ["0x113"])

        armory = by_id["0x26"]
        self.assertEqual(armory["name"], "Hyrule Garrison Armory")
        armory_rooms = armory.get("rooms", [])
        # 0x0E9 (Harbor Boat), 0x0AD (D5 Glacia), 0x0C0 (D7 Ship), 0x11D (Mayoral Basement) must not collide
        for colliding in ("0x0E9", "0x0AD", "0x0C0", "0x11D"):
            self.assertNotIn(colliding, armory_rooms)
        self.assertEqual(armory_rooms, ["0x147", "0x148"])

        # Ensure zero duplicate room ownership across all OOSD entries
        seen: dict[int, str] = {}
        for entry in reg["dungeons"]:
            for r in entry.get("rooms", []):
                rid = int(r, 16)
                self.assertNotIn(rid, seen, f"Room {r} duplicated in {seen.get(rid)} and {entry['id']}")
                seen[rid] = entry["id"]

    def test_approved_messages_0281_to_0288_and_asm_bindings(self) -> None:
        bundle = json.loads((ROOT / "Data/dialogue/expanded_messages.json").read_text(encoding="utf-8"))
        by_abs = {0x18D + int(m["id"]): m["text"] for m in bundle["messages"]}

        expected_snippets = {
            0x0281: ("Whew! That updraft tossed me", "Elder Gentari awaits you!"),
            0x0282: ("The Wind Tribe told us how", "Tower of the Triforce!"),
            0x0283: ("You got the Tempest Harp!", "ancient wind seals."),
            0x0284: ("Essence sleeps.", "Only a song older than", "these isles could wake it."),
            0x0285: ("The wind seal is broken!", "meet you within the depths."),
            0x0286: ("The eighth Essence is yours!", "cloud floor is giving way!"),
            0x0287: ("Hoo hoot! Look who made it", "Play it, and choose the SKY."),
            0x0288: ("Hoo hoo! Your Soaring song", "in the Abyss you have been."),
        }
        for mid, parts in expected_snippets.items():
            self.assertIn(mid, by_abs, f"Missing expanded message 0x{mid:04X}")
            txt = by_abs[mid]
            # Strip valid [X:NN] tokens before checking for dropped colon/em-dash glyphs
            cleaned = re.sub(r"\[[A-Z0-9]+(?::[0-9A-F]{1,2})?\]", "", txt)
            self.assertNotIn(":", cleaned, f"Dropped colon in 0x{mid:04X}")
            self.assertNotIn("\u2014", cleaned, f"Dropped em-dash in 0x{mid:04X}")
            for part in parts:
                self.assertIn(part, txt, f"0x{mid:04X} missing approved text {part!r}")

        reg = json.loads((ROOT / "Data/dialogue/message_registry.json").read_text(encoding="utf-8"))
        expanded_end = int(str(reg["current_expanded_end"]), 16)
        next_append = int(str(reg["next_append_id"]), 16)
        self.assertGreaterEqual(expanded_end, 0x0288)
        self.assertEqual(next_append, expanded_end + 1)

        for mid in range(0x0281, 0x0289):
            owning = [
                r for r in reg["ranges"]
                if int(str(r["start"]), 16) <= mid <= int(str(r["end"]), 16)
            ]
            self.assertEqual(len(owning), 1, f"0x{mid:04X} must be owned by exactly one range")
            self.assertEqual(owning[0]["status"], "occupied")
            self.assertEqual(owning[0]["expected_content"], "authored")
            self.assertEqual(owning[0]["owner"], "act3-dialogue-gates")

        gate_src = (ROOT / "Dungeons/sky_d8_gate.asm").read_text(encoding="utf-8")
        for token in (
            "!SkyMsg_Rescue4F          = $0281",
            "!SkyMsg_HarpCeremony      = $0282",
            "!SkyMsg_HarpItemGet       = $0283",
            "!SkyMsg_FaroreSealed      = $0284",
            "!SkyMsg_FaroreUnsealBeat  = $0285",
            "!SkyMsg_FaroreOpen        = $0285",
        ):
            self.assertIn(token, gate_src)

        eighth_src = (ROOT / "Dungeons/sky_d8_eighth_essence.asm").read_text(encoding="utf-8")
        self.assertIn("!SkyD8_EssenceHintMsg = $0286", eighth_src)

        owl_src = (ROOT / "Sprites/NPCs/eon_owl.asm").read_text(encoding="utf-8")
        self.assertIn("!EonOwl_Windmill_AbyssMsg = $0288", owl_src)
        self.assertIn("!EonOwl_Garrison_SoaringMsg     = $0287", owl_src)

        watch_src = (ROOT / "Items/sky_watch_log.asm").read_text(encoding="utf-8")
        self.assertIn("!SKY_SOARING_WATCH_LOG_MESSAGE ?= $0287", watch_src)

    def test_nontemp_sky_soaring_garrison_owl_unlock_without_beta1_temp_unlocks(self) -> None:
        lakesnes = find_lakesnes()
        if lakesnes is None:
            self.skipTest("LakeSNES shared library not available")
        lib = load_lakesnes_lib(lakesnes=lakesnes, cpu_cls=Cpu)

        with tempfile.TemporaryDirectory(prefix="oos-nontemp-sky-soar-") as td:
            folder = Path(td)
            rom_path = folder / "garrison_owl.sfc"
            rom_path.write_bytes(bytes(0x400000))
            asm = folder / "garrison_owl.asm"
            asm.write_text(f"""lorom
incsrc "{ROOT / 'Util/macros.asm'}"
incsrc "{ROOT / 'Core/structs.asm'}"
incsrc "{ROOT / 'Core/ram.asm'}"

!ENABLE_BETA1_TEMP_UNLOCKS = 0
!ENABLE_SKY_OVERWORLD_ROUTE = 1
!OCARINA_SONGS_ENGINE_INCLUDED = 1
!SKY_SOARING_WATCH_LOG_MESSAGE = $FFFF

namespace Oracle
{{
incsrc "{ROOT / 'Core/sram.asm'}"
incsrc "{ROOT / 'Core/symbols.asm'}"
incsrc "{ROOT / 'Core/sprite_macros.asm'}"
incsrc "{ROOT / 'Sprites/sprite_registry_ids.asm'}"

MSG_LO          = $7F5FE0
MSG_HI          = $7F5FE1
MSG_COUNT       = $7F5FE2
OcarinaSongBits = $7EF3B9

; Minimal Ocarina_SongLearned_Bank6A stub mirroring Items/ocarina_songs_engine.asm:
; song 3 (Soaring) is bit 2 ($04) in OcarinaSongBits ($7EF3B9) when bit 7 ($80) is set,
; or Flute ($7EF34C) >= 4 in legacy saves.
org $6AA000
Ocarina_SongLearned_Bank6A:
  PHP : SEP #$30
  LDA.l OcarinaSongBits : BPL .legacy
    AND.b #$04 : BEQ .no
    PLP : SEC : RTL
.legacy
  LDA.l Flute : CMP.b #$04 : BCC .no
    PLP : SEC : RTL
.no
  PLP : CLC : RTL

; Sprite_ShowSolicitedMessage stub (already defined in Core/symbols.asm)
org Sprite_ShowSolicitedMessage
  PHP : SEP #$20
  STA.l MSG_LO
  TYA : STA.l MSG_HI
  LDA.l MSG_COUNT : INC A : STA.l MSG_COUNT
  PLP : SEC : RTL

org $2B9000
incsrc "{ROOT / 'Items/sky_watch_log.asm'}"

; Include only Garrison Owl Bank $6A routines from eon_owl.asm by matching exact source defines
!EonOwl_Garrison_SoaringMsg     = $0287
!EonOwl_Garrison_NeedSoaringMsg = $00E6

org $6A9100
Drive_GarrisonPrep:
  LDA.b $8A : CMP.b #$8B : BEQ .is_g
  CMP.b #$83 : BNE .not_g
.is_g
  LDA.b #$06 : STA.w SprAction, X
.not_g
  RTL

Drive_GarrisonMain:
  LDA.b $8A : CMP.b #$8B : BEQ .area_ok
  CMP.b #$83 : BNE .done
  LDA.w $040A : CMP.b #$8B : BNE .done
.area_ok
  LDA.b #$03 : JSL Ocarina_SongLearned_Bank6A : BCC .need_soaring
  LDY.b #(!EonOwl_Garrison_SoaringMsg>>8)
  LDA.b #(!EonOwl_Garrison_SoaringMsg&$FF)
  JSL Sprite_ShowSolicitedMessage
  BCC .done
    JSL SkyWatchLog_GrantFromGarrisonOwl
  RTL
.need_soaring
  LDY.b #(!EonOwl_Garrison_NeedSoaringMsg>>8)
  LDA.b #(!EonOwl_Garrison_NeedSoaringMsg&$FF)
  JSL Sprite_ShowSolicitedMessage
.done
  RTL
}}
""", encoding="utf-8")

            res = subprocess.run(
                ["asar", "--no-title-check", "--fix-checksum=off", "--symbols=wla", str(asm), str(rom_path)],
                capture_output=True, text=True,
            )
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            syms = {
                m[3]: int(m[1] + m[2], 16)
                for m in re.finditer(r"(?m)^([\dA-Fa-f]{2}):([\dA-Fa-f]{4}) (\S+)$",
                                     rom_path.with_suffix(".sym").read_text(encoding="utf-8"))
            }
            fx = Fixture(lib, rom_path.read_bytes(), syms)
            try:
                def call_long(label: str, x: int = 0) -> None:
                    addr = syms[label]
                    fx.cpu.k = addr >> 16
                    fx.cpu.pc = addr & 0xFFFF
                    fx.cpu.x = x
                    fx.cpu.mf = fx.cpu.xf = True
                    # Push RTL return sentinel $00:0000 (pc-1)
                    fx.cpu.sp = 0x01FC
                    fx.ram[0x01FD] = 0xFF
                    fx.ram[0x01FE] = 0xFF
                    fx.ram[0x01FF] = 0x00
                    for _ in range(500):
                        if fx.cpu.k == 0x00 and fx.cpu.pc == 0x0000:
                            return
                        fx.lib.cpu_runOpcode(fx.p)
                    self.fail(f"{label} did not RTL")

                # 1. Without Song of Soaring: shows $00E6, SkySoaringLearned stays 0
                fx.put(OW_AREA, 0x8B)
                fx.put(SUBSCREEN_AREA, 0x8B)
                fx.put(SRAM_SONG_BITS, 0x81)  # active bit + Healing only, no Soaring (bit 2)
                fx.put(SRAM_FLUTE, 0x02)
                fx.put(SRAM_SKY_SOAR, 0x00)
                fx.put(MSG_COUNT, 0x00)
                call_long("Oracle_Drive_GarrisonMain")
                self.assertEqual(fx.get(SRAM_SKY_SOAR), 0x00)
                self.assertEqual(fx.get(MSG_LO) | (fx.get(MSG_HI) << 8), 0x00E6)

                # 2. With Song of Soaring learned (OcarinaSongBits bit 2) & Sword=0 (no L4, no beta1_temp_unlocks):
                #    shows approved $0287 and grants SkySoaringLearned=$A5 + SFX $3E!
                fx.put(SRAM_SONG_BITS, 0x84)
                fx.put(SRAM_SWORD, 0x00)
                fx.put(SRAM_SKY_SOAR, 0x00)
                fx.put(0x7E012E, 0x00)
                call_long("Oracle_Drive_GarrisonMain")
                self.assertEqual(fx.get(SRAM_SKY_SOAR), 0xA5)
                self.assertEqual(fx.get(MSG_LO) | (fx.get(MSG_HI) << 8), 0x0287)
                self.assertEqual(fx.get(0x7E012E), 0x3E)
            finally:
                fx.close()


if __name__ == "__main__":
    unittest.main()

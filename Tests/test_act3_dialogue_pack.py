#!/usr/bin/env python3
"""Compiled 65816 + ROM verification for Act III Story & Peacetime Dialogue Pack ($029B..$02AE).

Verifies all 20 approved message slots (scawful 2026-12-07 'approve all'):
  - Group 1 ($029B..$02A2): 7 Pedestal plaques (pedestal.asm; keeping $00B6 Hylian fallback)
    + D8 Tower of the Triforce Scroll (book_of_secrets.asm & mermaid.asm).
  - Group 2 ($02A3..$02A5): Post-D7 Moblin Siege reactions (Wayward villager/elder + OW $0B Castle Guard).
  - Group 3 ($02A6..$02A7): Princess Zelda reveal & post-reveal guidance (impa.asm, Q4 Opt A).
  - Group 4 ($02A8..$02A9): Old Maku Tree fallen/dormant & dying-breath 8-Essence Seed (maku_tree.asm, Q5 Opt A; $5A Girl Maku untouched).
  - Group 5 ($02AA..$02AE): Post-credits Peacetime epilogues (Reborn Maku, Zelda, Link's House OW $33 sign, Wayward villager, OW $0B Castle Guard).
"""
from __future__ import annotations

import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Tests"))
sys.path.insert(0, str(ROOT / "Scripts/Generate"))

import test_ferryman_garo_crescent_farore as _harness  # noqa: E402
import validate_expanded_message_source as vems  # noqa: E402

DEFAULT_ROM = Path(
    os.environ.get("OOS_ACT3_DIALOGUE_ROM")
    or os.environ.get("OOS_TEST_ROM")
    or (ROOT / "Roms/oos168x.sfc")
)

EXPECTED_CANONICAL_STRINGS: dict[int, str] = {
    0x029B: "[S:02]By Kalyxo's oath,[2]this moat bars[3]the restless sea.[K][V]Read the old seal[V]with true eyes,[V]and let it wake.",
    0x029C: "[S:02]Beneath red stone[2]sleep crystals of[3]the first Mirror.[K][V]Goron hammers dug[V]too deep, and the[V]Abyss answered.",
    0x029D: "[S:02]Here sleeps the[2]prisoner of the[3]Eon Abyss.[K][V]Only a Maku Seed[V]of eight Essences[V]unseals this gate.",
    0x029E: "[S:02]Calm waters keep[2]the Shrine of[3]Wisdom.[K][V]Zora sages carved[V]this trial to[V]test clear sight.",
    0x029F: "[S:02]Stone yields only[2]to an unbending[3]arm.[K][V]Claim the strength[V]within to earn[V]Power's Pendant.",
    0x02A0: "[S:02]Step where shadow[2]grows deepest,[3]without turning.[K][V]The final Pendant[V]wakes the sacred[V]blade of Kalyxo.",
    0x02A1: "[S:02]These temple[2]waters answer no[3]mortal hand.[K][V]Play the Zora's[V]song here to part[V]the hidden way.",
    0x02A2: "[S:02]Above the clouds[2]rises the Tower[3]of the Triforce.[K][V]Loomi and Wind[V]Tribe kept the[V]eighth Essence[K][V]beyond reach of[V]any shadow from[V]the Abyss below.",
    0x02A3: "[S:02]Moblins raided[2]the square! Stay[3]sharp, [L]![K][V]Impa still waits[V]inside the Hall[V]of Secrets.",
    0x02A4: "[S:02]Dark beasts pour[2]across Kalyxo[3]since dusk fell.[K][V]Even the Maku[V]glade has fallen[V]eerily silent[...]",
    0x02A5: "[S:02]Moblins breached[2]the outer wall![3]We hold the gate![K][V]A dread power[V]stirs inside the[V]upper keep now[...]",
    0x02A6: "[W:02][S:03]Forgive my guise,[2][L]. I am[3]Princess Zelda.[K][V]I came in secret[V]to aid Farore.[V]Now Maku fell[...][K][V]Claim the eighth[V]Essence in the[V]Sky for his Seed.",
    0x02A7: "[W:02][S:03]I will guard this[2]Hall while the[3]siege endures.[K][V]Unite all eight[V]Essences, then[V]wake Maku's Seed!",
    0x02A8: "[W:02][S:03]The scarred trunk[2]is still[...][3]A soft voice hums.[K][V]A golden Seed[V]sleeps within me.[V]Bring all eight[K][V]Essences to wake[V]my last light.[V]My kin stays safe.",
    0x02A9: "[W:02][S:03][L][...] All[2]eight Essences[3]warm my roots.[K][V]Take my last gift[V]- the Maku Seed.[V]Unseal the gate[K][V]of the Fortress,[V]and let Kalyxo[V]bloom once more.",
    0x02AA: "[W:02][S:03]Ah, [L]! Feel[2]the warm breeze[3]in my new leaves![K][V]Old roots sleep,[V]yet Kalyxo blooms[V]bright once more.",
    0x02AB: "[W:02][S:03]You did it, [L]![2]Farore and Kalyxo[3]are safe at last.[K][V]Hyrule owes you[V]its peace again.[V]Thank you, hero.",
    0x02AC: "[S:02]Dawn breaks calm[2]over Kalyxo's[3]quiet shore.[K][V]Rest well, [L],[V]or roam the isle[V]in newfound peace.",
    0x02AD: "[S:02]The Moblins fled[2]at sunrise! Our[3]square is lively![K][V]Three cheers for[V][L], the hero[V]of Kalyxo!",
    0x02AE: "[S:02]The shadow left[2]the upper keep[3]and our moat![K][V]Walk tall, [L].[V]Kalyxo Castle[V]salutes you!",
}


def snes_to_pc(addr: int) -> int:
    bank = (addr >> 16) & 0x7F
    off = addr & 0xFFFF
    return (bank * 0x8000) + (off - 0x8000)


class Act3DialogueSourceTests(unittest.TestCase):
    def test_01_registry_and_expanded_messages_allocation(self) -> None:
        reg = json.loads((ROOT / "Data/dialogue/message_registry.json").read_text())
        self.assertEqual(reg["current_expanded_end"], "0x2AE")
        self.assertEqual(reg["next_append_id"], "0x2AF")
        owners = {(r["start"], r["end"]): r["owner"] for r in reg["ranges"]}
        self.assertEqual(owners.get(("0x299", "0x299")), "lost-woods-squirrel")
        self.assertEqual(owners.get(("0x29A", "0x29A")), "volcanic-2a")
        self.assertEqual(owners.get(("0x29B", "0x2AE")), "act3-dialogue-pack")

        em = json.loads((ROOT / "Data/dialogue/expanded_messages.json").read_text())
        self.assertEqual(em["counts"]["expanded"], 290)
        self.assertEqual(len(em["messages"]), 290)

    def test_02_group1_pedestal_and_d8_scroll_constants(self) -> None:
        ped = (ROOT / "Sprites/Objects/pedestal.asm").read_text()
        expected = {
            "!PedestalMsg_CastleMoat": "$029B",
            "!PedestalMsg_GoronDesert": "$029C",
            "!PedestalMsg_Fortress": "$029D",
            "!PedestalMsg_ShrineWisdom": "$029E",
            "!PedestalMsg_ShrinePower": "$029F",
            "!PedestalMsg_ShrineCourage": "$02A0",
            "!PedestalMsg_ZoraTemple": "$02A1",
            "!PedestalMsg_Hylian": "$00B6",
        }
        for sym, val in expected.items():
            self.assertRegex(ped, rf"{re.escape(sym)}\s*=\s*{re.escape(val)}")

        book = (ROOT / "Items/book_of_secrets.asm").read_text()
        self.assertRegex(book, r"!BookMsg_D8_SkyTower\s*=\s*\$02A2")
        mermaid = (ROOT / "Sprites/NPCs/mermaid.asm").read_text()
        self.assertRegex(mermaid, r"!LibrarianMsg_ScrollD8\s*=\s*\$02A2")

    def test_03_group3_impa_and_group4_maku_constants(self) -> None:
        impa = (ROOT / "Sprites/NPCs/impa.asm").read_text()
        self.assertRegex(impa, r"!ImpaZelda_MsgReveal\s*=\s*\$02A6")
        self.assertRegex(impa, r"!ImpaZelda_MsgPostReveal\s*=\s*\$02A7")
        self.assertRegex(impa, r"!ImpaZelda_MsgPeacetime\s*=\s*\$02AB")

        maku = (ROOT / "Sprites/NPCs/maku_tree.asm").read_text()
        self.assertRegex(maku, r"!MakuSeed_Message\s*=\s*\$01BC")
        self.assertRegex(maku, r"!OldMaku_MsgFallenDormant\s*=\s*\$02A8")
        self.assertRegex(maku, r"!OldMaku_MsgDyingBreathSeed\s*=\s*\$02A9")
        self.assertRegex(maku, r"!OldMaku_MsgRebornPeace\s*=\s*\$02AA")
        self.assertIn("GirlMaku_Interact", maku, "$5A Girl Maku must remain intact")


@unittest.skipUnless(
    DEFAULT_ROM.exists() and _harness.DEFAULT_LAKESNES.exists(),
    f"Compiled Act3Dialogue ROM ({DEFAULT_ROM}) or LakeSNES missing",
)
class Act3DialogueCompiledTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tmpdir = tempfile.TemporaryDirectory(prefix="oos_act3_dialogue_")
        cls.rom_bytes = DEFAULT_ROM.read_bytes()
        sym_path = DEFAULT_ROM.with_suffix(".sym")
        if not sym_path.exists():
            sym_path = Path(str(DEFAULT_ROM) + ".sym")
        cls.labels = _harness.parse_wla_symbols(sym_path)
        bin_path = _harness.compile_harness(Path(cls.tmpdir.name), _harness.DEFAULT_LAKESNES)
        cls.client = _harness.HarnessClient(bin_path, DEFAULT_ROM)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.client.close()
        cls.tmpdir.cleanup()

    def test_01_all_20_encoded_payloads_match_approved_bytes(self) -> None:
        for mid, raw_text in EXPECTED_CANONICAL_STRINGS.items():
            label = f"Act3Msg_{mid:03X}"
            self.assertIn(label, self.labels, f"Missing compiled label {label}")
            addr = self.labels[label]
            self.assertEqual((addr >> 16) & 0xFF, 0x2E, f"{label} expected in Bank $2E, got ${addr:06X}")
            expected = vems._encode_message_text(raw_text, mid)
            pc = snes_to_pc(addr)
            actual = self.rom_bytes[pc : pc + len(expected)]
            self.assertEqual(actual, expected, f"Compiled bytes mismatch for {label} (${mid:04X})")

    def test_02_install_pointers_populates_029b_to_02ae_without_clobbering_neighbors(self) -> None:
        c = self.client
        c.reset_wram()
        # Sentinel values at $0299 (squirrel), $029A (Quarter Magic), and $02AF (next free)
        for mid, sentinel in ((0x0299, 0x112233), (0x029A, 0x445566), (0x02AF, 0x778899)):
            base = 0x7F71C0 + mid * 3
            c.wb(base + 0, sentinel & 0xFF)
            c.wb(base + 1, (sentinel >> 8) & 0xFF)
            c.wb(base + 2, (sentinel >> 16) & 0xFF)

        c.jsl(self.labels["Act3Dialogue_InstallMessagePointers"], m8=False, x8=False)

        for mid in range(0x029B, 0x02AF):
            base = 0x7F71C0 + mid * 3
            got = c.rb(base) | (c.rb(base + 1) << 8) | (c.rb(base + 2) << 16)
            want = self.labels[f"Act3Msg_{mid:03X}"]
            self.assertEqual(got, want, f"Pointer $02{mid & 0xFF:02X} mismatch: got ${got:06X}, want ${want:06X}")

        for mid, sentinel in ((0x0299, 0x112233), (0x029A, 0x445566), (0x02AF, 0x778899)):
            base = 0x7F71C0 + mid * 3
            got = c.rb(base) | (c.rb(base + 1) << 8) | (c.rb(base + 2) << 16)
            self.assertEqual(got, sentinel, f"Neighbor pointer ${mid:04X} was clobbered!")

    def test_03_wayward_override_siege_elder_and_peacetime_precedence(self) -> None:
        c = self.client
        fn = self.labels["Act3Dialogue_CheckWaywardOverride"]
        slot = 2

        def call_wayward(area: int, subtype: int, flags: int, world: int = 0, indoors: int = 0) -> tuple[bool, int]:
            c.reset_wram()
            c.wb(0x7E001B, indoors)
            c.wb(0x7E008A, area)
            c.wb(0x7EF3CA, world)
            c.wb(0x7EF3D4, flags)
            c.wb(0x7E0E30 + slot, subtype)
            res = c.jsl(fn, x=slot, m8=True, x8=True)
            msg = (res["A"] & 0xFF) | ((res["Y"] & 0xFF) << 8)
            return bool(res["C"]), msg

        # Pre-siege -> no override
        self.assertEqual(call_wayward(0x23, 0x03, 0x00)[0], False)
        # Siege ($08) on OW $23: Postman/Granny -> $02A3; WiseElder ($0F) & McElder ($11) -> $02A4
        self.assertEqual(call_wayward(0x23, 0x03, 0x08), (True, 0x02A3))
        self.assertEqual(call_wayward(0x23, 0x0B, 0x08), (True, 0x02A3))
        self.assertEqual(call_wayward(0x23, 0x0F, 0x08), (True, 0x02A4))
        self.assertEqual(call_wayward(0x23, 0x11, 0x08), (True, 0x02A4))
        # Peacetime ($04) takes precedence even if Siege bit ($08) is also set!
        self.assertEqual(call_wayward(0x23, 0x03, 0x0C), (True, 0x02AD))
        self.assertEqual(call_wayward(0x23, 0x0F, 0x04), (True, 0x02AD))
        # Malon ($01), Peddler ($02), MilkCart ($00), and non-$23 Ranch ($00) untouched
        self.assertEqual(call_wayward(0x23, 0x01, 0x08)[0], False)
        self.assertEqual(call_wayward(0x23, 0x02, 0x04)[0], False)
        self.assertEqual(call_wayward(0x00, 0x03, 0x08)[0], False)
        self.assertEqual(call_wayward(0x23, 0x03, 0x08, indoors=1)[0], False)

        # P1 guard: Act3Dialogue_CheckWaywardQuestIdx preserves active Postman/Carpenter/Anju
        # quests & rewards and Sweet Granny +2 heart heal during both Siege and Peacetime!
        qfn = self.labels["Act3Dialogue_CheckWaywardQuestIdx"]

        def call_quest_idx(idx: int, subtype: int, flags: int) -> tuple[bool, int]:
            c.reset_wram()
            c.wb(0x7E001B, 0)
            c.wb(0x7E008A, 0x23)
            c.wb(0x7EF3CA, 0)
            c.wb(0x7EF3D4, flags)
            c.wb(0x7E0E30 + 2, subtype)
            res = c.jsl(qfn, a=idx, x=2, m8=True, x8=True)
            msg = (res["A"] & 0xFF) | ((res["Y"] & 0xFF) << 8)
            return bool(res["C"]), msg

        for active_idx, subtype in ((6, 3), (7, 3), (8, 3), (10, 4), (11, 4), (13, 6), (14, 6), (16, 11)):
            for fl in (0x08, 0x04, 0x0C):
                self.assertEqual(
                    call_quest_idx(active_idx, subtype, fl)[0],
                    False,
                    f"Active quest/heal idx {active_idx} must NEVER lock out under flags ${fl:02X}",
                )
        # Completed-idle and Elder chat indices DO override cleanly
        self.assertEqual(call_quest_idx(9, 3, 0x08), (True, 0x02A3))   # PostDone Siege
        self.assertEqual(call_quest_idx(12, 4, 0x04), (True, 0x02AD))  # CarpDone Peacetime
        self.assertEqual(call_quest_idx(15, 6, 0x08), (True, 0x02A3))  # AnjuDone Siege
        self.assertEqual(call_quest_idx(17, 11, 0x0C), (True, 0x02AD)) # GrannyChat Peacetime
        self.assertEqual(call_quest_idx(18, 0x0F, 0x08), (True, 0x02A4)) # ElderChat Siege

        # P1 guard: WaywardRoster_ShowSolicitedMsg must NOT override active trading-quest
        # offer ($02, e.g. mc_elder $11 on OW $23) during Siege or Peacetime, while still
        # overriding idle pre ($00) / post ($06) chatter.
        roster_fn = self.labels["WaywardRoster_ShowSolicitedMsg"]
        load_args_fn = self.labels["WaywardRoster_LoadMsgArgs"]
        show_msg_fn = self.labels["Sprite_ShowSolicitedMessageIfPlayerFacing"]
        check_ovr_fn = self.labels["Act3Dialogue_CheckWaywardOverride"]
        # Verify compiled bytes at WaywardRoster_ShowSolicitedMsg:
        #   STA.b $00 (85 00) ; CMP.b #$02 (C9 02) ; BEQ .normal (F0 0C)
        #   JSL Act3Dialogue_CheckWaywardOverride (22 lo hi bank)
        pc_roster = snes_to_pc(roster_fn)
        prologue = self.rom_bytes[pc_roster : pc_roster + 10]
        self.assertEqual(
            prologue[:6],
            bytes([0x85, 0x00, 0xC9, 0x02, 0xF0, 0x0C]),
            f"Expected STA $00; CMP #$02; BEQ +$0C guard at WaywardRoster_ShowSolicitedMsg, got {prologue.hex()}",
        )
        self.assertEqual(prologue[6], 0x22)
        self.assertEqual(
            prologue[7] | (prologue[8] << 8) | (prologue[9] << 16),
            check_ovr_fn,
        )
        # Confirm .normal target (pc + 6 + 12 = pc + 18) is LDA $00; JSR WaywardRoster_LoadMsgArgs; JSL Sprite_ShowSolicitedMessageIfPlayerFacing
        normal_bytes = self.rom_bytes[pc_roster + 18 : pc_roster + 27]
        self.assertEqual(normal_bytes[:3], bytes([0xA5, 0x00, 0x20]))
        self.assertEqual(normal_bytes[3] | (normal_bytes[4] << 8), load_args_fn & 0xFFFF)
        self.assertEqual(normal_bytes[5], 0x22)
        self.assertEqual(
            normal_bytes[6] | (normal_bytes[7] << 8) | (normal_bytes[8] << 16),
            show_msg_fn,
        )

    def test_04_castle_guard_allied_gate_on_ow_0b(self) -> None:
        c = self.client
        fn = self.labels["Act3Dialogue_IsCastleGuardAllied"]

        def is_allied(area: int, flags: int, world: int = 0, indoors: int = 0) -> bool:
            c.reset_wram()
            c.wb(0x7E001B, indoors)
            c.wb(0x7E008A, area)
            c.wb(0x7EF3CA, world)
            c.wb(0x7EF3D4, flags)
            return bool(c.jsl(fn, m8=True, x8=True)["C"])

        self.assertFalse(is_allied(0x0B, 0x00))
        self.assertTrue(is_allied(0x0B, 0x08))   # Siege active
        self.assertTrue(is_allied(0x0B, 0x04))   # Peacetime
        self.assertTrue(is_allied(0x0B, 0x0C))   # Both bits
        self.assertFalse(is_allied(0x1B, 0x08))  # Castle Moat untouched
        self.assertFalse(is_allied(0x0B, 0x08, world=0x40))
        self.assertFalse(is_allied(0x0B, 0x04, indoors=1))

        # Source check: allied CastleGuardInteract marks guard impervious (SprDefl |= $06, SprGfxProps |= $40)
        asm_src = (ROOT / "Core/act3_dialogue_pack.asm").read_text(encoding="utf-8")
        self.assertIn("LDA.w SprDefl, X : ORA.b #$06 : STA.w SprDefl, X", asm_src)
        self.assertIn("LDA.w SprGfxProps, X : ORA.b #$40 : STA.w SprGfxProps, X", asm_src)
        menu_src = (ROOT / "Menu/menu.asm").read_text(encoding="utf-8")
        self.assertIn("assert pc() <= $2E9E00", menu_src)

    def test_05_links_house_ow_33_sign_peacetime_override(self) -> None:
        c = self.client
        fn = self.labels["Act3Dialogue_CheckLinksHouseSign"]

        def read_sign(area: int, orig_msg: int, flags: int, world: int = 0) -> int:
            c.reset_wram()
            c.wb(0x7EF3CA, world)
            c.wb(0x7EF3D4, flags)
            res = c.jsl(fn, a=orig_msg, y=area * 2, m8=False, x8=False)
            return res["A"] & 0xFFFF

        # Pre-clear OW $33 sign keeps original message
        self.assertEqual(read_sign(0x33, 0x0011, 0x00), 0x0011)
        self.assertEqual(read_sign(0x33, 0x0011, 0x08), 0x0011)  # Siege does NOT override $33 sign
        # Peacetime OW $33 sign returns $02AC
        self.assertEqual(read_sign(0x33, 0x0011, 0x04), 0x02AC)
        # Other OW screens and DW $73 preserve original message even in Peacetime
        self.assertEqual(read_sign(0x23, 0x0012, 0x04), 0x0012)
        self.assertEqual(read_sign(0x33, 0x0011, 0x04, world=0x40), 0x0011)

    def test_06_impa_zelda_and_old_maku_tree_state_messages(self) -> None:
        c = self.client
        # Impa -> Zelda reveal ($02A6), post-reveal ($02A7), peacetime ($02AB) in HoS ($0012)
        impa_fn = self.labels["Impa_SelectSanctuaryMessage"]
        c.reset_wram()
        c.wb(0x7E001B, 0x01)  # indoors
        c.wb(0x7E00A0, 0x12)  # Room $0012 Hall of Secrets
        c.wb(0x7E00A1, 0x00)
        # Pre-Old-Maku-fallen (!MakuTree_SiegeActive alone) still returns normal hints ($0240)
        c.wb(0x7EF3D4, 0x08)
        r0 = c.jsl(impa_fn, m8=True, x8=True)
        self.assertEqual((r0["A"] & 0xFF) | ((r0["Y"] & 0xFF) << 8), 0x0240)
        # Old Maku fallen + Siege active, pre-talk frames select $02A6 WITHOUT prematurely setting $20
        c.wb(0x7EF3D4, 0x18)  # !MakuTree_SiegeActive | !MakuTree_OldMakuDead
        c.wb(0x7E0E90, 0x03)  # SprMiscD slot 0
        r1 = c.jsl(impa_fn, m8=True, x8=True)
        self.assertEqual((r1["A"] & 0xFF) | ((r1["Y"] & 0xFF) << 8), 0x02A6)
        self.assertEqual(c.rb(0x7EF3D4) & 0x20, 0, "Must not flip ZeldaRevealed before player talks")
        self.assertEqual(c.rb(0x7E0E90), 0x03)
        # Actual talk ($05EE46 Impa_SetSpawnPointFlag) commits !MakuTree_ZeldaRevealed ($20) & zeroes SprMiscD
        c.jsl(self.labels["Impa_SetSpawnPointFlag"], a=0xA0, m8=True, x8=True)
        self.assertNotEqual(c.rb(0x7EF3D4) & 0x20, 0)
        self.assertEqual(c.rb(0x7E0E90), 0x00)
        # Repeat talk post-reveal -> $02A7
        r2 = c.jsl(impa_fn, m8=True, x8=True)
        self.assertEqual((r2["A"] & 0xFF) | ((r2["Y"] & 0xFF) << 8), 0x02A7)
        # Peacetime (!MakuTree_GameCleared $04) -> $02AB without per-frame SprMiscD stall
        c.wb(0x7EF3D4, 0x24)
        c.wb(0x7E0E90, 0x04)
        r3 = c.jsl(impa_fn, m8=True, x8=True)
        self.assertEqual((r3["A"] & 0xFF) | ((r3["Y"] & 0xFF) << 8), 0x02AB)
        self.assertEqual(c.rb(0x7E0E90), 0x04, "Peacetime must not re-zero SprMiscD once revealed")

        # Old Maku Tree SW $80: Fallen ($02A8), Dying-Breath 8-Essence Seed ($02A9), Reborn Peace ($02AA)
        maku_fn = self.labels["MakuTree_SelectSw80StateMessage"]
        # State 1: Fallen (< 8 essences) -> $02A8
        c.reset_wram()
        c.wb(0x7EF3D4, 0x10)  # !MakuTree_OldMakuDead
        c.wb(0x7EF37A, 0x7F)  # 7 essences
        m1 = c.jsl(maku_fn, m8=True, x8=True)
        self.assertTrue(m1["C"])
        self.assertEqual((m1["A"] & 0xFF) | ((m1["Y"] & 0xFF) << 8), 0x02A8)
        # State 3: Dying-Breath 8 Essences ($FF) -> $02A9 (grants !MakuTree_HasSeed $02)
        c.wb(0x7EF37A, 0xFF)
        m3 = c.jsl(maku_fn, m8=True, x8=True)
        self.assertTrue(m3["C"])
        self.assertEqual((m3["A"] & 0xFF) | ((m3["Y"] & 0xFF) << 8), 0x02A9)
        self.assertNotEqual(c.rb(0x7EF3D4) & 0x02, 0)
        # State 2: Reborn Peacetime (!MakuTree_GameCleared $04) -> $02AA
        c.wb(0x7EF3D4, 0x14)
        m2 = c.jsl(maku_fn, m8=True, x8=True)
        self.assertTrue(m2["C"])
        self.assertEqual((m2["A"] & 0xFF) | ((m2["Y"] & 0xFF) << 8), 0x02AA)


if __name__ == "__main__":
    unittest.main()

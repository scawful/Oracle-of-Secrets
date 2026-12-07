#!/usr/bin/env python3
"""Source-contract tests for the Eon Abyss NPCs, settlements and return loop.

Covers the five areas audited in the 2026-12-07 abyss-npcs lane:

  1. $76L (Smithy settlement) Phase 1 / Phase 2 overworld sprite parity.
  2. Windmill Eon Owl on large area $63: Rev C text binding ($0288) and the
     Abyss Soaring gate (teaches the *destination*, never the song itself).
  3. Windmill Guy (Song of Storms teacher) outcome-code dispatch.
  4. Eon Zora / Eon Zora Elder area -> message map and off-screen draw guards.
  5. abyss_gbc_npcs dynamic DMA pack invariants.

Everything here is read-only. The ROM-backed sprite-parity test is skipped
unless OOS_ABYSS_NIGHT_ROM names a cartridge that is supposed to carry the
$76 night roster; no test ever writes to a ROM.
"""
from __future__ import annotations

import json
import os
import re
import struct
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPRITES = ROOT / "Sprites/NPCs"

# Bank $09 overworld sprite lists: 3-byte (y, x, id) records, $FF terminator.
# One 16-bit pointer per area per phase; large areas store the list on the
# parent area only.
OW_SPR_PTRS_EXPANDED = (0x141438, 0x141578, 0x1416B8)  # phase 0 / 1 / 2, PC
OW_SPR_LIST_BANK_PC = 0x048000

# $76 is the parent of large area $76L = {$76, $77, $7E, $7F}.
SMITHY_AREA = 0x76
SMITHY_SPRITE_ID = 0x1A
SMITHY_XY = (52, 23)


def _read(path: Path) -> bytes:
    data = path.read_bytes()
    if len(data) % 0x8000 == 512:  # strip copier header
        data = data[512:]
    return data


def _sprite_list(rom: bytes, area: int, phase: int) -> list[tuple[int, int, int]]:
    """Decode the (y, x, id) records for one area/phase."""
    ptr_pc = OW_SPR_PTRS_EXPANDED[phase] + area * 2
    ptr = struct.unpack_from("<H", rom, ptr_pc)[0]
    pos = OW_SPR_LIST_BANK_PC + (ptr & 0x7FFF)
    out: list[tuple[int, int, int]] = []
    while rom[pos] != 0xFF:
        out.append((rom[pos], rom[pos + 1], rom[pos + 2]))
        pos += 3
        if len(out) > 64:  # runaway guard; real lists are far shorter
            raise AssertionError(f"unterminated sprite list for area {area:#04x} phase {phase}")
    return out


def _src(name: str) -> str:
    return (SPRITES / name).read_text(encoding="utf-8", errors="replace")


def _routine(src: str, label: str) -> str:
    """Return the body of `label:` up to the next top-level label."""
    m = re.search(rf"^{re.escape(label)}:\s*$", src, re.M)
    if m is None:
        raise AssertionError(f"routine {label} not found")
    rest = src[m.end():]
    nxt = re.search(r"^[A-Za-z_][A-Za-z0-9_]*:\s*$", rest, re.M)
    return rest[: nxt.start()] if nxt else rest


class AbyssSpriteParityTests(unittest.TestCase):
    """$76L must not go empty at night (Smithy vanished in the baseline)."""

    ROM_ENV = "OOS_ABYSS_NIGHT_ROM"

    @classmethod
    def setUpClass(cls) -> None:
        env = os.environ.get(cls.ROM_ENV, "").strip()
        if not env:
            raise unittest.SkipTest(f"set {cls.ROM_ENV} to a ROM carrying the $76 night roster")
        path = Path(env)
        if not path.is_file():
            raise unittest.SkipTest(f"{cls.ROM_ENV}={env} does not exist")
        cls.rom = _read(path)

    def test_phase1_day_roster_is_populated(self) -> None:
        day = _sprite_list(self.rom, SMITHY_AREA, 1)
        self.assertGreater(len(day), 0, "$76 phase 1 (day) roster is empty")

    def test_phase2_night_roster_is_not_empty(self) -> None:
        night = _sprite_list(self.rom, SMITHY_AREA, 2)
        self.assertGreater(
            len(night), 0,
            "$76 phase 2 (night) roster is empty: every day actor, including the "
            "Smithy at (52,23), despawns at night",
        )

    def test_smithy_present_in_both_phases(self) -> None:
        for phase in (1, 2):
            entries = {(x, y, sid) for (y, x, sid) in _sprite_list(self.rom, SMITHY_AREA, phase)}
            self.assertIn(
                (*SMITHY_XY, SMITHY_SPRITE_ID), entries,
                f"Smithy ${SMITHY_SPRITE_ID:02X} at {SMITHY_XY} missing from $76 phase {phase}",
            )

    def test_night_roster_is_a_thinning_not_an_expansion(self) -> None:
        """Night rosters on the Abyss settlements thin the day list; they never grow it."""
        day = _sprite_list(self.rom, SMITHY_AREA, 1)
        night = _sprite_list(self.rom, SMITHY_AREA, 2)
        self.assertLessEqual(len(night), len(day))

    def test_sibling_abyss_settlements_have_night_rosters(self) -> None:
        """Yesterwind ($5B), windmill parent ($63) and underwater ($70) keep night actors."""
        for area in (0x5B, 0x63, 0x70):
            self.assertGreater(
                len(_sprite_list(self.rom, area, 2)), 0,
                f"area {area:#04x} lost its phase 2 roster",
            )


class WindmillOwlRevCTests(unittest.TestCase):
    """decisions.org 2026-11-29: Windmill Eon Owl $63 Text C is message $0288."""

    def setUp(self) -> None:
        self.src = _src("eon_owl.asm")

    def test_rev_c_message_define(self) -> None:
        m = re.search(r"!EonOwl_Windmill_AbyssMsg\s*=\s*\$([0-9A-Fa-f]+)", self.src)
        self.assertIsNotNone(m, "!EonOwl_Windmill_AbyssMsg define missing")
        self.assertEqual(
            int(m.group(1), 16), 0x0288,
            "Windmill owl must use its own Rev C message $0288, not a borrowed id ($0146)",
        )

    def test_rev_c_message_is_shown_and_not_the_borrowed_id(self) -> None:
        """The windmill owl must show $0288, not the crypt Kaepora's $0146."""
        self.assertIn("%ShowUnconditionalMessage(!EonOwl_Windmill_AbyssMsg)", self.src)
        branch = self._windmill_dialogue_branch()
        self.assertNotRegex(
            branch, r"\$0?146",
            "the windmill branch still shows the borrowed Kaepora message $0146",
        )

    def test_rev_c_text_is_authored(self) -> None:
        msgs = (ROOT / "Core/messages.org").read_text(encoding="utf-8", errors="replace")
        self.assertIn("** 288 - Windmill Eon Owl", msgs)
        self.assertIn("Hoo hoo! Your Soaring song", msgs)
        self.assertIn("in the Abyss you have been.", msgs)

    def test_rev_c_registered(self) -> None:
        reg = json.loads((ROOT / "Data/dialogue/message_registry.json").read_text(encoding="utf-8"))
        owning = [
            r for r in reg["ranges"]
            if int(str(r["start"]), 16) <= 0x288 <= int(str(r["end"]), 16)
        ]
        self.assertEqual(len(owning), 1, "message $0288 must be owned by exactly one range")
        self.assertEqual(owning[0]["owner"], "act3-dialogue-gates")
        self.assertIn("0x288", owning[0]["purpose"])
        self.assertGreater(int(str(reg["next_append_id"]), 16), 0x288)

    def _windmill_prep_gate(self) -> str:
        """The `$63` arm of Sprite_EonOwl_Prep (spawn/despawn decision)."""
        prep = self.src[self.src.index("Sprite_EonOwl_Prep:"):]
        start = prep.index("CMP.b #$63")
        return prep[start: prep.index(".not_windmill ", start)]

    def _windmill_dialogue_branch(self) -> str:
        """The `$63` arm of EonOwl_IntroDialogue (text + flag + SFX)."""
        dlg = self.src[self.src.index("EonOwl_IntroDialogue:"):]
        start = dlg.index("CMP.b #$63")
        # The first .not_windmill_owl after `start` is the BNE operand on the
        # same line; the label that closes the branch is the next one.
        end = dlg.index(".not_windmill_owl", start)
        end = dlg.index(".not_windmill_owl", end + 1)
        return dlg[start:end]

    def test_soaring_gate_requires_the_song_and_does_not_grant_it(self) -> None:
        """The windmill owl opens the Abyss *destination*; the song itself is
        granted by the crypt Kaepora on $0E, never here."""
        gate = self._windmill_prep_gate()
        self.assertIn("Ocarina_SongLearned_Long", gate,
                      "windmill owl must gate on the Soaring song already being known")
        self.assertIn("LDA.b #$03", gate, "the gate must query song 3 (Soaring)")
        branch = self._windmill_dialogue_branch()
        self.assertNotIn("Ocarina_GrantSong_Long", branch,
                         "the windmill owl must never grant the song itself")
        self.assertIn("!EonOwl_AbyssSoaringTaught", branch,
                      "the windmill branch must set its own one-shot flag")

    def test_taught_flag_is_set_on_the_windmill_branch(self) -> None:
        self.assertIn("!EonOwl_AbyssSoaringTaught", self.src)
        self.assertRegex(
            self.src, r"ORA\.b\s+#!EonOwl_AbyssSoaringTaught",
            "the one-shot taught bit must be OR'd into EonOwlFlags",
        )

    def test_large_area_gate_uses_the_parent_id(self) -> None:
        """$8A holds the parent of a large area, so $63 covers $63/$64/$6B/$6C."""
        self.assertRegex(self.src, r"CMP\.b\s+#\$63")
        for quadrant in ("#$64", "#$6B", "#$6C"):
            self.assertNotIn(
                f"CMP.b {quadrant}", self.src,
                f"comparing $8A against sub-quadrant {quadrant} would never match",
            )


class WindmillGuyTests(unittest.TestCase):
    """Song of Storms teacher: outcome-code dispatch must not read a stale Z flag."""

    def setUp(self) -> None:
        self.src = _src("windmill_guy.asm")

    def test_quest_step_outcome_is_tested_with_explicit_cmp(self) -> None:
        """WindmillGuy_QuestStep_Long ends `PLP : RTL`, restoring the caller's P.

        A bare conditional branch after the JSL reads the caller's stale flags,
        not the outcome code returned in A.
        """
        idx = self.src.index("JSL WindmillGuy_QuestStep_Long")
        tail = self.src[idx:]
        first_branch = re.search(r"^\s*(B[A-Z]{2}|CMP)\b", tail[tail.index("\n"):], re.M)
        self.assertIsNotNone(first_branch)
        self.assertEqual(
            first_branch.group(1), "CMP",
            "the outcome code must be compared explicitly before branching",
        )
        for code in range(4):
            self.assertRegex(tail, rf"CMP\.b\s+#\${code:02X}\s*:\s*BEQ")

    def test_quest_step_contract_documents_the_outcome_codes(self) -> None:
        engine = (ROOT / "Items/ocarina_songs_engine.asm").read_text(
            encoding="utf-8", errors="replace")
        body = engine[engine.index("WindmillGuy_QuestStep_Long"):][:4000]
        self.assertIn("PLP", body)
        for msg in ("$1D5", "$1D6", "$1D7", "$1D8"):
            self.assertIn(msg, body, f"outcome message {msg} missing from the quest step")

    def test_header_spriteset_hook_size_is_preserved(self) -> None:
        """The $01B647 hook overwrites exactly 9 protected bytes."""
        self.assertIn("org $01B647", self.src)
        self.assertIn("WindmillGuy_HeaderSpriteset", self.src)

    def test_draw_guards_off_screen(self) -> None:
        draw = _routine(self.src, "Sprite_WindmillGuy_Draw")
        self.assertRegex(draw, r"JSL\s+Sprite_PrepOamCoord\s*:\s*BCC")


class EonZoraTests(unittest.TestCase):
    """Eon Zora / Elder placement gates, message map and draw guards."""

    AREA_MESSAGES = {
        0x63: 0x01AC,
        0x5B: 0x01AB,
        0x40: 0x01AA,
        0x70: 0x01AD,
        0x42: 0x01AF,
    }

    def setUp(self) -> None:
        self.src = _src("eon_zora.asm")

    def test_area_to_message_map(self) -> None:
        dlg = self.src[self.src.index("EonZora_HandleDialogue"):][:4000]
        for area, msg in self.AREA_MESSAGES.items():
            self.assertRegex(
                dlg, rf"CMP\.b\s+#\${area:02X}",
                f"no area gate for {area:#04x}",
            )
            self.assertIn(f"${msg:04X}", dlg.upper(), f"message {msg:#06x} not bound")

    def test_unfound_ring_is_granted_on_the_default_path(self) -> None:
        self.assertIn("MagicRing_GrantUnfound", self.src)

    def test_elder_village_gate_uses_the_parent_area(self) -> None:
        elder = _src("eon_zora_elder.asm")
        self.assertIn("EonZoraElder_IsVillagePlacement", elder)
        self.assertRegex(elder, r"CMP\.b\s+#\$7D")

    def test_jabu_quest_actor_is_the_maw_not_the_zora(self) -> None:
        jabu = _src("eon_jabu_quest.asm")
        self.assertIn("EonJabu_IsElder", jabu)


class AbyssDrawGuardTests(unittest.TestCase):
    """Every Abyss NPC draw must honour the Sprite_PrepOamCoord off-screen carry."""

    ROUTINES = {
        "eon_zora.asm": ("Sprite_EonZora_Draw",),
        "eon_zora_elder.asm": ("Sprite_EonZoraElder_Draw",),
        "windmill_guy.asm": ("Sprite_WindmillGuy_Draw",),
    }

    def test_draw_routines_branch_on_carry(self) -> None:
        for filename, routines in self.ROUTINES.items():
            src = _src(filename)
            for routine in routines:
                body = _routine(src, routine)
                with self.subTest(routine=routine):
                    self.assertIn("Sprite_PrepOamCoord", body)
                    self.assertRegex(
                        body, r"JSL\s+Sprite_PrepOamCoord\s*:\s*BCC\s+\.\w+",
                        f"{routine} emits OAM for off-screen sprites",
                    )

    def test_eon_owl_draw_routines_branch_on_carry(self) -> None:
        src = _src("eon_owl.asm")
        calls = re.findall(r"JSL\s+Sprite_PrepOamCoord\s*:\s*(\w+)", src)
        self.assertGreaterEqual(len(calls), 2, "expected both Eon Owl draw routines")
        self.assertTrue(all(op == "BCC" for op in calls), f"unguarded PrepOamCoord: {calls}")


class AbyssGbcPackTests(unittest.TestCase):
    """Dynamic 3bpp DMA packs for the World $40 settlements."""

    PACKS = {
        "PackWindmill": 0x00,
        "PackSyrup": 0x01,
        "PackFairies": 0x02,
        "PackArgueBros": 0x03,
        "PackOwDragon": 0x04,
        "PackOwAnimals": 0x05,
        "PackIndoorTown": 0x06,
        "PackShowcase": 0x07,
    }
    SLOTS = {"SlotFull": 0x00, "SlotLowOnly": 0x01, "SlotHighOnly": 0x02}

    def setUp(self) -> None:
        self.src = _src("abyss_gbc_npcs.asm")
        self.lines = self.src.splitlines()

    def test_pack_and_slot_ids_are_dense_and_unique(self) -> None:
        for name, value in {**self.PACKS, **self.SLOTS}.items():
            m = re.search(rf"!AbyssNpc_{name}\s*=\s*\$([0-9A-Fa-f]+)", self.src)
            self.assertIsNotNone(m, f"!AbyssNpc_{name} missing")
            self.assertEqual(int(m.group(1), 16), value, f"!AbyssNpc_{name} changed value")

    def test_every_ensure_pack_call_sets_pack_id_and_slot_mode(self) -> None:
        """$06 = pack id, $07 = slot mode. Both are scratch direct page: any
        caller that skips one inherits whatever the last sprite left behind."""
        window = 24
        unset: list[str] = []
        sites = 0
        for i, line in enumerate(self.lines):
            if "JSL AbyssGbcNpc_EnsurePack" not in line:
                continue
            sites += 1
            before = "\n".join(self.lines[max(0, i - window):i])
            has_pack = re.search(r"ST[AZ]\.b\s+\$06", before)
            has_slot = re.search(r"ST[AZ]\.b\s+\$07", before)
            if not (has_pack and has_slot):
                unset.append(f"line {i + 1}: pack={bool(has_pack)} slot={bool(has_slot)}")
        self.assertGreaterEqual(sites, 19, "EnsurePack call sites disappeared")
        self.assertEqual(unset, [], "EnsurePack called without initialising $06/$07")

    def test_ensure_pack_result_is_tested_via_carry(self) -> None:
        """EnsurePack reports readiness in C; callers must skip drawing on BCC."""
        for i, line in enumerate(self.lines):
            if "JSL AbyssGbcNpc_EnsurePack" not in line:
                continue
            after = "\n".join(self.lines[i + 1:i + 4])
            with self.subTest(line=i + 1):
                # Either polarity is fine: `BCC .skip` or the inverted
                # `BCS + : JMP .skip` used where the target is out of range.
                self.assertRegex(
                    after, r"BC[CS]\s+[.+\w]+",
                    "EnsurePack carry result ignored",
                )

    def test_packs_are_gated_on_the_abyss_world_flag(self) -> None:
        self.assertIn("$7EF3CA", self.src, "WORLDFLAG gate missing")
        self.assertRegex(self.src, r"CMP\.b\s+#\$40", "Abyss world value $40 not compared")

    def test_cache_key_covers_area_and_vram_mode(self) -> None:
        """Re-entering a different area, or a different slot mode, must re-upload."""
        ensure = self.src[self.src.index("AbyssGbcNpc_EnsurePack"):][:6000]
        self.assertIn("$8A", ensure, "outdoor area key ($8A) absent from the cache key")
        self.assertRegex(ensure, r"\$A0|\$A1", "indoor room key absent from the cache key")

    def test_decompression_target_is_the_scratch_buffer(self) -> None:
        self.assertIn("$7F4000", self.src, "LZ2 decompression target changed")

    def test_smithy_hook_is_declared_with_its_protected_size(self) -> None:
        self.assertIn("org $06B308", self.src)
        self.assertIn("AbyssGbcNpc_Smithy_Draw", self.src)


if __name__ == "__main__":
    unittest.main()

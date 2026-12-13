#!/usr/bin/env python3
"""Expanded-message overflow: Bank $2F prefix + declared overflow slots.

yaze message-source-sync places expanded messages ($18D+) in ID order. Bank $2F
holds the longest prefix that fits; the tail spills into the slots declared in
Data/dialogue/expanded_messages.json "overflow.slots", each spilled message
keeping a one-byte $7F stub in $2F so the vanilla pointer walk still counts it.
The generated MessageOverflow_InstallPointers then points each spilled ID at
its slot copy.

Static tests always run. Compiled tests need a ROM built from this checkout
(OOS_MESSAGE_OVERFLOW_ROM, else OOS_TEST_ROM, else Roms/oos168x.sfc) with its
.sym beside it, plus LakeSNES; they run the real CreateMessagePointers
($0ED3EB, with Oracle's hooks) and check every expanded ID.
"""
from __future__ import annotations

import hashlib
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

import validate_expanded_message_source as vems  # noqa: E402

BUNDLE = ROOT / "Data/dialogue/expanded_messages.json"
GORON_IDS = range(0x2B8, 0x2C4)
# SHA-256 and size of the 12 Goron cast lines exactly as the retired
# Core/goron_dialogue_pack.asm (975827acc) emitted them.
RETIRED_GORON_PACK_SHA256 = (
    "9942bdc09bd0630e6e0029580d4657d082ef8af6c3dab2703a5e58b7653315b6"
)
RETIRED_GORON_PACK_SIZE = 917
CREATE_MESSAGE_POINTERS = 0x0ED3EB
POINTER_TABLE = 0x7F71C0

DEFAULT_ROM = Path(
    os.environ.get("OOS_MESSAGE_OVERFLOW_ROM")
    or os.environ.get("OOS_TEST_ROM")
    or (ROOT / "Roms/oos168x.sfc")
)


def snes_to_pc(addr: int) -> int:
    return ((addr >> 16) & 0x7F) * 0x8000 + (addr & 0x7FFF)


def load_plan():
    bundle = json.loads(BUNDLE.read_text(encoding="utf-8"))
    messages = vems._encode_bundle_messages(bundle)
    slots = vems.parse_overflow_slots(bundle)
    reserve = vems.overflow_tail_reserve(bundle)
    return messages, slots, vems.plan_message_placement(messages, slots, reserve)


class MessageOverflowSourceTests(unittest.TestCase):
    def test_01_bundle_declares_slots_with_owner_guards(self) -> None:
        _, slots, _ = load_plan()
        self.assertIsNotNone(slots, "expanded_messages.json must declare overflow.slots")
        by_name = {slot.name: slot for slot in slots}
        self.assertEqual(list(by_name), ["bank76_freed_wardrobe", "bank6a_goron_region"])

        freed = by_name["bank76_freed_wardrobe"]
        self.assertEqual((freed.start, freed.end), (0x768000, 0x76EFFF))
        self.assertEqual(freed.before_label, "Manta_CarryRiderOrbs_Long")
        tails = (ROOT / "Sprites/Bosses/boss_bank_tails.asm").read_text(encoding="utf-8")
        self.assertRegex(tails, r"org \$76F060\b[^\n]*\n[^\n]*\n\s*incsrc \"d8_boss_bank73.asm\"")
        mantas = (ROOT / "Sprites/Bosses/d8_boss_bank73.asm").read_text(encoding="utf-8")
        first_label = re.search(r"(?m)^([A-Za-z_]\w*):", mantas)
        self.assertEqual(first_label.group(1), "Manta_CarryRiderOrbs_Long")
        wardrobe = (ROOT / "Core/Generated/wardrobe_sheets.asm").read_text(encoding="utf-8")
        self.assertNotRegex(wardrobe, r"org \$76[0-9A-F]{4}")
        claims = json.loads((ROOT / "Config/allocation_ownership.json").read_text())["claims"]
        claim = next(c for c in claims if c["id"] == "message_overflow_bank76")
        self.assertEqual((claim["base"], claim["size"]), (freed.start, freed.capacity))

        goron = by_name["bank6a_goron_region"]
        self.assertEqual((goron.start, goron.end), (0x6A8380, 0x6A87FF))
        self.assertEqual(goron.before_label, "AbyssGbcSpr_Bank6AStart")
        heavy_sword = (ROOT / "Items/heavy_sword.asm").read_text(encoding="utf-8")
        self.assertIn("assert pc() <= $6A8380,", heavy_sword)
        abyss = (
            ROOT / "Dungeons/Data/abyss_gbc_sprites/abyss_gbc_sprites_data.asm"
        ).read_text(encoding="utf-8")
        self.assertRegex(abyss, r"org \$6A8800\b[^\n]*\nAbyssGbcSpr_Bank6AStart:")

    def test_02_goron_lines_are_byte_identical_to_retired_pack(self) -> None:
        messages, _, _ = load_plan()
        by_id = dict(messages)
        joined = b"".join(by_id[mid] for mid in GORON_IDS)
        self.assertEqual(len(joined), RETIRED_GORON_PACK_SIZE)
        self.assertEqual(hashlib.sha256(joined).hexdigest(), RETIRED_GORON_PACK_SHA256)

    def test_03_goron_pack_is_retired_for_the_generated_installer(self) -> None:
        self.assertFalse((ROOT / "Core/goron_dialogue_pack.asm").exists())
        tutorials = (ROOT / "Core/minish_tutorials.asm").read_text(encoding="utf-8")
        self.assertIn("JSL MessageOverflow_InstallPointers", tutorials)
        self.assertNotIn("GoronDialogue_", tutorials)
        self.assertNotIn("goron_dialogue_pack", tutorials)

    def test_04_generated_include_is_the_render_of_the_bundle(self) -> None:
        contract = vems.validate_contract(ROOT)
        _, slots, plan = load_plan()
        self.assertEqual(contract.overflow_slot_count, len(slots))
        self.assertEqual(contract.spilled_count, len(plan.slot_of))
        include = (ROOT / "Core/Generated/expanded_messages.asm").read_text(encoding="utf-8")
        self.assertEqual(include.count("MessageOverflow_InstallPointers:"), 1)
        for mid in plan.slot_of:
            self.assertIn(f"MessageStub_{mid:03X}:", include)
            self.assertEqual(include.count(f"Message_{mid:03X}:"), 1)

    def test_05_spill_keeps_id_order_and_stays_inside_its_slot(self) -> None:
        messages, slots, plan = load_plan()
        sizes = dict((mid, len(enc)) for mid, enc in messages)
        spilled = sorted(plan.slot_of)
        self.assertTrue(spilled, "Goron lines no longer fit Bank $2F alone; expect a spill")
        # From the first spilled ID on, every non-empty message spills and
        # every empty one (a lone $7F) stays in Bank $2F.
        tail = [mid for mid, _ in messages if mid >= plan.first_spilled_id]
        self.assertEqual(spilled, [mid for mid in tail if sizes[mid] > 1])
        self.assertTrue(set(GORON_IDS) <= set(spilled))
        for mid in spilled:
            slot = slots[plan.slot_of[mid]]
            address = plan.addresses[mid]
            self.assertGreaterEqual(address, slot.start)
            self.assertLessEqual(address + sizes[mid] - 1, slot.end)
        capacity = vems.MESSAGE_DATA_END - vems.MESSAGE_DATA_START + 1
        self.assertLessEqual(plan.primary_used, capacity)

    def test_06_forced_spill_fills_slots_in_order(self) -> None:
        """Shrink the first slot: later messages must move to the next slot."""
        messages, slots, base = load_plan()
        sizes = dict((mid, len(enc)) for mid, enc in messages)
        # Room for every spilled message but the last two, and nothing more:
        # the last two and the install routine must move to the next slot.
        # (Two fixed messages in slot 0 stopped fitting the rest in slot 1
        # once 17 messages spilled.)
        kept = sorted(base.slot_of)[:-2]
        room = sum(sizes[mid] for mid in kept)
        tiny = vems.OverflowSlot(
            "bank76_freed_wardrobe", 0x768000, 0x768000 + room - 1, "test", "", ""
        )
        forced = [tiny] + list(slots[1:])
        plan = vems.plan_message_placement(
            messages, forced, vems.overflow_tail_reserve(json.loads(BUNDLE.read_text()))
        )
        spilled = sorted(plan.slot_of)
        self.assertEqual(spilled, sorted(base.slot_of))
        self.assertEqual([plan.slot_of[mid] for mid in kept], [0] * len(kept))
        self.assertEqual(plan.addresses[kept[0]], 0x768000)
        self.assertEqual(plan.addresses[spilled[-2]], slots[1].start)
        # The install routine no longer fits the full first slot.
        self.assertEqual(plan.install_slot, 1)
        self.assertEqual(plan.slot_of[spilled[-1]], 1)
        # ID order is kept across slots and every address is unique.
        slot_sequence = [plan.slot_of[mid] for mid in spilled]
        self.assertEqual(slot_sequence, sorted(slot_sequence))
        self.assertEqual(len({plan.addresses[mid] for mid in spilled}), len(spilled))
        body = vems._render_asm_body(messages, forced, plan)
        first = plan.first_spilled_id
        self.assertIn(f"  LDX.w #${first * 3:04X}\n.run0\n", body)
        table = re.findall(r"^  dl (.+)$", body, re.MULTILINE)
        listed = [int(name[-3:], 16) for line in table for name in line.split(", ")]
        self.assertEqual(listed, spilled)


def _compiled_rom_ready() -> tuple[bool, str]:
    sym = DEFAULT_ROM.with_suffix(".sym")
    if not DEFAULT_ROM.exists() or not sym.exists():
        return False, f"compiled ROM/.sym missing ({DEFAULT_ROM})"
    if "MessageOverflow_InstallPointers" not in sym.read_text(errors="replace"):
        return False, f"{DEFAULT_ROM} predates message overflow"
    try:
        import test_ferryman_garo_crescent_farore as harness  # noqa: F401
    except Exception as exc:  # pragma: no cover - environment dependent
        return False, f"LakeSNES harness unavailable: {exc}"
    if not harness.DEFAULT_LAKESNES.exists():
        return False, "LakeSNES checkout missing"
    return True, ""


_READY, _WHY = _compiled_rom_ready()


@unittest.skipUnless(_READY, _WHY)
class MessageOverflowCompiledTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        import test_ferryman_garo_crescent_farore as harness

        cls.tmpdir = tempfile.TemporaryDirectory(prefix="oos_message_overflow_")
        cls.rom = DEFAULT_ROM.read_bytes()
        cls.labels = harness.parse_wla_symbols(DEFAULT_ROM.with_suffix(".sym"))
        binary = harness.compile_harness(Path(cls.tmpdir.name), harness.DEFAULT_LAKESNES)
        cls.client = harness.HarnessClient(binary, DEFAULT_ROM)
        cls.messages, cls.slots, cls.plan = load_plan()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.client.close()
        cls.tmpdir.cleanup()

    def _pointer(self, mid: int) -> int:
        base = POINTER_TABLE + mid * 3
        c = self.client
        return c.rb(base) | (c.rb(base + 1) << 8) | (c.rb(base + 2) << 16)

    def test_10_compiled_labels_match_the_planned_placement(self) -> None:
        for mid, address in self.plan.addresses.items():
            label = f"Message_{mid:03X}"
            self.assertEqual(self.labels[label], address, label)
            if mid in self.plan.slot_of:
                stub = self.labels[f"MessageStub_{mid:03X}"]
                self.assertEqual(stub >> 16, 0x2F, f"MessageStub_{mid:03X}")
                self.assertEqual(self.rom[snes_to_pc(stub)], 0x7F)
        spilled = len(self.plan.slot_of)
        runs = len(self.plan.spilled_runs)
        install = self.labels["MessageOverflow_InstallPointers"]
        slot = self.slots[self.plan.install_slot]
        self.assertEqual(
            install + vems.install_routine_size(spilled, runs),
            slot.start + self.plan.slot_used[self.plan.install_slot],
        )
        # Code size matches the generator's accounting exactly.
        self.assertEqual(
            self.labels["MessageOverflow_PointerTable"] - install,
            vems.OVERFLOW_INSTALL_FIXED_SIZE + vems.OVERFLOW_INSTALL_PER_RUN_SIZE * runs,
        )

    def test_11_every_expanded_id_resolves_after_the_pointer_build(self) -> None:
        c = self.client
        c.reset_wram()
        c.jsl(CREATE_MESSAGE_POINTERS, m8=True, x8=True, max_steps=40_000_000)
        overrides = {
            name: value for name, value in self.labels.items()
            if re.search(r"_(?:0)?([0-9A-F]{3})$", name)
            and not name.startswith(("Message_", "MessageStub_"))
        }
        resolved_to_source = 0
        for mid, encoded in self.messages:
            pointer = self._pointer(mid)
            source_label = self.labels[f"Message_{mid:03X}"]
            if pointer == source_label:
                pc = snes_to_pc(pointer)
                self.assertEqual(self.rom[pc:pc + len(encoded)], encoded,
                                 f"Message_{mid:03X} text at ${pointer:06X}")
                resolved_to_source += 1
                continue
            # A hand-written pack still owns this ID (Act III, Crescent, ...).
            self.assertNotIn(mid, self.plan.slot_of,
                             f"spilled Message_{mid:03X} points at ${pointer:06X}")
            owners = [name for name, value in overrides.items()
                      if value == pointer and name.upper().endswith(f"{mid:03X}")]
            self.assertTrue(owners, f"Message_{mid:03X} -> ${pointer:06X} has no owner label")
        for mid in list(self.plan.slot_of) + list(GORON_IDS):
            self.assertEqual(self._pointer(mid), self.labels[f"Message_{mid:03X}"],
                             f"Message_{mid:03X}")
        self.assertGreater(resolved_to_source, len(self.messages) // 2)

    def test_12_install_routine_leaves_neighbours_alone(self) -> None:
        c = self.client
        c.reset_wram()
        first = self.plan.first_spilled_id
        last = self.messages[-1][0]
        stayed = [mid for mid, enc in self.messages
                  if mid > first and mid not in self.plan.slot_of][:2]
        sentinels = {first - 1: 0x123456, last + 1: 0x654321}
        sentinels.update({mid: 0x111111 * (index + 3) for index, mid in enumerate(stayed)})
        for mid, value in sentinels.items():
            for offset in range(3):
                c.wb(POINTER_TABLE + mid * 3 + offset, (value >> (8 * offset)) & 0xFF)
        result = c.jsl(self.labels["MessageOverflow_InstallPointers"], a=0xBEEF,
                       x=0x1234, m8=False, x8=False)
        self.assertEqual((result["A"], result["X"]), (0xBEEF, 0x1234))
        self.assertFalse(result["MF"])
        self.assertFalse(result["XF"])
        for mid in self.plan.slot_of:
            self.assertEqual(self._pointer(mid), self.labels[f"Message_{mid:03X}"])
        for mid, value in sentinels.items():
            self.assertEqual(self._pointer(mid), value, f"neighbour ${mid:03X} clobbered")


if __name__ == "__main__":
    unittest.main()

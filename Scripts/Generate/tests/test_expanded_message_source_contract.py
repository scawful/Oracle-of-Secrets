from __future__ import annotations

import hashlib
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path


GENERATE_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = GENERATE_DIR.parents[1]
sys.path.insert(0, str(GENERATE_DIR))

from validate_expanded_message_source import (  # noqa: E402
    ASM_INCLUDE_PATH,
    BUNDLE_PATH,
    FIRST_MESSAGE_ID,
    MESSAGE_DATA_END,
    MESSAGE_DATA_START,
    MIN_MESSAGE_COUNT,
    MESSAGE_WRAPPER_PATH,
    PROGRESSION_DATA_START,
    PROGRESSION_PATH,
    REGISTRY_PATH,
    MessageSourceContractError,
    _encode_bundle_messages,
    _encode_message_text,
    _render_asm_include,
    check_proposed_claim,
    overflow_tail_reserve,
    parse_overflow_slots,
    compare_registries_for_collisions,
    main as validate_main,
    validate_contract,
)


class ExpandedMessageSourceContractTest(unittest.TestCase):
    def copy_contract(self) -> tuple[tempfile.TemporaryDirectory, Path]:
        temp = tempfile.TemporaryDirectory()
        root = Path(temp.name)
        for relative in (
            BUNDLE_PATH,
            REGISTRY_PATH,
            ASM_INCLUDE_PATH,
            MESSAGE_WRAPPER_PATH,
            PROGRESSION_PATH,
        ):
            destination = root / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(REPO_ROOT / relative, destination)
        return temp, root

    def write_bundle_and_include(
        self, root: Path, bundle: dict[str, object]
    ) -> None:
        bundle_bytes = (
            json.dumps(bundle, ensure_ascii=True, indent=2, sort_keys=True)
            + "\n"
        ).encode("ascii")
        (root / BUNDLE_PATH).write_bytes(bundle_bytes)
        bundle_hash = hashlib.sha256(bundle_bytes).hexdigest()
        (root / ASM_INCLUDE_PATH).write_text(
            _render_asm_include(
                _encode_bundle_messages(bundle),
                bundle_hash,
                parse_overflow_slots(bundle),
                overflow_tail_reserve(bundle),
            ),
            encoding="utf-8",
        )

    def test_repository_contract_is_complete(self) -> None:
        contract = validate_contract(REPO_ROOT)

        repo_bundle = json.loads(
            (REPO_ROOT / BUNDLE_PATH).read_text(encoding="ascii")
        )
        self.assertEqual(contract.message_count, len(repo_bundle["messages"]))
        self.assertGreaterEqual(contract.message_count, MIN_MESSAGE_COUNT)
        self.assertGreater(contract.data_size, contract.message_count)
        self.assertEqual(len(contract.bundle_sha256), 64)

    def test_bundle_byte_drift_fails_hash_validation(self) -> None:
        temp, root = self.copy_contract()
        self.addCleanup(temp.cleanup)
        bundle_path = root / BUNDLE_PATH
        bundle = json.loads(bundle_path.read_text(encoding="ascii"))
        bundle["messages"][0]["text"] += "!"
        bundle_path.write_text(
            json.dumps(bundle, ensure_ascii=True, indent=2, sort_keys=True)
            + "\n",
            encoding="ascii",
        )

        with self.assertRaisesRegex(
            MessageSourceContractError,
            "source hash does not match canonical bundle",
        ):
            validate_contract(root)

    def test_stale_include_reports_missing_appended_id(self) -> None:
        temp, root = self.copy_contract()
        self.addCleanup(temp.cleanup)
        bundle_path = root / BUNDLE_PATH
        bundle = json.loads(bundle_path.read_text(encoding="ascii"))
        new_id = len(bundle["messages"])
        bundle["messages"].append(
            {"bank": "expanded", "id": new_id, "text": "New line."}
        )
        bundle["counts"]["expanded"] += 1
        bundle_path.write_text(
            json.dumps(bundle, ensure_ascii=True, indent=2, sort_keys=True) + "\n",
            encoding="ascii",
        )

        expected_id = FIRST_MESSAGE_ID + new_id
        with self.assertRaises(MessageSourceContractError) as raised:
            validate_contract(root)
        self.assertIn(
            f"1 missing from the include (${expected_id:03X})", str(raised.exception)
        )

    def test_updated_source_hash_cannot_hide_stale_generated_body(self) -> None:
        temp, root = self.copy_contract()
        self.addCleanup(temp.cleanup)
        bundle_path = root / BUNDLE_PATH
        bundle = json.loads(bundle_path.read_text(encoding="ascii"))
        bundle["messages"][0]["text"] += "!"
        bundle_bytes = (
            json.dumps(bundle, ensure_ascii=True, indent=2, sort_keys=True)
            + "\n"
        ).encode("ascii")
        bundle_path.write_bytes(bundle_bytes)

        include_path = root / ASM_INCLUDE_PATH
        include_lines = include_path.read_text(encoding="utf-8").splitlines()
        include_lines[0] = (
            "; Source bundle SHA-256: "
            f"{hashlib.sha256(bundle_bytes).hexdigest()}"
        )
        include_path.write_text(
            "\n".join(include_lines) + "\n",
            encoding="utf-8",
        )

        with self.assertRaisesRegex(
            MessageSourceContractError,
            "does not encode the canonical bundle",
        ):
            validate_contract(root)

    def test_empty_message_round_trips_as_terminator(self) -> None:
        temp, root = self.copy_contract()
        self.addCleanup(temp.cleanup)
        bundle = json.loads(
            (root / BUNDLE_PATH).read_text(encoding="ascii")
        )
        bundle["messages"][0]["text"] = ""
        self.write_bundle_and_include(root, bundle)

        contract = validate_contract(root)

        self.assertEqual(contract.message_count, len(bundle["messages"]))

    def test_command_arguments_may_equal_terminator_bytes(self) -> None:
        temp, root = self.copy_contract()
        self.addCleanup(temp.cleanup)
        bundle = json.loads(
            (root / BUNDLE_PATH).read_text(encoding="ascii")
        )
        bundle["messages"][0]["text"] = "[W:7F][W:FF]"
        self.write_bundle_and_include(root, bundle)

        contract = validate_contract(root)

        self.assertEqual(contract.message_count, len(bundle["messages"]))

    def test_appended_message_extends_the_bank(self) -> None:
        temp, root = self.copy_contract()
        self.addCleanup(temp.cleanup)
        bundle = json.loads(
            (root / BUNDLE_PATH).read_text(encoding="ascii")
        )
        new_id = len(bundle["messages"])
        abs_id = FIRST_MESSAGE_ID + new_id
        bundle["messages"].append(
            {"bank": "expanded", "id": new_id, "text": "New line."}
        )
        bundle["counts"]["expanded"] = len(bundle["messages"])
        self.write_bundle_and_include(root, bundle)

        registry = json.loads((root / REGISTRY_PATH).read_text(encoding="utf-8"))
        registry["current_expanded_end"] = f"0x{abs_id:03X}"
        registry["next_append_id"] = f"0x{abs_id + 1:03X}"
        registry["ranges"].append({
            "start": f"0x{abs_id:03X}",
            "end": f"0x{abs_id:03X}",
            "status": "occupied",
            "expected_content": "authored",
            "owner": "test-append",
            "purpose": "Test appended message entry",
        })
        (root / REGISTRY_PATH).write_text(json.dumps(registry, indent=2) + "\n", encoding="utf-8")

        contract = validate_contract(root)

        self.assertEqual(contract.message_count, new_id + 1)
        self.assertEqual(contract.next_append_id, abs_id + 1)

    def test_appended_message_without_registry_entry_fails(self) -> None:
        temp, root = self.copy_contract()
        self.addCleanup(temp.cleanup)
        bundle = json.loads((root / BUNDLE_PATH).read_text(encoding="ascii"))
        new_id = len(bundle["messages"])
        bundle["messages"].append({"bank": "expanded", "id": new_id, "text": "Unregistered line."})
        bundle["counts"]["expanded"] = len(bundle["messages"])
        self.write_bundle_and_include(root, bundle)

        with self.assertRaisesRegex(MessageSourceContractError, "does not match expanded_messages.json last ID"):
            validate_contract(root)

    def test_registry_id_collision_catches_girl_maku_vs_richard(self) -> None:
        temp, root = self.copy_contract()
        self.addCleanup(temp.cleanup)
        reg_path = root / REGISTRY_PATH
        registry = json.loads(reg_path.read_text(encoding="utf-8"))
        # Reproduce the exact Girl Maku $22F vs Richard $22F-$232 collision.
        girl_maku = next(r for r in registry["ranges"] if r["owner"] == "girl-maku-tree")
        girl_maku["start"] = "0x22F"
        girl_maku["end"] = "0x22F"
        reg_path.write_text(json.dumps(registry, indent=2) + "\n", encoding="utf-8")

        with self.assertRaisesRegex(
            MessageSourceContractError,
            r"expanded message ID collision at 0x22F:.*girl-maku-tree.*richard-quest",
        ):
            validate_contract(root)

    def test_registry_gap_and_placeholder_parity_fail(self) -> None:
        temp, root = self.copy_contract()
        self.addCleanup(temp.cleanup)
        reg_path = root / REGISTRY_PATH
        registry = json.loads(reg_path.read_text(encoding="utf-8"))
        # Remove the middle entry (0x22F..0x232) to create an unregistered gap.
        registry["ranges"] = [r for r in registry["ranges"] if r["owner"] != "richard-quest"]
        reg_path.write_text(json.dumps(registry, indent=2) + "\n", encoding="utf-8")
        with self.assertRaisesRegex(MessageSourceContractError, "message registry gap"):
            validate_contract(root)

        # Restore and mutate a placeholder slot's text without updating registry.
        temp2, root2 = self.copy_contract()
        self.addCleanup(temp2.cleanup)
        reg2 = json.loads((root2 / REGISTRY_PATH).read_text(encoding="utf-8"))
        placeholder_range = next(
            r for r in reg2["ranges"] if r["expected_content"] == "placeholder"
        )
        placeholder_id = int(placeholder_range["start"], 16)
        bundle = json.loads((root2 / BUNDLE_PATH).read_text(encoding="ascii"))
        bundle["messages"][placeholder_id - FIRST_MESSAGE_ID]["text"] = "Authored into placeholder."
        self.write_bundle_and_include(root2, bundle)
        with self.assertRaisesRegex(MessageSourceContractError, "expected_content='placeholder'"):
            validate_contract(root2)

    def test_cross_branch_registry_collision_catches_competing_appends(self) -> None:
        base_reg = json.loads((REPO_ROOT / REGISTRY_PATH).read_text(encoding="utf-8"))
        next_id = int(base_reg["next_append_id"], 16)
        next_hex = f"0x{next_id:03X}"
        # Simulate two branches independently appending at next_append_id with different owners.
        branch_a = json.loads(json.dumps(base_reg))
        branch_a["current_expanded_end"] = f"0x{next_id + 1:03X}"
        branch_a["next_append_id"] = f"0x{next_id + 2:03X}"
        branch_a["ranges"].append({
            "start": next_hex,
            "end": f"0x{next_id + 1:03X}",
            "status": "occupied",
            "expected_content": "authored",
            "owner": "goron-npcs",
            "purpose": "Goron scout dialogue",
        })
        branch_b = json.loads(json.dumps(base_reg))
        branch_b["current_expanded_end"] = next_hex
        branch_b["next_append_id"] = f"0x{next_id + 1:03X}"
        branch_b["ranges"].append({
            "start": next_hex,
            "end": next_hex,
            "status": "occupied",
            "expected_content": "authored",
            "owner": "deku-village-npcs",
            "purpose": "Deku elder dialogue",
        })
        collisions = compare_registries_for_collisions(branch_a, branch_b, other_label="branch-b")
        self.assertEqual(len(collisions), 1)
        self.assertIn(next_hex, collisions[0])
        self.assertIn("goron-npcs", collisions[0])
        self.assertIn("deku-village-npcs", collisions[0])

    def test_check_proposed_claim_and_next_id_cli(self) -> None:
        reg = json.loads((REPO_ROOT / REGISTRY_PATH).read_text(encoding="utf-8"))
        next_id = int(reg["next_append_id"], 16)
        check_proposed_claim(reg, "goron-npcs", next_id, next_id + 3)
        with self.assertRaisesRegex(MessageSourceContractError, "collides at 0x22F"):
            check_proposed_claim(reg, "girl-maku-tree", 0x22F, 0x22F)
        with self.assertRaisesRegex(MessageSourceContractError, "must start monotonically"):
            check_proposed_claim(reg, "goron-npcs", next_id + 2, next_id + 3)

        self.assertEqual(validate_main(["--root", str(REPO_ROOT), "--next-id"]), 0)
        self.assertEqual(
            validate_main(["--root", str(REPO_ROOT), "--check-claim", f"goron-npcs:0x{next_id:03X}..0x{next_id + 1:03X}"]),
            0,
        )
        self.assertEqual(
            validate_main(["--root", str(REPO_ROOT), "--check-claim", "conflict:0x22F"]),
            1,
        )

    def test_bank_must_not_shrink_below_shipped_messages(self) -> None:
        temp, root = self.copy_contract()
        self.addCleanup(temp.cleanup)
        bundle = json.loads(
            (root / BUNDLE_PATH).read_text(encoding="ascii")
        )
        bundle["messages"] = bundle["messages"][: MIN_MESSAGE_COUNT - 1]
        bundle["counts"]["expanded"] = len(bundle["messages"])
        self.write_bundle_and_include(root, bundle)

        with self.assertRaisesRegex(MessageSourceContractError, "at least"):
            validate_contract(root)

    def test_counts_must_match_message_list_length(self) -> None:
        temp, root = self.copy_contract()
        self.addCleanup(temp.cleanup)
        bundle = json.loads(
            (root / BUNDLE_PATH).read_text(encoding="ascii")
        )
        bundle["counts"]["expanded"] = len(bundle["messages"]) + 1
        self.write_bundle_and_include(root, bundle)

        with self.assertRaisesRegex(MessageSourceContractError, "counts"):
            validate_contract(root)

    def test_command_argument_grammar_matches_source_sync(self) -> None:
        self.assertEqual(
            _encode_message_text("[W:7][W:07]", 0),
            bytes((0x6B, 0x07, 0x6B, 0x07, 0x7F)),
        )
        for text in (
            "[W]",
            "[W:]",
            "[W:ff]",
            "[w:FF]",
            "[W:$7F]",
            "[BANK]",
        ):
            with self.subTest(text=text):
                with self.assertRaises(MessageSourceContractError):
                    _encode_message_text(text, 0)

    def test_expanded_message_allocation_overflow_fails(self) -> None:
        temp, root = self.copy_contract()
        self.addCleanup(temp.cleanup)
        bundle = json.loads(
            (root / BUNDLE_PATH).read_text(encoding="ascii")
        )
        capacity = MESSAGE_DATA_END - MESSAGE_DATA_START + 1
        bundle["messages"][0]["text"] = " " * capacity
        # Without declared overflow slots Bank $2F is the only home.
        bundle.pop("overflow", None)

        with self.assertRaisesRegex(
            MessageSourceContractError,
            "exceeds fixed allocation",
        ):
            self.write_bundle_and_include(root, bundle)
            validate_contract(root)

    def test_overflow_slots_take_messages_past_bank_2f(self) -> None:
        temp, root = self.copy_contract()
        self.addCleanup(temp.cleanup)
        bundle = json.loads((root / BUNDLE_PATH).read_text(encoding="ascii"))
        self.assertIn("overflow", bundle)
        # Grow an early message so more of the tail spills.
        bundle["messages"][0]["text"] += " Extra words." * 20
        self.write_bundle_and_include(root, bundle)

        contract = validate_contract(root)

        self.assertGreater(contract.spilled_count, 4)
        include = (root / ASM_INCLUDE_PATH).read_text(encoding="utf-8")
        self.assertIn("org $6A8380 ; @manifest-org-bank=$6A", include)
        self.assertIn("MessageOverflow_PointerTable:", include)

    def test_overflow_without_room_names_the_fix(self) -> None:
        temp, root = self.copy_contract()
        self.addCleanup(temp.cleanup)
        bundle = json.loads((root / BUNDLE_PATH).read_text(encoding="ascii"))
        bundle["messages"][-1]["text"] = "A" * 4000
        # No declared slot holds 4000 bytes once the first one is cut to 256.
        first = bundle["overflow"]["slots"][0]
        first["end"] = "0x%06X" % (int(first["start"], 16) + 0xFF)
        with self.assertRaisesRegex(
            MessageSourceContractError, "declare another slot"
        ):
            self.write_bundle_and_include(root, bundle)

    def test_overflow_slot_must_not_overlap_bank_2f(self) -> None:
        temp, root = self.copy_contract()
        self.addCleanup(temp.cleanup)
        bundle = json.loads((root / BUNDLE_PATH).read_text(encoding="ascii"))
        bundle["overflow"]["slots"][0]["start"] = "0x2FFD00"
        bundle["overflow"]["slots"][0]["end"] = "0x2FFDFF"
        with self.assertRaisesRegex(
            MessageSourceContractError, "overlaps the primary"
        ):
            self.write_bundle_and_include(root, bundle)

    def test_overflow_section_edits_fail_validation(self) -> None:
        temp, root = self.copy_contract()
        self.addCleanup(temp.cleanup)
        include_path = root / ASM_INCLUDE_PATH
        include_path.write_text(
            include_path.read_text(encoding="utf-8").replace(
                "org $768000", "org $768010", 1
            ),
            encoding="utf-8",
        )

        with self.assertRaisesRegex(
            MessageSourceContractError, "body hash does not match"
        ):
            validate_contract(root)

    def test_bundle_format_drift_fails_validation(self) -> None:
        temp, root = self.copy_contract()
        self.addCleanup(temp.cleanup)
        bundle_path = root / BUNDLE_PATH
        bundle_path.write_bytes(bundle_path.read_bytes() + b" ")

        with self.assertRaisesRegex(
            MessageSourceContractError,
            "not in deterministic",
        ):
            validate_contract(root)

    def test_bundle_integer_fields_reject_json_numbers_with_fractional_type(
        self,
    ) -> None:
        for field in ("version", "id"):
            with self.subTest(field=field):
                temp, root = self.copy_contract()
                self.addCleanup(temp.cleanup)
                bundle_path = root / BUNDLE_PATH
                bundle = json.loads(bundle_path.read_text(encoding="ascii"))
                if field == "version":
                    bundle["version"] = 1.0
                else:
                    bundle["messages"][0]["id"] = 0.0
                bundle_path.write_text(
                    json.dumps(
                        bundle,
                        ensure_ascii=True,
                        indent=2,
                        sort_keys=True,
                    )
                    + "\n",
                    encoding="ascii",
                )

                with self.assertRaises(MessageSourceContractError):
                    validate_contract(root)

    def test_generated_include_cannot_set_its_own_org(self) -> None:
        temp, root = self.copy_contract()
        self.addCleanup(temp.cleanup)
        include_path = root / ASM_INCLUDE_PATH
        include_path.write_text(
            include_path.read_text(encoding="utf-8").replace(
                "\nMessage_18D:\n",
                "\norg $2F8026\n\nMessage_18D:\n",
                1,
            ),
            encoding="utf-8",
        )

        with self.assertRaisesRegex(
            MessageSourceContractError,
            "must not contain an org directive",
        ):
            validate_contract(root)

    def test_generated_include_format_drift_fails_validation(self) -> None:
        temp, root = self.copy_contract()
        self.addCleanup(temp.cleanup)
        include_path = root / ASM_INCLUDE_PATH
        include_path.write_text(
            include_path.read_text(encoding="utf-8").replace(
                "Message_18D:\n", "Message_18D:\n\n", 1
            ),
            encoding="utf-8",
        )

        with self.assertRaisesRegex(
            MessageSourceContractError,
            "body hash does not match",
        ):
            validate_contract(root)

    def test_generated_include_crlf_fails_exact_byte_validation(self) -> None:
        temp, root = self.copy_contract()
        self.addCleanup(temp.cleanup)
        include_path = root / ASM_INCLUDE_PATH
        include_path.write_bytes(
            include_path.read_bytes().replace(b"\n", b"\r\n")
        )

        with self.assertRaises(MessageSourceContractError):
            validate_contract(root)

    def test_message_and_progression_allocations_are_disjoint(self) -> None:
        self.assertEqual(MESSAGE_DATA_END + 1, PROGRESSION_DATA_START)
        validate_contract(REPO_ROOT)

    def test_exact_byte_artifacts_force_lf_checkout(self) -> None:
        attributes = (REPO_ROOT / ".gitattributes").read_text(
            encoding="utf-8"
        )

        self.assertIn(
            "Data/dialogue/expanded_messages.json text eol=lf",
            attributes.splitlines(),
        )
        self.assertIn(
            "Core/Generated/expanded_messages.asm text eol=lf",
            attributes.splitlines(),
        )
        self.assertNotIn(b"\r\n", (REPO_ROOT / BUNDLE_PATH).read_bytes())
        self.assertNotIn(b"\r\n", (REPO_ROOT / ASM_INCLUDE_PATH).read_bytes())


if __name__ == "__main__":
    unittest.main()

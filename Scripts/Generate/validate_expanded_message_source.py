#!/usr/bin/env python3
"""Validate the canonical Oracle expanded-message source contract."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any


BUNDLE_PATH = Path("Data/dialogue/expanded_messages.json")
REGISTRY_PATH = Path("Data/dialogue/message_registry.json")
ASM_INCLUDE_PATH = Path("Core/Generated/expanded_messages.asm")
MESSAGE_WRAPPER_PATH = Path("Core/message.asm")
PROGRESSION_PATH = Path("Core/progression.asm")

FIRST_MESSAGE_ID = 0x18D
# Messages $18D-$232 shipped before append support. The bank may grow past
# them (new messages append at the end); it must never shrink below them,
# because existing code references those IDs. Bank capacity is checked by the
# fixed $2FFDFF allocation end, not by an ID limit.
SHIPPED_LAST_MESSAGE_ID = 0x232
MIN_MESSAGE_COUNT = SHIPPED_LAST_MESSAGE_ID - FIRST_MESSAGE_ID + 1
MESSAGE_DATA_START = 0x2F8026
MESSAGE_DATA_END = 0x2FFDFF
PROGRESSION_DATA_START = MESSAGE_DATA_END + 1
PROGRESSION_DATA_END_EXCLUSIVE = 0x300000

SOURCE_HASH_RE = re.compile(
    r"^; Source bundle SHA-256: ([0-9a-f]{64})$", re.MULTILINE
)
GENERATED_BODY_HASH_RE = re.compile(
    r"^; Generated ASM body SHA-256: ([0-9a-f]{64})$", re.MULTILINE
)
MESSAGE_LABEL_RE = re.compile(r"^\s*Message_([0-9A-Fa-f]{3}):\s*$")
MESSAGE_STUB_RE = re.compile(r"^\s*MessageStub_([0-9A-Fa-f]{3}):\s*$")
OVERFLOW_SECTION_MARKER = "\n; Overflow slots, filled in order."

# Expanded-message overflow (yaze message-source-sync, Data/dialogue/
# expanded_messages.json "overflow.slots"). Mirrors the generator so this
# validator can prove the include is the deterministic render of the bundle.
MESSAGE_POINTER_TABLE = 0x7F71C0
OVERFLOW_INSTALL_LABEL = "MessageOverflow_InstallPointers"
OVERFLOW_INSTALL_FIXED_SIZE = 13
OVERFLOW_INSTALL_PER_RUN_SIZE = 17
OVERFLOW_SLOT_KEYS = frozenset(
    {"name", "start", "end", "owner", "after_label", "before_label"}
)
OVERFLOW_SLOT_NAME_RE = re.compile(r"^[a-z0-9_]{1,48}$")
OVERFLOW_ADDRESS_RE = re.compile(r"^0x[0-9A-F]{6}$")
ASM_LABEL_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,127}$")
ORG_RE = re.compile(r"^\s*org\b", re.IGNORECASE)
DB_RE = re.compile(r"^\s*db\s+(.+?)\s*$", re.IGNORECASE)
BYTE_RE = re.compile(r"^\$([0-9A-Fa-f]{2})$")
DICTIONARY_TOKEN_RE = re.compile(r"^D:([0-9A-F]{2})$")
ARGUMENT_TOKEN_RE = re.compile(r"^([A-Z0-9]+):([0-9A-F]{1,2})$")

CHARACTER_BYTES = {
    **{chr(ord("A") + index): index for index in range(26)},
    **{chr(ord("a") + index): 0x1A + index for index in range(26)},
    **{str(index): 0x34 + index for index in range(10)},
    "!": 0x3E,
    "?": 0x3F,
    "-": 0x40,
    ".": 0x41,
    ",": 0x42,
    ">": 0x44,
    "(": 0x45,
    ")": 0x46,
    '"': 0x4C,
    "'": 0x51,
    " ": 0x59,
    "<": 0x5A,
    "_": 0x66,
}

ARGUMENT_TOKEN_BYTES = {
    "W": 0x6B,
    "P": 0x6D,
    "SPD": 0x6E,
    "S": 0x7A,
    "C": 0x77,
    "WT": 0x78,
    "N": 0x6C,
    "SFX": 0x79,
}

TOKEN_BYTES = {
    "L": 0x6A,
    "1": 0x74,
    "2": 0x75,
    "3": 0x76,
    "K": 0x7E,
    "V": 0x73,
    "CH3": 0x71,
    "CH2": 0x72,
    "CH2L": 0x6F,
    "CH2I": 0x68,
    "CHI": 0x69,
    "IMG": 0x67,
    "NONO": 0x70,
    "...": 0x43,
    "UP": 0x4D,
    "DOWN": 0x4E,
    "LEFT": 0x4F,
    "RIGHT": 0x50,
    "A": 0x5B,
    "B": 0x5C,
    "X": 0x5D,
    "Y": 0x5E,
    "HP1L": 0x52,
    "HP1R": 0x53,
    "HP2L": 0x54,
    "HP3L": 0x55,
    "HP3R": 0x56,
    "HP4L": 0x57,
    "HP4R": 0x58,
    "HY0": 0x47,
    "HY1": 0x48,
    "HY2": 0x49,
    "LFL": 0x4A,
    "LFR": 0x4B,
}


class MessageSourceContractError(RuntimeError):
    """Raised when tracked expanded-message artifacts drift."""


@dataclass(frozen=True)
class OverflowSlot:
    name: str
    start: int
    end: int
    owner: str
    after_label: str = ""
    before_label: str = ""

    @property
    def capacity(self) -> int:
        return self.end - self.start + 1


@dataclass(frozen=True)
class MessagePlacement:
    """Where each message landed, mirroring yaze PlanMessagePlacement."""

    first_spilled_id: int
    primary_used: int
    primary_capacity: int
    primary_tail_reserve: int
    # message_id -> SNES address of its first text byte
    addresses: dict[int, int]
    # message_id -> slot index for spilled messages
    slot_of: dict[int, int]
    slot_used: list[int]
    slot_message_count: list[int]
    # Runs of consecutive spilled message IDs, [first, last].
    spilled_runs: list[tuple[int, int]]
    install_slot: int
    install_address: int


@dataclass(frozen=True)
class MessageSourceContract:
    message_count: int
    data_size: int
    bundle_sha256: str
    next_append_id: int | None = None
    registry_range_count: int = 0
    spilled_count: int = 0
    overflow_slot_count: int = 0


def _load_bundle(bundle_path: Path) -> tuple[dict[str, Any], bytes, str]:
    try:
        bundle_bytes = bundle_path.read_bytes()
    except OSError as exc:
        raise MessageSourceContractError(
            f"cannot read canonical bundle {bundle_path}: {exc}"
        ) from exc

    try:
        bundle = json.loads(bundle_bytes)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise MessageSourceContractError(
            f"canonical bundle is not valid JSON: {exc}"
        ) from exc

    if not isinstance(bundle, dict):
        raise MessageSourceContractError("canonical bundle must be an object")
    expected_top_level = {"counts", "format", "messages", "version"}
    if set(bundle) - {"overflow"} != expected_top_level:
        raise MessageSourceContractError(
            "canonical bundle top-level keys must be exactly "
            f"{sorted(expected_top_level)} plus optional 'overflow'"
        )
    if bundle["format"] != "yaze-message-bundle":
        raise MessageSourceContractError(
            "canonical bundle format must be 'yaze-message-bundle'"
        )
    if not isinstance(bundle["version"], int) or isinstance(
        bundle["version"], bool
    ) or bundle["version"] != 1:
        raise MessageSourceContractError(
            "canonical bundle version must be integer 1"
        )
    counts = bundle["counts"]
    messages = bundle["messages"]
    declared_count = len(messages) if isinstance(messages, list) else -1
    if (
        not isinstance(counts, dict)
        or counts != {"expanded": declared_count, "vanilla": 0}
        or any(
            not isinstance(value, int) or isinstance(value, bool)
            for value in counts.values()
        )
    ):
        raise MessageSourceContractError(
            "canonical bundle counts must be "
            f"expanded={declared_count} (the message list length), vanilla=0"
        )

    messages = bundle["messages"]
    if not isinstance(messages, list) or len(messages) < MIN_MESSAGE_COUNT:
        raise MessageSourceContractError(
            f"canonical bundle must contain at least {MIN_MESSAGE_COUNT} "
            f"messages (through ${SHIPPED_LAST_MESSAGE_ID:03X})"
        )
    message_count = len(messages)
    for expected_id, entry in enumerate(messages):
        if not isinstance(entry, dict):
            raise MessageSourceContractError(
                f"canonical bundle message {expected_id} must be an object"
            )
        if set(entry) != {"bank", "id", "text"}:
            raise MessageSourceContractError(
                f"canonical bundle message {expected_id} keys must be exactly "
                "['bank', 'id', 'text']"
            )
        if entry["bank"] != "expanded":
            raise MessageSourceContractError(
                f"canonical bundle message {expected_id} must use expanded bank"
            )
        if (
            not isinstance(entry["id"], int)
            or isinstance(entry["id"], bool)
            or entry["id"] != expected_id
        ):
            raise MessageSourceContractError(
                "canonical bundle messages must be ordered with contiguous "
                f"bank-local IDs 0..{message_count - 1}"
            )
        if not isinstance(entry["text"], str):
            raise MessageSourceContractError(
                f"canonical bundle message {expected_id} text must be a string"
            )
        if "[D:$" in entry["text"]:
            raise MessageSourceContractError(
                f"canonical bundle message {expected_id} uses legacy "
                "[D:$XX] syntax; use [D:XX]"
            )

    canonical_bytes = (
        json.dumps(bundle, ensure_ascii=True, indent=2, sort_keys=True) + "\n"
    ).encode("ascii")
    if bundle_bytes != canonical_bytes:
        raise MessageSourceContractError(
            "canonical bundle is not in deterministic "
            "yaze message-source-sync format"
        )

    return bundle, bundle_bytes, hashlib.sha256(bundle_bytes).hexdigest()


def _encode_message_text(text: str, message_id: int) -> bytes:
    """Encode canonical source text with the Yaze message byte contract."""
    encoded = bytearray()
    position = 0
    while position < len(text):
        character = text[position]
        if character in "\r\n":
            raise MessageSourceContractError(
                f"canonical bundle message {message_id} contains a literal "
                "newline; use a message command token"
            )

        if character != "[":
            value = CHARACTER_BYTES.get(character)
            if value is None:
                raise MessageSourceContractError(
                    f"canonical bundle message {message_id} has unsupported "
                    f"character {character!r} at position {position}"
                )
            encoded.append(value)
            position += 1
            continue

        close = text.find("]", position)
        if close < 0:
            raise MessageSourceContractError(
                f"canonical bundle message {message_id} has an unclosed token "
                f"at position {position}"
            )
        token = text[position + 1:close]

        dictionary_match = DICTIONARY_TOKEN_RE.fullmatch(token)
        if dictionary_match:
            dictionary_index = int(dictionary_match.group(1), 16)
            if dictionary_index > 0x60:
                raise MessageSourceContractError(
                    f"canonical bundle message {message_id} dictionary index "
                    f"0x{dictionary_index:02X} is outside 0x00..0x60"
                )
            encoded.append(0x88 + dictionary_index)
            position = close + 1
            continue

        value = TOKEN_BYTES.get(token)
        if value is not None:
            encoded.append(value)
            position = close + 1
            continue

        argument_match = ARGUMENT_TOKEN_RE.fullmatch(token)
        if (
            argument_match
            and argument_match.group(1) in ARGUMENT_TOKEN_BYTES
        ):
            name = argument_match.group(1)
            argument = int(argument_match.group(2), 16)
            encoded.extend((ARGUMENT_TOKEN_BYTES[name], argument))
            position = close + 1
            continue

        raise MessageSourceContractError(
            f"canonical bundle message {message_id} has unknown token "
            f"[{token}] at position {position}"
        )

    encoded.append(0x7F)
    return bytes(encoded)


def _encode_bundle_messages(bundle: dict[str, Any]) -> list[tuple[int, bytes]]:
    return [
        (
            FIRST_MESSAGE_ID + entry["id"],
            _encode_message_text(entry["text"], entry["id"]),
        )
        for entry in bundle["messages"]
    ]


def _canonical_lorom(address: int) -> bool:
    bank = (address >> 16) & 0xFF
    return bank not in (0x7E, 0x7F) and bank < 0x80 and (address & 0xFFFF) >= 0x8000


def parse_overflow_slots(bundle: dict[str, Any]) -> list[OverflowSlot] | None:
    """Validate the bundle's optional overflow.slots (same rules as yaze)."""
    if "overflow" not in bundle:
        return None
    overflow = bundle["overflow"]
    if (
        not isinstance(overflow, dict)
        or "slots" not in overflow
        or not set(overflow) <= {"slots", "primary_tail_reserve"}
    ):
        raise MessageSourceContractError(
            "canonical bundle overflow must hold 'slots' and optional "
            "'primary_tail_reserve'"
        )
    overflow_tail_reserve(bundle)
    entries = overflow["slots"]
    if not isinstance(entries, list) or not entries or len(entries) > 16:
        raise MessageSourceContractError(
            "canonical bundle overflow.slots must list 1-16 slots"
        )
    slots: list[OverflowSlot] = []
    for entry in entries:
        if not isinstance(entry, dict) or not set(entry) <= OVERFLOW_SLOT_KEYS:
            raise MessageSourceContractError(
                f"overflow slot keys must be within {sorted(OVERFLOW_SLOT_KEYS)}"
            )
        name = entry.get("name")
        if not isinstance(name, str) or not OVERFLOW_SLOT_NAME_RE.fullmatch(name):
            raise MessageSourceContractError(
                f"overflow slot name {name!r} must be lowercase letters, digits, underscores"
            )
        if any(slot.name == name for slot in slots):
            raise MessageSourceContractError(f"overflow slot {name!r} is declared twice")
        bounds = []
        for field in ("start", "end"):
            value = entry.get(field)
            if not isinstance(value, str) or not OVERFLOW_ADDRESS_RE.fullmatch(value):
                raise MessageSourceContractError(
                    f"overflow slot {name!r} {field} must be a canonical '0xBBAAAA' string"
                )
            address = int(value, 16)
            if not _canonical_lorom(address):
                raise MessageSourceContractError(
                    f"overflow slot {name!r} {field} {value} is not mapped LoROM"
                )
            bounds.append(address)
        start, end = bounds
        if (start >> 16) != (end >> 16) or end < start:
            raise MessageSourceContractError(
                f"overflow slot {name!r} must be an ascending range in one bank"
            )
        owner = entry.get("owner")
        if (
            not isinstance(owner, str)
            or not owner
            or len(owner) > 240
            or any(not (0x20 <= ord(c) <= 0x7E) for c in owner)
        ):
            raise MessageSourceContractError(
                f"overflow slot {name!r} owner must be 1-240 printable ASCII characters"
            )
        labels = {}
        for field in ("after_label", "before_label"):
            value = entry.get(field, "")
            if field in entry and (
                not isinstance(value, str) or not ASM_LABEL_RE.fullmatch(value)
            ):
                raise MessageSourceContractError(
                    f"overflow slot {name!r} {field} must be an Asar label"
                )
            labels[field] = value
        if start <= MESSAGE_DATA_END and MESSAGE_DATA_START <= end:
            raise MessageSourceContractError(
                f"overflow slot {name!r} overlaps the primary message range"
            )
        for slot in slots:
            if start <= slot.end and slot.start <= end:
                raise MessageSourceContractError(
                    f"overflow slot {name!r} overlaps slot {slot.name!r}"
                )
        slots.append(OverflowSlot(name, start, end, owner, **labels))
    return slots


def overflow_tail_reserve(bundle: dict[str, Any]) -> int:
    """Bytes kept free after the generated stream for hand-written $2F text."""
    reserve = bundle.get("overflow", {}).get("primary_tail_reserve", 0)
    capacity = MESSAGE_DATA_END - MESSAGE_DATA_START + 1
    if (
        not isinstance(reserve, int)
        or isinstance(reserve, bool)
        or not 0 <= reserve < capacity
    ):
        raise MessageSourceContractError(
            f"overflow.primary_tail_reserve must be an integer in [0, {capacity})"
        )
    return reserve


def install_routine_size(spilled: int, runs: int) -> int:
    if spilled == 0:
        return 1
    return OVERFLOW_INSTALL_FIXED_SIZE + OVERFLOW_INSTALL_PER_RUN_SIZE * runs + 3 * spilled


def plan_message_placement(
    messages: list[tuple[int, bytes]],
    slots: list[OverflowSlot] | None,
    reserve: int = 0,
) -> MessagePlacement:
    """Mirror yaze PlanMessagePlacement.

    Non-empty messages stay in Bank $2F in ID order until one no longer fits;
    it and every later non-empty message spill. Empty messages always stay.
    """
    capacity = MESSAGE_DATA_END - MESSAGE_DATA_START + 1
    if slots is not None:
        capacity -= reserve
    sizes = [len(encoded) for _, encoded in messages]  # includes $7F
    count = len(messages)
    if slots is None:
        used = sum(sizes) + 1
        if used > capacity:
            raise MessageSourceContractError(
                "generated expanded-message data exceeds fixed allocation: "
                f"{used} bytes > {capacity} bytes and no overflow slots are declared"
            )
        inline = count
    spilled = [False] * count
    runs: list[tuple[int, int]] = []
    if slots is not None:
        used = 1 + count
        if used > capacity:
            raise MessageSourceContractError("primary range cannot hold the stubs")
        inline = count
        for index in range(count):
            if sizes[index] == 1:
                continue
            if inline == count and used + sizes[index] - 1 <= capacity:
                used += sizes[index] - 1
                continue
            inline = min(inline, index)
            spilled[index] = True
            message_id = messages[index][0]
            if runs and runs[-1][1] == message_id - 1:
                runs[-1] = (runs[-1][0], message_id)
            else:
                runs.append((message_id, message_id))

    addresses: dict[int, int] = {}
    address = MESSAGE_DATA_START
    for index, (message_id, _) in enumerate(messages):
        addresses[message_id] = address
        address += 1 if spilled[index] else sizes[index]

    slot_of: dict[int, int] = {}
    slot_used = [0] * len(slots or [])
    slot_count = [0] * len(slots or [])
    install_slot = -1
    install_address = 0
    if slots is not None:
        slot_index = 0
        for index in range(inline, count):
            if not spilled[index]:
                continue
            while slot_index < len(slots) and (
                slot_used[slot_index] + sizes[index] > slots[slot_index].capacity
            ):
                slot_index += 1
            if slot_index == len(slots):
                message_id = messages[index][0]
                raise MessageSourceContractError(
                    f"Message_{message_id:03X} does not fit Bank $2F or any "
                    "declared overflow slot; declare another slot in overflow.slots"
                )
            message_id = messages[index][0]
            slot_of[message_id] = slot_index
            addresses[message_id] = slots[slot_index].start + slot_used[slot_index]
            slot_used[slot_index] += sizes[index]
            slot_count[slot_index] += 1
        install_size = install_routine_size(sum(spilled), len(runs))
        for index, slot in enumerate(slots):
            if slot_used[index] + install_size <= slot.capacity:
                install_slot = index
                install_address = slot.start + slot_used[index]
                slot_used[index] += install_size
                break
        if install_slot < 0:
            raise MessageSourceContractError(
                f"no overflow slot has {install_size} free bytes for "
                f"{OVERFLOW_INSTALL_LABEL}"
            )
    first_spilled_id = FIRST_MESSAGE_ID + inline
    return MessagePlacement(
        first_spilled_id=first_spilled_id,
        primary_used=used,
        primary_capacity=capacity,
        primary_tail_reserve=reserve if slots is not None else 0,
        addresses=addresses,
        slot_of=slot_of,
        slot_used=slot_used,
        slot_message_count=slot_count,
        spilled_runs=runs,
        install_slot=install_slot,
        install_address=install_address,
    )


def _render_message(message_id: int, encoded: bytes) -> list[str]:
    lines = [f"Message_{message_id:03X}:"]
    for offset in range(0, len(encoded), 16):
        chunk = encoded[offset:offset + 16]
        lines.append("  db " + ", ".join(f"${value:02X}" for value in chunk))
    lines.append("")
    return lines


def _render_install_routine(plan: MessagePlacement) -> list[str]:
    lines = [f"{OVERFLOW_INSTALL_LABEL}:"]
    if not plan.spilled_runs:
        return lines + ["  RTL", ""]
    lines += ["  PHP", "  REP #$30", "  PHA", "  PHX", "  SEP #$20"]
    table_offset = 0
    for run, (first, last) in enumerate(plan.spilled_runs):
        lines += [
            f"  LDX.w #${first * 3:04X}",
            f".run{run}",
            f"  LDA.l MessageOverflow_PointerTable+${table_offset:04X}-${first * 3:04X},X",
            f"  STA.l ${MESSAGE_POINTER_TABLE:06X},X",
            "  INX",
            f"  CPX.w #${(last + 1) * 3:04X}",
            f"  BCC .run{run}",
        ]
        table_offset += (last - first + 1) * 3
    lines += ["  REP #$30", "  PLX", "  PLA", "  PLP", "  RTL", "", "MessageOverflow_PointerTable:"]
    spilled_ids = [mid for first, last in plan.spilled_runs for mid in range(first, last + 1)]
    for offset in range(0, len(spilled_ids), 8):
        chunk = spilled_ids[offset:offset + 8]
        lines.append("  dl " + ", ".join(f"Message_{value:03X}" for value in chunk))
    lines.append(
        f"assert MessageOverflow_PointerTable+{len(spilled_ids) * 3} == pc(), "
        '"Message overflow pointer table size drifted"'
    )
    lines.append("")
    return lines


def _render_overflow_section(
    messages: list[tuple[int, bytes]],
    slots: list[OverflowSlot],
    plan: MessagePlacement,
) -> list[str]:
    lines = [
        "",
        "; Overflow slots, filled in order. Each spilled message keeps a $7F",
        "; stub above so the sequential pointer walk still counts it;",
        f"; {OVERFLOW_INSTALL_LABEL} replaces the stub pointers.",
    ]
    if not plan.spilled_runs:
        lines.append("; Nothing spills at present.")
    else:
        runs = ", ".join(
            f"Message_{first:03X}" + (f"-Message_{last:03X}" if last != first else "")
            for first, last in plan.spilled_runs
        )
        lines.append(f"; Spilled: {runs} ({len(plan.slot_of)} messages).")
    if plan.primary_tail_reserve:
        lines.append(
            f"assert pc() <= ${MESSAGE_DATA_START + plan.primary_capacity:06X}, "
            f'"Expanded messages ran into the {plan.primary_tail_reserve}-byte '
            'primary_tail_reserve"'
        )
    lines.append("pushpc")
    for index, slot in enumerate(slots):
        lines += [
            "",
            f"; Slot {slot.name} ${slot.start:06X}-${slot.end:06X}: "
            f"{plan.slot_used[index]} of {slot.capacity} bytes, "
            f"{plan.slot_message_count[index]} messages",
            f"; Owner: {slot.owner}",
            f"org ${slot.start:06X} ; @manifest-org-bank=${slot.start >> 16:02X}",
            f"MessageOverflow_{slot.name}_Start:",
        ]
        for message_id, encoded in messages:
            if plan.slot_of.get(message_id) == index:
                lines += _render_message(message_id, encoded)
        if plan.install_slot == index:
            lines += _render_install_routine(plan)
        lines += [
            f"MessageOverflow_{slot.name}_End:",
            f"assert pc() <= ${slot.end + 1:06X}, \"Message overflow slot "
            f"{slot.name} overran ${slot.end:06X}\"",
        ]
        if slot.after_label:
            lines.append(
                f"assert {slot.after_label} <= ${slot.start:06X}, "
                f"\"{slot.after_label} grew into message overflow slot {slot.name}\""
            )
        if slot.before_label:
            lines.append(
                f"assert {slot.before_label} > ${slot.end:06X}, "
                f"\"{slot.before_label} moved into message overflow slot {slot.name}\""
            )
    lines.append("pullpc")
    return lines


def _render_asm_body(
    messages: list[tuple[int, bytes]],
    slots: list[OverflowSlot] | None = None,
    plan: MessagePlacement | None = None,
    reserve: int = 0,
) -> str:
    if plan is None:
        plan = plan_message_placement(messages, slots, reserve)
    lines: list[str] = []
    for message_id, encoded in messages:
        if message_id not in plan.slot_of:
            lines += _render_message(message_id, encoded)
            continue
        slot = slots[plan.slot_of[message_id]]  # type: ignore[index]
        lines += [
            f"MessageStub_{message_id:03X}: ; text in overflow slot {slot.name}",
            "  db $7F",
            "",
        ]
    lines.append("db $FF")
    if slots is not None:
        lines += _render_overflow_section(messages, slots, plan)
    return "\n".join(lines) + "\n"


def _render_asm_include(
    messages: list[tuple[int, bytes]],
    bundle_hash: str,
    slots: list[OverflowSlot] | None = None,
    reserve: int = 0,
) -> str:
    body = _render_asm_body(messages, slots, reserve=reserve)
    body_hash = hashlib.sha256(body.encode("utf-8")).hexdigest()
    return (
        f"; Source bundle SHA-256: {bundle_hash}\n"
        f"; Generated ASM body SHA-256: {body_hash}\n"
        "; Generated by yaze message-source-sync. Do not edit.\n"
        "\n"
        f"{body}"
    )


def _parse_asm_include(
    include_path: Path,
    expected_bundle_hash: str,
    expected_messages: list[tuple[int, bytes]],
    slots: list[OverflowSlot] | None = None,
    reserve: int = 0,
) -> tuple[list[int], bytes]:
    try:
        text = include_path.read_bytes().decode("utf-8")
    except OSError as exc:
        raise MessageSourceContractError(
            f"cannot read generated include {include_path}: {exc}"
        ) from exc
    except UnicodeDecodeError as exc:
        raise MessageSourceContractError(
            f"generated include is not valid UTF-8: {exc}"
        ) from exc

    hash_matches = SOURCE_HASH_RE.findall(text)
    if hash_matches != [expected_bundle_hash]:
        found = ", ".join(hash_matches) if hash_matches else "missing"
        expected_ids = {message_id for message_id, _ in expected_messages}
        named_ids: set[int] = set()
        for line in text.splitlines():
            source = line.partition(";")[0]
            label = MESSAGE_LABEL_RE.match(source) or MESSAGE_STUB_RE.match(source)
            if label:
                named_ids.add(int(label.group(1), 16))
        drift = []
        for description, ids in (
            ("missing from the include", expected_ids - named_ids),
            ("unexpected in the include", named_ids - expected_ids),
        ):
            if ids:
                sample = ", ".join(
                    f"${message_id:03X}" for message_id in sorted(ids)[:4]
                )
                if len(ids) > 4:
                    sample += ", …"
                drift.append(f"{len(ids)} {description} ({sample})")
        labels = f". Message ID comparison found {' and '.join(drift)}" if drift else ""
        raise MessageSourceContractError(
            "generated include source hash does not match canonical bundle: "
            f"expected {expected_bundle_hash}, found {found}{labels}"
        )

    body_start = text.find(f"Message_{FIRST_MESSAGE_ID:03X}:")
    if body_start < 0:
        raise MessageSourceContractError(
            f"generated include is missing Message_{FIRST_MESSAGE_ID:03X}"
        )
    body_hash = hashlib.sha256(
        text[body_start:].encode("utf-8")
    ).hexdigest()
    body_hash_matches = GENERATED_BODY_HASH_RE.findall(text)
    if body_hash_matches != [body_hash]:
        found = (
            ", ".join(body_hash_matches)
            if body_hash_matches
            else "missing"
        )
        raise MessageSourceContractError(
            "generated include body hash does not match its ASM body: "
            f"expected {body_hash}, found {found}"
        )

    # The primary (Bank $2F) stream ends at the overflow section; everything
    # after it is checked by the deterministic re-render below.
    primary_text = text
    if slots is not None:
        marker = text.find(OVERFLOW_SECTION_MARKER)
        if marker < 0:
            raise MessageSourceContractError(
                "canonical bundle declares overflow.slots but the generated "
                "include has no overflow section"
            )
        primary_text = text[:marker]
    stub_ids: set[int] = set()
    labels: list[tuple[int, int]] = []
    encoded = bytearray()
    for line_number, line in enumerate(primary_text.splitlines(), start=1):
        source = line.split(";", 1)[0]
        if not source.strip():
            continue
        if ORG_RE.match(source):
            raise MessageSourceContractError(
                f"{include_path}:{line_number}: generated include must not "
                "contain an org directive"
            )

        label_match = MESSAGE_LABEL_RE.match(source)
        if label_match:
            labels.append((int(label_match.group(1), 16), len(encoded)))
            continue
        stub_match = MESSAGE_STUB_RE.match(source)
        if stub_match:
            stub_id = int(stub_match.group(1), 16)
            stub_ids.add(stub_id)
            labels.append((stub_id, len(encoded)))
            continue

        db_match = DB_RE.match(source)
        if not db_match:
            raise MessageSourceContractError(
                f"{include_path}:{line_number}: unsupported generated source "
                f"line: {source.strip()!r}"
            )
        operands = [operand.strip() for operand in db_match.group(1).split(",")]
        if not operands or any(not operand for operand in operands):
            raise MessageSourceContractError(
                f"{include_path}:{line_number}: malformed db directive"
            )
        for operand in operands:
            byte_match = BYTE_RE.fullmatch(operand)
            if not byte_match:
                raise MessageSourceContractError(
                    f"{include_path}:{line_number}: expected byte literal, "
                    f"found {operand!r}"
                )
            encoded.append(int(byte_match.group(1), 16))

    last_message_id = FIRST_MESSAGE_ID + len(expected_messages) - 1
    expected_ids = list(range(FIRST_MESSAGE_ID, last_message_id + 1))
    actual_ids = [message_id for message_id, _ in labels]
    if actual_ids != expected_ids:
        raise MessageSourceContractError(
            "generated include labels must be unique and contiguous from "
            f"Message_{FIRST_MESSAGE_ID:03X} through "
            f"Message_{last_message_id:03X}"
        )
    if not labels or labels[0][1] != 0:
        raise MessageSourceContractError(
            "generated include must not emit bytes before Message_18D"
        )
    if not encoded or encoded[-1] != 0xFF:
        raise MessageSourceContractError(
            "generated include must end with bank terminator byte $FF"
        )

    messages: list[tuple[int, bytes]] = []
    for index, (message_id, start) in enumerate(labels):
        end = labels[index + 1][1] if index + 1 < len(labels) else len(encoded) - 1
        message = bytes(encoded[start:end])
        if not message or message[-1] != 0x7F:
            raise MessageSourceContractError(
                f"Message_{message_id:03X} must end with byte $7F"
            )
        messages.append((message_id, message))

    expected_primary = [
        (message_id, b"\x7f" if message_id in stub_ids else message)
        for message_id, message in expected_messages
    ]
    if messages != expected_primary:
        mismatch_index = next(
            (
                index
                for index, (actual, expected) in enumerate(
                    zip(messages, expected_primary)
                )
                if actual != expected
            ),
            0,
        )
        message_id = FIRST_MESSAGE_ID + mismatch_index
        raise MessageSourceContractError(
            "generated include does not encode the canonical bundle at "
            f"Message_{message_id:03X}"
        )

    capacity = MESSAGE_DATA_END - MESSAGE_DATA_START + 1
    if len(encoded) > capacity:
        raise MessageSourceContractError(
            "generated expanded-message data exceeds fixed allocation: "
            f"{len(encoded)} bytes > {capacity} bytes"
        )

    expected_text = _render_asm_include(
        expected_messages, expected_bundle_hash, slots, reserve
    )
    if text != expected_text:
        raise MessageSourceContractError(
            "generated include is not in deterministic "
            "yaze message-source-sync format"
        )

    return actual_ids, bytes(encoded)


def _validate_wrapper(wrapper_path: Path) -> None:
    try:
        text = wrapper_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise MessageSourceContractError(
            f"cannot read message wrapper {wrapper_path}: {exc}"
        ) from exc

    message_start = f"{MESSAGE_DATA_START:06X}"
    message_end = f"{MESSAGE_DATA_END:06X}"
    progression_start = f"{PROGRESSION_DATA_START:06X}"
    boundary = (
        f'assert pc() <= ${message_start}, '
        f'"MessageExpand loader crossed fixed data start ${message_start}"'
    )
    include = 'incsrc "Core/Generated/expanded_messages.asm"'
    capacity_boundary = (
        f'assert pc() <= ${progression_start}, '
        f'"Expanded messages crossed fixed allocation end ${message_end}"'
    )
    if text.count(boundary) != 1:
        raise MessageSourceContractError(
            "Core/message.asm must assert that the loader does not cross "
            "$2F8026"
        )
    data_org = f"org ${message_start}"
    if text.count(data_org) != 1:
        raise MessageSourceContractError(
            "Core/message.asm must fix MessageExpandedData at $2F8026"
        )
    if text.count("MessageExpandedData:") != 1 or text.count(include) != 1:
        raise MessageSourceContractError(
            "Core/message.asm must define MessageExpandedData and include "
            "Core/Generated/expanded_messages.asm exactly once"
        )
    if text.index(boundary) > text.index(data_org):
        raise MessageSourceContractError(
            "loader boundary assert must precede the fixed data org"
        )
    if not (
        text.index(data_org)
        < text.index("MessageExpandedData:")
        < text.index(include)
    ):
        raise MessageSourceContractError(
            "fixed data org, MessageExpandedData, and generated include are "
            "out of order"
        )
    if text.count(capacity_boundary) != 1:
        raise MessageSourceContractError(
            "Core/message.asm must stop expanded messages before the fixed "
            "progression allocation at $2FFE00"
        )
    if text.index(capacity_boundary) < text.index(include):
        raise MessageSourceContractError(
            "expanded-message capacity assert must follow the generated include"
        )


def _validate_progression(progression_path: Path) -> None:
    try:
        text = progression_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise MessageSourceContractError(
            f"cannot read progression source {progression_path}: {exc}"
        ) from exc

    progression_start = f"{PROGRESSION_DATA_START:06X}"
    progression_end = f"{PROGRESSION_DATA_END_EXCLUSIVE:06X}"
    start = f"org ${progression_start}"
    boundary = (
        f'assert pc() <= ${progression_end}, '
        '"Progression helpers crossed bank $2F"'
    )
    if text.count(start) != 1:
        raise MessageSourceContractError(
            "Core/progression.asm must use fixed allocation start $2FFE00"
        )
    if text.count(boundary) != 1 or text.index(boundary) < text.index(start):
        raise MessageSourceContractError(
            "Core/progression.asm must stay within the reserved bank $2F tail"
        )


HEX_ID_RE = re.compile(r"^0x[0-9A-Fa-f]{3,4}$")
ALLOWED_REGISTRY_STATUSES = frozenset({
    "occupied",
    "reserved-placeholder",
    "reservation-disputed",
})
ALLOWED_EXPECTED_CONTENT = frozenset({"authored", "placeholder"})


def _parse_registry_hex(value: Any, field: str) -> int:
    if not isinstance(value, str) or not HEX_ID_RE.fullmatch(value):
        raise MessageSourceContractError(
            f"message registry field {field!r} must be a 0x-prefixed hex ID, got {value!r}"
        )
    return int(value, 16)


def _load_registry_json(registry_path: Path) -> dict[str, Any]:
    try:
        raw = registry_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise MessageSourceContractError(
            f"cannot read message registry {registry_path}: {exc}"
        ) from exc
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise MessageSourceContractError(
            f"message registry is not valid JSON: {exc}"
        ) from exc
    if not isinstance(data, dict):
        raise MessageSourceContractError("message registry must be a JSON object")
    return data


def parse_registry_allocations(
    registry: dict[str, Any],
) -> tuple[int, int, dict[int, dict[str, Any]]]:
    """Validate registry schema, monotonic range ordering, and zero ID collisions.

    Returns (current_expanded_end, next_append_id, id_to_range_entry).
    """
    if registry.get("format") != "oos-message-registry":
        raise MessageSourceContractError(
            "message registry format must be 'oos-message-registry'"
        )
    if (
        not isinstance(registry.get("version"), int)
        or isinstance(registry.get("version"), bool)
        or registry["version"] != 1
    ):
        raise MessageSourceContractError("message registry version must be integer 1")
    if registry.get("renumber_policy") != "freeze-published-ids":
        raise MessageSourceContractError(
            "message registry renumber_policy must be 'freeze-published-ids'"
        )

    expanded_base = _parse_registry_hex(registry.get("expanded_base"), "expanded_base")
    if expanded_base != FIRST_MESSAGE_ID:
        raise MessageSourceContractError(
            f"message registry expanded_base 0x{expanded_base:03X} != 0x{FIRST_MESSAGE_ID:03X}"
        )

    current_end = _parse_registry_hex(
        registry.get("current_expanded_end"), "current_expanded_end"
    )
    next_append = _parse_registry_hex(
        registry.get("next_append_id"), "next_append_id"
    )
    if next_append != current_end + 1:
        raise MessageSourceContractError(
            f"message registry next_append_id 0x{next_append:03X} must equal "
            f"current_expanded_end + 1 (0x{current_end + 1:03X})"
        )

    ranges = registry.get("ranges")
    if not isinstance(ranges, list) or not ranges:
        raise MessageSourceContractError("message registry must contain a non-empty 'ranges' list")

    allocated: dict[int, dict[str, Any]] = {}
    prev_end = FIRST_MESSAGE_ID - 1
    for idx, entry in enumerate(ranges):
        if not isinstance(entry, dict):
            raise MessageSourceContractError(f"message registry range[{idx}] must be an object")
        start = _parse_registry_hex(entry.get("start"), f"ranges[{idx}].start")
        end = _parse_registry_hex(entry.get("end"), f"ranges[{idx}].end")
        owner = entry.get("owner")
        status = entry.get("status")
        expected_content = entry.get("expected_content")
        purpose = entry.get("purpose")
        if not isinstance(owner, str) or not owner.strip():
            raise MessageSourceContractError(f"message registry range[{idx}] missing non-empty 'owner'")
        if status not in ALLOWED_REGISTRY_STATUSES:
            raise MessageSourceContractError(
                f"message registry range[{idx}] ({owner}) has invalid status {status!r}"
            )
        if expected_content not in ALLOWED_EXPECTED_CONTENT:
            raise MessageSourceContractError(
                f"message registry range[{idx}] ({owner}) has invalid expected_content {expected_content!r}"
            )
        if not isinstance(purpose, str) or not purpose.strip():
            raise MessageSourceContractError(f"message registry range[{idx}] ({owner}) missing 'purpose'")
        if end < start:
            raise MessageSourceContractError(
                f"message registry range[{idx}] ({owner}) has descending bounds "
                f"0x{start:03X}..0x{end:03X}"
            )
        if start < FIRST_MESSAGE_ID:
            raise MessageSourceContractError(
                f"message registry range[{idx}] ({owner}) starts below 0x{FIRST_MESSAGE_ID:03X}"
            )

        # Check explicit ID collisions before monotonicity/gap so overlap errors are crystal clear.
        for msg_id in range(start, end + 1):
            existing = allocated.get(msg_id)
            if existing is not None:
                raise MessageSourceContractError(
                    f"expanded message ID collision at 0x{msg_id:03X}: "
                    f"range[{idx}] owner {owner!r} (0x{start:03X}..0x{end:03X}) overlaps "
                    f"existing owner {existing['owner']!r} ({existing['start']}..{existing['end']})"
                )

        if start <= prev_end:
            raise MessageSourceContractError(
                f"message registry range[{idx}] ({owner}) 0x{start:03X}..0x{end:03X} "
                f"is out of monotonic order (previous range ended at 0x{prev_end:03X})"
            )
        if start != prev_end + 1:
            raise MessageSourceContractError(
                f"message registry gap before range[{idx}] ({owner}): "
                f"expected 0x{prev_end + 1:03X}, found 0x{start:03X}"
            )

        for msg_id in range(start, end + 1):
            allocated[msg_id] = entry
        prev_end = end

    if prev_end != current_end:
        raise MessageSourceContractError(
            f"message registry ranges end at 0x{prev_end:03X}, "
            f"which does not match declared current_expanded_end 0x{current_end:03X}"
        )

    return current_end, next_append, allocated


def _validate_registry(
    registry_path: Path, bundle: dict[str, Any]
) -> tuple[int, int]:
    """Validate Data/dialogue/message_registry.json against expanded_messages.json."""
    registry = _load_registry_json(registry_path)
    current_end, next_append, allocated = parse_registry_allocations(registry)
    bundle_last_id = FIRST_MESSAGE_ID + len(bundle["messages"]) - 1

    if current_end != bundle_last_id:
        raise MessageSourceContractError(
            f"message registry current_expanded_end 0x{current_end:03X} does not match "
            f"expanded_messages.json last ID 0x{bundle_last_id:03X} "
            f"(every appended message must be registered in {REGISTRY_PATH.as_posix()})"
        )

    for entry in bundle["messages"]:
        abs_id = FIRST_MESSAGE_ID + entry["id"]
        reg_entry = allocated[abs_id]
        text_stripped = entry["text"].strip()
        if reg_entry["expected_content"] == "placeholder" and text_stripped not in ("", "..."):
            raise MessageSourceContractError(
                f"expanded message 0x{abs_id:03X} ({reg_entry['owner']}) has authored text "
                "but message_registry.json still marks expected_content='placeholder'"
            )
        if reg_entry["expected_content"] == "authored" and text_stripped == "...":
            raise MessageSourceContractError(
                f"expanded message 0x{abs_id:03X} ({reg_entry['owner']}) still contains "
                "placeholder '...' text while message_registry.json marks expected_content='authored'"
            )

    return next_append, len(registry["ranges"])


def compare_registries_for_collisions(
    local_registry: dict[str, Any],
    other_registry: dict[str, Any],
    *,
    other_label: str = "other",
) -> list[str]:
    """Detect conflicting owner claims across two branches' message registries."""
    _, _, local_map = parse_registry_allocations(local_registry)
    _, _, other_map = parse_registry_allocations(other_registry)
    collisions: list[str] = []
    for msg_id in sorted(set(local_map) & set(other_map)):
        loc_owner = local_map[msg_id]["owner"]
        oth_owner = other_map[msg_id]["owner"]
        if loc_owner != oth_owner:
            collisions.append(
                f"0x{msg_id:03X}: local owner {loc_owner!r} conflicts with "
                f"{other_label} owner {oth_owner!r}"
            )
    return collisions


def check_proposed_claim(
    registry: dict[str, Any],
    owner: str,
    start_id: int,
    end_id: int,
) -> None:
    """Preflight a candidate expanded-message ID claim (OWNER:START..END)."""
    if end_id < start_id:
        raise MessageSourceContractError(
            f"proposed claim {owner!r} has descending bounds 0x{start_id:03X}..0x{end_id:03X}"
        )
    _, next_append, allocated = parse_registry_allocations(registry)
    for msg_id in range(start_id, end_id + 1):
        existing = allocated.get(msg_id)
        if existing is not None:
            raise MessageSourceContractError(
                f"proposed claim {owner!r} collides at 0x{msg_id:03X} with existing owner "
                f"{existing['owner']!r} ({existing['start']}..{existing['end']}); "
                f"next free ID is 0x{next_append:03X}"
            )
    if start_id != next_append:
        raise MessageSourceContractError(
            f"proposed claim {owner!r} starts at 0x{start_id:03X}, but append claims "
            f"must start monotonically at next_append_id 0x{next_append:03X}"
        )


def validate_contract(root: Path, *, require_registry: bool = True) -> MessageSourceContract:
    root = root.resolve()
    bundle, _, bundle_hash = _load_bundle(root / BUNDLE_PATH)
    expected_messages = _encode_bundle_messages(bundle)
    slots = parse_overflow_slots(bundle)
    reserve = overflow_tail_reserve(bundle)
    plan = plan_message_placement(expected_messages, slots, reserve)
    labels, encoded = _parse_asm_include(
        root / ASM_INCLUDE_PATH, bundle_hash, expected_messages, slots, reserve
    )
    _validate_wrapper(root / MESSAGE_WRAPPER_PATH)
    _validate_progression(root / PROGRESSION_PATH)

    registry_path = root / REGISTRY_PATH
    next_append_id: int | None = None
    range_count = 0
    if registry_path.is_file() or require_registry:
        next_append_id, range_count = _validate_registry(registry_path, bundle)

    return MessageSourceContract(
        message_count=len(labels),
        data_size=len(encoded),
        bundle_sha256=bundle_hash,
        next_append_id=next_append_id,
        registry_range_count=range_count,
        spilled_count=len(plan.slot_of),
        overflow_slot_count=len(slots or []),
    )


def _parse_claim_arg(spec: str) -> tuple[str, int, int]:
    if ":" not in spec:
        raise MessageSourceContractError(
            f"claim spec must be OWNER:START..END (or OWNER:ID), got {spec!r}"
        )
    owner, span = spec.split(":", 1)
    owner = owner.strip()
    if not owner:
        raise MessageSourceContractError(f"empty owner in claim spec {spec!r}")
    sep = ".." if ".." in span else ("-" if "-" in span else None)
    if sep is None:
        val = int(span.strip().replace("$", "0x"), 0)
        return owner, val, val
    a_s, b_s = span.split(sep, 1)
    return (
        owner,
        int(a_s.strip().replace("$", "0x"), 0),
        int(b_s.strip().replace("$", "0x"), 0),
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--root",
        type=Path,
        default=Path(__file__).resolve().parents[2],
        help="Oracle repo root (default: repo root)",
    )
    parser.add_argument(
        "--compare-registry",
        type=Path,
        action="append",
        default=[],
        help="Compare local message_registry.json against another branch's registry JSON for ID collisions",
    )
    parser.add_argument(
        "--compare-git-ref",
        action="append",
        default=[],
        help="Compare local message_registry.json against <git-ref>:Data/dialogue/message_registry.json",
    )
    parser.add_argument(
        "--check-claim",
        action="append",
        default=[],
        help="Preflight a proposed append claim OWNER:START..END (e.g. goron-npcs:0x234..0x238)",
    )
    parser.add_argument(
        "--next-id",
        action="store_true",
        help="Print the next free expanded message ID and exit",
    )
    args = parser.parse_args(argv)

    try:
        contract = validate_contract(args.root, require_registry=True)
        local_reg = _load_registry_json(args.root.resolve() / REGISTRY_PATH)

        for other_path in args.compare_registry:
            other_reg = _load_registry_json(other_path)
            collisions = compare_registries_for_collisions(
                local_reg, other_reg, other_label=str(other_path)
            )
            if collisions:
                raise MessageSourceContractError(
                    "cross-branch expanded message ID collision(s): "
                    + "; ".join(collisions)
                )

        for ref in args.compare_git_ref:
            proc = subprocess.run(
                ["git", "-C", str(args.root.resolve()), "show", f"{ref}:{REGISTRY_PATH.as_posix()}"],
                capture_output=True,
                text=True,
            )
            if proc.returncode != 0:
                raise MessageSourceContractError(
                    f"unable to read {REGISTRY_PATH.as_posix()} from git ref {ref!r}: {proc.stderr.strip()}"
                )
            other_reg = json.loads(proc.stdout)
            collisions = compare_registries_for_collisions(
                local_reg, other_reg, other_label=f"git:{ref}"
            )
            if collisions:
                raise MessageSourceContractError(
                    "cross-branch expanded message ID collision(s): "
                    + "; ".join(collisions)
                )

        for claim_spec in args.check_claim:
            owner, start_id, end_id = _parse_claim_arg(claim_spec)
            check_proposed_claim(local_reg, owner, start_id, end_id)

    except MessageSourceContractError as exc:
        print(f"ERROR: expanded message source contract invalid: {exc}", file=sys.stderr)
        return 1

    if args.next_id and contract.next_append_id is not None:
        local_idx = contract.next_append_id - FIRST_MESSAGE_ID
        print(f"0x{contract.next_append_id:03X} (expanded index {local_idx})")
        return 0

    next_note = (
        f", next append ID 0x{contract.next_append_id:03X} ({contract.registry_range_count} registry ranges)"
        if contract.next_append_id is not None
        else ""
    )
    print(
        "Expanded message source contract valid: "
        f"{contract.message_count} messages, "
        f"{contract.data_size} bytes{next_note}, "
        f"bundle SHA-256 {contract.bundle_sha256}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())

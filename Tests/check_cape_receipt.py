#!/usr/bin/env python3
"""Check the Cape receipt on an already compiled private ROM using CPU-only cases."""
import argparse
import ctypes
import hashlib
import json
import sys
from pathlib import Path

import test_oosx_stage_a_expansion as oosx
import test_post_b1_progression_and_fixes as pb1

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Scripts" / "Generate"))
import validate_expanded_message_source as message_source


def check_text(cpu, message_id, text):
    """Resolve the installed pointer and let the cartridge expand dictionary words."""
    entry = 0x7F71C0 + 3 * message_id
    pointer = cpu.get16(entry) | cpu.get(entry + 2) << 16
    if not pointer & 0x8000:
        return f"message ${message_id:04X} has no valid ROM pointer (${pointer:06X})"
    cpu.word(0x1CF0, message_id)
    cpu.call(0x0EC4E2, long_call=False)  # RenderText_ParseMessage
    length = cpu.get16(0x1CD9) + 1
    actual = bytes(cpu.get(0x7F1200 + i) for i in range(length))
    expected = message_source._encode_message_text(text, message_id)
    if actual != expected:
        return f"message ${message_id:04X} at ${pointer:06X}: {actual.hex()} != {expected.hex()}"
    print(f"PASS message ${message_id:04X} via ${pointer:06X}: {text}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rom", type=Path, required=True)
    parser.add_argument("--build-receipt", type=Path, required=True)
    parser.add_argument("--cpu-library", type=Path, required=True,
                        help="Existing LakeSNES library exporting cpu_init, cpu_free and cpu_runOpcode")
    expected = parser.add_mutually_exclusive_group(required=True)
    expected.add_argument("--cape-message", type=lambda s: int(s, 0),
                          help="Owner-allocated Cape message ID on the corrected cartridge")
    expected.add_argument("--unchanged-fix1", action="store_true",
                          help="Expect the historical Feather text on the matching uncorrected ROM")
    args = parser.parse_args()
    image = args.rom.read_bytes()
    digest = hashlib.sha256(image).hexdigest()
    if args.unchanged_fix1:
        if digest != "1aa8561550255f971d54e01dc7c5fca3af88fde8f0519f83d5c9045fc0d4e07a":
            parser.error("The unchanged control requires the exact B101 fix1 cartridge")
        cape_message = 0x0074
    else:
        cape_message = args.cape_message
        if cape_message == 0x0074 or not 0 <= cape_message < 0xffff:
            parser.error("The corrected Cape needs a displayable ID distinct from the Feather")
    receipt = json.loads(args.build_receipt.read_text())
    if digest != receipt["artifacts"]["output_rom"]["sha256"]:
        parser.error("ROM SHA-256 differs from build receipt")
    lib = ctypes.CDLL(str(args.cpu_library.resolve()))
    lib.cpu_init.argtypes = [ctypes.c_void_p] * 4
    lib.cpu_init.restype = ctypes.POINTER(pb1.Cpu)
    lib.cpu_runOpcode.argtypes = [ctypes.POINTER(pb1.Cpu)]
    lib.cpu_free.argtypes = [ctypes.POINTER(pb1.Cpu)]
    cpu = oosx.SramFullRomCpu(lib, image, {})
    cases = [
        ("Tail first Feather", 0x07F, 0x21, 0, 1, 0x0074),
        ("Wind first Cape", 0x12E, 0x21, 0, 2, cape_message),
        ("Wind after Tail", 0x12E, 0x21, 1, 2, cape_message),
        ("Non-Wind upgrade", 0x07F, 0x21, 1, 2, cape_message),
        ("Non-Wind regrant", 0x07F, 0x21, 2, 2, cape_message),
        ("Shoes while Cape owned", 0x102, 0x4B, 2, 2, 0x007C),
        ("Separate silent Cape", 0x07F, 0x5D, 0, 2, 0xFFFF),
    ]
    failed = []
    print(f"ROM {digest} source {receipt['git']['commit']}")
    try:
        for name, room, item, prior, expected_level, expected_message in cases:
            cpu.clear_ram()
            cpu.reset_cpu()
            cpu.word(0x7E00A0, room)
            cpu.put(0x7EF34D, prior)
            cpu.put(0x7EF34E, 0xA5)  # A word-wide comparison would mislabel the first Feather.
            cpu.run_until(0x09862D, {0x098642}, x=item * 2, y=item, db=0x09)
            slot = 3
            cpu.put(0x7E0C5E + slot, item)
            cpu.run_until(0x08C5BA, {0x08C5C7}, x=slot, db=0x08)
            state = cpu.cpu
            actual = (cpu.get(0x7EF34D), state.a, bool(state.z), state.x, state.y,
                      state.mf, state.xf, state.db, state.sp, cpu.get(0x7EF34E))
            expected = (expected_level, expected_message, expected_message == 0xFFFF,
                        slot, item * 2, False, True, 0x08, 0x01FF, 0xA5)
            ok = actual == expected and not cpu.bad_writes
            print(f"{'PASS' if ok else 'FAIL'} {name}: level {actual[0]}, message ${actual[1]:04X}, Z={int(actual[2])}")
            if not ok:
                failed.append((name, actual, expected, list(cpu.bad_writes)))
        cpu.clear_ram()
        cpu.reset_cpu()
        cpu.call(0x0ED3EB, limit=4_000_000)  # CreateMessagePointers and overflow overrides
        messages = {0x0074: "You got the Roc's Feather![2]Press [Y] to jump over pits and[3]dodge enemies!"}
        if not args.unchanged_fix1:
            messages[cape_message] = "You got the Roc's Cape!"
        for mid, text in messages.items():
            error = check_text(cpu, mid, text)
            if error:
                print(f"FAIL {error}")
                failed.append(error)
    finally:
        cpu.close()
    if failed:
        raise SystemExit(f"Failed cases (actual, expected, unexpected writes): {failed}")


if __name__ == "__main__":
    main()

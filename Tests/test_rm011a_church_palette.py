#!/usr/bin/env python3
"""Tests for decoupled Room $011A Graveyard Church palette & layout stager."""
from __future__ import annotations

import os
import struct
import subprocess
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_PROPOSALS = REPO_ROOT / "Scripts/Proposals"
sys.path.insert(0, str(SCRIPTS_PROPOSALS))

import stage_rm011a_church_palette_20261122 as stager  # noqa: E402


def _make_synthetic_rom() -> bytes:
    buf = bytearray(stager.ROM_SIZE)
    struct.pack_into("<H", buf, stager.ZSCREAM_ROOM_PC + stager.ENT_5D_PC_IDX * 2, 0x011A)
    buf[stager.ZSCREAM_EXIT_PC + stager.ENT_5D_PC_IDX] = 0x05
    struct.pack_into("<H", buf, stager.EXIT_ROOM_PC + 0x05 * 2, 0x011A)

    hdr_pc = stager.snes_to_pc(0x2291EC)
    struct.pack_into("<H", buf, stager.ROOM_HDR_PTR_TBL_PC + 0x11A * 2, 0x91EC)
    buf[hdr_pc : hdr_pc + 14] = bytes([0x00, 0x16, 0x03, 0x0D, 0, 0, 0, 0, 0, 0x06, 0x08, 0, 0, 0])

    orig_l0 = [stager.enc_sub1(0x001, 2, 2, 0) for _ in range(25)]
    orig_l0[24] = stager.enc_sub1(0x061, 34, 38, 0x01)
    stream = stager.encode_room_stream(0x32, 0x04, orig_l0, [], [], [(0x81, 0x00), (0x81, 0x12)])
    obj_snes = 0x8A8D02
    obj_pc = stager.snes_to_pc(obj_snes)
    buf[obj_pc : obj_pc + len(stream)] = stream
    buf[stager.ROOM_OBJ_PTR_TBL_PC + 0x11A * 3 : stager.ROOM_OBJ_PTR_TBL_PC + 0x11A * 3 + 3] = obj_snes.to_bytes(3, "little")
    return bytes(buf)


class TestRm011AChurchPalette(unittest.TestCase):
    def test_protected_paths_exit_3(self) -> None:
        protected_targets = [
            "/Users/scawful/src/hobby/oracle-of-secrets/Roms/forbidden.sfc",
            "/Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/rom",
            str(REPO_ROOT / "Roms" / "out.sfc"),
            str(REPO_ROOT / "DevBuilds" / "test.sfc"),
        ]
        for target in protected_targets:
            with self.subTest(target=target):
                res = subprocess.run(
                    [
                        sys.executable,
                        str(SCRIPTS_PROPOSALS / "stage_rm011a_church_palette_20261122.py"),
                        "--rom",
                        target,
                        "--apply",
                        "--output",
                        target,
                    ],
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(res.returncode, 3, msg=f"expected rc=3 for {target}, got {res.returncode}: {res.stderr}")

    def test_synthetic_staging_and_idempotency(self) -> None:
        raw = _make_synthetic_rom()
        staged, info = stager.apply_rm011a_church_fix(raw)
        self.assertEqual(info["rm011A_pal_before"], "0x16")
        self.assertEqual(info["rm011A_pal_after"], "0x02")
        self.assertEqual(info["rm011A_blk"], "0x03")

        _, hdr11a = stager.read_room_hdr(staged, 0x11A)
        self.assertEqual((hdr11a[1], hdr11a[2]), (0x02, 0x03))
        _, _, _, b1, l0, doors = stager.parse_room_stream(staged, 0x11A)
        self.assertEqual(b1, 0x1C)
        self.assertEqual(doors, [(0x81, 0x00), (0x81, 0x12)])
        self.assertIn(stager.enc_sub1(0x061, 34, 38, 0x07), l0[0])
        self.assertIn(stager.enc_sub1(0x062, 58, 38, 0x06), l0[0])
        self.assertIn(stager.enc_sub1(0x002, 42, 58, 0x05), l0[0])

        staged2, _ = stager.apply_rm011a_church_fix(staged)
        self.assertEqual(staged2, staged)

    def test_real_rom_when_provided(self) -> None:
        env = os.environ.get("OOS_BASE_ROM", "").strip()
        if not env or not Path(env).is_file():
            self.skipTest("OOS_BASE_ROM not set")
        raw = Path(env).read_bytes()
        staged, info = stager.apply_rm011a_church_fix(raw)
        self.assertEqual(Path(env).read_bytes(), raw)
        self.assertEqual(info["rm011A_pal_after"], "0x02")
        staged2, _ = stager.apply_rm011a_church_fix(staged)
        self.assertEqual(staged2, staged)


if __name__ == "__main__":
    unittest.main()
